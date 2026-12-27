"""One coordinated Registry 8 -> 9 release; Command Registry 4 unchanged.

The exact accepted Core/Web baseline and the staged release are checked before
any stop. Only the diagnostic peripherals are added. No automatic rollback,
Network change, camera capture authority or data migration.
"""
import argparse
from contextlib import ExitStack
import fcntl
import grp
import json
import os
from pathlib import Path
import pwd
import re
import stat
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from update_registry6 import (CORE, CMD, SDH, SCH, MON, SSM, LOGIC, WEB, ALL,
                              UNITS, JOURNAL, sync, sync_parent, new_file,
                              trusted, check, match, copy, digest, exchange, ctl,
                              properties, idle_network, preflight)
from update_registry8 import (copy_candidate,
                              NEW_RUNTIME as OLD_RUNTIME, NEW_REGISTRY as OLD_REGISTRY,
                              COMMAND_REGISTRY, REGISTRIES)
from update_command_registry4 import installed_sha, stopped
from update_control_delivery import NEW_APP, NEW_SOURCE, operational
from common import blob, command, root_file, ENV, ENGINE, BASE, CREDENTIALS
from peripheral_runtime import (StorageConfig, vision_config, trusted_directory, SHARED_GROUPS,
                                ROOT as DATA, SPOOL, CONFIG, STORAGE_RUN, VISION_RUN,
                                RESERVE, UNSETTLED, SPOOL_BUDGET)

MARK = UNITS/".yorik-registry9-maintenance"
GATE = "90-yorik-registry9-maintenance.conf"
PRIOR_MARKS = tuple(UNITS/f".yorik-registry{rev}-maintenance" for rev in (5,6,7,8)) + (
    UNITS/".yorik-command-registry4-maintenance", UNITS/".yorik-control-delivery-maintenance")
STORAGE, VISION = "yorik-storage.service", "yorik-vision.service"
NEW_UNITS = (STORAGE, VISION)
STOP_ORDER = (WEB, LOGIC, SSM, MON, SCH, SDH)
ACCOUNTS = ("yorik-web","yorik-logic","yorik-ssm","yorik-monitor","yorik-sch","yorik-sdh")
NEW_ACCOUNTS = ("yorik-storage", "yorik-vision")
NEW_GROUPS = ("yorik-sdh-storage", "yorik-sdh-vision", *SHARED_GROUPS)
SYSUSERS = Path("/etc/sysusers.d/yorik-core.conf")
TMPFILES = Path("/etc/tmpfiles.d/yorik-core.conf")
NEW_REGISTRY = "ef85166a43bb441ad140036ba7a6edf4b0b170ab"
OLD_TRANSPORT = "8149b52c64c0c725235dd07bc698995bf35bf1aa"
OLD_DIST = "ed84f10557c75b046670755473a6fef26e33c2dbdd2675a971e235d3e54bb4b2"
OLD_BINARIES = {
    CORE/"bin/yorik_sdh":"c979171a4c277267eba3737d6da81fb69d32bc08f4e6128fe573a89a2017c2a7",
    CORE/"bin/yorik_system_monitor":"82c86be5d1e12d6e6e55528d8ec78f2ca54222279507be3ac1a656dbd3b9fd48",
    CORE/"bin/yorik_ssm":"bee7a0d902f9c217c84fc6d464da2896e5584b52844ed821bcf58dc067695030",
    CORE/"bin/yorik_robot_logic":"80019d3cb50076b2e30d53973420bc49c844ba9497c03b30d5fe7ee93d3cd57b",
}
SCH_DIGEST = "3456897e55d177ec55d3497195ea04d719abc75cfa38b011449d7fbd044af20e"
SCH_BINDING = "c1a927c8c65b50a3292c7f22b1c881f108be58d2ce1d633cc04a0d7c316cffb2"
APP, DIST = CMD/"web/backend/app", CMD/"web/frontend/dist"
NEW_IDS = {*(f"camera.cam{i:02}.status" for i in range(1,6)),
           "storage.service.status", "storage.service.capacity"}
# Install only imported runtime modules, not BENCH CLI tools, processing jobs
# or development documentation in either privileged runtime tree.
STORAGE_FILES = ("catalogue.py","client.py","protocol.py","publication.py","reader.py",
                 "recovery.py","runtime.py","service.py")
VISION_FILES = ("__init__.py","capture_authority.py","capture_contract.py","capture_execution.py",
                "capture_profiles.py","manager.py","preview_protocol.py","provider.py",
                "storage_capture.py","worker.py","worker_protocol.py",
                "providers/__init__.py","providers/picamera2.py")
PROTO = {name: ROOT/"contracts"/family/"v1"/(name+".proto") for family,name in (
    ("ycl","ycl_transport_v1"),("sdh","sdh_state_v1"),("sch","sch_command_v1"),
    ("vision","vision_worker_v1"),("storage","storage_service_v1"))}
BINDINGS = {name: name+"_pb2.py" for name in PROTO}
NEW = {CORE/"storage", CORE/"vision", CORE/"peripheral_runtime.py",
       CORE/"libraries/sdh/producer.py", CORE/"generated/storage_service_v1_pb2.py",
       *(UNITS/u for u in NEW_UNITS)}


def specs(build):
    return {
        CORE/"core_runtime.py":(HERE/"core_runtime.py",0o644),
        CORE/"peripheral_runtime.py":(HERE/"peripheral_runtime.py",0o644),
        CORE/"bin/yorik_sdh":(build/"monitor/sdh/yorik_sdh",0o755),
        CORE/"bin/yorik_system_monitor":(build/"monitor/yorik_system_monitor",0o755),
        CORE/"bin/yorik_ssm":(build/"ssm/yorik_ssm",0o755),
        CORE/"bin/yorik_robot_logic":(build/"logic/robot_logic_probe",0o755),
        CORE/"storage":(tuple(ROOT/"storage"/p for p in STORAGE_FILES),None),
        CORE/"vision":(tuple(ROOT/"vision"/p for p in VISION_FILES),None),
        CORE/"libraries/sdh/producer.py":(ROOT/"libraries/sdh/producer.py",0o644),
        **{p/"libraries/ycl/transport.py":(ROOT/"libraries/ycl/transport.py",0o644) for p in (CORE,CMD)},
        **{p/"generated/vision_worker_v1_pb2.py":(build/"py/vision_worker_v1_pb2.py",0o644) for p in (CORE,CMD)},
        CORE/"generated/storage_service_v1_pb2.py":(build/"py/storage_service_v1_pb2.py",0o644),
        APP:(ROOT/"web/backend/app",None), DIST:(build/"dist",None),
        **{p:(ROOT/"contracts/data_registry.json",0o644) for p in REGISTRIES},
        SYSUSERS:(HERE/"yorik-core.sysusers",0o644), TMPFILES:(HERE/"yorik-core.tmpfiles",0o644),
        **{UNITS/u:(ROOT/"deployment/systemd"/u,0o644) for u in NEW_UNITS},
    }


def policy_transition(old_raw,new_raw):
    check(blob(old_raw)==OLD_REGISTRY and blob(new_raw)==NEW_REGISTRY,"Unexpected Registry revision")
    old,new=json.loads(old_raw),json.loads(new_raw)
    check(old["registry_revision"]==8 and new["registry_revision"]==9,"Not Registry 8 -> 9")
    additions=[r for r in new["parameters"] if r["id"] in NEW_IDS]
    check(len(additions)==7 and {r["id"] for r in additions}==NEW_IDS,"Wrong diagnostic additions")
    old["registry_revision"]=9
    check(old=={**new,"parameters":[r for r in new["parameters"] if r["id"] not in NEW_IDS]},
          "Existing Data IDs changed")


def observe(entries, *, initial=False):
    result={}
    for path,(_,mode) in entries.items():
        trusted(path.parent)
        if initial and path in NEW:
            check(not os.path.lexists(path),"Unexpected new installation entry: "+str(path))
            result[str(path)]=None
        else:
            info=path.lstat()
            check(stat.S_ISDIR(info.st_mode) if mode is None else
                  stat.S_ISREG(info.st_mode) and stat.S_IMODE(info.st_mode)==mode,
                  "Unexpected installed artifact: "+str(path))
            result[str(path)]=digest(path,0)
    return result


def preserved():
    sources={CORE/name:HERE/name for name in ("ssm_runtime.py","logic_runtime.py")}
    sources.update({UNITS/u:ROOT/("deployment/sch" if u==SCH else "deployment/systemd")/u for u in ALL})
    for path,source in sources.items():
        match(path,blob(source.read_bytes()))
    for path,sha in NEW_SOURCE.items():
        match(path,sha)
    check(digest(CMD/"bin/yorik_sch",0)==SCH_DIGEST and
          digest(CMD/"generated/sch_command_v1_pb2.py",0)==SCH_BINDING,
          "Accepted Command Registry 4 release differs")
    files={str(p):digest(p,0) for p in (*sources,*NEW_SOURCE,CMD/"bin/yorik_sch",
                CMD/"generated/sch_command_v1_pb2.py",ENV,ENGINE,JOURNAL/"state.json",CREDENTIALS)}
    for prefix in (CORE,CMD):
        for name in ("ycl_transport_v1_pb2.py","sdh_state_v1_pb2.py",
                     "libraries/ycl/__init__.py","libraries/ycl/protocol.py","libraries/sdh/client.py"):
            p=prefix/(name if name.startswith("libraries/") else "generated/"+name)
            files[str(p)]=installed_sha(p,0o644)
    p=CORE/"libraries/sdh/lifecycle.py"
    files[str(p)]=installed_sha(p,0o644)
    # Network processes are not stopped or restarted by the registry exchange.
    network={u:properties(u,"ActiveState","MainPID") for u in BASE if u not in (SDH,MON)}
    check(all(v["ActiveState"]=="active" for v in network.values()),"Network not ready")
    return {"files":files,"network":network}


def local_preflight(device,uuid,camera):
    cfg=StorageConfig.parse({"data":str(DATA),"spool":str(SPOOL),"device":device,
                             "filesystem_uuid":uuid,"reserve_bytes":RESERVE,
                             "max_unsettled":UNSETTLED,"spool_budget_bytes":SPOOL_BUDGET})
    vision_config({"camera_id":"CAM01","provider_id":"picamera2","device_id":camera})
    cfg.verify_uuid()
    cfg.verify_volume(allow_missing=True)
    for path in (DATA,SPOOL,STORAGE_RUN,VISION_RUN,CONFIG/"storage.json",CONFIG/"vision.json",
                 Path("/run/yorik-core/ipc/storage"),Path("/run/yorik-core/ipc/vision"),
                 Path("/run/yorik-core/storage.json"),Path("/run/yorik-core/vision.json")):
        check(not os.path.lexists(path),"Existing peripheral path; preserve and inspect: "+str(path))
    if os.path.lexists(CONFIG):
        trusted_directory(CONFIG)
        check(CONFIG.stat().st_mode & 0o001,"Local config directory not traversable")
    for lookup,names in ((pwd.getpwnam,NEW_ACCOUNTS),(grp.getgrnam,NEW_GROUPS)):
        for name in names:
            try: lookup(name)
            except KeyError: pass
            else: raise RuntimeError("Unexpected pre-existing peripheral identity: "+name)
    check(grp.getgrnam("video").gr_gid!=grp.getgrnam("render").gr_gid,
          "Camera device groups absent or overlapping")


def baseline(entries, device, uuid, camera):
    check(not any(os.path.lexists(p) for p in (MARK,*PRIOR_MARKS)),
          "Incomplete prior maintenance; inspect before retry")
    preflight()
    idle_network()
    for unit in ALL:
        p=properties(unit,"FragmentPath","DropInPaths","ActiveState","MainPID","UnitFileState")
        check(p["FragmentPath"]==str(UNITS/unit) and not p["DropInPaths"] and
              p["ActiveState"]=="active" and int(p["MainPID"])>0 and
              p["UnitFileState"]==("static" if unit==MON else "enabled"),
              "Unexpected service baseline: "+unit)
    for unit in (*ALL,*NEW_UNITS):
        folder=UNITS/(unit+".d")
        if os.path.lexists(folder):
            trusted(folder)
            check(not list(folder.iterdir()),"Unexpected drop-in: "+str(folder))
    for unit in NEW_UNITS:
        check(properties(unit,"LoadState")["LoadState"]=="not-found","Existing peripheral unit")
    for path,sha in ((CORE/"core_runtime.py",OLD_RUNTIME),(SYSUSERS,"9e1160f881079ae8cf765a48a44de8a9888aaa66"),
                     (TMPFILES,"3a5db88e39e0b24ab778c2d0dd26c51807b4f386"),
                     *((p,OLD_REGISTRY) for p in REGISTRIES),
                     *((p/"libraries/ycl/transport.py",OLD_TRANSPORT) for p in (CORE,CMD))):
        match(path,sha)
    for p,sha in OLD_BINARIES.items():
        check(installed_sha(p,0o755)==sha,"Unexpected accepted binary: "+str(p))
    installed=observe(entries,initial=True)
    check(installed[str(APP)]==NEW_APP and installed[str(DIST)]==OLD_DIST,"Accepted Web release differs")
    check(installed[str(CORE/"generated/vision_worker_v1_pb2.py")]==
          installed[str(CMD/"generated/vision_worker_v1_pb2.py")],"Prior Vision bindings differ")
    local_preflight(device,uuid,camera)
    return {"installed":installed,"preserved":preserved(),"identities":operational()}


def build_checks(build,entries):
    policy_transition(REGISTRIES[0].read_bytes(),(ROOT/"contracts/data_registry.json").read_bytes())
    check(blob((ROOT/"contracts/command_registry.json").read_bytes())==COMMAND_REGISTRY,
          "Command Registry differs")
    for folder,source in (("monitor","system_monitor"),("ssm","ssm"),("logic","robot_logic")):
        check("CMAKE_HOME_DIRECTORY:INTERNAL="+str(ROOT/"core"/source) in
              (build/folder/"CMakeCache.txt").read_text().splitlines(),"Build source differs: "+folder)
    for path,(source,mode) in entries.items():
        if mode==0o755:
            info=source.lstat()
            check(stat.S_ISREG(info.st_mode) and info.st_size>0 and info.st_mode&0o111,
                  "Invalid native candidate: "+str(path))
    index=(build/"dist/index.html").read_text()
    assets=re.findall(r'["\x27](/assets/[A-Za-z0-9._-]+\.(?:js|css))["\x27]',index)
    check(any(a.endswith(".js") for a in assets) and any(a.endswith(".css") for a in assets)
          and all((build/"dist"/a[1:]).is_file() for a in assets),"Incomplete Web production build")
    # Regenerate from current approved contracts. Never execute built binaries
    # or import candidate generated modules under privileged credentials.
    with tempfile.TemporaryDirectory(prefix="yorik-registry9-wire-") as tmp:
        includes=["-I"+str(p.parent) for p in PROTO.values()]
        command("/usr/bin/protoc",*includes,"--python_out="+tmp,*(str(p) for p in PROTO.values()))
        for family,name in BINDINGS.items():
            raw=(Path(tmp)/name).read_bytes()
            check(raw==(build/"py"/name).read_bytes(),"Candidate binding differs: "+name)
            if family in ("ycl_transport_v1","sdh_state_v1","sch_command_v1"):
                prefixes=(CMD,) if family=="sch_command_v1" else (CORE,CMD)
                for prefix in prefixes:
                    root_file(prefix/"generated"/name)
                    check(raw==(prefix/"generated"/name).read_bytes(),"Preserved wire binding differs: "+name)


def copy_release(path,source,mode,target):
    if isinstance(source,tuple):
        target.mkdir(mode=0o755)
        for file in source:
            copy(file,target/file.relative_to(ROOT/path.name))
    else:
        copy_candidate(source,target,mode)


def stage_all(entries,stack):
    staged={}
    for path,(source,mode) in entries.items():
        trusted(path.parent)
        target=Path(stack.enter_context(tempfile.TemporaryDirectory(prefix=".registry9-",dir=path.parent)))/"release"
        copy_release(path,source,mode,target)
        sync(target)
        staged[path]=(target,digest(target,0))
    check(staged[REGISTRIES[0]][0].read_bytes()==staged[REGISTRIES[1]][0].read_bytes(),
          "Staged Registry copies differ")
    policy_transition(REGISTRIES[0].read_bytes(),staged[REGISTRIES[0]][0].read_bytes())
    return staged


def gate_paths():
    return [UNITS/(unit+".d")/GATE for unit in (*ALL,*NEW_UNITS)]


def block_start():
    new_file(MARK,"Registry 9 migration in progress; inspect before recovery\n")
    created=[]
    for path in gate_paths():
        if not path.parent.exists():
            path.parent.mkdir(mode=0o755)
            sync_parent(path.parent)
            created.append(path.parent)
        trusted(path.parent)
        new_file(path,"[Unit]\nConditionPathExists=!"+str(MARK)+"\n")
    ctl("daemon-reload")
    for unit,path in zip(ALL,gate_paths()):
        check(properties(unit,"DropInPaths")["DropInPaths"]==str(path),"Fence not loaded: "+unit)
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


def verify_release(entries,candidate,expected):
    check(observe(entries)==candidate,"Installed release differs")
    check(preserved()==expected["preserved"],"Preserved artifact/Network changed")
    for p in REGISTRIES:
        match(p,NEW_REGISTRY)
    idle_network()


def exchange_release(entries,expected,staged,device,uuid,camera):
    check(staged.keys()==entries.keys(),"Incomplete staged release")
    candidate={str(p):sha for p,(_,sha) in staged.items()}
    created=block_start()
    print("REGISTRY9_MAINTENANCE_FENCED",flush=True)
    ctl("stop",*STOP_ORDER)
    stopped(STOP_ORDER,ACCOUNTS)
    check(observe(entries,initial=True)==expected["installed"] and
          preserved()==expected["preserved"],"Installed baseline changed after stop")
    local_preflight(device,uuid,camera)
    for path,(target,sha) in staged.items():
        if entries[path][1] is None and path not in NEW:
            exchange(path,target)
        else:
            os.replace(target,path)
        sync_parent(path)
        check(digest(path,0)==sha,"Replacement digest mismatch: "+str(path))
    verify_release(entries,candidate,expected)
    command("systemd-sysusers",str(SYSUSERS))
    command("systemd-tmpfiles","--create",str(TMPFILES))
    for script in ("core_runtime.py","ssm_runtime.py","logic_runtime.py"):
        command("/usr/bin/python3","-I","-B",str(CORE/script),"check-layout")
    command("/usr/bin/python3","-I","-B",str(CORE/"peripheral_runtime.py"),"configure",device,uuid,camera)
    ctl("daemon-reload")
    for unit,path in zip((*ALL,*NEW_UNITS),gate_paths()):
        check(properties(unit,"DropInPaths")["DropInPaths"]==str(path),"Fence not loaded: "+unit)
    command("systemd-analyze","verify",*(str(UNITS/u) for u in NEW_UNITS))
    ctl("enable",*NEW_UNITS)
    verify_release(entries,candidate,expected)
    unblock_start(created)
    print("REGISTRY9_RELEASE_EXCHANGED",flush=True)
    ctl("start",SDH,SCH,MON,SSM,LOGIC,WEB)
    after=operational()
    check(after["monitor"]["generation"]!=expected["identities"]["monitor"]["generation"] and
          after["sch"]["generation"]!=expected["identities"]["sch"]["generation"] and
          all(after[n]["epoch"]!=expected["identities"][n]["epoch"] for n in ("ssm","logic")),
          "Fresh Core grants not confirmed")
    ctl("start",*NEW_UNITS)
    for unit in (*ALL,*NEW_UNITS):
        state=properties(unit,"ActiveState","MainPID","DropInPaths")
        check(state["ActiveState"]=="active" and int(state["MainPID"])>0 and
              not state["DropInPaths"],"Service not active: "+unit)
    for unit in NEW_UNITS:
        check(properties(unit,"UnitFileState")["UnitFileState"]=="enabled","Peripheral not enabled: "+unit)
    for principal in ("storage","vision"):
        command("/usr/bin/python3","-I","-B",str(CORE/"peripheral_runtime.py"),principal,"ready")
    verify_release(entries,candidate,expected)
    print(json.dumps({"result":"REGISTRY9_DIAGNOSTIC_RELEASE_READY",
                      "data_registry_revision":9,"command_registry_revision":4,
                      "installed":candidate,"identities":after,
                      "physical_execution_enabled":False,"hardware_capture_commands":False}),flush=True)


def peripheral_state():
    return json.loads(command("/usr/bin/python3","-I","-B",
                              str(CORE/"peripheral_runtime.py"),"inspect"))


def wait_state(predicate, seconds=15):
    end=time.monotonic()+seconds
    last=None
    while time.monotonic()<end:
        try:
            last=peripheral_state()
            if predicate(last):
                return last
        except (RuntimeError,subprocess.CalledProcessError):
            pass
        time.sleep(.2)
    raise RuntimeError("Peripheral evidence deadline: "+str(last)[:1800])


def storage_ready(state):
    records=state["records"]
    status,capacity=(records[k] for k in ("storage.service.status","storage.service.capacity"))
    return (state["active"]["storage"] and status["validity"]==capacity["validity"]=="VALID"
            and status["value"]["state"]=="READY" and status["value"]["writer_ready"] is True
            and status["value"]["writable"] is True and capacity["value"]["reserve_bytes"]>=RESERVE
            and capacity["value"]["admissible_bytes"]>0)


def camera_ready(state):
    camera=state["records"]["camera.cam01.status"]
    return (state["active"]["vision"] and camera["validity"]=="VALID"
            and camera["value"]["state"]=="READY" and camera["value"]["owns_device"] is True
            and camera["value"]["preview_state"]=="STREAMING"
            and camera["value"]["capture_ready"] is False)


def preview_probe(expect_storage):
    """Read two real fresh JPEGs, no file, exposure request or new camera owner.

    Child has the Vision UID and read IPC group, not video/render access.
    The existing private status endpoint supplies the worker generation.
    """
    user=pwd.getpwnam("yorik-vision")
    storage_uid=pwd.getpwnam("yorik-storage").pw_uid
    read_gid=grp.getgrnam("yorik-storage-read").gr_gid
    preview_gid=grp.getgrnam("yorik-vision-preview").gr_gid
    script=r"""
import json, os, sys, time
from uuid import uuid4
sys.path[:0]=["/usr/local/libexec/yorik-core","/usr/local/libexec/yorik-core/generated"]
import vision_worker_v1_pb2 as wire
import ycl_transport_v1_pb2 as ycl
from vision.worker_protocol import VisionClient
from vision.preview_protocol import make_preview_request, validate_preview_reply, PREVIEW_WIRE_BYTES
from libraries.ycl.transport import LocalDealer, SharedAccess
from storage.client import StorageClient
assert not os.access("/srv/yorik-data",os.X_OK)
assert not os.access("/run/yorik-core/ipc/admin",os.X_OK)
assert not os.access("/run/yorik-sch/logic",os.X_OK)
status=VisionClient("/run/yorik-vision/control/worker.sock")
try:
    state=status.status()
    assert state.header.result==ycl.OK and state.status.camera_id=="CAM01"
    assert state.status.independent_storage and state.status.owns_device
    assert state.status.capture_activity==wire.CAPTURE_ACTIVITY_DISABLED
    expected=state.header.worker_generation
finally:
    status.close()
if sys.argv[3]=="1":
    with StorageClient("/run/yorik-storage/read",
                        read_access=SharedAccess(int(sys.argv[1]),int(sys.argv[2])),
                        read_only=True) as storage:
        assert storage.status()["writer_ready"] is True
        assert not os.path.lexists("/run/yorik-storage/read/write.sock")
source=str(uuid4())
with LocalDealer("/run/yorik-vision/preview/preview.sock",hwm=1,
                 max_message_bytes=PREVIEW_WIRE_BYTES,
                 access=SharedAccess(os.getuid(),int(sys.argv[4]))) as peer:
    frames=[]
    known=None
    end=time.monotonic()+5
    while len(frames)<2 and time.monotonic()<end:
        request=make_preview_request(source,expected,"CAM01",known=known)
        reply=validate_preview_reply(peer.exchange(request.SerializeToString()),request)
        assert reply.header.result==ycl.OK
        o=reply.observation
        if o.availability==wire.PREVIEW_FRAME:
            known=(o.generation,o.sequence)
            frames.append({"sequence":o.sequence,"width":o.width,"height":o.height,
                           "bytes":len(o.jpeg),"age_ms":(time.monotonic_ns()-o.published_monotonic_ns)/1e6})
        else: time.sleep(.05)
    assert len(frames)==2 and frames[1]["sequence"]>frames[0]["sequence"]
    print(json.dumps({"worker_generation":expected,"preview_generation":known[0],"frames":frames}))
"""
    result=subprocess.run(["/usr/bin/python3","-I","-B","-c",script,str(storage_uid),str(read_gid),
                           str(int(expect_storage)),str(preview_gid)],user=user.pw_uid,group=user.pw_gid,
                          extra_groups=[read_gid,preview_gid],cwd="/",env={"PATH":"/usr/bin:/bin","LC_ALL":"C"},
                          capture_output=True,text=True,timeout=12)
    check(result.returncode==0, "CAM01 preview probe failed: "+result.stderr[-1600:])
    return json.loads(result.stdout)


def accept_live():
    """One bounded C7 installed diagnostic slice: independent stop/start.

    All exposure/mission admission stays disabled. Restore optional service on
    controlled failure; no restart of Core or modification of Network.
    """
    idle_network()
    before=wait_state(lambda s: storage_ready(s) and camera_ready(s))
    before_core=operational()
    stable={u:properties(u,"MainPID","ActiveState") for u in ALL}
    network=preserved()
    # specs supplies the installed paths/modes; no build is read here.
    inventory=observe(specs(Path("/unused")))
    first=preview_probe(True)
    print("CAM01_REAL_PREVIEW_PASS",json.dumps(first),flush=True)
    for stopped_unit,principal,other in ((STORAGE,"storage",VISION),(VISION,"vision",STORAGE)):
        other_before=properties(other,"MainPID","ActiveState")
        try:
            ctl("stop",stopped_unit)
            def lost(s):
                keys=("storage.service.status","storage.service.capacity") if principal=="storage" else ("camera.cam01.status",)
                return (not s["active"][principal] and all(s["records"][k]["validity"]!="VALID" for k in keys)
                        and (camera_ready(s) if principal=="storage" else storage_ready(s)))
            absent=wait_state(lost)
            check(absent["generation"]==before["generation"],"Independent stop changed SDH")
            if principal=="storage":
                during=preview_probe(False)
                check(during["worker_generation"]==first["worker_generation"] and
                      during["preview_generation"]==first["preview_generation"],"Storage stop restarted preview")
        finally:
            ctl("start",stopped_unit)
        restored=wait_state(lambda s: storage_ready(s) and camera_ready(s))
        key="storage.service.status" if principal=="storage" else "camera.cam01.status"
        check(restored["records"][key]["epoch"]!=before["records"][key]["epoch"],
              "No new peripheral source epoch")
        check(properties(other,"MainPID","ActiveState")==other_before,"Unrelated peripheral restarted")
        print(principal.upper()+"_INDEPENDENT_STOP_RESTART_PASS",flush=True)
        before=restored
    second=preview_probe(True)
    check(second["worker_generation"]!=first["worker_generation"],"Vision worker generation reused")
    check(all(properties(u,"MainPID","ActiveState")==state for u,state in stable.items())
          and operational()==before_core and preserved()==network
          and observe(specs(Path("/unused")))==inventory,"Core, release or Network changed during peripheral test")
    check(not os.path.lexists(STORAGE_RUN/"read/write.sock"),"Unexpected Storage write endpoint")
    print(json.dumps({"result":"REGISTRY9_LIVE_DIAGNOSTIC_PASS","physical_execution_enabled":False,
                      "hardware_capture_commands":False,"storage":before["records"]["storage.service.capacity"],
                      "preview":second,"cold_boot_tested":False}),flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build",type=Path)
    parser.add_argument("device")
    parser.add_argument("uuid")
    parser.add_argument("camera")
    actions=parser.add_mutually_exclusive_group()
    actions.add_argument("--inspect",action="store_true")
    actions.add_argument("--accept",action="store_true")
    args=parser.parse_args()
    check(os.getresuid()==(0,0,0),"Run with sudo")
    os.umask(0o022)
    if args.accept:
        check(not os.path.lexists(MARK),"Incomplete maintenance")
        accept_live()
        return
    build=args.build.resolve(strict=True)
    entries=specs(build)
    expected=baseline(entries,args.device,args.uuid,args.camera)
    build_checks(build,entries)
    if args.inspect:
        print(json.dumps(expected,sort_keys=True))
        return
    with ExitStack() as stack:
        staged=stage_all(entries,stack)
        with (JOURNAL/"lock").open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            check(baseline(entries,args.device,args.uuid,args.camera)==expected,"Baseline changed before stop")
            exchange_release(entries,expected,staged,args.device,args.uuid,args.camera)


if __name__=="__main__":
    try:
        main()
    except Exception as error:
        print("REGISTRY9_UPDATE_FAILED:",type(error).__name__,str(error),file=sys.stderr)
        if os.path.lexists(MARK):
            print("Maintenance start fence retained; inspect rather than retry.",file=sys.stderr)
        sys.exit(1)
