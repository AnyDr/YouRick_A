"""Coordinated SCH ownership fix + read-only Events HUD, one maintenance window.

The independent Logger and its ledger remain running. Preserve the C.2.3
release archive; retain a separate exact rollback bundle for this exchange.
"""
import argparse
import fcntl
import json
import os
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import activate as a
from common import blob, tree
from update_web import exchange, sync_tree

BUNDLE = a.EVENTS_BUNDLE
MANIFEST = BUNDLE / "manifest.json"
DIST = a.CMD / "web/frontend/dist"
MAIN = a.CMD / "web/backend/app/main.py"
GATEWAY = a.CMD / "web/backend/app/gateways/logger_gateway.py"
TRACKED = (a.CMD / "runtime.py", a.CMD / "bin/yorik_sch")
OLD_MAIN = "e3145c38f050465b3a480313434b4c111d6a453c"


def entries(build=None):
    return {
        TRACKED[0]: ("sch-runtime.py", a.ROOT / "deployment/sch/runtime.py", 0o644),
        TRACKED[1]: ("yorik_sch", build / "sch/yorik_sch" if build else None, 0o755),
        MAIN: ("main.py", a.ROOT / "web/backend/app/main.py", 0o644),
        GATEWAY: ("logger_gateway.py", a.ROOT / "web/backend/app/gateways/logger_gateway.py", 0o644),
        a.WEB_READ: ("60-yorik-logger-web.conf", a.HERE / a.WEB_READ.name, 0o644),
        DIST: ("dist", a.ROOT / "web/frontend/dist", None),
    }


def fingerprint(path, mode):
    if not a.exists(path):
        return None
    a.trusted(path.parent)
    if mode is None:
        a.trusted(path)
        return a.digest(path, 0)
    return a.sha(path, mode)


def inventory(items):
    return {str(p): fingerprint(p, mode) for p, (_, _, mode) in items.items()}


def archive(source, destination, mode):
    if mode is None:
        a.check(not a.exists(destination), "Static archive exists")
        tree(source, destination)
        sync_tree(destination)
        a.sync_parent(destination)
    else:
        a.atomic_copy(source, destination, mode)
    return fingerprint(destination, mode)


def phase(manifest, value, *, bundle=BUNDLE, label="LOGGER_EVENTS_PHASE"):
    path = bundle / "manifest.json"
    manifest["phase"] = value
    with tempfile.NamedTemporaryFile(mode="w", dir=bundle, prefix=".manifest-", delete=False) as f:
        json.dump(manifest, f, sort_keys=True, indent=2)
        f.flush()
        os.fsync(f.fileno())
        temp = Path(f.name)
    os.replace(temp, path)
    a.sync_parent(path)
    print(label, value, flush=True)


def prepare(items, old, *, bundle=BUNDLE, label="LOGGER_EVENTS_PHASE"):
    a.root_dir(bundle, 0o700)
    a.root_dir(bundle / "previous", 0o700)
    a.root_dir(bundle / "candidate", 0o700)
    files = {}
    for dest, (name, source, mode) in items.items():
        prior = old[str(dest)]
        if prior is not None:
            a.check(archive(dest, bundle / "previous" / name, mode) == prior, "Backup mismatch")
        candidate = archive(source, bundle / "candidate" / name, mode)
        files[str(dest)] = {"old": prior, "new": candidate}
    manifest = {"files": files}
    phase(manifest, "PREPARED", bundle=bundle, label=label)
    return manifest


def validate(manifest, items, *, bundle=BUNDLE):
    a.check(set(manifest["files"]) == {str(p) for p in items}, "Unexpected release inventory")
    for dest, (name, _, mode) in items.items():
        f = manifest["files"][str(dest)]
        for folder, key in (("previous", "old"), ("candidate", "new")):
            a.check(fingerprint(bundle / folder / name, mode) == f[key], "Release archive mismatch")
        a.check(fingerprint(dest, mode) in (f["old"], f["new"]), "Unknown installed artifact")


def replace(items, manifest, *, rollback=False, bundle=BUNDLE):
    key, folder = ("old", "previous") if rollback else ("new", "candidate")
    validate(manifest, items, bundle=bundle)
    for dest, (name, _, mode) in items.items():
        current = fingerprint(dest, mode)
        wanted = manifest["files"][str(dest)][key]
        if current == wanted:
            continue
        if wanted is None:
            a.check(mode is not None and current is not None, "Unexpected removal")
            dest.unlink()
            a.sync_parent(dest)
        elif mode is None:
            a.check(current is not None, "Missing installed static tree")
            with tempfile.TemporaryDirectory(prefix=".events-", dir=dest.parent) as tmp:
                stage = Path(tmp) / "dist"
                tree(bundle / folder / name, stage)
                sync_tree(stage)
                a.check(fingerprint(stage, mode) == wanted, "Static stage mismatch")
                exchange(dest, stage)
                a.sync_parent(dest)
        else:
            a.atomic_copy(bundle / folder / name, dest, mode, previous=current)
    a.check(inventory(items) == {p: f[key] for p, f in manifest["files"].items()}, "Incomplete exchange")


def read_receipt(event_id):
    result = a.command("/usr/bin/python3", "-I", "-B", str(a.INSTALL / "read_ledger.py"),
                       "--event-id", event_id, timeout=5)
    return json.loads(result)["records"][0]


def same_receipts(before):
    a.check(all(read_receipt(r["event_id"]) == r for r in before["records"]), "Previously committed receipt changed")


def verify_web_read(high=0):
    # Disposable exact read capability, no Web session/credential or writer
    # access. Actual HTTP authorization is covered separately.
    import grp
    import pwd
    web = pwd.getpwnam("yorik-web")
    owner = pwd.getpwnam("yorik-logger").pw_uid
    group = grp.getgrnam("yorik-logger-read").gr_gid
    code = ("import sys,asyncio,json,time; sys.path[:0]=sys.argv[1:6]; "
            "from app.gateways.logger_gateway import LoggerGateway; "
            "p=asyncio.run(LoggerGateway(int(sys.argv[6]),int(sys.argv[7])).page(None,False)); "
            "assert p['records'] and all('producer_instance' not in r and 'sha256' not in r for r in p['records']); "
            "print(json.dumps({'generation':p['generation'],'rows':len(p['records']), "
            "'utc_sources':sorted({r['source'] for r in p['records'] if int(r['sequence'])>int(sys.argv[8]) "
            "and r['observed_utc_ns'] is not None and abs(time.time_ns()-int(r['observed_utc_ns']))<120000000000})}))")
    return json.loads(a.command("/usr/bin/setpriv", "--reuid", str(web.pw_uid), "--regid", str(web.pw_gid),
                  "--groups", str(group), "/usr/bin/python3", "-I", "-B", "-c", code,
                  str(a.CMD / "deps"), str(a.CMD / "web/backend"), str(a.CMD / "generated"),
                  str(a.INSTALL), str(a.INSTALL / "generated"), str(owner), str(group), str(high), timeout=5))


def apply(build):
    a.other_fences()
    a.check(not a.exists(a.MARK) and not a.exists(BUNDLE), "Existing Events exchange; inspect")
    base = a.load_manifest()
    a.check(base["phase"] == "APPLIED" and a.tracked() == base["new"], "C.2.3 baseline differs")
    a.verify_layout(new=True)
    a.credentials()
    a.check(not a.exists(GATEWAY) and not a.exists(a.WEB_READ), "Unexpected pre-existing Events endpoint")
    a.root_file(MAIN)
    a.check(blob(MAIN.read_bytes()) == OLD_MAIN, "Unexpected installed Web main")
    a.check("CMAKE_HOME_DIRECTORY:INTERNAL=" + str(a.ROOT / "core/sch") in
            (build / "sch/CMakeCache.txt").read_text().splitlines(), "SCH build source differs")
    a.check((a.ROOT / "web/frontend/dist/index.html").is_file(), "Build Events HUD first")
    items = entries(build)
    old = inventory(items)
    before = a.active_snapshot()
    keep = a.preserved()
    logger = a.properties(a.LOGGER, "ActiveState", "MainPID", "UnitFileState")
    a.check(logger["ActiveState"] == "active" and logger["UnitFileState"] == "enabled", "Logger not active")
    prior = a.wait_ledger(lambda r: bool(r["records"]))
    high = max(r["sequence"] for r in prior["records"])
    manifest = prepare(items, old)
    a.check(a.active_snapshot() == before and a.preserved() == keep and inventory(items) == old and
            a.properties(a.LOGGER, "ActiveState", "MainPID", "UnitFileState") == logger, "Baseline changed")
    phase(manifest, "MAINTENANCE")
    a.block()
    a.stop_dependents()
    a.check(inventory(items) == old and a.preserved() == keep, "Changed during stop")
    replace(items, manifest)
    a.ctl("daemon-reload")
    a.verify_layout(new=True, gated=True)
    phase(manifest, "EXCHANGED")
    try:
        a.unblock()
        after = a.start_dependents()
        a.verify_layout(new=True)
        a.credentials()
        a.check(after["sch"]["generation"] != before["sch"]["generation"] and after["monitor"] == before["monitor"],
                "Unexpected core identity")
        ledger = a.wait_ledger(lambda r: a.startup_events(r, after) and any(
            e["source"] == "SCH" and e["code"] == "SCH_OWNERSHIP_FREE" and e["sequence"] > high
            for e in r["records"]))
        same_receipts(prior)
        reader = verify_web_read()
        a.check(reader["generation"] == ledger["generation"] == prior["generation"] and
                a.properties(a.LOGGER, "ActiveState", "MainPID", "UnitFileState") == logger and
                a.preserved() == keep, "Independent service changed")
        validate(manifest, items)
        phase(manifest, "APPLIED")
        a.check(a.tracked() == a.load_manifest()["new"], "Effective manifest mismatch")
    except BaseException:
        a.block()
        raise
    print(json.dumps({"result": "LOGGER_EVENTS_RELEASE_READY", "ledger": ledger,
                      "web_read": reader, "preserved": keep["units"]}), flush=True)


def rollback():
    a.check(not a.exists(a.UTC_BUNDLE / "manifest.json") or
            a.utc_rolled_back(), "Roll back UTC release first")
    a.root_file(MANIFEST)
    manifest = json.loads(MANIFEST.read_text())
    items = entries()
    a.check(manifest["phase"] in ("PREPARED", "MAINTENANCE", "EXCHANGED", "APPLIED", "ROLLING_BACK"),
            "No pending Events release")
    validate(manifest, items)
    a.other_fences()
    if manifest["phase"] == "PREPARED" and not a.exists(a.MARK) and inventory(items) == {
            p: f["old"] for p, f in manifest["files"].items()}:
        phase(manifest, "ROLLED_BACK")
        print("LOGGER_EVENTS_ROLLBACK_READY", flush=True)
        return
    if all(a.properties(u, "ActiveState")["ActiveState"] == "active" for u in a.STOP):
        a.active_snapshot()
    else:
        a.check(a.exists(a.MARK), "Partial service state without own maintenance fence")
    keep = a.preserved()
    logger = a.properties(a.LOGGER, "ActiveState", "MainPID")
    prior = a.wait_ledger(lambda r: bool(r["records"]))
    phase(manifest, "ROLLING_BACK")
    a.block()
    a.stop_dependents()
    replace(items, manifest, rollback=True)
    a.ctl("daemon-reload")
    a.verify_layout(new=True, gated=True)
    try:
        a.unblock()
        a.start_dependents()
        a.verify_layout(new=True)
        a.credentials()
        same_receipts(prior)
        a.check(a.preserved() == keep and a.properties(a.LOGGER, "ActiveState", "MainPID") == logger,
                "Preserved service changed")
        phase(manifest, "ROLLED_BACK")
        a.check(a.tracked() == a.load_manifest()["new"], "Restored manifest differs")
    except BaseException:
        a.block()
        raise
    print("LOGGER_EVENTS_ROLLBACK_READY", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("apply").add_argument("build", type=Path)
    sub.add_parser("rollback")
    args = parser.parse_args()
    a.check(os.getresuid() == (0, 0, 0), "sudo required")
    os.umask(0o022)
    a.root_file(a.JOURNAL / "lock")
    with (a.JOURNAL / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.action == "apply":
            apply(args.build.resolve(strict=True))
        else:
            rollback()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("LOGGER_EVENTS_UPDATE_FAILED:", type(error).__name__, str(error), flush=True)
        print("Do not retry; preserve release archive and any maintenance fence for inspection.", flush=True)
        raise
