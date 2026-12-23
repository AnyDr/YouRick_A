"""Limited Developer authorization and OS power requests for an isolated Pi Preview."""
import asyncio
import getpass
import hmac
import json
import logging
import os
import secrets
import time
from pathlib import Path

from fastapi import Request

from app.sessions.preview import (
    COOKIE, LOCKOUT_SECONDS, MAX_BODY, MAX_FAILED_ATTEMPTS, PIN_FILE,
    PreviewAccess, pin_hash, valid_pin,
)

DEVELOPER_PIN_FILE = Path.home() / ".local/share/yorik-web/developer-pin.json"
LOG = logging.getLogger(__name__)
POWER_METHODS = {"reboot": "Reboot", "shutdown": "PowerOff"}


def read_verifier(path: Path) -> tuple[bytes, bytes]:
    if not path.is_file() or path.stat().st_mode & 0o077:
        raise ValueError("Missing or insecure PIN verifier")
    record = json.loads(path.read_text())
    salt, expected = bytes.fromhex(record["salt"]), bytes.fromhex(record["hash"])
    if len(salt) != 16 or len(expected) != 32:
        raise ValueError("Malformed PIN verifier")
    return salt, expected


def provision_developer() -> None:
    if DEVELOPER_PIN_FILE.exists():
        raise SystemExit("Developer PIN already provisioned; not overwritten.")
    pin = getpass.getpass("Separate six-digit Developer PIN: ")
    if not valid_pin(pin) or pin != getpass.getpass("Repeat Developer PIN: "):
        raise SystemExit("Invalid PIN or confirmation.")
    salt, expected = read_verifier(PIN_FILE)
    if hmac.compare_digest(pin_hash(pin, salt), expected):
        raise SystemExit("Developer PIN must differ from Preview PIN.")
    salt = secrets.token_bytes(16)
    DEVELOPER_PIN_FILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with os.fdopen(os.open(DEVELOPER_PIN_FILE, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as file:
        json.dump({"salt": salt.hex(), "hash": pin_hash(pin, salt).hex()}, file)
    print("Developer PIN provisioned.")


async def json_object(request: Request) -> dict | None:
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        return None
    try:
        body = bytearray()
        async with asyncio.timeout(3):
            async for chunk in request.stream():
                if len(body) + len(chunk) > MAX_BODY:
                    return None
                body.extend(chunk)
        value = json.loads(body)
        return value if isinstance(value, dict) else None
    except (ValueError, UnicodeError, TimeoutError):
        return None


async def request_os_power(action: str) -> bool:
    # Fixed D-Bus methods only; no shell, arbitrary arguments, sudo or inhibitor bypass.
    process = await asyncio.create_subprocess_exec(
        "/usr/bin/busctl", "--system", "--timeout=5s", "call",
        "org.freedesktop.login1", "/org/freedesktop/login1",
        "org.freedesktop.login1.Manager", POWER_METHODS[action], "b", "false",
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
    )
    try:
        _, stderr = await asyncio.wait_for(process.communicate(), 6)
        if process.returncode != 0:
            LOG.warning("Isolated Pi OS power call failed: exit=%s error=%r",
                        process.returncode, stderr[:512].decode("utf-8", errors="replace"))
        return process.returncode == 0
    except TimeoutError:
        if process.returncode is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
        await process.wait()
        LOG.warning("Isolated Pi OS power call timed out")
        return False


class DeveloperMaintenance:
    """One Developer grant bound to a valid Preview cookie, not a control lease."""
    def __init__(self) -> None:
        self.verifier: tuple[bytes, bytes] | None = None
        self.owner: str | None = None
        self.verifying = False
        self.next_attempt = 0.0
        self.failed = 0
        self.lock_until = 0.0
        self.power_state: str | None = None
        self.task: asyncio.Task | None = None
        # Explicit trusted local bench opt-in; disabled for all normal Preview starts.
        if os.environ.get("YORIK_PREVIEW_ISOLATED_POWER") == "1":
            try:
                self.verifier = read_verifier(DEVELOPER_PIN_FILE)
            except (OSError, ValueError, TypeError, KeyError):
                LOG.error("Isolated power maintenance disabled: invalid Developer verifier")

    def enabled(self, access: PreviewAccess) -> bool:
        return bool(access.origin and self.verifier is not None)

    def authorized(self, request: Request, access: PreviewAccess) -> bool:
        if self.owner is not None and access.sessions.get(self.owner, 0) <= time.monotonic():
            self.owner = None
        return (self.enabled(access) and self.owner is not None and access.valid_session(request)
                and request.cookies.get(COOKIE) == self.owner)

    def post_allowed(self, request: Request, access: PreviewAccess) -> bool:
        return (self.enabled(access) and access.valid_session(request)
                and request.headers.getlist("origin") == [access.origin]
                and request.headers.getlist("host") == [access.host])

    def status(self, request: Request, access: PreviewAccess):
        if not self.enabled(access):
            return access.response("DISABLED")
        if not access.valid_session(request):
            return access.response("AUTH_REQUIRED", 401)
        if not self.authorized(request, access):
            return access.response("DEVELOPER_REQUIRED")
        return access.response(self.power_state or "READY")

    async def authorize(self, request: Request, access: PreviewAccess):
        if not self.post_allowed(request, access):
            return access.response("FORBIDDEN", 403)
        data = await json_object(request)
        if data is None or set(data) != {"pin"} or not valid_pin(data["pin"]):
            return access.response("INVALID_REQUEST", 400)
        now = time.monotonic()
        if now < self.lock_until:
            return access.retry_response("PIN_LOCKED", self.lock_until - now)
        if self.lock_until:
            self.failed = 0
            self.lock_until = 0
        if self.verifying or now < self.next_attempt:
            return access.retry_response("RETRY_LATER", max(1, self.next_attempt - now))
        self.verifying = True
        self.next_attempt = now + 2
        try:
            salt, expected = self.verifier
            candidate = await asyncio.to_thread(pin_hash, data["pin"], salt)
        finally:
            self.verifying = False
        if not self.post_allowed(request, access):
            return access.response("FORBIDDEN", 403)
        if not hmac.compare_digest(candidate, expected):
            self.failed += 1
            if self.failed >= MAX_FAILED_ATTEMPTS:
                self.lock_until = time.monotonic() + LOCKOUT_SECONDS
                LOG.warning("Developer PIN attempts locked")
                return access.retry_response("PIN_LOCKED", LOCKOUT_SECONDS)
            LOG.warning("Developer authorization denied")
            return access.response("DEVELOPER_REQUIRED", 401)
        self.failed = 0
        self.authorized(request, access)  # discard an expired/revoked owner
        token = request.cookies.get(COOKIE)
        if self.owner is not None and self.owner != token:
            return access.response("DEVELOPER_OCCUPIED", 409)
        self.owner = token
        LOG.info("Developer maintenance authorized")
        return access.response(self.power_state or "READY")

    async def power(self, request: Request, access: PreviewAccess):
        if not self.post_allowed(request, access) or not self.authorized(request, access):
            return access.response("FORBIDDEN", 403)
        data = await json_object(request)
        if (data is None or set(data) != {"action"} or not isinstance(data["action"], str)
                or data["action"] not in POWER_METHODS):
            return access.response("INVALID_REQUEST", 400)
        if not self.post_allowed(request, access) or not self.authorized(request, access):
            return access.response("FORBIDDEN", 403)
        if self.power_state is not None:
            return access.response(self.power_state, 409)
        # Admission is atomic in the single event loop. Never replay a possibly
        # executed power request after a timeout, disconnect or failed response.
        self.power_state = "POWER_PENDING"
        self.task = asyncio.create_task(self._execute(data["action"], request, access))
        await asyncio.shield(self.task)
        return access.response(self.power_state, 202 if self.power_state == "POWER_ACCEPTED" else 503)

    async def _execute(self, action: str, request: Request, access: PreviewAccess) -> None:
        if not self.post_allowed(request, access) or not self.authorized(request, access):
            self.power_state = "POWER_UNCONFIRMED"
            return
        LOG.warning("Isolated Pi power request admitted: %s", action)
        try:
            accepted = await request_os_power(action)
        except Exception:
            accepted = False
            LOG.exception("Isolated Pi power request not confirmed")
        self.power_state = "POWER_ACCEPTED" if accepted else "POWER_UNCONFIRMED"
        LOG.warning("Isolated Pi power request result: %s", self.power_state)


if __name__ == "__main__":
    provision_developer()
