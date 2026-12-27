"""One-time Web hostname cutover. No profile switch, hardware or power commands."""
import argparse
import configparser
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import socket
import ssl
import tempfile
import time
from urllib.request import build_opener, HTTPSHandler, ProxyHandler

from update_web import (LIVE, CREDENTIALS, ROOT, JOURNAL, ENV, ENGINE, WEB, SCH,
    INSTALL, check, trusted, root_file, properties, ctl, command, idle_network,
    endpoint_env, credential_copy, Endpoint, tree, digest, inventory, preflight,
    exchange, sync_tree, Identities, no_process)

NAME = "yorik-a.local"
AVAHI = Path("/etc/avahi/avahi-daemon.conf")
LEAF = CREDENTIALS/"server.pem"
BACKUP = INSTALL/".hostname-backup"
EXTRA = ("yorik-ssm.service", "yorik-robot-logic.service",
         "yorik-storage.service", "yorik-vision.service")


def avahi_config(text):
    """Preserve unrelated daemon settings; publish the one approved IPv4 name."""
    config = configparser.ConfigParser(interpolation=None)
    config.read_string(text)
    desired = {"server": {"host-name":"yorik-a", "domain-name":"local",
                         "use-ipv4":"yes", "use-ipv6":"no", "allow-interfaces":"wlan0"},
               "publish": {"disable-publishing":"no", "publish-addresses":"yes"}}
    for section, values in desired.items():
        check(config.has_section(section), "Missing Avahi section: "+section)
        for key, value in values.items():
            config.set(section,key,value)
    # Keep comments and all settings outside the exact keys above.
    lines = text.splitlines(keepends=True)
    for section, values in desired.items():
        start = next(i for i,line in enumerate(lines) if line.strip()=="["+section+"]")
        end = next((i for i in range(start+1,len(lines)) if lines[i].lstrip().startswith("[")),len(lines))
        body = lines[start+1:end]
        for key,value in values.items():
            matches = [i for i,line in enumerate(body) if re.match(r"^\s*"+re.escape(key)+r"\s*=",line)]
            check(len(matches)<=1,"Duplicate Avahi setting: "+key)
            line = key+"="+value+"\n"
            if matches: body[matches[0]]=line
            else: body.insert(0,line)
        lines[start+1:end]=body
    result="".join(lines)
    parsed=configparser.ConfigParser(interpolation=None)
    parsed.read_string(result)
    check(all(parsed.get(s,k)==v for s,values in desired.items() for k,v in values.items()),
          "Avahi configuration verification failed")
    return result


def fsync_dir(path):
    fd=os.open(path,os.O_DIRECTORY)
    try: os.fsync(fd)
    finally: os.close(fd)


def replace_file(dest, source):
    root_file(dest)
    old=dest.stat()
    with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as f:
        temp=Path(f.name)
        try:
            f.write(source.read_bytes());f.flush()
            os.fchmod(f.fileno(),old.st_mode & 0o777)
            os.fchown(f.fileno(),old.st_uid,old.st_gid)
            os.fsync(f.fileno())
            os.replace(temp,dest);fsync_dir(dest.parent)
        finally:
            temp.unlink(missing_ok=True)


def validate_leaf(path):
    ca=CREDENTIALS/"ca.pem"
    for ip in {"192.168.10.1","192.168.178.88",Endpoint.parse(endpoint_env(ENV.read_text())).host}:
        command("openssl","verify","-x509_strict","-purpose","sslserver","-verify_ip",ip,"-CAfile",str(ca),str(path))
    command("openssl","verify","-x509_strict","-purpose","sslserver","-verify_hostname",NAME,"-CAfile",str(ca),str(path))
    check(command("openssl","x509","-in",str(path),"-pubkey","-noout")==
          command("openssl","pkey","-in",str(CREDENTIALS/"server.key"),"-pubout"),"TLS key mismatch")


def stop_web():
    ctl("stop",WEB)
    check(properties(WEB,"ActiveState","MainPID")=={"ActiveState":"inactive","MainPID":"0"},"Web did not stop")
    no_process(Identities.load().web_uid)
    grant=json.loads(command("/usr/bin/python3","-I","-B",str(INSTALL/"runtime.py"),"inspect"))
    check(not grant["active"] and not grant["fault"],"SCH Web grant not retired")


def alias_health():
    ep=Endpoint.parse(endpoint_env(ENV.read_text()))
    context=ssl.create_default_context(cafile=str(CREDENTIALS/"ca.pem"))
    context.verify_flags |= ssl.VERIFY_X509_STRICT
    opener=build_opener(ProxyHandler({}),HTTPSHandler(context=context))
    deadline=time.monotonic()+15
    while time.monotonic()<deadline:
        try:
            addresses={a[4][0] for a in socket.getaddrinfo(NAME,8000,socket.AF_INET,socket.SOCK_STREAM)}
            if addresses=={ep.host}:
                with opener.open("https://"+NAME+":8000/api/v1/development/session",timeout=2) as response:
                    payload=json.load(response)
                if payload["state"]=="AUTH_REQUIRED" and payload["hardware_dispatch"] is False:
                    return
        except (OSError,ValueError,KeyError):
            pass
        time.sleep(.5)
    raise RuntimeError("Fixed hostname mDNS/TLS/session health not confirmed")


def start_and_check(before, *, alias):
    ctl("start",WEB)
    check(ctl("is-active",WEB)=="active","Web not ready")
    check(all(properties(u,"ActiveState","MainPID")==v for u,v in before.items()),"Unrelated service changed")
    command("/usr/bin/python3","-E","-B",str(ENGINE),"check")
    if alias: alias_health()


def install(args):
    before=preflight()
    before.update({u:properties(u,"ActiveState","MainPID") for u in EXTRA})
    check(all(v["ActiveState"]=="active" for v in before.values()),"Dependencies not ready")
    check(ctl("is-active","avahi-daemon.service")=="active","Existing Avahi required")
    root_file(AVAHI);root_file(LEAF)
    expected={"app":args.app_sha,"dist":args.dist_sha}
    check(inventory()==expected,"Installed Web differs from explicitly observed baseline")
    check(not BACKUP.exists() and not BACKUP.is_symlink(),"Hostname backup already exists")
    BACKUP.mkdir(mode=0o700);fsync_dir(BACKUP.parent)
    stage=BACKUP/"web"
    web_exchanged=certificate_changed=avahi_changed=stopped=False
    try:
        tree(ROOT/"web/backend/app",stage/"backend/app")
        tree(args.dist,stage/"frontend/dist")
        check((stage/"frontend/dist/index.html").is_file() and (stage/"frontend/dist/assets").is_dir(),"Frontend production build required")
        credential_copy(args.certificate,BACKUP/"candidate.cer",int(os.environ["SUDO_UID"]))
        command("openssl","x509","-inform","DER","-in",str(BACKUP/"candidate.cer"),"-out",str(BACKUP/"candidate.pem"))
        validate_leaf(BACKUP/"candidate.pem")
        shutil.copy2(LEAF,BACKUP/"old.pem")
        shutil.copy2(AVAHI,BACKUP/"old-avahi.conf")
        (BACKUP/"candidate-avahi.conf").write_text(avahi_config(AVAHI.read_text()))
        sync_tree(BACKUP)
        with (JOURNAL/"lock").open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            idle_network()
            check(inventory()==expected and LEAF.read_bytes()==(BACKUP/"old.pem").read_bytes()
                  and AVAHI.read_bytes()==(BACKUP/"old-avahi.conf").read_bytes(),"Baseline changed")
            try:
                stopped=True
                stop_web()
                check(inventory()==expected,"Baseline changed after stop")
                exchange(LIVE,stage);web_exchanged=True;fsync_dir(LIVE.parent);fsync_dir(BACKUP)
                certificate_changed=True
                replace_file(LEAF,BACKUP/"candidate.pem")
                avahi_changed=True
                replace_file(AVAHI,BACKUP/"candidate-avahi.conf")
                ctl("restart","avahi-daemon.service")
                start_and_check(before,alias=True)
                idle_network()
                result=inventory()
                (BACKUP/"accepted.json").write_text(json.dumps({"old":expected,"new":result})+"\n")
                sync_tree(BACKUP)
                print(json.dumps({"result":"YORIK_HOSTNAME_READY","hostname":NAME,**result}),flush=True)
            except Exception:
                if stopped:
                    ctl("stop",WEB)
                    if web_exchanged:
                        exchange(LIVE,stage);fsync_dir(LIVE.parent);fsync_dir(BACKUP)
                    if certificate_changed: replace_file(LEAF,BACKUP/"old.pem")
                    if avahi_changed:
                        replace_file(AVAHI,BACKUP/"old-avahi.conf");ctl("restart","avahi-daemon.service")
                    start_and_check(before,alias=False)
                    check(inventory()==expected,"Rollback inventory mismatch")
                print("HOSTNAME_INSTALL_RESTORED_PREVIOUS_RELEASE",flush=True)
                raise
    except Exception:
        if not stopped:
            shutil.rmtree(BACKUP);fsync_dir(BACKUP.parent)
        else:
            print("Hostname backup retained at "+str(BACKUP),flush=True)
        raise


def rollback():
    before=preflight()
    before.update({u:properties(u,"ActiveState","MainPID") for u in EXTRA})
    trusted(BACKUP)
    root_file(BACKUP/"accepted.json")
    record=json.loads((BACKUP/"accepted.json").read_text())
    check(inventory()==record["new"],"Web changed after hostname cutover; do not overwrite")
    stage=BACKUP/"web"
    check({"app":digest(stage/"backend/app",0),"dist":digest(stage/"frontend/dist",0)}==record["old"],"Backup mismatch")
    check(LEAF.read_bytes()==(BACKUP/"candidate.pem").read_bytes() and
          AVAHI.read_bytes()==(BACKUP/"candidate-avahi.conf").read_bytes(),"Hostname settings changed")
    with (JOURNAL/"lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        idle_network()
        check(inventory()==record["new"],"Release changed before rollback")
        stop_web()
        exchange(LIVE,stage);fsync_dir(LIVE.parent);fsync_dir(BACKUP)
        replace_file(LEAF,BACKUP/"old.pem")
        replace_file(AVAHI,BACKUP/"old-avahi.conf")
        ctl("restart","avahi-daemon.service")
        start_and_check(before,alias=False)
        check(inventory()==record["old"],"Restored inventory mismatch")
        print("YORIK_HOSTNAME_ROLLBACK_PASS",flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="action",required=True)
    a=sub.add_parser("install")
    a.add_argument("certificate",type=Path)
    a.add_argument("dist",type=Path)
    a.add_argument("app_sha")
    a.add_argument("dist_sha")
    sub.add_parser("rollback")
    args=parser.parse_args()
    check(os.getresuid()==(0,0,0),"Run with sudo")
    os.umask(0o022)
    if args.action=="install": install(args)
    else: rollback()

if __name__=="__main__":
    main()
