"""Section 19.K: single-owner revisioned configuration persistence.

This module is not an ingress or an authorization decision. A configured
domain owner calls commit only for a correlated, admitted SCH request.
One locally applied selection is an atomic snapshot, not a distributed
transaction. No default is silently substituted when the state is missing.
"""
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import stat
from threading import Lock
from time import time_ns
from uuid import uuid4

MAX_REVISION = 2**53 - 1
MAX_BYTES = 8192


class ConfigurationError(RuntimeError):
    pass


class RevisionConflict(ConfigurationError):
    pass


@dataclass(frozen=True)
class SelectionDefinition:
    config_id: str
    domain: str
    owner: str
    values: tuple[str, ...]
    default: str
    roles: tuple[str, ...]
    apply_class: str
    schema_version: int = 1

    def validate(self, value):
        if type(value) is not str or value not in self.values:
            raise ValueError("unregistered configuration value")


@dataclass(frozen=True)
class Revision:
    revision: int
    value: str
    request_id: str
    source: str
    role: str
    committed_realtime_ns: int


@dataclass(frozen=True)
class Snapshot:
    active: Revision
    previous: Revision | None


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ConfigurationError("duplicate configuration field")
        result[key] = value
    return result


def _identifier(value, limit):
    return (type(value) is str and 0 < len(value) <= limit
            and all(c.isascii() and 32 < ord(c) < 127 for c in value))


class SelectionStore:
    """One explicit private state directory and one registered parameter.

    The caller serializes application with other domain operations; the lock
    serializes local compare-and-commit. The directory is provisioned for
    exactly one service identity, not for Web or other writers.
    """

    def __init__(self, directory, definition):
        self.directory = Path(directory)
        self.definition = definition
        self.name = definition.config_id + ".json"
        if not _identifier(definition.config_id, 128) or "/" in self.name:
            raise ValueError("invalid configuration ID")
        definition.validate(definition.default)
        self._lock = Lock()
        self._uncertain = False

    def _open_directory(self):
        fd = os.open(self.directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        node = os.fstat(fd)
        if node.st_uid != os.getuid() or stat.S_IMODE(node.st_mode) != 0o700:
            os.close(fd)
            raise ConfigurationError("configuration directory must be owner-only")
        return fd

    def _parse_revision(self, value):
        if type(value) is not dict or set(value) != set(Revision.__dataclass_fields__):
            raise ConfigurationError("invalid configuration revision fields")
        r = Revision(**value)
        if (type(r.revision) is not int or not 1 <= r.revision <= MAX_REVISION
                or type(r.committed_realtime_ns) is not int or r.committed_realtime_ns <= 0
                or not _identifier(r.request_id, 160) or not _identifier(r.source, 128)
                or not (r.role in self.definition.roles
                        or (r.revision == 1 and r.role == "SYSTEM"
                            and r.source == "INSTALL" and r.request_id == "PROVISION"))):
            raise ConfigurationError("invalid configuration revision identity")
        try:
            self.definition.validate(r.value)
        except ValueError as exc:
            raise ConfigurationError("unregistered persisted value; migration required") from exc
        return r

    def _read(self, dfd):
        fd = os.open(self.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dfd)
        with os.fdopen(fd, "rb") as stream:
            node = os.fstat(stream.fileno())
            if (not stat.S_ISREG(node.st_mode) or node.st_uid != os.getuid()
                    or stat.S_IMODE(node.st_mode) != 0o600 or node.st_nlink != 1):
                raise ConfigurationError("invalid configuration file ownership or mode")
            data = stream.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ConfigurationError("configuration exceeds size bound")
        try:
            body = json.loads(data, object_pairs_hook=_unique)
        except (ValueError, UnicodeError) as exc:
            raise ConfigurationError("malformed configuration") from exc
        if (type(body) is not dict or set(body) != {"schema", "config_id", "active", "previous"}
                or type(body["schema"]) is not int or body["schema"] != self.definition.schema_version
                or body["config_id"] != self.definition.config_id):
            raise ConfigurationError("configuration schema or ID mismatch")
        active = self._parse_revision(body["active"])
        previous = None if body["previous"] is None else self._parse_revision(body["previous"])
        if ((previous is None and active.revision != 1)
                or (previous is not None and previous.revision != active.revision - 1)):
            raise ConfigurationError("configuration revision history mismatch")
        return Snapshot(active, previous)

    def _write(self, dfd, snapshot, *, provision=False):
        data = json.dumps({"schema": self.definition.schema_version,
                           "config_id": self.definition.config_id,
                           "active": asdict(snapshot.active),
                           "previous": asdict(snapshot.previous) if snapshot.previous else None},
                          sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        if len(data) > MAX_BYTES:
            raise ConfigurationError("configuration exceeds size bound")
        tmp = ".config-" + uuid4().hex
        changed = False
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                         0o600, dir_fd=dfd)
            with os.fdopen(fd, "wb") as stream:
                os.fchmod(stream.fileno(), 0o600)
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            if provision:
                # Create without replacing any pre-existing file.
                os.link(tmp, self.name, src_dir_fd=dfd, dst_dir_fd=dfd, follow_symlinks=False)
                changed = True
                os.unlink(tmp, dir_fd=dfd)
            else:
                os.replace(tmp, self.name, src_dir_fd=dfd, dst_dir_fd=dfd)
                changed = True
            os.fsync(dfd)
        except OSError as exc:
            if changed:
                # Cannot attest the durable commit. No further mutations in
                # this instance until owner reconciliation/restart.
                self._uncertain = True
            raise ConfigurationError("configuration persistence unconfirmed") from exc
        finally:
            try:
                os.unlink(tmp, dir_fd=dfd)
            except FileNotFoundError:
                pass

    def _check(self):
        if self._uncertain:
            raise ConfigurationError("configuration commit unconfirmed; reconcile")

    def read(self):
        with self._lock:
            self._check()
            dfd = self._open_directory()
            try:
                return self._read(dfd)
            finally:
                os.close(dfd)

    def restore(self, confirm):
        """Startup reconciliation: read actual state and confirm before publication.

        Also sync the directory so a replacement visible after an interrupted
        writer's directory-sync step is established durably before claiming
        the restored active revision. Never substitute the factory default.
        """
        with self._lock:
            self._check()
            dfd = self._open_directory()
            try:
                snapshot = self._read(dfd)
                if confirm(snapshot.active.value) is not True:
                    raise ConfigurationError("persisted value not applicable")
                try:
                    os.fsync(dfd)
                except OSError as exc:
                    self._uncertain = True
                    raise ConfigurationError("configuration restoration unconfirmed") from exc
                return snapshot
            finally:
                os.close(dfd)

    def provision(self, confirm):
        """Explicit first-provision operation; never invoked as a boot fallback."""
        with self._lock:
            self._check()
            dfd = self._open_directory()
            try:
                try:
                    return self._read(dfd)
                except FileNotFoundError:
                    pass
                value = self.definition.default
                if confirm(value) is not True:
                    raise ConfigurationError("domain default not confirmed")
                snapshot = Snapshot(Revision(1, value, "PROVISION", "INSTALL",
                                             "SYSTEM", time_ns()), None)
                self._write(dfd, snapshot, provision=True)
                return snapshot
            finally:
                os.close(dfd)

    def commit(self, *, expected_revision, value, request_id, source, role, confirm):
        """CAS a confirmed owner-applicable value after SCH admission.

        confirm must be a side-effect-free local applicability check; actual
        capture uses the committed revision, not this callback or a draft.
        """
        self.definition.validate(value)
        if (type(expected_revision) is not int or not 1 <= expected_revision <= MAX_REVISION
                or role not in self.definition.roles or not _identifier(request_id, 160)
                or not _identifier(source, 128)):
            raise ConfigurationError("invalid admitted configuration context")
        with self._lock:
            self._check()
            dfd = self._open_directory()
            try:
                before = self._read(dfd)
                current = before.active
                if current.request_id == request_id:
                    if (current.value, current.source, current.role) == (value, source, role) and (
                            expected_revision == current.revision - 1):
                        return before  # already committed, no new application
                    raise RevisionConflict("configuration request conflict")
                if (before.previous is not None and before.previous.request_id == request_id
                        or current.revision != expected_revision):
                    raise RevisionConflict("configuration revision changed or request reused")
                if confirm(value) is not True:
                    raise ConfigurationError("domain applicability not confirmed")
                if value == current.value:
                    return before  # no new revision for an identical selection
                if current.revision == MAX_REVISION:
                    raise ConfigurationError("configuration revision exhausted")
                snapshot = Snapshot(Revision(current.revision + 1, value, request_id,
                                             source, role, time_ns()), current)
                self._write(dfd, snapshot)
                return snapshot
            finally:
                os.close(dfd)
