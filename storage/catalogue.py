"""Local catalogue, logical capacity admission and durable set accounting."""

from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import time
from uuid import UUID, uuid4

SCHEMA_VERSION = 3  # existing capture/storage baseline
PROCESSING_SCHEMA_VERSION = 4
DIAGNOSTIC_SCHEMA_VERSION = 5  # explicit new root; legacy readers must reject new path semantics
SERVICE_SCHEMA_VERSION = 6  # explicit service root; keeps earlier v5 roots readable, no implicit migration
DEFAULT_MAX_MEDIA = 64
APPLICATION_ID = 0x594F524B  # YORK
DEFAULT_RESERVE = 30 * 1024**3
MAX_SQL_INT = 2**63 - 1
MAX_JSON_BYTES = 1024**2

_SCHEMA_V1 = (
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


# Preserve the exact old schema for explicit migration and fail-closed validation.
_SCHEMA_V2 = tuple(statement.replace(
    "('ADMITTED', 'CANCELLED')", "('ADMITTED', 'SEALED', 'COMMITTED', 'CANCELLED')")
    .replace("CHECK(state = 'PENDING')", "CHECK(state IN ('PENDING','COMMITTED'))")
    for statement in _SCHEMA_V1) + (
    """CREATE TABLE publication_sets (
        operation_id TEXT PRIMARY KEY REFERENCES operations(id),
        members TEXT NOT NULL, sealed_ns INTEGER NOT NULL,
        committed_ns INTEGER)""",
)


_RECOVERY_SCHEMA = (
    """CREATE TABLE storage_session (
        singleton INTEGER PRIMARY KEY CHECK(singleton=1),
        state TEXT NOT NULL CHECK(state IN ('ACTIVE','CLEAN_SHUTDOWN')),
        updated_ns INTEGER NOT NULL)""",
    """CREATE TABLE media_availability (
        media_id TEXT PRIMARY KEY REFERENCES media(id),
        status TEXT NOT NULL CHECK(status IN ('VERIFIED','MISSING','CORRUPT','IO_ERROR')),
        checked_ns INTEGER NOT NULL, detail TEXT NOT NULL)""",
    """CREATE TABLE unsettled_commits (
        operation_id TEXT PRIMARY KEY REFERENCES publication_sets(operation_id))""",
    """CREATE TABLE recovery_reports (
        mode TEXT PRIMARY KEY CHECK(mode IN ('STARTUP','FULL_AUDIT')),
        checked_ns INTEGER NOT NULL, complete INTEGER NOT NULL CHECK(complete IN (0,1)),
        payload TEXT NOT NULL)""",
    "CREATE INDEX operations_state_id ON operations(state,id)",
    "CREATE INDEX media_operation_id ON media(operation_id,id)",
    "CREATE INDEX media_state_id ON media(state,id)",
)
_SCHEMA = _SCHEMA_V2 + _RECOVERY_SCHEMA

# Explicit opt-in additive migration for the isolated offline processing queue.
_PROCESSING_SCHEMA = (
    """CREATE TABLE processing_control (
        singleton INTEGER PRIMARY KEY CHECK(singleton=1),
        mode TEXT NOT NULL CHECK(mode IN ('PAUSED','RUNNING')))""",
    """CREATE TABLE processing_jobs (
        sequence INTEGER PRIMARY KEY,
        request_id TEXT NOT NULL UNIQUE,
        original_id TEXT NOT NULL REFERENCES media(id),
        metadata_id TEXT NOT NULL REFERENCES media(id),
        parameters TEXT NOT NULL,
        state TEXT NOT NULL CHECK(state IN ('QUEUED','PROCESSING','COMPLETED','FAILED')),
        operation_id TEXT REFERENCES operations(id),
        attempts INTEGER NOT NULL CHECK(attempts >= 0),
        updated_ns INTEGER NOT NULL,
        error TEXT NOT NULL CHECK(length(error) <= 1024),
        CHECK(original_id <> metadata_id),
        CHECK((state='COMPLETED') = (operation_id IS NOT NULL)))""",
    "CREATE INDEX processing_state_sequence ON processing_jobs(state,sequence)",
    "CREATE UNIQUE INDEX processing_one_active ON processing_jobs(state) WHERE state='PROCESSING'",
)
_SCHEMA_V4 = _SCHEMA + _PROCESSING_SCHEMA
_SERVICE_SCHEMA = _SCHEMA + (
    """CREATE TABLE operation_resolutions (
        operation_id TEXT PRIMARY KEY REFERENCES operations(id),
        disposition TEXT NOT NULL CHECK(disposition IN ('CONFIRMED_UNSTARTED','ABANDONED_EVIDENCE_RETAINED')),
        actor TEXT NOT NULL, reason TEXT NOT NULL, evidence TEXT NOT NULL,
        created_ns INTEGER NOT NULL)""",
)
_READABLE_SCHEMAS = {SCHEMA_VERSION: _SCHEMA, PROCESSING_SCHEMA_VERSION: _SCHEMA_V4,
                     DIAGNOSTIC_SCHEMA_VERSION: _SCHEMA, SERVICE_SCHEMA_VERSION: _SERVICE_SCHEMA}
DIAGNOSTIC_VERSIONS = (DIAGNOSTIC_SCHEMA_VERSION, SERVICE_SCHEMA_VERSION)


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


def _diagnostic_camera(value):
    return isinstance(value, str) and re.fullmatch(r"CAM(?:0[1-9]|[1-9][0-9])", value) is not None


def _diagnostic_date(camera_id, context):
    """Derive a stable UTC capture date, never the date of the write/retry."""
    if context.get("material_purpose") != "TEST":
        return None
    if not _diagnostic_camera(camera_id) or "mission_id" not in context or context["mission_id"] is not None:
        raise ValueError("invalid diagnostic capture identity")
    timestamp = _size(context.get("acquired_host_realtime_ns"))
    return datetime.fromtimestamp(timestamp // 1_000_000_000, timezone.utc).date().isoformat()


def _media_location(kind, media_id, extension, frame=None, *, diagnostic_layout=False):
    """Single canonical path rule for registration, publication and read/recovery.

    Frame is the immutable Catalogue record, never a caller-provided path.
    """
    _uuid(media_id)
    if kind not in ("WORKING", "ARCHIVE", "CACHE"):
        raise ValueError("invalid media kind")
    if not isinstance(extension, str) or not re.fullmatch(r"[a-z0-9]{1,10}", extension):
        raise ValueError("invalid extension")
    if frame is not None and diagnostic_layout:
        context = json.loads(frame["capture_context"])
        if _json(context) != frame["capture_context"]:
            raise ValueError("invalid capture context")
        day = _diagnostic_date(frame["camera_id"], context)
        if day is not None:
            if kind == "ARCHIVE":
                raise ValueError("diagnostic material is not a mission archive")
            return (f"TEST/{day}/{frame['camera_id']}",
                    f"{_uuid(frame['id'])}_{media_id}.{extension}")
    return kind.lower(), f"{media_id}.{extension}"


def _capacity_values(total, free, reserved, reserve):
    if total <= 0 or not 0 <= free <= total or reserved < 0:
        raise CatalogueError("unavailable capacity")
    used = total - free
    pressure = ("CRITICAL" if used * 100 >= total * 90 else
                "WARNING" if used * 100 >= total * 80 else "NORMAL")
    return {"total_bytes": total, "free_bytes": free, "reserved_bytes": reserved,
            "reserve_bytes": reserve, "admissible_bytes": max(0, free - reserved - reserve),
            "pressure": pressure}


class Catalogue:
    """One local writer; callers serialize access on its owning thread.

    Root is explicit, must already exist, and must be private to the service.
    Reservations are persisted logical estimates, not filesystem allocation.
    Publication owns filesystem verification and the durable set ACK.
    """

    def __init__(self, root, *, reserve_bytes=DEFAULT_RESERVE,
                 max_media_per_operation=DEFAULT_MAX_MEDIA, migrate_v1=False, migrate_v2=False,
                 migrate_v3=False, diagnostic_layout=False, service_layout=False):
        if type(diagnostic_layout) is not bool or type(service_layout) is not bool:
            raise ValueError("explicit catalogue layout required")
        diagnostic_layout = diagnostic_layout or service_layout
        if diagnostic_layout and (migrate_v1 or migrate_v2 or migrate_v3):
            raise ValueError("diagnostic layout requires its own explicitly initialized root")
        self.root = Path(root).resolve(strict=True)
        if not self.root.is_dir():
            raise ValueError("storage root must be a directory")
        self.reserve_bytes = _size(reserve_bytes, zero=True)
        self.max_media_per_operation = _size(max_media_per_operation)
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
            if empty and diagnostic_layout:
                # An absent/empty database in a populated data directory is
                # not a new environment. Never silently adopt orphaned data.
                allowed = {".catalogue.lock", "catalogue.sqlite3",
                           "catalogue.sqlite3-wal", "catalogue.sqlite3-shm"}
                with os.scandir(self.root) as entries:
                    if any(entry.name not in allowed for entry in entries):
                        raise InvalidCatalogue("diagnostic root contains unindexed data")
            # New path semantics are incompatible with previous writer/recovery
            # versions. Never migrate an existing BENCH root or open a new root
            # with a legacy-mode writer merely because the SQL shape matches.
            if not empty and (diagnostic_layout != (version in DIAGNOSTIC_VERSIONS)
                              or service_layout != (version == SERVICE_SCHEMA_VERSION)):
                raise InvalidCatalogue("explicit compatible diagnostic layout required")
            upgrade_v1 = version == 1 and application == APPLICATION_ID and migrate_v1 is True
            upgrade_v2 = version == 2 and application == APPLICATION_ID and migrate_v2 is True
            upgrade_v3 = version == SCHEMA_VERSION and application == APPLICATION_ID and migrate_v3 is True
            if not empty and not (upgrade_v1 or upgrade_v2) and (
                    version not in _READABLE_SCHEMAS or application != APPLICATION_ID):
                raise InvalidCatalogue("unsupported catalogue identity or schema version")
            expected_schema = (_SCHEMA_V1 if upgrade_v1 else _SCHEMA_V2 if upgrade_v2
                               else _READABLE_SCHEMAS.get(version, _SCHEMA))
            if not empty and {row[0] for row in objects} != set(expected_schema):
                raise InvalidCatalogue("unexpected catalogue schema")
            if self._db.execute("PRAGMA journal_mode=WAL").fetchone()[0] != "wal":
                raise InvalidCatalogue("WAL unavailable")
            self._db.execute("PRAGMA synchronous=FULL")
            self._db.execute("PRAGMA wal_autocheckpoint=1000")
            if empty:
                with self._transaction():
                    for statement in (_SERVICE_SCHEMA if service_layout else _SCHEMA):
                        self._db.execute(statement)
                    self._db.execute(f"PRAGMA application_id={APPLICATION_ID}")
                    new_version = (SERVICE_SCHEMA_VERSION if service_layout else
                                   DIAGNOSTIC_SCHEMA_VERSION if diagnostic_layout else SCHEMA_VERSION)
                    self._db.execute(f"PRAGMA user_version={new_version}")
            elif upgrade_v1:
                self._migrate_v1()
            elif upgrade_v2:
                with self._transaction():
                    for statement in _RECOVERY_SCHEMA:
                        self._db.execute(statement)
                    if self._db.execute("PRAGMA foreign_key_check").fetchone() is not None:
                        raise InvalidCatalogue("migration foreign key failure")
                    self._db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            elif upgrade_v3:
                with self._transaction():
                    for statement in _PROCESSING_SCHEMA:
                        self._db.execute(statement)
                    self._db.execute("INSERT INTO processing_control VALUES (1,'PAUSED')")
                    if self._db.execute("PRAGMA foreign_key_check").fetchone() is not None:
                        raise InvalidCatalogue("migration foreign key failure")
                    self._db.execute(f"PRAGMA user_version={PROCESSING_SCHEMA_VERSION}")
            self.schema_version = self._db.execute("PRAGMA user_version").fetchone()[0]
            self.diagnostic_layout = diagnostic_layout
            self.service_layout = service_layout
            prior = self._one("SELECT state FROM storage_session WHERE singleton=1")
            self.previous_shutdown = prior["state"] if prior else "UNKNOWN"
            self._startup_recovered = (self.previous_shutdown == "CLEAN_SHUTDOWN"
                                       and not self._one("SELECT operation_id FROM unsettled_commits LIMIT 1")
                                       and self.next_operation("ADMITTED") is None
                                       and self.next_operation("SEALED") is None)
            self._recovery_active = False
            with self._transaction():
                self._db.execute("INSERT OR REPLACE INTO storage_session VALUES (1,'ACTIVE',?)",
                                 (time.time_ns(),))
            self.sync_root()
        except BaseException:
            self.close()
            raise

    def _migrate_v1(self):
        """Explicit transactional upgrade; retain IDs, metadata and reservations.

        Rename the old FK graph, rebuild the canonical graph, copy in dependency
        order, then drop the old graph in reverse order. No FK disabling.
        """
        tables = ("operations", "reservations", "frames", "media", "media_sources", "metadata")
        with self._transaction():
            for table in tables:
                self._db.execute(f"ALTER TABLE {table} RENAME TO old_{table}")
            for index in ("frames_operation", "media_operation"):
                self._db.execute(f"DROP INDEX {index}")
            for statement in _SCHEMA:
                self._db.execute(statement)
            for table in tables:
                self._db.execute(f"INSERT INTO {table} SELECT * FROM old_{table}")
            for table in reversed(tables):
                self._db.execute(f"DROP TABLE old_{table}")
            if self._db.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise InvalidCatalogue("migration foreign key failure")
            self._db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")

    def sync_root(self):
        fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    @property
    def needs_startup_recovery(self):
        return not self._startup_recovered

    def _startup_recovery_complete(self):
        self._startup_recovered = True

    def clean_shutdown(self):
        """Close owner after a confirmed drain, not merely a shutdown request.

        Refuse a clean marker if recovery or any operation is still unsettled.
        This does not control OS power; an incomplete shutdown retains ACTIVE.
        """
        if self._recovery_active:
            raise Conflict("close recovery iterator before shutdown")
        try:
            if (self.needs_startup_recovery
                    or self.next_operation("ADMITTED") is not None
                    or self.next_operation("SEALED") is not None
                    or self._one("SELECT operation_id FROM unsettled_commits LIMIT 1")):
                return False
            if self.schema_version == PROCESSING_SCHEMA_VERSION and (
                    self._one("SELECT mode FROM processing_control WHERE singleton=1") != {"mode": "PAUSED"}
                    or self._one("SELECT sequence FROM processing_jobs WHERE state='PROCESSING' LIMIT 1")):
                return False
            checkpoint = self.checkpoint()
            if checkpoint[0] or checkpoint[1] != checkpoint[2]:
                return False
            self.sync_root()
            # Prior media and catalogue writes have been synced. No mutating
            # call may follow this final marker; close while still owning lock.
            with self._transaction():
                self._db.execute("UPDATE storage_session SET state='CLEAN_SHUTDOWN', updated_ns=?",
                                 (time.time_ns(),))
            return True
        finally:
            self.close()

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
        reserved = self._db.execute("SELECT COALESCE(SUM(bytes), 0) FROM reservations").fetchone()[0]
        return _capacity_values(usage.total, usage.free, reserved, self.reserve_bytes)

    def admit(self, request_id, authority_scope, parameters, expected_bytes, *, max_unsettled=None):
        """Persist deduplication and reservation before any physical acquisition.

        Scope comes from the future authorized executor, not an untrusted client.
        Only created=True permits the caller to consider new execution.
        A known request never creates a new operation, even after cancellation.
        """
        request_id, authority_scope = _identifier(request_id), _identifier(authority_scope)
        parameters, expected_bytes = _json(parameters), _size(expected_bytes)
        if max_unsettled is not None:
            _size(max_unsettled)
        with self._transaction():
            known = self._one("SELECT * FROM operations WHERE request_id=?", (request_id,))
            if known is not None:
                if (known["authority_scope"], known["parameters"], known["requested_bytes"]) != (
                    authority_scope, parameters, expected_bytes
                ):
                    raise Conflict("request identity or arguments conflict")
                return {**known, "created": False}
            if max_unsettled is not None and self.unsettled_count() >= max_unsettled:
                raise WriterBusy("unsettled operation limit reached")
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

    def operation_by_request(self, request_id):
        """Indexed owner-thread observation; never creates or reserves an operation."""
        return self._one("SELECT * FROM operations WHERE request_id=?", (_identifier(request_id),))

    def unsettled_count(self):
        return self._db.execute("""SELECT
            (SELECT COUNT(*) FROM reservations) + (SELECT COUNT(*) FROM unsettled_commits)""").fetchone()[0]

    def resolution(self, operation_id):
        _uuid(operation_id)
        if not self.service_layout:
            return None
        return self._one("SELECT * FROM operation_resolutions WHERE operation_id=?", (operation_id,))

    def require_unresolved(self, operation_id):
        if self.resolution(operation_id) is not None:
            raise Conflict("operation has a terminal resolution; evidence retained")

    def _resolution_args(self, operation_id, disposition, actor, reason, evidence):
        if not self.service_layout:
            raise Conflict("explicit service catalogue required")
        _uuid(operation_id)
        _identifier(actor)
        if not isinstance(reason, str) or not reason.strip() or len(reason) > 256:
            raise ValueError("bounded resolution reason required")
        if not isinstance(evidence, dict) or not evidence:
            raise ValueError("explicit resolution evidence required")
        return (operation_id, disposition, actor, reason, _json(evidence))

    def _same_resolution(self, args):
        row = self.resolution(args[0])
        if row is None:
            return False
        if tuple(row.values())[:-1] != args:
            raise Conflict("terminal resolution is immutable")
        return True

    def resolve_abandoned(self, operation_id, *, actor, reason, evidence):
        """Owner-thread terminal disposition; never a camera/remote command.

        Calling policy must independently authenticate maintenance authority.
        No live API grants this right. Retain all files, metadata and original
        operation state; release logical reservation only after this explicit
        durable decision. A committed, unsettled receipt must still reconcile.
        """
        args = self._resolution_args(operation_id, "ABANDONED_EVIDENCE_RETAINED",
                                     actor, reason, evidence)
        with self._transaction():
            if self._same_resolution(args):
                return self.resolution(operation_id)
            operation = self.operation(operation_id)
            if operation is None or operation["state"] not in ("ADMITTED", "SEALED"):
                raise Conflict("only incomplete noncommitted operations may be abandoned")
            self._db.execute("INSERT INTO operation_resolutions VALUES (?,?,?,?,?,?)",
                             (*args, time.time_ns()))
            if self._db.execute("DELETE FROM reservations WHERE operation_id=?", (operation_id,)).rowcount != 1:
                raise Conflict("reservation missing")
            return self.resolution(operation_id)

    def settled_receipt(self, operation_id):
        """Historical ACK only after the root-sync fence has settled.

        Not a current file-availability check; no archive scan or write.
        """
        row = self._one("""SELECT s.* FROM publication_sets s JOIN operations o ON o.id=s.operation_id
            WHERE o.id=? AND o.state='COMMITTED' AND s.committed_ns IS NOT NULL
            AND NOT EXISTS (SELECT 1 FROM unsettled_commits u WHERE u.operation_id=o.id)""",
            (_uuid(operation_id),))
        if row is None:
            return None
        return {"operation_id": operation_id, "members": json.loads(row["members"]),
                "committed_ns": row["committed_ns"]}

    def _active(self, operation_id):
        self.require_unresolved(operation_id)
        row = self.operation(operation_id)
        if row is None or row["state"] != "ADMITTED":
            raise Conflict("operation not admitted")
        return row

    def cancel_unused(self, operation_id, *, confirmed_unstarted, actor=None, reason=None, evidence=None):
        """Release only when caller confirms no acquisition began.

        This B.1 helper is restricted to unused operations. Later lifecycle
        reconciliation owns release after a started acquisition.
        """
        if confirmed_unstarted is not True:
            raise Conflict("execution outcome uncertain")
        args = None
        if self.service_layout:
            # The trusted executor supplies positive proof, not an inference
            # from an empty Catalogue. The production authority fence is R03.C.
            if not isinstance(evidence, dict) or evidence.get("kind") != "CONFIRMED_UNSTARTED":
                raise Conflict("explicit unstarted evidence required")
            _uuid(evidence.get("executor_generation"))
            args = self._resolution_args(operation_id, "CONFIRMED_UNSTARTED", actor, reason, evidence)
        with self._transaction():
            if args is not None and self._same_resolution(args):
                return
            self._active(operation_id)
            if args is not None and evidence.get("request_id") != self.operation(operation_id)["request_id"]:
                raise Conflict("unstarted evidence does not match request")
            if (self._one("SELECT id FROM frames WHERE operation_id=? LIMIT 1", (operation_id,))
                    or self._one("SELECT id FROM media WHERE operation_id=? LIMIT 1", (operation_id,))):
                raise Conflict("acquired or registered data must be reconciled")
            self._db.execute("UPDATE operations SET state='CANCELLED' WHERE id=?", (operation_id,))
            removed = self._db.execute("DELETE FROM reservations WHERE operation_id=?", (operation_id,))
            if self.service_layout and removed.rowcount != 1:
                raise Conflict("reservation missing")
            if args is not None:
                self._db.execute("INSERT INTO operation_resolutions VALUES (?,?,?,?,?,?)",
                                 (*args, time.time_ns()))

    def register_frame(self, operation_id, camera_id, capture_context, *, frame_id=None):
        """Record a reported physical exposure. Does not initiate capture."""
        frame_id = str(uuid4()) if frame_id is None else _uuid(frame_id)
        camera_id, context = _identifier(camera_id), _json(capture_context)
        if _diagnostic_date(camera_id, capture_context) is not None and not self.diagnostic_layout:
            raise ValueError("diagnostic capture requires explicit diagnostic layout")
        with self._transaction():
            _uuid(operation_id)
            self.require_unresolved(operation_id)
            known = self._one("SELECT * FROM frames WHERE id=?", (frame_id,))
            if known:
                if (known["operation_id"], known["camera_id"], known["capture_context"]) != (
                    operation_id, camera_id, context
                ):
                    raise Conflict("frame conflict")
            else:
                self._active(operation_id)
                self._db.execute("INSERT INTO frames VALUES (?,?,?,?)",
                                 (frame_id, operation_id, camera_id, context))
            return frame_id

    def frame(self, frame_id):
        return self._one("SELECT * FROM frames WHERE id=?", (_uuid(frame_id),))

    def next_frame(self, operation_id, after=""):
        return self._one("SELECT * FROM frames WHERE operation_id=? AND id>? ORDER BY id LIMIT 1",
                         (_uuid(operation_id), after))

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
        with self._transaction():
            _uuid(operation_id)
            self.require_unresolved(operation_id)
            frame = self.frame(frame_id) if frame_id is not None and self.diagnostic_layout else None
            if self.diagnostic_layout and frame_id is not None and (
                    frame is None or frame["operation_id"] != operation_id):
                raise sqlite3.IntegrityError("frame operation mismatch")
            directory, name = _media_location(kind, media_id, extension, frame,
                                              diagnostic_layout=self.diagnostic_layout)
            path = f"{directory}/{name}"
            args = (media_id, operation_id, frame_id, kind, path, expected_bytes, sha256, "PENDING")
            known = self.media(media_id)
            if known:
                existing_sources = tuple(r[0] for r in self._db.execute(
                    "SELECT source_id FROM media_sources WHERE media_id=? ORDER BY source_id",
                    (media_id,)))
                if tuple(known.values())[:-1] != args[:-1] or sources != existing_sources:
                    raise Conflict("media identity conflict")
                return known
            op = self._active(operation_id)
            if self._db.execute("SELECT COUNT(*) FROM media WHERE operation_id=?",
                                (operation_id,)).fetchone()[0] >= self.max_media_per_operation:
                raise Conflict("media count limit exceeded")
            registered = self._db.execute(
                "SELECT COALESCE(SUM(expected_bytes),0) FROM media WHERE operation_id=?",
                (operation_id,)).fetchone()[0]
            if expected_bytes > op["requested_bytes"] - registered:
                raise InsufficientSpace("media exceeds operation reservation")
            self._db.execute("INSERT INTO media VALUES (?,?,?,?,?,?,?,?)", args)
            self._db.executemany("INSERT INTO media_sources VALUES (?,?)",
                                 ((media_id, source) for source in sources))
            return self._one("SELECT * FROM media WHERE id=?", (media_id,))

    def media(self, media_id):
        return self._one("SELECT * FROM media WHERE id=?", (_uuid(media_id),))

    def availability(self, media_id):
        row = self.media(media_id)
        if row is None:
            raise Conflict("unknown media")
        return self._one("SELECT * FROM media_availability WHERE media_id=?", (media_id,)) or {
            "media_id": media_id, "status": "UNVERIFIED", "checked_ns": None, "detail": ""}

    def record_availability(self, media_id, status, detail=""):
        _uuid(media_id)
        if status not in ("VERIFIED", "MISSING", "CORRUPT", "IO_ERROR"):
            raise ValueError("invalid availability state")
        if not isinstance(detail, str) or len(detail) > 256:
            raise ValueError("invalid availability detail")
        with self._transaction():
            self._db.execute("INSERT OR REPLACE INTO media_availability VALUES (?,?,?,?)",
                             (media_id, status, time.time_ns(), detail))

    def record_recovery_report(self, mode, complete, counts, samples):
        if mode not in ("STARTUP", "FULL_AUDIT") or type(complete) is not bool:
            raise ValueError("invalid recovery report")
        payload = _json({"counts": counts, "samples": samples})
        with self._transaction():
            self._db.execute("INSERT OR REPLACE INTO recovery_reports VALUES (?,?,?,?)",
                             (mode, time.time_ns(), int(complete), payload))

    def recovery_report(self, mode):
        row = self._one("SELECT * FROM recovery_reports WHERE mode=?", (mode,))
        return None if row is None else {
            "mode": row["mode"], "checked_ns": row["checked_ns"], "complete": bool(row["complete"]),
            **json.loads(row["payload"])}

    def next_operation(self, state, after=""):
        exclusion = (" AND NOT EXISTS (SELECT 1 FROM operation_resolutions r WHERE r.operation_id=operations.id)"
                     if self.service_layout else "")
        return self._one("SELECT * FROM operations WHERE state=? AND id>?" + exclusion + " ORDER BY id LIMIT 1",
                         (state, after))

    def next_unsettled(self, after=""):
        return self._one("SELECT operation_id FROM unsettled_commits WHERE operation_id>? "
                         "ORDER BY operation_id LIMIT 1", (after,))

    def next_media(self, after="", *, operation_id=None):
        if operation_id is None:
            return self._one("SELECT * FROM media WHERE id>? ORDER BY id LIMIT 1", (after,))
        return self._one("SELECT * FROM media WHERE operation_id=? AND id>? ORDER BY id LIMIT 1",
                         (_uuid(operation_id), after))

    def set_record(self, operation_id):
        return self._one("SELECT * FROM publication_sets WHERE operation_id=?", (_uuid(operation_id),))

    def media_by_path(self, relative_path):
        return self._one("SELECT * FROM media WHERE relative_path=?", (relative_path,))

    def _confirm_root_sync(self, operation_id):
        with self._transaction():
            self._db.execute("DELETE FROM unsettled_commits WHERE operation_id=?", (_uuid(operation_id),))

    def check_write_capacity(self, media_id):
        """Protect the floor and other reservations, without counting this write twice."""
        row = self.media(media_id)
        if row is None:
            raise Conflict("unknown media")
        reservation = self._one("SELECT bytes FROM reservations WHERE operation_id=?",
                                (row["operation_id"],))
        if reservation is None or row["state"] != "PENDING":
            raise Conflict("no active reservation")
        capacity = self.capacity()
        other = capacity["reserved_bytes"] - reservation["bytes"]
        if row["expected_bytes"] > capacity["free_bytes"] - other - self.reserve_bytes:
            raise InsufficientSpace("write would exceed available capacity")

    def seal_set(self, operation_id, media_ids):
        """Freeze the caller-declared complete set and its metadata revisions.

        The coordinator, not storage, determines intended exposure completeness.
        Every registered frame must have at least one member and every member a
        metadata revision. A seal is not a storage ACK.
        """
        _uuid(operation_id)
        if not isinstance(media_ids, (list, tuple)) or not media_ids:
            raise ValueError("nonempty explicit media list required")
        ids = sorted(_uuid(value) for value in media_ids)
        if len(set(ids)) != len(ids):
            raise Conflict("duplicate media identity")
        with self._transaction():
            self.require_unresolved(operation_id)
            known = self._one("SELECT * FROM publication_sets WHERE operation_id=?", (operation_id,))
            if known is not None:
                if ids != sorted(json.loads(known["members"])):
                    raise Conflict("sealed set mismatch")
                return dict(known)
            self._active(operation_id)
            if len(ids) > self.max_media_per_operation:
                raise Conflict("media count limit exceeded")
            rows = self._db.execute(
                """SELECT m.id, m.frame_id, COALESCE(MAX(md.revision),0) AS revision
                FROM media m LEFT JOIN metadata md ON md.media_id=m.id
                WHERE m.operation_id=? GROUP BY m.id ORDER BY m.id""", (operation_id,)).fetchall()
            if ids != [row["id"] for row in rows] or any(not row["revision"] for row in rows):
                raise Conflict("set membership or metadata incomplete")
            frames = {row[0] for row in self._db.execute(
                "SELECT id FROM frames WHERE operation_id=?", (operation_id,))}
            if not frames.issubset({row["frame_id"] for row in rows}):
                raise Conflict("registered frame without media")
            members = _json({row["id"]: row["revision"] for row in rows})
            self._db.execute("INSERT INTO publication_sets VALUES (?,?,?,NULL)",
                             (operation_id, members, time.time_ns()))
            self._db.execute("UPDATE operations SET state='SEALED' WHERE id=?", (operation_id,))
            return self._one("SELECT * FROM publication_sets WHERE operation_id=?", (operation_id,))

    def _commit_verified_set(self, operation_id, seal):
        """Internal publication boundary: caller has verified and synced every file."""
        with self._transaction():
            self.require_unresolved(operation_id)
            known = self._one("SELECT * FROM publication_sets WHERE operation_id=?", (operation_id,))
            if known is None or known != seal:
                raise Conflict("publication seal changed")
            if known["committed_ns"] is None:
                row = self.operation(operation_id)
                if row["state"] != "SEALED":
                    raise Conflict("operation not sealed")
                self._db.execute("UPDATE media SET state='COMMITTED' WHERE operation_id=?",
                                 (operation_id,))
                self._db.execute("UPDATE operations SET state='COMMITTED' WHERE id=?", (operation_id,))
                self._db.execute("UPDATE publication_sets SET committed_ns=? WHERE operation_id=?",
                                 (time.time_ns(), operation_id))
                if self._db.execute("DELETE FROM reservations WHERE operation_id=?",
                                    (operation_id,)).rowcount != 1:
                    raise Conflict("reservation missing")
                self._db.execute("INSERT INTO unsettled_commits VALUES (?)", (operation_id,))
                known = self._one("SELECT * FROM publication_sets WHERE operation_id=?", (operation_id,))
            # Record verified availability in the set transaction, not one
            # extra SQLite FULL-sync transaction per acquired file.
            self._db.execute("""INSERT OR REPLACE INTO media_availability
                                SELECT id,'VERIFIED',?,'' FROM media WHERE operation_id=?""",
                             (time.time_ns(), operation_id))
            return {"operation_id": operation_id,
                    "members": json.loads(known["members"]),
                    "committed_ns": known["committed_ns"]}

    def append_metadata(self, media_id, payload, *, expected_revision):
        """Append a revision with a compare-and-set fence; revisions are immutable."""
        media_id, payload = _uuid(media_id), _json(payload)
        _size(expected_revision, zero=True)
        with self._transaction():
            row = self.media(media_id)
            if row is not None:
                self.require_unresolved(row["operation_id"])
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
        return {"schema_version": self.schema_version, "capacity": self.capacity(),
                "previous_shutdown": self.previous_shutdown,
                "startup_recovery_required": self.needs_startup_recovery,
                "unsettled_commits": self._db.execute("SELECT COUNT(*) FROM unsettled_commits").fetchone()[0],
                "journal_mode": self._db.execute("PRAGMA journal_mode").fetchone()[0],
                "synchronous": self._db.execute("PRAGMA synchronous").fetchone()[0],
                "foreign_keys": bool(self._db.execute("PRAGMA foreign_keys").fetchone()[0]),
                "pending_media": self._db.execute("SELECT COUNT(*) FROM media WHERE state='PENDING'").fetchone()[0]}

    def checkpoint(self):
        """Nonblocking WAL checkpoint; returned counters expose incomplete work."""
        return tuple(self._db.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchone())
