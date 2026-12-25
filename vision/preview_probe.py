"""Explicit, isolated CAM01 BENCH preview; no Worker, network or media storage."""

import argparse
import io
import json
import time

from vision.provider import (CameraBinding, PREVIEW_FPS, PREVIEW_MAX_BYTES, PREVIEW_SIZE,
                             ProviderState, PreviewState)
from vision.providers.picamera2 import PROVIDER_ID, Picamera2Provider


def _check(condition, detail):
    if not condition:
        raise RuntimeError(detail)


def _verify_jpeg(frame):
    # Independent decoder only in the probe, outside the measured acquisition.
    from PIL import Image
    with Image.open(io.BytesIO(frame.jpeg)) as image:
        _check(image.format == "JPEG" and image.size == PREVIEW_SIZE, "JPEG geometry/format")
        image.load()


def probe(device_id, frames, cycles=2, *, provider_factory=Picamera2Provider):
    if type(frames) is not int or not 1 <= frames <= 300 or cycles not in (1, 2):
        raise ValueError("invalid bounded probe length")
    provider = provider_factory(CameraBinding("CAM01", PROVIDER_ID, device_id))
    results = []
    previous_generation = None
    try:
        provider.initialize()
        for cycle in range(1, cycles + 1):
            t0 = time.monotonic_ns()
            provider.start_preview()
            start_ms = (time.monotonic_ns() - t0) / 1e6
            initial = provider.preview_snapshot()
            _check(initial.state == PreviewState.STREAMING and initial.frame is None
                   and initial.generation != previous_generation, "preview generation/empty slot")
            previous_generation = initial.generation
            first = last = None
            max_bytes = max_poll_ms = observed = 0
            previous_sensor = None
            interval_start = time.monotonic_ns()
            for sequence in range(1, frames + 1):
                poll_start = time.monotonic_ns()
                last = provider.poll_preview()
                max_poll_ms = max(max_poll_ms, (time.monotonic_ns() - poll_start) / 1e6)
                snapshot = provider.preview_snapshot()
                _check(snapshot.frame is last and last.sequence == sequence
                       and last.generation == initial.generation
                       and 0 < len(last.jpeg) <= PREVIEW_MAX_BYTES
                       and last.resolution == PREVIEW_SIZE
                       and last.published_monotonic_ns >= last.acquired_monotonic_ns,
                       "current-frame slot/identity/bytes/timestamps")
                _check(provider.status().owns_device is True and not provider.status().capture_ready,
                       "preview must not grant still capture readiness")
                if last.sensor_timestamp_ns is not None:
                    _check(previous_sensor is None or last.sensor_timestamp_ns > previous_sensor,
                           "non-increasing sensor timestamps")
                    previous_sensor = last.sensor_timestamp_ns
                    observed += 1
                if first is None:
                    first = last
                max_bytes = max(max_bytes, len(last.jpeg))
            elapsed_s = (time.monotonic_ns() - interval_start) / 1e9
            _check(snapshot.frames_published == frames and snapshot.frames_replaced == frames - 1,
                   "single-slot accounting")
            t0 = time.monotonic_ns()
            provider.stop_preview()
            stop_ms = (time.monotonic_ns() - t0) / 1e6
            cleared = provider.preview_snapshot()
            _check(cleared.state == PreviewState.STOPPED and cleared.frame is None
                   and cleared.generation is None and provider.status().owns_device is True,
                   "stop must clear slot and retain owner")
            _verify_jpeg(first)
            if last is not first:
                _verify_jpeg(last)
            results.append({"cycle": cycle, "generation": initial.generation,
                            "frames": frames, "frames_replaced": frames - 1,
                            "sensor_timestamps_observed": observed,
                            "elapsed_s": round(elapsed_s, 3), "observed_fps": round(frames / elapsed_s, 3),
                            "max_poll_ms": round(max_poll_ms, 3), "max_jpeg_bytes": max_bytes,
                            "start_ms": round(start_ms, 3), "stop_ms": round(stop_ms, 3),
                            "first_last_jpeg_decoded": True, "slot_cleared": True})
    finally:
        provider.release()
    _check(provider.status().state == ProviderState.UNAVAILABLE and provider.status().owns_device is False
           and provider.preview_snapshot().state == PreviewState.STOPPED
           and provider.preview_snapshot().frame is None, "owner not released")
    return {"result": "BENCH_PREVIEW_PASS", "resolution": PREVIEW_SIZE, "requested_fps": PREVIEW_FPS,
            "cycles": results, "owner_released": True, "capture_tested": False, "storage_used": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device-id", required=True)
    parser.add_argument("--frames", type=int, default=100)
    parser.add_argument("--cycles", type=int, choices=(1, 2), default=2)
    args = parser.parse_args()
    try:
        output = probe(args.device_id, args.frames, args.cycles)
    except Exception as exc:
        output = {"result": "BENCH_PREVIEW_FAILED", "detail": str(exc)[:512]}
    print(json.dumps(output, indent=2, allow_nan=False), flush=True)
    return 0 if output["result"] == "BENCH_PREVIEW_PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
