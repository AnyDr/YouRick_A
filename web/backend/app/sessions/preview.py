"""Authenticated, read-only development access. No robot roles or control lease."""
import asyncio
import getpass
import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import time
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Request
from fastapi.responses import JSONResponse

COOKIE = "__Host-yorik_preview"
PASSWORD_FILE = Path.home() / ".local/share/yorik-web/preview-password.json"
ITERATIONS = 600_000
SESSION_SECONDS = 8 * 60 * 60
MAX_SESSIONS = 5
MAX_BODY = 1024


def password_hash(password: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, ITERATIONS)


def provision_password() -> None:
    if PASSWORD_FILE.exists():
        raise SystemExit(f"Password already provisioned at {PASSWORD_FILE}; not overwritten.")
    password = getpass.getpass("HUD preview password (12–128 characters): ")
    if not 12 <= len(password) <= 128 or password != getpass.getpass("Repeat password: "):
        raise SystemExit("Password length or confirmation invalid.")
    salt = secrets.token_bytes(16)
    record = {"salt": salt.hex(), "hash": password_hash(password, salt).hex()}
    PASSWORD_FILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with os.fdopen(os.open(PASSWORD_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
        json.dump(record, file)
    print(f"Password verifier provisioned: {PASSWORD_FILE}")


class PreviewAccess:
    def __init__(self) -> None:
        self.origin = os.environ.get("YORIK_PREVIEW_ORIGIN")
        self.sessions: dict[str, float] = {}
        self.next_attempt = 0.0
        self.verifying = False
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
        if PASSWORD_FILE.stat().st_mode & 0o077:
            raise RuntimeError("Preview password verifier must not be accessible to group/others.")
        record = json.loads(PASSWORD_FILE.read_text())
        self.salt = bytes.fromhex(record["salt"])
        self.expected = bytes.fromhex(record["hash"])
        if len(self.salt) != 16 or len(self.expected) != 32:
            raise RuntimeError("Invalid preview password verifier.")

    def allows_transport(self, request: Request) -> bool:
        if request.client is None:
            return False
        if not self.origin:
            return request.client.host in ("127.0.0.1", "::1")
        try:
            client_ip = ipaddress.IPv4Address(request.client.host)
        except ValueError:
            return False
        return (client_ip in self.network and request.url.scheme == "https"
                and request.headers.get("host") == self.host)

    def valid_session(self, request: Request) -> bool:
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
            password = data.get("password") if isinstance(data, dict) else None
            if not isinstance(password, str) or not 1 <= len(password) <= 128:
                return self.response("INVALID_REQUEST", 400)
            password.encode("utf-8")  # Reject malformed Unicode before hashing.
        except (ValueError, UnicodeError, TimeoutError):
            return self.response("INVALID_REQUEST", 400)

        now = time.monotonic()
        if self.verifying or now < self.next_attempt:
            return self.response("RETRY_LATER", 429)
        self.verifying = True
        self.next_attempt = now + 2
        try:
            candidate = await asyncio.to_thread(password_hash, password, self.salt)
        finally:
            self.verifying = False
        if not hmac.compare_digest(candidate, self.expected):
            return self.response("AUTH_REQUIRED", 401)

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
    provision_password()
