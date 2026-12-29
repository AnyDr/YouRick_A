"""Coordinated Registry 11 IDLE control release; stage, apply, rollback, recover.

No CAN reconfiguration, no commands to move, no automatic recovery of authority.
Owner must secure the physical bench before apply, rollback or recovery.
"""
import argparse
from contextlib import ExitStack
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import followup_release as f

r, c, release, inv, stage, require = f.r, f.c, f.release, f.inv, f.stage, f.require
ROOT, UNITS = inv.ROOT, inv.UNITS
BUNDLE = Path("/var/lib/yorik-idle-motion-release")
DROP = UNITS / "yorik-motion.service.d/85-yorik-idle-control.conf"
DROP_BYTES = b"[Service]\nEnvironment=YORIK_MOTION_CONTROL=1\n"
DROP_HASH = hashlib.sha256(DROP_BYTES).hexdigest()
SCHEMA_BLOB = "c820f319b549a243766b25d62c295561f3806040"
BASE_HEAD = "31e1ef4daf6b686e20f8b57b14911298bf30af5c"
RELEASE_PATHS = {"core/sch/service.cpp", "core/sch/service.hpp",
              "deployment/motion/idle_release.py", "deployment/motion/cutover.py",
              "deployment/motion/registry11_cutover.py", "deployment/motion/registry11_stage.py",
              "tests/test_registry11_inventory.py",
              "tests/test_motion_idle_release.py", "web/tests/test_live_presentation.mjs",
              "docs/Build_Development/03_Propulsion/Developing.md"}
PHASES = {"STAGED", "MAINTENANCE", "APPLIED", "ROLLING_BACK", "ROLLED_BACK"}
DESTS = (inv.CORE / "bin/yorik_motion", inv.CORE / "bin/yorik_ssm",
         inv.SCH / "bin/yorik_sch", inv.CORE / "motion_runtime.py",
         inv.SCH / "runtime.py", inv.SCH_BINDING, inv.SCH_CLIENT)


def sources(build):
    all_files = {**inv.files(build), inv.SCH_BINDING: (build / inv.SCH_BINDING_KEY, 0o644),
                 inv.SCH_CLIENT: (ROOT / "libraries/sch/client.py", 0o644)}
    return {p: all_files[p] for p in DESTS}


def scope():
    return {str(p): {"name": f"{i:02d}-{p.name}", "mode": mode}
            for i, (p, (_, mode)) in enumerate(sources(Path("/unused")).items())}


def checkout():
    head = stage.checkout_head()
    git = ("git", "-c", "safe.directory=" + str(ROOT), "-C", str(ROOT))
    stage.command(*git, "merge-base", "--is-ancestor", BASE_HEAD, head)
    changed = set(stage.command(*git, "diff", "--name-only", "--no-renames", BASE_HEAD, head).splitlines())
    require(changed <= RELEASE_PATHS, "Unexpected source changes beyond IDLE release scope")
    return head


def candidate(build):
    return read_candidate(build, checkout())


def read_candidate(build, head):
    receipt = json.loads(stage.read_small(build / inv.RECEIPT, inv.LIMIT))
    require(receipt["head"] == head and inv.candidate(build) == receipt, "Build receipt changed")
    result = deepcopy(receipt)
    result["files"][str(inv.SCH_BINDING)] = receipt["bindings"][inv.SCH_BINDING_KEY]
    result["files"][str(inv.SCH_CLIENT)] = stage.sha(sources(build)[inv.SCH_CLIENT][0])
    require(all(result["files"][str(p)] == stage.sha(src)
                for p, (src, _) in sources(build).items()), "Candidate file changed")
    return result


def view(data):
    v = deepcopy(data)
    if c.exists(DROP):
        c.exact_file(DROP, DROP_BYTES)
        row = v["baseline"]["units"][c.MOTION]
        files = v["baseline"]["unit_files"]
        # The stabilization baseline already contains the control drop-in.
        # Historical IDLE staging starts without it.
        if str(DROP) not in row["DropInPaths"].split():
            row["DropInPaths"] += " " + str(DROP)
        require(files.get(str(DROP), DROP_HASH) == DROP_HASH, "Control drop hash differs")
        files[str(DROP)] = DROP_HASH
    return v


def inspect(build):
    r.other_fences()
    require(not c.exists(r.MARK) and not c.exists(r.PERMIT) and not c.exists(DROP),
            "Existing maintenance or control configuration")
    previous = f.load()
    require(previous["phase"] == "APPLIED", "Telemetry follow-up release must be APPLIED")
    r.verify_files(previous, "new")
    f.extra_state(previous, "new")
    units = f.current_units()
    require(all(v["ActiveState"] == "active" for v in units.values()), "Inactive owner")
    unit_files = {}
    for unit, row in units.items():
        require(row["FragmentPath"] == str(UNITS / unit), "Unexpected unit fragment")
        for name in (row["FragmentPath"], *row["DropInPaths"].split()):
            path = Path(name)
            stage.trusted(path.parent)
            unit_files[name] = stage.sha(path, 0o644)
    identities = c.owner_checks()[1]()
    evidence = r.motion_evidence(identities, "new")
    c.ready_peripherals(identities)
    can = r.can_now()
    require(can["restart_ms"] == 1000, "CAN restart policy differs")
    baseline_can = {**can, "restart_ms": 0}
    release.validate_can(baseline_can)
    receipt = candidate(build)
    # No registry migration and no unrelated executable replacement.
    for path in inv.REGISTRIES:
        require(stage.sha(path, 0o644) == stage.sha(inv.REGISTRY), "Installed registry differs")
    preserved = {}
    for prefix in (inv.CORE, inv.SCH):
        folder = prefix / "generated"
        stage.trusted(folder)
        for path in sorted(folder.glob("*_pb2.py")):
            if path != inv.SCH_BINDING:
                digest = stage.sha(path, 0o644)
                require(receipt["bindings"].get("web-generated/" + path.name) == digest,
                        "Unchanged generated contract differs: " + str(path))
                preserved[str(path)] = digest
    for path in inv.REGISTRIES:
        preserved[str(path)] = stage.sha(path, 0o644)
    # Existing immutable CAN boot files must not change in either direction.
    for path in f.EXTRAS:
        preserved[str(path)] = stage.sha(path, 0o644)
    archives = scope()
    installed = {}
    for path, entry in archives.items():
        stage.trusted(Path(path).parent)
        installed[path] = stage.sha(Path(path), entry["mode"])
    base = {"units": units, "unit_files": unit_files, "preserved": preserved,
            "identities": identities, "motion": f.pair(evidence), "can0": baseline_can,
            "installed": installed, "web": inv.web_inventory(),
            "candidate": {"files": {p: receipt["files"][p] for p in archives}, "web": receipt["web"]}}
    data = {"schema": 1, "phase": "STAGED", "head": receipt["head"], "baseline": base,
            "archives": archives, "control_drop_sha256": DROP_HASH}
    data["approval"] = stage.token({k: v for k, v in data.items() if k != "phase"})
    r.unit_layout(data, loaded=True, gated=False)
    r.preserved(data)
    return data, receipt


def verify_bundle(folder, data):
    stage.trusted(folder)
    require(stat.S_IMODE(folder.lstat().st_mode) == 0o700 and data["schema"] == 1
            and data["phase"] in PHASES and data["archives"] == scope()
            and data["control_drop_sha256"] == DROP_HASH
            and stage.token({k: v for k, v in data.items() if k not in ("phase", "approval")}) == data["approval"],
            "Invalid IDLE release manifest")
    for key, wanted in (("previous", "old"), ("candidate", "new")):
        files, web = r.hashes(data, wanted)
        stage.trusted(folder / key)
        for path, entry in data["archives"].items():
            require(stage.sha(folder / key / entry["name"], entry["mode"]) == files[path],
                    "Archive file differs: " + path)
        for name in release.WEB_PATHS:
            require(release.digest(folder / key / "web" / name, 0) == web[name], "Archived Web differs")


def prepare(build, *, bundle=None, inspect_fn=None, sources_fn=None, label="MOTION_IDLE_RELEASE"):
    bundle = BUNDLE if bundle is None else bundle
    inspect_fn = inspect if inspect_fn is None else inspect_fn
    sources_fn = sources if sources_fn is None else sources_fn
    require(not c.exists(bundle), "IDLE release archive already exists")
    data, receipt = inspect_fn(build)
    with tempfile.TemporaryDirectory(prefix=".motion-idle-", dir=bundle.parent) as tmp:
        tmp = Path(tmp)
        # Reproduce generated schemas, run cross-principal disposable no-CAN test.
        release.freeze_qualification(build, {"candidate": receipt}, tmp, sch_blob=SCHEMA_BLOB)
        require(inspect_fn(build)[0] == data, "Baseline changed during qualification")
        folder = tmp / "bundle"
        folder.mkdir(mode=0o700)
        for key, wanted in (("previous", "old"), ("candidate", "new")):
            dest = folder / key
            dest.mkdir(mode=0o700)
            (dest / "web").mkdir(mode=0o700)
            files, web = r.hashes(data, wanted)
            for path, entry in data["archives"].items():
                source = Path(path) if wanted == "old" else sources_fn(build)[Path(path)][0]
                stage.copy_verified(source, dest / entry["name"], entry["mode"], files[path])
            trees = release.WEB_PATHS if wanted == "old" else inv.web_trees(build)
            for name, src in trees.items():
                release.copy_tree(src, dest / "web" / name, web[name], previous=wanted == "old")
            stage.sync_dir(dest / "web")
            stage.sync_dir(dest)
        f.save_manifest(folder, data)
        verify_bundle(folder, data)
        require(inspect_fn(build)[0] == data and not c.exists(bundle), "Baseline changed before staging")
        os.rename(folder, bundle)
        stage.sync_dir(bundle.parent)
    print(label + "_STAGED (installed files, services and CAN unchanged)")
    print(json.dumps({"phase": "STAGED", "approval": data["approval"]}))


def load(bundle=None):
    bundle = BUNDLE if bundle is None else bundle
    stage.trusted(bundle)
    stage.sha(bundle / "manifest.json", 0o600)
    data = json.loads(stage.read_small(bundle / "manifest.json", inv.LIMIT))
    verify_bundle(bundle, data)
    return data


def phase(data, value, *, bundle=None):
    data["phase"] = value
    f.save_manifest(BUNDLE if bundle is None else bundle, data)
    print("MOTION_IDLE_RELEASE_PHASE", value, flush=True)


def block(data):
    v = view(data)
    r.verify_files(data, "known")
    c.remove_exact(r.PERMIT, r.marker(data))
    if c.exists(r.MARK):
        # Interrupted exchange may have changed the drop-in on disk but
        # daemon-reload not yet completed; validate exact files then reload.
        c.exact_file(r.MARK, r.marker(data))
        for unit in r.STOP_ORDER:
            c.create_exact(r.gate_path(unit), r.GATE_BYTES)
        c.ctl("daemon-reload")
        r.verify_blocked(v)
    else:
        r.block(v)


def exchange(data, wanted):
    r.exchange(view(data), wanted, bundle=BUNDLE)
    if wanted == "new":
        c.create_exact(DROP, DROP_BYTES)
    else:
        c.remove_exact(DROP, DROP_BYTES)
    c.ctl("daemon-reload")
    r.verify_blocked(view(data))


def finish(data, wanted, *, bundle=None):
    phase(data, "APPLIED" if wanted == "new" else "ROLLED_BACK", bundle=bundle)
    c.remove_exact(r.MARK, r.marker(data))
    c.remove_exact(r.PERMIT, r.marker(data))
    for unit in r.STOP_ORDER:
        c.remove_exact(r.gate_path(unit), r.GATE_BYTES)
    c.ctl("daemon-reload")
    r.unit_layout(view(data), loaded=True, gated=False)


def apply(data, approved, wanted):
    require(approved == data["approval"], "Explicit inventory approval required")
    require(wanted in ("old", "new") and
            (data["phase"] == "STAGED" if wanted == "new" else data["phase"] in PHASES - {"STAGED", "ROLLED_BACK"}),
            "Unexpected IDLE release phase")
    require(checkout() == data["head"], "Checkout differs from staged build")
    r.other_fences()
    r.verify_files(data, "known")
    r.preserved(view(data))
    require(r.can_now() == r.expected_can(data, "new"), "CAN configuration changed; inspect first")
    identity, old = None, None
    if wanted == "new":
        require(not c.exists(r.MARK) and not c.exists(r.PERMIT) and not c.exists(DROP),
                "Unexpected staged fence or control drop-in")
        r.unit_layout(data, loaded=True, gated=False)
        r.verify_files(data, "old")
        require(f.current_units() == data["baseline"]["units"], "Owner PIDs changed since staging")
        identity = c.owner_checks()[1]()
        old = r.motion_evidence(identity, "new")
        require(identity == data["baseline"]["identities"] and f.pair(old) == data["baseline"]["motion"],
                "Owner generations changed since staging")
        c.ready_peripherals(identity)
    phase(data, "MAINTENANCE" if wanted == "new" else "ROLLING_BACK")
    try:
        block(data)
        # Old control pair may be retired only after every owner is absent.
        # Bench authorization is external; no STOP receipt is invented.
        r.stop(view(data), old, allow_control=wanted == "old")
        exchange(data, wanted)
        v = view(data)
        files, web = r.hashes(data, wanted)
        v["baseline"]["candidate"] = {"files": files, "web": web}
        evidence = r.start(v, "new", identity, control=wanted == "new")
        r.preserved(v)
        finish(data, wanted)
        print(json.dumps({"result": "MOTION_IDLE_RELEASE_READY" if wanted == "new" else "MOTION_IDLE_ROLLBACK_READY",
                          "motion": evidence, "actuation_qualified": False}))
    except BaseException:
        # Never restart an uncertain or partially exchanged pair.
        try:
            block(data)
            r.stop(view(data), allow_control=True)
        except Exception as error:
            print("MOTION_IDLE_REFENCE_FAILED:", error, file=sys.stderr)
        raise
    finally:
        c.remove_exact(r.PERMIT, r.marker(data))


def recover(data, approved, *, bundle=None):
    """Restart only the already verified applied profile; never exchange files.

    This is explicit maintenance, not a fault-clear RPC. Operational owners
    must still respond (unavailable Motion measurements are allowed).
    """
    require(data["phase"] == "APPLIED" and approved == data["approval"],
            "Applied IDLE inventory approval required")
    r.other_fences()
    require(not c.exists(r.MARK) and not c.exists(r.PERMIT) and c.exists(DROP),
            "Unexpected maintenance fence or missing control profile")
    v = view(data)
    r.verify_files(data, "new")
    r.unit_layout(v, loaded=True, gated=False)
    r.preserved(v)
    require(r.can_now() == r.expected_can(data, "new"), "CAN configuration changed; inspect first")
    # The existing operational check requires logical IDLE, current SCH/SDH
    # identities and no conflicting network transaction. No physical STOP
    # is inferred from this or from the telemetry validity.
    identity = c.owner_checks()[1]()
    old = r.motion_evidence(identity, "new", control=True)
    c.ready_peripherals(identity)
    phase(data, "MAINTENANCE", bundle=bundle)
    try:
        block(data)
        r.stop(view(data), old, allow_control=True)
        evidence = r.start(view(data), "new", identity, control=True)
        require(all(evidence[k] != old[k] for k in ("sch", "motion", "generation"))
                and not set(evidence["epochs"].values()) & set(old["epochs"].values()),
                "Recovered Motion pair reused an identity or producer epoch")
        finish(data, "new", bundle=bundle)
        print(json.dumps({"result": "MOTION_IDLE_RECOVERY_READY", "motion": evidence,
                          "actuation_qualified": False}))
    except BaseException:
        # Keep a failed restart fenced; do not loop, replay or clear a latch.
        try:
            phase(data, "MAINTENANCE", bundle=bundle)
            block(data)
            r.stop(view(data), allow_control=True)
        except Exception as error:
            print("MOTION_IDLE_RECOVERY_REFENCE_FAILED:", error, file=sys.stderr)
        raise
    finally:
        c.remove_exact(r.PERMIT, r.marker(data))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("stage", "status", "apply", "rollback", "recover"))
    parser.add_argument("--build", type=Path)
    parser.add_argument("--approved-inventory")
    parser.add_argument("--bench-secured", action="store_true")
    args = parser.parse_args()
    require(os.getresuid() == (0, 0, 0), "sudo required")
    os.umask(0o022)
    with ExitStack() as locks:
        for path in (release.JOURNAL / "lock", stage.BUNDLE / "cutover.lock", r.BUNDLE / "cutover.lock"):
            release.acquire_lock(locks, path)
        if args.action == "stage":
            require(args.build is not None, "Build directory required")
            prepare(args.build.resolve(strict=True))
        else:
            data = load()
            if args.action == "status":
                print(json.dumps({"phase": data["phase"], "approval": data["approval"],
                                  "maintenance": c.exists(r.MARK), "boot_permit": c.exists(r.PERMIT)}))
            else:
                require(args.bench_secured and args.approved_inventory, "Bench and inventory approval required")
                if args.action == "recover":
                    recover(data, args.approved_inventory)
                else:
                    apply(data, args.approved_inventory, "new" if args.action == "apply" else "old")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("MOTION_IDLE_RELEASE_FAILED:", type(error).__name__, str(error), file=sys.stderr)
        sys.exit(1)
