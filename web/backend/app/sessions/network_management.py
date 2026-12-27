"""Network transaction projection and SCH-only maintenance admission."""
import ipaddress
import json
import math
import os
from pathlib import Path
import time
import stat
import uuid

from fastapi import Request
from fastapi.responses import JSONResponse

from app.sessions.preview import PreviewAccess, Role, json_object
from app.sessions.native_ownership import canonical

STATUS = Path("/run/yorik-network-ui/status.json")
STATUS_OWNER = 0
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


def status_revision(st):
    # Same exact open-file metadata as the native Monitor adapter. This is
    # a correlation token, not a credential, transaction ID or permission.
    values = (st.st_dev, st.st_ino, st.st_mtime_ns, st.st_ctime_ns, st.st_size)
    if any(v < 0 or v >= 1 << 64 for v in values):
        raise ValueError("Invalid network status file version")
    return "-".join(format(v, "x") for v in values)


def read_status_file():
    """Bounded read of root's view; refuse symlinks, writable paths and races."""
    def trusted(st, directory=False):
        return ((stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode))
                and st.st_uid == STATUS_OWNER and not st.st_mode & (stat.S_IWGRP | stat.S_IWOTH))

    directory = os.open(STATUS.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        if not trusted(os.fstat(directory), directory=True):
            raise ValueError("Unsafe network status directory")
        fd = os.open(STATUS.name, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK,
                     dir_fd=directory)
        try:
            before = os.fstat(fd)
            if not trusted(before) or not 0 <= before.st_size <= 8192:
                raise ValueError("Unsafe or oversized network status")
            with os.fdopen(fd, "rb", closefd=False) as file:
                raw = file.read(8193)
            after = os.fstat(fd)
            entry = os.stat(STATUS.name, dir_fd=directory, follow_symlinks=False)
            version = status_revision(before)
            if (not trusted(after) or not trusted(entry) or
                    status_revision(after) != version or status_revision(entry) != version or
                    len(raw) != before.st_size):
                raise ValueError("Network status replaced during read")
            return raw, version
        finally:
            os.close(fd)
    finally:
        os.close(directory)


def read_status(origin):
    """Read only root's redacted view; reject mismatched boot/origin or malformed state."""
    raw, version = read_status_file()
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
            "confirmed": confirmed, "recovery": recovery, "pending": pending, "status_revision": version}


class NetworkManagement:
    """Web never starts units; only SCH may admit exact root workers."""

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
                             "command_enabled": access.native.namespace == "LIVE", **state})

    async def action(self, request: Request, access: PreviewAccess, kind):
        session=access.session(request)
        if not (os.environ.get("YORIK_SCH_REQUIRED")=="1" and access.native is not None
                and access.native.namespace=="LIVE" and access.native.available and session is not None
                and session.role==Role.DEVELOPER and access.post_allowed(request)):
            return access.response("FORBIDDEN",403)
        if kind not in ("switch","confirm"):
            return access.response("INVALID_REQUEST",400)
        key="id" if kind=="confirm" else "profile"
        body=await json_object(request)
        if not body or set(body)!={key,"status_revision","generation","lease_id"}:
            return access.response("INVALID_REQUEST",400)
        try:
            generation,lease=canonical(body["generation"]),canonical(body["lease_id"])
            value=body[key]
            if type(value) is not str or (kind=="confirm" and not transaction_id(value)) or (
                    kind=="switch" and value not in PROFILES):
                raise ValueError("Invalid target")
        except (ValueError,TypeError,AttributeError):
            return access.response("INVALID_REQUEST",400)
        try:
            state=read_status(access.origin)
        except (OSError,ValueError,KeyError,TypeError,AttributeError,OverflowError):
            return access.response("NETWORK_UNAVAILABLE",503)
        pending=state["pending"]
        if state["status_revision"]!=body["status_revision"] or (kind=="switch" and
                (pending or not state["profiles"][value] or
                 (state["current"]==value and state["recovery"]!=value))) or (
                kind=="confirm" and (not pending or pending["id"]!=value or
                 pending["phase"]!="awaiting_confirmation" or not pending["remaining_seconds"])):
            return access.response("NETWORK_STATUS_CHANGED",409)
        if not access._session_is_current(session):
            return access.response("FORBIDDEN",403)
        result=await access.native.network(session,generation,lease,kind=="confirm",value,state["status_revision"])
        return access.response(result,202 if result=="NETWORK_ACCEPTED" else
            503 if result=="NETWORK_OUTCOME_UNKNOWN" else 409)
