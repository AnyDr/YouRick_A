"""Install explicitly isolated qualification services; never change existing Web."""
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
INSTALL = Path("/usr/local/libexec/yorik-sch")
HERE = Path(__file__).resolve().parent
UNITS = ("yorik-sch.service", "yorik-web-sch-qualification.service")
CONFIG = {"/etc/sysusers.d/yorik-sch.conf": "yorik-sch.sysusers",
          "/etc/tmpfiles.d/yorik-sch.conf": "yorik-sch.tmpfiles",
          **{"/etc/systemd/system/"+name: name for name in UNITS}}


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def command(*args):
    result = subprocess.run(args, text=True, stdout=subprocess.PIPE,
                          env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"},
                          stderr=subprocess.PIPE if args[0] == "openssl" else None)
    if result.returncode:
        raise RuntimeError(f"{args[0]} failed ({result.returncode}): {result.stderr or ''}")
    return result.stdout.strip()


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


def write(path, data, mode=0o600):
    with path.open("x") as f:
        f.write(data)
    path.chmod(mode)


def main():
    check(os.getresuid() == (0, 0, 0) and len(sys.argv) == 4,
          "Usage (sudo): install_qualification.py BUILD GENERATED WEB_SITE_PACKAGES")
    os.umask(0o022)
    build, generated, deps = (Path(arg).resolve(strict=True) for arg in sys.argv[1:])
    check(deps.name == "site-packages", "Explicit Web venv site-packages required")
    old_pid = command("systemctl", "show", "-p", "MainPID", "--value", "yorik-web.service")
    check(old_pid.isdecimal() and int(old_pid)>0, "Existing Web must be active")
    for name in ("yorik-sdh.service", "yorik-system-monitor.service", "yorik-web.service"):
        check(command("systemctl", "is-active", name) == "active", "Inactive "+name)
    check((ROOT/"web/frontend/dist/index.html").is_file(), "Build frontend first")
    if not INSTALL.parent.exists():
        trusted(INSTALL.parent.parent)
        INSTALL.parent.mkdir(mode=0o755)
    trusted(INSTALL.parent)
    for target in (INSTALL, *(Path(p) for p in CONFIG)):
        check(not target.exists() and not target.is_symlink(), "Existing installation; stop for review: "+str(target))
        trusted(target.parent)
    for name in ("yorik-sch", "yorik-web", "yorik-sch-admin"):
        import grp, pwd
        for lookup in (grp.getgrnam, pwd.getpwnam):
            try:
                lookup(name)
            except KeyError:
                continue
            raise RuntimeError("Existing unrelated identity: "+name)
    check(not Path("/run/yorik-sch").exists() and not Path("/run/yorik-sch").is_symlink(),
          "Existing SCH runtime directory")
    # Fully stage before persistent account/config creation. No owner HOME is
    # changed; no user-owned package is executed by a privileged hook.
    with tempfile.TemporaryDirectory(prefix=".yorik-sch-", dir=INSTALL.parent) as tmp:
        stage = Path(tmp)/"bundle"
        stage.mkdir(mode=0o755)
        copy(HERE/"runtime.py", stage/"runtime.py")
        copy(build/"yorik_sch", stage/"bin/yorik_sch", 0o755)
        for name in ("ycl_transport", "sch_command", "sdh_state", "vision_worker"):
            p = name+"_v1_pb2.py"
            copy(generated/p, stage/"generated"/p)
        for folder in ("web/backend/app", "web/frontend/dist", "libraries/sch", "libraries/sdh",
                       "storage", "vision"):
            tree(ROOT/folder, stage/folder)
        for name in ("__init__.py", "protocol.py", "transport.py"):
            copy(ROOT/"libraries/ycl"/name, stage/"libraries/ycl"/name)
        copy(ROOT/"contracts/data_registry.json", stage/"contracts/data_registry.json")
        tree(deps, stage/"deps")
        q = stage/"qualification"
        q.mkdir(mode=0o755)
        command("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "7",
                "-subj", "/CN=YORIK-SCH-QUALIFICATION",
                "-addext", "subjectAltName=IP:127.0.0.1",
                "-keyout", str(q/"server.key"), "-out", str(q/"server.pem"))
        (q/"server.key").chmod(0o400)
        (q/"server.pem").chmod(0o644)
        pins = {}
        verifier_dir = q/"home/.local/share/yorik-web"
        verifier_dir.mkdir(parents=True, mode=0o750)
        for label, name in (("inspector", "preview-pin.json"), ("developer", "developer-pin.json")):
            pin = f"{secrets.randbelow(1000000):06d}"
            while pin in pins.values():
                pin = f"{secrets.randbelow(1000000):06d}"
            pins[label] = pin
            salt = secrets.token_bytes(16)
            digest = hashlib.pbkdf2_hmac("sha256", pin.encode("ascii"), salt, 600000)
            write(verifier_dir/name, json.dumps({"salt": salt.hex(), "hash": digest.hex()}), 0o400)
        write(q/"pins.json", json.dumps(pins))
        # Immutable source bundle and service units, root owned. No enable or
        # modification of the operational Web service or its polkit settings.
        for target, name in CONFIG.items():
            copy(HERE/name, Path(target))
        command("systemd-sysusers", "/etc/sysusers.d/yorik-sch.conf")
        from pwd import getpwnam
        user = getpwnam("yorik-web")
        for path in (q/"home", q/"home/.local", q/"home/.local/share", verifier_dir):
            os.chown(path, 0, user.pw_gid)
            path.chmod(0o750)
        for path in (q/"server.key", *verifier_dir.iterdir()):
            os.chown(path, user.pw_uid, user.pw_gid)
        stage.rename(INSTALL)
    command("systemd-tmpfiles", "--create", "/etc/tmpfiles.d/yorik-sch.conf")
    command("systemctl", "daemon-reload")
    check(command("systemctl", "show", "-p", "MainPID", "--value", "yorik-web.service")==old_pid,
          "Existing Web changed during installation")
    print("SCH_QUALIFICATION_INSTALLED; not enabled, no production cutover")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("SCH_INSTALL_FAILED:", error, file=sys.stderr)
        sys.exit(1)
