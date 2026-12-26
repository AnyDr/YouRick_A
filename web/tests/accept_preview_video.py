"""B.1 isolated native HTTPS MJPEG five-viewer acceptance.

State/Control use an explicit synthetic SDH view in the loopback test process;
real SDH IPC is qualified separately. The existing Web service is untouched.
"""
import argparse
import asyncio
from contextlib import ExitStack
import getpass
import json
import os
from pathlib import Path
import socket
import signal
import ssl
import statistics
import subprocess
import sys
import tempfile
import time
from urllib.error import URLError

from websockets.asyncio.client import connect

from accept_capture_wss import Wire, state_sync, drain, private_root, process_sample
from accept_media_https import Client, SESSION, check, denied, service_sample
from app.gateways.preview_video import VIDEO_PATH, BOUNDARY
from app.protocol import CONTROL_SERVER_TYPES, STATE_SERVER_TYPES
from vision.provider import PREVIEW_MAX_BYTES

PORT = 18443
ORIGIN = f"https://127.0.0.1:{PORT}"
COUNT = 50


def get_pin(label):
    pin = getpass.getpass(label)
    check(len(pin) == 6 and pin.isascii() and pin.isdecimal(), "Invalid PIN format")
    return pin


def open_stream(client, timeout=12):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        response = client.open(VIDEO_PATH)
        if response.code == 200:
            try:
                check(response.headers.get("Content-Type") == f"multipart/x-mixed-replace; boundary={BOUNDARY}"
                      and response.headers.get("Cache-Control") == "no-store"
                      and response.headers.get("X-Preview-Profile") == "BENCH_CAM01_JPEG_640x360_10FPS",
                      "Wrong stream headers")
            except Exception:
                response.close()
                raise
            return response
        with response:
            check(response.code in (429, 503), f"Unexpected stream HTTP {response.code}")
        time.sleep(.1)
    raise RuntimeError("Stream not ready")


def read_part(response):
    line = response.readline(1024)
    if line in (b"", f"--{BOUNDARY}--\r\n".encode()):
        return None
    check(line == f"--{BOUNDARY}\r\n".encode(), "Invalid boundary")
    headers = {}
    for _ in range(12):
        line = response.readline(1024)
        if line == b"\r\n":
            break
        check(line.endswith(b"\r\n") and b":" in line, "Invalid part header")
        name, value = line.decode("ascii").strip().split(":", 1)
        check(name not in headers, "Duplicate part header")
        headers[name] = value.strip()
    else:
        raise RuntimeError("Too many part headers")
    length = int(headers["Content-Length"])
    check(headers["Content-Type"] == "image/jpeg" and 0 < length <= PREVIEW_MAX_BYTES, "Invalid JPEG part")
    jpeg = response.read(length)
    check(len(jpeg) == length and jpeg.startswith(b"\xff\xd8") and jpeg.endswith(b"\xff\xd9")
          and response.read(2) == b"\r\n", "Truncated JPEG part")
    return {"sequence": int(headers["X-Preview-Sequence"]),
            "epoch": (headers["X-Worker-Generation"], headers["X-Preview-Generation"]),
            "published": int(headers["X-Preview-Published-Monotonic-Ns"]),
            "acquired": int(headers["X-Preview-Acquired-Monotonic-Ns"]),
            "received": time.monotonic_ns(), "jpeg": jpeg}


def required_part(response):
    part = read_part(response)
    check(part is not None, "Stream ended during sample")
    return part


def decode(jpeg):
    subprocess.run(["/usr/bin/python3", "-B", "-c",
                    "import sys,io; from PIL import Image; "
                    "im=Image.open(io.BytesIO(sys.stdin.buffer.read())); "
                    "im.load(); assert im.format=='JPEG' and im.size==(640,360)"],
                   input=jpeg, check=True, timeout=5)


def stats(values):
    return {"min": round(min(values), 3), "median": round(statistics.median(values), 3),
            "max": round(max(values), 3)}


def sample(client):
    with open_stream(client) as response:
        denied(client, VIDEO_PATH, 429, "RATE_LIMITED")
        for _ in range(5):  # exclude discovery / startup from throughput
            required_part(response)
        first = previous = required_part(response)
        ages, acquisition = [], []
        size, skipped = 0, 0
        for _ in range(COUNT-1):
            item = required_part(response)
            check(item["epoch"] == first["epoch"] and item["sequence"] > previous["sequence"],
                  "Generation or sequence regression")
            check(0 < item["acquired"] <= item["published"] <= item["received"], "Invalid host timestamps")
            size += len(item["jpeg"])
            skipped += item["sequence"] - previous["sequence"] - 1
            ages.append((item["received"]-item["published"])/1e6)
            acquisition.append((item["received"]-item["acquired"])/1e6)
            previous = item
        elapsed = (previous["received"]-first["received"])/1e9
        # A TCP receive buffer may hold previously handed-off bytes; this is
        # observational, not proof of no kernel/browser buffering.
        time.sleep(.4)
        next_part = required_part(response)
        check(next_part["epoch"] == first["epoch"] and next_part["sequence"] > previous["sequence"], "Slow reader regression")
        decode(first["jpeg"])
        decode(previous["jpeg"])
        return {"worker_generation": first["epoch"][0], "preview_generation": first["epoch"][1],
                "frames": COUNT, "warm_fps": round((COUNT-1)/elapsed, 3),
                "jpeg_mbit_per_s": round(size*8/elapsed/1e6, 3),
                "publication_to_receive_ms": stats(ages), "acquisition_to_receive_ms": stats(acquisition),
                "sequence_skips": skipped, "slow_reader_next_sequence_advance": next_part["sequence"]-previous["sequence"],
                "slow_reader_next_age_ms": round((next_part["received"]-next_part["published"])/1e6, 3)}


async def concurrent_viewers(inspector, developer, observers, context):
    kwargs = dict(ssl=context, origin=ORIGIN, additional_headers={"Cookie": inspector.cookie()},
                  proxy=None, open_timeout=5, close_timeout=2, max_size=512*1024, compression=None)
    wss = ORIGIN.replace("https:", "wss:")
    rtts = []
    async with connect(wss+"/ws/v1/state", **kwargs) as ss:
        state = Wire(ss, STATE_SERVER_TYPES)
        await state_sync(state)
        async with connect(wss+"/ws/v1/control", **kwargs) as cs:
            control = Wire(cs, CONTROL_SERVER_TYPES)
            await control.hello("control.hello")
            held = await control.exchange("control.bind", {"state_stream": state.stream}, "control.snapshot")
            check(held["owned"] and held["owner_role"] == "INSPECTOR"
                  and not held["protection_active"] and not held["link_warning"], "Lease not ready")
            lease = {key: held[key] for key in ("generation", "lease_id")}
            async def heartbeat():
                seq = 0
                while True:
                    seq += 1
                    started = time.monotonic_ns()
                    r = await control.exchange("control.heartbeat", {**lease, "sequence": seq}, "control.snapshot")
                    check(r["accepted"] and r["owned"] and not r["link_warning"] and not r["protection_active"]
                          and all(r[k] == v for k, v in lease.items()), "Control lost")
                    rtts.append((time.monotonic_ns()-started)/1e6)
                    await asyncio.sleep(.2)
            pulse, state_task = asyncio.create_task(heartbeat()), asyncio.create_task(drain(state))
            async def both():
                return await asyncio.gather(*(asyncio.to_thread(sample, client) for client in (inspector, developer, *observers)))
            viewers = asyncio.create_task(both())
            try:
                done, _ = await asyncio.wait((viewers, pulse, state_task), return_when=asyncio.FIRST_COMPLETED)
                for task in (pulse, state_task):
                    if task in done:
                        task.result()
                        raise RuntimeError("State/Control ended early")
                i, d, *o = viewers.result()
                check(all(v["worker_generation"] == i["worker_generation"]
                          and v["preview_generation"] == i["preview_generation"] for v in (d, *o)),
                      "Viewers not sharing source")
                check(len(rtts) > 0, "No Control heartbeat")
                return {"inspector": i, "developer": d, "observers": o, "control_heartbeats": len(rtts),
                        "control_rtt_ms": stats(rtts)}
            finally:
                for task in (pulse, state_task, viewers):
                    task.cancel()
                await asyncio.gather(pulse, state_task, viewers, return_exceptions=True)


def drain_end(response):
    start = time.monotonic()
    count = 0
    while time.monotonic()-start < 3 and count < 40:
        if read_part(response) is None:
            return {"elapsed_ms": round((time.monotonic()-start)*1000, 3), "buffered_parts": count}
        count += 1
    raise RuntimeError("Stream did not end")


def stop(process, web_log=None):
    if process.poll() is None:
        process.terminate()
    rc = process.wait(timeout=25)
    if web_log is None:
        check(rc == 0, "Worker shutdown failed; inspect log")
    else:
        # Uvicorn may re-raise SIGTERM after completing ASGI lifespan shutdown.
        check(rc in (0, -signal.SIGTERM) and "Application shutdown complete." in web_log.read_text(),
              "Web shutdown not proven; inspect log")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--device-id", required=True)
    args = parser.parse_args()
    root = private_root(args.root)
    check(not any(root.iterdir()) and sys.stdin.isatty(), "Fresh private root and interactive terminal required")
    with socket.socket() as test:
        test.bind(("127.0.0.1", PORT))  # refuse an already occupied test port
    inspector_pin, developer_pin = get_pin("Inspector PIN: "), get_pin("Developer PIN: ")
    before, origin, media = service_sample()
    report = {}
    with tempfile.TemporaryDirectory(prefix="yorik-preview-tls-") as directory, ExitStack() as stack:
        cert, key = Path(directory)/"cert.pem", Path(directory)/"key.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                        "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1",
                        "-keyout", str(key), "-out", str(cert)], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
        context = ssl.create_default_context(cafile=str(cert))
        log_worker = root.with_name(root.name+".worker.log")
        log_web = root.with_name(root.name+".web.log")
        worker = subprocess.Popen(["/usr/bin/python3", "-B", "-m", "vision.worker", "--root", str(root),
                                   "--device-id", args.device_id, "--bench-preview"],
                                  stdout=stack.enter_context(log_worker.open("x")), stderr=subprocess.STDOUT)
        stack.callback(stop, worker)
        # Entirely isolated loopback process. Remove every inherited Yorik opt-in.
        env = {k: v for k, v in os.environ.items() if not k.startswith("YORIK_")}
        env.update(YORIK_PREVIEW_ORIGIN=ORIGIN, YORIK_PREVIEW_NETWORK="127.0.0.0/8",
                   YORIK_PREVIEW_SOCKET=str(root/"preview.sock"))
        web = subprocess.Popen([sys.executable, "-B", str(Path(__file__).with_name("sdh_fixture.py")), "--host", "127.0.0.1",
                                "--port", str(PORT), "--ssl-certfile", str(cert), "--ssl-keyfile", str(key)],
                               env=env, stdout=stack.enter_context(log_web.open("x")), stderr=subprocess.STDOUT)
        stack.callback(stop, web, log_web)
        anonymous, inspector, developer = (Client(ORIGIN, context) for _ in range(3))
        deadline = time.monotonic()+15
        while True:
            check(web.poll() is None and worker.poll() is None, "Child exited; inspect logs")
            try:
                anonymous.json("/api/v1/info")
                break
            except URLError:
                check(time.monotonic() < deadline, "HTTPS did not become ready")
                time.sleep(.1)
        denied(anonymous, VIDEO_PATH, 401, "AUTH_REQUIRED")
        check(developer.json(SESSION+"/observe", post={}).get("role") == "OBSERVER", "Observer login failed")
        check(developer.json(SESSION+"/developer", post={"pin": developer_pin}).get("role") == "DEVELOPER", "Developer elevation failed")
        check(inspector.json(SESSION+"/login", post={"pin": inspector_pin}).get("role") == "INSPECTOR", "Inspector login failed")
        denied(inspector, VIDEO_PATH, 403, "FORBIDDEN", headers={"Origin": "https://invalid.example"})
        observers = [Client(ORIGIN, context) for _ in range(3)]
        for observer in observers:
            check(observer.json(SESSION+"/observe", post={}).get("role") == "OBSERVER", "Observer login failed")
            denied(observer, "/api/v1/media/00000000-0000-4000-8000-000000000000/original", 403, "FORBIDDEN")
        # Warm readiness before resource measurements; no control lease required.
        with open_stream(inspector) as response:
            required_part(response)
        web_before, worker_before = process_sample(web.pid), process_sample(worker.pid)
        started = time.monotonic()
        report.update(asyncio.run(concurrent_viewers(inspector, developer, observers, context)))
        elapsed = time.monotonic()-started
        for name, old, process in (("web", web_before, web), ("worker", worker_before, worker)):
            new = process_sample(process.pid)
            report[name+"_resources"] = {"rss_kib_before": old["memory_kib"], "rss_kib_after": new["memory_kib"],
                                         "peak_rss_kib": new["peak_rss_kib"],
                                         "cpu_percent_of_one_core": round(100*(new["cpu_ticks"]-old["cpu_ticks"])/os.sysconf("SC_CLK_TCK")/elapsed, 2)}
        with open_stream(inspector) as response:
            required_part(response)
            inspector.logout()
            report["logout_stream_end"] = drain_end(response)
        denied(inspector, VIDEO_PATH, 401, "AUTH_REQUIRED")
        with open_stream(developer) as response:
            required_part(response)
            stop(worker)
            report["worker_stop_stream_end"] = drain_end(response)
        denied(developer, VIDEO_PATH, 503, "DATA_UNAVAILABLE")
        developer.logout()
        for observer in observers:
            observer.logout()
        stop(web, log_web)
    check("VISION_WORKER_CLEAN_STOP" in log_worker.read_text()
          and not any((root/name).exists() for name in ("worker.sock", "preview.sock")), "Worker clean stop not proven")
    after, end_origin, end_media = service_sample()
    check((before["pid"], before["start_ticks"], origin, media) ==
          (after["pid"], after["start_ticks"], end_origin, end_media), "Existing Web service changed")
    print(json.dumps({"result": "BENCH_HTTPS_PREVIEW_PASS", "root": str(root),
                      "existing_web_unchanged": True, "state_source": "ISOLATED_SYNTHETIC_SDH", **report}, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
