"""Authenticated, read-only development access. No robot roles or control lease."""
import asyncio
import getpass
import hashlib
import hmac
import ipaddress
import json
import math
import os
import secrets
import time
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Request, WebSocket
from fastapi.responses import JSONResponse

COOKIE = "__Host-yorik_preview"
PIN_FILE = Path.home() / ".local/share/yorik-web/preview-pin.json"
ITERATIONS = 600_000
SESSION_SECONDS = 8 * 60 * 60
MAX_SESSIONS = 5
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
    pin = getpass.getpass("HUD preview PIN (exactly 6 digits): ")
    if not valid_pin(pin) or pin != getpass.getpass("Repeat PIN: "):
        raise SystemExit("PIN format or confirmation invalid.")
    salt = secrets.token_bytes(16)
    record = {"salt": salt.hex(), "hash": pin_hash(pin, salt).hex()}
    PIN_FILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with os.fdopen(os.open(PIN_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
        json.dump(record, file)
    print(f"PIN verifier provisioned: {PIN_FILE}")


class PreviewAccess:
    def __init__(self) -> None:
        self.origin = os.environ.get("YORIK_PREVIEW_ORIGIN")
        self.sessions: dict[str, float] = {}
        self.next_attempt = 0.0
        self.verifying = False
        self.failed_attempts = 0
        self.lock_until = 0.0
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
        if not PIN_FILE.is_file():
            raise RuntimeError("Provision preview PIN locally before LAN startup: python -m app.sessions.preview")
        if PIN_FILE.stat().st_mode & 0o077:
            raise RuntimeError("Preview PIN verifier must not be accessible to group/others.")
        record = json.loads(PIN_FILE.read_text())
        self.salt = bytes.fromhex(record["salt"])
        self.expected = bytes.fromhex(record["hash"])
        if len(self.salt) != 16 or len(self.expected) != 32:
            raise RuntimeError("Invalid preview PIN verifier.")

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

    def valid_session(self, request: Request | WebSocket) -> bool:
        token = request.cookies.get(COOKIE, "")
        return len(token) == 43 and self.sessions.get(token, 0) > time.monotonic()

    def state(self, request: Request) -> str:
        if not self.origin:
            return "LOCAL_PREVIEW"
        return "AUTHENTICATED" if self.valid_session(request) else "AUTH_REQUIRED"

    @staticmethod
    def response(state: str, code: int = 200) -> JSONResponse:
        return JSONResponse({"state": state, "hardware_dispatch": False}, status_code=code,
                            headers={"Cache-Control": "no-store"})

    @staticmethod
    def retry_response(state: str, seconds: float) -> JSONResponse:
        remaining = max(1, math.ceil(seconds))
        return JSONResponse({"state": state, "hardware_dispatch": False, "retry_after": remaining},
                            status_code=429, headers={"Cache-Control": "no-store", "Retry-After": str(remaining)})

    async def login(self, request: Request) -> JSONResponse:
        if not self.origin or request.headers.get("origin") != self.origin:
            return self.response("FORBIDDEN", 403)
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            return self.response("INVALID_REQUEST", 400)
        try:
            body = bytearray()
            async with asyncio.timeout(3):
                async for chunk in request.stream():
                    if len(body) + len(chunk) > MAX_BODY:
                        return self.response("INVALID_REQUEST", 413)
                    body.extend(chunk)
            data = json.loads(body)
            pin = data.get("pin") if isinstance(data, dict) else None
            if not valid_pin(pin):
                return self.response("INVALID_REQUEST", 400)
        except (ValueError, UnicodeError, TimeoutError):
            return self.response("INVALID_REQUEST", 400)

        now = time.monotonic()
        if now < self.lock_until:
            return self.retry_response("PIN_LOCKED", self.lock_until - now)
        if self.lock_until:
            self.lock_until = 0.0
            self.failed_attempts = 0
        if self.verifying or now < self.next_attempt:
            return self.retry_response("RETRY_LATER", max(1, self.next_attempt - now))
        self.verifying = True
        self.next_attempt = now + 2
        try:
            candidate = await asyncio.to_thread(pin_hash, pin, self.salt)
        finally:
            self.verifying = False
        if not hmac.compare_digest(candidate, self.expected):
            self.failed_attempts += 1
            if self.failed_attempts >= MAX_FAILED_ATTEMPTS:
                self.lock_until = time.monotonic() + LOCKOUT_SECONDS
                return self.retry_response("PIN_LOCKED", LOCKOUT_SECONDS)
            return self.response("AUTH_REQUIRED", 401)

        self.failed_attempts = 0
        now = time.monotonic()
        self.sessions = {key: expiry for key, expiry in self.sessions.items() if expiry > now}
        previous = request.cookies.get(COOKIE, "")
        if previous in self.sessions:
            del self.sessions[previous]
        if len(self.sessions) >= MAX_SESSIONS:
            return self.response("SESSION_LIMIT", 409)
        token = secrets.token_urlsafe(32)
        self.sessions[token] = now + SESSION_SECONDS
        result = self.response("AUTHENTICATED")
        result.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, secure=True,
                          httponly=True, samesite="strict", path="/")
        return result

    def logout(self, request: Request) -> JSONResponse:
        if not self.origin or request.headers.get("origin") != self.origin:
            return self.response("FORBIDDEN", 403)
        self.sessions.pop(request.cookies.get(COOKIE, ""), None)
        result = self.response("AUTH_REQUIRED")
        result.delete_cookie(COOKIE, secure=True, httponly=True, samesite="strict", path="/")
        return result


if __name__ == "__main__":
    provision_pin()
