"""Isolated Camera-side Storage adapter: bounded spool, no database access.

The caller supplies a Storage client owned by the camera thread. No implicit
retry, new exposure, power/mount action or cleanup of unconfirmed files.
"""
from contextlib import contextmanager
import hashlib
import json
import logging
import os
import stat

from storage.service import SpoolRef, _spool_path, _matching_spool, FRAME_BYTES, METADATA_BYTES, MAX_UNSETTLED
from storage.catalogue import _uuid
from vision.provider import ProviderError

LOG = logging.getLogger(__name__)
CHUNK = 1024 * 1024


class CaptureStorage:
    def __init__(self, client, spool, executor_generation, *, on_status=None, spool_access=None):
        self.client = client
        self.spool_access = spool_access
        if spool_access is not None and os.getuid() != spool_access.owner:
            raise ValueError("shared spool producer owner required")
        self.spool, self.identity = _spool_path(spool, spool_access)
        self.executor_generation = _uuid(executor_generation)
        self.generation = None
        self.on_status = on_status

    def observe(self):
        # A fresh explicit status query before an admission, not a periodic
        # poll. A reader response alone does not grant capture authority.
        try:
            observed = self.client.status()
            self.generation = _uuid(observed["generation"])
            ready = observed["writer_ready"] is True
        except Exception:
            if self.on_status is not None:
                self.on_status(False)
            raise
        if self.on_status is not None:
            self.on_status(ready)
        return ready

    def admit(self, request_id, scope, profile, camera_id):
        if not self.observe():
            raise ProviderError("STORAGE_UNAVAILABLE", "Storage writer not ready")
        result = self._mutate(self.client.admit, request_id, scope, camera_id, profile.preset_id,
                              profile.revision, generation=self.generation)
        return self._check(result, request_id)

    def _mutate(self, method, *args, **kwargs):
        try:
            return method(*args, **kwargs)
        except Exception:
            if self.on_status is not None:
                self.on_status(False)
            raise

    @staticmethod
    def _check(result, request_id):
        if result["request_id"] != request_id:
            raise ProviderError("STORAGE_UNAVAILABLE", "Storage correlation mismatch")
        if result["state"] in ("CONFLICT", "BUSY", "UNAVAILABLE", "OUTCOME_UNKNOWN"):
            raise ProviderError("STORAGE_" + result["state"], "Storage did not confirm operation")
        return result

    def lookup(self, request_id, scope):
        # Explicit historical observation may follow loss/generation change.
        # This is not a replay of a mutation.
        self.observe()
        return self._check(self.client.lookup(request_id, scope, generation=self.generation), request_id)

    def cancel_unused(self, request_id, scope, operation_id):
        result = self._check(self._mutate(self.client.cancel_unused,
            request_id, scope, operation_id, self.executor_generation,
            "Vision owner confirms exposure not submitted", generation=self.generation), request_id)
        if result["operation_id"] != operation_id or result["state"] != "CANCELLED":
            raise ProviderError("STORAGE_OUTCOME_UNKNOWN", "unused admission not settled")

    @contextmanager
    def _directory(self):
        fd = os.open(self.spool, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            s = os.fstat(fd)
            if (s.st_dev, s.st_ino) != self.identity:
                raise ValueError("spool directory replaced")
            _matching_spool(self.spool, self.identity, self.spool_access)
            yield fd
        finally:
            os.close(fd)

    def _verify(self, directory, name, ref):
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        try:
            before = os.fstat(fd)
            if (not stat.S_ISREG(before.st_mode) or before.st_dev != self.identity[0]
                    or before.st_nlink != 1 or before.st_size != ref.size
                    or (self.spool_access is not None and not self.spool_access.file(before))):
                raise ValueError("spool identity/size mismatch")
            digest = hashlib.sha256()
            remaining = ref.size
            while remaining:
                data = os.read(fd, min(CHUNK, remaining))
                if not data:
                    raise ValueError("truncated spool")
                digest.update(data)
                remaining -= len(data)
            after = os.fstat(fd)
            current = os.stat(name, dir_fd=directory, follow_symlinks=False)
            def identity(s):
                return s.st_dev, s.st_ino, s.st_size, s.st_ctime_ns, s.st_mtime_ns, s.st_nlink
            if (digest.hexdigest() != ref.sha256 or identity(before) != identity(after)
                    or identity(after) != identity(current)):
                raise ValueError("spool content/identity changed")
            return identity(current)
        finally:
            os.close(fd)

    def _stage(self, directory, ref, data):
        # Existing ready data is reused only after verifying immutable bytes.
        # A partial/corrupt .part remains evidence; never overwrite it.
        try:
            self._verify(directory, ref.name, ref)
            os.fsync(directory)
            return
        except FileNotFoundError:
            pass
        part = ref.media_id + ".part"
        try:
            fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                         0o600, dir_fd=directory)
        except FileExistsError:
            self._verify(directory, part, ref)
            fd = os.open(part, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=directory)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        else:
            try:
                if self.spool_access is not None:
                    # Setgid parent supplies group; umask remains 0077.
                    os.fchmod(fd, 0o640)
                view = memoryview(data)
                while view:
                    n = os.write(fd, view[:CHUNK])
                    if n <= 0:
                        raise OSError("short spool write")
                    view = view[n:]
                os.fsync(fd)
            finally:
                os.close(fd)
        # Exclusive publication, never replace an existing ready name.
        os.link(part, ref.name, src_dir_fd=directory, dst_dir_fd=directory, follow_symlinks=False)
        os.unlink(part, dir_fd=directory)
        os.fsync(directory)
        self._verify(directory, ref.name, ref)

    def commit(self, pending, context_bytes):
        frame = pending["frame"]
        if (frame.extension != "dng" or not 1 <= len(context_bytes) <= METADATA_BYTES
                or len(frame.payload) + len(context_bytes) > FRAME_BYTES):
            raise ValueError("diagnostic frame exceeds Storage contract")
        original = SpoolRef(pending["original_id"], len(frame.payload),
                            hashlib.sha256(frame.payload).hexdigest(), frame.extension)
        metadata = SpoolRef(pending["metadata_id"], len(context_bytes),
                            hashlib.sha256(context_bytes).hexdigest(), "json")
        with self._directory() as directory:
            # Durable sidecar first: a complete/partial original on disk always
            # has its request/operation/frame/hash mapping stored before it.
            self._stage(directory, metadata, context_bytes)
            self._stage(directory, original, frame.payload)
        return self._commit_refs(pending["request_id"], pending["scope"], pending["operation_id"],
                                 pending["frame_id"], original, metadata)

    def reconcile_existing(self, request_id, scope, operation_id, camera_id, profile):
        """Explicit same-ID recovery after owner restart, from complete spool only.

        Never enumerate the archive; no startup scan, no deletion of partial or
        unidentified evidence. The existing durable reservation was already
        matched by Admit. The sidecar was published before original bytes.
        """
        match = None
        with self._directory() as directory, os.scandir(directory) as entries:
            for count, entry in enumerate(entries, 1):
                if count > 2 * MAX_UNSETTLED:
                    raise ProviderError("STORAGE_RECONCILIATION_REQUIRED", "spool scan exceeds bound")
                if not entry.name.endswith(".ready"):
                    continue
                try:
                    media_id = _uuid(entry.name.removesuffix(".ready"))
                    st = entry.stat(follow_symlinks=False)
                    if (not stat.S_ISREG(st.st_mode) or not 1 <= st.st_size <= METADATA_BYTES
                            or st.st_dev != self.identity[0] or st.st_nlink != 1):
                        continue
                    fd = os.open(entry.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
                    try:
                        opened = os.fstat(fd)
                        if (not stat.S_ISREG(opened.st_mode) or opened.st_dev != st.st_dev
                                or opened.st_ino != st.st_ino or opened.st_nlink != 1
                                or not 1 <= opened.st_size <= METADATA_BYTES):
                            continue
                        with os.fdopen(fd, "rb", closefd=False) as src:
                            content = src.read(METADATA_BYTES + 1)
                    finally:
                        os.close(fd)
                    if len(content) > METADATA_BYTES:
                        continue
                    context = json.loads(content)
                except (OSError, ValueError, UnicodeError, RecursionError):
                    continue
                if not isinstance(context, dict) or context.get("request_id") != request_id:
                    continue
                if (match is not None or context.get("operation_id") != operation_id
                        or context.get("metadata_media_id") != media_id
                        or context.get("material_purpose") != "TEST" or "mission_id" not in context
                        or context["mission_id"] is not None
                        or context.get("binding", {}).get("camera_id") != camera_id
                        or context.get("requested_profile", {}).get("preset_id") != profile.preset_id
                        or context.get("requested_profile", {}).get("revision") != profile.revision):
                    raise ProviderError("STORAGE_RECONCILIATION_REQUIRED", "conflicting spool capture context")
                frame_id = _uuid(context["frame_id"])
                original = SpoolRef(context["original_media_id"], context["original"]["bytes"],
                                    context["original"]["sha256"], context["original"]["extension"])
                metadata = SpoolRef(media_id, len(content), hashlib.sha256(content).hexdigest(), "json")
                match = (frame_id, original, metadata)
            if match is None:
                return None
            try:
                for ref in match[1:]:
                    self._verify(directory, ref.name, ref)
            except FileNotFoundError:
                # A partially written original is not a complete capture set.
                return None
        return self._commit_refs(request_id, scope, operation_id, *match)

    def _commit_refs(self, request_id, scope, operation_id, frame_id, original, metadata):
        refs = (original, metadata)
        result = self._check(self._mutate(self.client.commit, request_id, scope, operation_id, frame_id,
                             original, metadata, generation=self.generation), request_id)
        receipt = result.get("receipt", {})
        if (result["state"] != "COMMITTED" or receipt.get("operation_id") != operation_id
                or receipt.get("frame_id") != frame_id
                or receipt.get("original_media_id") != original.media_id
                or receipt.get("metadata_media_id") != metadata.media_id
                or set(receipt.get("members", {})) != {r.media_id for r in refs}
                or any(type(v) is not int or v <= 0 for v in receipt.get("members", {}).values())
                or type(receipt.get("committed_ns")) is not int or receipt["committed_ns"] <= 0):
            raise ProviderError("STORAGE_OUTCOME_UNKNOWN", "no matching durable receipt")
        # A cleanup failure does not invalidate a durable capture. Preserve
        # unexpected evidence and report it, instead of deleting blindly.
        try:
            with self._directory() as directory:
                for ref in refs:
                    self._verify(directory, ref.name, ref)
                    os.unlink(ref.name, dir_fd=directory)
                os.fsync(directory)
        except (OSError, ValueError) as exc:
            LOG.warning("SPOOL_CLEANUP_PENDING: %s", str(exc)[:256])
        return receipt
