"""Installed deny-only SSM qualification, explicit fault injection on idle robot."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

CORE=Path("/usr/local/libexec/yorik-core")
SCH=Path("/usr/local/libexec/yorik-sch")
sys.path[:0]=[str(CORE),str(CORE/"generated"),str(SCH),str(SCH/"generated")]
from core_runtime import Identities, Runtime, require
import runtime as sch_runtime
import ssm_runtime
import core_runtime

SDH, MON, CMD, SSM, WEB = ("yorik-sdh.service","yorik-system-monitor.service",
                          "yorik-sch.service","yorik-ssm.service","yorik-web.service")


def ctl(*args):
    return subprocess.run(["systemctl",*args],check=True,text=True,capture_output=True,timeout=60).stdout


def state(unit):
    result=dict(line.split("=",1) for line in ctl("show",unit,"-p","MainPID,ActiveState").splitlines())
    return result["ActiveState"],int(result["MainPID"])


def wait(service, predicate=lambda *_: True, seconds=45):
    until=time.monotonic()+seconds
    last=None
    while time.monotonic()<until:
        try:
            pids={u:state(u) for u in (SDH,MON,CMD,SSM,WEB)}
            if all(s=="active" and pid>0 for s,pid in pids.values()):
                result=service.inspect()
                monitor=service.core.inspect()
                if monitor["active"] and monitor["observed"] and predicate(result,pids):
                    return result,pids
        except Exception as error:
            last=error
        time.sleep(.2)
    raise RuntimeError("Installed SSM recovery deadline") from last


def fresh(old,new):
    return old["epoch"]!=new["epoch"] and old["instance"]!=new["instance"]


def dac(service,pid):
    c,s=service.core.ids,service.sch.ids
    status=dict(line.split(":",1) for line in Path(f"/proc/{pid}/status").read_text().splitlines() if ":" in line)
    require(set(map(int,status["Uid"].split()))=={c.ssm_uid}
            and set(map(int,status["Gid"].split()))=={c.safety_gid}
            and set(map(int,status["Groups"].split()))|{c.safety_gid}=={c.safety_gid,c.reader_gid,s.safety_gid}
            and status["NoNewPrivs"].strip()=="1","Unexpected SSM service identity")
    paths = ["/run/yorik-core/ipc/read/snapshot.sock","/run/yorik-core/ipc/safety/receiver.sock",
             "/run/yorik-sch/safety/restrictions.sock","/run/yorik-core/ipc/admin/lifecycle.sock",
             "/run/yorik-core/ipc/system/receiver.sock","/run/yorik-sch/admin/lifecycle.sock",
             "/run/yorik-sch/web/cmd.sock","/run/yorik-core/ssm.json",
             "/usr/local/libexec/yorik-core/ssm_runtime.py"]
    code="import os,sys; print(' '.join(str(int(os.access(p,os.W_OK))) for p in sys.argv[1:]))"
    def probe(uid,gid,groups):
        return subprocess.check_output(["/usr/bin/python3","-I","-B","-c",code,*paths],
                      user=uid,group=gid,extra_groups=groups,text=True,timeout=5).strip()
    require(probe(c.ssm_uid,c.safety_gid,[c.reader_gid,s.safety_gid])=="1 1 1 0 0 0 0 0 0","SSM DAC isolation")
    require(probe(s.web_uid,s.web_gid,[c.reader_gid])=="1 0 0 0 0 0 1 0 0","Web DAC isolation")
    require(probe(c.monitor_uid,c.writer_gid,[])=="0 0 0 0 1 0 0 0 0","Monitor DAC isolation")
    print("SSM_INSTALLED_IDENTITY_DAC PASS",flush=True)


def main():
    require(os.getresuid()==(0,0,0) and sys.argv[1:] in ([],["--boot-check"]), "Root idle-system acceptance")
    service=ssm_runtime.Runtime(Runtime(Identities.load()),sch_runtime.Runtime(sch_runtime.Identities.load()),core_runtime)
    first,pids=wait(service)
    require(ctl("is-enabled",SSM).strip()=="enabled","SSM boot activation missing")
    dac(service,pids[SSM][1])
    boot_id=Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    if sys.argv[1:]==["--boot-check"]:
        print(json.dumps({"result":"SSM_OPERATIONAL_BOOT_CHECK_PASS","boot_id":boot_id,
                          "ssm":first,"hardware_commands":False}),flush=True)
        return
    ctl("reset-failed",SSM,SDH,MON)
    ctl("stop",SSM)
    require(state(SSM)==("inactive",0),"SSM not stopped")
    require(not service.core.status(principal="safety").active
            and not service.sch_status().active,"SSM grant not retired")
    import sdh_state_v1_pb2 as wire
    with service.core.snapshot_client() as client:
        record=next(r for r in client.sync().records if r.id=="system.safety.status")
        require(record.validity==wire.SIGNAL_LOST,"SSM data not invalidated")
    # Manual stop must stay stopped despite active hub dependency.
    time.sleep(4)
    require(state(SSM)==("inactive",0),"Explicit SSM stop not respected")
    ctl("start",SSM)
    second,pids2=wait(service,lambda r,p:fresh(first,r) and p[SSM]!=pids[SSM])
    require(all(pids2[u]==pids[u] for u in (SDH,MON,CMD,WEB))
            and second["sdh_generation"]==first["sdh_generation"]
            and second["sch_generation"]==first["sch_generation"],"Unrelated service replaced")
    print("SSM_ORDERED_STOP_START_NEW_GRANTS PASS",flush=True)
    ctl("kill","--kill-whom=main","--signal=SIGKILL",SSM)
    third,pids3=wait(service,lambda r,p:fresh(second,r) and p[SSM]!=pids2[SSM])
    require(all(pids3[u]==pids2[u] for u in (SDH,MON,CMD,WEB))
            and third["sdh_generation"]==second["sdh_generation"]
            and third["sch_generation"]==second["sch_generation"],"Unrelated service replaced")
    print("SSM_SIGKILL_AUTO_NEW_GRANTS PASS",flush=True)
    ctl("kill","--kill-whom=main","--signal=SIGKILL",SDH)
    fourth,pids4=wait(service,lambda r,p:fresh(third,r) and r["sdh_generation"]!=third["sdh_generation"]
                     and all(p[u]!=pids3[u] for u in (SDH,MON,SSM)))
    require(pids4[CMD]==pids3[CMD] and pids4[WEB]==pids3[WEB]
            and fourth["sch_generation"]==third["sch_generation"],"Unexpected control service replacement")
    print("SSM_SDH_SIGKILL_AUTO_RECOVERY PASS",flush=True)
    ctl("reset-failed",SSM,SDH,MON)
    ctl("restart",SDH)
    fifth,pids5=wait(service,lambda r,p:fresh(fourth,r) and r["sdh_generation"]!=fourth["sdh_generation"]
                    and all(p[u]!=pids4[u] for u in (SDH,MON,SSM)))
    require(pids5[CMD]==pids4[CMD] and pids5[WEB]==pids4[WEB]
            and fifth["sch_generation"]==fourth["sch_generation"],"Unexpected control service replacement")
    print("SSM_SDH_ORDERED_RESTART PASS",flush=True)
    print(json.dumps({"result":"SSM_OPERATIONAL_RUNTIME_PASS","boot_id":boot_id,
                      "hardware_commands":False,"physical_execution_enabled":False}),flush=True)


if __name__=="__main__":
    main()
