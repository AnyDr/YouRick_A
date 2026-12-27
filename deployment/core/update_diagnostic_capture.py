"""Coordinated R03.C cutover; existing Registry 9 / Command Registry 4.

No new service, network change, archive migration or automatic rollback.
Only the approved existing camera/Storage capabilities are extended.
"""
import argparse
from contextlib import ExitStack
import fcntl
import grp
import json
import os
from pathlib import Path
import sys
import tempfile

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path.insert(0,str(HERE))
from update_registry6 import (CORE,CMD,SDH,SCH,MON,SSM,LOGIC,WEB,ALL,UNITS,JOURNAL,
    sync,sync_parent,new_file,trusted,check,match,copy,digest,ctl,properties,idle_network,preflight)
from update_command_registry4 import installed_sha,stopped
from update_registry9 import (STORAGE,VISION,PRIOR_MARKS,SCH_DIGEST,SCH_BINDING,
    peripheral_state,wait_state,storage_ready,camera_ready)
from update_control_delivery import operational
from peripheral_runtime import CONFIG
from common import blob,command,root_file,ENV,ENGINE,BASE,CREDENTIALS

MARK=UNITS/".yorik-diagnostic-capture-maintenance"
GATE="90-yorik-diagnostic-capture-maintenance.conf"
PRIOR=(*PRIOR_MARKS,UNITS/".yorik-registry9-maintenance")
AFFECTED=(WEB,VISION,LOGIC,SSM,STORAGE,SCH)
ACCOUNTS=("yorik-web","yorik-vision","yorik-logic","yorik-ssm","yorik-storage","yorik-sch")
# Source hashes from accepted dc5d2a1; CMD Vision authority was installed
# by c5e8a9f with the same blob. No guessed source or learned baseline.
OLD={
    "deployment/core/peripheral_runtime.py": "53c92603d359c6eca1655c98b3da2f629e40cf83",
    "deployment/core/yorik-core.sysusers": "3a9265243c21636e4335cc6fc91556b8bfddcc18",
    "deployment/core/yorik-core.tmpfiles": "363782e38aac0c2228bf71c5ac1aa36979958c3f",
    "deployment/sch/runtime.py": "4787f0c9c6635b5501f9454d59657a74706516f4",
    "deployment/sch/yorik-sch.service": "28503f9ae14b90237078548801b6001da45f0a23",
    "deployment/sch/yorik-sch.sysusers": "655d69049bbf5d33cb438856795670dc0ecf31ea",
    "deployment/sch/yorik-sch.tmpfiles": "a241a109d29ce127e5d1f9cc6bb147a716e34734",
    "deployment/systemd/yorik-storage.service": "e10e9e0da3221d9e937723fc558b6c1a2adcf135",
    "deployment/systemd/yorik-vision.service": "aa27d6a5af96fe2a9d0a164aba0d1032514da92e",
    "libraries/sch/client.py": "ec5fb04f1ebb477d0c5ea1362821a94cc0937a32",
    "storage/client.py": "800e16cb3d4cd9cf70a9452c4a25219a112b733a",
    "storage/runtime.py": "21d103c76146fed17b92169aa564fcfe84f2cfd4",
    "storage/service.py": "0e80094f3f0123641376e1d2becc6be01d2523eb",
    "vision/capture_authority.py": "f5a0952cc77add3b74fc589cf0aba8226545e77b",
    "vision/capture_contract.py": "445fb9140982681541adaa13b2b2a40eb8bd75f8",
    "vision/capture_profiles.py": "91a28c98011187e7630fba4d5af05dd9b880e0bb",
    "vision/manager.py": "463ecb5d44fa9a8957988819cce00e7521284d22",
    "vision/worker.py": "17f49ae923bb5f8bdc8fff1dc8980747fd1e10b7",
    "web/backend/app/main.py": "468e953b2c04371e409e9bf218e854467002935a",
    "web/backend/app/sessions/control.py": "93483feda35f6ff6526014f2a901ae569ebf210a",
    "web/backend/app/sessions/native_ownership.py": "3d3889d79ea81cb5339857a2e609558e13fd4336",
    "contracts/data_registry.json": "ef85166a43bb441ad140036ba7a6edf4b0b170ab",
    "contracts/command_registry.json": "5a713772fe6a5bb3bc21ec1e0dc57620c7b5029a"
}
REGISTRY=(CORE/"data_registry.json",CMD/"contracts/data_registry.json")
PROTO=ROOT/"contracts/sch/v1/sch_command_v1.proto"
BINDING=CMD/"generated/sch_command_v1_pb2.py"
NATIVE={CMD/"bin/yorik_sch":"sch/yorik_sch",CORE/"bin/yorik_ssm":"ssm/yorik_ssm",
        CORE/"bin/yorik_robot_logic":"logic/robot_logic_probe"}


def source_paths():
    result={
        CORE/"peripheral_runtime.py":"deployment/core/peripheral_runtime.py",
        CMD/"runtime.py":"deployment/sch/runtime.py",
        CMD/"libraries/sch/client.py":"libraries/sch/client.py",
        CMD/"vision/capture_authority.py":"vision/capture_authority.py",
        UNITS/SCH:"deployment/sch/yorik-sch.service",
        UNITS/STORAGE:"deployment/systemd/yorik-storage.service",
        UNITS/VISION:"deployment/systemd/yorik-vision.service",
        Path("/etc/sysusers.d/yorik-core.conf"):"deployment/core/yorik-core.sysusers",
        Path("/etc/tmpfiles.d/yorik-core.conf"):"deployment/core/yorik-core.tmpfiles",
        Path("/etc/sysusers.d/yorik-sch.conf"):"deployment/sch/yorik-sch.sysusers",
        Path("/etc/tmpfiles.d/yorik-sch.conf"):"deployment/sch/yorik-sch.tmpfiles",
    }
    for name in ("storage/client.py","storage/runtime.py","storage/service.py",
                 "vision/capture_authority.py","vision/capture_contract.py","vision/capture_profiles.py",
                 "vision/manager.py","vision/worker.py","vision/sch_capture.py"):
        result[CORE/name]=name
    for name in ("main.py","sessions/control.py","sessions/native_ownership.py"):
        path="web/backend/app/"+name
        result[CMD/path]=path
    return result


def entries(build):
    return {**{p:(ROOT/name,0o644) for p,name in source_paths().items()},
            **{p:(build/name,0o755) for p,name in NATIVE.items()},
            BINDING:(build/"py"/BINDING.name,0o644)}


def observe(inventory, *, baseline=False):
    out={}
    for path,(_,mode) in inventory.items():
        trusted(path.parent)
        if baseline and path==CORE/"vision/sch_capture.py":
            check(not os.path.lexists(path),"Unexpected installed capture adapter")
            out[str(path)]=None
        else:
            out[str(path)]=installed_sha(path,mode)
    return out


def preserved():
    paths=(*REGISTRY,CORE/"bin/yorik_sdh",CORE/"bin/yorik_system_monitor",
           CORE/"core_runtime.py",CORE/"ssm_runtime.py",CORE/"logic_runtime.py",
           CORE/"generated/storage_service_v1_pb2.py",CMD/"web/frontend/dist",
           ENV,ENGINE,JOURNAL/"state.json",CREDENTIALS,
           CONFIG/"storage.json",CONFIG/"vision.json")
    files={str(p):digest(p,0) for p in paths}
    for path in REGISTRY:
        match(path,OLD["contracts/data_registry.json"])
    units={u:properties(u,"ActiveState","MainPID") for u in BASE}
    check(all(v["ActiveState"]=="active" and int(v["MainPID"])>0 for u,v in units.items()
              if u in (SDH,MON)) and all(v["ActiveState"]=="active" for v in units.values()),
          "Preserved service not active")
    return {"files":files,"units":units}


def baseline(inventory):
    check(not any(os.path.lexists(p) for p in (MARK,*PRIOR)),"Incomplete maintenance")
    preflight()
    idle_network()
    for name in ("yorik-storage-write","yorik-sch-vision"):
        try: grp.getgrnam(name)
        except KeyError: pass
        else: raise RuntimeError("Unexpected pre-existing group: "+name)
    for unit in (*ALL,STORAGE,VISION):
        p=properties(unit,"FragmentPath","DropInPaths","ActiveState","MainPID","UnitFileState")
        check(p["FragmentPath"]==str(UNITS/unit) and not p["DropInPaths"] and
              p["ActiveState"]=="active" and int(p["MainPID"])>0 and
              p["UnitFileState"]==("static" if unit==MON else "enabled"),"Unexpected unit: "+unit)
        folder=UNITS/(unit+".d")
        if os.path.lexists(folder):
            trusted(folder)
            check(not list(folder.iterdir()),"Unexpected drop-in: "+str(folder))
    for path,name in source_paths().items():
        if name in OLD:
            match(path,OLD[name])
    check(digest(CMD/"bin/yorik_sch",0)==SCH_DIGEST and digest(BINDING,0)==SCH_BINDING,
          "Accepted prior SCH native/binding differs")
    state=peripheral_state()
    check(storage_ready(state) and camera_ready(state),"Accepted diagnostic peripheral evidence absent")
    return {"installed":observe(inventory,baseline=True),"preserved":preserved(),
            "identities":operational(),"peripheral_generation":state["generation"]}


def build_checks(build):
    for sub,folder in (("sch","sch"),("ssm","ssm"),("logic","robot_logic")):
        check("CMAKE_HOME_DIRECTORY:INTERNAL="+str(ROOT/"core"/folder) in
              (build/sub/"CMakeCache.txt").read_text().splitlines(),"Build source differs: "+sub)
    for name in ("data_registry","command_registry"):
        path="contracts/"+name+".json"
        check(blob((ROOT/path).read_bytes())==OLD[path],"Registry changed")
    with tempfile.TemporaryDirectory(prefix="yorik-capture-wire-") as work:
        command("/usr/bin/protoc","-I"+str(PROTO.parent),"-I"+str(ROOT/"contracts/ycl/v1"),
                "--python_out="+work,str(PROTO))
        check((Path(work)/BINDING.name).read_bytes()==(build/"py"/BINDING.name).read_bytes(),
              "Candidate SCH binding differs")


def stage(inventory,stack):
    out={}
    for dest,(source,mode) in inventory.items():
        trusted(dest.parent)
        if mode==0o755:
            check(source.stat().st_size>0 and source.stat().st_mode&0o111,"Invalid executable")
        candidate=Path(stack.enter_context(tempfile.TemporaryDirectory(prefix=".capture-",dir=dest.parent)))/"release"
        copy(source,candidate,mode)
        sync(candidate)
        out[dest]=(candidate,installed_sha(candidate,mode))
    return out


def gate_paths():
    return [UNITS/(u+".d")/GATE for u in AFFECTED]


def block():
    new_file(MARK,"Diagnostic capture exchange in progress; inspect before recovery\n")
    created=[]
    for p in gate_paths():
        if not p.parent.exists():
            p.parent.mkdir(mode=0o755)
            sync_parent(p.parent)
            created.append(p.parent)
        trusted(p.parent)
        new_file(p,"[Unit]\nConditionPathExists=!"+str(MARK)+"\n")
    ctl("daemon-reload")
    for u,p in zip(AFFECTED,gate_paths()):
        check(properties(u,"DropInPaths")["DropInPaths"]==str(p),"Fence not loaded: "+u)
    return created


def unblock(created):
    MARK.unlink()
    sync_parent(MARK)
    for p in gate_paths():
        p.unlink()
        sync_parent(p)
    for p in created:
        p.rmdir()
        sync_parent(p)
    ctl("daemon-reload")


def apply(inventory,expected,staged):
    check(staged.keys()==inventory.keys(),"Incomplete release")
    created=block()
    print("DIAGNOSTIC_CAPTURE_MAINTENANCE_FENCED",flush=True)
    # Retire publishers and executor while their owners still exist.
    for unit in AFFECTED:
        ctl("stop",unit)
    stopped(AFFECTED,ACCOUNTS)
    check(observe(inventory,baseline=True)==expected["installed"] and
          preserved()==expected["preserved"],"Baseline changed after stop")
    for dest,(candidate,sha) in staged.items():
        os.replace(candidate,dest)
        sync_parent(dest)
        check(installed_sha(dest,inventory[dest][1])==sha,"Installed artifact differs")
    verify=lambda: check(observe(inventory)=={str(p):sha for p,(_,sha) in staged.items()} and
                         preserved()==expected["preserved"],"Release or preserved state differs")
    verify()
    for name in ("yorik-core","yorik-sch"):
        command("systemd-sysusers",str(Path("/etc/sysusers.d")/(name+".conf")))
        command("systemd-tmpfiles","--create",str(Path("/etc/tmpfiles.d")/(name+".conf")))
    for name in ("core_runtime.py","ssm_runtime.py","logic_runtime.py"):
        command("/usr/bin/python3","-I","-B",str(CORE/name),"check-layout")
    ctl("daemon-reload")
    command("systemd-analyze","verify",*(str(UNITS/u) for u in (SCH,STORAGE,VISION)))
    for u,p in zip(AFFECTED,gate_paths()):
        check(properties(u,"DropInPaths")["DropInPaths"]==str(p),"Fence not loaded after replacement")
    unblock(created)
    print("DIAGNOSTIC_CAPTURE_RELEASE_EXCHANGED",flush=True)
    ctl("start",STORAGE)
    ctl("start",SCH,SSM,LOGIC,VISION,WEB)
    after=operational()
    check(after["sch"]["generation"]!=expected["identities"]["sch"]["generation"] and
          after["monitor"]==expected["identities"]["monitor"],"Fresh SCH / preserved SDH grant not confirmed")
    for unit in (*ALL,STORAGE,VISION):
        p=properties(unit,"ActiveState","MainPID","DropInPaths")
        check(p["ActiveState"]=="active" and int(p["MainPID"])>0 and not p["DropInPaths"],
              "Service not active: "+unit)
    for principal in ("storage","vision"):
        command("/usr/bin/python3","-I","-B",str(CORE/"peripheral_runtime.py"),principal,"ready")
    state=wait_state(lambda s: storage_ready(s) and camera_ready(s))
    check(state["generation"]==expected["peripheral_generation"],"SDH generation changed")
    verify()
    idle_network()
    print(json.dumps({"result":"DIAGNOSTIC_CAPTURE_RELEASE_READY","command_registry_revision":4,
        "data_registry_revision":9,"hardware_capture_commands":False,"preserved":expected["preserved"]["units"]}),flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build",type=Path)
    parser.add_argument("--inspect",action="store_true")
    args=parser.parse_args()
    check(os.getresuid()==(0,0,0),"Run with sudo")
    os.umask(0o022)
    build=args.build.resolve(strict=True)
    inventory=entries(build)
    build_checks(build)
    expected=baseline(inventory)
    if args.inspect:
        print(json.dumps(expected,sort_keys=True));return
    with ExitStack() as stack:
        staged=stage(inventory,stack)
        with (JOURNAL/"lock").open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            check(baseline(inventory)==expected,"Baseline changed before stop")
            apply(inventory,expected,staged)


if __name__=="__main__":
    try:
        main()
    except Exception as error:
        print("DIAGNOSTIC_CAPTURE_UPDATE_FAILED:",type(error).__name__,str(error),file=sys.stderr)
        if os.path.lexists(MARK):
            print("Maintenance start fence retained; inspect rather than retry.",file=sys.stderr)
        sys.exit(1)
