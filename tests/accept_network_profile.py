"""Isolated native/Python root-view parity; optionally corroborate the live read-only view."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
from unittest.mock import patch

from app.sessions import network_management as api

BOOT = "9e7b2bcd-5c28-4094-aa4d-bb9e7fa636ed"
ORIGIN = "https://192.168.10.1:8000"


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def native(binary, *args):
    return subprocess.check_output([str(binary), *map(str, args)], text=True, timeout=5).strip()


def fixture(binary):
    with tempfile.TemporaryDirectory(prefix="yorik-profile-parity-") as directory:
        path = Path(directory) / "status.json"
        value = {"boot_id": BOOT, "profiles": {"development": True, "standalone": True, "office": False},
                 "origins": {"standalone": ORIGIN}, "current": "standalone", "confirmed": "standalone",
                 "recovery": None, "origin": ORIGIN, "pending": None}
        with patch.object(api, "STATUS", path), patch.object(api, "STATUS_OWNER", os.getuid()):
            tokens = []
            for item in (value, {**value, "current": None, "origin": None,
                                 "pending": {"id": BOOT, "target": "development", "phase": "switching",
                                             "deadline": 1200, "boot": BOOT}}):
                candidate = path.with_name("next.json")
                # Match the production root publisher, including the mode on
                # every atomic replacement, independent of the test umask.
                with candidate.open("w", encoding="utf-8") as file:
                    json.dump(item, file)
                    file.flush()
                    os.fchmod(file.fileno(), 0o644)
                candidate.replace(path)
                check(path.stat().st_mode & 0o777 == 0o644, "Fixture mode mismatch")
                raw, revision = api.read_status_file()
                check(json.loads(raw) == item, "root view did not match fixture")
                check(native(binary, "--fixture", path, BOOT, 1000) == revision,
                      "C++/Python root revision mismatch")
                tokens.append(revision)
            check(tokens[0] != tokens[1], "replaced file retained old revision")
    print("NETWORK_PROFILE_CPP_PYTHON_REVISION_PASS")


def live(binary):
    # Do not exercise or modify the protected transaction. A stable profile
    # and identical revision before/after are needed for meaningful comparison.
    raw, revision = api.read_status_file()
    state = json.loads(raw)
    check(state["pending"] is None and state["recovery"] is None and state["current"] == state["confirmed"],
          "Live network transaction not stable; postpone read-only corroboration")
    details = api.read_status(state["origin"])
    check(details["status_revision"] == revision and native(binary, "--live") == revision,
          "Live root-view revision mismatch")
    _, after = api.read_status_file()
    check(after == revision, "Live root view changed during check")
    print("NETWORK_PROFILE_EXISTING_ROOT_VIEW_READ_ONLY_PASS")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    fixture(args.binary.resolve())
    if args.live:
        live(args.binary.resolve())
    print(json.dumps({"result": "NETWORK_PROFILE_PARITY_PASS",
                      "hardware_commands": False, "persistent_configuration_changed": False}))


if __name__ == "__main__":
    main()
