"""One UTC-only source/HUD exchange over the accepted Events installation.
Preserve the independent Logger, prior receipt bytes and earlier archives.
"""
import argparse
import fcntl
import json
import os
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))

import update_events as e
import activate as a

BUNDLE = a.UTC_BUNDLE
LABEL = "LOGGER_UTC_PHASE"


def entries(build=None):
    return {dest: (name, build / source if build else None, mode)
            for dest, (name, source, mode, _) in a.ARTIFACTS.items() if isinstance(source, str)} | {
                e.DIST: ("dist", a.ROOT / "web/frontend/dist", None)}


def phase(manifest, name):
    e.phase(manifest, name, bundle=BUNDLE, label=LABEL)


def prior_events():
    a.root_file(e.MANIFEST)
    event_manifest = json.loads(e.MANIFEST.read_text())
    a.check(event_manifest["phase"] == "APPLIED", "Events release not applied")
    return event_manifest


def clock_ready():
    # The approved target already uses NTP; do not install a second daemon,
    # force clock steps, or touch NetworkManager/profiles during this exchange.
    a.check(a.command("systemctl", "is-active", "systemd-timesyncd.service").strip()=="active" and
            a.command("systemctl", "is-enabled", "systemd-timesyncd.service").strip()=="enabled" and
            a.command("timedatectl", "show", "-p", "NTPSynchronized", "--value").strip()=="yes",
            "Require existing enabled, synchronized systemd-timesyncd for this online acceptance")


def apply(build):
    a.other_fences()
    a.check(not a.exists(a.MARK) and not a.exists(BUNDLE), "Existing UTC exchange; inspect")
    a.check_build(build)
    clock_ready()
    base = a.load_manifest()
    a.check(base["phase"] == "APPLIED" and a.tracked() == base["new"], "Unexpected source baseline")
    prior = prior_events()
    e.validate(prior, e.entries())  # exact previous/candidate archive and installed inventory
    a.check(e.inventory(e.entries())=={p:f["new"] for p,f in prior["files"].items()}, "Events installation differs")
    a.verify_layout(new=True)
    a.credentials()
    items = entries(build)
    old = e.inventory(items)
    before, keep = a.active_snapshot(), a.preserved()
    logger = a.properties(a.LOGGER, "ActiveState", "MainPID", "UnitFileState")
    a.check(logger["ActiveState"]=="active" and logger["UnitFileState"]=="enabled", "Logger inactive")
    receipts = a.wait_ledger(lambda r: bool(r["records"]))
    high = max(r["sequence"] for r in receipts["records"])
    manifest = e.prepare(items, old, bundle=BUNDLE, label=LABEL)
    a.check(a.active_snapshot()==before and a.preserved()==keep and e.inventory(items)==old and
            a.properties(a.LOGGER,"ActiveState","MainPID","UnitFileState")==logger, "Baseline changed")
    phase(manifest,"MAINTENANCE")
    a.block()
    a.stop_dependents()
    a.check(e.inventory(items)==old and a.preserved()==keep, "Changed during stop")
    e.replace(items,manifest,bundle=BUNDLE)
    a.verify_layout(new=True,gated=True)
    phase(manifest,"EXCHANGED")
    try:
        a.unblock()
        after=a.start_dependents()
        a.verify_layout(new=True)
        a.credentials()
        a.check(after["monitor"]==before["monitor"] and after["sch"]["generation"]!=before["sch"]["generation"],
                "Unexpected identity")
        ledger=a.wait_ledger(lambda r:a.startup_events(r,after) and any(
            x["source"]=="SCH" and x["code"]=="SCH_OWNERSHIP_FREE" and x["sequence"]>high for x in r["records"]))
        reader=e.verify_web_read(high)
        a.check(reader["utc_sources"]==["ROBOT_LOGIC","SCH","SSM"], "Missing UTC records from one or more sources")
        e.same_receipts(receipts)
        a.check(reader["generation"]==ledger["generation"]==receipts["generation"] and a.preserved()==keep and
                a.properties(a.LOGGER,"ActiveState","MainPID","UnitFileState")==logger, "Independent service changed")
        e.validate(manifest,items,bundle=BUNDLE)
        phase(manifest,"APPLIED")
        a.check(a.tracked()==a.load_manifest()["new"], "Effective UTC manifest mismatch")
    except BaseException:
        a.block()
        raise
    print(json.dumps({"result":"LOGGER_UTC_RELEASE_READY","web_read":reader,"preserved":keep["units"]}),flush=True)


def rollback():
    path=BUNDLE/"manifest.json"
    a.root_file(path)
    manifest=json.loads(path.read_text())
    items=entries()
    a.check(manifest["phase"] in ("PREPARED","MAINTENANCE","EXCHANGED","APPLIED","ROLLING_BACK"), "No pending UTC release")
    e.validate(manifest,items,bundle=BUNDLE)
    a.other_fences()
    if manifest["phase"]=="PREPARED" and not a.exists(a.MARK) and e.inventory(items)=={
            p:f["old"] for p,f in manifest["files"].items()}:
        phase(manifest,"ROLLED_BACK")
        return
    if all(a.properties(u,"ActiveState")["ActiveState"]=="active" for u in a.STOP):
        a.active_snapshot()
    else:
        a.check(a.exists(a.MARK), "Partial state without own maintenance fence")
    keep=a.preserved()
    logger=a.properties(a.LOGGER,"ActiveState","MainPID")
    receipts=a.wait_ledger(lambda r:bool(r["records"]))
    phase(manifest,"ROLLING_BACK")
    a.block()
    a.stop_dependents()
    e.replace(items,manifest,rollback=True,bundle=BUNDLE)
    a.verify_layout(new=True,gated=True)
    try:
        a.unblock()
        a.start_dependents()
        a.verify_layout(new=True)
        a.credentials()
        e.same_receipts(receipts)
        a.check(a.preserved()==keep and a.properties(a.LOGGER,"ActiveState","MainPID")==logger,"Independent service changed")
        phase(manifest,"ROLLED_BACK")
        a.check(a.tracked()==a.load_manifest()["new"],"Restored manifest differs")
    except BaseException:
        a.block()
        raise
    print("LOGGER_UTC_ROLLBACK_READY",flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    actions=parser.add_subparsers(dest="action",required=True)
    actions.add_parser("apply").add_argument("build",type=Path)
    actions.add_parser("rollback")
    args=parser.parse_args()
    a.check(os.getresuid()==(0,0,0),"sudo required")
    os.umask(0o022)
    a.root_file(a.JOURNAL/"lock")
    with (a.JOURNAL/"lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if args.action=="apply":apply(args.build.resolve(strict=True))
        else:rollback()


if __name__=="__main__":
    try:main()
    except Exception:
        print("LOGGER_UTC_UPDATE_FAILED; do not retry, preserve release archive and maintenance fence for inspection",flush=True)
        raise
