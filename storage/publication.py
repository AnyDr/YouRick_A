"""Publish registered media without overwriting bytes; ACK only complete sets.

Linux local filesystem, one trusted Catalogue owner. A staged or linked file
is not itself a durable set receipt. B.3 owns incomplete-file reconciliation.
"""

from contextlib import ExitStack, contextmanager
import hashlib
import os
import stat

from storage.catalogue import CatalogueError, Conflict, _media_location

CHUNK_BYTES = 1024 * 1024


class IntegrityError(CatalogueError):
    """Bytes or managed filesystem identity differ from the catalogue."""


@contextmanager
def _directory(parent_fd, name, *, create=False):
    if not name or name in (".", "..") or "/" in name:
        raise IntegrityError("invalid managed directory component")
    if create:
        try:
            os.mkdir(name, 0o700, dir_fd=parent_fd)
        except FileExistsError:
            pass
    fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent_fd)
    try:
        if os.fstat(fd).st_dev != os.fstat(parent_fd).st_dev:
            raise IntegrityError("managed directory is on another filesystem")
        # Also flush previously created directories after an interrupted call.
        if create:
            os.fsync(parent_fd)
        yield fd
    finally:
        os.close(fd)


@contextmanager
def _managed_directory(root_fd, directory, *, create=False):
    """Open each managed component without following ancestor symlinks."""
    with ExitStack() as stack:
        fd = root_fd
        for component in directory.split("/"):
            fd = stack.enter_context(_directory(fd, component, create=create))
        yield fd


def _consume_steps(source, row, destination=None):
    """Bound each read; reject short, long or unequal content."""
    digest = hashlib.sha256()
    remaining = row["expected_bytes"]
    while remaining:
        limit = min(remaining, CHUNK_BYTES)
        chunk = source.read(limit)
        if not isinstance(chunk, bytes) or not 0 < len(chunk) <= limit:
            raise IntegrityError("invalid or truncated media stream")
        if destination is not None and destination.write(chunk) != len(chunk):
            raise OSError("short media write")
        digest.update(chunk)
        remaining -= len(chunk)
        yield len(chunk)
    if source.read(1) != b"" or digest.hexdigest() != row["expected_sha256"]:
        raise IntegrityError("media size or SHA-256 mismatch")


def _finish(steps):
    while True:
        try:
            next(steps)
        except StopIteration as result:
            return result.value


def _consume(source, row, destination=None):
    return _finish(_consume_steps(source, row, destination))


def _identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _same_inode(a, b):
    return (a.st_dev, a.st_ino) == (b.st_dev, b.st_ino)


def _verify_steps(directory_fd, name, row):
    """Open a regular local file without following links; verify and flush it."""
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory_fd)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_dev != os.fstat(directory_fd).st_dev
                or info.st_size != row["expected_bytes"]):
            raise IntegrityError("unexpected file identity or length")
        with os.fdopen(fd, "rb", closefd=False) as source:
            yield from _consume_steps(source, row)
        if (_identity(os.fstat(fd)) != _identity(info)
                or _identity(os.stat(name, dir_fd=directory_fd, follow_symlinks=False)) != _identity(info)):
            raise IntegrityError("file changed during verification")
        os.fsync(fd)
        return info
    finally:
        os.close(fd)


def _verify(directory_fd, name, row):
    return _finish(_verify_steps(directory_fd, name, row))


def _remove_redundant_stage(stage_fd, staged, target_info):
    try:
        info = os.stat(staged, dir_fd=stage_fd, follow_symlinks=False)
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(info.st_mode) or not _same_inode(info, target_info):
        return False
    os.unlink(staged, dir_fd=stage_fd)
    os.fsync(stage_fd)
    return True


def _link_stage_steps(stage_fd, staged, staged_info, target_fd, filename, row):
    os.fsync(stage_fd)
    if _identity(os.stat(staged, dir_fd=stage_fd, follow_symlinks=False)) != _identity(staged_info):
        raise IntegrityError("stage changed before publication")
    try:
        os.link(staged, filename, src_dir_fd=stage_fd, dst_dir_fd=target_fd,
                follow_symlinks=False)
        final_info = staged_info
    except FileExistsError:
        final_info = yield from _verify_steps(target_fd, filename, row)
    os.fsync(target_fd)
    _remove_redundant_stage(stage_fd, staged, final_info)


def verification_failure(exc):
    if isinstance(exc, FileNotFoundError):
        return "MISSING", "file or directory absent"
    if isinstance(exc, IntegrityError):
        return "CORRUPT", str(exc)[:256]
    return "IO_ERROR", f"{type(exc).__name__}: errno={getattr(exc, 'errno', None)}"


def _names(row, frame=None, *, diagnostic_layout=False):
    try:
        if diagnostic_layout and row["frame_id"] is not None and (
                frame is None or frame["id"] != row["frame_id"] or frame["operation_id"] != row["operation_id"]):
            raise ValueError("invalid frame association")
        extension = row["relative_path"].rsplit(".", 1)[-1]
        directory, name = _media_location(row["kind"], row["id"], extension, frame,
                                          diagnostic_layout=diagnostic_layout)
        if row["relative_path"] != f"{directory}/{name}":
            raise ValueError("path does not match registered media identity")
        return directory, name
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError, OverflowError) as exc:
        raise IntegrityError("invalid managed media path") from exc


class Publication:
    """Synchronous bounded buffer on the owning Catalogue thread.

    The caller registers immutable size/hash and metadata; provides an encoded
    binary stream. No image codec, external path, motion or authority policy.
    """

    def __init__(self, catalogue):
        self.catalogue = catalogue

    def _names(self, row):
        frame = (self.catalogue.frame(row["frame_id"])
                 if self.catalogue.diagnostic_layout and row["frame_id"] is not None else None)
        return _names(row, frame, diagnostic_layout=self.catalogue.diagnostic_layout)

    @contextmanager
    def _root(self):
        fd = os.open(self.catalogue.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            yield fd
        finally:
            os.close(fd)

    def publish(self, media_id, source):
        """Persist one file; never return a completed capture-set ACK.

        Retry with identical bytes can reuse a verified final or complete staged
        file. Invalid/partial stages are retained for explicit reconciliation.
        """
        row = self.catalogue.media(media_id)
        if row is None:
            raise Conflict("unknown media")
        self.catalogue.require_unresolved(row["operation_id"])
        directory, filename = self._names(row)
        staged = f"{media_id}.part"
        with self._root() as root_fd, _managed_directory(root_fd, directory, create=True) as target_fd:
            try:
                _verify(target_fd, filename, row)
            except FileNotFoundError:
                pass
            else:
                _consume(source, row)
                os.fsync(target_fd)
                return
            if row["state"] != "PENDING":
                raise Conflict("committed media missing; reconciliation required")
            with _directory(root_fd, "staging", create=True) as stage_fd:
                try:
                    staged_info = _verify(stage_fd, staged, row)
                except FileNotFoundError:
                    self.catalogue.check_write_capacity(media_id)
                    fd = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                                 0o600, dir_fd=stage_fd)
                    with os.fdopen(fd, "wb") as stream:
                        # Keep a discoverable stage even if writing is interrupted.
                        os.fsync(stage_fd)
                        _consume(source, row, stream)
                        stream.flush()
                        os.fsync(stream.fileno())
                        staged_info = os.fstat(stream.fileno())
                else:
                    _consume(source, row)
                _finish(_link_stage_steps(stage_fd, staged, staged_info, target_fd, filename, row))

    def verify_file_steps(self, row):
        """Verify existing final bytes only; no publication or deletion."""
        directory, filename = self._names(row)
        yield 0
        with self._root() as root_fd, _managed_directory(root_fd, directory) as target_fd:
            yield from _verify_steps(target_fd, filename, row)
            os.fsync(target_fd)

    def recover_file_steps(self, row):
        """Recover from an already acquired stage; never consume a new source."""
        self.catalogue.require_unresolved(row["operation_id"])
        directory, filename = self._names(row)
        staged = f"{row['id']}.part"
        yield 0
        with self._root() as root_fd:
            # Try final first; a corrupt final is never replaced automatically.
            try:
                with _managed_directory(root_fd, directory) as target_fd:
                    info = yield from _verify_steps(target_fd, filename, row)
                    os.fsync(target_fd)
            except FileNotFoundError:
                with _directory(root_fd, "staging") as stage_fd:
                    stage_info = yield from _verify_steps(stage_fd, staged, row)
                    with _managed_directory(root_fd, directory, create=True) as target_fd:
                        yield from _link_stage_steps(stage_fd, staged, stage_info, target_fd,
                                                     filename, row)
                return "RESTORED"
            else:
                try:
                    with _directory(root_fd, "staging") as stage_fd:
                        if _remove_redundant_stage(stage_fd, staged, info):
                            return "REDUNDANT_STAGE_REMOVED"
                        os.stat(staged, dir_fd=stage_fd, follow_symlinks=False)
                        return "STAGE_RETAINED"
                except FileNotFoundError:
                    pass
                return "VERIFIED"

    def commit_set(self, operation_id, media_ids):
        """Reverify the sealed set, sync directories, commit and return durable ACK.

        A retry verifies current bytes before reissuing the same historical receipt.
        If any member is missing or corrupt, never return an ACK.
        """
        return _finish(self.commit_set_steps(operation_id, media_ids))

    def commit_set_steps(self, operation_id, media_ids):
        """Shared resumable verification; receipt returned only after root sync."""
        seal = self.catalogue.seal_set(operation_id, media_ids)
        for media_id in media_ids:
            row = self.catalogue.media(media_id)
            try:
                yield from self.verify_file_steps(row)
            except (OSError, IntegrityError) as exc:
                self.catalogue.record_availability(media_id, *verification_failure(exc))
                raise
        with self._root() as root_fd:
            os.fsync(root_fd)
            receipt = self.catalogue._commit_verified_set(operation_id, seal)
            os.fsync(root_fd)
            self.catalogue._confirm_root_sync(operation_id)
            return receipt
