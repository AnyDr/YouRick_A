"""Sacrificial no-CAN qualification using real IPC and distinct numeric UIDs.

Run as root only to provision isolated /run directories and launch nonroot
children. No accounts, systemd, installed sockets, telemetry publication or CAN.
"""
import argparse
import grp
import json
import os
from pathlib import Path
import pwd
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

PRODUCERS = {"motion.propulsion.battery", "motion.propulsion.velocity",
             "motion.propulsion.imu", "motion.propulsion.diagnostics"}
LANES = ("read", "admin", "system", "safety", "logic", "vision", "storage", "motion")
REPO = Path(__file__).resolve().parents[1]


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def unused_ids(count):
    used = {u.pw_uid for u in pwd.getpwall()} | {u.pw_gid for u in pwd.getpwall()}
    used |= {g.gr_gid for g in grp.getgrall()}
    for path in Path("/proc").glob("[0-9]*/status"):
        try:
            lines = path.read_text().splitlines()
        except (FileNotFoundError, ProcessLookupError):
            continue
        for line in lines:
            if line.startswith(("Uid:", "Gid:", "Groups:")):
                used.update(map(int, line.split()[1:]))
    ids = [i for i in range(59000, 60000) if i not in used]
    require(len(ids) >= count, "Insufficient unused numeric identities")
    return ids[:count]


def child(action, path, *args):
    if action == "denied":
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(1)
            try:
                client.connect(path)
            except PermissionError:
                return
        raise RuntimeError("Cross-capability connect not denied")
    require(action == "rpc", "Unknown child action")
    from libraries.ycl.transport import LocalDealer, SharedAccess
    from libraries.ycl.protocol import make_request_header, validate_reply_header
    import motion_command_v1_pb2 as w
    import ycl_transport_v1_pb2 as ycl
    uid, gid, sch, target, operation = args
    request = w.Request()
    request.header.CopyFrom(make_request_header(sch, 1000, expected_generation=target))
    if operation == "status":
        request.status.SetInParent()
    elif operation == "arm":
        request.arm.control_sequence = 1
        request.arm.gesture_sequence = 1
        request.arm.source_deadline_ns = time.monotonic_ns() + 80_000_000
    elif operation == "drive":
        request.setpoint.control_sequence = 2
        request.setpoint.gesture_sequence = 1
        request.setpoint.dispatch_sequence = 1
        request.setpoint.source_deadline_ns = time.monotonic_ns() + 80_000_000
        request.setpoint.vx_mps = .1
        request.setpoint.max_translation_mps = .25
        request.setpoint.max_yaw_radps = .65
        request.setpoint.max_wheel_rpm = 30
    elif operation == "stop":
        request.stop.control_sequence = 3
    else:
        raise RuntimeError("Unknown operation")
    with LocalDealer(Path(path), access=SharedAccess(int(uid), int(gid))) as dealer:
        reply = w.Reply.FromString(dealer.exchange(request.SerializeToString(), 1000))
    validate_reply_header(reply.header, request.header)
    print(json.dumps({"result": ycl.ResultCode.Name(reply.header.result),
                      "disposition": w.Disposition.Name(reply.disposition)}))


def qualify(build):
    require(os.getuid() == os.geteuid() == 0, "Root required only for isolated test")
    # Existing real SDH lifecycle client; no publisher is started.
    from libraries.sdh.lifecycle import LifecycleClient
    from libraries.ycl.transport import SharedAccess
    ids = iter(unused_ids(17))
    motion_uid, sch_uid, web_uid, sdh_uid = (next(ids) for _ in range(4))
    primary, sch_primary, web_primary, sdh_primary, command_gid = (next(ids) for _ in range(5))
    groups = {name: next(ids) for name in LANES}
    # Keep IPC in the root-owned /run topology, even on hardened targets
    # where that filesystem is noexec. Only the sacrificial code directory
    # needs an executable filesystem; never remount or weaken /run.
    code_parent = Path("/var/lib")
    for entry in (code_parent, *code_parent.parents):
        info = entry.lstat()
        require(stat.S_ISDIR(info.st_mode) and info.st_uid == info.st_gid == 0
                and not info.st_mode & 0o022, "Untrusted qualification code ancestor: " + str(entry))
    require(not (os.statvfs(code_parent).f_flag & os.ST_NOEXEC),
            "Qualification code filesystem is noexec: " + str(code_parent))
    with tempfile.TemporaryDirectory(prefix="yorik-mq-", dir="/run") as tmp, \
         tempfile.TemporaryDirectory(prefix=".yorik-mq-code-", dir=code_parent) as code:
        root = Path(tmp)
        root.chmod(0o755)
        stage = Path(code)
        for directory in ("libraries/ycl",):
            target = stage / directory
            target.mkdir(parents=True, mode=0o755)
            for path in (REPO / directory).glob("*.py"):
                shutil.copyfile(path, target / path.name)
        for path in (build / "generated").glob("*_pb2.py"):
            shutil.copyfile(path, stage / path.name)
        shutil.copyfile(__file__, stage / "qualification.py")
        for path in stage.rglob("*"):
            path.chmod(0o755 if path.is_dir() else 0o644)
        for name, source in (
            ("bridge", build / "motion/yorik_motion_bridge_wire_tests"),
            ("sdh", build / "sdh/yorik_sdh"),
        ):
            shutil.copyfile(source, stage / name)
            (stage / name).chmod(0o755)
        # Publish read/execute access only after all root-owned copies exist.
        stage.chmod(0o755)

        def leaf(path, uid, gid):
            path.mkdir()
            os.chown(path, uid, gid)
            path.chmod(0o2750)

        def options(uid, gid, extras=()):
            return dict(user=uid, group=gid, extra_groups=list(extras), cwd=stage,
                        env={"PATH": "/usr/bin:/bin", "PYTHONPATH": str(stage)})

        def probe(uid, gid, extra, action, path, *args):
            result = subprocess.run([sys.executable, "-B", str(stage / "qualification.py"),
                                     "--child", action, str(path), *map(str, args)],
                                    **options(uid, gid, extra), capture_output=True,
                                    text=True, timeout=5)
            if result.returncode:
                print(f"IPC probe failed ({action}, {path.name}, UID {uid}):",
                      file=sys.stderr, flush=True)
                print(result.stderr, file=sys.stderr, end="", flush=True)
                result.check_returncode()
            return json.loads(result.stdout) if result.stdout else None

        def wait_socket(proc, path):
            end = time.monotonic() + 8
            while proc.poll() is None and time.monotonic() < end:
                if path.is_socket():
                    return
                time.sleep(.025)
            raise RuntimeError("Native TEST endpoint not ready: " + str(path))

        def stop(proc):
            if proc.poll() is None:
                proc.send_signal(signal.SIGTERM)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
                raise
            require(proc.returncode == 0, "TEST process failed: " + str(proc.returncode))

        # Fix earlier same-principal fixture: root owns the ancestor, the
        # disposable actor owns only the 2750 endpoint leaf.
        bridge_leaf = root / "bridge"
        leaf(bridge_leaf, motion_uid, primary)
        subprocess.run([str(stage / "bridge"), str(bridge_leaf)],
                       **options(motion_uid, primary), check=True, timeout=15)

        cmd = root / "cmd"
        leaf(cmd, motion_uid, command_gid)
        sch_id, motion_id = str(uuid4()), str(uuid4())
        endpoint = subprocess.Popen([str(stage / "bridge"), "--telemetry-server",
                                     str(cmd), str(command_gid), sch_id, motion_id],
                                    **options(motion_uid, primary))
        try:
            addr = cmd / "cmd.sock"
            wait_socket(endpoint, addr)
            def rpc(operation, source=sch_id, target=motion_id):
                return probe(sch_uid, sch_primary, (command_gid,), "rpc", addr,
                             motion_uid, command_gid, source, target, operation)
            require(rpc("status")["result"] == "OK", "SCH Status failed")
            require(rpc("arm")["disposition"] == "DENIED", "Telemetry-only Arm admitted")
            require(rpc("drive")["disposition"] == "DENIED", "Telemetry-only setpoint admitted")
            require(rpc("stop")["disposition"] == "ADMITTED", "Protective STOP failed")
            require(rpc("status", source=str(uuid4()))["result"] == "STALE_GENERATION",
                    "Old SCH source not rejected")
            require(rpc("status", target=str(uuid4()))["result"] == "STALE_GENERATION",
                    "Old Motion generation not rejected")
            probe(web_uid, web_primary, (), "denied", addr)
            probe(sch_uid, sch_primary, (), "denied", addr)
        finally:
            stop(endpoint)

        # Real SDH source registration and lifecycle on separate sacrificial
        # root. No data are published, not even fake unavailable samples.
        hub = root / "sdh"
        hub.mkdir(mode=0o755)
        hub.chmod(0o755)
        for name, gid in groups.items():
            leaf(hub / name, sdh_uid, gid)
        proc = subprocess.Popen([str(stage / "sdh"), "--local", str(hub),
                                 *(str(groups[name]) for name in LANES)],
                                **options(sdh_uid, sdh_primary))
        try:
            admin = hub / "admin/lifecycle.sock"
            writer = hub / "motion/receiver.sock"
            wait_socket(proc, admin)
            wait_socket(proc, writer)
            client = LifecycleClient(hub, 11, SharedAccess(sdh_uid, groups["admin"]))
            old = client.status("motion")
            require(not old.active and set(dict(old.epochs)) == PRODUCERS,
                    "Unexpected initial Motion producer state")
            active = client.activate(old)
            require(active.active and old.sdh_generation == active.sdh_generation
                    and not set(dict(old.epochs).values()) & set(dict(active.epochs).values()),
                    "Motion lifecycle activation incorrect")
            probe(sch_uid, sch_primary, (command_gid,), "denied", writer)
            probe(motion_uid, groups["motion"], (), "denied", admin)
            probe(web_uid, web_primary, (groups["read"],), "denied", writer)
            retired = client.lost(active)
            require(not retired.active and retired.epochs == active.epochs
                    and retired.sdh_generation == active.sdh_generation, "Retirement incorrect")
            require(client.status("motion") == retired, "Retired state not confirmed")
        finally:
            stop(proc)
    print("MOTION_SEPARATE_PRINCIPAL_QUALIFICATION_PASS (no CAN; no installed changes)")


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--child":
        child(*sys.argv[2:])
        return
    parser = argparse.ArgumentParser()
    parser.add_argument("--build", required=True, type=Path)
    args = parser.parse_args()
    build = args.build.resolve(strict=True)
    sys.path[:0] = [str(build / "generated"), str(REPO)]
    qualify(build)


if __name__ == "__main__":
    main()
