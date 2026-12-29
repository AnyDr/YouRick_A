"""Registry 11 follow-up: exact archive, isolated qualification, explicit cutover.

Keep the already applied Registry 11 archive intact. Only SCH, Web and the
three new CAN boot files change. No CAN traffic/actuation qualification here.
"""
import argparse
from contextlib import ExitStack
from copy import deepcopy
import json
import os
from pathlib import Path
import stat
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import registry11_cutover as r
from update_web import exchange as exchange_tree

c, release, inv, stage, require = r.c, r.release, r.inv, r.stage, r.require
ROOT, UNITS = inv.ROOT, inv.UNITS
BUNDLE = Path("/var/lib/yorik-motion-followup-release")
TESTED = "312b31a4b340e5cf015be8f7725aa260fd596dcd"
TOOLS = {"deployment/motion/followup_release.py", "tests/test_motion_followup_release.py",
         "docs/Build_Development/03_Propulsion/Developing.md"}
SCH = inv.SCH / "bin/yorik_sch"
BOOT = UNITS / "yorik-can0.service"
DROP = UNITS / "yorik-motion.service.d/80-yorik-can0.conf"
EXTRAS = {inv.CORE / "can0_boot.py": "can0_boot.py", BOOT: "yorik-can0.service",
          DROP: "motion-can0.conf"}
PHASES = {"STAGED", "MAINTENANCE", "APPLIED", "ROLLING_BACK", "ROLLED_BACK"}
SCOPE = {str(SCH): {"name": "yorik_sch", "mode": 0o755}}


def checkout():
    head = stage.checkout_head()
    if head != TESTED:
        git = ("git", "-c", "safe.directory=" + str(ROOT), "-C", str(ROOT))
        stage.command(*git, "merge-base", "--is-ancestor", TESTED, head)
        changed = set(stage.command(*git, "diff", "--name-only", "--no-renames", TESTED, head).splitlines())
        require(changed <= TOOLS, "Source changed after qualification build")
    return head


def candidate(build):
    checkout()
    require(stage.read_small(build / "source-head").strip() == TESTED, "Expected tested build HEAD")
    stage.build_inventory(build)
    receipt = json.loads(stage.read_small(build / inv.RECEIPT, inv.LIMIT))
    require(receipt["head"] == TESTED, "Unexpected receipt HEAD")
    require(receipt["files"] == {str(dest): stage.sha(src) for dest, (src, _) in inv.files(build).items()},
            "Build files changed after source checks")
    require(receipt["web"] == {name: release.digest(path) for name, path in inv.web_trees(build).items()},
            "Web build changed after source checks")
    require(receipt["qualification"] == stage.sha(build / "motion/yorik_motion_bridge_wire_tests"),
            "Qualification executable changed")
    for folder, families in (("generated", ("ycl", "sdh", "motion")), ("web-generated", inv.FAMILIES)):
        names = {p.stem + "_pb2.py" for family in families for p in (ROOT / "contracts" / family / "v1").glob("*.proto")}
        require(names == {p.name for p in (build / folder).glob("*_pb2.py")}, "Generated scope changed")
        require(all(receipt["bindings"][folder + "/" + name] == stage.sha(build / folder / name)
                    for name in names), "Generated binding changed")
    receipt["files"][str(inv.SCH_BINDING)] = receipt["bindings"][inv.SCH_BINDING_KEY]
    return receipt


def prior():
    old = r.load()
    require(old["phase"] == "APPLIED", "Registry 11 must remain APPLIED")
    return old


def pair(evidence):
    return {k: evidence[k] for k in ("sch", "motion", "generation", "epochs")}


def current_units():
    return {unit: c.props(unit, *c.PROPERTIES) for unit in inv.UNITS_ALL}


def extra_state(data, wanted):
    for path in EXTRAS:
        expected = data["extras"][str(path)]
        actual = stage.sha(path, 0o644) if c.exists(path) else None
        require(actual in ((None, expected) if wanted == "known" else
                           (expected if wanted == "new" else None,)),
                "Unexpected CAN boot file: " + str(path))


def view(data):
    # Reuse the same maintenance fence and native readiness checks for both
    # directions. Both profiles remain Registry 11, with restart-ms 1000.
    v = deepcopy(data)
    if c.exists(DROP):
        v["baseline"]["units"][c.MOTION]["DropInPaths"] += " " + str(DROP)
        v["baseline"]["unit_files"][str(DROP)] = data["extras"][str(DROP)]
    return v


def unchanged(data):
    old = prior()
    require(stage.sha(r.BUNDLE / "manifest.json", 0o600) == data["parent"], "Parent release changed")
    for name, entry in old["archives"].items():
        if name != str(SCH):
            require(stage.sha(Path(name), entry["mode"]) == old["baseline"]["candidate"]["files"][name],
                    "Preserved Registry 11 artifact changed: " + name)
    r.preserved(view(data))


def inspect(build):
    r.other_fences()
    require(not c.exists(r.MARK) and not c.exists(r.PERMIT), "Outstanding maintenance")
    old = prior()
    r.verify_files(old, "new")
    r.unit_layout(old, loaded=True, gated=False)
    require(not any(c.exists(p) for p in EXTRAS) and c.props(BOOT.name, "LoadState")["LoadState"] == "not-found",
            "CAN boot provisioning already present")
    units = current_units()
    require(all(v["ActiveState"] == "active" for v in units.values()), "Inactive owner")
    identity = c.owner_checks()[1]()
    evidence = r.motion_evidence(identity, "new")
    c.ready_peripherals(identity)
    can = r.can_now()
    require(can["restart_ms"] == 1000, "CAN restart policy differs")
    baseline_can = {**can, "restart_ms": 0}
    release.validate_can(baseline_can)
    receipt = candidate(build)
    previous = old["baseline"]
    # No schema/binding/client migration in this release.
    for name, digest in {**previous["preserved"], str(inv.SCH_BINDING): previous["candidate"]["files"][str(inv.SCH_BINDING)]}.items():
        require(receipt["bindings"]["web-generated/" + Path(name).name] == digest, "Generated binding differs: " + name)
    require(stage.sha(ROOT / "libraries/sch/client.py") == previous["candidate"]["files"][str(inv.SCH_CLIENT)], "SCH client differs")
    baseline = {"units": units, "unit_files": previous["unit_files"], "preserved": previous["preserved"],
                "identities": identity, "motion": pair(evidence), "can0": baseline_can,
                "installed": {str(SCH): previous["candidate"]["files"][str(SCH)]},
                "web": previous["candidate"]["web"],
                "candidate": {"files": {str(SCH): receipt["files"][str(SCH)]}, "web": receipt["web"]}}
    data = {"schema": 1, "phase": "STAGED", "parent": stage.sha(r.BUNDLE / "manifest.json", 0o600),
            "baseline": baseline, "archives": SCOPE,
            "extras": {str(path): stage.sha(ROOT / "deployment/motion" / name) for path, name in EXTRAS.items()}}
    data["approval"] = stage.token({k: v for k, v in data.items() if k != "phase"})
    unchanged(data)
    return data, receipt


def save_manifest(folder, data):
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as out:
        path = Path(out.name)
        os.fchmod(out.fileno(), 0o600)
        out.write(stage.canonical(data))
        out.flush()
        os.fsync(out.fileno())
    try:
        os.replace(path, folder / "manifest.json")
        stage.sync_dir(folder)
    finally:
        path.unlink(missing_ok=True)


def verify_bundle(folder, data):
    stage.trusted(folder)
    require(stat.S_IMODE(folder.lstat().st_mode) == 0o700 and data["schema"] == 1
            and data["phase"] in PHASES and data["archives"] == SCOPE
            and set(data["extras"]) == {str(p) for p in EXTRAS}
            and stage.token({k: v for k, v in data.items() if k not in ("phase", "approval")}) == data["approval"],
            "Invalid follow-up manifest")
    for key, wanted in (("previous", "old"), ("candidate", "new")):
        files, web = r.hashes(data, wanted)
        stage.trusted(folder / key)
        require(stage.sha(folder / key / "yorik_sch", 0o755) == files[str(SCH)], "Archived SCH differs")
        for name in release.WEB_PATHS:
            require(release.digest(folder / key / "web" / name, 0) == web[name], "Archived Web differs")
    for path, name in EXTRAS.items():
        require(stage.sha(folder / "candidate" / name, 0o644) == data["extras"][str(path)], "Archived boot file differs")


def prepare(build):
    require(not c.exists(BUNDLE), "Follow-up archive already exists")
    data, receipt = inspect(build)
    with tempfile.TemporaryDirectory(prefix=".motion-followup-", dir=BUNDLE.parent) as tmp:
        tmp = Path(tmp)
        qualification = {"candidate": receipt}
        release.freeze_qualification(build, qualification, tmp)
        require(inspect(build)[0] == data, "Baseline changed during qualification")
        folder = tmp / "bundle"
        folder.mkdir(mode=0o700)
        for key, wanted in (("previous", "old"), ("candidate", "new")):
            dest = folder / key
            dest.mkdir(mode=0o700)
            (dest / "web").mkdir(mode=0o700)
            files, web = r.hashes(data, wanted)
            stage.copy_verified(SCH if wanted == "old" else build / "sch/yorik_sch",
                                dest / "yorik_sch", 0o755, files[str(SCH)])
            source = release.WEB_PATHS if wanted == "old" else inv.web_trees(build)
            for name, src in source.items():
                release.copy_tree(src, dest / "web" / name, web[name], previous=wanted == "old")
            stage.sync_dir(dest / "web")
            stage.sync_dir(dest)
        for path, name in EXTRAS.items():
            stage.copy_verified(ROOT / "deployment/motion" / name, folder / "candidate" / name,
                                0o644, data["extras"][str(path)])
        stage.sync_dir(folder / "candidate")
        save_manifest(folder, data)
        verify_bundle(folder, data)
        require(inspect(build)[0] == data and not c.exists(BUNDLE), "Baseline changed before staging")
        os.rename(folder, BUNDLE)
        stage.sync_dir(BUNDLE.parent)
    print("MOTION_FOLLOWUP_STAGED (installed files, services and CAN unchanged)")
    print(json.dumps({"phase": "STAGED", "approval": data["approval"]}))


def load():
    stage.trusted(BUNDLE)
    stage.sha(BUNDLE / "manifest.json", 0o600)
    data = json.loads(stage.read_small(BUNDLE / "manifest.json", inv.LIMIT))
    verify_bundle(BUNDLE, data)
    return data


def phase(data, value):
    data["phase"] = value
    save_manifest(BUNDLE, data)
    print("MOTION_FOLLOWUP_PHASE", value, flush=True)


def exchange(data, wanted):
    # All owners must be absent under the persistent common fence.
    r.verify_blocked(view(data))
    c.absent()
    r.verify_files(data, "known")
    extra_state(data, "known")
    unchanged(data)
    files, web = r.hashes(data, wanted)
    archive = BUNDLE / ("candidate" if wanted == "new" else "previous")
    if stage.sha(SCH, 0o755) != files[str(SCH)]:
        with tempfile.TemporaryDirectory(prefix=".motion-followup-", dir=SCH.parent) as tmp:
            candidate = Path(tmp) / "file"
            stage.copy_verified(archive / "yorik_sch", candidate, 0o755, files[str(SCH)])
            os.replace(candidate, SCH)
            stage.sync_dir(SCH.parent)
    for name, dest in release.WEB_PATHS.items():
        if release.digest(dest, 0) != web[name]:
            with tempfile.TemporaryDirectory(prefix=".motion-followup-", dir=inv.SCH) as tmp:
                tree = Path(tmp) / "tree"
                release.copy_tree(archive / "web" / name, tree, web[name], previous=True)
                exchange_tree(dest, tree)
                stage.sync_dir(dest.parent)
                stage.sync_dir(Path(tmp))
    if wanted == "new":
        # Publish dependency last. Reboot before that still sees the fence.
        for path, name in EXTRAS.items():
            c.create_exact(path, (archive / name).read_bytes())
    else:
        if c.exists(BOOT):
            c.ctl("stop", BOOT.name)
        for path, name in reversed(tuple(EXTRAS.items())):
            c.remove_exact(path, (BUNDLE / "candidate" / name).read_bytes())
    c.ctl("daemon-reload")
    extra_state(data, wanted)
    r.verify_blocked(view(data))
    r.verify_files(data, wanted)


def block(data):
    # Accept an interrupted exchange (drop-in on disk but not yet loaded)
    # only if every changed file is one of the archived versions. Reload
    # existing gate before inspecting the final loaded layout.
    extra_state(data, "known")
    r.verify_files(data, "known")
    c.remove_exact(r.PERMIT, r.marker(data))
    if c.exists(r.MARK):
        c.exact_file(r.MARK, r.marker(data))
        for unit in r.STOP_ORDER:
            c.create_exact(r.gate_path(unit), r.GATE_BYTES)
        c.ctl("daemon-reload")
        r.verify_blocked(view(data))
    else:
        r.block(view(data))


def finish(data, wanted):
    phase(data, "APPLIED" if wanted == "new" else "ROLLED_BACK")
    c.remove_exact(r.MARK, r.marker(data))
    c.remove_exact(r.PERMIT, r.marker(data))
    for unit in r.STOP_ORDER:
        c.remove_exact(r.gate_path(unit), r.GATE_BYTES)
    c.ctl("daemon-reload")
    r.unit_layout(view(data), loaded=True, gated=False)


def apply(data, approved, wanted):
    require(approved == data["approval"], "Explicit inventory approval required")
    require(data["phase"] == "STAGED" if wanted == "new" else data["phase"] != "ROLLED_BACK",
            "Unexpected follow-up phase")
    checkout()
    r.other_fences()
    unchanged(data)
    r.verify_files(data, "known")
    extra_state(data, "known")
    require(r.can_now() == r.expected_can(data, "new"), "CAN configuration changed; inspect first")
    identity = None
    if wanted == "new":
        require(not c.exists(r.MARK) and not c.exists(r.PERMIT), "Unexpected staged fence")
        r.unit_layout(view(data), loaded=True, gated=False)
        r.verify_files(data, "old")
        extra_state(data, "old")
        require(current_units() == data["baseline"]["units"], "Owner PIDs changed since staging")
        identity = c.owner_checks()[1]()
        old = r.motion_evidence(identity, "new")
        require(identity == data["baseline"]["identities"] and pair(old) == data["baseline"]["motion"],
                "Owner generations changed since staging")
        c.ready_peripherals(identity)
    else:
        old = None
    phase(data, "MAINTENANCE" if wanted == "new" else "ROLLING_BACK")
    try:
        block(data)
        r.stop(view(data), old)
        exchange(data, wanted)
        # r.start's 'new' is Registry 11 (four epochs), independent of the
        # selected SCH/Web follow-up version. Substitute only expected hashes.
        v = view(data)
        files, web = r.hashes(data, wanted)
        v["baseline"]["candidate"] = {"files": files, "web": web}
        evidence = r.start(v, "new", identity)
        if wanted == "new":
            state = c.props(BOOT.name, "ActiveState", "SubState", "Result")
            require(state == {"ActiveState": "active", "SubState": "exited", "Result": "success"},
                    "CAN boot provisioning not confirmed")
        unchanged(data)
        finish(data, wanted)
        print(json.dumps({"result": "MOTION_FOLLOWUP_READY" if wanted == "new" else "MOTION_FOLLOWUP_ROLLBACK_READY",
                          "motion": evidence, "can_restart_ms": 1000}))
    except BaseException:
        try:
            block(data)
            r.stop(view(data))
        except Exception as error:
            print("MOTION_FOLLOWUP_REFENCE_FAILED:", error, file=sys.stderr)
        raise
    finally:
        c.remove_exact(r.PERMIT, r.marker(data))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("stage", "status", "apply", "rollback"))
    parser.add_argument("--build", type=Path)
    parser.add_argument("--approved-inventory")
    parser.add_argument("--bench-secured", action="store_true")
    args = parser.parse_args()
    require(os.getresuid() == (0, 0, 0), "sudo required")
    os.umask(0o022)
    with ExitStack() as locks:
        # Participate in the same lock order as the original release.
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
                apply(data, args.approved_inventory, "new" if args.action == "apply" else "old")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("MOTION_FOLLOWUP_FAILED:", type(error).__name__, str(error), file=sys.stderr)
        sys.exit(1)
