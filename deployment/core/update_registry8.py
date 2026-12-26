"""Coordinated Data Registry 7 -> 8 cutover; retain Command Registry 4.

Only the accepted Core and Web release is exchanged, with no identity, network,
credential or permanent unit change. A partial exchange remains fenced for manual
inspection (not automatic software rollback).
"""
import argparse
from contextlib import ExitStack
import fcntl
import json
import os
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from update_registry6 import (CORE, CMD, SDH, SCH, MON, SSM, LOGIC, WEB, ALL,
                              UNITS, JOURNAL, sync, sync_parent, new_file,
                              trusted, check, match, tree, copy, digest, exchange,
                              ctl, properties, idle_network, preflight, observe)
from update_command_registry4 import installed_sha, stopped
from common import blob, command, root_file, ENV, ENGINE

MARK = UNITS/".yorik-registry8-maintenance"
GATE = "90-yorik-registry8-maintenance.conf"
PRIOR_MARKS = tuple(UNITS/f".yorik-registry{rev}-maintenance" for rev in (5, 6, 7)) + (
    UNITS/".yorik-command-registry4-maintenance",)
REGISTRIES = (CORE/"data_registry.json", CMD/"contracts/data_registry.json")
STOP_ORDER = (WEB, LOGIC, SSM, MON, SCH, SDH)
ACCOUNTS = ("yorik-web", "yorik-logic", "yorik-ssm", "yorik-monitor", "yorik-sch", "yorik-sdh")
OLD_REGISTRY = "4a5b01d402f288b5763f767300b471080b88211e"
NEW_REGISTRY = "27a239213efc34a146480d99b7c3ba56e7b99344"
OLD_RUNTIME = "7ed193ace6a3860888ca98da0bbbf2e26f7dfce2"
NEW_RUNTIME = "6e484b32c2a5e8b3dc264662e13b5db5f187455f"
COMMAND_REGISTRY = "5a713772fe6a5bb3bc21ec1e0dc57620c7b5029a"
SCH_CLIENT = "3250516ec42658fcf2bbba0452f0eee5a02ba78a"
# Verified installed inventory from the owner's Command Registry 4 cutover.
OLD_BINARIES = {
    CORE/"bin/yorik_sdh": "679879fe8dfc53b433195ecec549e2a0d5701a413b992c7396ff8d86b189a908",
    CORE/"bin/yorik_system_monitor": "6f1f856da6fd66c75aa7bdb5f4331aacf853580f79ce23d1f88e0559806e24a0",
    CORE/"bin/yorik_ssm": "616ecf49b1edb1d93182d2d4ec99324c4c2759f9efae205951ff86a726853626",
    CORE/"bin/yorik_robot_logic": "66c739b96e3bec67ecac2fd8bb1e8f11be16a0ca92a142100425ab15930ec232",
    CMD/"bin/yorik_sch": "11d684e518f465d02eb0e82112b9d6b6a8a7dce9853b32ccae2f94be2fa25b51",
}
DISCRETE = {"system.safety.status", "system.identity.model", "system.memory.total",
            "system.memory.swap.total", "system.storage.total", "network.interfaces",
            "network.profile"}


def specs(build):
    return {
        CORE/"core_runtime.py": (HERE/"core_runtime.py", 0o644),
        CORE/"bin/yorik_sdh": (build/"monitor/sdh/yorik_sdh", 0o755),
        CORE/"bin/yorik_system_monitor": (build/"monitor/yorik_system_monitor", 0o755),
        CORE/"bin/yorik_ssm": (build/"ssm/yorik_ssm", 0o755),
        CORE/"bin/yorik_robot_logic": (build/"logic/robot_logic_probe", 0o755),
        CMD/"web/backend/app": (ROOT/"web/backend/app", None),
        CMD/"web/frontend/dist": (build/"dist", None),
        **{p: (ROOT/"contracts/data_registry.json", 0o644) for p in REGISTRIES},
    }


def policy_transition(old_raw, new_raw):
    check(blob(old_raw) == OLD_REGISTRY and blob(new_raw) == NEW_REGISTRY,
          "Registry differs from accepted revisions")
    old, new = json.loads(old_raw), json.loads(new_raw)
    check(old["registry_revision"] == 7 and new["registry_revision"] == 8,
          "Not a Registry 7 -> 8 migration")
    old["registry_revision"] = 8
    for entry in old["parameters"]:
        if entry["id"] in DISCRETE:
            entry.update(update_policy="ON_CHANGE", update_interval_ms=None)
    check(old == new, "Unexpected Registry policy changes")


def preserved():
    # Compare exact source revisions for retained launchers/client and unit files.
    sources = {
        CORE/"ssm_runtime.py": HERE/"ssm_runtime.py",
        CORE/"logic_runtime.py": HERE/"logic_runtime.py",
        CMD/"runtime.py": ROOT/"deployment/sch/runtime.py",
    }
    sources.update({UNITS/u: ROOT/("deployment/sch" if u == SCH else "deployment/systemd")/u
                    for u in ALL})
    for path, source in sources.items():
        match(path, blob(source.read_bytes()))
    match(CMD/"libraries/sch/client.py", SCH_CLIENT)
    files = {str(p): installed_sha(p, 0o644) for p in (*sources, CMD/"libraries/sch/client.py")}
    # Neither the installed SCH wire format nor any SDH/YCL bindings are exchanged.
    for prefix in (CORE, CMD):
        for name in ("ycl_transport_v1_pb2.py", "sdh_state_v1_pb2.py", "vision_worker_v1_pb2.py"):
            p = prefix/"generated"/name
            files[str(p)] = installed_sha(p, 0o644)
    p = CMD/"generated/sch_command_v1_pb2.py"
    files[str(p)] = installed_sha(p, 0o644)
    sch = CMD/"bin/yorik_sch"
    files[str(sch)] = installed_sha(sch, 0o755)
    check(files[str(sch)] == OLD_BINARIES[sch], "Installed SCH is not accepted Command Registry 4")
    for p in (ENV, ENGINE, JOURNAL/"state.json"):
        root_file(p)
        files[str(p)] = digest(p, 0)
    return files


def baseline(entries):
    check(not any(os.path.lexists(p) for p in (MARK, *PRIOR_MARKS)),
          "Incomplete prior maintenance; inspect before retry")
    for p in REGISTRIES:
        match(p, OLD_REGISTRY)
    match(CORE/"core_runtime.py", OLD_RUNTIME)
    preflight()
    idle_network()
    for unit in ALL:
        p = properties(unit, "FragmentPath", "DropInPaths", "ActiveState", "MainPID", "UnitFileState")
        check(p["FragmentPath"] == str(UNITS/unit) and not p["DropInPaths"] and
              p["ActiveState"] == "active" and int(p["MainPID"]) > 0 and
              p["UnitFileState"] == ("static" if unit == MON else "enabled"),
              "Unexpected service baseline: "+unit)
        folder = UNITS/(unit+".d")
        if os.path.lexists(folder):
            trusted(folder)
            check(not list(folder.iterdir()), "Unexpected drop-in: "+str(folder))
    for p in OLD_BINARIES.keys() & entries.keys():
        check(installed_sha(p, 0o755) == OLD_BINARIES[p], "Unexpected installed binary: "+str(p))
    return {"installed": observe(entries), "preserved": preserved()}


def build_checks(build, entries):
    for folder, source in (("monitor", "system_monitor"), ("ssm", "ssm"),
                           ("logic", "robot_logic")):
        cache = (build/folder/"CMakeCache.txt").read_text()
        check("CMAKE_HOME_DIRECTORY:INTERNAL="+str(ROOT/"core"/source) in cache.splitlines(),
              "Build source differs: "+folder)
    check(blob((ROOT/"contracts/command_registry.json").read_bytes()) == COMMAND_REGISTRY,
          "Command Registry differs from accepted revision 4")
    check(blob(entries[CORE/"core_runtime.py"][0].read_bytes()) == NEW_RUNTIME,
          "Candidate Core runtime differs")
    policy_transition(REGISTRIES[0].read_bytes(), entries[REGISTRIES[0]][0].read_bytes())
    for path, (source, mode) in entries.items():
        if mode == 0o755:
            check(source.is_file() and source.stat().st_size > 0 and source.stat().st_mode & 0o111,
                  "Empty or non-executable candidate: "+str(path))
    dist = entries[CMD/"web/frontend/dist"][0]
    index = (dist/"index.html").read_text()
    for name in ("index-dfMLC0Hq.js", "index-gQKd_cni.css"):
        check(name in index and (dist/"assets"/name).is_file(),
              "Not the accepted Registry 8 production build: "+name)


def copy_candidate(source, target, mode):
    if mode is None:
        tree(source, target)
        check(any(target.iterdir()), "Empty candidate directory")
    else:
        copy(source, target, mode)
        check(target.stat().st_size > 0, "Empty candidate file")


def candidate_inventory(entries):
    # Hash the exact copyable inventory, excluding the existing cache exclusions.
    # No writes to installed paths during inspect.
    with tempfile.TemporaryDirectory(prefix="yorik-registry8-inspect-") as work:
        result = {}
        for i, (path, (source, mode)) in enumerate(entries.items()):
            target = Path(work)/str(i)
            copy_candidate(source, target, mode)
            result[str(path)] = digest(target, 0)
        return result


def inspect(build, entries):
    old = baseline(entries)
    build_checks(build, entries)
    return {**old, "candidate": candidate_inventory(entries)}


def stage_all(entries, expected, stack):
    result = {}
    for dest, (source, mode) in entries.items():
        trusted(dest.parent)
        target = Path(stack.enter_context(tempfile.TemporaryDirectory(
            prefix=".registry8-", dir=dest.parent)))/"release"
        copy_candidate(source, target, mode)
        sync(target)
        check(digest(target, 0) == expected[str(dest)],
              "Staged artifact differs from inspected inventory: "+str(dest))
        result[dest] = target
    a, b = [result[p].read_bytes() for p in REGISTRIES]
    check(a == b, "Staged Registry copies differ")
    policy_transition(REGISTRIES[0].read_bytes(), a)
    return result


def gate_paths():
    return [UNITS/(u+".d")/GATE for u in ALL]


def block_start():
    new_file(MARK, "Registry 8 migration in progress; inspect before recovery\n")
    created = []
    for path in gate_paths():
        if not path.parent.exists():
            path.parent.mkdir(mode=0o755)
            sync_parent(path.parent)
            created.append(path.parent)
        trusted(path.parent)
        new_file(path, "[Unit]\nConditionPathExists=!"+str(MARK)+"\n")
    ctl("daemon-reload")
    for unit, path in zip(ALL, gate_paths()):
        check(properties(unit, "DropInPaths")["DropInPaths"] == str(path),
              "Maintenance fence not loaded: "+unit)
    return created


def unblock_start(created):
    # All nine artifacts must already be verified. No rollback is performed.
    MARK.unlink()
    sync_parent(MARK)
    for path in gate_paths():
        path.unlink()
        sync_parent(path)
    for folder in created:
        folder.rmdir()
        sync_parent(folder)
    ctl("daemon-reload")


def verify_release(entries, expected):
    check(observe(entries) == expected["candidate"], "Installed release digest mismatch")
    check(preserved() == expected["preserved"], "Preserved artifact/network changed")
    for p in REGISTRIES:
        match(p, NEW_REGISTRY)
    idle_network()


def exchange_release(entries, expected, staged):
    check(staged.keys() == entries.keys(), "Incomplete staged artifact set")
    created = block_start()
    print("REGISTRY8_MAINTENANCE_FENCED", flush=True)
    ctl("stop", *STOP_ORDER)
    stopped(STOP_ORDER, ACCOUNTS)
    check(observe(entries) == expected["installed"], "Installed baseline changed after stop")
    check(preserved() == expected["preserved"], "Preserved artifact/network changed")
    for path, candidate in staged.items():
        if entries[path][1] is None:
            exchange(path, candidate)
        else:
            os.replace(candidate, path)
        sync_parent(path)
        check(digest(path, 0) == expected["candidate"][str(path)], "Replacement digest mismatch: "+str(path))
    verify_release(entries, expected)
    for script in ("core_runtime.py", "ssm_runtime.py", "logic_runtime.py"):
        command("/usr/bin/python3", "-I", "-B", str(CORE/script), "check-layout")
    unblock_start(created)
    print("REGISTRY8_RELEASE_EXCHANGED", flush=True)
    ctl("start", SDH, SCH, MON, SSM, LOGIC, WEB)
    for unit in ALL:
        state = properties(unit, "ActiveState", "MainPID", "DropInPaths")
        check(state["ActiveState"] == "active" and int(state["MainPID"]) > 0 and
              not state["DropInPaths"], "Service not ready: "+unit)
    verify_release(entries, expected)
    monitor = json.loads(command("/usr/bin/python3", "-I", "-B", str(CORE/"core_runtime.py"), "inspect"))
    ssm = json.loads(command("/usr/bin/python3", "-I", "-B", str(CORE/"ssm_runtime.py"), "inspect"))
    logic = json.loads(command("/usr/bin/python3", "-I", "-B", str(CORE/"logic_runtime.py"), "inspect"))
    check(monitor["active"] is True and monitor["observed"] is True
          and len(monitor["epochs"]) == 4 and "network.management.profile" in monitor["epochs"]
          and monitor["validity"]["network.profile"] == "VALID"
          and monitor["generation"] == ssm["sdh_generation"], "Operational Monitor profile not ready")
    check(ssm["sch_ack"] is True and ssm["physical_execution_allowed"] is False
          and logic["physical_execution_allowed"] is False and logic["program"] == "IDLE"
          and all(ssm[k] == logic[k] for k in ("sdh_generation", "sch_generation")),
          "Operational restriction or generation mismatch")
    print(json.dumps({"result":"REGISTRY8_OPERATIONAL_READY", "data_registry_revision":8,
                      "command_registry_revision":4, "monitor":monitor, "ssm":ssm, "logic":logic,
                      "hardware_commands":False}), flush=True)


def apply(build, entries, expected):
    os.umask(0o022)
    check(inspect(build, entries) == expected, "Explicit installed/candidate baseline mismatch")
    with ExitStack() as stack:
        staged = stage_all(entries, expected["candidate"], stack)
        with (JOURNAL/"lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            check(baseline(entries) == {k:expected[k] for k in ("installed", "preserved")},
                  "Baseline changed before stop")
            exchange_release(entries, expected, staged)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("inspect").add_argument("build", type=Path)
    release = sub.add_parser("apply")
    release.add_argument("build", type=Path)
    release.add_argument("baseline", type=Path)
    args = parser.parse_args()
    check(os.getresuid() == (0, 0, 0), "Run with sudo")
    os.umask(0o022)
    build = args.build.resolve(strict=True)
    entries = specs(build)
    if args.action == "inspect":
        print(json.dumps(inspect(build, entries), sort_keys=True))
    else:
        apply(build, entries, json.loads(args.baseline.read_text()))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("REGISTRY8_UPDATE_FAILED:", type(error).__name__, str(error), file=sys.stderr)
        if os.path.lexists(MARK):
            print("Maintenance start fence retained; inspect rather than retry.", file=sys.stderr)
        sys.exit(1)
