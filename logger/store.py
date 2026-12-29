"""Immutable, single-owner namespace-fenced event store.

No implicit retention/deletion or migration.
Failure to obtain an acknowledgement never proves that an event did not commit.
"""
from dataclasses import asdict, dataclass
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
from threading import current_thread
from uuid import UUID

MAX_INT = (1 << 63) - 1
MAX_EVENT_BYTES = 2048
MAX_PAGE_RECORDS = 16
MAX_CLASS_ROWS = 4096
LIVE_NORMAL = 20000
LIVE_CRITICAL = 5000
# Preserve the existing Storage free-space reserve; one extra main-DB bound
# plus rollback headroom is a conservative admission margin, not a reservation.
LIVE_FREE_RESERVE = 30 * 1024**3
PAGE_BYTES = 4096
APP_ID = 0x594C4F47  # YLOG
SCHEMA = 1
SOURCES = frozenset(("SCH", "SSM", "ROBOT_LOGIC", "MOTION", "WEB"))
SEVERITIES = frozenset(("NORMAL", "NOTICE", "WARNING", "DEGRADED", "CRITICAL"))
PHASES = frozenset(("OBSERVED", "ADMITTED", "REJECTED", "APPLIED", "COMPLETED",
                    "FAILED", "UNCERTAIN", "RAISED", "RESOLVED"))
ROLES = frozenset(("SYSTEM", "INSPECTOR", "DEVELOPER", "OBSERVER"))
CODE = re.compile(r"[A-Z][A-Z0-9_]{0,63}")
IDENTIFIER = re.compile(r"[A-Za-z0-9_.:-]{1,128}")


class StoreError(RuntimeError):
    pass


class Conflict(StoreError):
    pass


class Capacity(StoreError):
    pass


def uuid_text(value, *, v4=True):
    try:
        u = UUID(value)
        if str(u) != value or not u.int or (v4 and u.version != 4):
            raise ValueError
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValueError("invalid UUID") from exc
    return value


def positive(value, maximum=MAX_INT):
    if type(value) is not int or not 1 <= value <= maximum:
        raise ValueError("invalid bounded integer")
    return value


def checked_token(value, pattern):
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise ValueError("invalid bounded token")
    return value


@dataclass(frozen=True)
class Event:
    event_id: str
    namespace: str
    source: str
    producer_instance: str
    boot_id: str
    observed_monotonic_ns: int
    severity: str
    phase: str
    code: str
    role: str
    observed_utc_ns: int | None = None
    reason_code: str | None = None
    request_id: str | None = None
    operation_id: str | None = None
    condition_id: str | None = None

    def __post_init__(self):
        uuid_text(self.event_id)
        uuid_text(self.producer_instance)
        uuid_text(self.boot_id, v4=False)
        if (self.namespace not in ("TEST", "LIVE") or self.source not in SOURCES
                or self.severity not in SEVERITIES or self.phase not in PHASES
                or self.role not in ROLES):
            raise ValueError("unsupported event namespace/source/severity/phase/role")
        positive(self.observed_monotonic_ns)
        if self.observed_utc_ns is not None:
            positive(self.observed_utc_ns)
        checked_token(self.code, CODE)
        if self.reason_code is not None:
            checked_token(self.reason_code, CODE)
        for value in (self.request_id, self.operation_id, self.condition_id):
            if value is not None:
                checked_token(value, IDENTIFIER)
        if self.phase in ("RAISED", "RESOLVED") and self.condition_id is None:
            raise ValueError("condition identity required")

    @property
    def critical(self):
        return self.severity == "CRITICAL"

    def body(self):
        data = json.dumps(asdict(self), sort_keys=True, separators=(",", ":"),
                          ensure_ascii=True, allow_nan=False).encode("ascii")
        if len(data) > MAX_EVENT_BYTES:
            raise ValueError("event exceeds byte budget")
        return data


@dataclass(frozen=True)
class Receipt:
    event_id: str
    sequence: int
    sha256: str


@dataclass(frozen=True)
class Record:
    receipt: Receipt
    event: Event


def private_dir(path):
    path = Path(path)
    if not path.is_absolute() or path.resolve(strict=True) != path:
        raise ValueError("absolute canonical directory required")
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) != 0o700):
        raise ValueError("owner-private 0700 directory required")
    return path


def _private_file(path):
    node = path.lstat()
    if (not stat.S_ISREG(node.st_mode) or node.st_uid != os.getuid()
            or node.st_nlink != 1 or stat.S_IMODE(node.st_mode) != 0o600):
        raise StoreError("unexpected private database/lock file")


def _max_pages(normal, critical):
    # Conservative isolated bound derived from fixed worst-case row/index size.
    # This caps the *main DB*, not free space or temporary rollback journal bytes.
    return 64 + 8 * (normal + critical)


class EventStore:
    """One writer/thread, fixed row quotas with explicit critical reservation."""
    def __init__(self, path, *, normal_limit, critical_limit, create=False, namespace="TEST"):
        if namespace not in ("TEST", "LIVE"):
            raise ValueError("invalid store namespace")
        self.namespace = namespace
        schema = SCHEMA if namespace == "TEST" else 2
        if namespace == "LIVE" and (normal_limit, critical_limit) != (LIVE_NORMAL, LIVE_CRITICAL):
            raise ValueError("fixed LIVE quotas required")
        self.path = private_dir(path)
        self.normal_limit = positive(normal_limit, LIVE_NORMAL if namespace == "LIVE" else MAX_CLASS_ROWS)
        self.critical_limit = positive(critical_limit, LIVE_CRITICAL if namespace == "LIVE" else MAX_CLASS_ROWS)
        self.max_pages = _max_pages(normal_limit, critical_limit)
        self.owner = current_thread()
        self._db = None
        self._lock = None
        self.rejected_capacity = self.rejected_conflict = self.uncertain_writes = 0
        self.available = True
        db = self.path / "events.sqlite3"
        lock = self.path / ".writer.lock"
        try:
            self._lock = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW
                                 | os.O_NONBLOCK, 0o600)
            _private_file(lock)
            if os.fstat(self._lock).st_ino != lock.lstat().st_ino:
                raise StoreError("lock path replaced")
            try:
                fcntl.flock(self._lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise StoreError("writer already active") from exc
            if create:
                if set(p.name for p in self.path.iterdir()) != {lock.name}:
                    raise StoreError("creation requires an empty private directory")
                fd = os.open(db, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
                os.close(fd)
            _private_file(db)
            rollback = db.with_name(db.name + "-journal")
            if rollback.exists() or rollback.is_symlink():
                _private_file(rollback)
            if any(p.name not in (lock.name, db.name, rollback.name)
                   for p in self.path.iterdir()):
                raise StoreError("unexpected event store files")
            self._db = sqlite3.connect(db.as_uri() + "?mode=rw", uri=True,
                                       timeout=0.25, isolation_level=None)
            if create:
                self._db.execute(f"PRAGMA page_size={PAGE_BYTES}")
            if self._db.execute("PRAGMA page_size").fetchone()[0] != PAGE_BYTES:
                raise StoreError("unexpected page size")
            if not create:
                if (self._db.execute("PRAGMA application_id").fetchone()[0] != APP_ID
                        or self._db.execute("PRAGMA user_version").fetchone()[0] != schema):
                    raise StoreError("unknown event schema")
            if self._db.execute("PRAGMA page_count").fetchone()[0] > self.max_pages:
                raise StoreError("database exceeds configured size bound")
            if self._db.execute("PRAGMA journal_mode=DELETE").fetchone()[0] != "delete":
                raise StoreError("rollback journal required")
            self._db.execute("PRAGMA synchronous=FULL")
            if self._db.execute("PRAGMA synchronous").fetchone()[0] != 2:
                raise StoreError("FULL synchronous required")
            if self._db.execute(f"PRAGMA max_page_count={self.max_pages}").fetchone()[0] != self.max_pages:
                raise StoreError("database page bound rejected")
            if create:
                self._db.executescript(f"""
                    BEGIN IMMEDIATE;
                    PRAGMA application_id={APP_ID};
                    PRAGMA user_version={schema};
                    CREATE TABLE config (
                        id INTEGER PRIMARY KEY CHECK(id=1),
                        namespace TEXT NOT NULL CHECK(namespace='{namespace}'),
                        normal_limit INTEGER NOT NULL,
                        critical_limit INTEGER NOT NULL
                    );
                    CREATE TABLE events (
                        sequence INTEGER PRIMARY KEY,
                        event_id TEXT NOT NULL UNIQUE,
                        critical INTEGER NOT NULL CHECK(critical IN (0,1)),
                        body BLOB NOT NULL CHECK(length(body) BETWEEN 1 AND {MAX_EVENT_BYTES})
                    );
                    CREATE INDEX event_class ON events(critical);
                    INSERT INTO config VALUES(1,'{namespace}',{normal_limit},{critical_limit});
                    COMMIT;
                """)
                dfd = os.open(self.path, os.O_DIRECTORY | os.O_RDONLY)
                try:
                    os.fsync(dfd)
                finally:
                    os.close(dfd)
            if self._db.execute("SELECT id,namespace,normal_limit,critical_limit FROM config").fetchall() != [
                    (1, namespace, normal_limit, critical_limit)]:
                raise StoreError("configuration mismatch; no implicit migration")
            if self._db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise StoreError("database integrity check failed")
            self._counts = [self._db.execute("SELECT count(*) FROM events WHERE critical=?", (i,)).fetchone()[0]
                            for i in (0, 1)]
            if self._counts[0] > normal_limit or self._counts[1] > critical_limit:
                raise StoreError("existing class quota exceeded")
        except BaseException:
            self.close()
            raise

    def _check(self):
        if self._db is None or current_thread() is not self.owner:
            raise StoreError("event store ownership violation")

    def _record(self, row):
        sequence, event_id, critical, body = row
        try:
            event = Event(**json.loads(body))
            if (event.namespace != self.namespace or event.event_id != event_id
                    or event.body() != body or int(event.critical) != critical):
                raise ValueError("identity mismatch")
            positive(sequence)
        except (ValueError, TypeError, KeyError) as exc:
            raise StoreError("invalid stored record") from exc
        return Record(Receipt(event_id, sequence, hashlib.sha256(body).hexdigest()), event)

    def append(self, event):
        self._check()
        if not isinstance(event, Event) or event.namespace != self.namespace:
            raise ValueError("validated Event required")
        body = event.body()
        critical = int(event.critical)
        if not self.available:
            raise StoreError("writer unavailable; explicit restart required")
        try:
            self._db.execute("BEGIN IMMEDIATE")
            row = self._db.execute("SELECT sequence,event_id,critical,body FROM events WHERE event_id=?",
                                   (event.event_id,)).fetchone()
            if row:
                record = self._record(row)
                if record.event.body() != body:
                    self.rejected_conflict += 1
                    raise Conflict("event ID reused with different content")
                self._db.execute("COMMIT")
                return record.receipt, False
            if self._counts[critical] >= (self.critical_limit if critical else self.normal_limit):
                self.rejected_capacity += 1
                raise Capacity("event class full; no implicit deletion")
            if self.namespace == "LIVE":
                free = os.statvfs(self.path)
                if free.f_bavail * free.f_frsize < LIVE_FREE_RESERVE + 2 * self.max_pages * PAGE_BYTES:
                    self.rejected_capacity += 1
                    raise Capacity("filesystem reserve; no implicit deletion")
            cursor = self._db.execute("INSERT INTO events(event_id,critical,body) VALUES(?,?,?)",
                                      (event.event_id, critical, body))
            seq = positive(cursor.lastrowid)
            receipt = Receipt(event.event_id, seq, hashlib.sha256(body).hexdigest())
            self._db.execute("COMMIT")
            self._counts[critical] += 1
            return receipt, True
        except (Conflict, Capacity):
            try:
                self._db.execute("ROLLBACK")
            except sqlite3.Error:
                self.uncertain_writes += 1
                self.available = False
                raise StoreError("rollback unconfirmed")
            raise
        except (sqlite3.Error, OSError, StoreError, ValueError):
            self.uncertain_writes += 1
            self.available = False  # do not mutate a possibly uncertain ledger again
            if self._db.in_transaction:
                try:
                    self._db.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
            raise

    def lookup(self, event_id):
        self._check()
        uuid_text(event_id)
        if not self.available:
            raise StoreError("reopen required before receipt reconciliation")
        row = self._db.execute("SELECT sequence,event_id,critical,body FROM events WHERE event_id=?",
                               (event_id,)).fetchone()
        return None if row is None else self._record(row)

    def page(self, limit, before=None):
        self._check()
        positive(limit, MAX_PAGE_RECORDS)
        if not self.available:
            raise StoreError("reopen required before reading uncertain store")
        if before is None:
            rows = self._db.execute("SELECT sequence,event_id,critical,body FROM events "
                                    "ORDER BY sequence DESC LIMIT ?", (limit + 1,)).fetchall()
        else:
            positive(before)
            rows = self._db.execute("SELECT sequence,event_id,critical,body FROM events "
                                    "WHERE sequence<? ORDER BY sequence DESC LIMIT ?",
                                    (before, limit + 1)).fetchall()
        records = [self._record(row) for row in rows[:limit]]
        return records, records[-1].receipt.sequence if len(rows) > limit else None

    def status(self):
        self._check()
        return dict(normal_count=self._counts[0], critical_count=self._counts[1],
                    normal_limit=self.normal_limit, critical_limit=self.critical_limit,
                    max_db_bytes=self.max_pages * PAGE_BYTES,
                    rejected_capacity=self.rejected_capacity,
                    rejected_conflict=self.rejected_conflict,
                    uncertain_writes=self.uncertain_writes, available=self.available)

    def close(self):
        try:
            if self._db is not None:
                self._db.close()
                self._db = None
        finally:
            if self._lock is not None:
                os.close(self._lock)
                self._lock = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
