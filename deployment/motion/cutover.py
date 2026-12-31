"""Explicit telemetry-only Motion cutover and exact rollback of a STAGED bundle.

No CAN configuration, Web projection, new physical authority or automatic
rollback. Persistent maintenance gates protect partial file exchanges.
"""
import argparse
import fcntl
import grp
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

if __package__:
    from . import stage
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import stage

ROOT, CORE, SCH, UNITS, BUNDLE = stage.ROOT, stage.CORE, stage.SCH, stage.UNITS, stage.BUNDLE
MOTION, AFFECTED, PRESERVED = stage.MOTION, stage.AFFECTED, stage.PRESERVED
MARK = UNITS / ".yorik-motion-maintenance"
PERMIT = Path("/run/.yorik-motion-release-permit")
GATE = "90-yorik-motion-maintenance.conf"
GATE_BYTES = ("[Unit]\nConditionPathExists=|!" + str(MARK)
              + "\nConditionPathExists=|" + str(PERMIT) + "\n").encode()
STOP_ORDER = (*AFFECTED[:6], MOTION, *AFFECTED[6:])
ACCOUNTS = ("yorik-web", "yorik-vision", "yorik-logic", "yorik-ssm",
            "yorik-storage", "yorik-sch", "yorik-motion", "yorik-monitor", "yorik-sdh")
PROPERTIES = ("ActiveState", "MainPID", "FragmentPath", "DropInPaths", "UnitFileState")
PHASES = {"STAGED", "MAINTENANCE", "EXCHANGED", "STARTING", "APPLIED",
          "ROLLING_BACK", "RESTORED", "ROLLBACK_STARTING", "ROLLED_BACK"}
require = stage.require


def exists(path):
    return os.path.lexists(path)


def ctl(*args, timeout=60):
    return subprocess.check_output(["systemctl", *args], text=True, timeout=timeout,
        env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"}).strip()


def props(unit, *keys):
    return dict(line.split("=", 1) for line in ctl("show", unit, "-p", ",".join(keys)).splitlines())


def owner_checks():
    sys.path[:0] = [str(ROOT / "deployment/core"), str(ROOT / "deployment/sch")]
    from update_vision_hud import idle_network, operational
    from core_runtime import no_process
    return idle_network, operational, no_process


def other_fences():
    require(not any(p != MARK for p in UNITS.glob(".yorik-*-maintenance")),
            "Other maintenance marker exists")
    require(not any(exists(Path("/run/yorik-sch/private") / p)
                    for p in ("power.fence", "network.fence")), "Power/network maintenance outstanding")
    owner_checks()[0]()


def root_directory(path):
    if not exists(path):
        stage.trusted(path.parent)
        path.mkdir(mode=0o755)
        stage.sync_dir(path.parent)
    stage.trusted(path)


def expected_entries():
    return stage.items(Path("/unused-build"))


def manifest_path():
    return BUNDLE / "manifest.json"


def load():
    stage.trusted(BUNDLE)
    require(stat.S_IMODE(BUNDLE.lstat().st_mode) == 0o700, "Unexpected release directory mode")
    require(stat.S_IMODE(manifest_path().lstat().st_mode) == 0o600, "Unexpected manifest mode")
    stage.sha(manifest_path(), 0o600)
    data = json.loads(stage.read_small(manifest_path(), 256 * 1024))
    require(isinstance(data, dict) and set(data) == {"phase", "inventory", "approval", "archives"}
            and data["phase"] in PHASES and stage.token(data["inventory"]) == data["approval"],
            "Invalid release manifest")
    inv = data["inventory"]
    require(set(inv["files"]) == set(data["archives"]) == {str(p) for p in expected_entries()},
            "Invalid release file scope")
    require(set(inv["units"]) == set(AFFECTED) | set(PRESERVED), "Invalid release service scope")
    for folder in ("previous", "candidate"):
        stage.trusted(BUNDLE / folder)
        require(stat.S_IMODE((BUNDLE / folder).lstat().st_mode) == 0o700, "Unexpected archive mode")
    for i, (path, (_, mode, previous)) in enumerate(expected_entries().items()):
        entry, name = inv["files"][str(path)], data["archives"][str(path)]
        require(set(entry) == {"old", "new", "mode"} and entry["mode"] == mode
                and name == f"{i:02d}-{path.name}" and (entry["old"] is not None) == previous,
                "Invalid release entry: " + str(path))
        require(stage.sha(BUNDLE / "candidate" / name, mode) == entry["new"],
                "Candidate archive changed")
        if previous:
            require(stage.sha(BUNDLE / "previous" / name, mode) == entry["old"],
                    "Rollback archive changed")
    return data


def phase(data, new):
    require(new in PHASES, "Unknown phase")
    data["phase"] = new
    with tempfile.NamedTemporaryFile(dir=BUNDLE, prefix=".manifest-", delete=False) as out:
        path = Path(out.name)
        os.fchmod(out.fileno(), 0o600)
        out.write(stage.canonical(data))
        out.flush()
        os.fsync(out.fileno())
    try:
        os.replace(path, manifest_path())
        stage.sync_dir(BUNDLE)
    finally:
        path.unlink(missing_ok=True)
    print("MOTION_RELEASE_PHASE", new, flush=True)


def state(path, mode):
    parent = path.parent
    while not exists(parent):
        parent = parent.parent
    stage.trusted(parent)
    return stage.sha(path, mode) if exists(path) else None


def verify_files(data, wanted):
    for name, entry in data["inventory"]["files"].items():
        current = state(Path(name), entry["mode"])
        accepted = (entry["old"], entry["new"]) if wanted == "known" else (entry[wanted],)
        require(current in accepted, "Unexpected installed artifact: " + name)


def exchange(data, wanted):
    """Only call with loaded fences and every affected process absent."""
    verify_files(data, "known")
    for name, entry in data["inventory"]["files"].items():
        dest, mode, target = Path(name), entry["mode"], entry[wanted]
        current = state(dest, mode)
        if current == target:
            continue
        require(current in (entry["old"], entry["new"]), "Unknown installed artifact")
        if target is None:
            dest.unlink()
            stage.sync_dir(dest.parent)
        else:
            root_directory(dest.parent)
            archive = "previous" if wanted == "old" else "candidate"
            src = BUNDLE / archive / data["archives"][name]
            with tempfile.TemporaryDirectory(prefix=".motion-exchange-", dir=dest.parent) as tmp:
                candidate = Path(tmp) / "candidate"
                stage.copy_verified(src, candidate, mode, target)
                require(state(dest, mode) == current, "Destination changed before exchange")
                os.replace(candidate, dest)
                stage.sync_dir(dest.parent)
    verify_files(data, wanted)


def gate_path(unit):
    return UNITS / (unit + ".d") / GATE


def exact_file(path, contents):
    stage.trusted(path.parent)
    require(stage.sha(path, 0o644) == hashlib.sha256(contents).hexdigest(),
            "Unexpected maintenance artifact: " + str(path))


def create_exact(path, contents):
    root_directory(path.parent)
    if not exists(path):
        with tempfile.TemporaryDirectory(prefix=".motion-fence-", dir=path.parent) as tmp:
            candidate = Path(tmp) / "file"
            with candidate.open("xb") as out:
                os.fchmod(out.fileno(), 0o644)
                out.write(contents)
                out.flush()
                os.fsync(out.fileno())
            os.link(candidate, path)  # exclusive publication; never overwrite
            stage.sync_dir(path.parent)
    exact_file(path, contents)


def remove_exact(path, contents):
    if exists(path):
        exact_file(path, contents)
        path.unlink()
        stage.sync_dir(path.parent)


def marker(data):
    return (data["approval"] + "\n").encode()


def verify_unit_files(data):
    inv = data["inventory"]
    recorded = {p for unit in inv["units"].values()
                for p in (unit["FragmentPath"], *unit["DropInPaths"].split())}
    require(recorded == set(inv["unit_files"]), "Unexpected unit file inventory")
    for name, digest in inv["unit_files"].items():
        path = Path(name)
        require(path.is_absolute(), "Invalid unit path")
        stage.trusted(path.parent)
        require(stage.sha(path, 0o644) == digest, "Unrelated unit file changed: " + name)
        # Our two trigger conditions must be the only triggers in affected
        # units. A pre-existing trigger could otherwise admit a blocked start.
        if any(name in (v["FragmentPath"], *v["DropInPaths"].split())
               for u, v in inv["units"].items() if u in AFFECTED):
            require(not re.search(r"^\s*Condition[^=\n]*=\s*\|", path.read_text(), re.M),
                    "Existing trigger condition incompatible with release fence")
    for u in AFFECTED:
        require(all(Path(p).name < GATE for p in inv["units"][u]["DropInPaths"].split()),
                "Existing later drop-in could override maintenance fence")


def layout(data, *, new, gated):
    verify_unit_files(data)
    for unit, before in data["inventory"]["units"].items():
        current = props(unit, *PROPERTIES)
        paths = set(before["DropInPaths"].split())
        if new and unit in ("yorik-sdh.service", "yorik-sch.service"):
            paths.add(str(UNITS / (unit + ".d") / "70-yorik-motion.conf"))
        if gated and unit in AFFECTED:
            paths.add(str(gate_path(unit)))
        require(current["FragmentPath"] == before["FragmentPath"]
                and set(current["DropInPaths"].split()) == paths
                and current["UnitFileState"] == before["UnitFileState"],
                "Unexpected unit layout: " + unit)
    if new:
        current = props(MOTION, *PROPERTIES)
        require(current["FragmentPath"] == str(UNITS / MOTION)
                and set(current["DropInPaths"].split()) == ({str(gate_path(MOTION))} if gated else set())
                and current["UnitFileState"] == "static", "Unexpected Motion unit layout")
    else:
        require(props(MOTION, "LoadState")["LoadState"] == "not-found", "Old profile unexpectedly has Motion")


def verify_mixed_layout(data, *, loaded):
    """Recognize only baseline files plus known release/gate additions.

    A partial exchange can leave the manager's cached drop-ins behind the
    on-disk files. Once reloaded they must agree exactly before any exchange.
    """
    verify_unit_files(data)
    for unit, before in data["inventory"]["units"].items():
        current = props(unit, *PROPERTIES)
        baseline = set(before["DropInPaths"].split())
        optional = set()
        if unit in AFFECTED:
            optional.add(str(gate_path(unit)))
        if unit in ("yorik-sdh.service", "yorik-sch.service"):
            optional.add(str(UNITS / (unit + ".d") / "70-yorik-motion.conf"))
        actual = set(current["DropInPaths"].split())
        wanted = baseline | {p for p in optional if exists(Path(p))}
        require(current["FragmentPath"] == before["FragmentPath"]
                and current["UnitFileState"] == before["UnitFileState"]
                and (actual == wanted if loaded else baseline <= actual <= baseline | optional),
                "Unknown or inconsistent unit layout: " + unit)
        # Inspect actual local drop-in directory as well as manager cache.
        folder = UNITS / (unit + ".d")
        if exists(folder):
            stage.trusted(folder)
            require(all(str(p) in baseline | optional for p in folder.iterdir()),
                    "Unknown local drop-in: " + unit)
    motion = props(MOTION, "LoadState", "FragmentPath", "DropInPaths")
    require(motion["FragmentPath"] in ("", str(UNITS / MOTION))
            and set(motion["DropInPaths"].split()) <= {str(gate_path(MOTION))},
            "Unexpected Motion unit origin")
    if loaded and exists(UNITS / MOTION):
        require(motion["LoadState"] == "loaded" and motion["FragmentPath"] == str(UNITS / MOTION)
                and str(gate_path(MOTION)) in motion["DropInPaths"].split(), "Motion unit not loaded")
    elif loaded:
        require(motion["LoadState"] == "not-found", "Old profile unexpectedly has Motion")
    folder = UNITS / (MOTION + ".d")
    if exists(folder):
        stage.trusted(folder)
        require(all(p == gate_path(MOTION) for p in folder.iterdir()), "Unknown Motion drop-in")


def block(data):
    # Persist marker before any mutation; /run permit never survives reboot.
    verify_mixed_layout(data, loaded=False)
    remove_exact(PERMIT, marker(data))
    create_exact(MARK, marker(data))
    for unit in STOP_ORDER:
        create_exact(gate_path(unit), GATE_BYTES)
    ctl("daemon-reload")
    verify_mixed_layout(data, loaded=True)
    for unit in STOP_ORDER:
        if unit == MOTION and props(unit, "LoadState")["LoadState"] == "not-found":
            continue
        require(str(gate_path(unit)) in props(unit, "DropInPaths")["DropInPaths"].split(),
                "Maintenance gate not loaded: " + unit)
    print("MOTION_MAINTENANCE_FENCED", flush=True)


def verify_blocked(data):
    exact_file(MARK, marker(data))
    require(not exists(PERMIT), "Qualification permit still present")
    verify_mixed_layout(data, loaded=True)
    for unit in STOP_ORDER:
        exact_file(gate_path(unit), GATE_BYTES)
        if unit == MOTION and props(unit, "LoadState")["LoadState"] == "not-found":
            continue
        require(str(gate_path(unit)) in props(unit, "DropInPaths")["DropInPaths"].split(),
                "Missing maintenance gate")


def stop(data):
    verify_blocked(data)
    for unit in STOP_ORDER:
        if unit == MOTION and props(unit, "LoadState")["LoadState"] == "not-found":
            continue
        ctl("stop", unit)
    absent()


def absent():
    for unit in STOP_ORDER:
        if unit == MOTION and props(unit, "LoadState")["LoadState"] == "not-found":
            continue
        p = props(unit, "ActiveState", "MainPID", "ControlPID")
        require(p["ActiveState"] in ("inactive", "failed") and p["MainPID"] == p["ControlPID"] == "0",
                "Service still present: " + unit)
    no_process = owner_checks()[2]
    for account in ACCOUNTS:
        try:
            uid = pwd.getpwnam(account).pw_uid
        except KeyError:
            require(account == "yorik-motion", "Missing established service identity")
            continue
        require(uid > 0, "Invalid owner UID")
        no_process(uid)


def preserved(data):
    result = {u: props(u, *PROPERTIES) for u in PRESERVED}
    for unit, current in result.items():
        before = data["inventory"]["units"][unit]
        require(current["ActiveState"] == "active"
                and all(current[k] == before[k] for k in ("FragmentPath", "DropInPaths", "UnitFileState")),
                "Preserved service changed: " + unit)
    require(int(result[PRESERVED[0]]["MainPID"]) > 0, "Logger owner missing")
    return result


def can_ready():
    info = json.loads(stage.command("ip", "-j", "-details", "link", "show", "can0"))
    require(len(info) == 1 and "UP" in info[0]["flags"], "CAN0 not up")
    link = info[0]["linkinfo"]
    config = link["info_data"]
    timing = config["bittiming"]
    modes = json.dumps(config.get("ctrlmode", [])).upper()
    require(link["info_kind"] == "can" and timing["bitrate"] == 1_000_000
            and abs(float(timing["sample_point"]) - .750) < .001
            and info[0]["mtu"] == 16 and info[0]["txqlen"] == 128
            and "LISTEN-ONLY" not in modes and "LOOPBACK" not in modes
            and config["state"] == "ERROR-ACTIVE", "CAN0 not in qualified normal mode")


def provision():
    stage.command("systemd-sysusers", "/etc/sysusers.d/yorik-motion.conf")
    stage.command("systemd-tmpfiles", "--create", "/etc/tmpfiles.d/yorik-motion.conf")
    stage.command("systemd-analyze", "verify", "--man=no", str(UNITS / MOTION),
                  str(UNITS / "yorik-sch.service"), str(UNITS / "yorik-sdh.service"))


def missing_camera(state):
    # A valid diagnostic that explicitly reports absent hardware is not a
    # missing/stale diagnostic. The inspector already verifies the live grant.
    row = state["records"]["camera.cam01.status"]
    value = row.get("value")
    return (state["active"]["vision"] is True and row["validity"] == "VALID"
            and row.get("producer") == "vision.camera.cam01" and bool(row.get("epoch"))
            and type(row.get("sequence")) is int and row["sequence"] > 0
            and isinstance(value, dict) and value.get("state") == "UNAVAILABLE"
            and value.get("error_code") == "DEVICE_NOT_FOUND"
            and value.get("owns_device") is False and value.get("capture_ready") is False
            and value.get("preview_state") == "STOPPED" and "model" in value and value["model"] is None)


def ready_peripherals(identity, *, allow_missing_camera=False):
    # Historical commissioning callers still require a READY camera. Only
    # the unified installer permits a known absent device in its frozen baseline.
    sys.path[:0] = [str(ROOT / "deployment/core"), str(ROOT / "deployment/sch")]
    from update_vision_hud import wait_state, storage_ready, camera_ready
    snapshot = wait_state(lambda value: storage_ready(value) and
                          (camera_ready(value) or allow_missing_camera and missing_camera(value)))
    require(snapshot["generation"] == identity["monitor"]["generation"],
            "Peripheral generation mismatch")
    if camera_ready(snapshot):
        return "READY"
    print("CAM01_DEVICE_NOT_FOUND (valid diagnostic; camera unavailable)", flush=True)
    return "DEVICE_NOT_FOUND"


def start(data, *, new):
    # Gates remain persistent; a boot-local permit authorizes only this fully
    # exchanged profile. Power loss removes the permit before any new boot.
    verify_blocked(data)
    absent()
    verify_files(data, "new" if new else "old")
    layout(data, new=new, gated=True)
    create_exact(PERMIT, marker(data))
    units = list(reversed(AFFECTED))
    if new:
        units.insert(2, MOTION)  # SDH and Monitor first; systemd orders SCH after Motion
    ctl("start", *units, timeout=180)
    for unit in (*AFFECTED, *((MOTION,) if new else ())):
        p = props(unit, "ActiveState", "MainPID")
        require(p["ActiveState"] == "active" and int(p["MainPID"]) > 0, "Owner not active: " + unit)
    identity = owner_checks()[1]()
    ready_peripherals(identity)
    return identity


def motion_evidence(identity, motion_argv_size=13, *, control=False):
    evidence = json.loads(stage.command("/usr/bin/env", "YORIK_MOTION_ENABLED=1",
        "/usr/bin/python3", "-I", "-B", str(CORE / "motion_runtime.py"), "inspect"))
    require(evidence["generation"] == identity["monitor"]["generation"]
            and evidence["sch"] == identity["sch"]["generation"], "Motion pair generation mismatch")
    require(evidence.get("mode", "TELEMETRY_ONLY") == ("CONTROL" if control else "TELEMETRY_ONLY"),
            "Motion pair mode mismatch")
    command_gid = grp.getgrnam("yorik-motion-command").gr_gid
    writer_gid = grp.getgrnam("yorik-sdh-motion").gr_gid
    require(command_gid != writer_gid, "Motion capabilities overlap")
    for unit in (*AFFECTED, MOTION, PRESERVED[0]):
        pid = props(unit, "MainPID")["MainPID"]
        require(int(pid) > 0, "Owner PID absent")
        fields = dict(line.split(":", 1) for line in Path("/proc", pid, "status").read_text().splitlines()
                      if ":" in line)
        effective = set(map(int, (fields["Gid"] + fields["Groups"]).split()))
        expected = ({command_gid} if unit == "yorik-sch.service" else
                    {writer_gid} if unit == MOTION else set())
        require(effective & {command_gid, writer_gid} == expected
                and 0 not in map(int, fields["Uid"].split())
                and props(unit, "MainPID")["MainPID"] == pid, "Motion capability mismatch: " + unit)
        binaries = {MOTION: (CORE / "bin/yorik_motion", b"--control-capable" if control else b"--telemetry-only", motion_argv_size),
                    "yorik-sch.service": (SCH / "bin/yorik_sch", b"--operational-camera-power-motion-control" if control else b"--operational-camera-power-motion", 15),
                    "yorik-sdh.service": (CORE / "bin/yorik_sdh", b"--local", 12)}
        if unit in binaries:
            path, mode, size = binaries[unit]
            argv = Path("/proc", pid, "cmdline").read_bytes().split(b"\0")
            require(Path(os.readlink(Path("/proc", pid, "exe"))) == path
                    and len(argv) == size and argv[1] == mode, "Unexpected native owner mode: " + unit)
            if unit == "yorik-sdh.service":
                require(argv[-2] == str(writer_gid).encode(), "SDH Motion writer argument mismatch")
    return evidence


def finish(data, new):
    # Commit successful phase before removing the fence: on interruption the
    # archived profile remains complete. No mutation of service files here.
    phase(data, "APPLIED" if new else "ROLLED_BACK")
    remove_exact(MARK, marker(data))
    remove_exact(PERMIT, marker(data))
    for unit in STOP_ORDER:
        remove_exact(gate_path(unit), GATE_BYTES)
    ctl("daemon-reload")
    layout(data, new=new, gated=False)


def apply(data, approved):
    require(data["phase"] == "STAGED" and approved == data["approval"], "Staged approval required")
    require(stage.checkout_head() == data["inventory"]["head"], "Checkout differs from staged release")
    verify_files(data, "old")
    verify_unit_files(data)
    other_fences()
    require(not exists(MARK) and not exists(PERMIT)
            and all(not exists(gate_path(u)) for u in STOP_ORDER), "Incomplete earlier fence")
    baseline = stage.installed_inventory()
    require(all(baseline[k] == data["inventory"][k] for k in baseline), "Staged baseline changed")
    keep = preserved(data)
    ready_peripherals(baseline["identities"])
    can_ready()
    phase(data, "MAINTENANCE")
    try:
        block(data)
        require(owner_checks()[1]() == data["inventory"]["identities"], "Owner changed before stop")
        ready_peripherals(data["inventory"]["identities"])
        verify_files(data, "old")
        stop(data)
        require(preserved(data) == keep, "Preserved owner changed")
        verify_files(data, "old")
        verify_blocked(data)
        exchange(data, "new")
        provision()
        ctl("daemon-reload")
        layout(data, new=True, gated=True)
        phase(data, "EXCHANGED")
        phase(data, "STARTING")
        identity = start(data, new=True)
        require(identity["monitor"]["generation"] != data["inventory"]["identities"]["monitor"]["generation"]
                and identity["sch"]["generation"] != data["inventory"]["identities"]["sch"]["generation"],
                "Old owner generation survived exchange")
        evidence = motion_evidence(identity)
        require(preserved(data) == keep, "Preserved owner changed")
        verify_files(data, "new")
        other_fences()
        finish(data, True)
        print(json.dumps({"result": "MOTION_TELEMETRY_RELEASE_READY", "motion": evidence}, sort_keys=True))
    except BaseException:
        refence(data)
        raise
    finally:
        # Never leave a boot-local start permit on an ordinary failure.
        remove_exact(PERMIT, marker(data))


def refence(data):
    # Ordinary failure during final cleanup must also restore all gates. No
    # automatic rollback or restart; unknown paths still fail closed.
    try:
        remove_exact(PERMIT, marker(data))
        create_exact(MARK, marker(data))
        block(data)
    except Exception as error:
        print("MOTION_MAINTENANCE_REARM_FAILED:", error, file=sys.stderr, flush=True)


def rollback(data, approved):
    require(approved == data["approval"] and data["phase"] != "ROLLED_BACK", "Rollback approval required")
    if data["phase"] != "STAGED":
        # Revoke any leftover boot-local permit from an interrupted attempt,
        # even if subsequent rollback preflight fails.
        remove_exact(PERMIT, marker(data))
    verify_files(data, "known")
    verify_unit_files(data)
    other_fences()
    keep = preserved(data)
    if data["phase"] == "STAGED":
        verify_files(data, "old")
        require(not exists(MARK) and not exists(PERMIT)
                and all(not exists(gate_path(u)) for u in STOP_ORDER), "Unexpected staged fence")
        phase(data, "ROLLED_BACK")
        return
    if data["phase"] == "APPLIED" and all(
            props(u, "ActiveState")["ActiveState"] == "active" for u in AFFECTED):
        ready_peripherals(owner_checks()[1]())
    # In a partial outage, no positive logical or physical stop inference:
    # explicit restrained-bench rollback stops the owners and checks UID absence.
    phase(data, "ROLLING_BACK")
    try:
        block(data)
        stop(data)
        require(preserved(data) == keep, "Preserved owner changed")
        verify_blocked(data)
        exchange(data, "old")
        ctl("daemon-reload")
        layout(data, new=False, gated=True)
        phase(data, "RESTORED")
        phase(data, "ROLLBACK_STARTING")
        identity = start(data, new=False)
        require(preserved(data) == keep, "Preserved owner changed")
        verify_files(data, "old")
        other_fences()
        finish(data, False)
        print(json.dumps({"result": "MOTION_RELEASE_ROLLBACK_READY", "identity": identity}, sort_keys=True))
    except BaseException:
        refence(data)
        raise
    finally:
        remove_exact(PERMIT, marker(data))


def main():
    require(os.getuid() == os.geteuid() == 0, "Trusted root operator required")
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("status", "apply", "rollback"))
    parser.add_argument("--approved-inventory")
    parser.add_argument("--bench-secured", action="store_true",
                        help="Attest restrained chassis, wheels clear, sole CAN owner, local stop available")
    args = parser.parse_args()
    stage.trusted(BUNDLE)
    fd = os.open(BUNDLE / "cutover.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "rb") as lock:
        info = os.fstat(lock.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_uid == info.st_gid == 0
                and stat.S_IMODE(info.st_mode) == 0o600, "Invalid release lock")
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        data = load()
        if args.action == "status":
            print(json.dumps({"phase": data["phase"], "approval": data["approval"],
                              "maintenance": exists(MARK), "boot_permit": exists(PERMIT)}, indent=2))
            return
        require(args.bench_secured and args.approved_inventory, "Explicit bench and inventory approval required")
        (apply if args.action == "apply" else rollback)(data, args.approved_inventory)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("MOTION_CUTOVER_FAILED:", type(error).__name__, str(error), file=sys.stderr, flush=True)
        sys.exit(1)
