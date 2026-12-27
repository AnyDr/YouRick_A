"""Small bounded local ZeroMQ transport. No service/device or role policy."""

from dataclasses import dataclass
import errno
import fcntl
import os
from pathlib import Path
import socket
import stat
from threading import current_thread
import time
from uuid import uuid4

import zmq

MAX_MESSAGE_BYTES = 64 * 1024
MAX_ENDPOINT_MESSAGE_BYTES = 1024 * 1024  # explicit bounded bulk endpoint only
MAX_TIMEOUT_MS = 5000
HWM = 4  # per-peer message watermark, not a global memory limit
MAX_EXTRA_PARTS = 8


class TransportError(RuntimeError):
    def __init__(self, code, detail=""):
        self.code = code
        super().__init__(f"{code}: {detail}" if detail else code)


@dataclass(frozen=True)
class SharedAccess:
    """Explicit Linux server owner/group (not a credential)."""
    owner: int
    group: int


@dataclass(frozen=True)
class RoutedMessage:
    route: bytes
    payload: bytes


def _timeout(value, *, zero=False):
    if type(value) is not int or not int(not zero) <= value <= MAX_TIMEOUT_MS:
        raise ValueError("invalid bounded timeout")
    return value


def _payload(value, limit=MAX_MESSAGE_BYTES):
    if type(value) is not bytes or not 0 < len(value) <= limit:
        raise TransportError("INVALID_SIZE", "one nonempty bounded binary frame required")
    return value


def _no_acl(path, name):
    try:
        os.getxattr(path, name, follow_symlinks=False)
    except OSError as exc:
        if exc.errno not in (errno.ENODATA, errno.ENOTSUP):
            raise
    else:
        raise ValueError("IPC_ACL_REFUSED")


def _shared_path(path, access, *, allow_absent=False):
    if (not isinstance(access, SharedAccess) or type(access.owner) is not int
            or type(access.group) is not int or access.owner <= 0 or access.group <= 0
            or os.getuid() != os.geteuid() or os.getgid() != os.getegid()):
        raise ValueError("IPC_SHARED_IDENTITY")
    info = path.parent.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != access.owner
            or info.st_gid != access.group or stat.S_IMODE(info.st_mode) != 0o2750):
        raise ValueError("IPC_SHARED_PERMISSIONS")
    _no_acl(path.parent, "system.posix_acl_access")
    _no_acl(path.parent, "system.posix_acl_default")
    for ancestor in path.parent.parents:
        info = ancestor.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o22:
            raise ValueError("IPC_UNTRUSTED_ANCESTOR")
    try:
        info = path.lstat()  # shared clients require a bound endpoint
    except FileNotFoundError:
        if allow_absent:
            return path
        raise
    if (not stat.S_ISSOCK(info.st_mode) or info.st_uid != access.owner
            or info.st_gid != access.group or stat.S_IMODE(info.st_mode) != 0o660):
        raise ValueError("IPC_SHARED_PERMISSIONS")
    _no_acl(path, "system.posix_acl_access")
    return path


def _path(value, access=None, *, reconcile=False):
    path = Path(value)
    if not path.is_absolute() or path.parent.resolve(strict=True) != path.parent:
        raise ValueError("absolute canonical IPC path required")
    if len(os.fsencode(path)) > 107 or path.name in ("", ".", ".."):
        raise ValueError("IPC path exceeds Linux address limit or is invalid")
    if access is not None:
        return _shared_path(path, access, allow_absent=reconcile)
    info = path.parent.stat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) != 0o700):
        raise ValueError("IPC parent must be an owner-private mode 0700 directory")
    try:
        info = path.lstat()
    except FileNotFoundError:
        pass
    else:
        if not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.getuid():
            raise ValueError("existing IPC entry is not an owned socket")
    return path


def _acquire_endpoint_lock(path, *, create):
    lock_path = path.with_name(path.name + ".lock")
    flags = os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK
    if create:
        flags |= os.O_CREAT
    fd = os.open(lock_path, flags, 0o600)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or stat.S_IMODE(info.st_mode) != 0o600):
            raise ValueError("invalid endpoint lock")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise TransportError("ENDPOINT_OWNED") from exc
        return fd
    except BaseException:
        os.close(fd)
        raise


def _socket_identity(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.getuid():
        raise TransportError("ENDPOINT_CHANGED", "not an owned socket")
    return info.st_dev, info.st_ino, info.st_ctime_ns


def _kernel_endpoint_present(path):
    """Linux registry also detects bound but non-listening local sockets.

    Relative names with the same basename are ambiguous and fail closed;
    no attempt to infer another process's working directory or namespace.
    """
    target = os.fsencode(path)
    name = os.fsencode(path.name)
    with open("/proc/net/unix", "rb") as stream:
        if stream.readline().split() != [b"Num", b"RefCount", b"Protocol", b"Flags",
                                         b"Type", b"St", b"Inode", b"Path"]:
            raise TransportError("ENDPOINT_PROBE_FAILED", "unexpected Linux socket registry")
        for index, line in enumerate(stream):
            if index >= 65536:
                raise TransportError("ENDPOINT_PROBE_FAILED", "socket registry limit")
            fields = line.rstrip(b"\n").split(maxsplit=7)
            if len(fields) not in (7, 8):
                raise TransportError("ENDPOINT_PROBE_FAILED", "invalid socket registry row")
            if len(fields) == 8:
                address = fields[7]
                if (address == target or (not address.startswith((b"/", b"@"))
                                          and address.rsplit(b"/", 1)[-1] == name)):
                    return True
    return False


def _confirm_inactive(path):
    # A connection probe sends no application message. Only ECONNREFUSED
    # plus an absent kernel registration is accepted; uncertainty is not stale.
    try:
        if _kernel_endpoint_present(path):
            raise TransportError("ENDPOINT_ACTIVE")
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
            probe.settimeout(0.25)
            result = probe.connect_ex(os.fspath(path))
        if result == 0:
            raise TransportError("ENDPOINT_ACTIVE")
        if result != errno.ECONNREFUSED:
            raise TransportError("ENDPOINT_PROBE_FAILED", str(result))
        if _kernel_endpoint_present(path):
            raise TransportError("ENDPOINT_ACTIVE")
    except OSError as exc:
        raise TransportError("ENDPOINT_PROBE_FAILED", str(exc)) from exc


def reconcile_stale_endpoint(value, *, access=None):
    """Explicit local Linux recovery, never called by bind or automatically.

    Trust boundary: cooperating same-UID owners in the same Linux namespace.
    Shared recovery is explicit and exclusively the endpoint owner's operation;
    the supervisor must stop the previous owner first. No shared reader/writer
    group member may reconcile. Retain the lock and refuse unknown, replaced,
    active or incorrectly permissioned sockets.
    """
    if access is not None:
        if not isinstance(access, SharedAccess) or os.getuid() != access.owner or os.geteuid() != access.owner:
            raise ValueError("IPC_RECONCILE_OWNER_REQUIRED")
        path = _path(value, access, reconcile=True)
    else:
        path = _path(value)
    try:
        fd = _acquire_endpoint_lock(path, create=False)
    except FileNotFoundError as exc:
        if _socket_identity(path) is None:
            return "ABSENT"
        raise TransportError("ENDPOINT_LOCK_MISSING") from exc
    try:
        identity = _socket_identity(path)
        if identity is None:
            return "ABSENT"
        if access is not None:
            _shared_path(path, access)
        _confirm_inactive(path)
        if _socket_identity(path) != identity:
            raise TransportError("ENDPOINT_CHANGED", "replacement left untouched")
        lock = path.with_name(path.name + ".lock").lstat()
        held = os.fstat(fd)
        if (lock.st_dev, lock.st_ino) != (held.st_dev, held.st_ino):
            raise TransportError("ENDPOINT_CHANGED", "endpoint lock replaced")
        if access is not None:
            _shared_path(path, access)
            if _socket_identity(path) != identity:
                raise TransportError("ENDPOINT_CHANGED", "replacement left untouched")
        path.unlink()
        return "REMOVED_STALE"
    finally:
        os.close(fd)


def _remaining(deadline_ns):
    return max(0, (deadline_ns - time.monotonic_ns() + 999999) // 1000000)


class _Socket:
    """One thread owns one socket and its private context."""

    _max_message_bytes = MAX_MESSAGE_BYTES

    def __init__(self, path, kind, *, max_message_bytes=MAX_MESSAGE_BYTES, hwm=HWM, access=None, bind_owner=False):
        if (type(max_message_bytes) is not int or not 1 <= max_message_bytes <= MAX_ENDPOINT_MESSAGE_BYTES
                or type(hwm) is not int or not 1 <= hwm <= HWM):
            raise ValueError("invalid bounded endpoint limits")
        self._max_message_bytes = max_message_bytes
        # A shared ROUTER may bind only as the configured server owner.
        if bind_owner and access is not None and (not isinstance(access, SharedAccess)
                or os.getuid() != access.owner or os.geteuid() != access.owner):
            raise ValueError("IPC_BIND_OWNER_REQUIRED")
        self.path = _path(path, access, reconcile=bind_owner)
        self._thread = current_thread()
        self._context = None
        self._socket = None
        self._context = zmq.Context(io_threads=1)
        try:
            self._socket = self._context.socket(kind)
            self._socket.setsockopt(zmq.LINGER, 0)
            self._socket.setsockopt(zmq.SNDHWM, hwm)
            self._socket.setsockopt(zmq.RCVHWM, hwm)
            self._socket.setsockopt(zmq.MAXMSGSIZE, max_message_bytes)
        except BaseException:
            self.close()
            raise

    def _owner(self):
        if current_thread() is not self._thread:
            raise TransportError("WRONG_THREAD")

    def _check(self):
        self._owner()
        if self._socket is None:
            raise TransportError("CLOSED")

    def close(self):
        self._owner()
        if self._socket is not None:
            self._socket.close(linger=0)
            self._socket = None
        if self._context is not None:
            self._context.term()
            self._context = None

    def __enter__(self):
        self._check()
        return self

    def __exit__(self, *_):
        self.close()

    def _read(self, expected):
        # Do not use recv_multipart: application memory must not accumulate
        # an arbitrarily long list of frames. libzmq buffering is separate.
        frames = []
        for index in range(expected):
            if index and not self._socket.getsockopt(zmq.RCVMORE):
                raise TransportError("INVALID_FRAMING")
            frames.append(self._socket.recv(flags=zmq.DONTWAIT))
        if self._socket.getsockopt(zmq.RCVMORE):
            for _ in range(MAX_EXTRA_PARTS):
                self._socket.recv(flags=zmq.DONTWAIT)
                if not self._socket.getsockopt(zmq.RCVMORE):
                    raise TransportError("INVALID_FRAMING")
            # Refuse to drain an unbounded malformed multipart sequence.
            self.close()
            raise TransportError("FRAMING_LIMIT", "socket retired")
        return frames


class LocalRouter(_Socket):
    """Sole bound endpoint owner. No arbitrary path unlink or replay."""

    def __init__(self, path, *, max_message_bytes=MAX_MESSAGE_BYTES, hwm=HWM, access=None):
        self._lock = None
        self._bound_identity = None
        super().__init__(path, zmq.ROUTER, max_message_bytes=max_message_bytes, hwm=hwm,
                         access=access, bind_owner=True)
        try:
            self._lock = _acquire_endpoint_lock(self.path, create=True)
            # libzmq bind can replace an existing Unix socket. Never let it
            # silently replace one, even if it appears stale.
            if self.path.exists() or self.path.is_symlink():
                raise TransportError("ENDPOINT_EXISTS", "explicit reconciliation required")
            self._socket.setsockopt(zmq.ROUTER_MANDATORY, 1)
            self._socket.setsockopt(zmq.ROUTER_HANDOVER, 0)
            self._socket.bind("ipc://" + str(self.path))
            # Some libzmq builds leave the filesystem socket after close.
            # Record only the node created by this successful, locked bind.
            info = self.path.lstat()
            if not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.getuid():
                raise TransportError("ENDPOINT_CHANGED")
            self._bound_identity = (info.st_dev, info.st_ino)
            if access is not None:
                # The setgid 2750 parent admits only the designated group.
                # libzmq creates the inode; restrict and revalidate it before
                # processing any messages, as the existing C++ ROUTER does.
                if info.st_gid != access.group:
                    raise TransportError("ENDPOINT_CHANGED", "unexpected inherited group")
                # This directory cannot be modified by a connector. Use the
                # portable chmod on our just-created inode, then revalidate.
                os.chmod(self.path, 0o660)
                _shared_path(self.path, access)
                current = self.path.lstat()
                if (current.st_dev, current.st_ino) != self._bound_identity:
                    raise TransportError("ENDPOINT_CHANGED")
        except zmq.ZMQError as exc:
            self.close()
            raise TransportError("BIND_FAILED", str(exc)) from exc
        except BaseException:
            self.close()
            raise

    def _remove_owned_endpoint(self):
        if self._bound_identity is None:
            return
        try:
            info = self.path.lstat()
        except FileNotFoundError:
            return  # libzmq or normal platform cleanup already removed it
        if (not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.getuid()
                or (info.st_dev, info.st_ino) != self._bound_identity):
            raise TransportError("ENDPOINT_CHANGED", "replacement left untouched")
        self.path.unlink()

    def close(self):
        self._owner()
        try:
            super().close()
            # The cooperative endpoint lock remains held until cleanup is
            # complete. Never remove an unverified pre-existing socket.
            if self._lock is not None:
                self._remove_owned_endpoint()
        finally:
            self._bound_identity = None
            if self._lock is not None:
                os.close(self._lock)
                self._lock = None

    def receive(self, timeout_ms=1000):
        self._check()
        try:
            if not self._socket.poll(_timeout(timeout_ms, zero=True), zmq.POLLIN):
                return None
            route, data = self._read(2)
            if not 0 < len(route) <= 255:
                raise TransportError("INVALID_ROUTE")
            return RoutedMessage(route, _payload(data, self._max_message_bytes))
        except zmq.ZMQError as exc:
            self.close()
            raise TransportError("RECEIVE_FAILED", "socket retired") from exc

    def reply(self, request, data):
        self._check()
        data = _payload(data, self._max_message_bytes)
        if (not isinstance(request, RoutedMessage) or type(request.route) is not bytes
                or not 0 < len(request.route) <= 255):
            raise TransportError("INVALID_ROUTE")
        try:
            self._socket.send(request.route, flags=zmq.SNDMORE | zmq.DONTWAIT)
        except zmq.ZMQError as exc:
            # No first frame accepted: a disconnected/backpressured route
            # must not retire an otherwise healthy endpoint.
            if exc.errno in (zmq.EHOSTUNREACH, zmq.EAGAIN):
                raise TransportError("ROUTE_UNAVAILABLE") from exc
            self.close()
            raise TransportError("SEND_FAILED", "socket retired") from exc
        try:
            self._socket.send(data, flags=zmq.DONTWAIT)
        except zmq.ZMQError as exc:
            # First frame accepted; multipart state may be uncertain.
            # Never silently queue or replay an ambiguous result.
            self.close()
            raise TransportError("SEND_FAILED", "socket retired") from exc


class LocalDealer(_Socket):
    """Synchronous one-outstanding exchange; retire on uncertain delivery."""

    def __init__(self, path, *, max_message_bytes=MAX_MESSAGE_BYTES, hwm=HWM, access=None):
        super().__init__(path, zmq.DEALER, max_message_bytes=max_message_bytes, hwm=hwm, access=access)
        try:
            self._socket.setsockopt(zmq.IMMEDIATE, 1)
            self._socket.setsockopt(zmq.ROUTING_ID, uuid4().hex.encode("ascii"))
            self._socket.connect("ipc://" + str(self.path))
        except zmq.ZMQError as exc:
            self.close()
            raise TransportError("CONNECT_FAILED", str(exc)) from exc
        except BaseException:
            self.close()
            raise

    def exchange(self, data, timeout_ms=1000):
        self._check()
        data = _payload(data, self._max_message_bytes)
        deadline = time.monotonic_ns() + _timeout(timeout_ms) * 1000000
        try:
            if not self._socket.poll(_remaining(deadline), zmq.POLLOUT):
                raise TransportError("SEND_TIMEOUT")
            if time.monotonic_ns() >= deadline:
                raise TransportError("SEND_TIMEOUT")
            self._socket.send(data, flags=zmq.DONTWAIT)
            if not self._socket.poll(_remaining(deadline), zmq.POLLIN):
                raise TransportError("REPLY_TIMEOUT")
            (reply,) = self._read(1)
            if time.monotonic_ns() >= deadline:
                raise TransportError("REPLY_TIMEOUT")
            return _payload(reply, self._max_message_bytes)
        except TransportError:
            self.close()
            raise
        except zmq.ZMQError as exc:
            self.close()
            raise TransportError("EXCHANGE_FAILED", "socket retired") from exc


class LocalSubscriber(_Socket):
    """Bounded single-frame PUB/SUB receiver. No delivery or freshness guarantee."""

    def __init__(self, path, *, access=None):
        super().__init__(path, zmq.SUB, access=access)
        try:
            self._socket.setsockopt(zmq.SUBSCRIBE, b"")
            self._socket.connect("ipc://" + str(self.path))
        except BaseException:
            self.close()
            raise

    def receive(self, timeout_ms=1000):
        self._check()
        try:
            if not self._socket.poll(_timeout(timeout_ms, zero=True), zmq.POLLIN):
                return None
            (data,) = self._read(1)
            return _payload(data, self._max_message_bytes)
        except zmq.ZMQError as exc:
            self.close()
            raise TransportError("RECEIVE_FAILED", "socket retired") from exc
