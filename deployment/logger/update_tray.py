"""Static Safety/Computing HUD exchange over the applied UTC release.

No systemd control, maintenance gate, network change or ledger write.
Restore the previous static tree before rolling back UTC.
"""
import argparse
import fcntl
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import activate as a
import update_events as e
import update_utc as u

BUNDLE = a.BUNDLE / "tray"
LABEL = "HUD_TRAY_PHASE"


def entries():
    return {e.DIST: ("dist", a.ROOT / "web/frontend/dist", None)}


def phase(manifest, value):
    e.phase(manifest, value, bundle=BUNDLE, label=LABEL)


def snapshot():
    a.other_fences()
    a.check(not a.exists(a.MARK), "Existing maintenance fence")
    a.active_snapshot()
    units = {unit: a.properties(unit, "ActiveState", "MainPID")
             for unit in (*a.STOP, *a.KEEP, a.LOGGER)}
    a.check(all(v["ActiveState"] == "active" for v in units.values()), "Service inactive")
    return units


def utc_baseline():
    path = a.UTC_BUNDLE / "manifest.json"
    a.root_file(path)
    prior = json.loads(path.read_text())
    a.check(prior["phase"] == "APPLIED", "UTC release not applied")
    e.validate(prior, u.entries(), bundle=a.UTC_BUNDLE)
    a.check(e.inventory(u.entries()) == {p: f["new"] for p, f in prior["files"].items()},
            "UTC installation differs")


def apply():
    a.check(not a.exists(BUNDLE), "Existing tray exchange; inspect")
    before = snapshot()
    utc_baseline()
    items = entries()
    source = items[e.DIST][1]
    a.check((source / "index.html").is_file() and (source / "assets").is_dir(), "Build HUD first")
    old = e.inventory(items)
    manifest = e.prepare(items, old, bundle=BUNDLE, label=LABEL)
    a.check(snapshot() == before and e.inventory(items) == old, "Baseline changed")
    e.replace(items, manifest, bundle=BUNDLE)
    phase(manifest, "EXCHANGED")
    a.check(snapshot() == before, "Service identity changed")
    phase(manifest, "APPLIED")
    print("HUD_TRAY_RELEASE_READY", flush=True)


def rollback():
    path = BUNDLE / "manifest.json"
    a.root_file(path)
    manifest = json.loads(path.read_text())
    a.check(manifest["phase"] in ("PREPARED", "EXCHANGED", "APPLIED", "ROLLING_BACK"),
            "No pending tray exchange")
    before = snapshot()
    items = entries()
    e.validate(manifest, items, bundle=BUNDLE)
    phase(manifest, "ROLLING_BACK")
    e.replace(items, manifest, rollback=True, bundle=BUNDLE)
    utc_baseline()
    a.check(snapshot() == before, "Service identity changed")
    phase(manifest, "ROLLED_BACK")
    print("HUD_TRAY_ROLLBACK_READY", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("apply", "rollback"))
    args = parser.parse_args()
    a.check(os.getresuid() == (0, 0, 0), "sudo required")
    os.umask(0o022)
    a.root_file(a.JOURNAL / "lock")
    with (a.JOURNAL / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        (apply if args.action == "apply" else rollback)()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("HUD_TRAY_UPDATE_FAILED; preserve release archive for inspection", flush=True)
        raise
