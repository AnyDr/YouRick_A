"""Freeze an incident-observability release; no installed mutation or CAN.

The additive Logger reader must remain compatible with new source records after
they are committed. A later producer rollback must never downgrade the ledger.
"""
import argparse
from contextlib import ExitStack
import json
import os
import stat
from pathlib import Path
import tempfile
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "motion"))
import stabilization_release as stable

i, r, c, inv, stage, require = stable.i, stable.r, stable.c, stable.inv, stable.stage, stable.require
ROOT = inv.ROOT
HERE = ROOT / "deployment/logger"
INSTALL = Path("/usr/local/libexec/yorik-logger")
BUNDLE = Path("/var/lib/yorik-logger-incidents-release")
BASE = "440f0aa23d5de427d088a3915a74a0c38e7d0f1d"
GENERATED = ("ycl_transport_v1_pb2.py", "logger_event_v1_pb2.py")
BUILD = ("motion/yorik_motion", *(f"generated/{n}" for n in GENERATED))
LABEL = "LOGGER_INCIDENTS_RELEASE"


def entries(build):
    # Fixed destinations only, never supplied by a manifest.
    app = inv.SCH / "web/backend/app"
    return {
        INSTALL / "logger/live.py": (ROOT / "logger/live.py", 0o644),
        INSTALL / "logger/protocol.py": (ROOT / "logger/protocol.py", 0o644),
        INSTALL / "logger/store.py": (ROOT / "logger/store.py", 0o644),
        INSTALL / "generated/logger_event_v1_pb2.py":
            (build / "generated/logger_event_v1_pb2.py", 0o644),
        Path("/etc/sysusers.d/yorik-logger.conf"): (HERE / "sysusers.conf", 0o644),
        Path("/etc/tmpfiles.d/yorik-logger.conf"): (HERE / "tmpfiles.conf", 0o644),
        inv.CORE / "bin/yorik_motion": (build / "motion/yorik_motion", 0o755),
        inv.CORE / "motion_runtime.py": (ROOT / "deployment/core/motion_runtime.py", 0o644),
        inv.SCH / "runtime.py": (ROOT / "deployment/sch/runtime.py", 0o644),
        app / "main.py": (ROOT / "web/backend/app/main.py", 0o644),
        app / "sessions/control.py": (ROOT / "web/backend/app/sessions/control.py", 0o644),
        app / "gateways/logger_events.py": (ROOT / "web/backend/app/gateways/logger_events.py", 0o644),
        inv.UNITS / "yorik-motion.service.d/60-yorik-logger-motion.conf":
            (HERE / "60-yorik-logger-motion.conf", 0o644),
        inv.UNITS / "yorik-web.service.d/61-yorik-logger-web-events.conf":
            (HERE / "61-yorik-logger-web-events.conf", 0o644),
    }


def snapshot(items):
    return {str(p): stage.sha(p, mode) if c.exists(p) else None
            for p, (_, mode) in items.items()}


def parent():
    prior = i.load(stable.BUNDLE)
    require(prior["phase"] == "APPLIED", "Expected applied Motion stabilization")
    r.verify_files(prior, "new")
    r.unit_layout(prior, loaded=True, gated=False)
    r.preserved(prior)
    return prior, stage.sha(stable.BUNDLE / "manifest.json", 0o600)


def baseline(items):
    r.other_fences()
    require(not c.exists(r.MARK) and not c.exists(r.PERMIT), "Maintenance already present")
    prior, parent_sha = parent()
    identity = c.owner_checks()[1]()
    motion = r.motion_evidence(identity, "new", control=True)
    c.ready_peripherals(identity)
    units = stable.f.current_units()
    can = r.can_now()
    require(can == r.expected_can(prior, "new"), "CAN configuration changed")
    old = snapshot(items)
    for dest, (src, mode) in items.items():
        stage.trusted(dest.parent)
        if dest.name in ("logger_events.py", "60-yorik-logger-motion.conf", "61-yorik-logger-web-events.conf"):
            require(old[str(dest)] is None, "Unexpected preexisting producer artifact: " + str(dest))
        else:
            require(old[str(dest)] is not None, "Missing installed artifact: " + str(dest))
        if dest.parent == INSTALL / "logger" or dest in (
                Path("/etc/sysusers.d/yorik-logger.conf"), Path("/etc/tmpfiles.d/yorik-logger.conf")):
            git = ("git", "-c", "safe.directory=" + str(ROOT), "-C", str(ROOT))
            expected = stage.command(*git, "rev-parse", BASE + ":" + str(src.relative_to(ROOT)))
            require(stage.command(*git, "hash-object", str(dest)) == expected,
                    "Unexpected installed Logger baseline: " + str(dest))
    common = {str(p): stage.sha(p, 0o644) for p in (INSTALL / "generated" / GENERATED[0],
                                                    inv.SCH / "generated" / GENERATED[0])}
    return {"parent": parent_sha, "units": units, "identities": identity,
            "motion": stable.f.pair(motion), "can": can, "old": old, "common_bindings": common}


def verify_bundle(folder, data):
    stage.trusted(folder)
    require(stat.S_IMODE(folder.lstat().st_mode) == 0o700 and
            data["schema"] == 1 and data["phase"] == "STAGED" and data["approval"] == stage.token(
        {k: v for k, v in data.items() if k not in ("phase", "approval")}), "Invalid manifest")
    items = entries(Path("/unused"))
    require(set(data["files"]) == set(map(str, items)), "Unexpected release file set")
    for sub in ("previous", "candidate"):
        stage.trusted(folder / sub)
        require(stat.S_IMODE((folder / sub).lstat().st_mode) == 0o700, "Unexpected archive access")
    for dest, (_, mode) in items.items():
        row = data["files"][str(dest)]
        require(row["mode"] == mode and row["name"] == str(list(items).index(dest))
                and row["old"] == data["baseline"]["old"][str(dest)],
                "Unexpected archive entry")
        for key in ("old", "new"):
            path = folder / ("previous" if key == "old" else "candidate") / row["name"]
            digest = stage.sha(path, mode) if c.exists(path) else None
            require(digest == row[key], "Release archive changed: " + str(dest))


def ledger(event_id=None):
    argv = ["/usr/bin/python3", "-I", "-B", str(INSTALL / "read_ledger.py")]
    if event_id is not None:
        argv.extend(("--event-id", event_id))
    return json.loads(stage.command(*argv))


def verify_receipts(prior):
    require(bool(prior["records"]), "Expected existing ledger evidence")
    for expected in prior["records"]:
        actual = ledger(expected["event_id"])
        require(actual["records"] == [expected], "Previously committed receipt changed")


def prepare(build):
    head = stage.build_head(build)
    receipt = json.loads(stage.read_small(build / "incident-build.json"))
    require(receipt == {n: stage.sha(build / n) for n in BUILD}, "Changed source-check build")
    items = entries(build)
    before = baseline(items)
    prior_ledger = ledger()
    require(bool(prior_ledger["records"]), "Expected existing Logger receipts")
    require(len(set(before["common_bindings"].values())) == 1
            and receipt["generated/" + GENERATED[0]] in before["common_bindings"].values(),
            "Existing YCL binding differs; inspect before exchange")
    require(not c.exists(BUNDLE), "Existing incident release; inspect")
    stage.trusted(BUNDLE.parent)
    with tempfile.TemporaryDirectory(prefix=".logger-incidents-", dir=BUNDLE.parent) as tmp:
        tmp = Path(tmp)
        gen = tmp / "generated"
        gen.mkdir()
        stage.command("/usr/bin/protoc", "-I" + str(ROOT / "contracts/ycl/v1"),
                      "-I" + str(ROOT / "contracts/logger/v1"), "--python_out=" + str(gen),
                      str(ROOT / "contracts/ycl/v1/ycl_transport_v1.proto"),
                      str(ROOT / "contracts/logger/v1/logger_event_v1.proto"))
        require(all(stage.sha(gen / n) == receipt["generated/" + n] for n in GENERATED),
                "Generated wire differs")
        # Existing isolated cross-principal test uses sacrificial TEST ledger only.
        import subprocess
        subprocess.run(["/usr/bin/python3", "-B", str(ROOT / "tests/accept_logger_capabilities.py"),
                        "--generated", str(gen)], check=True, timeout=180,
                       env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C",
                            "PYTHONPATH": str(ROOT) + ":" + str(gen)})
        require(baseline(items) == before and stage.checkout_head() == head,
                "Baseline changed during qualification")
        folder = tmp / "bundle"
        folder.mkdir(mode=0o700)
        for sub in ("previous", "candidate"):
            (folder / sub).mkdir(mode=0o700)
        files = {}
        for n, (dest, (src, mode)) in enumerate(items.items()):
            name, old = str(n), before["old"][str(dest)]
            new = receipt["motion/yorik_motion"] if dest.name == "yorik_motion" else stage.sha(src)
            if dest.name == "logger_event_v1_pb2.py":
                src = gen / dest.name
                new = receipt["generated/" + dest.name]
            if old is not None:
                stage.copy_verified(dest, folder / "previous" / name, mode, old)
            stage.copy_verified(src, folder / "candidate" / name, mode, new)
            files[str(dest)] = {"name": name, "mode": mode, "old": old, "new": new}
        data = {"schema": 1, "phase": "STAGED", "head": head, "baseline": before,
                "files": files, "ledger": prior_ledger}
        data["approval"] = stage.token({k: v for k, v in data.items() if k != "phase"})
        stable.f.save_manifest(folder, data)
        verify_bundle(folder, data)
        verify_receipts(prior_ledger)
        require(baseline(items) == before and stage.checkout_head() == head
                and not c.exists(BUNDLE), "Baseline changed before staging")
        for sub in ("previous", "candidate"):
            stage.sync_dir(folder / sub)
        stage.sync_dir(folder)
        os.rename(folder, BUNDLE)
        stage.sync_dir(BUNDLE.parent)
    print(LABEL + "_STAGED (services, installed files, ledger and CAN unchanged)")
    print(json.dumps({"phase": "STAGED", "approval": data["approval"]}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", required=True, type=Path)
    args = parser.parse_args()
    require(os.getresuid() == (0, 0, 0), "sudo required")
    os.umask(0o022)
    with ExitStack() as locks:
        for path in (stable.release.JOURNAL / "lock", stage.BUNDLE / "cutover.lock",
                     r.BUNDLE / "cutover.lock"):
            stable.release.acquire_lock(locks, path)
        prepare(args.build.resolve(strict=True))


if __name__ == "__main__":
    main()
