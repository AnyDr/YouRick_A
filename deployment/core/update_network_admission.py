"""Coordinated Command Registry 7 cutover. No network request or exposure."""
import argparse
from contextlib import ExitStack
import fcntl
import json
import os
from pathlib import Path
import pwd
import tempfile
import time

from gi.repository import Gio, GLib

from update_vision_hud import (CORE,CMD,SDH,SCH,MON,SSM,LOGIC,WEB,UNITS,JOURNAL,
    ROOT,DIST,REGISTRY,sync_parent,new_file,trusted,check,match,digest,ctl,properties,
    idle_network,installed_sha,stopped,wait_state,storage_ready,camera_ready,operational,
    stage,exchange,blob,command,root_file,ENV,ENGINE,BASE,CREDENTIALS,CONFIG)
from update_registry9 import STORAGE,VISION

MARK=UNITS/".yorik-network-admission-maintenance"
GATE="90-yorik-network-admission-maintenance.conf"
STOP=(WEB,VISION,LOGIC,SSM,SCH)
ACCOUNTS=("yorik-web","yorik-vision","yorik-logic","yorik-ssm","yorik-sch")
RULE=Path("/etc/polkit-1/rules.d/50-yorik-network.rules")
APP=CMD/"web/backend/app"
PREVIOUS="35296bc4a595cd7bdd0cb059dfe88ff4c3482bf2"
SOURCE={
    CMD/"libraries/sch/client.py":"libraries/sch/client.py",
    APP/"sessions/native_ownership.py":"web/backend/app/sessions/native_ownership.py",
    APP/"sessions/network_management.py":"web/backend/app/sessions/network_management.py",
    RULE:"deployment/polkit/50-yorik-network.rules",
}
OLD={
    "libraries/sch/client.py":"43ec2a785abc789c0a3329d03e79581bb44418ba",
    "web/backend/app/sessions/native_ownership.py":"6b1b4711406d2d82b89cf26cf37ade544fa7f70f",
    "web/backend/app/sessions/network_management.py":"9685921d56a8dc4f02c56e4976b1cb39e88beaa8",
    "deployment/polkit/50-yorik-network.rules":"261e1f50eb2f8afe8817d4973be3173da71b27d4",
}
BINDING=CMD/"generated/sch_command_v1_pb2.py"
NATIVE=CMD/"bin/yorik_sch"

def entries(build):
    return {**{p:(ROOT/name,0o644) for p,name in SOURCE.items()},
            NATIVE:(build/"sch/yorik_sch",0o755),
            BINDING:(build/"py/sch_command_v1_pb2.py",0o644),
            DIST:(build/"dist",None)}

def observe(inventory,pre_exchange=False):
    current={}
    for p,(_,mode) in inventory.items():
        if pre_exchange and p==RULE:
            # Native cutover may already have removed the obsolete Web rule.
            # Only this exact destination may be absent before exchange; a
            # surviving rule must still match the approved historical blob.
            trusted(p.parent)
            try:
                p.lstat()
            except FileNotFoundError:
                current[p]=None
                continue
            match(p,OLD[SOURCE[RULE]])
        current[p]=digest(p,0) if mode is None else installed_sha(p,mode)
    return current

def preserved():
    paths=(*REGISTRY,CORE/"bin/yorik_sdh",CORE/"bin/yorik_system_monitor",
           CORE/"bin/yorik_ssm",CORE/"bin/yorik_robot_logic",ENV,ENGINE,
           JOURNAL/"state.json",CREDENTIALS,CONFIG/"storage.json",CONFIG/"vision.json",
           Path("/etc/polkit-1/rules.d/50-yorik-sch-power.rules"))
    units={u:properties(u,"ActiveState","MainPID") for u in (*BASE,STORAGE)}
    check(all(v["ActiveState"]=="active" for v in units.values()),"Preserved service not active")
    return {"files":{str(p):digest(p,0) for p in paths},"units":units}

def baseline(inventory,build):
    check(not list(UNITS.glob(".yorik-*-maintenance")),"Incomplete maintenance")
    check(not any((Path("/run/yorik-sch/private")/p).exists() for p in ("power.fence","network.fence")),
          "Existing maintenance fence")
    idle_network()
    command("/usr/bin/python3","-E","-B",str(ENGINE),"check")
    for p,name in SOURCE.items():
        if p!=RULE: match(p,OLD[name])
    check(BINDING.read_bytes()==(build/"old-py/sch_command_v1_pb2.py").read_bytes(),
          "Unexpected installed Command 6 binding")
    for u in STOP:
        p=properties(u,"FragmentPath","DropInPaths","ActiveState","MainPID")
        check(p["FragmentPath"]==str(UNITS/u) and not p["DropInPaths"] and
              p["ActiveState"]=="active" and int(p["MainPID"])>0,"Unexpected unit: "+u)
        directory=UNITS/(u+".d")
        if directory.exists():
            trusted(directory);check(not list(directory.iterdir()),"Unexpected drop-in: "+u)
    for p in REGISTRY:
        check(p.read_bytes()==(ROOT/"contracts/data_registry.json").read_bytes(),"Data Registry differs")
    state=wait_state(lambda x: storage_ready(x) and camera_ready(x))
    return {"installed":observe(inventory,pre_exchange=True),"preserved":preserved(),"identities":operational(),
            "generation":state["generation"]}

def block():
    new_file(MARK,"Network admission exchange in progress; inspect before recovery\n")
    created=[]
    for u in STOP:
        folder=UNITS/(u+".d")
        if not folder.exists():
            folder.mkdir(mode=0o755);sync_parent(folder);created.append(folder)
        trusted(folder)
        new_file(folder/GATE,"[Unit]\nConditionPathExists=!"+str(MARK)+"\n")
    ctl("daemon-reload")
    for u in STOP:
        check(properties(u,"DropInPaths")["DropInPaths"]==str(UNITS/(u+".d")/GATE),"Fence not loaded "+u)
    return created

def unblock(created):
    for u in STOP:
        p=UNITS/(u+".d")/GATE
        p.unlink();sync_parent(p)
    for folder in created:
        folder.rmdir();sync_parent(folder)
    MARK.unlink();sync_parent(MARK);ctl("daemon-reload")

def polkit_scope():
    # A numeric pkcheck --process subject does not reliably expose the
    # systemd unit and NoNewPrivileges attributes in Polkit 126.
    # Transfer a kernel PIDFD for each actual service process instead.
    bus=Gio.bus_get_sync(Gio.BusType.SYSTEM,None)
    cases=(("yorik-network-switch@standalone.service","start",True),
           ("yorik-network-switch@development.service","start",True),
           ("yorik-network-switch@office.service","start",True),
           ("yorik-network-confirm@9e7b2bcd-5c28-4094-aa4d-bb9e7fa636ed.service","start",True),
           ("yorik-network-switch@standalone.service","stop",False),
           ("yorik-network-rollback.service","start",False),
           ("yorik-web.service","start",False))
    for unit,account,allowed in ((SCH,"yorik-sch",True),(WEB,"yorik-web",False)):
        pid=int(properties(unit,"MainPID")["MainPID"])
        check(pid>0,"No live service process: "+unit)
        fd=os.pidfd_open(pid)
        try:
            fds=Gio.UnixFDList.new()
            handle=fds.append(fd)
            subject=("unix-process",{"pidfd":GLib.Variant("h",handle),
                                     "uid":GLib.Variant("i",pwd.getpwnam(account).pw_uid)})
            for worker,verb,permitted in cases:
                params=GLib.Variant("((sa{sv})sa{ss}us)",
                    (subject,"org.freedesktop.systemd1.manage-units",
                     {"unit":worker,"verb":verb},0,""))
                reply,_=bus.call_with_unix_fd_list_sync(
                    "org.freedesktop.PolicyKit1","/org/freedesktop/PolicyKit1/Authority",
                    "org.freedesktop.PolicyKit1.Authority","CheckAuthorization",
                    params,None,Gio.DBusCallFlags.NONE,5000,fds,None)
                authorized,_,_=reply.unpack()[0]
                check(authorized==(allowed and permitted),
                      "Unexpected Polkit decision: "+account+"/"+worker+"/"+verb)
            check(int(properties(unit,"MainPID")["MainPID"])==pid,
                  "Service process changed during Polkit verification: "+unit)
        finally:
            os.close(fd)
    print("SCH_NETWORK_POLKIT_SCOPE_PASS (no network request)",flush=True)

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("build",type=Path)
    args=parser.parse_args()
    check(os.getresuid()==(0,0,0),"Run with sudo");os.umask(0o022)
    build=args.build.resolve(strict=True);inventory=entries(build)
    check("CMAKE_HOME_DIRECTORY:INTERNAL="+str(ROOT/"core/sch") in
          (build/"sch/CMakeCache.txt").read_text().splitlines(),"Build source differs")
    registry=json.loads((ROOT/"contracts/command_registry.json").read_text())
    check(registry["registry_revision"]==7 and any(x["id"]=="network.profile" for x in registry["commands"]),
          "Unexpected Command Registry")
    check((build/"dist/index.html").is_file(),"Frontend not built")
    with tempfile.TemporaryDirectory(prefix="yorik-network-wire-") as work:
        proto=ROOT/"contracts/sch/v1/sch_command_v1.proto"
        command("/usr/bin/protoc","-I"+str(proto.parent),"-I"+str(ROOT/"contracts/ycl/v1"),
                "--python_out="+work,str(proto))
        check((Path(work)/BINDING.name).read_bytes()==(build/"py"/BINDING.name).read_bytes(),"Candidate binding differs")
    expected=baseline(inventory,build)
    print(json.dumps({"result":"NETWORK_ADMISSION_PREFLIGHT_PASS",
         "installed":{str(k):v for k,v in expected["installed"].items()}}),flush=True)
    with ExitStack() as stack:
        staged=stage(inventory,stack)
        with (JOURNAL/"lock").open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            check(baseline(inventory,build)==expected,"Baseline changed before stop")
            created=block()
            print("NETWORK_ADMISSION_MAINTENANCE_FENCED",flush=True)
            for u in STOP: ctl("stop",u)
            stopped(STOP,ACCOUNTS)
            check(observe(inventory,pre_exchange=True)==expected["installed"] and preserved()==expected["preserved"],
                  "Baseline changed after stop")
            for dest,(candidate,sha) in staged.items():
                if dest==DIST: exchange(dest,candidate)
                else: os.replace(candidate,dest)
                sync_parent(dest)
            check(observe(inventory)=={p:sha for p,(_,sha) in staged.items()} and
                  preserved()==expected["preserved"],"Exchange does not match staged release")
            unblock(created)
            ctl("start",SCH,SSM,LOGIC,VISION,WEB)
            after=operational()
            check(after["monitor"]==expected["identities"]["monitor"] and
                  after["sch"]["generation"]!=expected["identities"]["sch"]["generation"],"Core identity mismatch")
            state=wait_state(lambda x: storage_ready(x) and camera_ready(x))
            check(state["generation"]==expected["generation"],"SDH generation changed")
            for u in STOP:
                p=properties(u,"ActiveState","MainPID","DropInPaths")
                check(p["ActiveState"]=="active" and int(p["MainPID"])>0 and not p["DropInPaths"],"Service not ready: "+u)
            polkit_scope()
            check(preserved()==expected["preserved"],"Preserved state differs")
            idle_network()
            print(json.dumps({"result":"NETWORK_ADMISSION_RELEASE_READY","command_registry_revision":7,
                              "network_commands":False,"hardware_commands":False}),flush=True)

if __name__=="__main__":
    main()
