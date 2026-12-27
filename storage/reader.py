"""Read-only Media ID access to the existing durable catalogue and files.

No writer lock, state mutation, recovery, authorization or image processing.
The trusted local caller selects a private service root; HTTP never supplies
a filesystem path. A recorded verification is historical, not a fresh hash.
"""

from contextlib import ExitStack, closing, contextmanager
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import sqlite3
import stat

from storage.catalogue import (APPLICATION_ID, DIAGNOSTIC_VERSIONS, SERVICE_SCHEMA_VERSION,
                               MAX_JSON_BYTES, CatalogueError, _READABLE_SCHEMAS,
                               _capacity_values, _diagnostic_date, _identifier, _json, _size, _uuid)
from storage.publication import CHUNK_BYTES, IntegrityError, _managed_directory, _identity, _names


class MediaReadError(RuntimeError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class MediaRecord:
    media_id: str
    operation_id: str
    frame_id: str | None
    camera_id: str | None
    kind: str
    extension: str
    expected_bytes: int
    expected_sha256: str
    committed_ns: int
    sealed_metadata_revision: int
    metadata_revision: int
    metadata: dict
    capture_context: dict | None
    availability: str
    availability_checked_ns: int | None


def _object(value):
    # The writer stores bounded canonical JSON. A malformed record is not
    # authority or evidence, and must not be silently repaired by a reader.
    if not isinstance(value, str) or len(value.encode("utf-8")) > MAX_JSON_BYTES:
        raise ValueError("invalid JSON")
    result = json.loads(value)
    if _json(result) != value:
        raise ValueError("noncanonical JSON")
    return result


def _node(info):
    return info.st_dev, info.st_ino


def _private_directory(info):
    return (stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()
            and stat.S_IMODE(info.st_mode) == 0o700)


class MediaReader:
    """Short independent WAL read transactions; no SQLite connection in a stream.

    Same service UID and cooperative immutable files are the trust boundary.
    A root replacement requires explicit construction of a different reader.
    """

    def __init__(self, root):
        self.root = Path(root).expanduser().absolute()
        try:
            info = self.root.lstat()
            if self.root.resolve(strict=True) != self.root or not _private_directory(info):
                raise MediaReadError("CATALOGUE_INVALID")
            self._root_node = _node(info)
        except OSError as exc:
            raise MediaReadError("CATALOGUE_UNAVAILABLE") from exc

    def _check_root(self, fd):
        info = os.fstat(fd)
        current = self.root.lstat()
        if (not _private_directory(info) or not _private_directory(current)
                or _node(info) != self._root_node or _node(current) != self._root_node):
            raise MediaReadError("CATALOGUE_INVALID")

    @contextmanager
    def _open_root(self):
        try:
            fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        except OSError as exc:
            raise MediaReadError("CATALOGUE_UNAVAILABLE") from exc
        try:
            try:
                self._check_root(fd)
            except OSError as exc:
                raise MediaReadError("CATALOGUE_UNAVAILABLE") from exc
            yield fd
        finally:
            os.close(fd)

    @staticmethod
    def _check_database_files(root_fd):
        root_info = os.fstat(root_fd)
        identity = None
        for name in ("catalogue.sqlite3", "catalogue.sqlite3-wal", "catalogue.sqlite3-shm"):
            try:
                info = os.stat(name, dir_fd=root_fd, follow_symlinks=False)
            except FileNotFoundError:
                if name == "catalogue.sqlite3":
                    raise MediaReadError("CATALOGUE_UNAVAILABLE")
                continue
            if (not stat.S_ISREG(info.st_mode) or info.st_dev != root_info.st_dev
                    or info.st_uid != os.getuid()):
                raise MediaReadError("CATALOGUE_INVALID")
            if name == "catalogue.sqlite3":
                identity = _node(info)
        return identity

    @contextmanager
    def _snapshot(self, root_fd):
        try:
            self._check_root(root_fd)
            identity = self._check_database_files(root_fd)
            uri = (self.root / "catalogue.sqlite3").as_uri() + "?mode=ro"
            with closing(sqlite3.connect(uri, uri=True, timeout=1.0, isolation_level=None)) as db:
                db.row_factory = sqlite3.Row
                db.execute("PRAGMA query_only=ON")
                db.execute("PRAGMA trusted_schema=OFF")
                db.execute("BEGIN")
                # Same schema identity as the sole writer; no migration or DDL.
                version = db.execute("PRAGMA user_version").fetchone()[0]
                application = db.execute("PRAGMA application_id").fetchone()[0]
                schema = _READABLE_SCHEMAS.get(version)
                if schema is None:
                    raise MediaReadError("CATALOGUE_INVALID")
                objects = db.execute(
                    "SELECT sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' LIMIT ?",
                    (len(schema) + 1,)).fetchall()
                if (application != APPLICATION_ID
                        or len(objects) != len(schema)
                        or {row[0] for row in objects} != set(schema)
                        or db.execute("PRAGMA journal_mode").fetchone()[0] != "wal"):
                    raise MediaReadError("CATALOGUE_INVALID")
                yield db, version
                # Same read snapshot; release it before any streaming or user wait.
                db.execute("ROLLBACK")
                self._check_root(root_fd)
                if self._check_database_files(root_fd) != identity:
                    raise MediaReadError("CATALOGUE_INVALID")
        except MediaReadError:
            raise
        except (ValueError, TypeError, AttributeError, KeyError, IntegrityError, RecursionError, OverflowError) as exc:
            raise MediaReadError("CATALOGUE_INVALID") from exc
        except (OSError, sqlite3.Error, CatalogueError) as exc:
            raise MediaReadError("CATALOGUE_UNAVAILABLE") from exc

    def _record(self, root_fd, media_id):
        try:
            _uuid(media_id)
        except (ValueError, TypeError, AttributeError) as exc:
            raise MediaReadError("INVALID_MEDIA_ID") from exc
        with self._snapshot(root_fd) as (db, version):
            row = db.execute("""
                SELECT m.*, o.state AS operation_state, s.committed_ns,
                       CASE WHEN length(CAST(s.members AS BLOB)) <= ? THEN s.members END AS members,
                       u.operation_id AS unsettled, r.operation_id AS reserved,
                       a.status AS availability, a.checked_ns AS checked_ns,
                       f.camera_id, f.operation_id AS frame_operation,
                       CASE WHEN length(CAST(f.capture_context AS BLOB)) <= ?
                            THEN f.capture_context END AS capture_context
                FROM media m
                LEFT JOIN operations o ON o.id=m.operation_id
                LEFT JOIN publication_sets s ON s.operation_id=m.operation_id
                LEFT JOIN unsettled_commits u ON u.operation_id=m.operation_id
                LEFT JOIN reservations r ON r.operation_id=m.operation_id
                LEFT JOIN media_availability a ON a.media_id=m.id
                LEFT JOIN frames f ON f.id=m.frame_id
                WHERE m.id=?""", (MAX_JSON_BYTES, MAX_JSON_BYTES, media_id)).fetchone()
            if row is None:
                raise MediaReadError("NOT_FOUND")
            if (row["state"] != "COMMITTED" or row["operation_state"] != "COMMITTED"
                    or row["unsettled"] is not None or row["reserved"] is not None):
                raise MediaReadError("NOT_COMMITTED")
            md = db.execute("""
                SELECT revision, CASE WHEN length(CAST(payload AS BLOB)) <= ?
                                      THEN payload END AS payload
                FROM metadata WHERE media_id=? ORDER BY revision DESC LIMIT 1""",
                (MAX_JSON_BYTES, media_id)).fetchone()
            record = self._project(db, row, md, diagnostic_layout=version in DIAGNOSTIC_VERSIONS)
            return record

    @staticmethod
    def _project(db, row, md, *, diagnostic_layout):
        media_id = _uuid(row["id"])
        operation = _uuid(row["operation_id"])
        expected_bytes = _size(row["expected_bytes"])
        digest = row["expected_sha256"]
        if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest):
            raise ValueError("invalid expected hash")
        committed = _size(row["committed_ns"])
        members = _object(row["members"])
        for key, revision in members.items():
            _uuid(key)
            _size(revision)
        sealed_revision = _size(members[media_id])
        if (md is None or _size(md["revision"]) < sealed_revision
                or db.execute("SELECT 1 FROM metadata WHERE media_id=? AND revision=?",
                              (media_id, sealed_revision)).fetchone() is None):
            raise ValueError("missing sealed metadata")
        context = None
        frame = None
        frame_id = row["frame_id"]
        if frame_id is not None:
            _uuid(frame_id)
            if row["frame_operation"] != operation or not row["camera_id"]:
                raise ValueError("invalid frame association")
            context = _object(row["capture_context"])
            frame = {"id": frame_id, "operation_id": operation, "camera_id": row["camera_id"],
                     "capture_context": row["capture_context"]}
        directory, name = _names(row, frame, diagnostic_layout=diagnostic_layout)
        availability = row["availability"] or "UNVERIFIED"
        if availability not in ("VERIFIED", "MISSING", "CORRUPT", "IO_ERROR", "UNVERIFIED"):
            raise ValueError("invalid availability")
        checked_ns = row["checked_ns"]
        if availability != "UNVERIFIED":
            _size(checked_ns)
        elif checked_ns is not None:
            raise ValueError("invalid availability timestamp")
        record = MediaRecord(media_id, operation, frame_id, row["camera_id"], row["kind"],
                           name.rsplit(".", 1)[1], expected_bytes, digest, committed,
                           sealed_revision, md["revision"], _object(md["payload"]), context,
                           availability, checked_ns)
        # Keep the canonical path private to the open operation, never expose
        # it in the public record or accept it in a request.
        return record, directory, name

    def get_media(self, media_id):
        """Return committed index and latest metadata, even if a file is absent.

        Availability/checked_ns are recorded observations, never a new probe.
        """
        with self._open_root() as root_fd:
            return self._record(root_fd, media_id)[0]

    def diagnostic_page(self, after=None, *, limit=16):
        """Bounded keyset page of settled diagnostic originals, newest commit first.

        Catalogue evidence only: neither a fresh checksum nor a path/read grant.
        The media plane independently validates the exact DNG/sidecar receipt
        when a frame is opened. No new table, scan of files, or writer access.
        """
        if type(limit) is not int or not 1 <= limit <= 16:
            raise ValueError("invalid page limit")
        if after is None:
            timestamp, media_id = (1 << 63) - 1, "ffffffff-ffff-ffff-ffff-ffffffffffff"
        else:
            timestamp, media_id = after
            _size(timestamp)
            _uuid(media_id)
        with self._open_root() as root_fd, self._snapshot(root_fd) as (db, version):
            if version != SERVICE_SCHEMA_VERSION:
                raise MediaReadError("SERVICE_CATALOGUE_REQUIRED")
            rows = db.execute("""
                SELECT m.id, m.expected_bytes, f.camera_id, f.id AS frame_id,
                       s.committed_ns, a.status, b.id AS sidecar_id, ba.status AS sidecar_status, f.capture_context
                FROM media m JOIN frames f ON m.frame_id=f.id AND f.operation_id=m.operation_id
                JOIN operations o ON o.id=m.operation_id
                JOIN publication_sets s ON s.operation_id=o.id
                JOIN media b ON b.operation_id=o.id AND b.frame_id=f.id
                    AND b.id=json_extract(f.capture_context,'$.metadata_media_id')
                    AND b.state='COMMITTED' AND b.kind='WORKING' AND b.relative_path GLOB '*.json'
                LEFT JOIN media_availability ba ON ba.media_id=b.id
                LEFT JOIN media_availability a ON a.media_id=m.id
                LEFT JOIN reservations r ON r.operation_id=o.id
                LEFT JOIN unsettled_commits u ON u.operation_id=o.id
                WHERE m.state='COMMITTED' AND o.state='COMMITTED' AND m.kind='WORKING'
                  AND r.operation_id IS NULL AND u.operation_id IS NULL
                  AND m.relative_path GLOB 'TEST/*/CAM??/*.dng'
                  AND length(CAST(f.capture_context AS BLOB)) <= ?
                  AND json_extract(f.capture_context,'$.namespace')='LIVE'
                  AND json_extract(f.capture_context,'$.material_purpose')='TEST'
                  AND json_type(f.capture_context,'$.mission_id')='null'
                  AND json_extract(f.capture_context,'$.original_media_id')=m.id
                  AND (s.committed_ns<? OR (s.committed_ns=? AND m.id<?))
                ORDER BY s.committed_ns DESC,m.id DESC LIMIT ?
                """, (MAX_JSON_BYTES, timestamp, timestamp, media_id, limit+1)).fetchall()
            items = []
            for row in rows[:limit]:
                context = _object(row["capture_context"])
                day = _diagnostic_date(row["camera_id"], context)
                media_id = _uuid(row["id"])
                _uuid(row["sidecar_id"])
                availability = row["status"] or "UNVERIFIED"
                sidecar_availability=row["sidecar_status"] or "UNVERIFIED"
                if sidecar_availability!="VERIFIED" and availability=="VERIFIED":
                    availability=sidecar_availability
                if availability not in ("VERIFIED", "MISSING", "CORRUPT", "IO_ERROR", "UNVERIFIED"):
                    raise ValueError("invalid availability")
                items.append({"media_id":media_id, "frame_id":_uuid(row["frame_id"]),
                              "camera_id":row["camera_id"], "date":day,
                              "committed_ns":str(_size(row["committed_ns"])),
                              "bytes":_size(row["expected_bytes"]), "availability":availability})
            cursor = (items[-1]["committed_ns"]+":"+items[-1]["media_id"]
                      if len(rows)>limit else None)
            return {"items":items, "next_cursor":cursor}

    def lookup_operation(self, request_id, authority_scope):
        """Bounded durable observation, never reserve, reconcile or re-expose.

        A RESERVED result proves only admission of storage capacity. NOT_FOUND
        is not proof of no exposure. Scope is matched, not authentication.
        """
        _identifier(request_id)
        _identifier(authority_scope)
        with self._open_root() as root_fd, self._snapshot(root_fd) as (db, version):
            if version != SERVICE_SCHEMA_VERSION:
                raise MediaReadError("SERVICE_CATALOGUE_REQUIRED")
            row = db.execute("""SELECT o.id, o.authority_scope, o.state,
                r.bytes AS reserved, u.operation_id AS unsettled,
                s.committed_ns, CASE WHEN length(CAST(s.members AS BLOB)) <= ? THEN s.members END AS members,
                d.disposition
                FROM operations o LEFT JOIN reservations r ON o.id=r.operation_id
                LEFT JOIN unsettled_commits u ON o.id=u.operation_id
                LEFT JOIN publication_sets s ON o.id=s.operation_id
                LEFT JOIN operation_resolutions d ON o.id=d.operation_id
                WHERE o.request_id=?""", (MAX_JSON_BYTES, request_id)).fetchone()
            if row is None:
                return {"request_id": request_id, "state": "NOT_FOUND"}
            if row["authority_scope"] != authority_scope:
                raise MediaReadError("SCOPE_MISMATCH")
            result = {"request_id": request_id, "operation_id": _uuid(row["id"])}
            disposition = row["disposition"]
            if disposition is not None:
                if row["reserved"] is not None or row["unsettled"] is not None:
                    raise ValueError("resolution conflicts with unsettled operation")
                if disposition == "CONFIRMED_UNSTARTED" and row["state"] == "CANCELLED":
                    return {**result, "state": "CANCELLED"}
                if disposition == "ABANDONED_EVIDENCE_RETAINED" and row["state"] in ("ADMITTED", "SEALED"):
                    return {**result, "state": "ABANDONED"}
                raise ValueError("resolution conflicts with operation")
            if row["state"] == "ADMITTED" and row["reserved"] is not None:
                return {**result, "state": "RESERVED"}
            if ((row["state"] == "SEALED" and row["reserved"] is not None)
                    or (row["state"] == "COMMITTED" and row["unsettled"] is not None)):
                return {**result, "state": "UNSETTLED"}
            if (row["state"] != "COMMITTED" or row["reserved"] is not None
                    or row["unsettled"] is not None):
                raise ValueError("inconsistent durable operation")
            members = _object(row["members"])
            if len(members) != 2:
                raise ValueError("invalid single-frame receipt")
            for key, revision in members.items():
                _uuid(key)
                _size(revision)
            registered = db.execute("""SELECT id, state, kind, frame_id, relative_path FROM media
                WHERE operation_id=? LIMIT 3""", (row["id"],)).fetchall()
            if ({r["id"] for r in registered} != set(members)
                    or any(r["state"] != "COMMITTED" or r["kind"] != "WORKING" for r in registered)
                    or len({r["frame_id"] for r in registered}) != 1):
                raise ValueError("invalid receipt membership")
            frame_id = _uuid(registered[0]["frame_id"])
            originals = [r["id"] for r in registered if r["relative_path"].endswith(".dng")]
            sidecars = [r["id"] for r in registered if r["relative_path"].endswith(".json")]
            if len(originals) != 1 or len(sidecars) != 1 or len({row["id"], frame_id, *members}) != 4:
                raise ValueError("invalid receipt roles")
            frame = db.execute("SELECT operation_id FROM frames WHERE id=?", (frame_id,)).fetchone()
            if frame is None or frame["operation_id"] != row["id"]:
                raise ValueError("receipt frame mismatch")
            for media_id, revision in members.items():
                if db.execute("SELECT 1 FROM metadata WHERE media_id=? AND revision=?",
                              (media_id, revision)).fetchone() is None:
                    raise ValueError("receipt metadata revision missing")
            return {**result, "state": "COMMITTED", "receipt": {
                "operation_id": result["operation_id"], "members": members,
                "committed_ns": _size(row["committed_ns"]), "frame_id": frame_id,
                "original_media_id": originals[0], "metadata_media_id": sidecars[0]}}

    def storage_status(self, reserve_bytes):
        """Read-only capacity of the pinned data filesystem, not writer liveness."""
        _size(reserve_bytes, zero=True)
        with self._open_root() as root_fd, self._snapshot(root_fd) as (db, version):
            if version != SERVICE_SCHEMA_VERSION:
                raise MediaReadError("SERVICE_CATALOGUE_REQUIRED")
            row = db.execute("""SELECT COALESCE(SUM(bytes),0) AS reserved, COUNT(*) AS reservations,
                (SELECT COUNT(*) FROM unsettled_commits) AS unsettled FROM reservations""").fetchone()
            usage = os.fstatvfs(root_fd)
            capacity = _capacity_values(usage.f_frsize * usage.f_blocks, usage.f_frsize * usage.f_bavail,
                                        row["reserved"], reserve_bytes)
            return {"capacity": capacity, "unsettled_count": row["reservations"] + row["unsettled"]}

    @contextmanager
    def open_media(self, media_id):
        """Open only a settled and previously verified Media ID, read-only.

        Caller owns the context lifetime. No file path or caller-supplied
        metadata is accepted. A later API must authorize the returned record
        before sending any bytes, and must close on cancellation/revocation.
        """
        with self._open_root() as root_fd:
            record, directory, name = self._record(root_fd, media_id)
            if record.availability != "VERIFIED":
                raise MediaReadError("MEDIA_UNAVAILABLE")
            # Map only our own open/read failures, not exceptions from the caller.
            with self._open_file(root_fd, directory, name, record) as opened:
                yield opened

    @contextmanager
    def _open_file(self, root_fd, directory, name, record):
        with ExitStack() as stack:
            try:
                self._check_root(root_fd)
                directory_fd = stack.enter_context(_managed_directory(root_fd, directory))
                fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                             dir_fd=directory_fd)
                stack.callback(os.close, fd)
                info = os.fstat(fd)
                if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                        or info.st_dev != os.fstat(directory_fd).st_dev
                        or info.st_size != record.expected_bytes):
                    raise MediaReadError("MEDIA_INVALID")
                opened = OpenedMedia(record, self, root_fd, directory_fd, directory, name, fd, info)
                opened._check()
            except FileNotFoundError as exc:
                raise MediaReadError("MEDIA_MISSING") from exc
            except IntegrityError as exc:
                raise MediaReadError("MEDIA_INVALID") from exc
            except OSError as exc:
                raise MediaReadError("MEDIA_IO_ERROR") from exc
            try:
                yield opened
            finally:
                opened._fd = None


class OpenedMedia:
    """Bounded positional reads from one pinned regular-file descriptor."""

    def __init__(self, record, reader, root_fd, directory_fd, directory, name, fd, info):
        self.record = record
        self._reader, self._root_fd, self._directory_fd = reader, root_fd, directory_fd
        self._directory, self._name, self._fd = directory, name, fd
        self._identity = _identity(info)

    def _check(self):
        if self._fd is None:
            raise MediaReadError("MEDIA_CLOSED")
        try:
            self._reader._check_root(self._root_fd)
            if "/" in self._directory:
                # stat("TEST/date/CAMxx", NOFOLLOW) would still follow
                # intermediate symlinks. Reopen the fixed-depth path safely.
                with _managed_directory(self._root_fd, self._directory) as fd:
                    current_directory = os.fstat(fd)
            else:
                current_directory = os.stat(self._directory, dir_fd=self._root_fd, follow_symlinks=False)
            current_file = os.stat(self._name, dir_fd=self._directory_fd, follow_symlinks=False)
            if (not stat.S_ISDIR(current_directory.st_mode)
                    or _node(current_directory) != _node(os.fstat(self._directory_fd))
                    or not stat.S_ISREG(current_file.st_mode)
                    or _identity(current_file) != self._identity
                    or _identity(os.fstat(self._fd)) != self._identity):
                raise MediaReadError("MEDIA_CHANGED")
        except (OSError, IntegrityError) as exc:
            raise MediaReadError("MEDIA_CHANGED") from exc

    def read_at(self, offset, count=CHUNK_BYTES):
        if (type(offset) is not int or type(count) is not int
                or not 0 <= offset <= self.record.expected_bytes
                or not 1 <= count <= CHUNK_BYTES):
            raise ValueError("invalid bounded read range")
        self._check()
        length = min(count, self.record.expected_bytes - offset)
        try:
            data = os.pread(self._fd, length, offset)
        except OSError as exc:
            raise MediaReadError("MEDIA_IO_ERROR") from exc
        self._check()
        if len(data) != length:
            raise MediaReadError("MEDIA_CHANGED")
        return data
