"""R04.A/B/C combined exchange from the accepted R04 installation.

No real power command, exposure, archive migration, registry-9 or network change.
No automatic rollback. Reuse the existing coordinated release helpers.
"""
import argparse
from contextlib import ExitStack
import fcntl
import json
import os
from pathlib import Path
import pwd
import subprocess
import tempfile

from update_vision_hud import (CORE,CMD,SDH,SCH,MON,SSM,LOGIC,WEB,ALL,UNITS,JOURNAL,
    AFFECTED,ACCOUNTS,PRIOR,CAPTURE_MARK,MARK as R04_MARK,REGISTRY,CONFIG,ROOT,DIST,
    sync_parent,new_file,trusted,check,match,digest,ctl,properties,idle_network,
    installed_sha,stopped,peripheral_state,wait_state,storage_ready,camera_ready,operational,
    stage,exchange,blob,command,root_file,ENV,ENGINE,BASE,CREDENTIALS,QUAL)
from update_registry9 import STORAGE,VISION

MARK=UNITS/".yorik-vision-followup-maintenance"
GATE="90-yorik-vision-followup-maintenance.conf"
RULE=Path("/etc/polkit-1/rules.d/50-yorik-sch-power.rules")
NEW={RULE}
# R04 may already have installed these unchanged profile dependencies in CMD.
# Accept only their known R04 blobs, not an arbitrary pre-existing file.
OPTIONAL_PREEXISTING={
    CMD/"vision/capture_profiles.py":"f67db459c65382689da5e9b49b1e48e946b8d251",
    CMD/"vision/provider.py":"e49a07587a5a3dbe940f5abb88afbba2339c5c0a",
}
FENCE=Path("/run/yorik-sch/private/power.fence")
SOURCE={
    CMD/"runtime.py":"deployment/sch/runtime.py",
    CMD/"libraries/sch/client.py":"libraries/sch/client.py",
    **{p/"storage/media_delivery.py":"storage/media_delivery.py" for p in (CORE,CMD)},
    CORE/"storage/reader.py":"storage/reader.py",
    CMD/"vision/capture_profiles.py":"vision/capture_profiles.py",
    CMD/"vision/provider.py":"vision/provider.py",
    **{CMD/("web/backend/app/"+name):"web/backend/app/"+name for name in (
        "main.py","protocol.py","gateways/data_gateway.py","gateways/media_gateway.py",
        "sessions/control.py","sessions/native_ownership.py")},
    RULE:"deployment/polkit/50-yorik-sch-power.rules",
}
OLD={
    "deployment/sch/runtime.py":"d2f66ffe4ca06bc7a1510bf82ad68f2bc76b9341",
    "libraries/sch/client.py":"8e159e7b8bcd5c37d13ddf2dc0dc038c1e4767ed",
    "storage/media_delivery.py":"bfc2901eef7cd970842c47769116406142feef86",
    "storage/reader.py":"6ea9fe726c359672060255d43e6d19f0755977d2",
    "web/backend/app/gateways/data_gateway.py":"4756025010baa3008f6b79e7ebcc7adf3aab6056",
    "web/backend/app/gateways/media_gateway.py":"8a5d78d5bc886074104bd3b9da128f6c355077a9",
    "web/backend/app/main.py":"3c9586d01ecacf340e7803dcd4065a29344565c1",
    "web/backend/app/protocol.py":"2e42741471e5d29fac3c7b98cee2d6140da01ed7",
    "web/backend/app/sessions/control.py":"41486ecef78cdd41178bb973fb33754fe9a98403",
    "web/backend/app/sessions/native_ownership.py":"0963de7deb3bd0a6b1298351380ca69ff971a480",
}
DATA_SHA="ef85166a43bb441ad140036ba7a6edf4b0b170ab"


def entries(build):
    return {**{p:(ROOT/name,0o644) for p,name in SOURCE.items()},
            CMD/"bin/yorik_sch":(build/"sch/yorik_sch",0o755),
            CORE/"bin/yorik_ssm":(build/"ssm/yorik_ssm",0o755),
            CORE/"bin/yorik_robot_logic":(build/"logic/robot_logic_probe",0o755),
            CMD/"generated/sch_command_v1_pb2.py":(build/"py/sch_command_v1_pb2.py",0o644),
            DIST:(build/"dist",None)}


def observe(inventory,initial=False):
    observed={}
    for p,(_,mode) in inventory.items():
        trusted(p.parent)
        if initial and p in NEW:
            check(not os.path.lexists(p),"Unexpected new installation entry: "+str(p))
            observed[p]=None
        elif initial and p in OPTIONAL_PREEXISTING and not os.path.lexists(p):
            observed[p]=None
        else:
            if initial and p in OPTIONAL_PREEXISTING:
                match(p,OPTIONAL_PREEXISTING[p])
            observed[p]=digest(p,0) if mode is None else installed_sha(p,mode)
    return observed


def preserved():
    paths=(*REGISTRY,CORE/"bin/yorik_sdh",CORE/"bin/yorik_system_monitor",
           CORE/"core_runtime.py",CORE/"ssm_runtime.py",CORE/"logic_runtime.py",
           CORE/"generated/storage_service_v1_pb2.py",ENV,ENGINE,JOURNAL/"state.json",
           CREDENTIALS,CONFIG/"storage.json",CONFIG/"vision.json")
    for p in REGISTRY: match(p,DATA_SHA)
    units={u:properties(u,"ActiveState","MainPID") for u in BASE}
    check(all(v["ActiveState"]=="active" for v in units.values()) and
          all(int(units[u]["MainPID"])>0 for u in (SDH,MON)),"Preserved service down")
    return {"files":{str(p):digest(p,0) for p in paths},"units":units}


def baseline(inventory):
    check(not any(os.path.lexists(p) for p in (MARK,R04_MARK,CAPTURE_MARK,*PRIOR,FENCE)),
          "Incomplete maintenance or boot-scoped Power fence")
    for path,name in SOURCE.items():
        if path not in NEW and path not in OPTIONAL_PREEXISTING: match(path,OLD[name])
    for unit in (*ALL,STORAGE,VISION):
        p=properties(unit,"FragmentPath","DropInPaths","ActiveState","MainPID","UnitFileState")
        check(p["FragmentPath"]==str(UNITS/unit) and not p["DropInPaths"] and p["ActiveState"]=="active"
              and int(p["MainPID"])>0 and p["UnitFileState"]==("static" if unit==MON else "enabled"),
              "Unexpected unit: "+unit)
        folder=UNITS/(unit+".d")
        if os.path.lexists(folder):
            trusted(folder);check(not list(folder.iterdir()),"Unexpected drop-in directory")
    check(properties(QUAL,"LoadState")["LoadState"]=="not-found","Qualification unit present")
    trusted(JOURNAL);root_file(JOURNAL/"lock")
    command("/usr/bin/python3","-E","-B",str(ENGINE),"check")
    idle_network()
    state=peripheral_state()
    check(storage_ready(state) and camera_ready(state) and
          state["records"]["storage.service.status"]["value"]["unresolved_count"]==0,
          "Finish existing capture/storage operations before release")
    return {"installed":observe(inventory,True),"preserved":preserved(),
            "identities":operational(),"peripheral_generation":state["generation"]}


def build_checks(build):
    for name,folder in (("sch","sch"),("ssm","ssm"),("logic","robot_logic")):
        check("CMAKE_HOME_DIRECTORY:INTERNAL="+str(ROOT/"core"/folder) in
              (build/name/"CMakeCache.txt").read_text().splitlines(),"Build source differs: "+name)
    check(blob((ROOT/"contracts/data_registry.json").read_bytes())==DATA_SHA,"Data Registry changed")
    check(blob((ROOT/"contracts/command_registry.json").read_bytes())=="bc81735d25d5f316ffc222821a1cfe4ab7908927",
          "Command Registry differs from approved revision 5")
    for path in ("/usr/bin/busctl","/usr/bin/pkcheck","/usr/bin/dcraw_emu","/usr/bin/magick-im7.q16"):
        check(os.access(path,os.X_OK),"Existing dependency unavailable: "+path)
    check((build/"dist/index.html").is_file(),"Frontend not built")
    with tempfile.TemporaryDirectory(prefix="yorik-r04-followup-wire-") as work:
        proto=ROOT/"contracts/sch/v1/sch_command_v1.proto"
        command("/usr/bin/protoc","-I"+str(proto.parent),"-I"+str(ROOT/"contracts/ycl/v1"),
                "--python_out="+work,str(proto))
        name=proto.stem+"_pb2.py"
        check((Path(work)/name).read_bytes()==(build/"py"/name).read_bytes(),"Candidate binding differs")


def gates():
    return [UNITS/(u+".d")/GATE for u in AFFECTED]


def block():
    new_file(MARK,"R04 follow-up exchange in progress; inspect before recovery\n")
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
    MARK.unlink();sync_parent(MARK);ctl("daemon-reload")


def polkit_check():
    for unit,account,allow in ((SCH,"yorik-sch",True),(WEB,"yorik-web",False)):
        pid=properties(unit,"MainPID")["MainPID"]
        tick=Path("/proc",pid,"stat").read_text().rsplit(")",1)[1].split()[19]
        subject=f"{pid},{tick},{pwd.getpwnam(account).pw_uid}"
        for action in ("reboot","power-off","reboot-multiple-sessions","power-off-multiple-sessions",
                       "reboot-ignore-inhibit","power-off-ignore-inhibit"):
            result=subprocess.run(["/usr/bin/pkcheck","--process",subject,"--action-id",
                                  "org.freedesktop.login1."+action],timeout=5,capture_output=True)
            permitted=allow and not action.endswith("ignore-inhibit")
            check(result.returncode==0 if permitted else result.returncode in (1,2),
                  "Unexpected Polkit decision: "+account+"/"+action)
    print("SCH_POWER_POLKIT_SCOPE_PASS (no power request)",flush=True)


def apply(inventory,expected,staged):
    created=block()
    print("R04_FOLLOWUP_MAINTENANCE_FENCED",flush=True)
    for u in AFFECTED: ctl("stop",u)
    stopped(AFFECTED,ACCOUNTS)
    check(not os.path.lexists(FENCE) and observe(inventory,True)==expected["installed"]
          and preserved()==expected["preserved"],"Baseline changed after stop")
    for dest,(candidate,sha) in staged.items():
        if dest==DIST: exchange(dest,candidate)
        else: os.replace(candidate,dest)
        sync_parent(dest)
    def verify():
        check(observe(inventory)=={p:sha for p,(_,sha) in staged.items()} and preserved()==expected["preserved"],
              "Release or preserved state differs")
    verify()
    unblock(created)
    print("R04_FOLLOWUP_RELEASE_EXCHANGED",flush=True)
    ctl("start",STORAGE)
    ctl("start",SCH,SSM,LOGIC,VISION,WEB)
    after=operational()
    check(after["monitor"]==expected["identities"]["monitor"] and
          after["sch"]["generation"]!=expected["identities"]["sch"]["generation"],"Core identity mismatch")
    state=wait_state(lambda s: storage_ready(s) and camera_ready(s))
    check(state["generation"]==expected["peripheral_generation"],"SDH generation changed")
    for unit in (*ALL,STORAGE,VISION):
        p=properties(unit,"ActiveState","MainPID","DropInPaths")
        check(p["ActiveState"]=="active" and int(p["MainPID"])>0 and not p["DropInPaths"],"Service not active: "+unit)
    polkit_check()
    verify();idle_network()
    print(json.dumps({"result":"R04_FOLLOWUP_RELEASE_READY","command_registry_revision":5,
                      "hardware_capture_commands":False,"power_commands":False,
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
        print("R04_FOLLOWUP_UPDATE_FAILED:",type(error).__name__,str(error),flush=True)
        if os.path.lexists(MARK): print("Maintenance start fence retained; inspect rather than retry.",flush=True)
        raise
