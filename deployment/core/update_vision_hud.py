"""One R04 operational exchange. No camera command, archive write or network change."""
import argparse
from contextlib import ExitStack
import fcntl
import grp
import json
import os
from pathlib import Path
import tempfile

from update_diagnostic_capture import (CORE,CMD,SDH,SCH,MON,SSM,LOGIC,WEB,ALL,UNITS,JOURNAL,
    AFFECTED,ACCOUNTS,PRIOR,MARK as CAPTURE_MARK,REGISTRY,CONFIG,ROOT,
    sync,sync_parent,new_file,trusted,check,match,copy,digest,ctl,properties,idle_network,
    installed_sha,stopped,peripheral_state,wait_state,storage_ready,camera_ready,operational)
from update_registry9 import STORAGE,VISION
from update_web import exchange,sync_tree
from common import blob,command,root_file,tree,ENV,ENGINE,BASE,CREDENTIALS,QUAL

MARK=UNITS/".yorik-vision-hud-maintenance"
GATE="90-yorik-vision-hud-maintenance.conf"
DIST=CMD/"web/frontend/dist"
NEW={CORE/"storage/media_delivery.py",CMD/"storage/media_delivery.py",CORE/"vision/image_processing.py"}
SOURCE={
    CORE/"peripheral_runtime.py":"deployment/core/peripheral_runtime.py",
    CMD/"runtime.py":"deployment/sch/runtime.py",
    CMD/"libraries/sch/client.py":"libraries/sch/client.py",
    UNITS/WEB:"deployment/systemd/yorik-web.service",
    UNITS/STORAGE:"deployment/systemd/yorik-storage.service",
    Path("/etc/sysusers.d/yorik-core.conf"):"deployment/core/yorik-core.sysusers",
    Path("/etc/tmpfiles.d/yorik-core.conf"):"deployment/core/yorik-core.tmpfiles",
    CORE/"vision/image_processing.py":"vision/image_processing.py",
    **{p/name:name for p in (CORE,CMD) for name in ("vision/preview_protocol.py","storage/media_delivery.py")},
    **{CMD/("web/backend/app/"+name):"web/backend/app/"+name for name in (
        "main.py","protocol.py","gateways/preview_gateway.py","gateways/preview_video.py",
        "gateways/media_gateway.py","sessions/control.py","sessions/native_ownership.py")},
}
# Exact accepted source blobs from R03.C, not a learned baseline.
OLD={
    'deployment/core/peripheral_runtime.py': 'd6f16b417712f171d245ca3ebaeeb6d69eccdd7a',
    'deployment/sch/runtime.py': 'f52a44f752d45ef8c3a2c824eada404f85db5814',
    'libraries/sch/client.py': '120cc062193ebbc48bf5293c3a0b36aa63a409f3',
    'deployment/systemd/yorik-web.service': 'f5f7f5209d87560cfb643ea10f64148aeff7267b',
    'deployment/systemd/yorik-storage.service': '06712d29b631c9b1c58ce3e8e3d224ac3794ae3c',
    'deployment/core/yorik-core.sysusers': '404262d2d6c81624962ef6bf70ce3dadfdc1d100',
    'deployment/core/yorik-core.tmpfiles': '363a0955bca81570af78f2f97c0443d36ac088e1',
    'vision/preview_protocol.py': '9993016fb506629d311c155d0abd1af40f404e04',
    'contracts/data_registry.json': 'ef85166a43bb441ad140036ba7a6edf4b0b170ab',
    'contracts/command_registry.json': '5a713772fe6a5bb3bc21ec1e0dc57620c7b5029a',
    'web/backend/app/main.py': '0a0136dc1c9c9e4de7daf2cbb248652d00dd8568',
    'web/backend/app/protocol.py': '8adc57750d635d9d650d98c83ddb94276a4a5f81',
    'web/backend/app/gateways/preview_gateway.py': 'f2909957798c0febb4836e8c4e57c98931cf2527',
    'web/backend/app/gateways/preview_video.py': '61cfabb7e8d9954c561bcb176914dee66f45548c',
    'web/backend/app/gateways/media_gateway.py': '825cd9b2428b8e74b3bfdadef501689e86bc1fd2',
    'web/backend/app/sessions/control.py': '1ecf07083909f15a7a47687542352ca61d8f37be',
    'web/backend/app/sessions/native_ownership.py': '98d2d951beb1f3eb9d61e62344ac72e68a576d9b',
}


def entries(build):
    return {**{p:(ROOT/name,0o644) for p,name in SOURCE.items()},
            CMD/"bin/yorik_sch":(build/"sch/yorik_sch",0o755),
            CMD/"generated/sch_command_v1_pb2.py":(build/"py/sch_command_v1_pb2.py",0o644),
            **{p/"generated/vision_worker_v1_pb2.py":(build/"py/vision_worker_v1_pb2.py",0o644) for p in (CORE,CMD)},
            DIST:(build/"dist",None)}


def observe(inventory,initial=False):
    result={}
    for path,(_,mode) in inventory.items():
        trusted(path.parent)
        if initial and path in NEW:
            check(not os.path.lexists(path),"Unexpected new installation entry: "+str(path))
            result[path]=None
        else:
            result[path]=digest(path,0) if mode is None else installed_sha(path,mode)
    return result


def preserved():
    paths=(*REGISTRY,CORE/"bin/yorik_sdh",CORE/"bin/yorik_system_monitor",
           CORE/"bin/yorik_ssm",CORE/"bin/yorik_robot_logic",CORE/"core_runtime.py",
           CORE/"ssm_runtime.py",CORE/"logic_runtime.py",CORE/"generated/storage_service_v1_pb2.py",
           ENV,ENGINE,JOURNAL/"state.json",CREDENTIALS,CONFIG/"storage.json",CONFIG/"vision.json")
    for p in REGISTRY: match(p,OLD["contracts/data_registry.json"])
    units={u:properties(u,"ActiveState","MainPID") for u in BASE}
    check(all(v["ActiveState"]=="active" for v in units.values()),"Preserved service not active")
    return {"files":{str(p):digest(p,0) for p in paths},"units":units}


def baseline(inventory):
    check(not any(os.path.lexists(p) for p in (MARK,CAPTURE_MARK,*PRIOR)),"Incomplete maintenance")
    for path,name in SOURCE.items():
        if path not in NEW: match(path,OLD[name])
    for unit in (*ALL,STORAGE,VISION):
        p=properties(unit,"FragmentPath","DropInPaths","ActiveState","MainPID","UnitFileState")
        check(p["FragmentPath"]==str(UNITS/unit) and not p["DropInPaths"] and p["ActiveState"]=="active"
              and int(p["MainPID"])>0 and p["UnitFileState"]==("static" if unit==MON else "enabled"),
              "Unexpected unit: "+unit)
        folder=UNITS/(unit+".d")
        if os.path.lexists(folder):
            trusted(folder);check(not list(folder.iterdir()),"Unexpected drop-in directory")
    check(properties(QUAL,"LoadState")["LoadState"]=="not-found","Qualification unit present")
    try: grp.getgrnam("yorik-storage-media")
    except KeyError: pass
    else: raise RuntimeError("Unexpected pre-existing media group")
    trusted(JOURNAL);root_file(JOURNAL/"lock")
    command("/usr/bin/python3","-E","-B",str(ENGINE),"check")
    idle_network()
    state=peripheral_state()
    check(storage_ready(state) and camera_ready(state),"Accepted peripherals not ready")
    return {"installed":observe(inventory,True),"preserved":preserved(),
            "identities":operational(),"peripheral_generation":state["generation"]}


def build_checks(build):
    check("CMAKE_HOME_DIRECTORY:INTERNAL="+str(ROOT/"core/sch") in
          (build/"sch/CMakeCache.txt").read_text().splitlines(),"Build source differs")
    for name in ("contracts/data_registry.json","contracts/command_registry.json"):
        check(blob((ROOT/name).read_bytes())==OLD[name],"Registry changed")
    for name in ("/usr/bin/dcraw_emu","/usr/bin/magick-im7.q16","/usr/bin/prlimit"):
        check(os.access(name,os.X_OK),"Existing processing dependency unavailable: "+name)
    check((build/"dist/index.html").is_file(),"Frontend not built")
    with tempfile.TemporaryDirectory(prefix="yorik-r04-wire-") as work:
        for family in ("sch","vision"):
            proto=ROOT/"contracts"/family/"v1"/(family+("_command" if family=="sch" else "_worker")+"_v1.proto")
            command("/usr/bin/protoc","-I"+str(proto.parent),"-I"+str(ROOT/"contracts/ycl/v1"),
                    "--python_out="+work,str(proto))
            name=proto.stem+"_pb2.py"
            check((Path(work)/name).read_bytes()==(build/"py"/name).read_bytes(),"Candidate binding differs")


def stage(inventory,stack):
    out={}
    for dest,(source,mode) in inventory.items():
        trusted(dest.parent)
        target=Path(stack.enter_context(tempfile.TemporaryDirectory(prefix=".r04-",dir=dest.parent)))/"release"
        if mode is None:
            tree(source,target);sync_tree(target);sha=digest(target,0)
        else:
            copy(source,target,mode);sync(target);sha=installed_sha(target,mode)
        out[dest]=(target,sha)
    return out


def gates():
    return [UNITS/(u+".d")/GATE for u in AFFECTED]


def block():
    new_file(MARK,"R04 exchange in progress; inspect before recovery\n")
    created=[]
    for p in gates():
        if not p.parent.exists():
            p.parent.mkdir(mode=0o755);sync_parent(p.parent);created.append(p.parent)
        trusted(p.parent);new_file(p,"[Unit]\nConditionPathExists=!"+str(MARK)+"\n")
    ctl("daemon-reload")
    for unit,p in zip(AFFECTED,gates()):
        check(properties(unit,"DropInPaths")["DropInPaths"]==str(p),"Fence not loaded: "+unit)
    return created


def unblock(created):
    for p in gates(): p.unlink();sync_parent(p)
    for p in created: p.rmdir();sync_parent(p)
    MARK.unlink();sync_parent(MARK)
    ctl("daemon-reload")


def apply(inventory,expected,staged):
    created=block()
    print("R04_MAINTENANCE_FENCED",flush=True)
    for u in AFFECTED: ctl("stop",u)
    stopped(AFFECTED,ACCOUNTS)
    check(observe(inventory,True)==expected["installed"] and preserved()==expected["preserved"],
          "Baseline changed after stop")
    for dest,(candidate,sha) in staged.items():
        if dest==DIST: exchange(dest,candidate)
        else: os.replace(candidate,dest)
        sync_parent(dest)
    def verify():
        check(observe(inventory)=={p:sha for p,(_,sha) in staged.items()} and preserved()==expected["preserved"],
              "Release or preserved state differs")
    verify()
    command("systemd-sysusers","/etc/sysusers.d/yorik-core.conf")
    command("systemd-tmpfiles","--create","/etc/tmpfiles.d/yorik-core.conf")
    ctl("daemon-reload")
    command("systemd-analyze","verify",str(UNITS/WEB),str(UNITS/STORAGE))
    for u,p in zip(AFFECTED,gates()):
        check(properties(u,"DropInPaths")["DropInPaths"]==str(p),"Fence not loaded after replacement")
    unblock(created)
    print("R04_RELEASE_EXCHANGED",flush=True)
    ctl("start",STORAGE)
    ctl("start",SCH,SSM,LOGIC,VISION,WEB)
    after=operational()
    check(after["monitor"]==expected["identities"]["monitor"] and
          after["sch"]["generation"]!=expected["identities"]["sch"]["generation"],"Core identity mismatch")
    for unit in (*ALL,STORAGE,VISION):
        p=properties(unit,"ActiveState","MainPID","DropInPaths")
        check(p["ActiveState"]=="active" and int(p["MainPID"])>0 and not p["DropInPaths"],"Service not active: "+unit)
    state=wait_state(lambda s: storage_ready(s) and camera_ready(s))
    check(state["generation"]==expected["peripheral_generation"],"SDH generation changed")
    verify();idle_network()
    print(json.dumps({"result":"R04_RELEASE_READY","hardware_capture_commands":False,
                      "preserved":expected["preserved"]["units"]}),flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("build",type=Path)
    args=parser.parse_args()
    check(os.getresuid()==(0,0,0),"Run with sudo");os.umask(0o022)
    build=args.build.resolve(strict=True);inventory=entries(build)
    build_checks(build);expected=baseline(inventory)
    with ExitStack() as stack:
        staged=stage(inventory,stack)
        with (JOURNAL/"lock").open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            check(baseline(inventory)==expected,"Baseline changed before stop")
            apply(inventory,expected,staged)


if __name__=="__main__":
    try: main()
    except Exception as error:
        print("R04_UPDATE_FAILED:",type(error).__name__,str(error),flush=True)
        if os.path.lexists(MARK): print("Maintenance start fence retained; inspect rather than retry.",flush=True)
        raise
