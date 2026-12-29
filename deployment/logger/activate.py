"""One coordinated C.2.3 release on the owner-verified operational baseline.

Install and probe independent Logger first. No command to robot, camera, network
or catalogue. Persistent condition fences and a single root-only rollback
bundle survive a failed/interrupting cutover. Rollback is explicit.
"""
import argparse
import fcntl
import grp
import hashlib
import json
import os
from pathlib import Path
import pwd
import stat
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / "deployment/logger"
sys.path[:0] = [str(ROOT / "deployment/core"), str(ROOT / "deployment/sch")]
from update_vision_hud import (CORE, CMD, SDH, SCH, MON, SSM, LOGIC, WEB, UNITS, JOURNAL,
    BASE, REGISTRY, sync_parent, new_file, trusted, check, copy, digest, ctl, properties,
    idle_network, installed_sha, stopped, wait_state, storage_ready, camera_ready,
    operational, command, root_file, ENGINE)
from update_registry9 import STORAGE, VISION

LOGGER = "yorik-logger.service"
INSTALL = Path("/usr/local/libexec/yorik-logger")
DATA = Path("/var/lib/yorik-logger")
IPC = Path("/run/yorik-logger")
BUNDLE = Path("/var/lib/yorik-logger-release")
MARK = UNITS / ".yorik-logger-maintenance"
GATE = "90-yorik-logger-maintenance.conf"
GATE_TEXT = "[Unit]\nConditionPathExists=!" + str(MARK) + "\n"
STOP = (WEB, VISION, LOGIC, SSM, SCH)
ACCOUNTS = ("yorik-web", "yorik-vision", "yorik-logic", "yorik-ssm", "yorik-sch")
KEEP = (*BASE, STORAGE)
GROUPS = ("yorik-logger", "yorik-logger-sch", "yorik-logger-ssm",
          "yorik-logger-logic", "yorik-logger-read",
          "yorik-logger-motion", "yorik-logger-web")
SYSUSERS = Path("/etc/sysusers.d/yorik-logger.conf")
TMPFILES = Path("/etc/tmpfiles.d/yorik-logger.conf")
DROPINS = {u: UNITS / (u + ".d") / ("60-yorik-logger-" + name + ".conf")
           for u, name in ((SCH, "sch"), (SSM, "ssm"), (LOGIC, "logic"))}
WEB_READ = UNITS / (WEB + ".d") / "60-yorik-logger-web.conf"
EVENTS_BUNDLE = BUNDLE / "events"
UTC_BUNDLE = BUNDLE / "utc"
UNITS_SOURCE = {u: ROOT / "deployment" / ("sch" if u == SCH else "systemd") / u for u in STOP}
# Exact preflight SHA256 from owner target, 28 Dec 2026; wrapper hashes also
# match prior accepted source b529474. Binary hashes identify installed bytes.
ARTIFACTS = {
    CMD / "runtime.py": ("sch-runtime.py", ROOT / "deployment/sch/runtime.py", 0o644,
        "8f3c2cb0ca0057258147037a5d757cd2a22590b5fb73856b18d5ac349a103692"),
    CMD / "bin/yorik_sch": ("yorik_sch", "sch/yorik_sch", 0o755,
        "728926ea6e359bee6967fa1e4e84db7b25adb160dd5560428bb910e5d9b5c45c"),
    CORE / "ssm_runtime.py": ("ssm_runtime.py", ROOT / "deployment/core/ssm_runtime.py", 0o644,
        "9f9a4d64c4355c9d5f3679b11e43adb7c1e3cd8de4dbd128a9896c8aa11649e1"),
    CORE / "logic_runtime.py": ("logic_runtime.py", ROOT / "deployment/core/logic_runtime.py", 0o644,
        "e7e5fe3e145092f24e97c60987f42561f5c90aded6c4b691cc4aad746f55b94b"),
    CORE / "bin/yorik_ssm": ("yorik_ssm", "ssm/yorik_ssm", 0o755,
        "4f61ed76b89628097ad326e01ba3f9ed36a53c236eb5bcd9fbbd8ea5a0a5ed04"),
    CORE / "bin/yorik_robot_logic": ("yorik_robot_logic", "robot_logic/robot_logic_probe", 0o755,
        "70d2f1981a0eaeeb2c0e19c65d15ada41b96d582f83d8953a26c9a7d632445f9"),
}


def exists(path):
    return os.path.lexists(path)


def sha(path, mode):
    return installed_sha(path, mode)


def source_matches(pos, source, mode):
    check(sha(pos, mode) == hashlib.sha256(source.read_bytes()).hexdigest(),
          "Unexpected installed file: " + str(pos))


def root_dir(path, mode=0o755):
    trusted(path.parent)
    if not exists(path):
        path.mkdir(mode=mode)
        sync_parent(path)
    trusted(path)
    st = path.lstat()
    check(st.st_gid == 0 and stat.S_IMODE(st.st_mode) == mode,
          "Unexpected directory metadata: " + str(path))


def sync_file(path):
    with path.open("rb") as f:
        os.fsync(f.fileno())


def atomic_copy(source, destination, mode, *, previous=None):
    """Same-filesystem atomic replacement; never replace an unexpected entry."""
    trusted(destination.parent)
    with tempfile.TemporaryDirectory(prefix=".logger-stage-", dir=destination.parent) as tmp:
        candidate = Path(tmp) / "candidate"
        copy(source, candidate, mode)
        sync_file(candidate)
        expected = sha(candidate, mode)
        if previous is None:
            check(not exists(destination), "Expected absent destination: " + str(destination))
        else:
            check(sha(destination, mode) == previous, "Destination changed: " + str(destination))
        os.replace(candidate, destination)
        sync_parent(destination)
        check(sha(destination, mode) == expected, "Installed file changed: " + str(destination))
        return expected


def tracked():
    return {str(p): sha(p, mode) for p, (_, _, mode, _) in ARTIFACTS.items()}


def original():
    return {str(p): old for p, (_, _, _, old) in ARTIFACTS.items()}


def preserved():
    units = {u: properties(u, "ActiveState", "MainPID") for u in KEEP}
    check(all(v["ActiveState"] == "active" for v in units.values()), "Preserved service not active")
    check(all(int(units[u]["MainPID"]) > 0 for u in (SDH, MON, STORAGE)), "Missing preserved process")
    for p in REGISTRY:
        source_matches(p, ROOT / "contracts/data_registry.json", 0o644)
    return {"units": units, "files": {str(p): digest(p, 0) for p in
            (*REGISTRY, CORE / "bin/yorik_sdh", CORE / "bin/yorik_system_monitor",
             CORE / "peripheral_runtime.py", CORE / "core_runtime.py", ENGINE,
             JOURNAL / "state.json")}}


def other_fences():
    check(not any(p != MARK for p in UNITS.glob(".yorik-*-maintenance")),
          "Another maintenance marker exists")
    check(not any(exists(Path("/run/yorik-sch/private") / p)
                  for p in ("power.fence", "network.fence")), "Power/network maintenance fence")
    idle_network()


def active_snapshot():
    check(all(properties(u, "ActiveState")["ActiveState"] == "active" for u in STOP),
          "Dependent service not active")
    identity = operational()  # existing read-only IDLE / deny-only / generation gate
    state = wait_state(lambda s: storage_ready(s) and camera_ready(s))
    check(state["generation"] == identity["monitor"]["generation"], "Peripheral generation mismatch")
    return identity


def verify_layout(*, new=False, gated=False):
    for u in STOP:
        source_matches(UNITS / u, UNITS_SOURCE[u], 0o644)
        p = properties(u, "FragmentPath", "DropInPaths")
        expected = set()
        if new and u in DROPINS:
            expected.add(str(DROPINS[u]))
        if new and u == WEB and exists(WEB_READ):
            source_matches(WEB_READ, HERE / WEB_READ.name, 0o644)
            expected.add(str(WEB_READ))
        if gated:
            expected.add(str(UNITS / (u + ".d") / GATE))
        check(p["FragmentPath"] == str(UNITS / u) and set(p["DropInPaths"].split()) == expected,
              "Unexpected unit/drop-ins: " + u)
        folder = UNITS / (u + ".d")
        if exists(folder):
            trusted(folder)
            check(set(str(p) for p in folder.iterdir()) == expected, "Unexpected drop-in directory: " + u)


def baseline():
    other_fences()
    check(not exists(MARK), "Existing Logger maintenance marker")
    verify_layout()
    check(tracked() == original(), "Installed artifact hashes differ from approved preflight")
    capture = active_snapshot()
    return capture, preserved()


def check_empty_install():
    for path in (INSTALL, DATA, IPC, BUNDLE, UNITS / LOGGER, SYSUSERS, TMPFILES, UNITS / (LOGGER + ".d")):
        check(not exists(path), "Existing Logger path; no overwrite: " + str(path))
    check(properties(LOGGER, "LoadState")["LoadState"] == "not-found", "Existing Logger unit")
    for name in GROUPS:
        try:
            grp.getgrnam(name)
        except KeyError:
            pass
        else:
            raise RuntimeError("Existing unrelated group: " + name)
    try:
        pwd.getpwnam("yorik-logger")
    except KeyError:
        pass
    else:
        raise RuntimeError("Existing Logger identity")
    usage = os.statvfs(DATA.parent)
    check(usage.f_bavail * usage.f_frsize >= 30 * 1024**3 + 2 * 10**9, "Insufficient disk reserve")


def check_build(build):
    for component in ("sch", "ssm", "robot_logic"):
        lines = (build / component / "CMakeCache.txt").read_text().splitlines()
        check("CMAKE_HOME_DIRECTORY:INTERNAL=" + str(ROOT / "core" / component) in lines,
              "Unexpected CMake source: " + component)
    with tempfile.TemporaryDirectory(prefix="yorik-logger-wire-") as tmp:
        command("/usr/bin/protoc", "-I" + str(ROOT / "contracts/ycl/v1"),
                "-I" + str(ROOT / "contracts/logger/v1"), "--python_out=" + tmp,
                str(ROOT / "contracts/ycl/v1/ycl_transport_v1.proto"),
                str(ROOT / "contracts/logger/v1/logger_event_v1.proto"))
        for name in ("ycl_transport_v1_pb2.py", "logger_event_v1_pb2.py"):
            check((Path(tmp) / name).read_bytes() == (build / "generated" / name).read_bytes(),
                  "Generated contract mismatch")


def write_manifest(value):
    path = BUNDLE / "manifest.json"
    with tempfile.NamedTemporaryFile(mode="w", dir=BUNDLE, prefix=".manifest-", delete=False) as f:
        json.dump(value, f, sort_keys=True, indent=2)
        f.flush()
        os.fsync(f.fileno())
        temp = Path(f.name)
    os.replace(temp, path)
    sync_parent(path)


def phase(manifest, value):
    manifest["phase"] = value
    write_manifest(manifest)
    print("LOGGER_C23_PHASE", value, flush=True)


def prepare(build):
    root_dir(BUNDLE, 0o700)
    root_dir(BUNDLE / "previous", 0o700)
    root_dir(BUNDLE / "candidate", 0o700)
    old, new = {}, {}
    for dest, (name, source, mode, expected) in ARTIFACTS.items():
        check(sha(dest, mode) == expected, "Source changed before backup")
        old[str(dest)] = atomic_copy(dest, BUNDLE / "previous" / name, mode)
        check(old[str(dest)] == expected, "Backup mismatch")
        src = source if isinstance(source, Path) else build / source
        new[str(dest)] = atomic_copy(src, BUNDLE / "candidate" / name, mode)
    manifest = {"old": old, "new": new}
    phase(manifest, "PREPARED")
    return manifest


def install_logger(build):
    root_dir(INSTALL)
    for name in ("generated", "logger", "libraries", "libraries/ycl"):
        root_dir(INSTALL / name)
    files = {INSTALL / "launch.py": HERE / "launch.py",
             INSTALL / "read_ledger.py": HERE / "read_ledger.py",
             **{INSTALL / "logger" / n: ROOT / "logger" / n for n in
                ("__init__.py", "store.py", "protocol.py", "live.py")},
             **{INSTALL / "libraries/ycl" / n: ROOT / "libraries/ycl" / n for n in
                ("__init__.py", "protocol.py", "transport.py")},
             **{INSTALL / "generated" / n: build / "generated" / n for n in
                ("ycl_transport_v1_pb2.py", "logger_event_v1_pb2.py")},
             SYSUSERS: HERE / "sysusers.conf", TMPFILES: HERE / "tmpfiles.conf",
             UNITS / LOGGER: HERE / LOGGER}
    for path in (SYSUSERS.parent, TMPFILES.parent):
        root_dir(path)
    for dest, source in files.items():
        atomic_copy(source, dest, 0o644)
    command("systemd-sysusers", str(SYSUSERS))
    person = pwd.getpwnam("yorik-logger")
    gids = [grp.getgrnam(name).gr_gid for name in GROUPS]
    check(person.pw_uid > 0 and person.pw_gid == gids[0] and len(set(gids)) == len(GROUPS) and min(gids) > 0,
          "Logger identities not distinct")
    command("systemd-tmpfiles", "--create", str(TMPFILES))
    check(os.stat(DATA).st_dev == os.stat("/").st_dev,
          "Logger data not on current root NVMe filesystem")
    command("runuser", "-u", "yorik-logger", "--", "/usr/bin/python3", "-I", "-B",
            str(INSTALL / "launch.py"), "--initialize")
    command("systemd-analyze", "verify", "--man=no", str(UNITS / LOGGER))
    ctl("daemon-reload")
    ctl("start", LOGGER)
    result = wait_ledger(lambda r: not r["records"] and
                         r["status"]["normal_count"] == r["status"]["critical_count"] == 0)
    print("LOGGER_C23_INDEPENDENT_READY", result["generation"], flush=True)
    return properties(LOGGER, "ActiveState", "MainPID")


def wait_ledger(predicate, seconds=30):
    end = time.monotonic() + seconds
    last = ""
    while time.monotonic() < end:
        try:
            result = subprocess.run(["/usr/bin/python3", "-I", "-B", str(INSTALL / "read_ledger.py")],
                                    check=True, capture_output=True, text=True, timeout=5)
            data = json.loads(result.stdout)
            p = properties(LOGGER, "ActiveState", "MainPID")
            if p["ActiveState"] == "active" and int(p["MainPID"]) > 0 and predicate(data):
                return data
            last = "Logger state or required records not ready"
        except (ValueError, subprocess.SubprocessError) as exc:
            last = str(exc)
        time.sleep(0.25)
    raise RuntimeError("Logger readiness deadline: " + last[:400])


def checked_gate(path):
    root_file(path)
    check(path.read_text() == GATE_TEXT, "Unknown maintenance gate: " + str(path))


def block():
    if not exists(MARK):
        new_file(MARK, "Logger exchange in progress; explicit rollback or inspection required\n")
    else:
        root_file(MARK)
        check(MARK.read_text() == "Logger exchange in progress; explicit rollback or inspection required\n",
              "Unknown maintenance marker")
    for u in STOP:
        folder = UNITS / (u + ".d")
        root_dir(folder)
        gate = folder / GATE
        if exists(gate):
            checked_gate(gate)
        else:
            new_file(gate, GATE_TEXT)
    ctl("daemon-reload")
    for u in STOP:
        check(str(UNITS / (u + ".d") / GATE) in properties(u, "DropInPaths")["DropInPaths"].split(),
              "Maintenance gate not loaded: " + u)
    print("LOGGER_C23_MAINTENANCE_FENCED", flush=True)


def unblock():
    for u in STOP:
        path = UNITS / (u + ".d") / GATE
        checked_gate(path)
        path.unlink()
        sync_parent(path)
        if not list(path.parent.iterdir()):
            path.parent.rmdir()
            sync_parent(path.parent)
    MARK.unlink()
    sync_parent(MARK)
    ctl("daemon-reload")


def stop_dependents():
    for u in STOP:
        ctl("stop", u)
    stopped(STOP, ACCOUNTS)


def start_dependents():
    ctl("start", SCH, SSM, LOGIC, VISION, WEB)
    return active_snapshot()


def credentials():
    grants = {u: grp.getgrnam("yorik-logger-" + name).gr_gid
              for u, name in ((SCH, "sch"), (SSM, "ssm"), (LOGIC, "logic"))}
    if exists(WEB_READ):
        grants[WEB] = grp.getgrnam("yorik-logger-read").gr_gid
    all_grants = {grp.getgrnam(name).gr_gid for name in GROUPS}
    for u in (SCH, SSM, LOGIC, WEB, VISION, SDH, MON, STORAGE):
        pid = properties(u, "MainPID")["MainPID"]
        check(int(pid) > 0, "Service PID missing: " + u)
        fields = dict(line.split(":", 1) for line in Path("/proc", pid, "status").read_text().splitlines()
                      if ":" in line)
        effective = {int(x) for x in (fields["Gid"] + fields["Groups"]).split()}
        want = {grants[u]} if u in grants else set()
        check(effective & all_grants == want and properties(u, "MainPID")["MainPID"] == pid,
              "Unexpected effective Logger groups: " + u)


def startup_events(result, identity):
    required = {
        ("SSM", identity["ssm"]["instance"], "SSM_RESTRICTION_REASON"),
        ("SSM", identity["ssm"]["instance"], "SSM_RESTRICTION_DELIVERY"),
        ("ROBOT_LOGIC", identity["logic"]["instance"], "LOGIC_PROGRAM_IDLE"),
    }
    found = {(r["source"], r["instance"], r["code"]) for r in result["records"]}
    return required <= found and any(("ROBOT_LOGIC", identity["logic"]["instance"], code) in found
                                     for code in ("LOGIC_MODE_MAN", "LOGIC_MODE_AUTO"))


def activate(build):
    check_build(build)
    check_empty_install()
    before, keep = baseline()
    manifest = prepare(build)
    logger_pid = install_logger(build)
    check(logger_pid["ActiveState"] == "active" and int(logger_pid["MainPID"]) > 0, "Logger not active")
    check(baseline() == (before, keep), "Baseline changed before source stop")
    phase(manifest, "MAINTENANCE")
    block()
    stop_dependents()
    check(tracked() == manifest["old"] and preserved() == keep, "Baseline changed after source stop")
    for dest, (name, _, mode, _) in ARTIFACTS.items():
        check(sha(BUNDLE / "candidate" / name, mode) == manifest["new"][str(dest)], "Candidate changed")
        atomic_copy(BUNDLE / "candidate" / name, dest, mode, previous=manifest["old"][str(dest)])
    for path in DROPINS.values():
        atomic_copy(HERE / path.name, path, 0o644)
    ctl("daemon-reload")
    verify_layout(new=True, gated=True)
    check(tracked() == manifest["new"] and preserved() == keep, "Exchange not exact")
    phase(manifest, "EXCHANGED")
    try:
        unblock()
        after = start_dependents()
        check(after["monitor"] == before["monitor"] and after["sch"]["generation"] != before["sch"]["generation"],
              "Unexpected source/core generation")
        verify_layout(new=True)
        credentials()
        result = wait_ledger(lambda r: startup_events(r, after))
        check(properties(LOGGER, "ActiveState", "MainPID") == logger_pid, "Independent Logger restarted")
        check(tracked() == manifest["new"] and preserved() == keep, "Installed or preserved state changed")
        idle_network()
        ctl("enable", LOGGER)
        check(properties(LOGGER, "UnitFileState")["UnitFileState"] == "enabled", "Logger not enabled")
        phase(manifest, "APPLIED")
    except BaseException:
        # Keep future starts fenced after a failed restart/qualification.
        # Do not stop or retry healthy sources automatically.
        try:
            block()
        except Exception as error:
            print("LOGGER_C23_FENCE_REARM_FAILED:", error, flush=True)
        raise
    print(json.dumps({"result": "LOGGER_C23_ACTIVATION_PASS", "ledger": result,
                      "preserved": keep["units"], "sources": after}), flush=True)


def load_base_manifest():
    trusted(BUNDLE)
    check(stat.S_IMODE(BUNDLE.stat().st_mode) == 0o700 and BUNDLE.stat().st_gid == 0,
          "Unexpected rollback bundle permissions")
    root_file(BUNDLE / "manifest.json")
    check(stat.S_IMODE((BUNDLE / "manifest.json").stat().st_mode) == 0o600,
          "Unexpected rollback manifest permissions")
    value = json.loads((BUNDLE / "manifest.json").read_text())
    check(value["old"] == original() and set(value["new"]) == set(value["old"]),
          "Invalid rollback manifest")
    for dest, (name, _, mode, expected) in ARTIFACTS.items():
        check(sha(BUNDLE / "previous" / name, mode) == expected, "Rollback backup mismatch")
        check(sha(BUNDLE / "candidate" / name, mode) == value["new"][str(dest)], "Candidate archive mismatch")
    return value


def utc_rolled_back():
    path = UTC_BUNDLE / "manifest.json"
    root_file(path)
    return json.loads(path.read_text())["phase"] == "ROLLED_BACK"


def load_manifest():
    value = load_base_manifest()
    # Keep the original C.2.3 archive intact. The combined Events release
    # records its own exact replacements and is rolled back independently.
    sidecar = EVENTS_BUNDLE / "manifest.json"
    if exists(sidecar):
        root_file(sidecar)
        repair = json.loads(sidecar.read_text())
        check(repair["phase"] in ("APPLIED", "ROLLED_BACK"), "Events exchange incomplete; inspect")
        if repair["phase"] == "APPLIED":
            for dest in (CMD / "runtime.py", CMD / "bin/yorik_sch"):
                name, _, mode, _ = ARTIFACTS[dest]
                item = repair["files"][str(dest)]
                check(item["old"] == value["new"][str(dest)] and
                      sha(EVENTS_BUNDLE / "candidate" / name, mode) == item["new"],
                      "Events candidate mismatch")
                value["new"][str(dest)] = item["new"]
    sidecar = UTC_BUNDLE / "manifest.json"
    if exists(sidecar):
        root_file(sidecar)
        repair = json.loads(sidecar.read_text())
        check(repair["phase"] in ("APPLIED", "ROLLED_BACK"), "UTC exchange incomplete; inspect")
        if repair["phase"] == "APPLIED":
            for dest in (CMD / "bin/yorik_sch", CORE / "bin/yorik_ssm", CORE / "bin/yorik_robot_logic"):
                name, _, mode, _ = ARTIFACTS[dest]
                item = repair["files"][str(dest)]
                check(item["old"] == value["new"][str(dest)] and
                      sha(UTC_BUNDLE / "candidate" / name, mode) == item["new"], "UTC candidate mismatch")
                value["new"][str(dest)] = item["new"]
    for dest, (_, _, mode, expected) in ARTIFACTS.items():
        check(sha(dest, mode) in (expected, value["new"][str(dest)]), "Unknown installed revision")
    return value


def stop_logger_if_installed():
    if properties(LOGGER, "LoadState")["LoadState"] != "not-found":
        source_matches(UNITS / LOGGER, HERE / LOGGER, 0o644)
        ctl("stop", LOGGER)
        state = properties(LOGGER, "UnitFileState")["UnitFileState"]
        if state == "enabled":
            ctl("disable", LOGGER)
        check(properties(LOGGER, "ActiveState")["ActiveState"] == "inactive", "Logger not stopped")


def rollback():
    check(not exists(WEB_READ), "Roll back the combined Events release first")
    manifest = load_manifest()
    other_fences()
    state = manifest["phase"]
    check(state in ("PREPARED", "MAINTENANCE", "EXCHANGED", "APPLIED", "ROLLING_BACK"), "No pending rollback")
    if state == "PREPARED":
        check(tracked() == original() and not exists(MARK) and not any(exists(p) for p in DROPINS.values()),
              "Unexpected source change; inspect")
        stop_logger_if_installed()
    else:
        # Never accept an unknown replacement or a new maintenance start gate.
        for u in STOP:
            source_matches(UNITS / u, UNITS_SOURCE[u], 0o644)
            folder = UNITS / (u + ".d")
            if exists(folder):
                trusted(folder)
                for p in folder.iterdir():
                    if p.name == GATE:
                        checked_gate(p)
                    elif p == DROPINS.get(u):
                        source_matches(p, HERE / p.name, 0o644)
                    else:
                        raise RuntimeError("Unknown drop-in: " + str(p))
        if all(properties(u, "ActiveState")["ActiveState"] == "active" for u in STOP):
            active_snapshot()
        else:
            # Partial failed exchange is recoverable only under its own
            # retained maintenance fence. A later outage needs investigation.
            check(state in ("MAINTENANCE", "EXCHANGED", "ROLLING_BACK") and exists(MARK),
                  "Partial service state without maintenance fence; inspect before rollback")
        keep = preserved()
        phase(manifest, "ROLLING_BACK")
        block()
        stop_dependents()
        for dest, (name, _, mode, expected) in ARTIFACTS.items():
            current = sha(dest, mode)
            check(current in (expected, manifest["new"][str(dest)]), "Unknown rollback destination")
            if current != expected:
                atomic_copy(BUNDLE / "previous" / name, dest, mode, previous=current)
        for path in DROPINS.values():
            if exists(path):
                source_matches(path, HERE / path.name, 0o644)
                path.unlink()
                sync_parent(path)
        ctl("daemon-reload")
        verify_layout(gated=True)
        check(tracked() == original() and preserved() == keep, "Rollback bytes not exact")
        try:
            unblock()
            start_dependents()
            verify_layout()
            check(preserved() == keep, "Preserved state changed during rollback")
            stop_logger_if_installed()
        except BaseException:
            try:
                block()
            except Exception as error:
                print("LOGGER_C23_FENCE_REARM_FAILED:", error, flush=True)
            raise
    phase(manifest, "ROLLED_BACK")
    print("LOGGER_C23_ROLLBACK_PASS; ledger and installation bundle retained", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("activate").add_argument("build", type=Path)
    sub.add_parser("rollback")
    args = parser.parse_args()
    check(os.getresuid() == (0, 0, 0), "Run with sudo")
    os.umask(0o022)
    root_file(JOURNAL / "lock")
    with (JOURNAL / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        other_fences()
        if args.action == "activate":
            activate(args.build.resolve(strict=True))
        else:
            rollback()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("LOGGER_C23_DEPLOYMENT_FAILED:", type(error).__name__, str(error), flush=True)
        print("Do not retry activation. Preserve the release bundle, ledger, and any maintenance fence; inspect before explicit rollback.", flush=True)
        raise
