"""Install the IDLE stabilization over the exact applied IDLE archive.

Both profiles are CONTROL; only Motion/SCH binaries and frontend dist change.
Explicit secured-bench maintenance; no CAN configuration or drive commands.
"""
import argparse
from contextlib import ExitStack
from copy import deepcopy
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import idle_release as i

r, c, f, inv, release, stage, require = i.r, i.c, i.f, i.inv, i.release, i.stage, i.require
BUNDLE = Path("/var/lib/yorik-motion-stabilization-release")
BASE_HEAD = "32cb5234aecdf7de9cb02520ae05348b56744ed5"
LABEL = "MOTION_STABILIZATION_RELEASE"
CHANGE = {inv.CORE / "bin/yorik_motion", inv.SCH / "bin/yorik_sch"}
PATHS = {
    "core/motion/dji_adapter.cpp", "core/motion/dji_adapter.hpp",
    "core/motion/motion_service.cpp", "core/sch/motion_bridge.cpp",
    "core/sch/motion_owner.hpp", "core/sch/power.hpp",
    "core/sch/service.cpp", "core/sch/service.hpp",
    "deployment/motion/build.sh", "deployment/motion/idle_release.py",
    "deployment/motion/stabilization_release.py",
    "docs/Build_Development/03_Propulsion/Developing.md",
    "libraries/robomaster_can_controller/README.md",
    "libraries/robomaster_can_controller/include/robomaster_can_controller/handler.h",
    "libraries/robomaster_can_controller/include/robomaster_can_controller/robomaster.h",
    "libraries/robomaster_can_controller/include/robomaster_can_controller/tx_scheduler.h",
    "libraries/robomaster_can_controller/src/handler.cpp",
    "libraries/robomaster_can_controller/src/robomaster.cpp",
    "libraries/robomaster_can_controller/tests/tx_scheduler_tests.cpp",
    "tests/sch_core_tests.cpp", "tests/sch_motion_bridge_tests.cpp",
    "tests/sch_motion_owner_tests.cpp", "tests/test_motion_idle_release.py",
    "tests/test_motion_stabilization_release.py",
    "web/frontend/src/services/manualMotion.ts", "web/tests/test_control_channel.mjs",
}


def checkout():
    head = stage.checkout_head()
    git = ("git", "-c", "safe.directory=" + str(inv.ROOT), "-C", str(inv.ROOT))
    stage.command(*git, "merge-base", "--is-ancestor", BASE_HEAD, head)
    changed = set(stage.command(*git, "diff", "--name-only", "--no-renames", BASE_HEAD, head).splitlines())
    require(changed and changed <= PATHS, "Unexpected source changes beyond stabilization scope")
    return head


def parent():
    prior = i.load()
    require(prior["phase"] == "APPLIED" and prior["head"] == BASE_HEAD,
            "Expected applied IDLE baseline")
    return prior, stage.sha(i.BUNDLE / "manifest.json", 0o600)


def sources(build):
    # Rebuilt but unchanged components are not exchanged: binary reproducibility
    # across different build roots is not required for a retained executable.
    return {path: (src if path in CHANGE else path, mode)
            for path, (src, mode) in i.sources(build).items()}


def inspect(build):
    r.other_fences()
    require(not c.exists(r.MARK) and not c.exists(r.PERMIT) and c.exists(i.DROP),
            "Outstanding maintenance or missing CONTROL configuration")
    prior, parent_hash = parent()
    v = i.view(prior)
    r.verify_files(prior, "new")
    r.unit_layout(v, loaded=True, gated=False)
    r.preserved(v)
    require(r.can_now() == r.expected_can(prior, "new"), "CAN configuration changed; inspect first")
    identity = c.owner_checks()[1]()
    old = r.motion_evidence(identity, "new", control=True)
    c.ready_peripherals(identity)
    receipt = i.read_candidate(build, checkout())
    base = deepcopy(v["baseline"])
    base.update(units=f.current_units(), identities=identity, motion=f.pair(old))
    base["installed"], base["web"] = r.hashes(prior, "new")
    require(receipt["web"]["app"] == base["web"]["app"], "Backend changes outside release scope")
    for path in (inv.SCH_BINDING, inv.SCH_CLIENT, inv.CORE / "motion_runtime.py", inv.SCH / "runtime.py"):
        require(receipt["files"][str(path)] == base["installed"][str(path)],
                "Retained control artifact differs: " + str(path))
    for path, expected in base["preserved"].items():
        if Path(path).suffix == ".py" and Path(path).name.endswith("_pb2.py"):
            require(receipt["bindings"].get("web-generated/" + Path(path).name) == expected,
                    "Retained generated binding differs: " + path)
    files = {path: receipt["files"][path] if Path(path) in CHANGE else digest
             for path, digest in base["installed"].items()}
    base["candidate"] = {"files": files, "web": receipt["web"]}
    data = {"schema": 1, "phase": "STAGED", "head": receipt["head"], "baseline": base,
            "archives": i.scope(), "control_drop_sha256": i.DROP_HASH, "parent": parent_hash}
    data["approval"] = stage.token({k: v for k, v in data.items() if k != "phase"})
    r.unit_layout(data, loaded=True, gated=False)
    r.preserved(data)
    return data, receipt


def verify_parent(data):
    _, observed = parent()
    require(observed == data["parent"], "Applied IDLE manifest changed")
    require(c.exists(i.DROP), "CONTROL profile missing")
    c.exact_file(i.DROP, i.DROP_BYTES)


def apply(data, approved, wanted):
    require(approved == data["approval"], "Explicit inventory approval required")
    require(wanted in ("old", "new") and
            (data["phase"] == "STAGED" if wanted == "new" else data["phase"] in i.PHASES - {"STAGED", "ROLLED_BACK"}),
            "Unexpected stabilization release phase")
    require(checkout() == data["head"], "Checkout differs from staged build")
    verify_parent(data)
    r.other_fences()
    r.verify_files(data, "known")
    r.preserved(data)
    require(r.can_now() == r.expected_can(data, "new"), "CAN configuration changed; inspect first")
    identity, old = None, None
    if wanted == "new":
        require(not c.exists(r.MARK) and not c.exists(r.PERMIT), "Unexpected staged fence")
        r.unit_layout(data, loaded=True, gated=False)
        r.verify_files(data, "old")
        require(f.current_units() == data["baseline"]["units"], "Owner PIDs changed since staging")
        identity = c.owner_checks()[1]()
        old = r.motion_evidence(identity, "new", control=True)
        require(identity == data["baseline"]["identities"] and f.pair(old) == data["baseline"]["motion"],
                "Owner generations changed since staging")
        c.ready_peripherals(identity)
    i.phase(data, "MAINTENANCE" if wanted == "new" else "ROLLING_BACK", bundle=BUNDLE)
    try:
        i.block(data)
        r.stop(data, old, allow_control=True)
        r.exchange(data, wanted, bundle=BUNDLE)
        v = deepcopy(data)
        files, web = r.hashes(data, wanted)
        v["baseline"]["candidate"] = {"files": files, "web": web}
        evidence = r.start(v, "new", identity, control=True)
        r.preserved(v)
        i.finish(data, wanted, bundle=BUNDLE)
        print(json.dumps({"result": LABEL + ("_READY" if wanted == "new" else "_ROLLBACK_READY"),
                          "motion": evidence, "actuation_qualified": False}))
    except BaseException:
        try:
            i.phase(data, "MAINTENANCE" if wanted == "new" else "ROLLING_BACK", bundle=BUNDLE)
            i.block(data)
            r.stop(data, allow_control=True)
        except Exception as error:
            print(LABEL + "_REFENCE_FAILED:", error, file=sys.stderr)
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
            i.prepare(args.build.resolve(strict=True), bundle=BUNDLE, inspect_fn=inspect,
                      sources_fn=sources, label=LABEL)
        else:
            data = i.load(BUNDLE)
            require("parent" in data, "Not a stabilization manifest")
            if args.action == "status":
                print(json.dumps({"phase": data["phase"], "approval": data["approval"],
                                  "maintenance": c.exists(r.MARK), "boot_permit": c.exists(r.PERMIT)}))
            else:
                require(args.bench_secured and args.approved_inventory, "Bench and inventory approval required")
                if args.action == "recover":
                    verify_parent(data)
                    i.recover(data, args.approved_inventory, bundle=BUNDLE)
                else:
                    apply(data, args.approved_inventory, "new" if args.action == "apply" else "old")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(LABEL + "_FAILED:", type(error).__name__, str(error), file=sys.stderr)
        sys.exit(1)
