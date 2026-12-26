"""Lease-gated OS power requests for an isolated Pi Preview."""
import asyncio
import getpass
import hmac
import json
import logging
import os
import secrets

from fastapi import Request
from app.protocol import valid_id

from app.sessions.preview import (
    DEVELOPER_PIN_FILE, PIN_FILE, PreviewAccess, Role, json_object,
    pin_hash, read_verifier, valid_pin,
)

LOG = logging.getLogger(__name__)
POWER_METHODS = {"reboot": "Reboot", "shutdown": "PowerOff"}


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
    """Isolated Pi power adapter; role ownership belongs exclusively to PreviewAccess."""
    def __init__(self) -> None:
        self.isolated_enabled = os.environ.get("YORIK_PREVIEW_ISOLATED_POWER") == "1"
        self.power_state: str | None = None
        self.task: asyncio.Task | None = None
        self.control_ready = lambda session: False
        self.capture_gate = None

    def enabled(self, access: PreviewAccess) -> bool:
        return bool(access.native is None and access.origin and self.isolated_enabled and access.developer_pin.verifier is not None)

    def authorized(self, request: Request, access: PreviewAccess, *, generation=None, lease_id=None) -> bool:
        session = access.session(request)
        if not self.enabled(access) or session is None or session.role not in (Role.INSPECTOR, Role.DEVELOPER):
            return False
        view = access.ownership.snapshot()
        return (view.lease_id is not None and not view.link_warning
                and self.control_ready(session)
                and access.ownership.owns(session, generation=view.generation if generation is None else generation,
                                          lease_id=view.lease_id if lease_id is None else lease_id))

    def post_allowed(self, request: Request, access: PreviewAccess) -> bool:
        return self.enabled(access) and access.post_allowed(request) and access.valid_session(request)

    def status(self, request: Request, access: PreviewAccess):
        if not self.enabled(access):
            return access.response("DISABLED")
        if not access.valid_session(request):
            return access.response("AUTH_REQUIRED", 401)
        if not self.authorized(request, access):
            return access.response("LEASE_REQUIRED")
        return access.response(self.power_state or "READY")

    async def authorize(self, request: Request, access: PreviewAccess):
        # Compatibility endpoint for the current power UI; no duplicate grant or verifier.
        if not self.post_allowed(request, access):
            return access.response("FORBIDDEN", 403)
        return await access.authorize_developer(request)

    async def power(self, request: Request, access: PreviewAccess):
        if not self.post_allowed(request, access) or not self.authorized(request, access):
            return access.response("FORBIDDEN", 403)
        data = await json_object(request)
        if (data is None or set(data) != {"action", "generation", "lease_id"} or not isinstance(data["action"], str)
                or data["action"] not in POWER_METHODS or not valid_id(data["generation"]) or not valid_id(data["lease_id"])):
            return access.response("INVALID_REQUEST", 400)
        if not self.post_allowed(request, access) or not self.authorized(request, access, generation=data["generation"], lease_id=data["lease_id"]):
            return access.response("FORBIDDEN", 403)
        if self.power_state is not None:
            return access.response(self.power_state, 409)
        if self.capture_gate is not None:
            if not await self.capture_gate.conflict_probe():
                return access.response("CAPTURE_CONFLICT", 409)
            if not self.post_allowed(request, access) or not self.authorized(request, access, generation=data["generation"], lease_id=data["lease_id"]):
                return access.response("FORBIDDEN", 403)
            if self.power_state is not None:
                return access.response(self.power_state, 409)
            if not self.capture_gate.conflict_current():
                return access.response("CAPTURE_CONFLICT", 409)
        # Admission is atomic in the single event loop. Never replay a possibly
        # executed power request after a timeout, disconnect or failed response.
        self.power_state = "POWER_PENDING"
        self.task = asyncio.create_task(self._execute(data["action"], request, access, data["generation"], data["lease_id"]))
        await asyncio.shield(self.task)
        return access.response(self.power_state, 202 if self.power_state == "POWER_ACCEPTED" else 503)

    async def _execute(self, action: str, request: Request, access: PreviewAccess, generation: str, lease_id: str) -> None:
        if not self.post_allowed(request, access) or not self.authorized(request, access, generation=generation, lease_id=lease_id):
            self.power_state = "POWER_UNCONFIRMED"
            return
        if self.capture_gate is not None and not self.capture_gate.conflict_current():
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
