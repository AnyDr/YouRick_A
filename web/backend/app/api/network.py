"""Read-only Linux interface information, not robot link health."""
from datetime import datetime, timezone
import fcntl
import os
import socket
import struct
from pathlib import Path
from app.api.computing import read_text
from app.sessions.network_management import read_status


def ipv4(name: str):
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            request = struct.pack("256s", name.encode()[:15])
            result = fcntl.ioctl(sock.fileno(), 0x8915, request)  # SIOCGIFADDR
            return socket.inet_ntoa(result[20:24])
    except OSError:
        return None


def profile_status():
    """Only the verified active/confirmed identities, never management metadata."""
    origin = os.environ.get("YORIK_PREVIEW_ORIGIN")
    if os.environ.get("YORIK_PREVIEW_NETWORK_MANAGEMENT") != "1" or not origin:
        return None
    try:
        state = read_status(origin)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return None
    pending = state["pending"]
    if pending:
        phase = ("PENDING" if pending["phase"] == "awaiting_confirmation"
                 and pending["remaining_seconds"] > 0 else "TRANSITION")
    elif state["recovery"]:
        phase = "RECOVERY"
    else:
        phase = "STABLE"
    return {"active": state["current"], "confirmed": state["confirmed"], "phase": phase}


def snapshot():
    interfaces = []
    for path in sorted(Path("/sys/class/net").glob("*"))[:32]:
        if path.name == "lo":
            continue
        interfaces.append({
            "name": path.name,
            "state": read_text(path / "operstate"),
            "ipv4": ipv4(path.name),
            "wireless": (path / "wireless").is_dir() or (path / "phy80211").exists(),
        })
    return {
        "source": "LIVE_OS_DEVELOPMENT_NETWORK",
        "sample_time": datetime.now(timezone.utc).isoformat(),
        "interfaces": interfaces,
        "profile": profile_status(),
    }
