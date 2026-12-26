"""One-time, exact-baseline retirement of the superseded qualification launcher."""
import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from common import INSTALL, check, trusted, root_file, blob, copy
from runtime import Identities
from update_web import preflight, inventory, apply

OLD = "46bceb5fb1395fea29ccd039900944fca7a5cdeb"
NEW = "9cb34ebde6e2ffb5dd9ac5189210711f78c71b69"
WEB_RELEASE = {
    "app": "f8084aebc9358f9b584a3e8b6fd6da182c528415e871e70febdc64f5eb8094a2",
    "dist": "f07156f170935babeab96d289276a83d1baead9b7d267ffe2913b4070a849fcc",
}


def verify_artifacts(root, web_uid, web_gid, *, root_uid=0, root_gid=0):
    """Match only the old installer's static layout; never read credentials."""
    if not os.path.lexists(root):
        return False
    share = "home/.local/share/yorik-web"
    dirs = {".": (root_uid, root_gid, 0o700),
            **{name: (root_uid, web_gid, 0o750) for name in
               ("home", "home/.local", "home/.local/share", share)}}
    files = {"server.pem": (root_uid, root_gid, 0o644),
             "server.key": (web_uid, web_gid, 0o400),
             "pins.json": (root_uid, root_gid, 0o600),
             **{share+"/"+name: (web_uid, web_gid, 0o400) for name in
                ("preview-pin.json", "developer-pin.json")}}
    root_info = root.lstat()
    def visit(path, name):
        s = path.lstat()
        is_dir = name in dirs
        expected = (dirs if is_dir else files).get(name)
        check(expected is not None and
              (s.st_uid, s.st_gid, stat.S_IMODE(s.st_mode)) == expected and
              (stat.S_ISDIR(s.st_mode) if is_dir else stat.S_ISREG(s.st_mode) and s.st_nlink == 1) and
              s.st_dev == root_info.st_dev and not os.path.ismount(path),
              "Unexpected qualification artifact: "+name)
        if is_dir:
            children = {p.name: p for p in path.iterdir()}
            base = "" if name == "." else name+"/"
            expected_children = {n[len(base):] for n in (*dirs, *files)
                                 if n != "." and n.startswith(base) and "/" not in n[len(base):]}
            check(set(children) == expected_children, "Unexpected qualification directory inventory: "+name)
            for child, entry in children.items():
                visit(entry, base+child)
    visit(root, ".")
    return True


def main():
    before = preflight()  # includes exact unit, no qualification service, active core
    check(inventory() == WEB_RELEASE, "Unexpected installed Web release")
    trusted(INSTALL)
    ids = Identities.load()
    old = INSTALL/"qualification"
    exists = verify_artifacts(old, ids.web_uid, ids.web_gid)
    print("QUALIFICATION_INVENTORY_"+("VERIFIED" if exists else "ABSENT"), flush=True)
    target = INSTALL/"runtime.py"
    source = HERE/"runtime.py"
    check(blob(source.read_bytes()) == NEW, "Unexpected source runtime")
    def observe():
        root_file(target)
        check(target.stat().st_nlink == 1, "Runtime link count")
        return blob(target.read_bytes())
    version = observe()
    check(version in (OLD, NEW), "Unexpected installed runtime")
    if version == OLD:
        os.umask(0o022)
        with tempfile.TemporaryDirectory(prefix=".sch-runtime-", dir=INSTALL) as tmp:
            stage = Path(tmp)/"runtime.py"
            copy(source, stage)
            with stage.open("rb") as f:
                os.fsync(f.fileno())
            check(blob(stage.read_bytes()) == NEW, "Staged runtime mismatch")
            # Existing controlled Web stop / retirement / atomic exchange /
            # readiness path; SCH and unrelated services are not restarted.
            apply(target, stage, before, OLD, observe)
    check(observe() == NEW and inventory() == WEB_RELEASE, "Runtime or Web inventory changed")
    preflight()
    if verify_artifacts(old, ids.web_uid, ids.web_gid):
        shutil.rmtree(old)
        fd = os.open(INSTALL, os.O_RDONLY|os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    check(not os.path.lexists(old), "Qualification directory not retired")
    print("QUALIFICATION_RETIRED; OPERATIONAL_RUNTIME_ONLY", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("QUALIFICATION_RETIRE_FAILED:", type(error).__name__, str(error), file=sys.stderr)
        sys.exit(1)
