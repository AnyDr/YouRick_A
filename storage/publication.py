"""Publish registered media without overwriting bytes; ACK only complete sets.

Linux local filesystem, one trusted Catalogue owner. A staged or linked file
is not itself a durable set receipt. B.3 owns incomplete-file reconciliation.
"""

from contextlib import contextmanager
import hashlib
import os
import re
import stat

from storage.catalogue import CatalogueError, Conflict

CHUNK_BYTES = 1024 * 1024


class IntegrityError(CatalogueError):
    """Bytes or managed filesystem identity differ from the catalogue."""


@contextmanager
def _directory(parent_fd, name, *, create=False):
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


def _consume(source, row, destination=None):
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
    if source.read(1) != b"" or digest.hexdigest() != row["expected_sha256"]:
        raise IntegrityError("media size or SHA-256 mismatch")


def _verify(directory_fd, name, row):
    """Open a regular local file without following links; verify and flush it."""
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory_fd)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_dev != os.fstat(directory_fd).st_dev
                or info.st_size != row["expected_bytes"]):
            raise IntegrityError("unexpected file identity or length")
        with os.fdopen(fd, "rb", closefd=False) as source:
            _consume(source, row)
        os.fsync(fd)
        return info
    finally:
        os.close(fd)


def _names(row):
    directory = row["kind"].lower()
    name = row["relative_path"].removeprefix(directory + "/")
    if (directory not in ("working", "archive", "cache")
            or not re.fullmatch(re.escape(row["id"]) + r"\.[a-z0-9]{1,10}", name)
            or row["relative_path"] != f"{directory}/{name}"):
        raise IntegrityError("invalid managed media path")
    return directory, name


class Publication:
    """Synchronous bounded buffer on the owning Catalogue thread.

    The caller registers immutable size/hash and metadata; provides an encoded
    binary stream. No image codec, external path, motion or authority policy.
    """

    def __init__(self, catalogue):
        self.catalogue = catalogue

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
        directory, filename = _names(row)
        staged = f"{media_id}.part"
        with self._root() as root_fd, _directory(root_fd, directory, create=True) as target_fd:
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
                os.fsync(stage_fd)
                try:
                    # Same-filesystem hard link is atomic and refuses overwrite.
                    os.link(staged, filename, src_dir_fd=stage_fd, dst_dir_fd=target_fd,
                            follow_symlinks=False)
                    final_info = staged_info
                except FileExistsError:
                    final_info = _verify(target_fd, filename, row)
                os.fsync(target_fd)
                # Remove only our redundant staging name, never a sole copy.
                if (staged_info.st_dev, staged_info.st_ino) == (final_info.st_dev, final_info.st_ino):
                    os.unlink(staged, dir_fd=stage_fd)
                    os.fsync(stage_fd)

    def commit_set(self, operation_id, media_ids):
        """Reverify the sealed set, sync directories, commit and return durable ACK.

        A retry verifies current bytes before reissuing the same historical receipt.
        If any member is missing or corrupt, never return an ACK.
        """
        seal = self.catalogue.seal_set(operation_id, media_ids)
        with self._root() as root_fd:
            for media_id in media_ids:
                row = self.catalogue.media(media_id)
                directory, filename = _names(row)
                with _directory(root_fd, directory) as target_fd:
                    _verify(target_fd, filename, row)
                    os.fsync(target_fd)
            os.fsync(root_fd)
            receipt = self.catalogue._commit_verified_set(operation_id, seal)
            os.fsync(root_fd)
            return receipt
