"""Pi isolated A.3.1 acceptance; existing local Worker, explicit BENCH capture opt-in."""

import argparse
import io
import json
from pathlib import Path
import time
from uuid import uuid4

import ycl_transport_v1_pb2 as ycl
import vision_worker_v1_pb2 as wire
from PIL import Image

from vision.capture_profiles import L09
from vision.preview_protocol import PreviewClient
from vision.worker_protocol import VisionClient

SCOPE = "LOCAL_A31_BENCH"


def check(ok, detail):
    if not ok:
        raise RuntimeError(detail)


def wait(get, predicate, timeout=8):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = get()
        if predicate(value):
            return value
        time.sleep(.015)
    raise RuntimeError("observation timeout")


def run(root, capture):
    control = VisionClient(root / "worker.sock")
    video = PreviewClient(root / "preview.sock")
    try:
        initial = wait(control.status, lambda r: r.header.result == ycl.OK and r.status.state in (wire.READY, wire.ERROR))
        check(initial.status.state == wire.READY, initial.status.error_code)
        generation = initial.header.worker_generation

        def latest(known=None):
            r = video.latest(expected_generation=generation, known=known)
            check(r.header.result == ycl.OK, "preview exchange refused")
            return r.observation

        def sample(count, known=None):
            start = time.monotonic()
            first = last = None
            for _ in range(count):
                frame = wait(lambda: latest(known), lambda o: o.availability == wire.PREVIEW_FRAME)
                if first is None:
                    first = frame
                check(frame.generation == first.generation, "unexpected generation change")
                known = frame.generation, frame.sequence
                last = frame
            elapsed = time.monotonic() - start
            for frame in (first, last):
                with Image.open(io.BytesIO(frame.jpeg)) as image:
                    check(image.format == "JPEG" and image.size == (640, 360), "JPEG decode/geometry")
                    image.load()
            return known, {"frames": count, "generation": last.generation,
                           "observed_fps": round(count / elapsed, 3), "last_sequence": last.sequence}

        cursor, before = sample(10)
        time.sleep(.4)  # intentionally slow consumer; no push backlog
        fresh = wait(lambda: latest(cursor), lambda o: o.availability == wire.PREVIEW_FRAME)
        check(fresh.sequence > cursor[1] + 1 and fresh.generation == cursor[0], "no fresh frame after slow reader")
        check(control.status(expected_generation=generation).header.result == ycl.OK, "control unavailable")
        check(video.latest(expected_generation=str(uuid4())).header.result == ycl.STALE_GENERATION,
              "wrong generation accepted")
        result = {"worker_generation": generation, "before": before,
                  "slow_reader_sequence_advance": fresh.sequence - cursor[1], "generation_fence": True}
        if capture:
            rid = str(uuid4())
            command = wire.CaptureStart(request_id=rid, camera_id="CAM01", preset_id=L09.preset_id,
                                        preset_revision=L09.revision, authority_scope=SCOPE)
            def exchange(payload):
                r = control.capture(payload, expected_generation=generation)
                check(r.header.result == ycl.OK, "control exchange refused")
                return r.capture_status
            def query():
                observation = exchange(wire.CaptureStatusRequest(request_id=rid))
                check(observation.state not in (wire.CAPTURE_CANCELLED, wire.CAPTURE_REJECTED,
                        wire.CAPTURE_FAILED_UNSTARTED, wire.CAPTURE_UNCERTAIN, wire.CAPTURE_PENDING_STORAGE,
                        wire.CAPTURE_CONFLICT), f"capture did not complete: {observation}")
                return observation
            def decide(observation):
                c = observation.challenge
                return exchange(wire.CaptureDecision(request_id=rid, authority_scope=SCOPE,
                                challenge_id=c.challenge_id, checkpoint=c.checkpoint, decision=wire.PERMIT,
                                permit_deadline_monotonic_ns=min(time.monotonic_ns() + 200_000_000,
                                                                 c.deadline_monotonic_ns)))
            check(exchange(command).state == wire.CAPTURE_ACCEPTED, "capture not admitted")
            a = wait(query, lambda s: s.state == wire.CAPTURE_WAITING_AUTHORITY and s.challenge.checkpoint == wire.ADMISSION)
            decide(a)
            e = wait(query, lambda s: s.state == wire.CAPTURE_WAITING_AUTHORITY and
                     s.challenge.checkpoint == wire.BEFORE_EXPOSURE, timeout=15)
            paused = latest()
            check(paused.availability == wire.PREVIEW_PAUSED and not paused.jpeg, "preview still active during exposure fence")
            decide(e)
            completed = wait(query, lambda s: s.state == wire.CAPTURE_COMPLETED, timeout=15)
            check(completed.HasField("receipt"), "no durable receipt")
            _, after = sample(10)
            check(after["generation"] != before["generation"], "preview generation reused")
            check(exchange(command).receipt == completed.receipt, "replay receipt changed")
            result.update(after=after, paused_before_exposure=True, replay_unchanged=True,
                          operation_id=completed.operation_id, frame_id=completed.receipt.frame_id,
                          original_media_id=completed.receipt.original_media_id,
                          metadata_media_id=completed.receipt.metadata_media_id)
        else:
            check(initial.status.capture_activity == wire.CAPTURE_ACTIVITY_DISABLED, "capture must be disabled")
        result["result"] = "BENCH_WORKER_PREVIEW_PASS"
        return result
    finally:
        video.close()
        control.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--bench-capture", action="store_true", help="explicitly exercise one isolated authorized BENCH capture")
    args = parser.parse_args()
    print(json.dumps(run(args.root, args.bench_capture), indent=2), flush=True)


if __name__ == "__main__":
    main()
