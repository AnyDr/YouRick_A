"""Promote a verified Web release or explicit credentials; no legacy fallback."""
import argparse
import ctypes
import fcntl
import getpass
import hmac
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from cutover import (BASE, WEB, SCH, QUAL, UNITS, JOURNAL, ENV, ENGINE, CREDENTIALS,
                     INSTALL, ROOT, check, trusted, tree, root_file, properties, ctl,
                     command, idle_network, endpoint_env, credential_copy, Endpoint)
from runtime import Identities, no_process

LIVE = INSTALL/"web"
NAMES = ("server.pem", "server.key", "ca.pem", "preview-pin.json", "developer-pin.json")


def digest(folder, owner=None):
    """Hash the complete relative path/type/content inventory; reject links."""
    result = hashlib.sha256()
    def visit(path):
        info = path.lstat()
        if owner is not None:
            check(info.st_uid == owner and not info.st_mode & 0o022,
                  "Untrusted installed entry: "+str(path))
        relative = os.fsencode(path.relative_to(folder))
        if stat.S_ISDIR(info.st_mode):
            result.update(b"D"+relative+b"\0")
            for child in sorted(path.iterdir()):
                visit(child)
        else:
            check(stat.S_ISREG(info.st_mode), "Not a regular file: "+str(path))
            result.update(b"F"+relative+b"\0")
            with path.open("rb") as file:
                result.update(hashlib.file_digest(file,"sha256").digest())
    visit(folder)
    return result.hexdigest()


def exchange(first, second):
    # Both trees are complete, root-owned and on the same filesystem.
    # Linux atomic directory exchange avoids a missing or mixed runtime.
    libc = ctypes.CDLL(None,use_errno=True)
    rename = libc.renameat2
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int,
                       ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(-100,os.fsencode(first),-100,os.fsencode(second),2):
        error = ctypes.get_errno()
        raise OSError(error,os.strerror(error))


def sync_tree(folder):
    for parent, dirs, files in os.walk(folder,topdown=False):
        for name in files + ["."]:
            with_fd = os.open(Path(parent)/name,os.O_RDONLY|os.O_NOFOLLOW)
            try:
                os.fsync(with_fd)
            finally:
                os.close(with_fd)


def inventory():
    trusted(LIVE)
    check(set(p.name for p in LIVE.iterdir())=={"backend","frontend"} and
          set(p.name for p in (LIVE/"backend").iterdir())=={"app"} and
          set(p.name for p in (LIVE/"frontend").iterdir())=={"dist"},
          "Unexpected installed Web tree")
    digest(LIVE,0)
    return {"app":digest(LIVE/"backend/app",0), "dist":digest(LIVE/"frontend/dist",0)}


def preflight():
    check(os.getresuid()==(0,0,0), "Run with sudo")
    unit = properties(WEB,"User","FragmentPath","DropInPaths","ActiveState","MainPID","UnitFileState")
    root_file(UNITS/WEB)
    check((UNITS/WEB).read_bytes()==(ROOT/"deployment/systemd"/WEB).read_bytes() and
          unit["User"]=="yorik-web" and unit["FragmentPath"]==str(UNITS/WEB) and
          unit["DropInPaths"]=="" and unit["ActiveState"]=="active" and
          unit["UnitFileState"]=="enabled" and int(unit["MainPID"])>0,
          "Operational Web baseline differs")
    check(properties(QUAL,"LoadState")["LoadState"]=="not-found","Qualification unit present")
    before = {name:properties(name,"ActiveState","MainPID") for name in (*BASE,SCH)}
    check(all(v["ActiveState"]=="active" for v in before.values()),"Dependencies not ready")
    trusted(JOURNAL)
    root_file(JOURNAL/"lock")
    root_file(ENV)
    root_file(ENGINE)
    command("/usr/bin/python3","-E","-B",str(ENGINE),"check")
    return before


def credential_stage(source,destination):
    uid = int(os.environ["SUDO_UID"])
    check(uid>0 and set(p.name for p in source.iterdir())==set(NAMES),"Explicit five-file candidate required")
    trusted(CREDENTIALS)
    check(CREDENTIALS.stat().st_mode & 0o777==0o700 and
          set(p.name for p in CREDENTIALS.iterdir())==set(NAMES),"Unexpected credential store")
    for name in NAMES:
        current = CREDENTIALS/name
        root_file(current)
        check(current.stat().st_mode & 0o777==0o600,"Unexpected credential mode")
        credential_copy(source/name,destination/name,uid,name.endswith((".key",".json")))
    check((destination/"ca.pem").read_bytes()==(CREDENTIALS/"ca.pem").read_bytes(),
          "CA rotation requires separate procedure")
    # Validate that the explicit candidate represents two distinct PINs.
    # Same verifier format/iteration count as app.sessions.preview; no raw PIN
    # or verifier is written to the logs or command line.
    pins = []
    for name in ("preview-pin.json","developer-pin.json"):
        pin = getpass.getpass(("Inspector" if name.startswith("preview") else "Developer")+" candidate PIN: ")
        record = json.loads((destination/name).read_text())
        check(len(pin)==6 and pin.isascii() and pin.isdecimal() and
              hmac.compare_digest(hashlib.pbkdf2_hmac("sha256",pin.encode("ascii"),
                  bytes.fromhex(record["salt"]),600_000),bytes.fromhex(record["hash"])),
              "Candidate PIN does not match verifier")
        pins.append(pin)
    check(pins[0]!=pins[1],"Inspector and Developer PINs must differ")
    del pins, pin
    endpoint = Endpoint.parse(endpoint_env(ENV.read_text()))
    for ip in {endpoint.host,"192.168.10.1"}:
        command("openssl","verify","-x509_strict","-verify_ip",ip,"-CAfile",
                str(destination/"ca.pem"),str(destination/"server.pem"))
    check(command("openssl","x509","-in",str(destination/"server.pem"),"-pubkey","-noout")==
          command("openssl","pkey","-in",str(destination/"server.key"),"-pubout"),"TLS key mismatch")


def apply(destination, stage, before, expected, observe):
    sync_tree(stage)
    with (JOURNAL/"lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        idle_network()
        check(observe()==expected,"Installed baseline changed")
        print("WEB_UPDATE_PREFLIGHT_PASS",flush=True)
        ctl("stop",WEB)
        check(properties(WEB,"ActiveState","MainPID")=={"ActiveState":"inactive","MainPID":"0"},
              "Web did not stop")
        no_process(Identities.load().web_uid)
        grant = json.loads(command("/usr/bin/python3","-I","-B",str(INSTALL/"runtime.py"),"inspect"))
        check(not grant["active"] and not grant["fault"],"SCH Web grant not retired")
        check(observe()==expected,"Installed baseline changed after stop")
        exchange(destination,stage)
        for parent in (destination.parent,stage.parent):
            fd=os.open(parent,os.O_RDONLY|os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        print("WEB_UPDATE_EXCHANGED",flush=True)
    ctl("start",WEB)
    check(ctl("is-active",WEB)=="active","Web not ready")
    check(all(properties(name,"ActiveState","MainPID")==value for name,value in before.items()),
          "Unrelated dependency changed")
    command("/usr/bin/python3","-E","-B",str(ENGINE),"check")
    print("WEB_UPDATE_READY",flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="action",required=True)
    sub.add_parser("inspect")
    release=sub.add_parser("release")
    release.add_argument("baseline_app",type=Path)
    release.add_argument("expected_dist")
    release.add_argument("new_dist",type=Path)
    credentials=sub.add_parser("credentials")
    credentials.add_argument("candidate",type=Path)
    args=parser.parse_args()
    check(os.getresuid()==(0,0,0),"Run with sudo")
    if args.action=="inspect":
        print(json.dumps(inventory()))
        return
    before=preflight()
    os.umask(0o022)
    if args.action=="release":
        previous=inventory()
        check(previous["app"]==digest(args.baseline_app) and
              re.fullmatch(r"[a-f0-9]{64}",args.expected_dist) and previous["dist"]==args.expected_dist,
              "Installed Web does not match explicit baseline")
        with tempfile.TemporaryDirectory(prefix=".web-update-",dir=LIVE.parent) as tmp:
            stage=Path(tmp)/"web"
            tree(ROOT/"web/backend/app",stage/"backend/app")
            tree(args.new_dist,stage/"frontend/dist")
            check((stage/"frontend/dist/index.html").is_file() and (stage/"frontend/dist/assets").is_dir(),
                  "Frontend production build required")
            new=digest(stage,0)
            apply(LIVE,stage,before,previous,inventory)
            check(digest(LIVE,0)==new,"Installed release mismatch")
            print(json.dumps({"result":"WEB_RELEASE_UPDATED",**inventory()}),flush=True)
    else:
        with tempfile.TemporaryDirectory(prefix=".credential-update-",dir=CREDENTIALS.parent) as tmp:
            stage=Path(tmp)/"credentials"
            stage.mkdir(mode=0o700)
            previous=digest(CREDENTIALS,0)
            credential_stage(args.candidate,stage)
            new=digest(stage,0)
            apply(CREDENTIALS,stage,before,previous,lambda:digest(CREDENTIALS,0))
            check(digest(CREDENTIALS,0)==new,"Installed credential mismatch")
            print("WEB_CREDENTIALS_UPDATED",flush=True)


if __name__=="__main__":
    try:
        main()
    except Exception as error:
        print("WEB_UPDATE_FAILED:",type(error).__name__,str(error),file=sys.stderr)
        sys.exit(1)
