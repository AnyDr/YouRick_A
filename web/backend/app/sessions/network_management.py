"""Read-only network management projection of the root transaction engine."""
import ipaddress
import json
import math
import os
from pathlib import Path
import time
import uuid

from fastapi import Request
from fastapi.responses import JSONResponse

from app.sessions.preview import PreviewAccess, Role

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


class NetworkManagement:
    """Read-only root transaction projection; Web cannot start or confirm units."""

    def status(self, request: Request, access: PreviewAccess):
        if not (os.environ.get("YORIK_SCH_REQUIRED") == "1"
                and access.native is not None and access.origin
                and access.role(request) == Role.DEVELOPER
                and access.allows_transport(request)):
            return access.response("FORBIDDEN", 403)
        try:
            state = read_status(access.origin)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
            return access.response("NETWORK_UNAVAILABLE", 503)
        return JSONResponse({"state": "READY", "hardware_dispatch": False,
                             "command_enabled": False, **state})

    async def action(self, request: Request, access: PreviewAccess, kind):
        return access.response("FORBIDDEN", 403)
