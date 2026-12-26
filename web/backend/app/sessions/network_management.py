"""Developer-only network maintenance adapter; never execute arbitrary OS commands."""
import asyncio
import ipaddress
import json
import math
import os
import subprocess
from pathlib import Path
import time
import uuid

from fastapi import Request
from fastapi.responses import JSONResponse

from app.sessions.preview import PreviewAccess, Role, json_object

STATUS = Path("/run/yorik-network-ui/status.json")
PROFILES = ("development", "standalone", "office")
CAPTURE_NETWORK_UNITS = tuple(f"yorik-network-switch@{profile}.service" for profile in PROFILES) + ("yorik-network-rollback.service",)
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



def capture_network_observation(origin, handoff_ns):
    """Existing root view + read-only unit state. No root journal access or OS mutation.

    StartUnit admission is not transaction completion. A projected status older
    than the most recent observable switch/rollback is not evidence of idle.
    """
    try:
        response = subprocess.run(
            ["/usr/bin/systemctl", "show", "--all", "--no-pager",
             "--property=Id,LoadState,ActiveState,Job,ExecMainStartTimestampMonotonic",
             *CAPTURE_NETWORK_UNITS], capture_output=True, text=True, timeout=1, check=True)
        if len(response.stdout) > 16384:
            return False
        units = {}
        for block in response.stdout.strip().split("\n\n"):
            fields = dict(line.split("=", 1) for line in block.splitlines())
            name = fields["Id"]
            if name in units or name not in CAPTURE_NETWORK_UNITS:
                return False
            if (fields["LoadState"] != "loaded" or fields["ActiveState"] != "inactive"
                    or fields["Job"] not in ("", "0")):
                return False
            started = int(fields["ExecMainStartTimestampMonotonic"])
            if not 0 <= started * 1000 <= time.monotonic_ns():
                return False
            units[name] = started * 1000
        if set(units) != set(CAPTURE_NETWORK_UNITS):
            return False
        first = STATUS.stat()
        state = read_status(origin)
        last = STATUS.stat()
        if (first.st_dev, first.st_ino, first.st_mtime_ns, first.st_size) != (
                last.st_dev, last.st_ino, last.st_mtime_ns, last.st_size):
            return False
        if (state["pending"] is not None or state["recovery"] is not None
                or state["current"] != state["confirmed"]):
            return False
        # Convert the observed same-boot unit start to the wall-clock domain
        # of the projection's mtime. A newer handoff marker also survives the
        # interval between StartUnit acceptance and the root job becoming visible.
        realtime = time.time_ns()
        latest_start = max(units.values())
        lower = max(handoff_ns or 0, realtime - (time.monotonic_ns() - latest_start) if latest_start else 0)
        return lower <= last.st_mtime_ns <= realtime
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, subprocess.SubprocessError):
        return False


class NetworkManagement:
    def __init__(self):
        self.enabled = os.environ.get("YORIK_PREVIEW_NETWORK_MANAGEMENT") == "1"
        self.busy = False
        self.capture_gate = None
        self._switch_handoff_ns = None

    def capture_local_idle(self):
        return not self.busy

    async def capture_probe(self, origin):
        if self.busy:
            return False
        marker = self._switch_handoff_ns
        ready = await asyncio.to_thread(capture_network_observation, origin, marker)
        # Admission of a new switch during the off-loop observation invalidates it.
        return ready and not self.busy and self._switch_handoff_ns == marker

    def authorized(self, request, access):
        return bool(access.native is None and self.enabled and access.origin and access.role(request) == Role.DEVELOPER
                    and access.allows_transport(request))

    def status(self, request: Request, access: PreviewAccess):
        can_command = self.authorized(request, access)
        can_read = (os.environ.get("YORIK_SCH_REQUIRED") == "1" and access.native is not None
                    and access.origin and access.role(request) == Role.DEVELOPER
                    and access.allows_transport(request))
        if not (can_command or can_read):
            return access.response("FORBIDDEN", 403)
        try:
            state = read_status(access.origin)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
            return access.response("NETWORK_UNAVAILABLE", 503)
        return JSONResponse({"state": "READY", "hardware_dispatch": False,
                             "command_enabled": can_command, **state})

    async def action(self, request: Request, access: PreviewAccess, kind, *, power_pending=False):
        if not self.authorized(request, access) or not access.post_allowed(request):
            return access.response("FORBIDDEN", 403)
        data = await json_object(request)
        # Recheck after the request body wait before authorizing an OS request.
        if not self.authorized(request, access) or not access.post_allowed(request):
            return access.response("FORBIDDEN", 403)
        if kind == "switch" and data is not None and set(data) == {"profile"} and data["profile"] in PROFILES:
            field = data["profile"]
        elif kind == "confirm" and data is not None and set(data) == {"id"} and transaction_id(data["id"]):
            field = data["id"]
        else:
            return access.response("INVALID_REQUEST", 400)
        def power_busy():
            return power_pending() if callable(power_pending) else power_pending
        if self.busy or power_busy():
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
        if kind == "switch" and self.capture_gate is not None:
            if not await self.capture_gate.conflict_probe():
                return access.response("CAPTURE_CONFLICT", 409)
            # Final authority and all conflict checks after the IPC wait.
            if not self.authorized(request, access) or not access.post_allowed(request):
                return access.response("FORBIDDEN", 403)
            if self.busy or power_busy():
                return access.response("NETWORK_BUSY", 409)
            try:
                state = read_status(access.origin)
            except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
                return access.response("NETWORK_UNAVAILABLE", 503)
            if (state["pending"] or not state["profiles"][field]
                    or (state["current"] == field and state["recovery"] != field)):
                return access.response("NETWORK_BUSY", 409)
            if not self.capture_gate.conflict_current():
                return access.response("CAPTURE_CONFLICT", 409)
        self.busy = True
        if kind == "switch":
            self._switch_handoff_ns = time.time_ns()
        try:
            accepted = await start_worker(f"yorik-network-{kind}@{field}.service")
        except (OSError, ValueError):
            accepted = False
        finally:
            self.busy = False
        # A systemd receipt is admission only, not proof of network change.
        return access.response("NETWORK_ACCEPTED" if accepted else "NETWORK_UNCONFIRMED", 202 if accepted else 503)
