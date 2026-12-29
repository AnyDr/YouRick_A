"""Read-only inventory and root-private staging for the optional Motion release.

No installed file replacement, account creation, systemd mutation or CAN.
An explicit, reviewed cutover must consume the frozen inventory/archives later.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
CORE = Path("/usr/local/libexec/yorik-core")
SCH = Path("/usr/local/libexec/yorik-sch")
UNITS = Path("/etc/systemd/system")
BUNDLE = Path("/var/lib/yorik-motion-release")
AFFECTED = ("yorik-web.service", "yorik-vision.service", "yorik-robot-logic.service",
            "yorik-ssm.service", "yorik-storage.service", "yorik-sch.service",
            "yorik-system-monitor.service", "yorik-sdh.service")
PRESERVED = ("yorik-logger.service", "yorik-network-boot.service",
             "yorik-operator-isolation.service")
MOTION = "yorik-motion.service"
BUILD_FILES = ("motion/yorik_motion", "motion/yorik_motion_bridge_wire_tests",
               "sch/yorik_sch", "sdh/yorik_sdh", "generated/ycl_transport_v1_pb2.py",
               "generated/sdh_state_v1_pb2.py", "generated/motion_command_v1_pb2.py")


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def trusted(path):
    for entry in (path, *path.parents):
        st = entry.lstat()
        require(stat.S_ISDIR(st.st_mode) and st.st_uid == st.st_gid == 0
                and not st.st_mode & 0o022, "Untrusted root directory: " + str(entry))


def sha(path, mode=None):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        require(stat.S_ISREG(info.st_mode), "Not a regular artifact: " + str(path))
        if mode is not None:
            require(info.st_uid == info.st_gid == 0 and stat.S_IMODE(info.st_mode) == mode,
                    "Unexpected installed artifact metadata: " + str(path))
        return hashlib.file_digest(stream, "sha256").hexdigest()


def items(build):
    # Destinations are fixed, not learned from a user-supplied manifest.
    return {
        CORE / "core_runtime.py": (ROOT / "deployment/core/core_runtime.py", 0o644, True),
        SCH / "runtime.py": (ROOT / "deployment/sch/runtime.py", 0o644, True),
        CORE / "bin/yorik_sdh": (build / "sdh/yorik_sdh", 0o755, True),
        SCH / "bin/yorik_sch": (build / "sch/yorik_sch", 0o755, True),
        CORE / "motion_runtime.py": (ROOT / "deployment/core/motion_runtime.py", 0o644, False),
        CORE / "bin/yorik_motion": (build / "motion/yorik_motion", 0o755, False),
        Path("/etc/sysusers.d/yorik-motion.conf"): (ROOT / "deployment/motion/yorik-motion.sysusers", 0o644, False),
        Path("/etc/tmpfiles.d/yorik-motion.conf"): (ROOT / "deployment/motion/yorik-motion.tmpfiles", 0o644, False),
        UNITS / MOTION: (ROOT / "deployment/motion/yorik-motion.service", 0o644, False),
        UNITS / "yorik-sdh.service.d/70-yorik-motion.conf":
            (ROOT / "deployment/motion/sdh-motion.conf", 0o644, False),
        UNITS / "yorik-sch.service.d/70-yorik-motion.conf":
            (ROOT / "deployment/motion/sch-motion.conf", 0o644, False),
    }


def file_inventory(entries):
    result = {}
    for dest, (source, mode, old) in entries.items():
        # A new drop-in directory may not exist yet; validate nearest ancestor.
        parent = dest.parent
        while not os.path.lexists(parent):
            parent = parent.parent
        trusted(parent)
        require(os.path.lexists(dest) == old, "Unexpected artifact presence: " + str(dest))
        result[str(dest)] = {"old": sha(dest, mode) if old else None, "new": sha(source),
                             "mode": mode}
    return result


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def token(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def command(*args):
    return subprocess.check_output(args, text=True, timeout=30,
                                   env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"}).strip()


def read_small(path, limit=16384):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        require(stat.S_ISREG(os.fstat(stream.fileno()).st_mode), "Invalid receipt")
        data = stream.read(limit + 1)
    require(len(data) <= limit, "Oversized receipt")
    return data.decode("utf-8")


def checkout_head():
    head = command("git", "-c", "safe.directory=" + str(ROOT), "-C", str(ROOT), "rev-parse", "HEAD")
    require(command("git", "-c", "safe.directory=" + str(ROOT), "-C", str(ROOT),
                    "branch", "--show-current") == "main", "Only main is supported")
    command("git", "-c", "safe.directory=" + str(ROOT), "-C", str(ROOT), "diff", "--quiet", "HEAD", "--", ".")
    return head


def build_head(build):
    head = checkout_head()
    require(read_small(build / "source-head").strip() == head, "Build HEAD differs from checkout")
    return head


def build_inventory(build):
    # Do not interpret file paths in a user-writable checksum manifest.
    receipt = json.loads(read_small(build / "build.json"))
    require(isinstance(receipt, dict) and set(receipt) == set(BUILD_FILES),
            "Unexpected build receipt inventory")
    observed = {name: sha(build / name) for name in BUILD_FILES}
    require(receipt == observed, "Build artifact changed after source checks")
    return observed


def installed_inventory():
    # Reuse the accepted read-only operational checks. This is logical IDLE
    # and deny-only SSM, not physical standstill proof.
    sys.path[:0] = [str(ROOT / "deployment/core"), str(ROOT / "deployment/sch")]
    from update_vision_hud import properties, idle_network, operational
    import grp
    import pwd
    require(not any(UNITS.glob(".yorik-*-maintenance")), "Maintenance fence already present")
    require(not any(os.path.lexists(Path("/run/yorik-sch/private") / p)
                    for p in ("power.fence", "network.fence")), "Power/network maintenance outstanding")
    idle_network()
    units = {u: properties(u, "ActiveState", "MainPID", "FragmentPath", "DropInPaths", "UnitFileState")
             for u in (*AFFECTED, *PRESERVED)}
    require(all(v["ActiveState"] == "active" for v in units.values()), "Baseline service not active")
    require(all(int(units[u]["MainPID"]) > 0 for u in (*AFFECTED, PRESERVED[0])),
            "Baseline owner missing")
    unit_files = {}
    for value in units.values():
        for name in (value["FragmentPath"], *value["DropInPaths"].split()):
            path = Path(name)
            require(path.is_absolute(), "Unexpected unit path")
            trusted(path.parent)
            unit_files[name] = sha(path, 0o644)
    require(properties(MOTION, "LoadState")["LoadState"] == "not-found", "Motion already installed")
    for lookup, name in ((pwd.getpwnam, "yorik-motion"), (grp.getgrnam, "yorik-sdh-motion"),
                         (grp.getgrnam, "yorik-motion-command")):
        try:
            lookup(name)
        except KeyError:
            continue
        raise RuntimeError("Pre-existing Motion identity: " + name)
    require(not os.path.lexists(Path("/run/yorik-motion")) and
            not os.path.lexists(Path("/run/yorik-core/ipc/motion")), "Motion runtime path already exists")
    return {"units": units, "identities": operational(), "unit_files": unit_files}


def inspect(build):
    # This historical installer replaces only newly introduced Motion and two
    # native services. It must not stage a newer shared Registry in isolation.
    require(json.loads((ROOT / "contracts/data_registry.json").read_text())["registry_revision"] == 10,
            "Initial Motion installer requires Registry 10; use a coordinated Registry upgrade")
    return {**installed_inventory(), "head": build_head(build),
            "build": build_inventory(build), "files": file_inventory(items(build))}


def copy_verified(src, dst, mode, expected):
    fd = os.open(src, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as incoming, dst.open("xb") as out:
        require(stat.S_ISREG(os.fstat(incoming.fileno()).st_mode), "Source replaced")
        h = hashlib.sha256()
        for block in iter(lambda: incoming.read(1024 * 1024), b""):
            out.write(block)
            h.update(block)
        require(h.hexdigest() == expected, "Source hash changed: " + str(src))
        os.fchmod(out.fileno(), mode)
        out.flush()
        os.fsync(out.fileno())
    require(sha(dst, mode) == expected, "Archive mismatch")


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def verify_generated(frozen, tmp):
    output = Path(tmp) / "regenerated"
    output.mkdir(mode=0o700)
    contracts = ROOT / "contracts"
    paths = [contracts / name for name in ("ycl/v1", "sdh/v1", "motion/v1")]
    schemas = ("ycl_transport_v1.proto", "sdh_state_v1.proto", "motion_command_v1.proto")
    # Root-side Python must use exact generated sources, not arbitrary modules
    # placed by a build user in the generated directory.
    command("/usr/bin/protoc", *("-I" + str(p) for p in paths),
            "--python_out=" + str(output), *(str(p / n) for p, n in zip(paths, schemas)))
    for schema in schemas:
        name = schema.replace(".proto", "_pb2.py")
        require(sha(output / name) == sha(frozen / "generated" / name),
                "Generated contract mismatch: " + name)


def stage(build, approved):
    baseline = inspect(build)
    require(token(baseline) == approved, "Inventory changed or not approved")
    trusted(BUNDLE.parent)
    require(not os.path.lexists(BUNDLE), "Existing release bundle; inspect before proceeding")
    with tempfile.TemporaryDirectory(prefix=".yorik-motion-stage-", dir=BUNDLE.parent) as tmp:
        archive = Path(tmp) / "bundle"
        archive.mkdir(mode=0o700)
        # Freeze the exact bytes before running root-orchestrated qualification.
        # Test children only receive copies in sacrificial /run directories.
        frozen = Path(tmp) / "qualification"
        frozen.mkdir(mode=0o700)
        for name, expected in baseline["build"].items():
            dest = frozen / name
            dest.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            copy_verified(build / name, dest, 0o644 if name.endswith(".py") else 0o755, expected)
        verify_generated(frozen, tmp)
        subprocess.run(["/usr/bin/python3", "-I", "-B", str(ROOT / "tests/accept_motion_capabilities.py"),
                        "--build", str(frozen)], check=True)
        require(inspect(build) == baseline, "Baseline changed during qualification")
        for folder in ("previous", "candidate"):
            (archive / folder).mkdir(mode=0o700)
        manifest = {"phase": "STAGED", "inventory": baseline, "approval": approved, "archives": {}}
        for index, (dest, (source, mode, old)) in enumerate(items(build).items()):
            name = f"{index:02d}-{dest.name}"
            evidence = baseline["files"][str(dest)]
            if old:
                copy_verified(dest, archive / "previous" / name, mode, evidence["old"])
            candidate = frozen / source.relative_to(build) if source.is_relative_to(build) else source
            copy_verified(candidate, archive / "candidate" / name, mode, evidence["new"])
            manifest["archives"][str(dest)] = name
        path = archive / "manifest.json"
        with path.open("xb") as out:
            os.fchmod(out.fileno(), 0o600)
            out.write(canonical(manifest))
            out.flush()
            os.fsync(out.fileno())
        for folder in (archive / "previous", archive / "candidate", archive):
            sync_dir(folder)
        require(inspect(build) == baseline and not os.path.lexists(BUNDLE), "Baseline changed before staging")
        os.rename(archive, BUNDLE)
        sync_dir(BUNDLE.parent)
    print("MOTION_RELEASE_STAGED (installed services and files unchanged)")


def main():
    require(os.getuid() == os.geteuid() == 0, "Root required for installed inventory")
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("inventory", "stage"))
    parser.add_argument("build", type=Path)
    parser.add_argument("--approved-inventory")
    args = parser.parse_args()
    build = args.build.resolve(strict=True)
    if args.action == "inventory":
        value = inspect(build)
        print(json.dumps({"inventory": value, "approval": token(value)}, indent=2))
    else:
        require(args.approved_inventory is not None, "Explicit reviewed inventory digest required")
        stage(build, args.approved_inventory)


if __name__ == "__main__":
    main()
