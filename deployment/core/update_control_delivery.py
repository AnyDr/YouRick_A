"""R02.G.2.D.3: coordinated SCH/Web event delivery release, Registries 8/4.

Retain SDH, Monitor, Network and their existing permissions. Stage and verify
all six artifacts before fencing; incomplete exchange requires manual inspection.
"""
import argparse
from contextlib import ExitStack
import fcntl
import json
import os
from pathlib import Path
import stat
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from update_registry6 import (CORE, CMD, SDH, SCH, MON, SSM, LOGIC, WEB, ALL,
                              UNITS, JOURNAL, sync, sync_parent, new_file,
                              trusted, check, match, digest, exchange, ctl,
                              properties, idle_network, preflight, observe)
from update_command_registry4 import AFFECTED, ACCOUNTS, installed_sha, stopped
from update_registry8 import (copy_candidate, candidate_inventory, NEW_REGISTRY,
                              COMMAND_REGISTRY, REGISTRIES)
from common import blob, command, root_file, ENV, ENGINE, BASE
from runtime import Identities

MARK = UNITS/".yorik-control-delivery-maintenance"
GATE = "90-yorik-control-delivery-maintenance.conf"
PRIOR_MARKS = tuple(UNITS/f".yorik-registry{rev}-maintenance" for rev in (5, 6, 7, 8)) + (
    UNITS/".yorik-command-registry4-maintenance",)
NATIVE = CMD/"bin/yorik_sch"
CLIENT = CMD/"libraries/sch/client.py"
RUNTIME = CMD/"runtime.py"
BINDING = CMD/"generated/sch_command_v1_pb2.py"
APP = CMD/"web/backend/app"
DIST = CMD/"web/frontend/dist"
OLD_NATIVE = "11d684e518f465d02eb0e82112b9d6b6a8a7dce9853b32ccae2f94be2fa25b51"
OLD_BINDING = "0479c932cbe8ee41a516176fe1a560dd038293aa109ec19efc8f1e215e81b9b6"
OLD_SOURCE = {CLIENT:"3250516ec42658fcf2bbba0452f0eee5a02ba78a",
              RUNTIME:"7e272e65260f7532aaad03338d116bbeb163755f"}
NEW_SOURCE = {CLIENT:"ec5fb04f1ebb477d0c5ea1362821a94cc0937a32",
              RUNTIME:"4787f0c9c6635b5501f9454d59657a74706516f4"}
OLD_APP = "05629f94d3fcf9b1a680d27dcd1c751cfa2bc9398299f1c214292a578b3d497b"
NEW_APP = "be58058c3301d2c3b0cc2652da208689c2f460bd9766ef6bd0a1d64a8bef8675"
PROTO = ROOT/"contracts/sch/v1/sch_command_v1.proto"
PROTO_BLOB = "b76f8e95189c26a70463b845625ab7d135cb7226"


def specs(native, web):
    return {NATIVE:(native/"sch/yorik_sch",0o755),
            RUNTIME:(ROOT/"deployment/sch/runtime.py",0o644),
            CLIENT:(ROOT/"libraries/sch/client.py",0o644),
            BINDING:(web/"py/sch_command_v1_pb2.py",0o644),
            APP:(ROOT/"web/backend/app",None), DIST:(web/"dist",None)}


def bundle(path, js):
    index = (path/"index.html").read_text()
    for name in (js, "index-gQKd_cni.css"):
        check(name in index and (path/"assets"/name).is_file(),
              "Unexpected production bundle: "+name)


def build_checks(native, web, entries):
    check(native.name == "yorik-r02g2d1.sLZxLW" and web.name == "yorik-r02g2d2.QmwTPQ",
          "Use the accepted D.1/D.2 build directories")
    cache = (native/"sch/CMakeCache.txt").read_text()
    check("CMAKE_HOME_DIRECTORY:INTERNAL="+str(ROOT/"core/sch") in cache.splitlines(),
          "Build source differs")
    for path, sha in NEW_SOURCE.items():
        check(blob(entries[path][0].read_bytes()) == sha, "Candidate source differs: "+str(path))
    check(blob(PROTO.read_bytes()) == PROTO_BLOB, "Candidate wire contract differs")
    executable = entries[NATIVE][0]
    info = executable.lstat()
    check(stat.S_ISREG(info.st_mode) and info.st_size > 0 and info.st_mode & 0o111,
          "Empty or non-executable SCH candidate")
    bundle(entries[DIST][0], "index-CQOP75WJ.js")
    check((entries[DIST][0]/"assets/test-camera-Bf1HH6Wv.svg").is_file(),
          "Missing accepted production asset")
    # Compare both target builds with a fresh generation; never import a
    # user-owned generated Python module or run the candidate binary as root.
    with tempfile.TemporaryDirectory(prefix="yorik-control-wire-") as work:
        command("/usr/bin/protoc", "-I"+str(PROTO.parent),
                "-I"+str(ROOT/"contracts/ycl/v1"), "--python_out="+work, str(PROTO))
        expected = (Path(work)/BINDING.name).read_bytes()
        check(expected == (native/"py"/BINDING.name).read_bytes() == entries[BINDING][0].read_bytes(),
              "D.1 / D.2 / source generated binding differs")


def preserved():
    sources = {CORE/script: HERE/script for script in
               ("core_runtime.py", "ssm_runtime.py", "logic_runtime.py")}
    sources.update({UNITS/u:ROOT/("deployment/sch" if u == SCH else "deployment/systemd")/u
                    for u in ALL})
    for path, source in sources.items():
        match(path, blob(source.read_bytes()))
    for p in REGISTRIES:
        match(p, NEW_REGISTRY)
    check(blob((ROOT/"contracts/command_registry.json").read_bytes()) == COMMAND_REGISTRY,
          "Command Registry differs from accepted revision 4")
    files = {str(p):installed_sha(p,0o644) for p in (*sources,*REGISTRIES)}
    for binary in ("yorik_sdh","yorik_system_monitor","yorik_ssm","yorik_robot_logic"):
        p = CORE/"bin"/binary
        files[str(p)] = installed_sha(p,0o755)
    for prefix in (CORE,CMD):
        for name in ("ycl_transport_v1_pb2.py","sdh_state_v1_pb2.py","vision_worker_v1_pb2.py"):
            p = prefix/"generated"/name
            files[str(p)] = installed_sha(p,0o644)
        for name in ("ycl/__init__.py","ycl/protocol.py","ycl/transport.py","sdh/client.py"):
            p = prefix/"libraries"/name
            files[str(p)] = installed_sha(p,0o644)
    p = CORE/"libraries/sdh/lifecycle.py"
    files[str(p)] = installed_sha(p,0o644)
    for p in (ENV, ENGINE, JOURNAL/"state.json"):
        root_file(p)
        files[str(p)] = digest(p,0)
    units = {u:properties(u,"ActiveState","MainPID") for u in BASE}
    check(all(v["ActiveState"] == "active" for v in units.values()) and
          all(int(units[u]["MainPID"]) > 0 for u in (SDH,MON)), "Preserved service not active")
    return {"files":files,"units":units}


def operational():
    def inspect_script(path):
        return json.loads(command("/usr/bin/python3","-I","-B",str(path),"inspect"))
    monitor = inspect_script(CORE/"core_runtime.py")
    sch = inspect_script(RUNTIME)
    ssm = inspect_script(CORE/"ssm_runtime.py")
    logic = inspect_script(CORE/"logic_runtime.py")
    check(monitor["active"] is True and monitor["observed"] is True
          and len(monitor["epochs"]) == 4 and "network.management.profile" in monitor["epochs"]
          and monitor["validity"]["network.profile"] == "VALID", "Monitor profile not ready")
    check(sch["active"] is True and sch["instance"] and not sch["fault"]
          and ssm["sch_ack"] is True and ssm["physical_execution_allowed"] is False
          and logic["physical_execution_allowed"] is False and logic["program"] == "IDLE"
          and ssm["sdh_generation"] == logic["sdh_generation"] == monitor["generation"]
          and ssm["sch_generation"] == logic["sch_generation"] == sch["generation"],
          "Operational restriction or generation mismatch")
    # Only stable identities enter the compare-before-stop baseline.
    return {"monitor":{k:monitor[k] for k in ("generation","epochs")},
            "sch":{k:sch[k] for k in ("generation","instance")},
            **{name:{k:state[k] for k in ("instance","epoch","sdh_generation","sch_generation")}
               for name,state in (("ssm",ssm),("logic",logic))}}


def baseline(entries):
    check(not any(os.path.lexists(p) for p in (MARK,*PRIOR_MARKS)),
          "Incomplete prior maintenance; inspect before retry")
    preflight()
    idle_network()
    for unit in ALL:
        p = properties(unit,"FragmentPath","DropInPaths","ActiveState","MainPID","UnitFileState")
        check(p["FragmentPath"] == str(UNITS/unit) and not p["DropInPaths"] and
              p["ActiveState"] == "active" and int(p["MainPID"]) > 0 and
              p["UnitFileState"] == ("static" if unit == MON else "enabled"),
              "Unexpected service baseline: "+unit)
        folder = UNITS/(unit+".d")
        if os.path.lexists(folder):
            trusted(folder)
            check(not list(folder.iterdir()), "Unexpected drop-in: "+str(folder))
    for p, sha in OLD_SOURCE.items():
        match(p,sha)
    check(installed_sha(NATIVE,0o755) == OLD_NATIVE, "Unexpected installed SCH binary")
    check(installed_sha(BINDING,0o644) == OLD_BINDING, "Unexpected installed SCH binding")
    current = observe(entries)
    check(current[str(APP)] == OLD_APP, "Unexpected installed Web application")
    bundle(DIST,"index-dfMLC0Hq.js")
    return {"installed":current,"preserved":preserved(),"identities":operational()}


def inspect(native, web, entries):
    old = baseline(entries)
    build_checks(native,web,entries)
    candidate = candidate_inventory(entries)
    check(candidate[str(APP)] == NEW_APP, "Candidate Web application differs from accepted source")
    check(all(candidate[p] != old["installed"][p] for p in candidate),
          "Expected all six replacements")
    return {**old,"candidate":candidate}


def stage_all(entries, expected, stack):
    result = {}
    for dest,(source,mode) in entries.items():
        trusted(dest.parent)
        target = Path(stack.enter_context(tempfile.TemporaryDirectory(
            prefix=".control-delivery-",dir=dest.parent)))/"release"
        copy_candidate(source,target,mode)
        sync(target)
        check(digest(target,0) == expected[str(dest)],
              "Staged artifact differs from inspected inventory: "+str(dest))
        result[dest] = target
    return result


def gate_paths():
    return [UNITS/(u+".d")/GATE for u in AFFECTED]


def block_start():
    new_file(MARK,"Control delivery maintenance in progress; inspect before recovery\n")
    created = []
    for path in gate_paths():
        if not path.parent.exists():
            path.parent.mkdir(mode=0o755)
            sync_parent(path.parent)
            created.append(path.parent)
        trusted(path.parent)
        new_file(path,"[Unit]\nConditionPathExists=!"+str(MARK)+"\n")
    ctl("daemon-reload")
    for unit,path in zip(AFFECTED,gate_paths()):
        check(properties(unit,"DropInPaths")["DropInPaths"] == str(path),
              "Maintenance fence not loaded: "+unit)
    return created


def unblock_start(created):
    MARK.unlink()
    sync_parent(MARK)
    for path in gate_paths():
        path.unlink()
        sync_parent(path)
    for folder in created:
        folder.rmdir()
        sync_parent(folder)
    ctl("daemon-reload")


def verify_release(entries,expected):
    check(observe(entries) == expected["candidate"], "Installed release digest mismatch")
    check(preserved() == expected["preserved"], "Preserved artifact/service/network changed")
    idle_network()


def fresh(before,after):
    check(before["monitor"] == after["monitor"], "SDH/Monitor generation changed")
    for name,keys in (("sch",("generation","instance")),("ssm",("instance","epoch")),
                      ("logic",("instance","epoch"))):
        check(all(after[name][k] and before[name][k] != after[name][k] for k in keys),
              "Missing fresh generation/grant: "+name)


def notice_socket():
    path = Path("/run/yorik-sch/web/ownership.sock")
    info = path.lstat()
    ids = Identities.load()
    check(stat.S_ISSOCK(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o660 and
          (info.st_uid,info.st_gid) == (ids.sch_uid,ids.web_gid),
          "Ownership notice socket capability differs")


def exchange_release(entries,expected,staged):
    check(staged.keys() == entries.keys(),"Incomplete staged artifact set")
    created = block_start()
    print("CONTROL_DELIVERY_MAINTENANCE_FENCED",flush=True)
    ctl("stop",*AFFECTED[:-1])
    stopped(AFFECTED[:-1],ACCOUNTS[:-1])
    ctl("stop",SCH)
    stopped(AFFECTED,ACCOUNTS)
    check(observe(entries) == expected["installed"],"Installed baseline changed after stop")
    check(preserved() == expected["preserved"],"Preserved artifact/service/network changed")
    for path,candidate in staged.items():
        if entries[path][1] is None:
            exchange(path,candidate)
        else:
            os.replace(candidate,path)
        sync_parent(path)
        check(digest(path,0) == expected["candidate"][str(path)],"Replacement digest mismatch: "+str(path))
    verify_release(entries,expected)
    for script in ("ssm_runtime.py","logic_runtime.py"):
        command("/usr/bin/python3","-I","-B",str(CORE/script),"check-layout")
    unblock_start(created)
    print("CONTROL_DELIVERY_RELEASE_EXCHANGED",flush=True)
    ctl("start",SCH,SSM,LOGIC,WEB)
    for unit in ALL:
        state = properties(unit,"ActiveState","MainPID","DropInPaths")
        check(state["ActiveState"] == "active" and int(state["MainPID"]) > 0 and
              not state["DropInPaths"],"Service not ready: "+unit)
    verify_release(entries,expected)
    after = operational()
    fresh(expected["identities"],after)
    notice_socket()
    print(json.dumps({"result":"CONTROL_DELIVERY_OPERATIONAL_READY","data_registry_revision":8,
                      "command_registry_revision":4,"preserved_units":expected["preserved"]["units"],
                      "identities":after,"hardware_commands":False}),flush=True)


def apply(native,web,entries,expected):
    os.umask(0o022)
    check(inspect(native,web,entries) == expected,"Explicit installed/candidate baseline mismatch")
    with ExitStack() as stack:
        staged = stage_all(entries,expected["candidate"],stack)
        with (JOURNAL/"lock").open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
            check(baseline(entries) == {k:expected[k] for k in ("installed","preserved","identities")},
                  "Baseline changed before stop")
            exchange_release(entries,expected,staged)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("inspect","apply"))
    parser.add_argument("native",type=Path)
    parser.add_argument("web",type=Path)
    parser.add_argument("baseline",type=Path,nargs="?")
    args = parser.parse_args()
    check(os.getresuid() == (0,0,0),"Run with sudo")
    check((args.action == "apply") == (args.baseline is not None),"Apply requires inspected baseline")
    os.umask(0o022)
    native,web = args.native.resolve(strict=True),args.web.resolve(strict=True)
    entries = specs(native,web)
    if args.action == "inspect":
        print(json.dumps(inspect(native,web,entries),sort_keys=True))
    else:
        apply(native,web,entries,json.loads(args.baseline.read_text()))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("CONTROL_DELIVERY_UPDATE_FAILED:",type(error).__name__,str(error),file=sys.stderr)
        if os.path.lexists(MARK):
            print("Maintenance start fence retained; inspect rather than retry.",file=sys.stderr)
        sys.exit(1)
