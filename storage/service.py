"""One independent Storage writer, no camera imports or capture authority.

This owner is transport-independent. The private IPC entry point is restricted
 to an explicitly selected sacrificial root until the production DAC/mount/
 supervisor contract is integrated. The caller retains originals in the spool
 until a matching durable receipt; Storage never requests exposure or unlinks
 the producer's files.
"""

from contextlib import contextmanager, ExitStack
from dataclasses import dataclass
import hashlib
import errno
import json
import os
from pathlib import Path
import re
import stat
from threading import current_thread

from storage.catalogue import (Catalogue, Conflict, WriterBusy,
                               InsufficientSpace, _diagnostic_camera, _identifier,
                               _json, _size, _uuid)
from storage.publication import Publication, IntegrityError, _identity
from storage.reader import MediaReader
from storage.recovery import Recovery

# Existing single-frame budget, including the sidecar. Reserve a second copy
# while the producer spool and durable publication stage overlap. No duplication
# of the final original. Exact production limits are configuration decisions.
FRAME_BYTES = 64 * 1024**2
METADATA_BYTES = 64 * 1024
RESERVATION_BYTES = 2 * FRAME_BYTES
MAX_UNSETTLED = 1024  # isolated implementation ceiling, not a production workload setting


@dataclass(frozen=True)
class SpoolRef:
    media_id: str
    size: int
    sha256: str
    extension: str

    def __post_init__(self):
        _uuid(self.media_id)
        if (type(self.size) is not int or not 1 <= self.size <= FRAME_BYTES
                or not isinstance(self.sha256, str) or not re.fullmatch(r"[a-f0-9]{64}", self.sha256)
                or self.extension not in ("dng", "json")):
            raise ValueError("invalid bounded spool reference")

    @property
    def name(self):
        # No client-supplied filename or path. The file is produced under the
        # unique Media ID, fsynced, then atomically published to this name.
        return self.media_id + ".ready"


def _private(path):
    p = Path(path)
    if not p.is_absolute() or p.resolve(strict=True) != p:
        raise ValueError("explicit canonical service directory required")
    info = p.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) != 0o700):
        raise ValueError("owner-private mode 0700 service directory required")
    return p, (info.st_dev, info.st_ino)


def _matching_directory(path, identity):
    p, actual = _private(path)
    if actual != identity:
        raise IntegrityError("configured storage directory replaced")
    return p


@dataclass(frozen=True)
class SpoolAccess:
    """Vision owns a 2750 directory; Storage's group can only read/traverse."""
    owner: int
    group: int

    def __post_init__(self):
        if any(type(x) is not int or x <= 0 for x in (self.owner, self.group)):
            raise ValueError("explicit non-root spool identities required")

    def file(self, info):
        return (info.st_uid == self.owner and info.st_gid == self.group
                and stat.S_IMODE(info.st_mode) == 0o640)


def _spool_path(path, access=None):
    if access is None:
        return _private(path)
    if not isinstance(access, SpoolAccess):
        raise ValueError("explicit shared spool access required")
    p = Path(path)
    if not p.is_absolute() or p.resolve(strict=True) != p:
        raise ValueError("canonical spool path required")
    info = p.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != access.owner
            or info.st_gid != access.group or stat.S_IMODE(info.st_mode) != 0o2750):
        raise ValueError("unexpected shared spool permissions")
    for parent in p.parents:
        node = parent.lstat()
        if not stat.S_ISDIR(node.st_mode) or node.st_uid != 0 or node.st_mode & 0o22:
            raise ValueError("untrusted spool ancestor")
    for name in ("system.posix_acl_access", "system.posix_acl_default"):
        try:
            os.getxattr(p, name, follow_symlinks=False)
        except OSError as exc:
            if exc.errno not in (errno.ENODATA, errno.ENOTSUP):
                raise
        else:
            raise ValueError("unexpected spool ACL")
    return p, (info.st_dev, info.st_ino)


def _matching_spool(path, identity, access=None):
    p, seen = _spool_path(path, access)
    if seen != identity:
        raise IntegrityError("configured spool replaced")
    return p


class StorageOwner:
    """One synchronous writer, zero application-side mutation backlog.

    A caller may use another thread/process for read-only observations, never
    for writer methods. No class in Vision owns this Catalogue. Configuration
    explicitly bounds unsettled operations and the same-filesystem spool;
    capacity remains logical and not a guarantee of filesystem allocation.
    """

    def __init__(self, root, spool, *, reserve_bytes, max_unsettled, spool_budget_bytes, spool_access=None, operational=False):
        self.root, self.root_identity = _private(root)
        self.spool_access = spool_access
        self.operational = operational
        if operational and spool_access is None:
            raise ValueError("operational shared spool capability required")
        self.spool, self.spool_identity = _spool_path(spool, spool_access)
        if (self.root_identity[0] != self.spool_identity[0] or self.root == self.spool
                or self.root in self.spool.parents or self.spool in self.root.parents):
            raise ValueError("separate data and spool directories on one filesystem required")
        self.reserve_bytes = _size(reserve_bytes, zero=True)
        self.max_unsettled = _size(max_unsettled)
        self.spool_budget_bytes = _size(spool_budget_bytes)
        if self.max_unsettled > MAX_UNSETTLED or self.spool_budget_bytes < self.max_unsettled * FRAME_BYTES:
            raise ValueError("spool budget must cover configured outstanding frame budget")
        self._thread = current_thread()
        self.catalogue = Catalogue(self.root, reserve_bytes=reserve_bytes, service_layout=True)
        try:
            self.publication = Publication(self.catalogue)
            self.reader = MediaReader(self.root)
        except BaseException:
            self.catalogue.close()
            raise

    def _owner(self):
        if current_thread() is not self._thread:
            raise WriterBusy("Storage writer thread required")
        _matching_directory(self.root, self.root_identity)
        _matching_spool(self.spool, self.spool_identity, self.spool_access)

    def _ready(self):
        self._owner()
        if self.catalogue.needs_startup_recovery:
            raise WriterBusy("targeted recovery not complete")

    def recover(self, stop=None, progress=None):
        self._owner()
        with Recovery(self.catalogue) as scan:
            while not scan.done:
                if stop is not None and stop.is_set():
                    return False
                scan.step()
                if progress is not None:
                    progress()
            return scan.complete

    def close(self, *, clean=False):
        if current_thread() is not self._thread:
            raise WriterBusy("Storage writer thread required")
        if clean:
            return self.catalogue.clean_shutdown()
        self.catalogue.close()
        return False

    @contextmanager
    def _spool_fd(self):
        fd = os.open(self.spool, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            info = os.fstat(fd)
            if (info.st_dev, info.st_ino) != self.spool_identity:
                raise IntegrityError("spool directory replaced")
            _matching_spool(self.spool, self.spool_identity, self.spool_access)
            yield fd
        finally:
            os.close(fd)

    def _spool_usage(self):
        # The producer contract permits only two files per admitted frame. A
        # bounded scan at admission, not a periodic archive or per-viewer scan.
        # Unknown/orphan entries are never removed automatically.
        total = count = 0
        with self._spool_fd() as fd, os.scandir(fd) as entries:
            for entry in entries:
                count += 1
                if count > 2 * self.max_unsettled:
                    raise WriterBusy("spool file limit reached; reconcile retained files")
                try:
                    media_id, sep, suffix = entry.name.rpartition(".")
                    if not sep or suffix not in ("ready", "part"):
                        raise ValueError("unrecognized spool entry")
                    _uuid(media_id)
                    info = entry.stat(follow_symlinks=False)
                    if (not stat.S_ISREG(info.st_mode) or info.st_dev != self.spool_identity[0]
                            or info.st_nlink != 1 or info.st_size > FRAME_BYTES
                            or (self.spool_access is not None and not self.spool_access.file(info))):
                        raise ValueError("unrecognized spool file")
                except ValueError as exc:
                    raise IntegrityError("spool contains unrecognized evidence") from exc
                total += info.st_size
                if total > self.spool_budget_bytes:
                    raise InsufficientSpace("spool byte limit reached")
        return total, count

    @contextmanager
    def _open_spool(self, ref):
        if not isinstance(ref, SpoolRef):
            raise ValueError("typed spool reference required")
        with self._spool_fd() as directory:
            fd = os.open(ref.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
            try:
                info = os.fstat(fd)
                if (not stat.S_ISREG(info.st_mode) or info.st_dev != self.spool_identity[0]
                        or info.st_nlink != 1 or info.st_size != ref.size
                        or (self.spool_access is not None and not self.spool_access.file(info))):
                    raise IntegrityError("spool media identity mismatch")
                with os.fdopen(fd, "rb", closefd=False) as stream:
                    yield stream
                if (_identity(os.fstat(fd)) != _identity(info)
                        or _identity(os.stat(ref.name, dir_fd=directory, follow_symlinks=False)) != _identity(info)):
                    raise IntegrityError("spool media changed during publication")
                _matching_spool(self.spool, self.spool_identity, self.spool_access)
            finally:
                os.close(fd)

    @staticmethod
    def _parameters(camera_id, preset_id, preset_revision):
        if not _diagnostic_camera(camera_id) or type(preset_revision) is not int or not 1 <= preset_revision <= 0xffffffff:
            raise ValueError("invalid capture identity")
        return {"camera_id": camera_id, "preset_id": _identifier(preset_id),
                "preset_revision": preset_revision, "material_purpose": "TEST"}

    def admit(self, request_id, authority_scope, camera_id, preset_id, preset_revision):
        self._ready()
        request_id, authority_scope = _identifier(request_id), _identifier(authority_scope)
        params = self._parameters(camera_id, preset_id, preset_revision)
        if self.operational:
            # Registered recipes only. Historical diagnostic operations can
            # still be looked up/reconciled, never admitted as a new exposure.
            from vision.capture_profiles import operational_preset
            try:
                operational_preset(f"{preset_id}@{preset_revision}")
                recipe_registered = True
            except ValueError:
                recipe_registered = ((preset_id,preset_revision)==("L09_DIAGNOSTIC",1)
                    and self.catalogue.operation_by_request(request_id) is not None)
            parts=request_id.split(":")
            if (len(parts)!=3 or authority_scope!="LIVE:"+parts[0] or
                    not re.fullmatch(r"[1-9][0-9]{0,19}",parts[1]) or
                    int(parts[1])>2**64-1 or _uuid(parts[0])!=parts[0] or _uuid(parts[2])!=parts[2] or
                    camera_id != "CAM01" or not recipe_registered):
                raise ValueError("invalid operational capture identity")
        if self.catalogue.operation_by_request(request_id) is None:
            total, count = self._spool_usage()
            if total + FRAME_BYTES > self.spool_budget_bytes or count + 2 > 2 * self.max_unsettled:
                raise WriterBusy("spool capacity unavailable")
        op = self.catalogue.admit(request_id, authority_scope, params, RESERVATION_BYTES,
                                  max_unsettled=self.max_unsettled)
        if op["created"]:
            return {"request_id": request_id, "operation_id": op["id"], "state": "RESERVED", "created": True}
        return {**self.reader.lookup_operation(request_id, authority_scope), "created": False}

    def _operation(self, request_id, authority_scope, operation_id):
        _uuid(operation_id)
        if self.operational and not authority_scope.startswith("LIVE:"):
            raise Conflict("operational scope required")
        op = self.catalogue.operation_by_request(_identifier(request_id))
        if op is None or op["id"] != operation_id or op["authority_scope"] != _identifier(authority_scope):
            raise Conflict("operation identity/scope mismatch")
        return op

    def cancel_unused(self, request_id, authority_scope, operation_id, executor_generation, reason):
        self._ready()
        self._operation(request_id, authority_scope, operation_id)
        # Isolated trusted caller attestation only; actual SCH/SSM executor
        # identity and proof admission are bound before operational exposure.
        evidence = {"kind": "CONFIRMED_UNSTARTED", "request_id": request_id,
                    "executor_generation": _uuid(executor_generation)}
        self.catalogue.cancel_unused(operation_id, confirmed_unstarted=True, actor=authority_scope,
                                     reason=reason, evidence=evidence)
        return self.reader.lookup_operation(request_id, authority_scope)

    def _check_members(self, op, frame_id, refs):
        first = self.catalogue.next_frame(op["id"])
        if first is not None and (first["id"] != frame_id or self.catalogue.next_frame(op["id"], first["id"]) is not None):
            raise Conflict("operation frame identity conflict")
        wanted = {ref.media_id: ref for ref in refs}
        after = ""
        seen = set()
        while (row := self.catalogue.next_media(after, operation_id=op["id"])) is not None:
            after = row["id"]
            ref = wanted.get(after)
            if (ref is None or row["frame_id"] != frame_id or row["kind"] != "WORKING"
                    or row["expected_bytes"] != ref.size or row["expected_sha256"] != ref.sha256
                    or not row["relative_path"].endswith("." + ref.extension)):
                raise Conflict("operation member identity conflict")
            seen.add(after)
        return seen

    def _capture_context(self, stream, op, frame_id, original, metadata):
        content = stream.read(metadata.size + 1)
        if len(content) != metadata.size or hashlib.sha256(content).hexdigest() != metadata.sha256:
            raise IntegrityError("metadata spool size/hash mismatch")
        context = json.loads(content)
        if _json(context).encode() != content:
            raise ValueError("canonical capture metadata required")
        params = json.loads(op["parameters"])
        if not isinstance(context.get("binding"), dict) or not isinstance(context.get("requested_profile"), dict):
            raise ValueError("capture binding/profile required")
        if (context.get("material_purpose") != "TEST" or "mission_id" not in context
                or context["mission_id"] is not None
                or (self.operational and context.get("namespace") != "LIVE")
                or context.get("request_id") != op["request_id"] or context.get("operation_id") != op["id"]
                or context.get("frame_id") != frame_id or context.get("original_media_id") != original.media_id
                or context.get("metadata_media_id") != metadata.media_id
                or context["binding"].get("camera_id") != params["camera_id"]
                or context["requested_profile"].get("preset_id") != params["preset_id"]
                or context["requested_profile"].get("revision") != params["preset_revision"]
                or context["original"] != {"extension": original.extension, "bytes": original.size,
                                             "sha256": original.sha256}):
            raise Conflict("capture metadata does not match admission and spool identities")
        return context

    def commit(self, request_id, authority_scope, operation_id, frame_id, original, metadata):
        self._ready()
        _uuid(frame_id)
        if (not isinstance(original, SpoolRef) or not isinstance(metadata, SpoolRef)
                or original.extension != "dng" or metadata.extension != "json" or metadata.size > METADATA_BYTES
                or original.size + metadata.size > FRAME_BYTES
                or len({operation_id, frame_id, original.media_id, metadata.media_id}) != 4):
            raise ValueError("expected one distinct bounded original/metadata set")
        op = self._operation(request_id, authority_scope, operation_id)
        self.catalogue.require_unresolved(operation_id)
        refs = (original, metadata)
        seen = self._check_members(op, frame_id, refs)
        ids = [ref.media_id for ref in refs]
        if op["state"] == "COMMITTED" and seen == set(ids):
            # Exact retry after producer removed spool: reverify committed bytes
            # under the existing Publication contract; Lookup is history-only.
            receipt = self.publication.commit_set(operation_id, ids)
            return self._receipt(request_id, operation_id, frame_id, original, metadata, receipt)
        if op["state"] not in ("ADMITTED", "SEALED"):
            raise Conflict("operation not publishable")
        # Open and validate both exact immutable references before registration.
        # The writer copies in bounded chunks into Publication, not through IPC.
        with ExitStack() as stack:
            sources = [stack.enter_context(self._open_spool(ref)) for ref in refs]
            context = self._capture_context(sources[1], op, frame_id, original, metadata)
            sources[1].seek(0)
            self.catalogue.register_frame(operation_id, context["binding"]["camera_id"], context, frame_id=frame_id)
            for ref in refs:
                self.catalogue.register_media(operation_id, kind="WORKING", extension=ref.extension,
                                              expected_bytes=ref.size, sha256=ref.sha256,
                                              frame_id=frame_id, media_id=ref.media_id)
                revisions = self.catalogue.metadata(ref.media_id)
                if not revisions:
                    self.catalogue.append_metadata(ref.media_id, context, expected_revision=0)
                elif revisions[0]["payload"] != _json(context):
                    raise Conflict("registered metadata differs from original capture")
            self.catalogue.seal_set(operation_id, ids)
            for ref, stream in zip(refs, sources):
                self.publication.publish(ref.media_id, stream)
        # The ExitStack checked spool identity after both streams were consumed.
        # Only the existing complete-set fsync + SQLite boundary issues receipt.
        receipt = self.publication.commit_set(operation_id, ids)
        return self._receipt(request_id, operation_id, frame_id, original, metadata, receipt)

    @staticmethod
    def _receipt(request_id, operation_id, frame_id, original, metadata, receipt):
        return {"request_id": request_id, "operation_id": operation_id, "state": "COMMITTED",
                "receipt": {**receipt, "frame_id": frame_id, "original_media_id": original.media_id,
                            "metadata_media_id": metadata.media_id}}
