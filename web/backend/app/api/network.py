"""Read-only Linux interface information, not robot link health."""
from datetime import datetime, timezone
import fcntl
import socket
import struct
from pathlib import Path
from app.api.computing import read_text


def ipv4(name: str):
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            request = struct.pack("256s", name.encode()[:15])
            result = fcntl.ioctl(sock.fileno(), 0x8915, request)  # SIOCGIFADDR
            return socket.inet_ntoa(result[20:24])
    except OSError:
        return None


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
    }
