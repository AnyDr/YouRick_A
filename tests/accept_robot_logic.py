"""Isolated native Robot Logic + SCH + SDH TEST contract; no physical authority."""
import argparse
from pathlib import Path
import json
import subprocess
from tempfile import TemporaryDirectory
import time

import accept_sch_ipc as sch
import accept_sdh_ipc as sdh
from libraries.sdh.client import SnapshotClient
from libraries.ycl.protocol import make_request_header

def program(fixture, generation, action, revision):
    deadline=time.monotonic_ns()+4_000_000_000
    return sch.wire.Submit(request_id=sch.request_id(generation,deadline), command_id="program.transition",
                           registry_revision=sch.REGISTRY["registry_revision"],
                           context=fixture.context(),
                           program=sch.wire.ProgramTransition(action=action, expected_revision=revision),
                           start_by_monotonic_ns=deadline)

def safety(root, generation, epoch, sequence, allowed=False):
    req=sdh.wire.Request()
    req.header.CopyFrom(make_request_header(epoch,1500,expected_generation=generation))
    req.publication.registry_revision=sdh.REV
    req.publication.sequence=sequence
    sample=req.publication.samples.add(id="system.safety.status",validity=sdh.wire.VALID,
                                       provenance=sdh.wire.FIXTURE)
    sample.value.object.entries.add(key="physical_execution_allowed").value.boolean=allowed
    sdh.commit(root,req)

def status(reader):
    r=sdh.record(reader.sync(),"robot.program.status")
    if r.validity!=sdh.wire.VALID:
        return None
    sch.check(r.source==sdh.wire.TEST and r.provenance==sdh.wire.FIXTURE,"logical TEST projection")
    entries={e.key:e.value for e in r.value.object.entries}
    sch.check(entries["mission_id"].null_value and not entries["physical_execution_allowed"].boolean
              and not entries["durable"].boolean and entries["namespace"].text=="TEST","no fake operational evidence")
    return entries["program"].text, entries["mode"].text, entries["revision"].integer

def wait(reader,predicate):
    end=time.monotonic()+5
    while time.monotonic()<end:
        current=status(reader)
        if current is not None and predicate(current):
            return current
        time.sleep(.025)
    raise AssertionError("Robot Logic state did not converge")

def scenario(args, invalid_restriction=False):
    with TemporaryDirectory(prefix="sdh-ipc-") as sd, TemporaryDirectory(prefix="sch-ipc-") as sc:
        sdroot,scroot=Path(sd),Path(sc)
        epoch,safety_epoch,mission=sch.uuid(),sch.uuid(),sch.uuid()
        fixture=sch.Fixture.fresh()
        with sdh.worker(args.sdh,sdroot,epoch,safety_epoch,"LOGIC-TEST"), \
             sch.worker(args.sch,scroot,fixture,logic=True), \
             SnapshotClient(sdroot,sdh.REV,sdh.IDS,source=sdh.wire.TEST) as reader, \
             sch.peers(scroot,fixture) as (cmd,protect,executor,_):
            initial=reader.sync()
            safety(sdroot,initial.generation,safety_epoch,1)
            cmd.result("submit",sch.capture(fixture,cmd.generation),"CAPABILITY_UNAVAILABLE")
            req=program(fixture,cmd.generation,sch.wire.PROGRAM_START,1)
            req.context.lease_id=sch.uuid()
            cmd.result("submit",req,"AUTHORITY_DENIED")
            child=subprocess.Popen([str(args.logic),"--isolated-test",sd,sc,epoch,safety_epoch,
                                    initial.generation,fixture.instances[2],cmd.generation,mission],
                                   stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            expected_failure=False
            try:
                current=wait(reader,lambda s:s==("IDLE","MAN",1))
                def step(action,reason="OK",revision=None):
                    nonlocal current
                    request=program(fixture,cmd.generation,action,current[2] if revision is None else revision)
                    result=cmd.result("submit",request)
                    op=sch.wait_state(cmd,request.request_id,sch.wire.COMPLETED if reason=="OK" else sch.wire.FAILED)
                    sch.check(op.reason==reason and op.test_confirmation and op.operation_id==result.operation.operation_id,
                              "typed TEST result")
                    replay=cmd.result("submit",request)
                    sch.check(replay.replay and replay.operation.operation_id==op.operation_id,"idempotence")
                    current=status(reader)
                    return current
                sch.check(step(sch.wire.PROGRAM_START)==("RUN","MAN",2),"logical start")
                if invalid_restriction:
                    safety(sdroot,initial.generation,safety_epoch,2,True)
                    wait(reader,lambda s:s[0]=="PAUSE")
                    sch.check(child.wait(timeout=5)==1,"invalid fixture fails closed")
                    expected_failure=True
                else:
                    sch.check(step(sch.wire.SELECT_AUTO,"MODE_LOCKED")==("RUN","MAN",2),"mode locked")
                    sch.check(step(sch.wire.PROGRAM_PAUSE,"STATE_REVISION_MISMATCH",1)==("RUN","MAN",2),"revision")
                    sch.check(step(sch.wire.PROGRAM_PAUSE)==("PAUSE","MAN",3),"pause")
                    sch.check(step(sch.wire.SELECT_AUTO)==("PAUSE","AUTO",4),"mode switch")
                    sch.check(step(sch.wire.PROGRAM_RESUME,"NAVIGATION_UNQUALIFIED")==("PAUSE","AUTO",4),"no AUTO execution")
                    sch.check(step(sch.wire.SELECT_MAN)==("PAUSE","MAN",5),"MAN")
                    sch.check(step(sch.wire.PROGRAM_RESUME)==("RUN","MAN",6),"explicit resume")
                    sch.check(step(sch.wire.PROGRAM_FINISH,"STORAGE_UNAVAILABLE")==("PAUSE","MAN",7),"no fake closure")
                    sch.check(step(sch.wire.PROGRAM_RESUME)==("RUN","MAN",8),"explicit resume")
                    protect.result("protect",sch.stop(sch.wire.PROTECTIVE))
                    wait(reader,lambda s:s==("PAUSE","MAN",9))
                    cmd.result("submit",program(fixture,cmd.generation,sch.wire.PROGRAM_RESUME,9),"PROTECTIVE_INHIBIT")
            finally:
                if child.poll() is None: child.terminate()
                try: out,err=child.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill();child.communicate();raise
            sch.check("ROBOT_LOGIC_READY TEST" in out,"worker readiness")
            sch.check(("TEST_RESTRICTION_UNCONFIRMED" in err and child.returncode==1) if expected_failure
                      else (child.returncode==0 and "ROBOT_LOGIC_CLEAN_STOP" in out),f"worker exit: {out} {err}")

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("logic","sdh","sch"):
        parser.add_argument("--"+name,type=lambda s:Path(s).resolve(strict=True),required=True)
    args=parser.parse_args()
    scenario(args)
    print("PROGRAM_TRANSITIONS_SCH_SDH_PROTECTIVE_FENCE PASS")
    scenario(args,invalid_restriction=True)
    print("INVALID_SSM_TEST_FIXTURE_FAIL_CLOSED PASS")
    print(json.dumps({"result":"ROBOT_LOGIC_ISOLATED_PASS","hardware_commands":False,
                      "durable_mission":False,"ssm_evidence":"TEST_FIXTURE_ONLY"}))
if __name__=="__main__":
    main()
