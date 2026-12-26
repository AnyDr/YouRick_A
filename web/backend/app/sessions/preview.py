"""One server-owned Preview session lifecycle; roles do not grant control authority."""
import asyncio
import getpass
import hashlib
import hmac
import ipaddress
import json
import math
import logging
from dataclasses import dataclass, field
from enum import StrEnum
import os
import secrets
import stat
import time
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from app.sessions.ownership import ControlOwnership, RecoveryCheck
from app.sessions.native_ownership import NativeUnavailable

from fastapi import Request, WebSocket
from fastapi.responses import JSONResponse

COOKIE = "__Host-yorik_preview"
SYSTEMD_CREDENTIALS = Path("/run/credentials/yorik-web.service")
PIN_FILE = (Path(os.environ["CREDENTIALS_DIRECTORY"])/"preview-pin.json"
            if os.environ.get("YORIK_SCH_REQUIRED") == "1"
            else Path.home()/".local/share/yorik-web/preview-pin.json")
ITERATIONS = 600_000
SESSION_SECONDS = 8 * 60 * 60
DEVELOPER_PIN_FILE = PIN_FILE.with_name("developer-pin.json")
LOG = logging.getLogger(__name__)
MAX_BODY = 1024
MAX_FAILED_ATTEMPTS = 5
LOCKOUT_SECONDS = 15 * 60


def valid_pin(pin: object) -> bool:
    return isinstance(pin, str) and len(pin) == 6 and pin.isascii() and pin.isdecimal()


def pin_hash(pin: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", pin.encode("ascii"), salt, ITERATIONS)


def provision_pin() -> None:
    if PIN_FILE.exists():
        raise SystemExit(f"PIN already provisioned at {PIN_FILE}; not overwritten.")
    pin = getpass.getpass("Inspector PIN (exactly 6 digits): ")
    if not valid_pin(pin) or pin != getpass.getpass("Repeat PIN: "):
        raise SystemExit("PIN format or confirmation invalid.")
    salt = secrets.token_bytes(16)
    record = {"salt": salt.hex(), "hash": pin_hash(pin, salt).hex()}
    PIN_FILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with os.fdopen(os.open(PIN_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
        json.dump(record, file)
    print(f"PIN verifier provisioned: {PIN_FILE}")

class Role(StrEnum):
    INSPECTOR = "INSPECTOR"
    OBSERVER = "OBSERVER"
    DEVELOPER = "DEVELOPER"


ROLE_LIMITS = {Role.INSPECTOR: 1, Role.OBSERVER: 3, Role.DEVELOPER: 1}


@dataclass(frozen=True)
class Session:
    role: Role
    expires: float
    # Independent non-credential identity; retained only through elevation.
    session_id: str = field(default_factory=lambda: uuid4().hex)
    credential_epoch: str = field(default_factory=lambda: str(uuid4()))

    @property
    def is_inspector(self) -> bool:
        return self.role == Role.INSPECTOR

    @property
    def is_developer(self) -> bool:
        return self.role == Role.DEVELOPER


def read_verifier(path: Path, *, systemd: bool = False) -> tuple[bytes, bytes]:
    if systemd:
        # PID 1 projects root-owned credentials into the service mount namespace.
        # The observed 0440 mode includes group-class/ACL read permission; it is
        # not equivalent to a group-readable mutable file in the owner's HOME.
        if (os.environ.get("CREDENTIALS_DIRECTORY") != str(SYSTEMD_CREDENTIALS)
                or path.parent != SYSTEMD_CREDENTIALS
                or path.name not in ("preview-pin.json", "developer-pin.json")):
            raise ValueError("Unexpected systemd credential path")
        directory = os.open(SYSTEMD_CREDENTIALS, os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        finally:
            os.close(directory)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or (info.st_uid, info.st_gid) != (0, 0)
                    or stat.S_IMODE(info.st_mode) not in (0o400, 0o440)
                    or not os.fstatvfs(stream.fileno()).f_flag & os.ST_RDONLY):
                raise ValueError("Invalid systemd credential ownership, mode or mount")
            data = stream.read(65537)
        if len(data) > 65536:
            raise ValueError("PIN credential oversized")
        record = json.loads(data)
        if not isinstance(record, dict) or set(record) != {"salt", "hash"}:
            raise ValueError("Malformed systemd PIN verifier")
    else:
        # Keep the original, stricter owner-file rule for isolated development.
        if not path.is_file() or path.stat().st_mode & 0o077:
            raise ValueError("Missing or insecure PIN verifier")
        record = json.loads(path.read_text())
    salt, expected = bytes.fromhex(record["salt"]), bytes.fromhex(record["hash"])
    if len(salt) != 16 or len(expected) != 32:
        raise ValueError("Malformed PIN verifier")
    return salt, expected


class BodyTooLarge(Exception):
    pass


async def json_object(request: Request, *, distinguish_oversize: bool = False) -> dict | None:
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        return None
    try:
        body = bytearray()
        async with asyncio.timeout(3):
            async for chunk in request.stream():
                if len(body) + len(chunk) > MAX_BODY:
                    if distinguish_oversize:
                        raise BodyTooLarge
                    return None
                body.extend(chunk)
        value = json.loads(body)
        return value if isinstance(value, dict) else None
    except (ValueError, UnicodeError, TimeoutError):
        return None


class PinGate:
    """Independent bounded credential verification for each PIN, not a session."""
    def __init__(self) -> None:
        self.verifier: tuple[bytes, bytes] | None = None
        self.verifying = False
        self.next_attempt = 0.0
        self.failed = 0
        self.lock_until = 0.0

    async def verify(self, request: Request, role: Role, denied_state: str) -> JSONResponse | None:
        if self.verifier is None:
            return PreviewAccess.response("FORBIDDEN", 403)
        try:
            data = await json_object(request, distinguish_oversize=role == Role.INSPECTOR)
        except BodyTooLarge:
            return PreviewAccess.response("INVALID_REQUEST", 413)
        if data is None or set(data) != {"pin"} or not valid_pin(data["pin"]):
            return PreviewAccess.response("INVALID_REQUEST", 400)
        now = time.monotonic()
        if now < self.lock_until:
            return PreviewAccess.retry_response("PIN_LOCKED", self.lock_until - now)
        if self.lock_until:
            self.failed = 0
            self.lock_until = 0
        if self.verifying or now < self.next_attempt:
            return PreviewAccess.retry_response("RETRY_LATER", max(1, self.next_attempt - now))
        self.verifying = True
        self.next_attempt = now + 2
        salt, expected = self.verifier

        async def check() -> JSONResponse | None:
            try:
                candidate = await asyncio.to_thread(pin_hash, data["pin"], salt)
                if not hmac.compare_digest(candidate, expected):
                    self.failed += 1
                    if self.failed >= MAX_FAILED_ATTEMPTS:
                        self.lock_until = time.monotonic() + LOCKOUT_SECONDS
                        LOG.warning("%s PIN attempts locked", role)
                        return PreviewAccess.retry_response("PIN_LOCKED", LOCKOUT_SECONDS)
                    LOG.warning("%s authorization denied", role)
                    return PreviewAccess.response(denied_state, 401)
                self.failed = 0
                return None
            finally:
                self.verifying = False

        task = asyncio.create_task(check())
        # A cancelled HTTP waiter cannot release the hash gate early or suppress
        # failed-attempt accounting. It cannot reach session admission either.
        task.add_done_callback(lambda done: None if done.cancelled() else done.exception())
        return await asyncio.shield(task)


class PreviewAccess:
    def __init__(self, *, recovery_ready: RecoveryCheck | None = None, native=None) -> None:
        self.origin = os.environ.get("YORIK_PREVIEW_ORIGIN")
        self.sessions: dict[str, Session] = {}
        self.native = native
        self.ownership = None if native is not None else ControlOwnership(
            self._session_is_current, recovery_ready=recovery_ready)
        self._mutating = False
        self._rotating_token = None
        self._rotation_cancelled = False
        self.inspector_pin = PinGate()
        self.developer_pin = PinGate()
        required = os.environ.get("YORIK_SCH_REQUIRED") == "1"
        if required and (native is None or not self.origin):
            raise RuntimeError("Operational native authority and HTTPS required")
        if not self.origin:
            return  # Preserve the loopback-only desktop development path.
        parsed = urlsplit(self.origin)
        if (parsed.scheme != "https" or not parsed.hostname or not parsed.port
                or self.origin != f"https://{parsed.hostname}:{parsed.port}"):
            raise RuntimeError("YORIK_PREVIEW_ORIGIN must be an exact HTTPS IPv4 origin including port.")
        host = ipaddress.IPv4Address(parsed.hostname)
        self.network = ipaddress.IPv4Network(os.environ["YORIK_PREVIEW_NETWORK"])
        if host not in self.network or not self.network.is_private:
            raise RuntimeError("Preview host must belong to the configured private development network.")
        self.host = parsed.netloc
        try:
            self.inspector_pin.verifier = read_verifier(PIN_FILE, systemd=required)
        except (OSError, ValueError, TypeError, KeyError) as error:
            if required:
                raise RuntimeError("Operational Inspector verifier unavailable: "+type(error).__name__) from error
            raise RuntimeError("Provision or repair Inspector PIN locally: python -m app.sessions.preview") from error
        try:
            self.developer_pin.verifier = read_verifier(DEVELOPER_PIN_FILE, systemd=required)
        except (OSError, ValueError, TypeError, KeyError) as error:
            if required:
                raise RuntimeError("Operational Developer verifier unavailable: "+type(error).__name__) from error
            LOG.warning("Developer authorization unavailable: invalid or missing local verifier")

    def _allows_transport(self, connection: Request | WebSocket, secure_scheme: str) -> bool:
        if connection.client is None:
            return False
        if not self.origin:
            return connection.client.host in ("127.0.0.1", "::1")
        try:
            client_ip = ipaddress.IPv4Address(connection.client.host)
        except ValueError:
            return False
        return (client_ip in self.network and connection.url.scheme == secure_scheme
                and connection.headers.get("host") == self.host)

    def allows_transport(self, request: Request) -> bool:
        return self._allows_transport(request, "https")

    def allows_state_socket(self, socket: WebSocket) -> bool:
        if len(socket.headers.getlist("host")) != 1 or len(socket.headers.getlist("origin")) != 1:
            return False
        try:
            if not self._allows_transport(socket, "wss"):
                return False
        except ValueError:
            return False
        if self.origin:
            return socket.headers.get("origin") == self.origin
        # Explicit loopback development only; prevent cross-site and DNS-rebinding
        # upgrades even when the network peer is localhost.
        host = socket.headers.get("host", "")
        try:
            parsed = urlsplit("http://" + host)
            return (socket.url.scheme == "ws"
                    and parsed.hostname in ("localhost", "127.0.0.1", "::1")
                    and parsed.netloc == host and parsed.username is None
                    and parsed.password is None and not parsed.path
                    and not parsed.query and not parsed.fragment
                    and (parsed.port is None or parsed.port > 0)
                    and socket.headers.get("origin") == "http://" + host)
        except ValueError:
            return False

    def session(self, request: Request | WebSocket) -> Session | None:
        if self.native is not None and not self.native.available:
            return None
        token = request.cookies.get(COOKIE, "")
        record = self.sessions.get(token) if len(token) == 43 else None
        return record if record is not None and record.expires > time.monotonic() else None

    def valid_session(self, request: Request | WebSocket) -> bool:
        return self.session(request) is not None

    def role(self, request: Request | WebSocket) -> Role | None:
        record = self.session(request)
        return record.role if record is not None else None

    def state(self, request: Request) -> str:
        if not self.origin:
            return "LOCAL_PREVIEW"
        return "AUTHENTICATED" if self.valid_session(request) else "AUTH_REQUIRED"

    @staticmethod
    def response(state: str, code: int = 200, *, role: Role | None = None) -> JSONResponse:
        body = {"state": state, "hardware_dispatch": False}
        if role is not None:
            body["role"] = role
        return JSONResponse(body, status_code=code, headers={"Cache-Control": "no-store"})

    @staticmethod
    def retry_response(state: str, seconds: float) -> JSONResponse:
        remaining = max(1, math.ceil(seconds))
        return JSONResponse({"state": state, "hardware_dispatch": False, "retry_after": remaining},
                            status_code=429, headers={"Cache-Control": "no-store", "Retry-After": str(remaining)})

    def post_allowed(self, request: Request) -> bool:
        return bool(self.origin and self.allows_transport(request)
                    and request.headers.getlist("origin") == [self.origin]
                    and request.headers.getlist("host") == [self.host])

    def _session_is_current(self, session: Session) -> bool:
        # Identity (not equal fields) and the existing hard expiry. At most five sessions.
        return session.expires > time.monotonic() and any(record is session for record in self.sessions.values())

    def _prune(self) -> None:
        now = time.monotonic()
        self.sessions = {key: record for key, record in self.sessions.items() if record.expires > now}
        if self.ownership is not None:
            self.ownership.reconcile()

    def _occupied(self, role: Role) -> bool:
        self._prune()
        return sum(record.role == role for record in self.sessions.values()) >= ROLE_LIMITS[role]

    async def _issue(self, role: Role, state: str, *, expires: float | None = None,
               previous: str | None = None) -> JSONResponse:
        # No await between capacity check and reservation of the mutation lane.
        if self.native is not None and self._mutating:
            return self.retry_response("RETRY_LATER", 1)
        if self.native is not None and not self.native.available:
            return self.response("AUTHORITY_UNAVAILABLE", 503)
        deadline = expires if expires is not None else time.monotonic() + SESSION_SECONDS
        token = secrets.token_urlsafe(32)
        original = self.sessions.pop(previous, None) if previous is not None else None
        record = Session(role, deadline, original.session_id) if original is not None else Session(role, deadline)
        if self.native is not None:
            self._mutating = True
            self._rotating_token = previous
            self._rotation_cancelled = False
            try:
                # The old cookie is already invalid. Publish the new one only
                # after exact event ACK or the client's status-only reconciliation.
                if original is None:
                    await self.native.session_event("REGISTER", record)
                else:
                    await self.native.session_event("ROTATE", original, record)
                    if self._rotation_cancelled:
                        # Logout using the old token while rotation is in flight
                        # must not publish the replacement credential afterward.
                        await self.native.session_event("LOGOUT", record)
                        return self.response("AUTH_REQUIRED", 409)
                if deadline <= time.monotonic() or not self.native.available:
                    raise NativeUnavailable("session expired during admission")
            except NativeUnavailable:
                self.native.retire()
                self.sessions.clear()
                return self.response("AUTHORITY_UNAVAILABLE", 503)
            except BaseException:
                self.native.retire()
                self.sessions.clear()
                raise
            finally:
                self._mutating = False
                self._rotating_token = None
                self._rotation_cancelled = False
        self.sessions[token] = record
        if self.native is None and original is not None:
            self.ownership.session_elevated(original, record)
        response = self.response(state, role=role)
        response.set_cookie(COOKIE, token, max_age=max(1, math.ceil(deadline - time.monotonic())),
                            secure=True, httponly=True, samesite="strict", path="/")
        LOG.info("%s session admitted", role)
        return response

    async def login(self, request: Request) -> JSONResponse:
        if not self.post_allowed(request):
            return self.response("FORBIDDEN", 403)
        if self.valid_session(request):
            return self.response("SESSION_ACTIVE", 409)
        failure = await self.inspector_pin.verify(request, Role.INSPECTOR, "AUTH_REQUIRED")
        if failure is not None:
            return failure
        if self.valid_session(request):
            return self.response("SESSION_ACTIVE", 409)
        if self._occupied(Role.INSPECTOR):
            return self.response("INSPECTOR_OCCUPIED", 409)
        return await self._issue(Role.INSPECTOR, "AUTHENTICATED")

    async def observe(self, request: Request) -> JSONResponse:
        if not self.post_allowed(request):
            return self.response("FORBIDDEN", 403)
        if self.valid_session(request):
            return self.response("SESSION_ACTIVE", 409)
        if self._occupied(Role.OBSERVER):
            return self.response("OBSERVER_LIMIT", 409)
        return await self._issue(Role.OBSERVER, "AUTHENTICATED")

    async def authorize_developer(self, request: Request, *, state: str = "AUTHENTICATED") -> JSONResponse:
        original = self.session(request)
        if not self.post_allowed(request) or original is None:
            return self.response("FORBIDDEN", 403)
        if original.role == Role.DEVELOPER:
            return self.response(state, role=Role.DEVELOPER)
        failure = await self.developer_pin.verify(request, Role.DEVELOPER, "DEVELOPER_REQUIRED")
        if failure is not None:
            return failure
        if self.session(request) is not original:
            return self.response("FORBIDDEN", 403)
        if self._occupied(Role.DEVELOPER):
            return self.response("DEVELOPER_OCCUPIED", 409)
        # Elevation rotates the cookie and revokes the old credential immediately.
        # The hard expiry is unchanged; an existing owner is retained with a
        # new ownership generation. Elevation never acquires new authority.
        return await self._issue(Role.DEVELOPER, state, expires=original.expires,
                           previous=request.cookies.get(COOKIE))

    async def logout(self, request: Request) -> JSONResponse:
        if not self.post_allowed(request):
            return self.response("FORBIDDEN", 403)
        token = request.cookies.get(COOKIE, "")
        if self.native is not None and token == self._rotating_token:
            self._rotation_cancelled = True
        record = self.sessions.pop(token, None)
        if record is not None:
            if self.native is None:
                self.ownership.session_ended(record)
            elif self.native.available and record.expires > time.monotonic():
                try:
                    await self.native.session_event("LOGOUT", record)
                except NativeUnavailable:
                    self.native.retire()
                    self.sessions.clear()
                    # Local revocation succeeded, but native outcome is unknown.
                    return self.response("AUTHORITY_UNAVAILABLE", 503)
                except BaseException:
                    self.native.retire()
                    self.sessions.clear()
                    raise
            LOG.info("%s session logged out", record.role)
        result = self.response("AUTH_REQUIRED")
        result.delete_cookie(COOKIE, secure=True, httponly=True, samesite="strict", path="/")
        return result


if __name__ == "__main__":
    provision_pin()
