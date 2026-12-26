"""Coordinated Registry 6 -> 7 policy cutover. No identity, dependency or unit replacement."""
import argparse
from contextlib import ExitStack
import fcntl
import json
import os
from pathlib import Path
import pwd
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from update_registry6 import (CORE, CMD, SDH, SCH, MON, SSM, LOGIC, WEB, ALL,
                              UNITS, JOURNAL, sync, sync_parent, new_file, observe,
                              trusted, check, match, tree, copy, digest, exchange,
                              ctl, properties, idle_network, preflight)
from common import command
from runtime import no_process

MARK = UNITS / ".yorik-registry7-maintenance"
GATE = "90-yorik-registry7-maintenance.conf"
REGISTRIES = (CORE/"data_registry.json", CMD/"contracts/data_registry.json")


def specs(monitor, ssm, logic, dist):
    entries = {
        CORE/"core_runtime.py": (HERE/"core_runtime.py", 0o644),
        CORE/"bin/yorik_sdh": (monitor/"sdh/yorik_sdh", 0o755),
        CORE/"bin/yorik_system_monitor": (monitor/"yorik_system_monitor", 0o755),
        CORE/"bin/yorik_ssm": (ssm/"yorik_ssm", 0o755),
        CORE/"bin/yorik_robot_logic": (logic/"robot_logic_probe", 0o755),
        CMD/"web/backend/app": (ROOT/"web/backend/app", None),
        CMD/"web/frontend/dist": (dist, None),
    }
    for path in REGISTRIES:
        entries[path] = (ROOT/"contracts/data_registry.json", 0o644)
    return entries


def baseline(entries):
    check(not os.path.lexists(MARK) and not os.path.lexists(UNITS/".yorik-registry6-maintenance"),
          "Incomplete prior maintenance; inspect before retry")
    for path in REGISTRIES:
        match(path, "a512e0187cbe3050c2697d2af2ff44925f773e89")
    match(CORE/"core_runtime.py", "6c09f43bc42b7595dabb35bcf66f31da7026b11d")
    preflight()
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
    actual = observe(entries)
    check(all(value is not None for value in actual.values()), "Missing installed entry")
    return actual


def stage_all(entries, stack):
    result = {}
    for dest, (source, mode) in entries.items():
        trusted(dest.parent)
        candidate = Path(stack.enter_context(tempfile.TemporaryDirectory(
            prefix=".registry7-", dir=dest.parent)))/"release"
        if mode is None:
            tree(source, candidate)
            check(any(candidate.iterdir()), "Empty directory")
        else:
            copy(source, candidate, mode)
            check(candidate.stat().st_size > 0, "Empty file")
        sync(candidate)
        result[dest] = (candidate, digest(candidate, 0))
    a, b = [result[p][0].read_bytes() for p in REGISTRIES]
    check(a == b, "Registry mismatch")
    old, new = json.loads(REGISTRIES[0].read_bytes()), json.loads(a)
    check(old["registry_revision"] == 6 and new["registry_revision"] == 7,
          "Not a 6 -> 7 migration")
    old["registry_revision"] = 7
    program = next(e for e in old["parameters"] if e["id"] == "robot.program.status")
    program.update(update_policy="ON_CHANGE", update_interval_ms=None)
    check(old == new, "Unexpected registry policy changes")
    check((result[CMD/"web/frontend/dist"][0]/"index.html").is_file(), "Production build required")
    return result


def gate_paths():
    return [UNITS/(unit+".d")/GATE for unit in ALL]


def block_start():
    new_file(MARK, "Registry 7 migration in progress; inspect before recovery\n")
    for path in gate_paths():
        if not path.parent.exists():
            path.parent.mkdir(mode=0o755)
            sync_parent(path.parent)
        trusted(path.parent)
        new_file(path, "[Unit]\nConditionPathExists=!"+str(MARK)+"\n")
    ctl("daemon-reload")
    for unit, path in zip(ALL, gate_paths()):
        check(str(path) in properties(unit, "DropInPaths")["DropInPaths"],
              "Maintenance fence not loaded: "+unit)


def unblock_start():
    # Keep every condition effective until all replacement files are verified.
    MARK.unlink()
    sync_parent(MARK)
    for path in gate_paths():
        path.unlink()
        sync_parent(path)
        path.parent.rmdir()
        sync_parent(path.parent)
    ctl("daemon-reload")


def apply(entries, expected):
    check(baseline(entries) == expected, "Explicit installed baseline mismatch")
    os.umask(0o022)
    with ExitStack() as stack:
        staged = stage_all(entries, stack)
        with (JOURNAL/"lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            idle_network()
            check(baseline(entries) == expected, "Baseline changed before stop")
            block_start()
            print("REGISTRY7_MAINTENANCE_FENCED", flush=True)
            ctl("stop", WEB, LOGIC, SSM, MON, SCH, SDH)
            for unit in ALL:
                check(properties(unit, "ActiveState", "MainPID") == {"ActiveState":"inactive","MainPID":"0"},
                      "Not stopped: "+unit)
            for name in ("yorik-web","yorik-logic","yorik-ssm","yorik-monitor","yorik-sch","yorik-sdh"):
                no_process(pwd.getpwnam(name).pw_uid)
            check(observe(entries) == expected, "Baseline changed after stop")
            for path, (candidate, expected_digest) in staged.items():
                if candidate.is_dir():
                    exchange(path, candidate)
                else:
                    os.replace(candidate, path)
                sync_parent(path)
                check(digest(path, 0) == expected_digest, "Installed release mismatch: "+str(path))
            for script in ("ssm_runtime.py","logic_runtime.py"):
                command("/usr/bin/python3","-I","-B",str(CORE/script),"check-layout")
            unblock_start()
            print("REGISTRY7_RELEASE_EXCHANGED", flush=True)
        ctl("start", SDH, SCH, MON, SSM, LOGIC, WEB)
        for unit in ALL:
            check(ctl("is-active", unit) == "active", "Service not ready: "+unit)
        logic = json.loads(command("/usr/bin/python3","-I","-B",str(CORE/"logic_runtime.py"),"inspect"))
        print(json.dumps({"result":"REGISTRY7_OPERATIONAL_READY","registry_revision":7,
                          "logic":logic,"hardware_commands":False}), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("inspect")
    release = sub.add_parser("apply")
    for name in ("baseline","monitor","ssm","logic","dist"):
        release.add_argument(name, type=Path)
    args = parser.parse_args()
    check(os.getresuid() == (0,0,0), "Run with sudo")
    if args.action == "inspect":
        print(json.dumps(baseline(specs(*(Path("/") for _ in range(4)))), sort_keys=True))
    else:
        entries = specs(*(getattr(args, name).resolve(strict=True)
                          for name in ("monitor","ssm","logic","dist")))
        apply(entries, json.loads(args.baseline.read_text()))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("REGISTRY7_UPDATE_FAILED:", type(error).__name__, str(error), file=sys.stderr)
        if os.path.lexists(MARK):
            print("Maintenance start fence retained; inspect rather than retry.", file=sys.stderr)
        sys.exit(1)
