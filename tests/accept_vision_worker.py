"""Pi-only isolated actual worker and Web-runtime status/restart acceptance."""

import argparse
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time

# Separate interpreter: exact Web venv, not a local mock.
WEB_PROBE = """
import json
import sys
import time
from uuid import uuid4

import ycl_transport_v1_pb2 as ycl
import vision_worker_v1_pb2 as wire
from libraries.ycl.protocol import HealthClient
from libraries.ycl.transport import TransportError
from vision.worker_protocol import VisionClient

path, mode, old = sys.argv[1:]
deadline = time.monotonic() + 8
while True:
    client = VisionClient(path)
    try:
        try:
            reply = client.status(1000)
        except TransportError:
            if time.monotonic() >= deadline:
                raise
            continue
        assert reply.header.result == ycl.OK
        if reply.status.state == wire.ERROR:
            raise RuntimeError(reply.status.error_code)
        if reply.status.state == wire.READY:
            break
        assert reply.status.state == wire.STARTING
        assert time.monotonic() < deadline
        time.sleep(.05)
    finally:
        client.close()
s = reply.status
generation = reply.header.worker_generation
assert s.camera_id == "CAM01" and s.provider_id == "picamera2"
assert s.storage_state == wire.STORAGE_READY and s.recovery_mode == mode
assert s.camera_state == wire.CAMERA_UNAVAILABLE
assert s.HasField("owns_device") and not s.owns_device
assert s.HasField("capture_ready") and not s.capture_ready
assert not s.HasField("clean_shutdown") and not s.HasField("error_code")
client = VisionClient(path)
try:
    assert client.status(1000, expected_generation=generation).header.result == ycl.OK
    fenced = client.status(1000, expected_generation=old or str(uuid4()))
    assert fenced.header.result == ycl.STALE_GENERATION and not fenced.HasField("status")
finally:
    client.close()
health = HealthClient(path)
try:
    assert health.probe(1000, expected_generation=generation).header.result == ycl.OK
finally:
    health.close()
print(json.dumps({"generation": generation, "recovery_mode": mode,
                  "camera_owned": s.owns_device, "capture_ready": s.capture_ready,
                  "health": "OK", "generation_fence": "PASS"}))
"""


def run_cycle(root, web_python, device_id, mode, old, number):
    log = Path(str(root) + f".cycle{number}.log")
    with log.open("x") as stream:
        process = subprocess.Popen([sys.executable, "-B", "-m", "vision.worker",
                                    "--root", str(root), "--device-id", device_id],
                                   stdout=stream, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + 5
            path = root / "worker.sock"
            while not path.exists():
                assert process.poll() is None, f"worker exited; see {log}"
                assert time.monotonic() < deadline, "worker IPC socket not created"
                time.sleep(.02)
            probe = subprocess.run([web_python, "-B", "-c", WEB_PROBE, str(path),
                                    mode, old], capture_output=True,
                                   text=True, timeout=15)
            if probe.returncode:
                raise RuntimeError(f"Web status probe failed: {probe.stderr[-2000:]}")
            result = json.loads(probe.stdout)
            assert result["generation"] != old
            process.terminate()
            assert process.wait(timeout=15) == 0, f"worker shutdown failed; see {log}"
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
                    raise RuntimeError("forced test cleanup; clean shutdown NOT confirmed")
    assert not (root / "worker.sock").exists()
    assert "VISION_WORKER_CLEAN_STOP" in log.read_text()
    with sqlite3.connect((root / "storage/catalogue.sqlite3").as_uri() + "?mode=ro",
                         uri=True) as db:
        assert db.execute("SELECT state FROM storage_session").fetchone()[0] == "CLEAN_SHUTDOWN"
        for table in ("operations", "frames", "media", "reservations"):
            assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--web-python", required=True)
    parser.add_argument("--device-id", required=True)
    args = parser.parse_args()
    root = Path(tempfile.mkdtemp(prefix="yorik-vision-", dir=Path.home()))
    print("Test data retained at:", root, flush=True)
    first = run_cycle(root, args.web_python, args.device_id, "STARTUP", "", 1)
    second = run_cycle(root, args.web_python, args.device_id, "SKIPPED_CLEAN",
                       first["generation"], 2)
    print(json.dumps({"result": "VISION_WORKER_TARGET_PASS", "root": str(root),
                      "cycles": [first, second], "clean_shutdowns": 2,
                      "catalogue_operations": 0, "media": 0}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
