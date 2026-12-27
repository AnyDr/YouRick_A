"""Coordinated R04.E Registry 10 / Command 6 release from accepted R04.D.

One existing Vision owner, private NVMe configuration, no automatic code
rollback, power request, camera exposure, archive migration or network change.
"""
import argparse
from contextlib import ExitStack
import fcntl
import json
import os
from pathlib import Path
import pwd
import stat
import subprocess
import tempfile

from update_vision_hud import (CORE,CMD,SDH,SCH,MON,SSM,LOGIC,WEB,ALL,UNITS,JOURNAL,
    PRIOR,CAPTURE_MARK,MARK as HUD_MARK,REGISTRY,CONFIG,ROOT,DIST,
    sync_parent,new_file,trusted,check,match,digest,ctl,properties,idle_network,
    installed_sha,stopped,peripheral_state,wait_state,storage_ready,camera_ready,operational,
    stage,exchange,blob,command,root_file,ENV,ENGINE,BASE,CREDENTIALS,QUAL)
from update_registry9 import STORAGE,VISION
from peripheral_runtime import VISION_STATE, StorageConfig, read_config, trusted_directory
from update_vision_followup import MARK as FOLLOWUP_MARK, FENCE

MARK=UNITS/".yorik-vision-configuration-maintenance"
GATE="90-yorik-vision-configuration-maintenance.conf"
STOP=(WEB,VISION,LOGIC,SSM,STORAGE,MON,SCH,SDH)
ACCOUNTS=("yorik-web","yorik-vision","yorik-logic","yorik-ssm","yorik-storage",
          "yorik-monitor","yorik-sch","yorik-sdh")
APP=CMD/"web/backend/app"
# Actual accepted R04.D Web inventory reported by the owner.
OLD_APP="9ef6fa0df9b8f9b2eb519b0818e4bf8694181a2c2e00c850a4ea057bb102d447"
OLD_DIST="e43cbdd57d1bc9eaa164532582e00e04513aa993717bce05e8d976b1bbeb6777"
SOURCE={
    CORE/"core_runtime.py":"deployment/core/core_runtime.py",
    CORE/"peripheral_runtime.py":"deployment/core/peripheral_runtime.py",
    CMD/"libraries/sch/client.py":"libraries/sch/client.py",
    CORE/"libraries/configuration.py":"libraries/configuration.py",
    CORE/"vision/configuration.py":"vision/configuration.py",
    **{CORE/name:name for name in ("vision/capture_execution.py","vision/sch_capture.py",
        "vision/worker.py","storage/service.py","vision/providers/picamera2.py")},
    **{prefix/name:name for prefix in (CORE,CMD) for name in (
        "vision/capture_profiles.py","vision/provider.py")},
    UNITS/VISION:"deployment/systemd/yorik-vision.service",
    **{path:"contracts/data_registry.json" for path in REGISTRY},
}
NEW={CORE/"libraries/configuration.py",CORE/"vision/configuration.py"}
# Verified Git blobs at 4d08828dd0c4fcd7cdfba669998f89ec56098997.
OLD={
    "deployment/core/core_runtime.py":"0622c1d1944ab56055164024d2a440055e9e80e2",
    "deployment/core/peripheral_runtime.py":"2ce42dc02206c2f434566311e506161035bc82cf",
    "libraries/sch/client.py":"64248780073319593f425f0f5c28de29b78f4ba0",
    "vision/capture_execution.py":"f3d5686526feeb84dd94afb1be9acd321a6ad92d",
    "vision/sch_capture.py":"1ce4341684c804d7d1ee33a9aa4bf631d39c6e04",
    "vision/worker.py":"1aa17df419dd437bda3dbb94ec8552c84ac76c05",
    "storage/service.py":"be6d644bfdc9587159916d2d953ca88071d8874e",
    "vision/providers/picamera2.py":"64e92483599f843fd0db66599d3cd9ebe74243ff",
    "vision/capture_profiles.py":"f67db459c65382689da5e9b49b1e48e946b8d251",
    "vision/provider.py":"e49a07587a5a3dbe940f5abb88afbba2339c5c0a",
    "deployment/systemd/yorik-vision.service":"633fa66b12f1a56a93f1e18d1a2be699ff92b4cd",
    "contracts/data_registry.json":"ef85166a43bb441ad140036ba7a6edf4b0b170ab",
}


def entries(build):
    return {**{p:(ROOT/name,0o644) for p,name in SOURCE.items()},
            CORE/"bin/yorik_sdh":(build/"monitor/sdh/yorik_sdh",0o755),
            CORE/"bin/yorik_system_monitor":(build/"monitor/yorik_system_monitor",0o755),
            CORE/"bin/yorik_ssm":(build/"ssm/yorik_ssm",0o755),
            CORE/"bin/yorik_robot_logic":(build/"logic/robot_logic_probe",0o755),
            CMD/"bin/yorik_sch":(build/"sch/yorik_sch",0o755),
            CMD/"generated/sch_command_v1_pb2.py":(build/"py/sch_command_v1_pb2.py",0o644),
            APP:(ROOT/"web/backend/app",None), DIST:(build/"dist",None)}


def observe(inventory,initial=False):
    for p in inventory: trusted(p.parent)
    if initial:
        for p in NEW: check(not os.path.lexists(p),"Unexpected configuration installation: "+str(p))
    return {p:None if initial and p in NEW else digest(p,0) if mode is None else installed_sha(p,mode)
            for p,(_,mode) in inventory.items()}


def preserved():
    paths=(ENV,ENGINE,JOURNAL/"state.json",CREDENTIALS,CONFIG/"storage.json",CONFIG/"vision.json",
           CORE/"generated/storage_service_v1_pb2.py",CORE/"ssm_runtime.py",CORE/"logic_runtime.py",
           Path("/etc/polkit-1/rules.d/50-yorik-sch-power.rules"))
    net={u:properties(u,"ActiveState","MainPID") for u in BASE if u not in (SDH,MON)}
    check(all(v["ActiveState"]=="active" for v in net.values()),"Network not ready")
    return {"files":{str(p):digest(p,0) for p in paths},"network":net}


def volume():
    cfg=StorageConfig.parse(read_config(CONFIG/"storage.json"))
    device=cfg.verify_uuid()
    cfg.verify_volume()
    return device


def baseline(inventory):
    check(not any(os.path.lexists(p) for p in (MARK,HUD_MARK,FOLLOWUP_MARK,CAPTURE_MARK,*PRIOR,FENCE)),
          "Incomplete prior maintenance or power operation; inspect before update")
    for p,name in SOURCE.items():
        if p not in NEW: match(p,OLD[name])
    check(digest(APP,0)==OLD_APP and digest(DIST,0)==OLD_DIST,"R04.D Web installation differs")
    for unit in STOP:
        p=properties(unit,"FragmentPath","DropInPaths","ActiveState","MainPID","UnitFileState")
        check(p["FragmentPath"]==str(UNITS/unit) and not p["DropInPaths"] and p["ActiveState"]=="active"
              and int(p["MainPID"])>0 and p["UnitFileState"]==("static" if unit==MON else "enabled"),
              "Unexpected unit: "+unit)
        folder=UNITS/(unit+".d")
        if os.path.lexists(folder):
            trusted(folder);check(not list(folder.iterdir()),"Unexpected drop-in directory")
    check(not os.path.lexists(VISION_STATE),"Existing configuration state; do not overwrite")
    if os.path.lexists(VISION_STATE.parent): trusted_directory(VISION_STATE.parent)
    device=volume()
    check(Path("/var/lib").stat().st_dev==device,"Configuration directory is not on configured NVMe")
    check(properties(QUAL,"LoadState")["LoadState"]=="not-found","Qualification unit present")
    trusted(JOURNAL);root_file(JOURNAL/"lock")
    command("/usr/bin/python3","-E","-B",str(ENGINE),"check")
    idle_network()
    state=peripheral_state()
    check(storage_ready(state) and camera_ready(state) and
        state["records"]["storage.service.status"]["value"]["unresolved_count"]==0,
        "Finish existing capture/storage work before update")
    return {"installed":observe(inventory,True),"preserved":preserved(),
            "identities":operational(),"peripheral_generation":state["generation"],"device":device}


def build_checks(build):
    for name,folder in (("monitor","system_monitor"),("sch","sch"),("ssm","ssm"),("logic","robot_logic")):
        check("CMAKE_HOME_DIRECTORY:INTERNAL="+str(ROOT/"core"/folder) in
              (build/name/"CMakeCache.txt").read_text().splitlines(),"Build source differs: "+name)
    old=json.loads(REGISTRY[0].read_bytes())
    new=json.loads((ROOT/"contracts/data_registry.json").read_bytes())
    check(old["registry_revision"]==9 and new["registry_revision"]==10,"Data Registry transition differs")
    added=[p for p in new["parameters"] if p["id"]=="vision.configuration.capture_preset"]
    previous={**new,"registry_revision":9,"parameters":[p for p in new["parameters"] if p not in added]}
    check(len(added)==1 and old==previous,"Unapproved Data Registry changes")
    registry=json.loads((ROOT/"contracts/command_registry.json").read_bytes())
    check(registry["registry_revision"]==6 and "vision.preset.select" in {r["id"] for r in registry["commands"]},
          "Command Registry transition differs")
    check((build/"dist/index.html").is_file(),"Frontend not built")
    with tempfile.TemporaryDirectory(prefix="yorik-r04e-wire-") as work:
        proto=ROOT/"contracts/sch/v1/sch_command_v1.proto"
        command("/usr/bin/protoc","-I"+str(proto.parent),"-I"+str(ROOT/"contracts/ycl/v1"),
                "--python_out="+work,str(proto))
        name=proto.stem+"_pb2.py"
        check((Path(work)/name).read_bytes()==(build/"py"/name).read_bytes(),"Candidate binding differs")


def block():
    new_file(MARK,"R04.E exchange in progress; inspect before recovery\n")
    created=[]
    for unit in STOP:
        p=UNITS/(unit+".d")/GATE
        if not p.parent.exists():
            p.parent.mkdir(mode=0o755);sync_parent(p.parent);created.append(p.parent)
        trusted(p.parent);new_file(p,"[Unit]\nConditionPathExists=!"+str(MARK)+"\n")
    ctl("daemon-reload")
    for unit in STOP:
        check(properties(unit,"DropInPaths")["DropInPaths"]==str(UNITS/(unit+".d")/GATE),
              "Maintenance fence not loaded: "+unit)
    return created


def unblock(created):
    for unit in STOP:
        p=UNITS/(unit+".d")/GATE
        p.unlink();sync_parent(p)
    for p in created: p.rmdir();sync_parent(p)
    MARK.unlink();sync_parent(MARK);ctl("daemon-reload")


def provision(device):
    # First install only. Never invoke this from boot or a normal restart.
    parent=VISION_STATE.parent
    if not os.path.lexists(parent):
        parent.mkdir(mode=0o755);sync_parent(parent)
    trusted_directory(parent)
    check(parent.stat().st_dev==device and not os.path.lexists(VISION_STATE),
          "Unexpected persistent configuration location")
    account=pwd.getpwnam("yorik-vision")
    VISION_STATE.mkdir(mode=0o700)
    os.chown(VISION_STATE,account.pw_uid,account.pw_gid)
    os.chmod(VISION_STATE,0o700);sync_parent(VISION_STATE)
    script="""import sys
sys.path.insert(0,"/usr/local/libexec/yorik-core")
from vision.configuration import capture_selection
from vision.capture_profiles import operational_preset
state=capture_selection(sys.argv[1]).provision(lambda value: bool(operational_preset(value)))
assert state.active.value=="L09_FAST@1" and state.active.revision==1
"""
    subprocess.run(["/usr/bin/python3","-I","-B","-c",script,str(VISION_STATE)],check=True,
        user=account.pw_uid,group=account.pw_gid,extra_groups=[],timeout=5)


def apply(inventory,expected,staged):
    created=block()
    print("R04E_MAINTENANCE_FENCED",flush=True)
    for unit in STOP: ctl("stop",unit)
    stopped(STOP,ACCOUNTS)
    check(observe(inventory,True)==expected["installed"] and preserved()==expected["preserved"],
          "Installation changed after stop")
    check(volume()==expected["device"],"NVMe changed during maintenance")
    for dest,(candidate,sha) in staged.items():
        if dest in (APP,DIST): exchange(dest,candidate)
        else: os.replace(candidate,dest)
        sync_parent(dest)
    def verify():
        check(observe(inventory)=={p:sha for p,(_,sha) in staged.items()} and preserved()==expected["preserved"],
              "Release or preserved state differs")
    verify()
    provision(expected["device"])
    command("systemd-analyze","verify",str(UNITS/VISION))
    unblock(created)
    print("R04E_RELEASE_EXCHANGED",flush=True)
    ctl("start",SDH,SCH,MON,SSM,LOGIC,STORAGE,VISION,WEB)
    after=operational()
    check(after["monitor"]["generation"]!=expected["identities"]["monitor"]["generation"] and
          after["sch"]["generation"]!=expected["identities"]["sch"]["generation"],
          "Fresh Core generations not confirmed")
    def ready(state):
        row=state["records"]["vision.configuration.capture_preset"]
        return (storage_ready(state) and camera_ready(state) and row["validity"]=="VALID" and
                row["value"]["preset_id"]=="L09_FAST" and row["value"]["preset_revision"]==1 and
                row["value"]["configuration_revision"]==1)
    state=wait_state(ready)
    check(state["generation"]!=expected["peripheral_generation"],"SDH generation did not change")
    for unit in STOP:
        p=properties(unit,"ActiveState","MainPID","DropInPaths")
        check(p["ActiveState"]=="active" and int(p["MainPID"])>0 and not p["DropInPaths"],
              "Service not active: "+unit)
    verify();idle_network()
    print(json.dumps({"result":"R04E_RELEASE_READY","data_registry_revision":10,
        "command_registry_revision":6,"configuration":state["records"]["vision.configuration.capture_preset"]["value"],
        "physical_capture_commands":False,"power_commands":False}),flush=True)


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
        print("R04E_UPDATE_FAILED:",type(error).__name__,str(error),flush=True)
        if os.path.lexists(MARK): print("Maintenance start fence retained; inspect rather than retry.",flush=True)
        raise
