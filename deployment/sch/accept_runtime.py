"""Actual target service qualification; deliberately restarts only SCH/test Web."""
import json
from http.cookies import SimpleCookie
import os
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
import time
from uuid import uuid4
from urllib.request import build_opener, HTTPSHandler, ProxyHandler, Request

INSTALL = Path("/usr/local/libexec/yorik-sch")
sys.path[:0] = [str(INSTALL), str(INSTALL/"generated")]
from runtime import Identities, Runtime, require, ORIGIN

SCH = "yorik-sch.service"
WEB = "yorik-web-sch-qualification.service"
BASE = ("yorik-sdh.service", "yorik-system-monitor.service", "yorik-web.service")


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
    raise RuntimeError("Service qualification deadline") from last


def verify_identity(pid, uid, gid, groups):
    status = dict(line.split(":",1) for line in Path(f"/proc/{pid}/status").read_text().splitlines() if ":" in line)
    require(set(map(int,status["Uid"].split()))=={uid} and set(map(int,status["Gid"].split()))=={gid}
            and set(map(int,status["Groups"].split()))|{gid}==set(groups)
            and status["NoNewPrivs"].strip()=="1", "Unexpected service identity")


def main():
    require(os.getuid()==0 and len(sys.argv)==3, "sudo accept_runtime.py WEB_PYTHON GENERATED")
    original_uid, original_gid = int(os.environ["SUDO_UID"]), int(os.environ["SUDO_GID"])
    require(original_uid>0, "Original nonroot developer required")
    repo = Path(__file__).resolve().parents[2]
    base = {n:state(n) for n in BASE}
    require(all(v[0]=="active" and v[1]>0 for v in base.values()), "Existing service not active")
    require(state(WEB)[0]=="inactive" and state(SCH)[0]=="inactive",
            "Start qualification from stopped units")
    ids = Identities.load()
    runtime = Runtime(ids)
    context = ssl.create_default_context(cafile=str(INSTALL/"qualification/server.pem"))
    opener = build_opener(ProxyHandler({}), HTTPSHandler(context=context))
    def session(cookie):
        with opener.open(Request(ORIGIN+"/api/v1/development/session", headers={"Cookie":cookie}), timeout=2) as r:
            return json.load(r)
    def running():
        r = runtime.inspect()
        return r if r["active"] and not r["fault"] and state(WEB)[0]=="active" and state(SCH)[0]=="active" else None
    try:
        systemctl("start", WEB)
        first = wait_for(running)
        sp, wp = state(SCH)[1], state(WEB)[1]
        verify_identity(sp, ids.sch_uid, ids.sch_gid, {ids.sch_gid})
        verify_identity(wp, ids.web_uid, ids.web_gid, {ids.web_gid, ids.reader_gid})
        with opener.open(ORIGIN+"/", timeout=2) as response:
            html = response.read(1024*1024)
        require(html == (INSTALL/"web/frontend/dist/index.html").read_bytes(), "HUD build not served")
        # Probe kernel DAC as the exact Web identity, without an active grant
        # operation or privileged action; the child exits before any restart.
        code = """import os
assert os.access('/run/yorik-sch/web/cmd.sock',os.W_OK)
assert not os.access('/run/yorik-sch/web',os.W_OK)
assert not os.access('/run/yorik-sch/admin/lifecycle.sock',os.W_OK)
assert not os.access('/run/yorik-sch/private',os.X_OK)
assert not os.access('/run/yorik-core/ipc/admin',os.X_OK)
assert not os.access('/run/yorik-core/ipc/system',os.X_OK)
assert not os.access('/home/yorick/.local/share/yorik-pki',os.X_OK)
assert not os.access('/run/yorik-sch/web.json',os.W_OK)
assert not os.access('/usr/local/libexec/yorik-sch/runtime.py',os.W_OK)
"""
        command("/usr/bin/python3", "-I", "-B", "-c", code, user=ids.web_uid, group=ids.web_gid,
                extra_groups=[ids.reader_gid])
        print("INSTALLED_SCH_WEB_IDENTITY_AND_DAC PASS", flush=True)
        # Query authorization only; do not invoke reboot, poweroff or a worker.
        start_ticks = Path(f"/proc/{wp}/stat").read_text().rsplit(")",1)[1].split()[19]
        subject = f"{wp},{start_ticks},{ids.web_uid}"
        for args in (("org.freedesktop.login1.reboot",), ("org.freedesktop.login1.power-off",),
                     ("org.freedesktop.systemd1.manage-units", "--detail", "verb", "start",
                      "--detail", "unit", "yorik-network-switch@standalone.service"),
                     ("org.freedesktop.systemd1.manage-units", "--detail", "verb", "start",
                      "--detail", "unit", f"yorik-network-confirm@{uuid4()}.service")):
            check = subprocess.run(["pkcheck", "--process", subject, "--action-id", *args],
                                   timeout=5, capture_output=True)
            # pkcheck(1): 1 = denied; 2 = not authorized without interactive
            # authentication. Neither grants the noninteractive daemon access.
            # 0 or a check error is never a PASS.
            require(check.returncode in (1, 2), "Polkit noninteractive denial unconfirmed: "+args[0])
            print("POLKIT_NONINTERACTIVE_DENIED", args[0], args[-1] if len(args)>1 else "",
                  "rc="+str(check.returncode), flush=True)
        print("DEDICATED_WEB_POLKIT_NONINTERACTIVE_DENIAL PASS", flush=True)
        with tempfile.TemporaryDirectory(prefix="yorik-sch-client-") as work:
            folder = Path(work)
            os.chown(folder, original_uid, original_gid)
            output = folder/"cookie"
            pins = (INSTALL/"qualification/pins.json").read_text()
            env = {"PATH":"/usr/bin:/bin", "PYTHONPATH":":".join(map(str,
                (repo, repo/"web/backend", repo/"web/tests", repo/"tests", Path(sys.argv[2]).resolve())))}
            subprocess.run([sys.argv[1], "-B", str(repo/"deployment/sch/accept_https.py"), str(output)],
                cwd=repo, input=pins, text=True, check=True, timeout=65,
                user=original_uid, group=original_gid, extra_groups=[], env=env)
            with os.fdopen(os.open(output, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)) as f:
                cookie = f.read(1025)
            require(0 < len(cookie)<=1024 and cookie.startswith("__Host-yorik_preview="),
                    "Missing prior session credential")
        require(session(cookie).get("role")=="INSPECTOR", "Prior Inspector cookie not active")
        systemctl("kill", "-s", "SIGKILL", "--kill-whom=main", WEB)
        second = wait_for(lambda: (r:=running()) and r["generation"]==first["generation"]
                          and r["instance"]!=first["instance"] and state(WEB)[1]!=wp and r)
        require(session(cookie)["state"]=="AUTH_REQUIRED", "Old cookie survived Web crash")
        print("WEB_SIGKILL_FRESH_GRANT_NO_SESSION_REPLAY PASS", flush=True)
        systemctl("stop", WEB)
        require(not runtime.inspect()["active"], "Adapter not retired")
        systemctl("start", WEB)
        third = wait_for(running)
        require(third["instance"]!=second["instance"], "Reused adapter")
        print("WEB_STOP_START_RETIREMENT PASS", flush=True)
        request = Request(ORIGIN+"/api/v1/development/session/observe", data=b"{}",
                          headers={"Origin":ORIGIN,"Content-Type":"application/json"})
        with opener.open(request, timeout=2) as response:
            jar = SimpleCookie(response.headers["Set-Cookie"])
            cookie = "__Host-yorik_preview="+jar["__Host-yorik_preview"].value
            require(json.load(response)["role"]=="OBSERVER", "Pre-failure session missing")
        require(session(cookie).get("role")=="OBSERVER", "Pre-failure cookie invalid")
        systemctl("kill", "-s", "SIGKILL", "--kill-whom=main", SCH)
        def lost():
            try:
                return session(cookie)["state"]=="AUTH_REQUIRED"
            except OSError:
                return True
        wait_for(lost, seconds=8)
        wait_for(lambda: state(SCH)[0]=="active" and state(SCH)[1]!=sp)
        # BindsTo may stop Web on loss; the supervisor does not replay sessions.
        # Explicit ordered recovery is permitted for this qualification slice.
        systemctl("stop", WEB)
        systemctl("start", WEB)
        fourth = wait_for(running)
        require(fourth["generation"]!=third["generation"] and fourth["instance"]!=third["instance"]
                and session(cookie)["state"]=="AUTH_REQUIRED", "SCH restart fence failed")
        print("SCH_SIGKILL_GENERATION_FENCE_EXPLICIT_RECOVERY PASS", flush=True)
    finally:
        systemctl("stop", WEB, SCH)
        require(all(state(n)==value for n,value in base.items()), "Existing service changed")
    print(json.dumps({"result":"SCH_INSTALLED_HTTPS_QUALIFICATION_PASS","existing_services_unchanged":True,
                      "hardware_commands":False,"physical_execution_enabled":False}), flush=True)


if __name__=="__main__":
    main()
