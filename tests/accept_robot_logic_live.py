"""Actual native LIVE Robot Logic, SDH and SCH under disposable Linux identities.

Root is the supervisor; no installed units, camera, storage or fake Mission.
Only the real logical FSM is exercised. No operational services are modified.
"""
import argparse
from contextlib import ExitStack
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import time

import accept_sch_ipc as sch
from accept_sdh_authority import unused_ids
from accept_sch_ownership import WebPeer
from accept_system_monitor import REV, IDS, record
from libraries.sdh.client import SnapshotClient
from libraries.sdh.lifecycle import LifecycleClient
from libraries.sch.client import LogicLifecycleClient
from libraries.ycl.transport import SharedAccess

wire = sch.wire


class LivePeer(WebPeer):
    def exchange(self, req):
        reply = wire.Reply.FromString(self.dealer.exchange(req.SerializeToString(), 1500))
        sch.validate_reply_header(reply.header, req.header)
        if reply.header.result == sch.ycl_wire.OK:
            sch.check(reply.namespace_id == "LIVE" and not reply.error_code, "LIVE namespace")
        else:
            sch.check(not reply.WhichOneof("payload") and not reply.namespace_id, "protocol denial")
        return reply


def until(predicate, seconds=6):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        result = predicate()
        if result:
            return result
        time.sleep(.025)
    raise AssertionError("readiness deadline")


def directory(path, uid, gid, mode):
    path.mkdir()
    os.chown(path, uid, gid)
    path.chmod(mode)


def launch(stack, binary, args, uid, gid, extra=()):
    child = subprocess.Popen([str(binary), *map(str,args)], user=uid, group=gid,
                             extra_groups=extra, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True)
    def cleanup():
        if child.poll() is None:
            child.terminate()
        try:
            out, err = child.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
            out, err = child.communicate()
        print(out.strip(), err.strip(), flush=True)
    stack.callback(cleanup)
    return child


def bound(child, paths):
    until(lambda: child.poll() is None and all(p.is_socket() for p in paths))


def scenario(args):
    with ExitStack() as stack:
        root = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="yr-live-",dir="/run")))
        stage = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="yr-live-bin-",dir="/var/tmp")))
        root.chmod(0o755)
        stage.chmod(0o755)
        sd, sc, lu, rd, sa, sy, ss, lw, wa, ca, cs, lc = unused_ids(12)
        sdroot, scroot = root/"sd", root/"sc"
        directory(sdroot,0,0,0o755)
        directory(scroot,0,0,0o755)
        for name,gid in (("read",rd),("admin",sa),("system",sy),("safety",ss),("logic",lw)):
            directory(sdroot/name,sd,gid,0o2750)
        for name,gid in (("web",wa),("admin",ca),("safety",cs),("logic",lc)):
            directory(scroot/name,sc,gid,0o2750)
        directory(scroot/"private",sc,sc,0o700)
        for name in ("sdh","sch","logic"):
            shutil.copyfile(getattr(args,name),stage/name)
            (stage/name).chmod(0o755)
        admin_id=sch.uuid()
        sdp=launch(stack,stage/"sdh",["--local",sdroot,rd,sa,sy,ss,lw],sd,sd)
        scp=launch(stack,stage/"sch",["--operational-logic",scroot,wa,ca,admin_id,cs,lc],sc,sc)
        bound(sdp,[sdroot/"admin/lifecycle.sock",sdroot/"read/snapshot.sock",sdroot/"logic/receiver.sock"])
        bound(scp,[scroot/"admin/lifecycle.sock",scroot/"web/cmd.sock",scroot/"logic/exec.sock"])
        def denied_by_kernel(uid,gid,groups,paths):
            code = """import socket,sys
for path in sys.argv[1:]:
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as peer:
        peer.settimeout(.5)
        try:
            peer.connect(path)
        except PermissionError:
            continue
        raise SystemExit("forbidden capability reachable: "+path)
"""
            subprocess.run(["/usr/bin/python3","-I","-S","-B","-c",code,*map(str,paths)],
                           user=uid,group=gid,extra_groups=groups,check=True,timeout=5)
        denied_by_kernel(lu,lw,(lc,),[scroot/"admin/lifecycle.sock",scroot/"web/cmd.sock",
                                      sdroot/"admin/lifecycle.sock"])
        denied_by_kernel(wa,wa,(),[scroot/"logic/exec.sock",sdroot/"logic/receiver.sock"])
        print("LOGIC_DISTINCT_KERNEL_CAPABILITIES PASS")
        admin=LivePeer(scroot/"admin/lifecycle.sock",admin_id,sc,ca)
        stack.callback(admin.close)
        admin.health()
        a=admin.call("adapter_lifecycle",wire.AdapterLifecycle(action=wire.ADAPTER_ACTIVATE)).adapter_status
        cmd=LivePeer(scroot/"web/cmd.sock",a.adapter_instance,sc,wa)
        stack.callback(cmd.close)
        cmd.health()
        ref=tuple(sch.uuid() for _ in range(4))
        cmd.register(ref,wire.INSPECTOR)
        cmd.event(wire.BIND,ref)
        held=cmd.event(wire.SYNCHRONIZE,ref)
        sch.check(held.logical_authority and held.state==wire.HELD,"actual logical authority")
        heartbeat=0
        def keepalive():
            nonlocal heartbeat
            heartbeat+=1
            cmd.event(wire.HEARTBEAT,ref,heartbeat_sequence=heartbeat)
        logicadmin=LogicLifecycleClient(scroot/"admin/lifecycle.sock",admin_id,SharedAccess(sc,ca))
        sdadmin=LifecycleClient(sdroot,REV,SharedAccess(sd,sa))
        reader=stack.enter_context(SnapshotClient(sdroot,REV,IDS,access=SharedAccess(sd,rd)))
        def program(instance,action,revision):
            deadline=time.monotonic_ns()+4_000_000_000
            return wire.Submit(request_id=sch.request_id(cmd.generation,deadline),command_id="program.transition",
                registry_revision=sch.REGISTRY["registry_revision"],
                context=wire.Context(session_id=held.subject_session_id,lease_id=held.lease_id,epoch=held.generation),
                program=wire.ProgramTransition(action=action,expected_revision=revision,expected_logic_instance=instance),
                start_by_monotonic_ns=deadline)
        initial=logicadmin.status(admin.generation)
        sch.check(not initial.active and not initial.ready,"cold start")
        cmd.result("submit",program(sch.uuid(),wire.SELECT_AUTO,1),"LOGIC_UNAVAILABLE")
        def start(previous):
            grant=logicadmin.activate(previous)
            pub=sdadmin.activate(sdadmin.status("logic"))
            child=launch(stack,stage/"logic",["--local",sdroot,sd,lw,dict(pub.epochs)["robot.logic.program"],
                           pub.sdh_generation,scroot/"logic/exec.sock",sc,lc,grant.instance,admin.generation],
                           lu,lw,(lc,))
            def ready():
                keepalive()
                return child.poll() is None and logicadmin.status(admin.generation).ready
            until(ready)
            return grant,pub,child
        def state():
            r=record(reader.sync(),"robot.program.status")
            return r,{e.key:e.value for e in r.value.object.entries}
        import sdh_state_v1_pb2 as sw
        grant,pub,child=start(initial)
        r,values=state()
        sch.check(r.source==sw.LIVE and r.provenance==sw.REPORTED and r.validity==sw.VALID and
                  values["logic_instance"].text==grant.instance and values["mode"].text=="MAN" and
                  values["revision"].integer==1 and "fixture_mission_id" not in values,"actual cold state")
        def step(action,revision,reason):
            keepalive()
            req=program(grant.instance,action,revision)
            admitted=cmd.result("submit",req)
            def complete():
                keepalive()
                op=cmd.lookup(req.request_id)
                return op if op.state in (wire.COMPLETED,wire.FAILED) else None
            op=until(complete)
            sch.check(op.reason==reason and op.operational_logic and op.logical_confirmation and
                      not op.test_confirmation and op.operation_id==admitted.operation.operation_id,"real confirmation")
            sch.check(cmd.result("submit",req).replay,"no duplicate execution")
        step(wire.SELECT_AUTO,1,"OK")
        r,values=state()
        sch.check(values["program"].text=="IDLE" and values["mode"].text=="AUTO" and
                  values["revision"].integer==2,"published transition")
        step(wire.PROGRAM_START,2,"MISSION_REQUIRED")
        step(wire.SELECT_MAN,1,"STATE_REVISION_MISMATCH")
        denied=cmd.exchange(cmd.request("submit",wire.Submit(
            request_id=sch.uuid(),command_id="camera.capture",
            registry_revision=sch.REGISTRY["registry_revision"])))
        sch.check(denied.error_code=="LOGICAL_ONLY","unrelated executor not invented")
        print("LIVE_PROGRAM_AND_CONFIRMED_SDH_PUBLICATION PASS")
        child.kill()
        child.wait(timeout=5)
        def expired():
            keepalive()
            return not logicadmin.status(admin.generation).ready
        until(expired)
        cmd.result("submit",program(grant.instance,wire.SELECT_MAN,2),"LOGIC_UNAVAILABLE")
        # No pulse may revive an expired epoch, even from its former capability.
        old=LivePeer(scroot/"logic/exec.sock",grant.instance,sc,lc)
        stack.callback(old.close)
        old.health()
        denied=old.exchange(old.request("logic_pulse",wire.LogicPulse(
            sequence=99999,observed_monotonic_ns=time.monotonic_ns())))
        sch.check(denied.error_code=="LOGIC_PULSE_FENCE","expired publisher epoch")
        sdadmin.lost(pub)
        retired=logicadmin.retire(grant)
        new,newpub,child2=start(retired)
        sch.check(new.instance!=grant.instance,"new executor epoch")
        keepalive()
        cmd.result("submit",program(grant.instance,wire.SELECT_AUTO,1),"LOGIC_UNAVAILABLE")
        r,values=state()
        sch.check(values["mode"].text=="MAN" and values["revision"].integer==1 and
                  values["logic_instance"].text==new.instance,"no replay on restart")
        child2.terminate()
        sch.check(child2.wait(timeout=5)==0,"clean logical worker exit")
        sdadmin.lost(newpub)
        logicadmin.retire(new)
        sch.check(not logicadmin.status(admin.generation).ready,"retired logical capability")
        print("LOGIC_LOSS_EXPIRY_AND_FRESH_EPOCH PASS")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("sdh","sch","logic"):
        parser.add_argument("--"+name,required=True,type=lambda p:Path(p).resolve(strict=True))
    args=parser.parse_args()
    if os.getuid()!=0 or os.geteuid()!=0:
        raise SystemExit("root supervisor required")
    scenario(args)
    print("ROBOT_LOGIC_LIVE_IPC_PASS")


if __name__=="__main__":
    main()
