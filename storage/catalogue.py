"""V05.B.1: local catalogue and logical capacity admission (no file commit)."""

from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import time
from uuid import UUID, uuid4

SCHEMA_VERSION = 1
APPLICATION_ID = 0x594F524B  # YORK
DEFAULT_RESERVE = 30 * 1024**3
MAX_SQL_INT = 2**63 - 1
MAX_JSON_BYTES = 1024**2

_SCHEMA = (
    """CREATE TABLE operations (
        id TEXT PRIMARY KEY, request_id TEXT NOT NULL UNIQUE,
        authority_scope TEXT NOT NULL, parameters TEXT NOT NULL,
        requested_bytes INTEGER NOT NULL CHECK(requested_bytes > 0),
        state TEXT NOT NULL CHECK(state IN ('ADMITTED', 'CANCELLED')),
        created_ns INTEGER NOT NULL)""",
    """CREATE TABLE reservations (
        operation_id TEXT PRIMARY KEY REFERENCES operations(id),
        bytes INTEGER NOT NULL CHECK(bytes > 0))""",
    """CREATE TABLE frames (
        id TEXT PRIMARY KEY, operation_id TEXT NOT NULL REFERENCES operations(id),
        camera_id TEXT NOT NULL, capture_context TEXT NOT NULL,
        UNIQUE(id, operation_id))""",
    """CREATE TABLE media (
        id TEXT PRIMARY KEY, operation_id TEXT NOT NULL REFERENCES operations(id),
        frame_id TEXT, kind TEXT NOT NULL CHECK(kind IN ('WORKING','ARCHIVE','CACHE')),
        relative_path TEXT NOT NULL UNIQUE,
        expected_bytes INTEGER NOT NULL CHECK(expected_bytes > 0),
        expected_sha256 TEXT NOT NULL,
        state TEXT NOT NULL CHECK(state = 'PENDING'),
        FOREIGN KEY(frame_id, operation_id) REFERENCES frames(id, operation_id))""",
    """CREATE TABLE media_sources (
        media_id TEXT NOT NULL REFERENCES media(id), source_id TEXT NOT NULL REFERENCES media(id),
        PRIMARY KEY(media_id, source_id), CHECK(media_id <> source_id))""",
    """CREATE TABLE metadata (
        media_id TEXT NOT NULL REFERENCES media(id), revision INTEGER NOT NULL CHECK(revision > 0),
        payload TEXT NOT NULL, created_ns INTEGER NOT NULL,
        PRIMARY KEY(media_id, revision))""",
    "CREATE INDEX frames_operation ON frames(operation_id)",
    "CREATE INDEX media_operation ON media(operation_id)",
)


class CatalogueError(RuntimeError):
    """Storage contract rejected an operation."""


class Conflict(CatalogueError):
    pass


class InsufficientSpace(CatalogueError):
    pass


class InvalidCatalogue(CatalogueError):
    pass


class WriterBusy(CatalogueError):
    pass


def _identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", value):
        raise ValueError("invalid identifier")
    return value


def _uuid(value):
    if not isinstance(value, str):
        raise ValueError("expected canonical UUID4")
    parsed = UUID(value)
    if parsed.version != 4 or str(parsed) != value:
        raise ValueError("expected canonical UUID4")
    return value


def _size(value, *, zero=False):
    if type(value) is not int or not (int(not zero) <= value <= MAX_SQL_INT):
        raise ValueError("invalid byte count")
    return value


def _json(value):
    if not isinstance(value, dict):
        raise ValueError("expected JSON object")
    # Round-trip equality also rejects tuples and non-string object keys.
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    if len(encoded.encode("utf-8")) > MAX_JSON_BYTES or json.loads(encoded) != value:
        raise ValueError("invalid or oversized JSON object")
    return encoded


class Catalogue:
    """One local writer; callers serialize access on its owning thread.

    Root is explicit, must already exist, and must be private to the service.
    Reservations are persisted logical estimates, not filesystem allocation.
    Only B.2 will publish files or issue durable media acknowledgements.
    """

    def __init__(self, root, *, reserve_bytes=DEFAULT_RESERVE):
        self.root = Path(root).resolve(strict=True)
        if not self.root.is_dir():
            raise ValueError("storage root must be a directory")
        self.reserve_bytes = _size(reserve_bytes, zero=True)
        self._lock = None
        self._db = None
        try:
            self._lock = os.open(self.root / ".catalogue.lock",
                                 os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
            try:
                fcntl.flock(self._lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise WriterBusy("catalogue writer already active") from exc
            path = self.root / "catalogue.sqlite3"
            for candidate in (path, Path(str(path) + "-wal"), Path(str(path) + "-shm")):
                if candidate.is_symlink() or (candidate.exists() and not candidate.is_file()):
                    raise InvalidCatalogue("unexpected catalogue file type")
            if not path.exists():
                fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                os.close(fd)
            self._db = sqlite3.connect(path, timeout=1.0, isolation_level=None)
            self._db.row_factory = sqlite3.Row
            self._db.execute("PRAGMA foreign_keys=ON")
            version = self._db.execute("PRAGMA user_version").fetchone()[0]
            application = self._db.execute("PRAGMA application_id").fetchone()[0]
            objects = self._db.execute(
                "SELECT sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'"
            ).fetchall()
            empty = version == application == 0 and not objects
            if not empty and (version != SCHEMA_VERSION or application != APPLICATION_ID):
                raise InvalidCatalogue("unsupported catalogue identity or schema version")
            if not empty and {row[0] for row in objects} != set(_SCHEMA):
                raise InvalidCatalogue("unexpected catalogue schema")
            if self._db.execute("PRAGMA journal_mode=WAL").fetchone()[0] != "wal":
                raise InvalidCatalogue("WAL unavailable")
            self._db.execute("PRAGMA synchronous=FULL")
            self._db.execute("PRAGMA wal_autocheckpoint=1000")
            if empty:
                with self._transaction():
                    for statement in _SCHEMA:
                        self._db.execute(statement)
                    self._db.execute(f"PRAGMA application_id={APPLICATION_ID}")
                    self._db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
        except BaseException:
            self.close()
            raise

    def close(self):
        try:
            if self._db is not None:
                db, self._db = self._db, None
                db.close()
        finally:
            if self._lock is not None:
                fd, self._lock = self._lock, None
                os.close(fd)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    @contextmanager
    def _transaction(self):
        self._db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self._db.commit()
        except BaseException:
            if self._db.in_transaction:
                self._db.rollback()
            raise

    def _one(self, query, args=()):
        row = self._db.execute(query, args).fetchone()
        return dict(row) if row is not None else None

    def capacity(self):
        """Conservative admission: free space minus all unsettled reservations."""
        usage = shutil.disk_usage(self.root)
        if usage.total <= 0 or not 0 <= usage.free <= usage.total:
            raise CatalogueError("unavailable capacity")
        reserved = self._db.execute("SELECT COALESCE(SUM(bytes), 0) FROM reservations").fetchone()[0]
        used = usage.total - usage.free
        pressure = ("CRITICAL" if used * 100 >= usage.total * 90 else
                    "WARNING" if used * 100 >= usage.total * 80 else "NORMAL")
        return {"total_bytes": usage.total, "free_bytes": usage.free,
                "reserved_bytes": reserved, "reserve_bytes": self.reserve_bytes,
                "admissible_bytes": max(0, usage.free - reserved - self.reserve_bytes),
                "pressure": pressure}

    def admit(self, request_id, authority_scope, parameters, expected_bytes):
        """Persist deduplication and reservation before any physical acquisition.

        Scope comes from the future authorized executor, not an untrusted client.
        Only created=True permits the caller to consider new execution.
        A known request never creates a new operation, even after cancellation.
        """
        request_id, authority_scope = _identifier(request_id), _identifier(authority_scope)
        parameters, expected_bytes = _json(parameters), _size(expected_bytes)
        with self._transaction():
            known = self._one("SELECT * FROM operations WHERE request_id=?", (request_id,))
            if known is not None:
                if (known["authority_scope"], known["parameters"], known["requested_bytes"]) != (
                    authority_scope, parameters, expected_bytes
                ):
                    raise Conflict("request identity or arguments conflict")
                return {**known, "created": False}
            if expected_bytes > self.capacity()["admissible_bytes"]:
                raise InsufficientSpace("reservation exceeds available capacity")
            operation_id = str(uuid4())
            self._db.execute("INSERT INTO operations VALUES (?,?,?,?,?,'ADMITTED',?)",
                             (operation_id, request_id, authority_scope, parameters,
                              expected_bytes, time.time_ns()))
            self._db.execute("INSERT INTO reservations VALUES (?,?)", (operation_id, expected_bytes))
            return {**self.operation(operation_id), "created": True}

    def operation(self, operation_id):
        return self._one("SELECT * FROM operations WHERE id=?", (_uuid(operation_id),))

    def _active(self, operation_id):
        row = self.operation(operation_id)
        if row is None or row["state"] != "ADMITTED":
            raise Conflict("operation not admitted")
        return row

    def cancel_unused(self, operation_id, *, confirmed_unstarted):
        """Release only when caller confirms no acquisition began.

        This B.1 helper is restricted to unused operations. Later lifecycle
        reconciliation owns release after a started acquisition.
        """
        if confirmed_unstarted is not True:
            raise Conflict("execution outcome uncertain")
        with self._transaction():
            self._active(operation_id)
            if (self._one("SELECT id FROM frames WHERE operation_id=? LIMIT 1", (operation_id,))
                    or self._one("SELECT id FROM media WHERE operation_id=? LIMIT 1", (operation_id,))):
                raise Conflict("acquired or registered data must be reconciled")
            self._db.execute("UPDATE operations SET state='CANCELLED' WHERE id=?", (operation_id,))
            self._db.execute("DELETE FROM reservations WHERE operation_id=?", (operation_id,))

    def register_frame(self, operation_id, camera_id, capture_context, *, frame_id=None):
        """Record a reported physical exposure. Does not initiate capture."""
        frame_id = str(uuid4()) if frame_id is None else _uuid(frame_id)
        camera_id, context = _identifier(camera_id), _json(capture_context)
        with self._transaction():
            self._active(operation_id)
            known = self._one("SELECT * FROM frames WHERE id=?", (frame_id,))
            if known:
                if (known["operation_id"], known["camera_id"], known["capture_context"]) != (
                    operation_id, camera_id, context
                ):
                    raise Conflict("frame conflict")
            else:
                self._db.execute("INSERT INTO frames VALUES (?,?,?,?)",
                                 (frame_id, operation_id, camera_id, context))
            return frame_id

    def register_media(self, operation_id, *, kind, extension, expected_bytes,
                       sha256, frame_id=None, source_ids=(), media_id=None):
        """Register a pending immutable file identity; no media is written here."""
        media_id = str(uuid4()) if media_id is None else _uuid(media_id)
        if kind not in ("WORKING", "ARCHIVE", "CACHE"):
            raise ValueError("invalid media kind")
        if not isinstance(extension, str) or not re.fullmatch(r"[a-z0-9]{1,10}", extension):
            raise ValueError("invalid extension")
        if not isinstance(sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", sha256):
            raise ValueError("invalid SHA-256")
        expected_bytes = _size(expected_bytes)
        if frame_id is not None:
            _uuid(frame_id)
        sources = tuple(sorted(set(_uuid(s) for s in source_ids)))
        if media_id in sources:
            raise Conflict("self-referencing media")
        path = f"{kind.lower()}/{media_id}.{extension}"
        args = (media_id, operation_id, frame_id, kind, path, expected_bytes, sha256, "PENDING")
        with self._transaction():
            op = self._active(operation_id)
            known = self._one("SELECT * FROM media WHERE id=?", (media_id,))
            if known:
                existing_sources = tuple(r[0] for r in self._db.execute(
                    "SELECT source_id FROM media_sources WHERE media_id=? ORDER BY source_id",
                    (media_id,)))
                if tuple(known.values()) != args or sources != existing_sources:
                    raise Conflict("media identity conflict")
                return known
            registered = self._db.execute(
                "SELECT COALESCE(SUM(expected_bytes),0) FROM media WHERE operation_id=?",
                (operation_id,)).fetchone()[0]
            if expected_bytes > op["requested_bytes"] - registered:
                raise InsufficientSpace("media exceeds operation reservation")
            self._db.execute("INSERT INTO media VALUES (?,?,?,?,?,?,?,?)", args)
            self._db.executemany("INSERT INTO media_sources VALUES (?,?)",
                                 ((media_id, source) for source in sources))
            return self._one("SELECT * FROM media WHERE id=?", (media_id,))

    def append_metadata(self, media_id, payload, *, expected_revision):
        """Append a revision with a compare-and-set fence; revisions are immutable."""
        media_id, payload = _uuid(media_id), _json(payload)
        _size(expected_revision, zero=True)
        with self._transaction():
            current = self._db.execute(
                "SELECT COALESCE(MAX(revision),0) FROM metadata WHERE media_id=?",
                (media_id,)).fetchone()[0]
            if current != expected_revision:
                raise Conflict("metadata revision changed")
            revision = current + 1
            self._db.execute("INSERT INTO metadata VALUES (?,?,?,?)",
                             (media_id, revision, payload, time.time_ns()))
            return revision

    def metadata(self, media_id):
        return [dict(row) for row in self._db.execute(
            "SELECT revision,payload,created_ns FROM metadata WHERE media_id=? ORDER BY revision",
            (_uuid(media_id),))]

    def diagnostics(self):
        return {"schema_version": SCHEMA_VERSION, "capacity": self.capacity(),
                "journal_mode": self._db.execute("PRAGMA journal_mode").fetchone()[0],
                "synchronous": self._db.execute("PRAGMA synchronous").fetchone()[0],
                "foreign_keys": bool(self._db.execute("PRAGMA foreign_keys").fetchone()[0]),
                "pending_media": self._db.execute("SELECT COUNT(*) FROM media").fetchone()[0]}

    def checkpoint(self):
        """Nonblocking WAL checkpoint; returned counters expose incomplete work."""
        return tuple(self._db.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchone())
