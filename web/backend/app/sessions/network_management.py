"""Developer-only network maintenance adapter; never execute arbitrary OS commands."""
import asyncio
import ipaddress
import json
import math
import os
from pathlib import Path
import time
import uuid

from fastapi import Request
from fastapi.responses import JSONResponse

from app.sessions.preview import PreviewAccess, Role, json_object

STATUS = Path("/run/yorik-network-ui/status.json")
PROFILES = ("development", "standalone", "office")
PHASES = ("switching", "awaiting_confirmation", "rollback_requested", "rolling_back", "rollback_failed")


def valid_origin(value):
    if not isinstance(value, str) or not value.startswith("https://") or not value.endswith(":8000"):
        return False
    try:
        return value == f"https://{ipaddress.IPv4Address(value[8:-5])}:8000"
    except ValueError:
        return False


def transaction_id(value):
    try:
        return isinstance(value, str) and str(uuid.UUID(value)) == value
    except ValueError:
        return False


def read_status(origin):
    """Read only root's redacted view; reject mismatched boot/origin or malformed state."""
    with STATUS.open("rb") as file:
        raw = file.read(8193)
    if len(raw) > 8192:
        raise ValueError("Oversized network status")
    data = json.loads(raw)
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    if data["boot_id"] != boot or data["origin"] != origin or not valid_origin(origin):
        raise ValueError("Network status not current")
    profiles = data["profiles"]
    if set(profiles) != set(PROFILES) or any(type(profiles[name]) is not bool for name in PROFILES):
        raise ValueError("Invalid network profiles")
    current, confirmed, recovery = (data[key] for key in ("current", "confirmed", "recovery"))
    if current not in PROFILES or any(value is not None and value not in PROFILES for value in (confirmed, recovery)):
        raise ValueError("Invalid network identity")
    if not profiles[current] or any(value is not None and not profiles[value] for value in (confirmed, recovery)):
        raise ValueError("Unknown network identity")
    origins = {name: value for name, value in data["origins"].items()
               if name in PROFILES and valid_origin(value)}
    if origins.get(current) != origin:
        raise ValueError("Current endpoint mismatch")
    pending = data["pending"]
    if pending is not None:
        target, phase, deadline = pending["target"], pending["phase"], pending["deadline"]
        if (not transaction_id(pending["id"]) or target not in PROFILES or not profiles[target]
                or phase not in PHASES or type(deadline) not in (int, float)
                or not math.isfinite(deadline) or pending["boot"] != boot
                or (phase == "awaiting_confirmation" and target != current)):
            raise ValueError("Invalid network transaction")
        pending = {"id": pending["id"], "target": target, "phase": phase,
                   "remaining_seconds": max(0, min(300, math.ceil(deadline - time.monotonic())))}
    return {"profiles": profiles, "origins": origins, "current": current,
            "confirmed": confirmed, "recovery": recovery, "pending": pending}


async def start_worker(unit):
    # polkit grants StartUnit for only the two exact unit families; root
    # transaction verifies state, deadline, profile mapping and isolation again.
    process = await asyncio.create_subprocess_exec(
        "/usr/bin/busctl", "--system", "--timeout=5s", "--allow-interactive-authorization=no", "call",
        "org.freedesktop.systemd1", "/org/freedesktop/systemd1",
        "org.freedesktop.systemd1.Manager", "StartUnit", "ss", unit, "fail",
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        await asyncio.wait_for(process.wait(), 6)
        return process.returncode == 0
    except TimeoutError:
        if process.returncode is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
        await process.wait()
        return False


class NetworkManagement:
    def __init__(self):
        self.enabled = os.environ.get("YORIK_PREVIEW_NETWORK_MANAGEMENT") == "1"
        self.busy = False

    def authorized(self, request, access):
        return bool(self.enabled and access.origin and access.role(request) == Role.DEVELOPER
                    and access.allows_transport(request))

    def status(self, request: Request, access: PreviewAccess):
        if not self.authorized(request, access):
            return access.response("FORBIDDEN", 403)
        try:
            state = read_status(access.origin)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
            return access.response("NETWORK_UNAVAILABLE", 503)
        return JSONResponse({"state": "READY", "hardware_dispatch": False, **state})

    async def action(self, request: Request, access: PreviewAccess, kind, *, power_pending=False):
        if not self.authorized(request, access) or not access.post_allowed(request):
            return access.response("FORBIDDEN", 403)
        data = await json_object(request)
        # Recheck after the only untrusted await before authorizing an OS request.
        if not self.authorized(request, access) or not access.post_allowed(request):
            return access.response("FORBIDDEN", 403)
        if kind == "switch" and data is not None and set(data) == {"profile"} and data["profile"] in PROFILES:
            field = data["profile"]
        elif kind == "confirm" and data is not None and set(data) == {"id"} and transaction_id(data["id"]):
            field = data["id"]
        else:
            return access.response("INVALID_REQUEST", 400)
        if self.busy or power_pending:
            return access.response("NETWORK_BUSY", 409)
        try:
            state = read_status(access.origin)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
            return access.response("NETWORK_UNAVAILABLE", 503)
        pending = state["pending"]
        if kind == "switch":
            if pending or not state["profiles"][field] or (state["current"] == field and state["recovery"] != field):
                return access.response("NETWORK_BUSY", 409)
        elif not pending or pending["id"] != field or pending["phase"] != "awaiting_confirmation" or pending["remaining_seconds"] <= 0:
            return access.response("NETWORK_BUSY", 409)
        self.busy = True
        try:
            accepted = await start_worker(f"yorik-network-{kind}@{field}.service")
        except (OSError, ValueError):
            accepted = False
        finally:
            self.busy = False
        # A systemd receipt is admission only, not proof of network change.
        return access.response("NETWORK_ACCEPTED" if accepted else "NETWORK_UNCONFIRMED", 202 if accepted else 503)
