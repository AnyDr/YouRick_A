"""Real-identity isolated SDH/Monitor/SSM/SCH acceptance; no installed units."""
import argparse
from contextlib import ExitStack
import grp
import json
import os
from pathlib import Path
import pwd
import shutil
import subprocess
import tempfile
import time
from uuid import uuid4

import sch_command_v1_pb2 as sch
import sdh_state_v1_pb2 as sdh
import ycl_transport_v1_pb2 as ycl
from libraries.sch.client import LifecycleClient as SchLifecycle, SafetyLifecycleClient
from libraries.sdh.lifecycle import LifecycleClient
from libraries.sdh.client import SnapshotClient
from libraries.ycl.protocol import ProtocolError, make_request_header, validate_reply_header
from libraries.ycl.transport import LocalDealer, SharedAccess

REGISTRY = json.loads((Path(__file__).resolve().parents[1] / "contracts/data_registry.json").read_text())
REV = REGISTRY["registry_revision"]
IDS = {p["id"] for p in REGISTRY["parameters"]}
SYS = "system.safety.status"


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("ssm", "sdh", "sch", "monitor"):
        parser.add_argument("--"+name, type=Path, required=True)
    args = parser.parse_args()
    check(os.getuid() == os.geteuid() == 0, "root test supervisor required")
    used = {u.pw_uid for u in pwd.getpwall()} | {g.gr_gid for g in grp.getgrall()}
    ids = [i for i in range(59100, 59500) if i not in used]
    check(len(ids) >= 13, "isolated identities unavailable")
    (su, cu, mu, au, wu, sg, cg, mg, ag, rg, lg, wg, kg) = ids[:13]

    with (tempfile.TemporaryDirectory(prefix="yr-ssm-", dir="/run") as work,
          tempfile.TemporaryDirectory(prefix="yr-ssm-bin-", dir="/var/tmp") as stage,
          ExitStack() as stack):
        root, bins = Path(work), Path(stage)
        root.chmod(0o755)
        bins.chmod(0o755)
        for name in ("ssm", "sdh", "sch", "monitor"):
            p = bins/name
            shutil.copyfile(getattr(args,name).resolve(strict=True),p)
            p.chmod(0o755)
        dr, cr = root/"sdh",root/"sch"
        for p in (dr,cr):
            p.mkdir(mode=0o755)
            p.chmod(0o755)
        for path,uid,gid in ((dr/"read",su,rg),(dr/"admin",su,lg),
                             (dr/"system",su,mg),(dr/"safety",su,ag),
                             (cr/"admin",cu,lg),(cr/"web",cu,wg),(cr/"safety",cu,kg)):
            path.mkdir()
            os.chown(path,uid,gid)
            path.chmod(0o2750)
        private=cr/"private"
        private.mkdir()
        os.chown(private,cu,cg)
        private.chmod(0o700)

        def stop(p, expected=0):
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait(timeout=5)
                    raise
            if expected is not None:
                check(p.returncode == expected, f"{p.args[0]} rc={p.returncode}")
        def spawn(name,uid,gid,groups,*extra):
            p=subprocess.Popen([str(bins/name),*map(str,extra)],user=uid,group=gid,
                               extra_groups=groups,cwd=root)
            stack.callback(stop,p,None)
            return p
        def wait(predicate,seconds=12):
            end=time.monotonic()+seconds
            while time.monotonic()<end:
                if predicate():
                    return
                time.sleep(.1)
            raise RuntimeError("SSM integration deadline")
        d=spawn("sdh",su,sg,[rg,lg,mg,ag],"--local",dr,rg,lg,mg,ag)
        admin_id=str(uuid4())
        c=spawn("sch",cu,cg,[wg,lg,kg],"--logical-only",cr,wg,lg,admin_id,kg)
        wait(lambda: all(p.is_socket() for p in (dr/"read/snapshot.sock",dr/"read/state.sock",
              dr/"admin/lifecycle.sock",dr/"safety/receiver.sock",cr/"admin/lifecycle.sock",
              cr/"web/cmd.sock",cr/"safety/restrictions.sock")))
        dl=LifecycleClient(dr,REV,SharedAccess(su,lg))
        cl=SchLifecycle(cr/"admin/lifecycle.sock",admin_id,SharedAccess(cu,lg))
        sgnt=cl.activate(cl.status())
        sl=SafetyLifecycleClient(cr/"admin/lifecycle.sock",admin_id,SharedAccess(cu,lg))
        cold=sl.status()
        check(not cold.active and not cold.instance,"cold SSM grant")
        safety_grant=sl.activate(cold)
        ssm_id=safety_grant.instance
        def rpc(path,group,source,field,setup=None):
            req=sch.Request()
            req.header.CopyFrom(make_request_header(source,1000,expected_generation=sgnt.generation))
            payload=getattr(req,field)
            payload.SetInParent()
            if setup:
                setup(payload)
            with LocalDealer(path,access=SharedAccess(cu,group)) as peer:
                rep=sch.Reply.FromString(peer.exchange(req.SerializeToString(),1000))
            validate_reply_header(rep.header,req.header)
            return rep
        def diag():
            r=rpc(cr/"web/cmd.sock",wg,sgnt.instance,"diagnostics")
            check(r.header.result==ycl.OK and r.HasField("diagnostics"),"diagnostics unavailable")
            check(r.diagnostics.begun==0 and r.diagnostics.admitted==0,"unexpected command")
            return r.diagnostics.safety_restriction
        check(diag()=="SSM_UNAVAILABLE","cold SCH restriction")
        rep=rpc(cr/"web/cmd.sock",wg,sgnt.instance,"safety_lifecycle",
                lambda p: setattr(p,"action",sch.ADAPTER_STATUS))
        check(rep.header.result!=ycl.OK,"Web acquired SSM lifecycle")
        rep=rpc(cr/"safety/restrictions.sock",kg,ssm_id,"safety_lifecycle",
                lambda p: setattr(p,"action",sch.ADAPTER_STATUS))
        check(rep.header.result!=ycl.OK,"SSM acquired its own lifecycle")
        # Actual kernel connection permission, from unprivileged Web identity.
        paths=[cr/"web/cmd.sock",cr/"safety/restrictions.sock",dr/"safety/receiver.sock"]
        script="import os,sys; print(' '.join(str(int(os.access(p,os.W_OK))) for p in sys.argv[1:]))"
        result=subprocess.check_output(["/usr/bin/python3","-I","-B","-c",script,*map(str,paths)],
                    user=wu,group=wg,extra_groups=[rg],cwd=root,text=True).strip()
        check(result=="1 0 0","Web capability separation")
        result=subprocess.check_output(["/usr/bin/python3","-I","-B","-c",script,*map(str,paths)],
                    user=au,group=ag,extra_groups=[rg,kg],cwd=root,text=True).strip()
        check(result=="0 1 1","SSM capability separation")
        rep=rpc(cr/"safety/restrictions.sock",kg,ssm_id,"diagnostics")
        check(rep.header.result!=ycl.OK,"wrong payload accepted on safety channel")
        def invalid(p):
            p.sequence=1
            p.observed_monotonic_ns=time.monotonic_ns()+10_000_000_000
            p.cause=sch.SafetyRestriction.HARDWARE_UNQUALIFIED
        rep=rpc(cr/"safety/restrictions.sock",kg,ssm_id,"safety_restriction",invalid)
        check(rep.header.result!=ycl.OK,"future safety observation accepted")
        print("SSM_COLD_START_AND_CAPABILITY_FENCES PASS",flush=True)
        sgrant=dl.activate(dl.status("safety"))
        mgrant=dl.activate(dl.status("system"))
        epochs=dict(mgrant.epochs)
        m=spawn("monitor",mu,mg,[],"--local",dr,su,mg,mgrant.sdh_generation,
                *(epochs[k] for k in ("system.monitor.computing","system.monitor.storage","system.monitor.network","network.management.profile")))
        a=spawn("ssm",au,ag,[rg,kg],"--local",dr,su,rg,ag,sgrant.sdh_generation,
                dict(sgrant.epochs)["system.safety.monitor"],cr/"safety/restrictions.sock",cu,kg,ssm_id,safety_grant.generation)
        client=stack.enter_context(SnapshotClient(dr,REV,IDS,access=SharedAccess(su,rg)))
        def record():
            return next(r for r in client.sync().records if r.id==SYS)
        def fresh():
            r=record()
            if r.validity!=sdh.VALID:
                return False
            check(r.producer=="system.safety.monitor" and r.producer_generation==dict(sgrant.epochs)["system.safety.monitor"],
                  "wrong SSM producer")
            v={e.key:e.value for e in r.value.object.entries}
            check(v["health"].text=="UNKNOWN" and not v["physical_execution_allowed"].boolean,
                  "SSM claimed permission")
            return v["current"].integer>0 and v["sch_ack"].boolean and diag() in (
                "HARDWARE_UNQUALIFIED","OBSERVATIONS_INCOMPLETE")
        wait(fresh)
        def replay(p):
            p.sequence=1
            p.observed_monotonic_ns=time.monotonic_ns()
            p.cause=sch.SafetyRestriction.SDH_UNAVAILABLE
        rep=rpc(cr/"safety/restrictions.sock",kg,ssm_id,"safety_restriction",replay)
        check(rep.header.result!=ycl.OK,"replayed restriction accepted")
        rep=rpc(cr/"safety/restrictions.sock",kg,str(uuid4()),"safety_restriction",replay)
        check(rep.header.result!=ycl.OK,"foreign SSM instance accepted")
        print("SSM_LIVE_PUBLICATION_AND_RESTRICTION_ACK PASS",flush=True)

        # Stop only the disposable source, then retire its trusted grant just
        # after a genuine SSM heartbeat. The old one-second-only evaluator
        # cannot pass the resulting sub-cycle event bound.
        stop(m)
        def status_value(r, key):
            return next(e.value for e in r.value.object.entries if e.key==key)
        def wait_record(predicate, seconds):
            deadline=time.monotonic()+seconds
            while time.monotonic()<deadline:
                r=record()
                if r.validity==sdh.VALID and predicate(r):
                    return r
                time.sleep(.01)
            raise RuntimeError("SSM event/heartbeat deadline")
        # Let any in-flight final Monitor sample settle. Same-value fresh
        # publication identifies a heartbeat (not an earlier semantic event).
        time.sleep(.15)
        initial=record()
        baseline=wait_record(lambda r: r.producer_sequence>initial.producer_sequence
                             and r.received_age_ms<100 and r.value==initial.value
                             and status_value(r,"current").integer>0, 2.5)
        started=time.monotonic_ns()
        dl.lost(mgrant)
        lost=wait_record(lambda r: r.producer_sequence>baseline.producer_sequence
                         and status_value(r,"current").integer==0, .6)
        elapsed_ms=(time.monotonic_ns()-started)/1e6
        check(elapsed_ms<600 and status_value(lost,"sch_ack").boolean and
              not status_value(lost,"physical_execution_allowed").boolean and
              diag()=="OBSERVATIONS_INCOMPLETE","SSM immediate retirement assessment")
        # No self-triggering loop after publication, despite global SDH
        # announcements. The next independent heartbeat must still arrive.
        idle_until=time.monotonic()+.15
        while time.monotonic()<idle_until:
            check(record().producer_sequence==lost.producer_sequence,
                  "SSM self-trigger or premature heartbeat")
            time.sleep(.01)
        heartbeat=wait_record(lambda r: r.producer_sequence>lost.producer_sequence,1.5)
        check(status_value(heartbeat,"current").integer==0 and
              not status_value(heartbeat,"physical_execution_allowed").boolean,
              "unchanged coverage heartbeat")
        mgrant=dl.activate(dl.status("system"))
        epochs=dict(mgrant.epochs)
        m=spawn("monitor",mu,mg,[],"--local",dr,su,mg,mgrant.sdh_generation,
                *(epochs[k] for k in ("system.monitor.computing","system.monitor.storage","system.monitor.network","network.management.profile")))
        wait(fresh)
        print(f"SSM_EVENT_COVERAGE_LOSS_AND_HEARTBEAT PASS retirement_to_status_ms={elapsed_ms:.3f}",flush=True)
        stop(a)
        wait(lambda: record().validity!=sdh.VALID and diag()=="SSM_UNAVAILABLE")
        dl.lost(sgrant)
        check(diag()=="SSM_UNAVAILABLE","SSM loss not fenced")
        print("SSM_SILENCE_EXPIRES_NO_AUTHORITY PASS",flush=True)
        # Refresh the deny-only observation with a synthetic high sequence after
        # the worker stopped; retirement must invalidate even a fresh sample.
        def fresh_restriction(p):
            replay(p)
            p.sequence=1_000_000
        rep=rpc(cr/"safety/restrictions.sock",kg,ssm_id,"safety_restriction",fresh_restriction)
        check(rep.header.result==ycl.OK and diag()=="SDH_UNAVAILABLE","fresh restriction missing")
        retired=sl.retire(safety_grant)
        check(not retired.active and diag()=="SSM_UNAVAILABLE","retirement fence")
        rotated=sl.activate(retired)
        check(rotated.active and rotated.instance!=ssm_id,"SSM instance reuse")
        rep=rpc(cr/"safety/restrictions.sock",kg,ssm_id,"safety_restriction",replay)
        check(rep.header.result!=ycl.OK,"retired instance accepted")
        # A stale supervisor request must not retire the replacement.
        try:
            sl.retire(safety_grant)
        except ProtocolError:
            pass
        else:
            raise RuntimeError("stale retirement accepted")
        check(sl.status()==rotated,"replacement grant lost")
        sgrant=dl.activate(dl.status("safety"))
        a=spawn("ssm",au,ag,[rg,kg],"--local",dr,su,rg,ag,sgrant.sdh_generation,
                dict(sgrant.epochs)["system.safety.monitor"],cr/"safety/restrictions.sock",
                cu,kg,rotated.instance,rotated.generation)
        wait(fresh)
        stop(c)
        # No automatic adoption of a replacement SCH generation.
        a.wait(timeout=8)
        check(a.returncode!=0,"SSM survived loss of its SCH grant")
        dl.lost(sgrant)
        c=spawn("sch",cu,cg,[wg,lg,kg],"--logical-only",cr,wg,lg,admin_id,kg)
        wait(lambda: (cr/"admin/lifecycle.sock").is_socket())
        new_sch=sl.status()
        check(not new_sch.active and new_sch.generation!=rotated.generation,
              "SCH reused old SSM grant")
        try:
            sl.retire(rotated)
        except ProtocolError:
            pass
        else:
            raise RuntimeError("old generation retirement accepted")
        check(sl.status()==new_sch,"new SCH state changed")
        print("SSM_GRANT_ROTATION_AND_SCH_LOSS PASS",flush=True)
        stop(m)
        stop(c)
        stop(d)
    print(json.dumps({"result":"SSM_SDH_SCH_INTEGRATION_PASS","hardware_commands":False,
                      "persistent_configuration_changed":False,"physical_execution_enabled":False}))


if __name__=="__main__":
    main()
