"""Pi-only D.1.4: crash of an isolated read-only worker, synthetic media recovery.

No operational service restart, hardware acquisition or power loss. All roots
and per-process logs are retained; only Popen child processes are signalled.
"""

import argparse
from contextlib import closing, contextmanager
import hashlib
import io
import json
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

import ycl_transport_v1_pb2 as ycl
import vision_worker_v1_pb2 as wire

from libraries.ycl.transport import TransportError
from storage.catalogue import Catalogue
from storage.publication import Publication
from storage.recovery import Recovery
from vision.worker import isolated_root
from vision.worker_protocol import VisionClient

WEB_PROFILE = """
import json
import statistics
import sys
import time
import ycl_transport_v1_pb2 as ycl
import vision_worker_v1_pb2 as wire
from vision.worker_protocol import VisionClient

path, generation, old = sys.argv[1:]
client = VisionClient(path)
try:
    warm = client.status(1000, expected_generation=generation)
    assert warm.header.result == ycl.OK and warm.status.state == wire.READY
    times = []
    for _ in range(50):
        start = time.perf_counter_ns()
        reply = client.status(1000, expected_generation=generation)
        times.append((time.perf_counter_ns() - start) / 1e6)
        assert reply.header.result == ycl.OK and reply.status.state == wire.READY
        assert reply.status.HasField("owns_device") and not reply.status.owns_device
        assert reply.status.HasField("capture_ready") and not reply.status.capture_ready
    fence = client.status(1000, expected_generation=old)
    assert fence.header.result == ycl.STALE_GENERATION and not fence.HasField("status")
finally:
    client.close()
print(json.dumps({"samples": len(times), "min_ms": min(times),
                  "median_ms": statistics.median(times), "max_ms": max(times),
                  "stale_generation": "PASS"}))
"""


def elapsed(start):
    return round((time.perf_counter_ns() - start) / 1e6, 3)


def new_root():
    root = Path(tempfile.mkdtemp(prefix="yorik-vision-", dir=Path.home()))
    print("Test data retained at:", root, flush=True)
    return root


def worker_command(root, device):
    return [sys.executable, "-B", "-m", "vision.worker", "--root", str(root),
            "--device-id", device]


def reconciliation(root):
    return [sys.executable, "-B", "-m", "vision.worker", "--root", str(root),
            "--reconcile-endpoint"]


def run_command(args, code, marker):
    result = subprocess.run(args, capture_output=True, text=True, timeout=15)
    assert result.returncode == code and marker in result.stdout + result.stderr, result
    return result


@contextmanager
def worker(root, device, label):
    log = Path(str(root) + f".{label}.log")
    with log.open("x") as stream:
        start = time.perf_counter_ns()
        process = subprocess.Popen(worker_command(root, device), stdout=stream,
                                   stderr=subprocess.STDOUT)
        try:
            yield process, start
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
                    raise RuntimeError(f"forced cleanup of test child; see {log}")


def await_status(root, process, expected):
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        assert process.poll() is None, "worker exited before status"
        if not (root / "worker.sock").exists():
            time.sleep(.02)
            continue
        client = VisionClient(root / "worker.sock")
        try:
            try:
                reply = client.status(1000)
            except TransportError:
                continue
            assert reply.header.result == ycl.OK
            if reply.status.state == expected:
                return reply
            assert reply.status.state == wire.STARTING, reply
        finally:
            client.close()
        time.sleep(.02)
    raise RuntimeError("worker status deadline")


def assert_ready(reply, mode):
    s = reply.status
    assert s.state == wire.READY and s.storage_state == wire.STORAGE_READY
    assert s.recovery_mode == mode and s.camera_state == wire.CAMERA_UNAVAILABLE
    assert s.HasField("owns_device") and not s.owns_device
    assert s.HasField("capture_ready") and not s.capture_ready


def stop_worker(root, process, code):
    start = time.perf_counter_ns()
    process.terminate()
    assert process.wait(timeout=15) == code
    assert not (root / "worker.sock").exists(), "normal exit retained endpoint"
    return elapsed(start)


def read_db(root):
    return closing(sqlite3.connect((root / "storage/catalogue.sqlite3").as_uri() + "?mode=ro",
                                    uri=True))


def assert_empty(root, marker):
    with read_db(root) as db:
        assert db.execute("SELECT state FROM storage_session").fetchone()[0] == marker
        for table in ("operations", "frames", "media", "reservations"):
            assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0


def process_sample(pid):
    tail = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    values = {}
    for line in Path(f"/proc/{pid}/status").read_text().splitlines():
        key, _, value = line.partition(":")
        if key in ("VmRSS", "VmHWM", "Threads"):
            values[key] = int(value.split()[0])
    return {"cpu_ticks": int(tail[11]) + int(tail[12]),
            "rss_kib": values["VmRSS"], "peak_rss_kib": values["VmHWM"],
            "threads": values["Threads"]}


def measure_idle(pid):
    start = time.perf_counter()
    before = process_sample(pid)
    time.sleep(3)
    after = process_sample(pid)
    duration = time.perf_counter() - start
    cpu = (after["cpu_ticks"] - before["cpu_ticks"]) / os.sysconf("SC_CLK_TCK")
    assert cpu >= 0
    return {"duration_s": round(duration, 3), "cpu_ms": round(cpu * 1000, 3),
            "cpu_pct_one_core": round(100 * cpu / duration, 3),
            "before": before, "after": after}


def crash_cycle(root, web_python, device):
    path = root / "worker.sock"
    with worker(root, device, "before-crash") as (process, start):
        first = await_status(root, process, wire.READY)
        initial_ms = elapsed(start)
        assert_ready(first, "STARTUP")
        generation = first.header.worker_generation
        inode = path.stat().st_ino
        run_command(worker_command(root, device), 1, "ENDPOINT_OWNED")
        run_command(reconciliation(root), 1, "ENDPOINT_OWNED")
        assert path.stat().st_ino == inode
        idle = measure_idle(process.pid)

        client = VisionClient(path)
        try:
            assert client.status(1000, expected_generation=generation).header.result == ycl.OK
            process.kill()  # only this explicitly created test child
            assert process.wait(timeout=5) == -signal.SIGKILL
            moment = time.perf_counter_ns()
            try:
                client.status(500, expected_generation=generation)
                raise AssertionError("status succeeded after confirmed child exit")
            except TransportError as exc:
                assert exc.code in ("SEND_TIMEOUT", "REPLY_TIMEOUT", "EXCHANGE_FAILED"), exc
                loss = {"code": exc.code, "ms": elapsed(moment)}
            try:
                client.status(1000)
                raise AssertionError("retired client was usable")
            except TransportError as exc:
                assert exc.code == "CLOSED"
        finally:
            client.close()

    assert_empty(root, "ACTIVE")
    assert path.is_socket(), "expected Linux socket pathname after SIGKILL"
    stale_inode = path.stat().st_ino
    run_command(worker_command(root, device), 1, "ENDPOINT_EXISTS")
    assert path.stat().st_ino == stale_inode
    moment = time.perf_counter_ns()
    run_command(reconciliation(root), 0, "VISION_ENDPOINT_REMOVED_STALE")
    reconcile_ms = elapsed(moment)
    assert not path.exists()
    assert_empty(root, "ACTIVE")  # endpoint recovery itself cannot open Storage
    run_command(reconciliation(root), 0, "VISION_ENDPOINT_ABSENT")

    with worker(root, device, "after-crash") as (process, start):
        second = await_status(root, process, wire.READY)
        restart_ms = elapsed(start)
        assert_ready(second, "STARTUP")
        new_generation = second.header.worker_generation
        assert new_generation != generation
        web = run_command([web_python, "-B", "-c", WEB_PROFILE, str(path),
                           new_generation, generation], 0, '"stale_generation": "PASS"')
        profile = json.loads(web.stdout)
        shutdown_ms = stop_worker(root, process, 0)
    assert_empty(root, "CLEAN_SHUTDOWN")
    return {"root": str(root), "initial_ready_ms": initial_ms, "restart_ready_ms": restart_ms,
            "ipc_reconcile_command_ms": reconcile_ms, "clean_shutdown_ms": shutdown_ms,
            "old_generation": generation, "new_generation": new_generation,
            "duplicate_owner_refused": True, "live_reconciliation_refused": True,
            "stale_bind_refused": True, "absent_reconcile_noop": True,
            "client_loss": loss, "retired_client": True, "idle": idle, "web_status": profile,
            "operations": 0, "media": 0}


def seed(root, *, partial):
    """Persist synthetic fixture, no real camera capture and no clean marker."""
    data_root = isolated_root(root) / "storage"
    payload = b"YORIK-D14-SYNTHETIC\n" * 8192
    digest = hashlib.sha256(payload).hexdigest()
    with Catalogue(data_root) as cat:
        with Recovery(cat) as scan:
            while not scan.done:
                scan.step()
            assert scan.complete
        operation = cat.admit(str(uuid4()), "D14_SYNTHETIC", {"synthetic": True}, len(payload) * 2)
        row = cat.register_media(operation["id"], kind="WORKING", extension="bin",
                                 expected_bytes=len(payload), sha256=digest)
        cat.append_metadata(row["id"], {"synthetic": True}, expected_revision=0)
        if partial:
            staging = data_root / "staging"
            staging.mkdir(mode=0o700)
            with (staging / (row["id"] + ".part")).open("xb") as stream:
                stream.write(payload[:1024])
                stream.flush()
                os.fsync(stream.fileno())
            fd = os.open(staging, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
            cat.sync_root()
        else:
            Publication(cat).publish(row["id"], io.BytesIO(payload))
        cat.seal_set(operation["id"], [row["id"]])
    return operation["id"], row, payload


def verify_fixture(root, operation, row, payload, *, partial):
    with read_db(root) as db:
        op = db.execute("SELECT id,state FROM operations").fetchall()
        media = db.execute("SELECT id,state,expected_bytes,expected_sha256 FROM media").fetchall()
        seal = db.execute("SELECT committed_ns FROM publication_sets WHERE operation_id=?",
                          (operation,)).fetchone()[0]
        marker = db.execute("SELECT state FROM storage_session").fetchone()[0]
        reserved = db.execute("SELECT COALESCE(SUM(bytes),0) FROM reservations").fetchone()[0]
        report = json.loads(db.execute("SELECT payload FROM recovery_reports WHERE mode='STARTUP'")
                            .fetchone()[0])["counts"]
        assert db.execute("SELECT COUNT(*) FROM frames").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM unsettled_commits").fetchone()[0] == 0
    assert media == [(row["id"], "PENDING" if partial else "COMMITTED",
                      len(payload), hashlib.sha256(payload).hexdigest())]
    assert op == [(operation, "SEALED" if partial else "COMMITTED")]
    final = root / "storage" / row["relative_path"]
    stage = root / "storage/staging" / (row["id"] + ".part")
    if partial:
        assert seal is None and marker == "ACTIVE" and reserved == len(payload) * 2
        assert report.get("INCOMPLETE_SET") == 1 and not final.exists()
        assert stage.read_bytes() == payload[:1024]
    else:
        assert seal is not None and marker == "CLEAN_SHUTDOWN" and reserved == 0
        assert report.get("RECONCILED_SET") == 1 and not stage.exists()
        assert final.read_bytes() == payload
    return {"operation_id": operation, "media_id": row["id"], "operation_state": op[0][1],
            "committed_ns": seal, "storage_marker": marker, "reserved_bytes": reserved,
            "recovery_counts": report, "expected_bytes": len(payload),
            "checked_bytes": 1024 if partial else len(payload)}


def fixture_cycle(root, device, *, partial):
    operation, row, payload = seed(root, partial=partial)
    with worker(root, device, "fixture") as (process, start):
        reply = await_status(root, process, wire.ERROR if partial else wire.READY)
        ready_ms = elapsed(start)
        if partial:
            assert reply.status.error_code == "STORAGE_RECONCILIATION_REQUIRED"
            assert reply.status.storage_state == wire.STORAGE_ERROR
            assert reply.status.camera_state == wire.CAMERA_UNSPECIFIED
        else:
            assert_ready(reply, "STARTUP")
        stop_ms = stop_worker(root, process, 1 if partial else 0)
    result = verify_fixture(root, operation, row, payload, partial=partial)
    result.update(root=str(root), status_ms=ready_ms, stop_ms=stop_ms)
    if not partial:
        # Receipt and IDs persist unchanged across a subsequent clean reopen.
        with worker(root, device, "fixture-reopen") as (process, start):
            second = await_status(root, process, wire.READY)
            assert_ready(second, "SKIPPED_CLEAN")
            result["clean_reopen_ms"] = elapsed(start)
            stop_worker(root, process, 0)
        assert verify_fixture(root, operation, row, payload, partial=False)["committed_ns"] == result["committed_ns"]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--web-python", required=True)
    parser.add_argument("--device-id", required=True)
    args = parser.parse_args()
    crash = crash_cycle(new_root(), args.web_python, args.device_id)
    sealed = fixture_cycle(new_root(), args.device_id, partial=False)
    partial = fixture_cycle(new_root(), args.device_id, partial=True)
    print(json.dumps({"result": "VISION_RECOVERY_TARGET_PASS",
                      "crash": crash, "sealed_fixture": sealed, "partial_fixture": partial,
                      "limitations": ["isolated read-only worker SIGKILL, not power loss",
                                      "synthetic media fixtures seeded separately, not camera capture",
                                      "idle sample 3 s, 50 sequential Web status exchanges"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
