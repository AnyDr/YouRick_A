"""One-way operational cutover from the accepted R02.D.2.C.1 installation.

No network switch, power action, package install, hardware dispatch or implicit
rollback. Unknown local configuration stops preflight before service mutation.
"""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import stat
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from install_qualification import check, trusted, copy, tree, write, ROOT, INSTALL
from runtime import Endpoint, NETWORK_KEYS, CREDENTIALS, Identities, no_process

WEB = "yorik-web.service"
SCH = "yorik-sch.service"
QUAL = "yorik-web-sch-qualification.service"
UNITS = Path("/etc/systemd/system")
DROPINS = UNITS/(WEB+".d")
ENV = Path("/etc/yorik-web/preview.env")
ENGINE = Path("/usr/local/libexec/yorik-network/network_transaction.py")
JOURNAL = Path("/var/lib/yorik-network")
BASE = ("yorik-sdh.service", "yorik-system-monitor.service", "yorik-network-boot.service",
        "yorik-operator-isolation.service")
OLD_FILES = {
    UNITS/WEB: "7cebd7d2beaadf3d0220741234e3186e23e3f614",
    UNITS/SCH: "a6c7d6ef382252561f0b26248881ecc5d68b5b0b",
    UNITS/QUAL: "67eeaf30cb9aa6472e6178c6ec1a22791ff29c3b",
    DROPINS/"50-yorik-network-boot.conf": "bcf6eb65310b65a451e44c241e2fe9170b05d70b",
    DROPINS/"51-yorik-network-ui.conf": "d1440c572e95b0e0caf9dd7666678d8b16efd3a6",
    DROPINS/"60-yorik-sdh.conf": "2276502b44d7eba0219d47f320b9ec5d91ab1d05",
    Path("/etc/polkit-1/rules.d/49-yorik-isolated-power.rules"): "89bcb6a3a16bdbf8ab70ee90cd95b9ad869dc96e",
    Path("/etc/polkit-1/rules.d/50-yorik-network.rules"): "261e1f50eb2f8afe8817d4973be3173da71b27d4",
    ENGINE: "446b2b34fa6aa6be91f534b46a9126a4255851ae",
}
# Only files changed since the accepted qualification build are replaced.
APP_OLD = {
    "runtime.py": "fb94355f0ab7e63f9e7b196775143c0f52459737",
    "web/backend/app/main.py": "3951534c92e3a33ffa285de85f88d30d46e60013",
    "web/backend/app/serve.py": "93f01fe76f63ec6beda16105f5b1408a6a296864",
    "web/backend/app/sessions/preview.py": "3b33b882c99670ce475baadabdb51693519eda71",
    "web/backend/app/sessions/native_ownership.py": "71e87bd48493efd0715b39724218b1a96eee19fe",
    "web/backend/app/sessions/network_management.py": "c76cf7ffc767443286283e6aced6e97966bbf45e",
    "web/backend/app/api/network.py": "5bbc796747f80859aa252a59122a3219e376a200",
}
LEGACY_ENV = {"YORIK_PREVIEW_ISOLATED_POWER", "YORIK_PREVIEW_NETWORK_MANAGEMENT",
              "YORIK_MEDIA_ROOT", "YORIK_VISION_SOCKET", "YORIK_PREVIEW_SOCKET"}


def command(*args, timeout=60):
    return subprocess.run(args, check=True, text=True, stdout=subprocess.PIPE,
                          timeout=timeout, env={"PATH":"/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL":"C"}).stdout.strip()


def ctl(*args):
    return command("systemctl", *args)


def properties(unit, *keys):
    return dict(line.split("=", 1) for line in ctl("show", unit, "-p", ",".join(keys)).splitlines())


def root_file(path):
    trusted(path.parent)
    s = path.lstat()
    check(stat.S_ISREG(s.st_mode) and s.st_uid == 0 and not s.st_mode & 0o22,
          "Untrusted root file: "+str(path))


def blob(data):
    return hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()


def match(path, sha):
    root_file(path)
    check(blob(path.read_bytes()) == sha, "Unexpected installed revision: "+str(path))


def endpoint_env(raw):
    values = {}
    for line in raw.splitlines():
        if not line.strip() or line.lstrip().startswith(("#", ";")):
            continue
        m = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_]*)=([^\\\"'\r\n]*)", line)
        check(m is not None, "Unsupported EnvironmentFile syntax")
        key, value = m.groups()
        check(key not in values and key in set(NETWORK_KEYS)|LEGACY_ENV,
              "Unknown or duplicate EnvironmentFile key: "+key)
        values[key] = value
    Endpoint.parse(values)
    return {key: values[key] for key in NETWORK_KEYS}


def credential_copy(source, target, uid, secret=False):
    # Existing owner paths must not be delegated to Web. Read bounded regular
    # files without following a final symlink; never print verifier/key data.
    fd = os.open(source, os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        info = os.fstat(f.fileno())
        check(stat.S_ISREG(info.st_mode) and info.st_uid == uid and
              not info.st_mode & (0o077 if secret else 0o022), "Unsafe credential: "+source.name)
        data = f.read(65537)
    check(0 < len(data) <= 65536, "Invalid credential size: "+source.name)
    if source.suffix == ".json":
        v = json.loads(data)
        check(set(v) == {"salt","hash"} and len(bytes.fromhex(v["salt"])) == 16
              and len(bytes.fromhex(v["hash"])) == 32, "Invalid PIN verifier: "+source.name)
    with target.open("xb") as f:
        f.write(data)
    target.chmod(0o600)


def stage_credentials(folder, endpoint, user):
    folder.mkdir(mode=0o700)
    home = Path(user.pw_dir)
    for name in ("server.pem", "server.key", "ca.pem", "preview-pin.json", "developer-pin.json"):
        parent = home/".local/share"/("yorik-web" if name.endswith(".json") else "yorik-pki")
        for path in (home, home/".local", home/".local/share", parent):
            info = path.lstat()
            check(stat.S_ISDIR(info.st_mode) and info.st_uid == user.pw_uid
                  and not info.st_mode & 0o022, "Unsafe original credential directory: "+str(path))
        credential_copy(parent/name, folder/name, user.pw_uid, name.endswith((".key",".json")))
    for ip in {endpoint.host, "192.168.10.1"}:
        command("openssl", "verify", "-x509_strict", "-verify_ip", ip,
                "-CAfile", str(folder/"ca.pem"), str(folder/"server.pem"))
    cert_key = command("openssl", "x509", "-in", str(folder/"server.pem"), "-pubkey", "-noout")
    private_key = command("openssl", "pkey", "-in", str(folder/"server.key"), "-pubout")
    check(cert_key == private_key, "TLS key does not match certificate")


def idle_network():
    root_file(JOURNAL/"state.json")
    journal = json.loads((JOURNAL/"state.json").read_text())
    check(journal["pending"] is None and journal.get("recovery") is None and journal["confirmed"],
          "Network transaction or recovery outstanding")
    # Include the timer and any instantiated switch/confirm workers.
    lines = ctl("list-units", "--all", "--plain", "--no-legend", "yorik-network-switch@*.service",
                "yorik-network-confirm@*.service", "yorik-network-rollback.service",
                "yorik-network-rollback.timer")
    for line in lines.splitlines():
        fields = line.split()
        check(len(fields)>=4 and fields[2] == "inactive", "Network worker/timer not inactive: "+fields[0])


def preflight():
    check(os.getresuid() == (0,0,0), "Run with sudo")
    for path, digest in OLD_FILES.items():
        match(path, digest)
    for path, digest in APP_OLD.items():
        match(INSTALL/path, digest)
    root_file(ENV)
    check(not CREDENTIALS.exists() and not CREDENTIALS.is_symlink(),
          "Operational credentials already exist; do not retry partial cutover")
    check(set(DROPINS.iterdir()) == {p for p in OLD_FILES if p.parent == DROPINS},
          "Unknown Web drop-in")
    web = properties(WEB,"User","FragmentPath","DropInPaths","MainPID","ActiveState","UnitFileState")
    check(web["User"] == "yorick" and web["ActiveState"] == "active" and
          web["UnitFileState"] == "enabled" and int(web["MainPID"])>0 and
          web["FragmentPath"] == str(UNITS/WEB) and
          set(web["DropInPaths"].split()) == {str(p) for p in OLD_FILES if p.parent==DROPINS},
          "Existing Web service differs from qualified cutover baseline")
    for unit in (SCH, QUAL):
        v = properties(unit,"FragmentPath","DropInPaths","ActiveState","MainPID")
        check(v == {"FragmentPath":str(UNITS/unit),"DropInPaths":"","ActiveState":"inactive","MainPID":"0"},
              "Qualification services must be stopped and unmodified: "+unit)
    ids = Identities.load()
    no_process(ids.web_uid)
    no_process(ids.sch_uid)
    trusted(INSTALL/"qualification")
    for path in (INSTALL/"bin/yorik_sch", INSTALL/"generated/sch_command_v1_pb2.py",
                 INSTALL/"web/frontend/dist/index.html"):
        root_file(path)
    before = {name:properties(name,"ActiveState","MainPID") for name in BASE}
    check(all(v["ActiveState"]=="active" for v in before.values()), "Core/network dependencies not ready")
    check(ctl("is-enabled", "yorik-network-boot.service")=="enabled", "Network boot owner not enabled")
    return before


def replace(source, target):
    # Stage on each target filesystem; each file replacement is atomic.
    with tempfile.TemporaryDirectory(prefix=".yorik-cutover-", dir=target.parent) as tmp:
        replacement = Path(tmp)/"new"
        copy(source, replacement, 0o644)
        os.replace(replacement, target)


def main():
    check(len(sys.argv)==2, "Usage: sudo /usr/bin/python3 -I -B cutover.py FRONTEND_DIST")
    frontend = Path(sys.argv[1]).resolve(strict=True)
    before = preflight()
    user = pwd.getpwnam("yorick")
    env = endpoint_env(ENV.read_text())
    endpoint = Endpoint.parse(env)
    trusted(JOURNAL)
    root_file(JOURNAL/"lock")
    with tempfile.TemporaryDirectory(prefix=".yorik-cutover-", dir=INSTALL.parent) as tmp:
        stage = Path(tmp)
        stage_credentials(stage/"credentials", endpoint, user)
        for path in APP_OLD:
            copy(HERE/path if path=="runtime.py" else ROOT/path, stage/path)
        tree(frontend, stage/"dist")
        check((stage/"dist/index.html").is_file() and (stage/"dist/assets").is_dir(),"Frontend build missing")
        copy(ROOT/"deployment/systemd"/WEB, stage/WEB)
        copy(HERE/SCH, stage/SCH)
        copy(ROOT/"deployment/network/network_transaction.py", stage/"network_transaction.py")
        with (JOURNAL/"lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX|fcntl.LOCK_NB)
            idle_network()
            check(endpoint_env(ENV.read_text()) == env, "Endpoint changed while staging")
            command("/usr/bin/python3", "-E", "-B", str(ENGINE), "check")
            print("CUTOVER_PREFLIGHT_PASS", flush=True)
            # No implicit restart of old authority after this boundary. Stop
            # and disable it first; only the new Web unit will be enabled.
            ctl("disable", WEB)
            ctl("stop", WEB)
            check(properties(WEB,"ActiveState","MainPID")=={"ActiveState":"inactive","MainPID":"0"},
                  "Old Web did not stop")
            idle_network()
            for path in OLD_FILES:
                if path.parent==DROPINS or path.suffix==".rules" or path==UNITS/QUAL:
                    path.unlink()
            # Qualification artifacts remain for the separately approved
            # cleanup, but the live dedicated UID cannot access them.
            (INSTALL/"qualification").chmod(0o700)
            for path in APP_OLD:
                replace(stage/path, INSTALL/path)
            dist = INSTALL/"web/frontend/dist"
            trusted(dist)
            dist.rename(stage/"old-dist")
            (stage/"dist").rename(dist)
            # Move only the verified leaf, public CA and PIN verifiers. No CA key.
            with tempfile.TemporaryDirectory(prefix=".credentials-", dir=CREDENTIALS.parent) as tmpcred:
                new = Path(tmpcred)/"credentials"
                tree(stage/"credentials",new)
                new.chmod(0o700)
                for child in new.iterdir():
                    child.chmod(0o600)
                new.rename(CREDENTIALS)
            with tempfile.TemporaryDirectory(prefix=".env-",dir=ENV.parent) as tmpenv:
                new = Path(tmpenv)/"preview.env"
                write(new, "".join(f"{key}={value}\n" for key,value in env.items()))
                os.replace(new, ENV)
            replace(stage/"network_transaction.py", ENGINE)
            replace(stage/WEB, UNITS/WEB)
            replace(stage/SCH, UNITS/SCH)
            ctl("daemon-reload")
            command("systemd-analyze", "verify", str(UNITS/WEB), str(UNITS/SCH))
            ctl("enable", SCH, WEB)
        # Boot owner is already active. Release its journal lock before start.
        ctl("start", WEB)
        check(ctl("is-active", SCH, WEB) == "active\nactive", "Native Web not ready")
        command("/usr/bin/python3", "-E", "-B", str(ENGINE), "check")
        check(all(properties(name,"ActiveState","MainPID")==v for name,v in before.items()),
              "Unrelated dependency changed during cutover")
    print("OPERATIONAL_SCH_WEB_INSTALLED; run target acceptance", flush=True)


if __name__=="__main__":
    try:
        main()
    except Exception as error:
        print("CUTOVER_FAILED:",type(error).__name__,str(error),file=sys.stderr,flush=True)
        sys.exit(1)
