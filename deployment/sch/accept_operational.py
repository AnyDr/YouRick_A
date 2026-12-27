"""Operational acceptance against existing HTTPS endpoint; no physical actions."""
import getpass
import json
from http.cookies import SimpleCookie
import os
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
import time
from urllib.request import build_opener, HTTPSHandler, ProxyHandler, Request
from uuid import uuid4

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from common import BASE, WEB, SCH, QUAL, ENV, endpoint_env, properties, ENGINE

SSM = "yorik-ssm.service"
LOGIC = "yorik-robot-logic.service"
CORE = Path("/usr/local/libexec/yorik-core")
from runtime import CREDENTIALS, Endpoint, INSTALL, Identities, Runtime, require


# The lifecycle client loads the installed, root-owned wire/runtime libraries.
sys.path[:0] = [str(INSTALL), str(INSTALL/"generated")]

def command(*args, **kwargs):
    return subprocess.run(args, check=True, text=True, timeout=45, **kwargs)


def systemctl(*args):
    return command("systemctl", *args, stdout=subprocess.PIPE).stdout


def state(unit):
    v = dict(line.split("=", 1) for line in systemctl("show", "-p", "MainPID", "-p", "ActiveState", unit).splitlines())
    return v["ActiveState"], int(v["MainPID"])


def wait_for(predicate, seconds=30):
    end = time.monotonic()+seconds
    last = None
    while time.monotonic()<end:
        try:
            result = predicate()
            if result:
                return result
        except (OSError, RuntimeError) as error:
            last = error
        time.sleep(.2)
    raise RuntimeError("Operational service readiness deadline") from last


def verify_identity(pid, uid, gid, groups):
    status = dict(line.split(":",1) for line in Path(f"/proc/{pid}/status").read_text().splitlines() if ":" in line)
    require(set(map(int,status["Uid"].split()))=={uid} and set(map(int,status["Gid"].split()))=={gid}
            and set(map(int,status["Groups"].split()))|{gid}==set(groups)
            and status["NoNewPrivs"].strip()=="1", "Unexpected service identity")


def web_resource_sample(pid):
    """Read-only process counters; no sampling worker or operational polling."""
    proc = Path(f"/proc/{pid}")
    fields = (proc/"stat").read_text().rsplit(")",1)[1].split()
    status = dict(line.split(":",1) for line in (proc/"status").read_text().splitlines() if ":" in line)
    return (time.monotonic(), fields[19], int(fields[11])+int(fields[12]),
            int(status["VmRSS"].split()[0]), int(status["VmHWM"].split()[0]))


def web_resource_delta(before, after):
    elapsed = after[0]-before[0]
    require(elapsed > 0 and before[1] == after[1] and after[2] >= before[2],
            "Web process identity/counters changed during HTTPS scenario")
    return {"scope":"complete_https_scenario_including_five_peers",
            "duration_s":elapsed,
            "cpu_percent_one_core":100*(after[2]-before[2])/os.sysconf("SC_CLK_TCK")/elapsed,
            "rss_start_kib":before[3],"rss_end_kib":after[3],
            "lifetime_peak_rss_kib":after[4]}


def main():
    require(os.getuid()==0 and len(sys.argv)==4,
            "sudo accept_operational.py WEB_PYTHON GENERATED NODE|--boot-check")
    boot_check = sys.argv[3]=="--boot-check"
    if not boot_check:
        node = Path(sys.argv[3])
        require(node.is_absolute() and node.is_file() and os.access(node,os.X_OK), "Explicit Node executable required")
    original_uid, original_gid = int(os.environ["SUDO_UID"]), int(os.environ["SUDO_GID"])
    require(original_uid>0, "Original nonroot developer required")
    repo = HERE.parents[1]
    ids = Identities.load()
    runtime = Runtime(ids)
    endpoint = Endpoint.parse(endpoint_env(ENV.read_text()))
    origin = endpoint.origin
    context = ssl.create_default_context(cafile=str(CREDENTIALS/"ca.pem"))
    opener = build_opener(ProxyHandler({}), HTTPSHandler(context=context))
    base = {n:state(n) for n in BASE}
    require(all(v[0]=="active" for v in base.values()), "Unrelated dependency not ready")
    for unit in (SCH, WEB, SSM, LOGIC):
        require(systemctl("is-enabled",unit).strip()=="enabled", "Cold start not enabled")
    require(properties(QUAL,"LoadState")["LoadState"]=="not-found", "Qualification unit still installed")
    def running():
        if state(WEB)[0]!="active" or state(SCH)[0]!="active":
            return None
        r = runtime.inspect()
        return r if r["active"] and not r["fault"] else None
    def session(cookie):
        with opener.open(Request(origin+"/api/v1/development/session",headers={"Cookie":cookie}),timeout=2) as r:
            return json.load(r)
    def observer():
        req = Request(origin+"/api/v1/development/session/observe",data=b"{}",
                      headers={"Origin":origin,"Content-Type":"application/json"})
        with opener.open(req,timeout=2) as response:
            jar = SimpleCookie(response.headers["Set-Cookie"])
            require(json.load(response)["role"]=="OBSERVER", "Observer admission failed")
            return "__Host-yorik_preview="+jar["__Host-yorik_preview"].value
    def lost(cookie):
        try:
            return session(cookie)["state"]=="AUTH_REQUIRED"
        except OSError:
            return True

    def safety():
        if state(SSM)[0]!="active":
            return None
        try:
            result=command("/usr/bin/python3","-I","-B",str(CORE/"ssm_runtime.py"),"inspect",
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except subprocess.CalledProcessError as error:
            raise RuntimeError("SSM not ready") from error
        value=json.loads(result.stdout)
        require(value["sch_ack"] is True and value["physical_execution_allowed"] is False,
                "SSM restriction missing")
        return value

    def logic():
        if state(LOGIC)[0]!="active":
            return None
        try:
            result=command("/usr/bin/python3","-I","-B",str(CORE/"logic_runtime.py"),"inspect",
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except subprocess.CalledProcessError:
            return None
        value=json.loads(result.stdout)
        require(value["physical_execution_allowed"] is False and value["program"]=="IDLE",
                "Actual Program restriction missing")
        return value

    first = wait_for(running)
    safety_first=wait_for(safety)
    require(safety_first["sch_generation"]==first["generation"],"SCH/SSM generation mismatch")
    logic_first=wait_for(logic)
    require(logic_first["sch_generation"]==first["generation"],"SCH/Logic generation mismatch")
    import pwd, grp
    lp=state(LOGIC)[1]
    logic_uid=pwd.getpwnam("yorik-logic").pw_uid
    logic_gid=grp.getgrnam("yorik-sdh-logic").gr_gid
    verify_identity(lp,logic_uid,logic_gid,{logic_gid,ids.logic_gid})
    sp, wp = state(SCH)[1], state(WEB)[1]
    verify_identity(sp,ids.sch_uid,ids.sch_gid,{ids.sch_gid})
    preview_gid=grp.getgrnam("yorik-vision-preview").gr_gid
    media_gid=grp.getgrnam("yorik-storage-media").gr_gid
    verify_identity(wp,ids.web_uid,ids.web_gid,{ids.web_gid,ids.reader_gid,preview_gid,media_gid})
    with opener.open(origin+"/",timeout=2) as response:
        require(response.read(1024*1024)==(INSTALL/"web/frontend/dist/index.html").read_bytes(),
                "Wrong HUD build")
    # Exact pre-cutover leaf must still be served (TLS verification already
    # validates the unchanged CA and address).
    with (CREDENTIALS/"server.pem").open() as f:
        leaf = ssl.PEM_cert_to_DER_cert(f.read())
    import socket
    with socket.create_connection((endpoint.host,8000),timeout=2) as raw:
        with context.wrap_socket(raw,server_hostname=endpoint.host) as tls:
            require(tls.getpeercert(binary_form=True)==leaf,"Wrong TLS leaf")
    code = """import os
assert os.access('/run/yorik-sch/web/cmd.sock',os.W_OK)
assert os.access('/run/yorik-sch/web/ownership.sock',os.W_OK)
assert not os.access('/run/yorik-sch/admin/lifecycle.sock',os.W_OK)
assert not os.access('/run/yorik-sch/private',os.X_OK)
assert not os.access('/run/yorik-core/ipc/admin',os.X_OK)
assert not os.access('/run/yorik-core/ipc/system',os.X_OK)
assert not os.access('/run/yorik-core/ipc/logic',os.X_OK)
assert not os.access('/run/yorik-sch/logic',os.X_OK)
assert not os.access('/home/yorick/.local/share/yorik-pki',os.X_OK)
assert not os.access('/etc/yorik-web/credentials',os.X_OK)
assert not os.access('/run/yorik-sch/web.json',os.W_OK)
assert not os.access('/usr/local/libexec/yorik-sch/runtime.py',os.W_OK)
"""
    command("/usr/bin/python3","-I","-B","-c",code,user=ids.web_uid,group=ids.web_gid,
            extra_groups=[ids.reader_gid,preview_gid,media_gid])
    print("OPERATIONAL_HTTPS_IDENTITY_DAC PASS",flush=True)
    ticks = Path(f"/proc/{wp}/stat").read_text().rsplit(")",1)[1].split()[19]
    subject = f"{wp},{ticks},{ids.web_uid}"
    for args in [(f"org.freedesktop.login1.{action}",) for action in
                 ("reboot","power-off","reboot-multiple-sessions","power-off-multiple-sessions")]+[
                 ("org.freedesktop.systemd1.manage-units","--detail","verb","start","--detail","unit",unit)
                 for unit in ("yorik-network-switch@standalone.service",f"yorik-network-confirm@{uuid4()}.service")]:
        result = subprocess.run(["pkcheck","--process",subject,"--action-id",*args],timeout=5,capture_output=True)
        require(result.returncode in (1,2), "Polkit denial unconfirmed: "+args[0])
    print("OPERATIONAL_POLKIT_DENIAL PASS",flush=True)
    boot_id = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    if boot_check:
        require(session("")["state"]=="AUTH_REQUIRED","Unauthenticated boot session admitted")
        command("/usr/bin/python3","-E","-B",str(ENGINE),"check",stdout=subprocess.PIPE)
        projection = json.loads(Path("/run/yorik-network-ui/status.json").read_text())
        require(projection["boot_id"]==boot_id and projection["origin"]==origin
                and projection["current"] is not None, "Current-boot network projection missing")
        require(all(state(n)==value for n,value in base.items()), "Unrelated services changed")
        print(json.dumps({"result":"SCH_OPERATIONAL_BOOT_CHECK_PASS","boot_id":boot_id,
                          "ssm":safety_first,"logic":logic_first,
                          "generation":first["generation"],"hardware_commands":False}),flush=True)
        return
    pins = {name:getpass.getpass(label+" PIN: ") for name,label in
            (("inspector","Inspector"),("developer","Developer"))}
    require(all(len(v)==6 and v.isascii() and v.isdecimal() for v in pins.values()),"Invalid PIN format")
    with tempfile.TemporaryDirectory(prefix="yorik-sch-client-") as work:
        folder = Path(work)
        os.chown(folder,original_uid,original_gid)
        ca = folder/"ca.pem"
        ca.write_bytes((CREDENTIALS/"ca.pem").read_bytes())
        os.chown(ca,original_uid,original_gid)
        ca.chmod(0o600)
        output = folder/"cookie"
        env = {"PATH":"/usr/bin:/bin","YORIK_TEST_NODE":str(node),"PYTHONPATH":":".join(map(str,
            (repo,repo/"web/backend",repo/"web/tests",repo/"tests",Path(sys.argv[2]).resolve())))}
        resource_before = web_resource_sample(wp)
        subprocess.run([sys.argv[1],"-B",str(HERE/"accept_https.py"),str(output),origin,str(ca)],
                       cwd=repo,input=json.dumps(pins),text=True,check=True,timeout=65,
                       user=original_uid,group=original_gid,extra_groups=[],env=env)
        del pins
        require(state(WEB)==("active",wp),"Web process changed during HTTPS scenario")
        print("OPERATIONAL_WEB_RESOURCE_SAMPLE",json.dumps(
            web_resource_delta(resource_before,web_resource_sample(wp))),flush=True)
        with os.fdopen(os.open(output,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)) as f:
            cookie = f.read(1025)
        require(0<len(cookie)<=1024 and cookie.startswith("__Host-yorik_preview="),"Missing test session")
    require(session(cookie).get("role")=="INSPECTOR","Prior Inspector cookie missing")
    systemctl("kill","-s","SIGKILL","--kill-whom=main",WEB)
    second=wait_for(lambda:(r:=running()) and r["generation"]==first["generation"]
                    and r["instance"]!=first["instance"] and state(WEB)[1]!=wp and r)
    require(session(cookie)["state"]=="AUTH_REQUIRED","Old Web cookie survived")
    print("WEB_SIGKILL_AUTO_NEW_GRANT PASS",flush=True)

    systemctl("stop",WEB)
    require(not runtime.inspect()["active"],"Adapter not retired")
    time.sleep(5)
    require(state(WEB)==("inactive",0),"Explicit Web stop not respected")
    systemctl("start",WEB)
    third=wait_for(running)
    require(third["instance"]!=second["instance"],"Old adapter reused")
    print("MANUAL_WEB_STOP_START_PASS",flush=True)

    # Isolated process failure against the real installed executor, no physical command.
    systemctl("reset-failed",LOGIC)
    systemctl("kill","-s","SIGKILL","--kill-whom=main",LOGIC)
    logic_second=wait_for(lambda:(r:=logic()) and r["instance"]!=logic_first["instance"]
                          and r["epoch"]!=logic_first["epoch"] and state(LOGIC)[1]!=lp and r,seconds=40)
    require(logic_second["sch_generation"]==third["generation"],"Logic failure restarted SCH")
    print("ROBOT_LOGIC_SIGKILL_FRESH_GRANTS PASS",flush=True)
    cookie=observer()
    wp=state(WEB)[1]
    # Independent deliberate failure scenario, not a recovery of failed tests.
    systemctl("reset-failed",SCH,SSM,LOGIC,WEB)
    systemctl("kill","-s","SIGKILL","--kill-whom=main",SCH)
    wait_for(lambda:lost(cookie),seconds=8)
    # No explicit Web recovery: this must be automatic, with new grant and PID.
    fourth=wait_for(lambda:(r:=running()) and r["generation"]!=third["generation"]
                    and r["instance"]!=third["instance"] and state(WEB)[1]!=wp and state(SCH)[1]!=sp and r,
                    seconds=45)
    require(session(cookie)["state"]=="AUTH_REQUIRED","Old SCH cookie survived")
    cookie=observer()
    safety_fourth=wait_for(lambda:(r:=safety()) and r["sch_generation"]==fourth["generation"]
                           and r["instance"]!=safety_first["instance"]
                           and r["epoch"]!=safety_first["epoch"] and r,seconds=45)
    logic_fourth=wait_for(lambda:(r:=logic()) and r["sch_generation"]==fourth["generation"]
                          and r["instance"]!=logic_second["instance"] and r["epoch"]!=logic_second["epoch"] and r,seconds=45)
    print("SCH_SIGKILL_AUTO_GENERATION_RECOVERY_WITH_SSM_AND_LOGIC PASS",flush=True)

    systemctl("reset-failed",SCH,SSM,LOGIC,WEB)
    systemctl("restart",SCH)
    fifth=wait_for(lambda:(r:=running()) and r["generation"]!=fourth["generation"]
                   and r["instance"]!=fourth["instance"] and r,seconds=45)
    require(session(cookie)["state"]=="AUTH_REQUIRED","Cookie survived ordered restart")
    wait_for(lambda:(r:=safety()) and r["sch_generation"]==fifth["generation"]
             and r["instance"]!=safety_fourth["instance"] and r["epoch"]!=safety_fourth["epoch"] and r,
             seconds=45)
    wait_for(lambda:(r:=logic()) and r["sch_generation"]==fifth["generation"]
             and r["instance"]!=logic_fourth["instance"] and r["epoch"]!=logic_fourth["epoch"] and r,seconds=45)
    print("SCH_ORDERED_RESTART_WITH_SSM_AND_LOGIC PASS",flush=True)
    command("/usr/bin/python3","-E","-B",str(ENGINE),"check",stdout=subprocess.PIPE)
    require(all(state(n)==value for n,value in base.items()),"Unrelated services changed")
    print(json.dumps({"result":"SCH_OPERATIONAL_HTTPS_PASS","cold_boot_tested":False,"boot_id":boot_id,
                      "hardware_commands":False,"physical_execution_enabled":False}),flush=True)


if __name__=="__main__":
    main()
