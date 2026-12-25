"""Pi A.3.2 acceptance in the Web venv; two isolated preview-only Workers."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import stat
import subprocess
import time

from app.gateways.preview_gateway import MAX_AGE_NS, PreviewGateway
from vision.preview_protocol import PREVIEW_MAX_AGE_NS
from vision.worker_protocol import VisionClient
import vision_worker_v1_pb2 as wire
import ycl_transport_v1_pb2 as ycl


def check(ok, detail):
    if not ok:
        raise RuntimeError(detail)


def wait(get, predicate, *, timeout=10, process=None):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process is not None:
            check(process.poll() is None, "Worker exited prematurely; inspect cycle log")
        value = get()
        if predicate(value):
            return value
        time.sleep(.015)
    raise RuntimeError("observation timeout")


def sample(gateway, process):
    first = last = None
    start = time.monotonic()
    for _ in range(10):
        view = wait(gateway.snapshot, lambda v: v.frame is not None and
                    (last is None or v.frame.metadata.cursor != last.frame.metadata.cursor),
                    process=process)
        m = view.frame.metadata
        check(0 <= time.monotonic_ns() - m.published_ns <= MAX_AGE_NS, "stale frame")
        if first is None:
            first = view
        else:
            check(view.worker_generation == first.worker_generation and
                  m.generation == last.frame.metadata.generation and
                  m.sequence > last.frame.metadata.sequence, "frame identity regression")
        last = view
    elapsed = time.monotonic() - start
    for view in (first, last):
        # Decode using existing system Pillow, not a new Web dependency.
        subprocess.run(["/usr/bin/python3", "-B", "-c",
                        "import io,sys; from PIL import Image; "
                        "im=Image.open(io.BytesIO(sys.stdin.buffer.read())); "
                        "im.load(); assert im.format=='JPEG' and im.size==(640,360)"],
                       input=view.frame.jpeg, check=True, timeout=5)
    time.sleep(.4)  # consumer delay, without stopping gateway polling
    fresh = wait(gateway.snapshot, lambda v: v.frame is not None and
                 v.frame.metadata.generation == last.frame.metadata.generation and
                 v.frame.metadata.sequence > last.frame.metadata.sequence+1, process=process)
    return {"worker_generation": last.worker_generation,
            "preview_generation": last.frame.metadata.generation,
            "frames": 10, "observed_fps": round(10/elapsed, 3),
            "slow_reader_sequence_advance": fresh.frame.metadata.sequence-last.frame.metadata.sequence}


def cycle(root, device_id, gateway, number):
    log = root.with_name(root.name + f".cycle{number}.log")
    with log.open("x") as output:
        process = subprocess.Popen(["/usr/bin/python3", "-B", "-m", "vision.worker",
                                    "--root", str(root), "--device-id", device_id, "--bench-preview"],
                                   stdout=output, stderr=subprocess.STDOUT)
        try:
            result = sample(gateway, process)
            # Independent status exchange while the Web gateway is streaming.
            control = VisionClient(root/"worker.sock")
            try:
                status = control.status(expected_generation=result["worker_generation"])
                check(status.header.result == ycl.OK and status.status.state == wire.READY
                      and status.status.capture_activity == wire.CAPTURE_ACTIVITY_DISABLED,
                      "control status failed or capture not disabled")
            finally:
                control.close()
        finally:
            if process.poll() is None:
                process.terminate()  # only this exact child; never force-kill or reconcile
            process.wait(timeout=20)
    check(process.returncode == 0 and "VISION_WORKER_CLEAN_STOP" in log.read_text(),
          f"Worker clean stop not proven: {log}")
    check(not any((root/name).exists() for name in ("worker.sock", "preview.sock")),
          "socket left behind")
    start = time.monotonic()
    wait(gateway.snapshot, lambda v: v.frame is None and v.state == "UNAVAILABLE", timeout=3)
    result["loss_observed_ms_after_exit"] = round((time.monotonic()-start)*1000, 3)
    result["clean_stop"] = True
    result["control_status_ok"] = True
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--device-id", required=True)
    args = parser.parse_args()
    root = args.root
    info = root.lstat()
    check(root.is_absolute() and root.resolve() == root and root.parent == Path.home().resolve()
          and root.name.startswith("yorik-vision-") and stat.S_ISDIR(info.st_mode)
          and info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700
          and not any(root.iterdir()), "fresh private isolated root required")
    check(MAX_AGE_NS == PREVIEW_MAX_AGE_NS, "freshness ceiling drift")
    gateway = PreviewGateway(root/"preview.sock")
    try:
        gateway.start()  # intentionally before Worker exists
        wait(gateway.snapshot, lambda v: v.state == "UNAVAILABLE" and v.frame is None)
        first = cycle(root, args.device_id, gateway, 1)
        second = cycle(root, args.device_id, gateway, 2)
        check(first["worker_generation"] != second["worker_generation"], "Worker generation reused")
        check(first["preview_generation"] != second["preview_generation"], "preview generation reused")
    finally:
        asyncio.run(gateway.close())
    check(gateway.snapshot().state == "STOPPED" and gateway.snapshot().frame is None, "gateway not closed")
    print(json.dumps({"result": "BENCH_WEB_PREVIEW_GATEWAY_PASS", "root": str(root),
                      "cycles": [first, second], "gateway_closed": True}, indent=2))


if __name__ == "__main__":
    main()
