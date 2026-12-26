"""Target-only, deliberate Core failure/restart acceptance before Web cutover."""
import json
from pathlib import Path
import subprocess
import sys
import time

INSTALL = Path("/usr/local/libexec/yorik-core")
sys.path[:0] = [str(INSTALL), str(INSTALL / "generated")]
from core_runtime import Identities, Runtime, require

SDH = "yorik-sdh.service"
MONITOR = "yorik-system-monitor.service"
WEB = "yorik-web.service"


def systemctl(*args):
    return subprocess.run(["systemctl", *args], check=True, timeout=45,
                          text=True, capture_output=True).stdout


def state(unit):
    result = dict(line.split("=", 1) for line in systemctl(
        "show", "-p", "MainPID", "-p", "ActiveState", "-p", "SubState", unit).splitlines())
    return result["ActiveState"], int(result["MainPID"])


def credentials(pid, uid, gid):
    status = dict(line.split(":", 1) for line in Path(f"/proc/{pid}/status").read_text().splitlines()
                  if ":" in line)
    require(set(map(int, status["Uid"].split())) == {uid}
            and set(map(int, status["Gid"].split())) == {gid}
            and set(map(int, status["Groups"].split())) <= {gid},
            "Unexpected native process credentials")


def wait_ready(runtime, predicate, seconds=40):
    end = time.monotonic() + seconds
    last = None
    while time.monotonic() < end:
        try:
            sdh, monitor = state(SDH), state(MONITOR)
            if sdh[0] == monitor[0] == "active" and sdh[1] > 0 and monitor[1] > 0:
                result = runtime.inspect()
                if (result["active"] and result["observed"] and len(result["validity"]) == 15
                        and predicate(result, sdh[1], monitor[1])):
                    credentials(sdh[1], runtime.ids.sdh_uid, runtime.ids.sdh_gid)
                    credentials(monitor[1], runtime.ids.monitor_uid, runtime.ids.writer_gid)
                    return result, sdh[1], monitor[1]
        except Exception as error:
            last = error
        time.sleep(.2)
    raise RuntimeError("Core recovery/readiness deadline exceeded") from last


def fresh_epochs(old, new):
    return not set(old["epochs"].values()) & set(new["epochs"].values())


def main():
    runtime = Runtime(Identities.load())
    runtime.root()
    require(len(sys.argv) == 1, "No arguments required")
    web = state(WEB)
    require(web[0] == "active" and web[1] > 0, "Web must be active")
    env = dict(item.split(b"=", 1) for item in Path(f"/proc/{web[1]}/environ").read_bytes().split(b"\0")
               if b"=" in item)
    require(not env.get(b"YORIK_SDH_ROOT") and env.get(b"YORIK_DATA_SOURCE", b"") != b"SDH",
            "Run failure injections before Web cutover")
    checks = []

    def passed(label):
        require(state(WEB) == web, "Web process changed during Core verification")
        checks.append(label)
        print(label + " PASS", flush=True)

    first, sdh_pid, monitor_pid = wait_ready(runtime, lambda *_: True)
    passed("INSTALLED_NATIVE_IDENTITIES_AND_LIVE_DATA")
    # Deliberate independent fault scenarios must not inherit consumed starts
    # from installation or a previously successful test. No production policy
    # is changed; never clear a failure to turn a failed scenario into PASS.
    systemctl("reset-failed", SDH, MONITOR)
    systemctl("stop", MONITOR)
    stopped = runtime.inspect()
    require(state(MONITOR) == ("inactive", 0) and not stopped["active"] and not stopped["observed"]
            and stopped["generation"] == first["generation"] and stopped["epochs"] == first["epochs"]
            and len(stopped["validity"]) == 15 and set(stopped["validity"].values()) == {"SIGNAL_LOST"},
            "Monitor stop did not retire complete producer group")
    passed("MONITOR_STOP_RETIREMENT")
    systemctl("start", MONITOR)
    second, _, monitor2 = wait_ready(runtime, lambda r, s, m:
        r["generation"] == first["generation"] and fresh_epochs(first, r)
        and s == sdh_pid and m != monitor_pid)
    passed("MONITOR_START_NEW_EPOCHS")
    systemctl("kill", "--kill-whom=main", "--signal=SIGKILL", MONITOR)
    third, _, monitor3 = wait_ready(runtime, lambda r, s, m:
        r["generation"] == second["generation"] and fresh_epochs(second, r)
        and s == sdh_pid and m != monitor2)
    passed("MONITOR_SIGKILL_RECOVERY")
    systemctl("kill", "--kill-whom=main", "--signal=SIGKILL", SDH)
    fourth, sdh4, monitor4 = wait_ready(runtime, lambda r, s, m:
        r["generation"] != third["generation"] and fresh_epochs(third, r)
        and s != sdh_pid and m != monitor3)
    passed("SDH_SIGKILL_RECOVERY")
    systemctl("reset-failed", SDH, MONITOR)
    systemctl("restart", SDH)
    wait_ready(runtime, lambda r, s, m:
        r["generation"] != fourth["generation"] and fresh_epochs(fourth, r)
        and s != sdh4 and m != monitor4)
    passed("SDH_ORDERED_RESTART")
    print(json.dumps({"result": "CORE_SYSTEMD_PASS", "checks": checks,
                      "web_unchanged": True, "hardware_commands": False}, indent=2))


if __name__ == "__main__":
    main()
