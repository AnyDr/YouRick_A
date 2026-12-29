"""Web-only projection release after the applied Motion telemetry cutover.

Keep both complete Web trees on the same filesystem; only Web is stopped.
No CAN, native owner, unit, credential, policy or Registry changes.
"""
import argparse
from contextlib import ExitStack
import fcntl
import json
import os
from pathlib import Path
import stat
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cutover as c

# The older updater supplies only the audited atomic exchange helpers.
sys.path.insert(0, str(c.ROOT / "deployment/sch"))
from common import (WEB, JOURNAL, QUAL, check, trusted, root_file,
                    copy, tree, command, properties, ctl, match)
from update_web import LIVE, digest, exchange, sync_tree, inventory
from runtime import Identities, no_process

ARCHIVE = LIVE.parent / ".motion-web-release"
SLOT = ARCHIVE / "alternate"
MANIFEST = ARCHIVE / "manifest.json"
GATEWAY = Path("backend/app/gateways/data_gateway.py")
OLD_GATEWAY = "ea57fa248153d0d11c123a4e020b3913d9e3a545"
NEW_GATEWAY = "70f432cd71e72b27ae09d78aec7a9e15d7914b49"
PHASES = {"PREPARED", "SWITCHING", "APPLIED", "ROLLING_BACK", "ROLLED_BACK"}


def phase(data, value):
    check(value in PHASES, "Unknown phase")
    data["phase"] = value
    with tempfile.NamedTemporaryFile(dir=ARCHIVE, delete=False) as out:
        path = Path(out.name)
        os.fchmod(out.fileno(), 0o600)
        out.write(c.stage.canonical(data))
        out.flush()
        os.fsync(out.fileno())
    try:
        os.replace(path, MANIFEST)
        c.stage.sync_dir(ARCHIVE)
    finally:
        path.unlink(missing_ok=True)
    print("MOTION_WEB_PHASE", value, flush=True)


def validate_pair(data, current, alternate):
    check(data["old"] != data["new"] and
          (current, alternate) in ((data["old"], data["new"]), (data["new"], data["old"])),
          "Unknown installed or archived Web tree")


def pair(data):
    trusted(ARCHIVE)
    check(stat.S_IMODE(ARCHIVE.stat().st_mode) == 0o700, "Unexpected archive mode")
    inventory()
    current, alternate = digest(LIVE, 0), digest(SLOT, 0)
    validate_pair(data, current, alternate)
    return current, alternate


def load():
    root_file(MANIFEST)
    data = json.loads(MANIFEST.read_text())
    check(set(data) == {"phase", "head", "old", "new"} and data["phase"] in PHASES,
          "Invalid Web manifest")
    pair(data)
    return data


def grant():
    return json.loads(command("/usr/bin/python3", "-I", "-B",
                              str(c.SCH / "runtime.py"), "inspect"))


def motion():
    return json.loads(c.stage.command("/usr/bin/env", "YORIK_MOTION_ENABLED=1",
        "/usr/bin/python3", "-I", "-B", str(c.CORE / "motion_runtime.py"), "inspect"))


def snapshot(profile):
    c.other_fences()
    check(not c.exists(c.MARK) and not c.exists(c.PERMIT), "Motion maintenance outstanding")
    check(profile["phase"] == "APPLIED", "Motion telemetry release not applied")
    c.verify_files(profile, "new")
    c.layout(profile, new=True, gated=False)
    check(properties(QUAL, "LoadState")["LoadState"] == "not-found", "Qualification unit present")
    units = {u: properties(u, *c.PROPERTIES) for u in (*c.AFFECTED, c.MOTION, *c.PRESERVED) if u != WEB}
    check(all(v["ActiveState"] == "active" for v in units.values()), "Independent service inactive")
    evidence = motion()
    check(evidence["sch"] == grant()["generation"], "Motion/SCH generation mismatch")
    return {"units": units, "motion": {k: evidence[k] for k in ("sch", "motion", "generation", "epochs")}}


def ready(profile):
    identity = c.owner_checks()[1]()
    c.ready_peripherals(identity)
    evidence = c.motion_evidence(identity)
    check(properties(WEB, "ActiveState")["ActiveState"] == "active", "Web inactive")
    return evidence


def prepare(dist, head):
    check(not c.exists(ARCHIVE), "Existing Web archive; inspect, do not overwrite")
    check(c.stage.checkout_head() == head, "Source HEAD changed")
    old = inventory()
    tray_path = Path("/var/lib/yorik-logger-release/tray/manifest.json")
    root_file(tray_path)
    tray = json.loads(tray_path.read_text())
    check(tray["phase"] == "APPLIED" and
          tray["files"][str(LIVE / "frontend/dist")]["new"] == old["dist"],
          "Installed HUD differs from accepted tray release")
    match(LIVE / GATEWAY, OLD_GATEWAY)
    source = c.ROOT / "web/backend/app/gateways/data_gateway.py"
    # Source is a checked-out Git blob, not an installed root-owned file.
    from common import blob
    check(blob(source.read_bytes()) == NEW_GATEWAY, "Unexpected candidate gateway")
    check((dist / "index.html").is_file() and (dist / "assets").is_dir(), "Frontend build required")
    ARCHIVE.mkdir(mode=0o700)
    c.stage.sync_dir(ARCHIVE.parent)
    tree(LIVE / "backend/app", SLOT / "backend/app")
    check(digest(SLOT / "backend/app", 0) == old["app"], "Installed backend copy differs")
    (SLOT / GATEWAY).unlink()
    copy(source, SLOT / GATEWAY)
    match(SLOT / GATEWAY, NEW_GATEWAY)
    tree(dist, SLOT / "frontend/dist")
    check(digest(dist) == digest(SLOT / "frontend/dist", 0), "Frontend copy differs")
    sync_tree(SLOT)
    c.stage.sync_dir(ARCHIVE)
    check(inventory() == old and c.stage.checkout_head() == head, "Baseline changed during staging")
    data = {"head": head, "old": digest(LIVE, 0), "new": digest(SLOT, 0)}
    pair(data)
    phase(data, "PREPARED")
    return data


def exchange_to(data, wanted, current):
    if current != data[wanted]:
        exchange(LIVE, SLOT)
        c.stage.sync_dir(LIVE.parent)
        c.stage.sync_dir(ARCHIVE)
    check(pair(data)[0] == data[wanted], "Incomplete Web exchange")


def switch(data, profile, wanted):
    before = snapshot(profile)
    current, _ = pair(data)
    check(wanted in ("old", "new"), "Unknown release target")
    phase(data, "SWITCHING" if wanted == "new" else "ROLLING_BACK")
    ctl("stop", WEB)
    check(properties(WEB, "ActiveState", "MainPID") ==
          {"ActiveState": "inactive", "MainPID": "0"}, "Web did not stop")
    no_process(Identities.load().web_uid)
    retired = grant()
    check(not retired["active"] and not retired["fault"], "Web grant not retired")
    check(snapshot(profile) == before and pair(data)[0] == current, "Baseline changed after stop")
    exchange_to(data, wanted, current)
    ctl("start", WEB)
    evidence = ready(profile)
    check(snapshot(profile) == before and pair(data)[0] == data[wanted],
          "Independent owner or Web artifact changed")
    phase(data, "APPLIED" if wanted == "new" else "ROLLED_BACK")
    print(json.dumps({"result": "MOTION_WEB_RELEASE_READY" if wanted == "new" else
                      "MOTION_WEB_ROLLBACK_READY", "motion": evidence}), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("apply", "status", "rollback"))
    parser.add_argument("--dist", type=Path)
    parser.add_argument("--head")
    args = parser.parse_args()
    check(os.getresuid() == (0, 0, 0), "sudo required")
    os.umask(0o022)
    trusted(LIVE.parent)
    if args.action == "status":
        print(json.dumps(load(), indent=2))
        return
    with ExitStack() as stack:
        # Same locks as network/Web and the installed Motion cutover.
        for path in (JOURNAL / "lock", c.BUNDLE / "cutover.lock"):
            root_file(path)
            fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW)
            lock = stack.enter_context(os.fdopen(fd, "rb"))
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        profile = c.load()
        snapshot(profile)
        if args.action == "apply":
            check(args.dist is not None and args.head, "Build and HEAD required")
            ready(profile)
            data = prepare(args.dist.resolve(strict=True), args.head)
            switch(data, profile, "new")
        else:
            data = load()
            check(data["phase"] != "ROLLED_BACK", "Already rolled back")
            switch(data, profile, "old")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("MOTION_WEB_FAILED; preserve archive; inspect or explicit rollback:",
              type(error).__name__, str(error), file=sys.stderr, flush=True)
        sys.exit(1)
