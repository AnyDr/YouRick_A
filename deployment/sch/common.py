"""Operational SCH/Web deployment helpers. No migration or service-start entry point."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess

from runtime import Endpoint, NETWORK_KEYS, CREDENTIALS, INSTALL

ROOT = Path(__file__).resolve().parents[2]
WEB = "yorik-web.service"
SCH = "yorik-sch.service"
QUAL = "yorik-web-sch-qualification.service"
UNITS = Path("/etc/systemd/system")
ENV = Path("/etc/yorik-web/preview.env")
ENGINE = Path("/usr/local/libexec/yorik-network/network_transaction.py")
JOURNAL = Path("/var/lib/yorik-network")
BASE = ("yorik-sdh.service", "yorik-system-monitor.service", "yorik-network-boot.service",
        "yorik-operator-isolation.service")

def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def trusted(path):
    for p in (path, *path.parents):
        s = p.lstat()
        check(stat.S_ISDIR(s.st_mode) and s.st_uid == 0 and not s.st_mode & 0o22,
              "Untrusted destination directory: "+str(p))


def copy(source, target, mode=0o644):
    s = source.lstat()
    check(stat.S_ISREG(s.st_mode), "Not a regular source: "+str(source))
    check(not target.exists() and not target.is_symlink(), "Destination exists: "+str(target))
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
    with os.fdopen(os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as src:
        check(stat.S_ISREG(os.fstat(src.fileno()).st_mode), "Source replaced")
        with target.open("xb") as dst:
            shutil.copyfileobj(src, dst)
    target.chmod(mode)


def tree(source, target):
    check(stat.S_ISDIR(source.lstat().st_mode), "Not a source directory: "+str(source))
    target.mkdir(parents=True, exist_ok=True, mode=0o755)
    for child in sorted(source.iterdir()):
        if child.name == "__pycache__" or child.suffix in (".pyc", ".pyo", ".pth"):
            continue
        if stat.S_ISDIR(child.lstat().st_mode):
            tree(child, target/child.name)
        else:
            copy(child, target/child.name)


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
        check(key not in values and key in set(NETWORK_KEYS),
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
