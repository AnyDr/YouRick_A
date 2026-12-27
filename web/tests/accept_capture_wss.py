"""D.3.4 legacy direct BENCH capture helpers retained for isolated contract tests.

The on-device CLI is retired pending the SCH-authorized R04 path.
"""
import asyncio
import json
import os
from pathlib import Path
import ssl
import subprocess
import time

from websockets.asyncio.client import connect

from accept_media_https import Client, MEDIA, SESSION, check, denied, original, service_sample, validate_origin, verify_metadata
from accept_storage_read import index_snapshot, verify
from app.protocol import CONTROL_SERVER_TYPES, STATE_SERVER_TYPES, decode_message, encode_message
from storage.reader import MediaReader
from vision.capture_authority import uuid4_id

STATUS = "/api/v1/development/capture/"
EMPTY = {"operations": 0, "frames": 0, "media": 0, "reservations": 0, "unsettled_commits": 0}
ONE = {**EMPTY, "operations": 1, "frames": 1, "media": 2}


def private_root(root):
    root = Path(root).expanduser().absolute()
    check(root.resolve(strict=True) == root and root.parent == Path.home().resolve()
          and root.name.startswith("yorik-vision-") and root.is_dir()
          and root.stat().st_uid == os.getuid() and root.stat().st_mode & 0o777 == 0o700,
          "Not a canonical private isolated Worker root")
    return root


def worker_status(root):
    # Read-only independent observation of the existing Worker before/after,
    # never start capture or send a checkpoint decision through this client.
    import vision_worker_v1_pb2 as wire
    import ycl_transport_v1_pb2 as ycl
    from vision.worker_protocol import VisionClient
    client = VisionClient(root / "worker.sock")
    try:
        reply = client.status(1000)
        s = reply.status
        check(reply.header.result == ycl.OK and s.camera_id == "CAM01"
              and s.provider_id == "picamera2"
              and s.state == wire.READY and s.storage_state == wire.STORAGE_READY
              and s.capture_activity == wire.CAPTURE_ACTIVITY_IDLE, "Worker not READY/IDLE")
        return {"generation": reply.header.worker_generation, "camera_id": s.camera_id,
                "provider_id": s.provider_id, "camera_state": wire.CameraState.Name(s.camera_state),
                "owns_device": s.owns_device if s.HasField("owns_device") else None,
                "capture_ready": s.capture_ready if s.HasField("capture_ready") else None,
                "activity": "IDLE", "recovery_mode": s.recovery_mode}
    finally:
        client.close()


def process_sample(pid):
    proc = Path("/proc") / str(pid)
    stat = (proc / "stat").read_text().rsplit(")", 1)[1].split()
    info = {}
    for line in (proc / "status").read_text().splitlines():
        key, _, val = line.partition(":")
        if key in ("VmRSS", "VmHWM", "Threads"):
            info[key] = int(val.split()[0])
    return {"pid": pid, "start_ticks": int(stat[19]), "cpu_ticks": int(stat[11]) + int(stat[12]),
            "memory_kib": info["VmRSS"], "peak_rss_kib": info["VmHWM"], "threads": info["Threads"]}


def check_web_socket(pid, root):
    expected = b"YORIK_VISION_SOCKET=" + os.fsencode(root / "worker.sock")
    check(expected in (Path("/proc") / str(pid) / "environ").read_bytes().split(b"\0"),
          "Existing Web service not configured for this exact Worker socket")


def resources():
    result = {}
    for name in ("measure_temp", "get_throttled"):
        try:
            result[name] = subprocess.check_output(["vcgencmd", name], text=True, timeout=2).strip()
        except (OSError, subprocess.SubprocessError):
            result[name] = None
    return result


class Wire:
    def __init__(self, socket, allowed):
        self.socket, self.allowed = socket, allowed
        self.stream, self.seq = None, 0
        self.lock = asyncio.Lock()

    async def receive(self):
        message = decode_message(await asyncio.wait_for(self.socket.recv(), 4), allowed_types=self.allowed)
        check(message["seq"] == self.seq + 1, "Invalid stream sequence")
        if self.stream is None:
            self.stream = message["stream_id"]
        check(message["stream_id"] == self.stream, "Stream changed")
        self.seq += 1
        return message

    async def hello(self, kind):
        check((await self.receive())["type"] == kind, "Unexpected hello")

    async def send(self, kind, payload):
        await asyncio.wait_for(self.socket.send(encode_message(kind, payload, stream_id=self.stream)), 2)

    async def exchange(self, kind, payload, expected):
        async with self.lock:
            await self.send(kind, payload)
            end = time.monotonic()+4
            while time.monotonic()<end:
                result = await asyncio.wait_for(self.receive(), max(.01,end-time.monotonic()))
                if result["type"] in ("control.update","control.liveness"):
                    continue
                check(result["type"] == expected, "Unexpected response type")
                return result["payload"]
            raise AssertionError("Response deadline")

    async def control_update(self, predicate, timeout=4):
        async with self.lock:
            end = time.monotonic()+timeout
            while time.monotonic()<end:
                m = await asyncio.wait_for(self.receive(), max(.01,end-time.monotonic()))
                if m["type"] == "control.update" and predicate(m["payload"]):
                    return m["payload"]
                check(m["type"] in ("control.update","control.liveness"), "Unexpected Control push")
            raise AssertionError("Control push deadline")


async def state_sync(state, *, include_test=True, include_program=False, periodic_ms=60000,
                     registry_groups=None, on_message=None):
    snapshots = []
    await state.hello("state.hello")
    groups = (("computing",periodic_ms),("identity",None),("safety",None),("storage",periodic_ms),("storage_capacity",None),("network",None),("network_profile",None))
    if include_program:
        groups += (("program", None),)
    if include_test:
        groups = (("test", None),) + groups
    # Measurement mode follows the actual authorized registry and checks the
    # effective ACK. Legacy callers keep their original group/rate contract.
    specs = None if registry_groups is None else {g["id"]: g for g in registry_groups}
    if specs is not None:
        groups = tuple((g["id"], g["interval_ms"]) for g in registry_groups)
    subscribed = set()
    for group, interval in groups:
        await state.send("state.subscribe", {"group": group, "interval_ms": interval})
        ack = sample = False
        while not (ack and sample):
            msg = await state.receive()
            kind, p = msg["type"], msg["payload"]
            if kind == "state.subscription":
                check(p["group"] == group, "Subscription group mismatch")
                if specs is not None:
                    check(p["active"] is True and p["mode"] == specs[group]["mode"]
                          and p["interval_ms"] == interval, "Effective subscription policy mismatch")
                ack = True
            elif kind == "state.snapshot":
                check(p["group"] == group, "Unexpected snapshot group")
                sample = True
                snapshots.append(p)
                if on_message is not None:
                    on_message(msg)
            else:
                # Preserve the server's admission/error diagnostic; do not
                # skip an error or accept an unauthorized subscription.
                error = p.get("error")
                code = error.get("code") if kind == "state.error" and isinstance(error,dict) else None
                check(kind == "state.heartbeat" or (kind in ("state.delta","state.event") and p.get("group") in subscribed),
                      f"State synchronization failed: requested={group}, type={kind}, "
                      f"received_group={p.get('group')}, error={code}")
                if on_message is not None:
                    on_message(msg)
        subscribed.add(group)

    return snapshots


async def drain(state, on_message=None):
    while True:
        message = await state.receive()
        check(message["type"] in ("state.heartbeat", "state.snapshot", "state.delta", "state.event"),
              "State connection degraded")
        if message["type"] == "state.event":
            check(message["payload"].get("event") == "SOURCE_FRESHNESS", "Unknown State event")
        if on_message is not None:
            on_message(message)


async def heartbeat(control, lease):
    seq = 0
    while True:
        seq += 1
        reply = await control.exchange("control.heartbeat", {**lease, "sequence": seq}, "control.snapshot")
        check(reply["accepted"] and reply["owned"] and not reply["link_warning"]
              and not reply["protection_active"] and all(reply[key] == value for key, value in lease.items()),
              "Control Lease lost")
        await asyncio.sleep(.2)


async def capture(control, client, lease, rid, root):
    command = {"command_id": "camera.capture", "request_id": rid, **lease, "camera_id": "CAM01",
               "preset_id": "L09_BENCH", "preset_revision": 1}
    start = time.monotonic_ns()
    received = await control.exchange("control.request", command, "control.receipt")
    admitted = time.monotonic_ns()
    check(received["state"] == "RECEIVED" and received["request_id"] == rid, "Capture not admitted")
    history = []
    deadline = time.monotonic() + 65
    while time.monotonic() < deadline:
        status = await asyncio.to_thread(client.json, STATUS + rid)
        check(status["request_id"] == rid and status["namespace"] == "BENCH", "Wrong capture status")
        state = status["state"]
        if not history or history[-1]["state"] != state:
            history.append({"state": state, "elapsed_ms": (time.monotonic_ns()-start)/1e6})
        if state == "COMPLETED":
            break
        check(state in ("RECEIVED", "ACCEPTED", "WAITING_AUTHORITY", "PREPARING", "FOCUSING",
                        "ACQUIRING", "SAVING"), f"Capture not completed: {state}")
        await asyncio.sleep(.10)
    else:
        raise TimeoutError("Capture result unresolved; do not retry")
    done = time.monotonic_ns()
    # Only now is exact replay permitted; never a new request ID.
    replay = await control.exchange("control.request", command, "control.receipt")
    check(replay == status, "Exact replay did not return same settled receipt")
    reader = MediaReader(root / "storage")
    ids = (status["receipt"]["original_media_id"], status["receipt"]["metadata_media_id"])
    before = await asyncio.to_thread(index_snapshot, root / "storage", ids)
    check(before[0][1] == "ACTIVE" and before[3] == ONE, "Unexpected capture count or unsettled data")
    records, hashes, sidecar = await asyncio.to_thread(verify_pair, reader, status)
    transfers = []
    for record in records:
        path = MEDIA + record.media_id
        await asyncio.to_thread(verify_metadata, client, path + "/metadata", record)
        transfers.append(await asyncio.to_thread(original, path + "/original", client,
                                                  record.expected_bytes, record.expected_sha256))
    after = await asyncio.to_thread(index_snapshot, root / "storage", ids)
    check(before == after, "Catalogue changed during receipt/HTTPS verification")
    return {"receipt": status, "history": history, "admission_ms": (admitted-start)/1e6,
            "wall_through_observed_completion_ms": (done-start)/1e6, "replay_same_receipt": True,
            "catalogue_counts": after[3], "local_files": hashes, "https_files": transfers,
            "capture_metadata": sidecar}


def verify_pair(reader, status):
    receipt = status["receipt"]
    ids = receipt["original_media_id"], receipt["metadata_media_id"]
    a, b = (reader.get_media(i) for i in ids)
    first, h1, _ = verify(reader, ids[0], a.expected_sha256)
    second, h2, data = verify(reader, ids[1], b.expected_sha256, json_sidecar=True)
    context = json.loads(data)
    check(first == a and second == b and a.frame_id == b.frame_id == receipt["frame_id"]
          and a.operation_id == b.operation_id == status["operation_id"]
          and a.camera_id == b.camera_id == "CAM01" and a.capture_context == b.capture_context == context
          and a.metadata == b.metadata == context and context["request_id"] == status["request_id"]
          and context["namespace"] == "BENCH" and context["mission_id"] is None
          and context["original_media_id"] == ids[0] and context["metadata_media_id"] == ids[1]
          and context["original"]["sha256"] == a.expected_sha256
          and context["original"]["bytes"] == a.expected_bytes
          and a.sealed_metadata_revision == receipt["original_metadata_revision"]
          and b.sealed_metadata_revision == receipt["sidecar_metadata_revision"]
          and str(a.committed_ns) == str(b.committed_ns) == receipt["committed_realtime_ns"],
          "Capture receipt/metadata mismatch")
    check(context["configuration"]["resolution"] == [4608, 2592]
          and context["requested_profile"]["preset_id"] == "L09_BENCH"
          and context["requested_profile"]["revision"] == 1
          and context["actual"]["af_focused"] is True, "Unexpected L09 capture configuration or focus")
    return (a, b), (h1, h2), context


async def run(origin, ca, root, rid, pin):
    context = ssl.create_default_context(cafile=str(ca))
    anonymous, client, observer = (Client(origin, context) for _ in range(3))
    check(anonymous.json("/api/v1/info")["payload"]["backend_version"] == "0.1.17-dev", "Wrong deployed Backend")
    denied(anonymous, STATUS + rid, 401, "AUTH_REQUIRED")
    try:
        check(observer.json(SESSION + "/observe", post={}).get("role") == "OBSERVER", "Observer login failed")
        denied(observer, STATUS + rid, 403, "FORBIDDEN")
        observer.logout()
        check(client.json(SESSION + "/login", post={"pin": pin}).get("role") == "INSPECTOR", "Inspector login failed")
        kwargs = dict(ssl=context, origin=origin, additional_headers={"Cookie": client.cookie()},
                      proxy=None, open_timeout=5, close_timeout=2, max_size=512*1024, compression=None)
        async with connect("wss://" + origin.removeprefix("https://") + "/ws/v1/state", **kwargs) as ss:
            state = Wire(ss, STATE_SERVER_TYPES)
            await state_sync(state, registry_groups=client.json("/api/v1/registry")["payload"]["groups"])
            async with connect("wss://" + origin.removeprefix("https://") + "/ws/v1/control", **kwargs) as cs:
                control = Wire(cs, CONTROL_SERVER_TYPES)
                await control.hello("control.hello")
                held = await control.exchange("control.bind", {"state_stream": state.stream}, "control.snapshot")
                check(held["owned"] and held["owner_role"] == "INSPECTOR" and not held["protection_active"]
                      and not held["link_warning"], "Exclusive Inspector lease not available")
                lease = {key: held[key] for key in ("generation", "lease_id")}
                pulse = asyncio.create_task(heartbeat(control, lease))
                state_task = asyncio.create_task(drain(state))
                result = asyncio.create_task(capture(control, client, lease, rid, root))
                try:
                    done, _ = await asyncio.wait((pulse, state_task, result), return_when=asyncio.FIRST_COMPLETED)
                    for task in (pulse, state_task):
                        if task in done:
                            task.result()
                            raise RuntimeError("Authority transport ended")
                    report = result.result()
                finally:
                    for task in (pulse, state_task, result):
                        if not task.done():
                            task.cancel()
                    await asyncio.gather(pulse, state_task, result, return_exceptions=True)
        client.logout()
        denied(anonymous, STATUS + rid, 401, "AUTH_REQUIRED")
        return report
    finally:
        try:
            client.logout()
        finally:
            observer.logout()


def main():
    raise SystemExit("RETIRED: direct Web BENCH capture path removed; use approved R04 acceptance after SCH/Storage integration.")


if __name__ == "__main__":
    main()
