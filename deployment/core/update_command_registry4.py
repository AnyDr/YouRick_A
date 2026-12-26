"""One coordinated Command Registry 3 -> 4 cutover; keep Data Registry 7.

Stage only the three compatible artifacts while the old services run.
Persistent temporary start conditions prevent mixed-version startup.
Failure after fencing is inspected manually; no automatic rollback.
"""
import argparse
from contextlib import ExitStack
import fcntl
import hashlib
import json
import os
from pathlib import Path
import pwd
import stat
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from update_registry6 import (CORE, CMD, SDH, SCH, MON, SSM, LOGIC, WEB, ALL,
                              UNITS, JOURNAL, sync, sync_parent, new_file,
                              trusted, check, match, copy, ctl, properties,
                              idle_network, preflight)
from common import blob, root_file, command
from runtime import no_process

AFFECTED = (WEB, LOGIC, SSM, SCH)
ACCOUNTS = ("yorik-web", "yorik-logic", "yorik-ssm", "yorik-sch")
MARK = UNITS / ".yorik-command-registry4-maintenance"
GATE = "90-yorik-command-registry4-maintenance.conf"
PRIOR_MARKS = tuple(UNITS/f".yorik-registry{rev}-maintenance" for rev in (5, 6, 7))
REGISTRIES = (CORE/"data_registry.json", CMD/"contracts/data_registry.json")
CLIENT = CMD/"libraries/sch/client.py"
GENERATED = CMD/"generated/sch_command_v1_pb2.py"
# Exact G0 installed binary inventory supplied by the owner at 57401b7.
OLD_BINARIES = {
    CMD/"bin/yorik_sch": "d20ba6a558f5baf0235930faeacf20649b730d0be4f46a7d42ae866974729133",
    CORE/"bin/yorik_robot_logic": "602b95d76857e35ef8647c7da94992cccd2522ef4b58e705b4e68c869723198a",
    CORE/"bin/yorik_sdh": "679879fe8dfc53b433195ecec549e2a0d5701a413b992c7396ff8d86b189a908",
    CORE/"bin/yorik_system_monitor": "6f1f856da6fd66c75aa7bdb5f4331aacf853580f79ce23d1f88e0559806e24a0",
    CORE/"bin/yorik_ssm": "616ecf49b1edb1d93182d2d4ec99324c4c2759f9efae205951ff86a726853626",
}
OLD_CLIENT = "c7ed829fc47fe386a114362a580d720523b7539e"
NEW_CLIENT = "3250516ec42658fcf2bbba0452f0eee5a02ba78a"
COMMAND_REGISTRY = "5a713772fe6a5bb3bc21ec1e0dc57620c7b5029a"
DATA_REGISTRY = "4a5b01d402f288b5763f767300b471080b88211e"


def specs(build):
    # No arbitrary privileged target or replacement of generated bindings.
    return {
        CMD/"bin/yorik_sch": (build/"sch/yorik_sch", 0o755),
        CORE/"bin/yorik_robot_logic": (build/"robot_logic/robot_logic_probe", 0o755),
        CLIENT: (ROOT/"libraries/sch/client.py", 0o644),
    }


def sha(path):
    check(stat.S_ISREG(path.lstat().st_mode), "Not a regular artifact: "+str(path))
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def installed_sha(path, mode):
    root_file(path)
    check(stat.S_IMODE(path.stat().st_mode) == mode, "Unexpected file mode: "+str(path))
    return sha(path)


def observe(entries):
    return {str(path): installed_sha(path, mode) for path, (_, mode) in entries.items()}


def candidate(build, entries):
    for name in ("sch", "robot_logic"):
        cache = (build/name/"CMakeCache.txt").read_text()
        expected = "CMAKE_HOME_DIRECTORY:INTERNAL="+str(ROOT/"core"/name)
        check(expected in cache.splitlines(), "Build source differs: "+name)
    check(blob((ROOT/"contracts/command_registry.json").read_bytes()) == COMMAND_REGISTRY,
          "Command Registry differs from accepted revision 4")
    check(blob(entries[CLIENT][0].read_bytes()) == NEW_CLIENT, "Candidate SCH client differs")
    root_file(GENERATED)
    # This release changes semantics only, not the protobuf field layout.
    # Require identical generated binding; if not, stop and inspect.
    generated = build/"py/sch_command_v1_pb2.py"
    check(sha(generated) == sha(GENERATED), "Generated SCH binding differs; inspect compatibility")
    result = {}
    for path, (source, mode) in entries.items():
        result[str(path)] = sha(source)
        check(source.stat().st_size > 0 and
              (mode != 0o755 or source.stat().st_mode & 0o111),
              "Empty or non-executable candidate: "+str(source))
    return result


def preserved(entries):
    paths = {p: 0o755 for p in OLD_BINARIES if p not in entries}
    paths.update({p: 0o644 for p in (*REGISTRIES, GENERATED)})
    files = {str(p): installed_sha(p, mode) for p, mode in paths.items()}
    for p in REGISTRIES:
        match(p, DATA_REGISTRY)
    for p in OLD_BINARIES.keys() - entries.keys():
        check(files[str(p)] == OLD_BINARIES[p], "Unexpected preserved binary: "+str(p))
    pids = {}
    for unit in (SDH, MON):
        state = properties(unit, "ActiveState", "MainPID")
        check(state["ActiveState"] == "active" and int(state["MainPID"]) > 0,
              "Preserved service not active: "+unit)
        pids[unit] = state["MainPID"]
    root_file(JOURNAL/"state.json")
    return {"files": files, "pids": pids, "network_journal": sha(JOURNAL/"state.json")}


def baseline(build, entries):
    check(not any(os.path.lexists(p) for p in (MARK, *PRIOR_MARKS)),
          "Incomplete prior maintenance; inspect before retry")
    preflight()
    idle_network()
    for unit in ALL:
        p = properties(unit, "FragmentPath", "DropInPaths", "ActiveState", "MainPID", "UnitFileState")
        check(p["FragmentPath"] == str(UNITS/unit) and not p["DropInPaths"] and
              p["ActiveState"] == "active" and int(p["MainPID"]) > 0 and
              p["UnitFileState"] == ("static" if unit == MON else "enabled"),
              "Unexpected service baseline: "+unit)
        source = ROOT/("deployment/sch" if unit == SCH else "deployment/systemd")/unit
        match(UNITS/unit, blob(source.read_bytes()))
        folder = UNITS/(unit+".d")
        if os.path.lexists(folder):
            trusted(folder)
            check(not list(folder.iterdir()), "Unexpected drop-in: "+str(folder))
    current = observe(entries)
    for path in entries.keys() - {CLIENT}:
        check(current[str(path)] == OLD_BINARIES[path], "Unexpected G0 executable: "+str(path))
    match(CLIENT, OLD_CLIENT)
    planned = candidate(build, entries)
    check(all(planned[p] != current[p] for p in current), "Expected all three replacements")
    return {"installed": current, "candidate": planned, "preserved": preserved(entries)}


def stage_all(entries, expected, stack):
    staged = {}
    for dest, (source, mode) in entries.items():
        trusted(dest.parent)
        file = Path(stack.enter_context(tempfile.TemporaryDirectory(
            prefix=".command-registry4-", dir=dest.parent)))/"release"
        copy(source, file, mode)
        sync(file)
        check(installed_sha(file, mode) == expected[str(dest)],
              "Staged artifact differs from accepted inventory: "+str(dest))
        staged[dest] = file
    return staged


def gate_paths():
    return [UNITS/(unit+".d")/GATE for unit in AFFECTED]


def block_start():
    new_file(MARK, "Command Registry 4 maintenance in progress; inspect before recovery\n")
    created = []
    for path in gate_paths():
        if not path.parent.exists():
            path.parent.mkdir(mode=0o755)
            sync_parent(path.parent)
            created.append(path.parent)
        trusted(path.parent)
        new_file(path, "[Unit]\nConditionPathExists=!"+str(MARK)+"\n")
    ctl("daemon-reload")
    for unit, path in zip(AFFECTED, gate_paths()):
        check(properties(unit, "DropInPaths")["DropInPaths"] == str(path),
              "Maintenance fence not loaded: "+unit)
    return created


def unblock_start(created):
    # Only after all three replacement files and preserved owners are verified.
    MARK.unlink()
    sync_parent(MARK)
    for path in gate_paths():
        path.unlink()
        sync_parent(path)
    for folder in created:
        folder.rmdir()
        sync_parent(folder)
    ctl("daemon-reload")


def stopped(units, accounts):
    for unit in units:
        check(properties(unit, "ActiveState", "MainPID") == {"ActiveState": "inactive", "MainPID": "0"},
              "Not stopped: "+unit)
    for name in accounts:
        no_process(pwd.getpwnam(name).pw_uid)


def verify_release(entries, expected):
    check(observe(entries) == expected["candidate"], "Installed release digest mismatch")
    check(preserved(entries) == expected["preserved"], "Preserved owners/network changed")
    idle_network()


def exchange_release(entries, expected, staged):
    # No partial staged set is eligible to reach the maintenance fence.
    check(staged.keys() == entries.keys(), "Incomplete staged artifact set")
    # Retire dependents while their hubs still exist; leave SDH/Monitor running.
    created = block_start()
    print("COMMAND_REGISTRY4_MAINTENANCE_FENCED", flush=True)
    ctl("stop", *AFFECTED[:-1])
    stopped(AFFECTED[:-1], ACCOUNTS[:-1])
    ctl("stop", SCH)
    stopped(AFFECTED, ACCOUNTS)
    check(observe(entries) == expected["installed"], "Installed files changed after stop")
    check(preserved(entries) == expected["preserved"], "Preserved owners/network changed")
    for dest, file in staged.items():
        os.replace(file, dest)
        sync_parent(dest)
        check(installed_sha(dest, entries[dest][1]) == expected["candidate"][str(dest)],
              "Replacement digest mismatch: "+str(dest))
    verify_release(entries, expected)
    for script in ("ssm_runtime.py", "logic_runtime.py"):
        command("/usr/bin/python3", "-I", "-B", str(CORE/script), "check-layout")
    unblock_start(created)
    print("COMMAND_REGISTRY4_RELEASE_EXCHANGED", flush=True)
    ctl("start", SCH, SSM, LOGIC, WEB)
    for unit in ALL:
        state = properties(unit, "ActiveState", "MainPID", "DropInPaths")
        check(state["ActiveState"] == "active" and int(state["MainPID"]) > 0 and
              not state["DropInPaths"], "Service not ready: "+unit)
    verify_release(entries, expected)
    logic = json.loads(command("/usr/bin/python3", "-I", "-B", str(CORE/"logic_runtime.py"), "inspect"))
    print(json.dumps({"result": "COMMAND_REGISTRY4_OPERATIONAL_READY",
                      "command_registry_revision": 4, "data_registry_revision": 7,
                      "preserved_pids": expected["preserved"]["pids"],
                      "logic": logic, "hardware_commands": False}), flush=True)


def apply(build, entries, expected):
    check(baseline(build, entries) == expected, "Explicit installed/candidate baseline mismatch")
    os.umask(0o022)
    with ExitStack() as stack:
        staged = stage_all(entries, expected["candidate"], stack)
        with (JOURNAL/"lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            check(baseline(build, entries) == expected, "Baseline changed before stop")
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
    build = args.build.resolve(strict=True)
    entries = specs(build)
    if args.action == "inspect":
        print(json.dumps(baseline(build, entries), sort_keys=True))
    else:
        apply(build, entries, json.loads(args.baseline.read_text()))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("COMMAND_REGISTRY4_UPDATE_FAILED:", type(error).__name__, str(error), file=sys.stderr)
        if os.path.lexists(MARK):
            print("Maintenance start fence retained; inspect rather than retry.", file=sys.stderr)
        sys.exit(1)
