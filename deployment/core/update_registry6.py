"""One-time coordinated Rev.5 -> Rev.6 operational release; no legacy fallback.

All code is staged before stopping services. Persistent temporary systemd
conditions block mixed-generation boot/start during the exchange. No credentials,
network profiles, deps, archive or user checkout are replaced.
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
sys.path.insert(0, str(ROOT/"deployment/sch"))
from common import (check, trusted, root_file, match, tree, copy, ctl, properties,
                    idle_network, JOURNAL, UNITS, WEB, SCH)
from update_web import preflight, digest, exchange, sync_tree

CORE = Path("/usr/local/libexec/yorik-core")
CMD = Path("/usr/local/libexec/yorik-sch")
SDH, MON, SSM = "yorik-sdh.service", "yorik-system-monitor.service", "yorik-ssm.service"
LOGIC = "yorik-robot-logic.service"
OLD = (WEB, SSM, MON, SCH, SDH)
ALL = (*OLD, LOGIC)
MARK = UNITS/".yorik-registry6-maintenance"
GATE = "90-yorik-registry6-maintenance.conf"

# Exact previous trusted code/configuration revisions, before any mutation.
OLD_BLOBS = {
    CORE/"core_runtime.py":"1060358b2dc09b7134745b7265f9d09a18954422",
    CORE/"ssm_runtime.py":"39dd198365090926c48e261c50481a492bb81cbc",
    CMD/"runtime.py":"ea469cd6c817021f40e63efe72b7b2d2a45850eb",
    UNITS/SDH:"6cddd5d4fee8cb810c4aa47ab56b0e7b3f15b549",
    UNITS/SCH:"cd24d9ee80d2af8b822dccdf202623cf1e622de8",
    UNITS/SSM:"f301a3fcb6571b1235b432530105392306b8a0f2",
    UNITS/MON:"c319cad114cddf575637cc0b6f4d46e770369665",
    UNITS/WEB:"f5f7f5209d87560cfb643ea10f64148aeff7267b",
    Path("/etc/sysusers.d/yorik-core.conf"):"a7dcb84579f1104b69d4c868f8137ab22ed1b797",
    Path("/etc/tmpfiles.d/yorik-core.conf"):"5fbd8eb6cf3477cf5cca9640c4e7d1081d13d4c9",
    Path("/etc/sysusers.d/yorik-sch.conf"):"b0563ab01a3e3458d8ad20a6270f33913ff55e19",
    Path("/etc/tmpfiles.d/yorik-sch.conf"):"d9909bebf07da0ccc42e89d27e5c681a21c69b45",
}
NEW = {CORE/"bin/yorik_robot_logic", CORE/"logic_runtime.py", UNITS/LOGIC}


def specs(sch, ssm, monitor, logic, generated, dist):
    """Fixed inventory, no arbitrary privileged destination or credential."""
    result = {
        CORE/"core_runtime.py":(HERE/"core_runtime.py",0o644),
        CORE/"ssm_runtime.py":(HERE/"ssm_runtime.py",0o644),
        CORE/"logic_runtime.py":(HERE/"logic_runtime.py",0o644),
        CORE/"bin/yorik_robot_logic":(logic/"robot_logic_probe",0o755),
        CORE/"bin/yorik_sdh":(monitor/"sdh/yorik_sdh",0o755),
        CORE/"bin/yorik_system_monitor":(monitor/"yorik_system_monitor",0o755),
        CORE/"bin/yorik_ssm":(ssm/"yorik_ssm",0o755),
        CORE/"data_registry.json":(ROOT/"contracts/data_registry.json",0o644),
        CMD/"runtime.py":(ROOT/"deployment/sch/runtime.py",0o644),
        CMD/"bin/yorik_sch":(sch/"yorik_sch",0o755),
        CMD/"contracts/data_registry.json":(ROOT/"contracts/data_registry.json",0o644),
        CMD/"libraries/sch/client.py":(ROOT/"libraries/sch/client.py",0o644),
        CMD/"web/backend/app":(ROOT/"web/backend/app",None),
        CMD/"web/frontend/dist":(dist,None),
        UNITS/SDH:(ROOT/"deployment/systemd"/SDH,0o644),
        UNITS/SCH:(ROOT/"deployment/sch"/SCH,0o644),
        UNITS/SSM:(ROOT/"deployment/systemd"/SSM,0o644),
        UNITS/LOGIC:(ROOT/"deployment/systemd"/LOGIC,0o644),
        Path("/etc/sysusers.d/yorik-core.conf"):(HERE/"yorik-core.sysusers",0o644),
        Path("/etc/tmpfiles.d/yorik-core.conf"):(HERE/"yorik-core.tmpfiles",0o644),
        Path("/etc/sysusers.d/yorik-sch.conf"):(ROOT/"deployment/sch/yorik-sch.sysusers",0o644),
        Path("/etc/tmpfiles.d/yorik-sch.conf"):(ROOT/"deployment/sch/yorik-sch.tmpfiles",0o644),
    }
    for install in (CORE,CMD):
        for name in ("ycl_transport_v1_pb2.py","sdh_state_v1_pb2.py","vision_worker_v1_pb2.py"):
            result[install/"generated"/name] = (generated/name,0o644)
        for name in ("ycl/__init__.py","ycl/protocol.py","ycl/transport.py","sdh/client.py"):
            result[install/"libraries"/name] = (ROOT/"libraries"/name,0o644)
    result[CORE/"libraries/sdh/lifecycle.py"] = (ROOT/"libraries/sdh/lifecycle.py",0o644)
    result[CMD/"generated/sch_command_v1_pb2.py"] = (generated/"sch_command_v1_pb2.py",0o644)
    return result


def exists(path):
    return os.path.lexists(path)


def observe(targets):
    result = {}
    for path in sorted(targets):
        trusted(path.parent)
        if path in NEW and not exists(path):
            result[str(path)] = None
        else:
            info = path.lstat()
            mode = targets[path][1]
            check(stat.S_ISDIR(info.st_mode) if mode is None else
                  stat.S_ISREG(info.st_mode) and stat.S_IMODE(info.st_mode)==mode,
                  "Unexpected installed type/mode: "+str(path))
            result[str(path)] = digest(path,0)
    return result


def baseline(targets):
    check(not exists(MARK), "Previous maintenance incomplete; do not retry")
    for path, sha in OLD_BLOBS.items():
        match(path, sha)
    for path in NEW:
        check(not exists(path), "Unexpected new installation entry: "+str(path))
    check(properties(LOGIC,"LoadState")["LoadState"]=="not-found","Existing Robot Logic unit")
    import grp
    import pwd
    for name in ("yorik-sdh-logic","yorik-sch-logic"):
        try:
            grp.getgrnam(name)
        except KeyError:
            pass
        else:
            raise RuntimeError("Existing unrelated group: "+name)
    try:
        pwd.getpwnam("yorik-logic")
    except KeyError:
        pass
    else:
        raise RuntimeError("Existing unrelated Robot Logic account")
    for path in (Path("/run/yorik-core/ipc/logic"),Path("/run/yorik-sch/logic"),Path("/run/yorik-core/logic.json")):
        check(not exists(path),"Existing Robot Logic runtime path: "+str(path))
    a,b = (CORE/"data_registry.json",CMD/"contracts/data_registry.json")
    root_file(a)
    root_file(b)
    check(a.read_bytes()==b.read_bytes() and json.loads(a.read_bytes())["registry_revision"]==5,
          "Installed registry not common revision 5")
    preflight()
    for unit in OLD:
        p = properties(unit,"FragmentPath","DropInPaths","ActiveState","MainPID")
        check(p["FragmentPath"]==str(UNITS/unit) and not p["DropInPaths"]
              and p["ActiveState"]=="active" and int(p["MainPID"])>0,
              "Unexpected installed unit: "+unit)
    for unit in ALL:
        folder=UNITS/(unit+".d")
        if exists(folder):
            trusted(folder)
            check(not list(folder.iterdir()),"Unexpected drop-in directory: "+str(folder))
    return observe(targets)


def sync(path):
    if path.is_dir():
        sync_tree(path)
    else:
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def sync_parent(path):
    fd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def new_file(path, content):
    with path.open("x") as f:
        f.write(content)
        f.flush()
        os.fsync(f.fileno())
    path.chmod(0o644)
    sync_parent(path)


def stage_all(entries, stack):
    staged={}
    for path,(source,mode) in entries.items():
        trusted(path.parent)
        destination=Path(stack.enter_context(tempfile.TemporaryDirectory(
            prefix=".registry6-",dir=path.parent)))/"release"
        if mode is None:
            tree(source,destination)
            check(any(destination.iterdir()),"Empty staged directory")
        else:
            copy(source,destination,mode)
            check(destination.stat().st_size>0,"Empty staged file")
        sync(destination)
        staged[path]=(destination,digest(destination,0))
    registries = [staged[p][0].read_bytes() for p in (CORE/"data_registry.json",CMD/"contracts/data_registry.json")]
    check(registries[0]==registries[1] and json.loads(registries[0])["registry_revision"]==6,
          "Staged registries must share revision 6")
    check((staged[CMD/"web/frontend/dist"][0]/"index.html").is_file()
          and (staged[CMD/"web/frontend/dist"][0]/"assets").is_dir(),"Production build required")
    return staged


def gate_paths():
    return [UNITS/(unit+".d")/GATE for unit in ALL]


def block_start():
    # The marker is persistent across reboot. It is not a permanent new service.
    new_file(MARK,"Registry 6 migration in progress; inspect before recovery\n")
    for path in gate_paths():
        if not exists(path.parent):
            path.parent.mkdir(mode=0o755)
            sync_parent(path.parent)
        trusted(path.parent)
        new_file(path,"[Unit]\nConditionPathExists=!"+str(MARK)+"\n")
    ctl("daemon-reload")
    for unit,path in zip(ALL,gate_paths()):
        # New unit may not yet be installed, but the drop-in must exist.
        if unit!=LOGIC:
            check(str(path) in properties(unit,"DropInPaths")["DropInPaths"],
                  "Maintenance gate not loaded: "+unit)


def unblock_start():
    # Only after all exchanges, account/config checks and unit verification.
    for path in gate_paths():
        root_file(path)
        path.unlink()
        sync_parent(path)
        path.parent.rmdir()  # preflight required no other entries
        sync_parent(path.parent)
    MARK.unlink()
    sync_parent(MARK)
    ctl("daemon-reload")


def apply(entries, expected):
    check(baseline(entries)==expected,"Explicit installed baseline mismatch")
    os.umask(0o022)
    with ExitStack() as stack:
        staged=stage_all(entries,stack)
        with (JOURNAL/"lock").open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            idle_network()
            check(baseline(entries)==expected,"Installed baseline changed before stop")
            block_start()
            print("REGISTRY6_MAINTENANCE_FENCED",flush=True)
            ctl("stop",*OLD)
            for unit in OLD:
                check(properties(unit,"ActiveState","MainPID")=={"ActiveState":"inactive","MainPID":"0"},
                      "Service not stopped: "+unit)
            # Old hooks must have terminated; no live actor may observe mixed files.
            import pwd
            from runtime import no_process
            for name in ("yorik-web","yorik-sch","yorik-monitor","yorik-sdh","yorik-ssm"):
                no_process(pwd.getpwnam(name).pw_uid)
            check(observe(entries)==expected,"Installed baseline changed after stop")
            for path,(candidate,dgst) in staged.items():
                if exists(path) and candidate.is_dir():
                    exchange(path,candidate)
                else:
                    os.replace(candidate,path)
                sync_parent(path)
                check(digest(path,0)==dgst,"Installed release mismatch: "+str(path))
            from common import command
            for path in ("/etc/sysusers.d/yorik-core.conf","/etc/sysusers.d/yorik-sch.conf"):
                command("systemd-sysusers",path)
            for path in ("/etc/tmpfiles.d/yorik-core.conf","/etc/tmpfiles.d/yorik-sch.conf"):
                command("systemd-tmpfiles","--create",path)
            command("/usr/bin/python3","-I","-B",str(CORE/"ssm_runtime.py"),"check-layout")
            command("/usr/bin/python3","-I","-B",str(CORE/"logic_runtime.py"),"check-layout")
            command("systemd-analyze","verify",*(str(UNITS/u) for u in ALL))
            ctl("daemon-reload")
            ctl("enable",LOGIC)
            unblock_start()
            print("REGISTRY6_RELEASE_EXCHANGED",flush=True)
        ctl("start",SDH,SCH,MON,SSM,LOGIC,WEB)
        for unit in ALL:
            check(ctl("is-active",unit)=="active","Service not ready: "+unit)
        result=json.loads(command("/usr/bin/python3","-I","-B",str(CORE/"ssm_runtime.py"),"inspect"))
        check(result["physical_execution_allowed"] is False and result["sch_ack"] is True,
              "SSM operational restriction missing")
        logic=json.loads(command("/usr/bin/python3","-I","-B",str(CORE/"logic_runtime.py"),"inspect"))
        print(json.dumps({"result":"REGISTRY6_OPERATIONAL_READY","registry_revision":6,"logic":logic,
                          "ssm":result,"hardware_commands":False}),flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="action",required=True)
    sub.add_parser("inspect")
    release=sub.add_parser("apply")
    release.add_argument("baseline",type=Path)
    for item in ("sch","ssm","monitor","logic","generated","dist"):
        release.add_argument(item,type=Path)
    args=parser.parse_args()
    check(os.getresuid()==(0,0,0),"Run with sudo")
    if args.action=="inspect":
        # No source paths accessed: only installed fixed inventory is read.
        entries=specs(*(Path("/") for _ in range(6)))
        print(json.dumps(baseline(entries),sort_keys=True))
    else:
        entries=specs(*(getattr(args,x).resolve(strict=True)
                        for x in ("sch","ssm","monitor","logic","generated","dist")))
        expected=json.loads(args.baseline.read_text())
        apply(entries,expected)


if __name__=="__main__":
    try:
        main()
    except Exception as error:
        print("REGISTRY6_UPDATE_FAILED:",type(error).__name__,str(error),file=sys.stderr)
        if exists(MARK):
            print("Maintenance start fence retained; inspect before any service start or retry.",file=sys.stderr)
        sys.exit(1)
