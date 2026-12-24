"""Publish a restricted network UI view; the private transaction journal stays private."""
import ipaddress
import json
import os
from pathlib import Path
import tempfile

from network_transaction import ENV_FILE, PROFILES, Store, System, boot_id

DIRECTORY = Path("/run/yorik-network-ui")


def make_status(state, manifest, current_origin, previous, current_boot):
    pending = state["pending"]
    recovery = state.get("recovery")
    confirmed = state["confirmed"]
    current = (pending["target"] if pending["phase"] == "awaiting_confirmation" else None) if pending else recovery or confirmed
    current = current["profile"] if current else None
    profiles = {name: bool(manifest.get(name)) for name in PROFILES}
    origins = {"standalone": "https://192.168.10.1:8000"}
    if previous.get("boot_id") == current_boot and isinstance(previous.get("origins"), dict):
        origins.update({name: origin for name, origin in previous.get("origins", {}).items()
                        if name in PROFILES and valid_origin(origin)})
    if current and valid_origin(current_origin):
        origins[current] = current_origin
    return {
        "boot_id": current_boot, "profiles": profiles, "origins": origins,
        "current": current, "confirmed": confirmed["profile"] if confirmed else None,
        "recovery": recovery["profile"] if recovery else None,
        "origin": current_origin if current and valid_origin(current_origin) else None,
        "pending": None if pending is None else {
            "id": pending["id"], "target": pending["target"]["profile"],
            "phase": pending["phase"], "deadline": pending["deadline"],
            "boot": pending["boot"],
        },
    }


def valid_origin(value):
    if not isinstance(value, str) or not value.startswith("https://") or not value.endswith(":8000"):
        return False
    try:
        return value == f"https://{ipaddress.IPv4Address(value[8:-5])}:8000"
    except ValueError:
        return False


def publish():
    DIRECTORY.mkdir(mode=0o755, exist_ok=True)
    if DIRECTORY.is_symlink() or DIRECTORY.stat().st_uid != 0:
        raise ValueError("Unsafe status directory")
    DIRECTORY.chmod(0o755)
    path = DIRECTORY / "status.json"
    store = Store()
    # Serialize with the existing transaction lock; publishing never mutates its journal.
    with store.lock():
        previous = {}
        if path.exists():
            try:
                previous = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(previous, dict):
                    previous = {}
            except (ValueError, OSError):
                pass
        path.unlink(missing_ok=True)
        origin = next((line.split("=", 1)[1] for line in ENV_FILE.read_text().splitlines()
                       if line.startswith("YORIK_PREVIEW_ORIGIN=")), None)
        data = make_status(store.read(), System().manifest, origin, previous, boot_id())
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=DIRECTORY, delete=False) as file:
            temp = Path(file.name)
            try:
                json.dump(data, file)
                file.flush()
                os.fchmod(file.fileno(), 0o644)
                os.replace(temp, path)
            finally:
                temp.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        publish()
    except BlockingIOError:
        # A concurrent worker has the lock; its own publication will follow.
        pass
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise SystemExit("Network status publication failed")
