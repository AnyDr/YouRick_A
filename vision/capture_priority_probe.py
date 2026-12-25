"""Isolated CAM01 BENCH preview → one durable RAW capture → preview; no Worker/Web."""

import argparse
import hashlib
import json
import time
from uuid import uuid4

from storage.catalogue import Catalogue
from storage.recovery import Recovery
from vision.bench_capture import BENCH_SCOPE, bench_root
from vision.capture_profiles import L09
from vision.manager import CameraManager
from vision.preview_probe import _check, _verify_jpeg
from vision.provider import CameraBinding, PREVIEW_SIZE, PreviewState, ProviderState
from vision.providers.picamera2 import PROVIDER_ID, Picamera2Provider


def _sample(provider, count):
    initial = provider.preview_snapshot()
    _check(initial.state == PreviewState.STREAMING and initial.frame is None, "fresh preview slot")
    first = last = None
    start = time.monotonic_ns()
    for sequence in range(1, count + 1):
        last = provider.poll_preview()
        _check(last.generation == initial.generation and last.sequence == sequence
               and last.resolution == PREVIEW_SIZE and provider.preview_snapshot().frame is last
               and provider.status().owns_device is True and not provider.status().capture_ready,
               "preview generation/slot/owner")
        if first is None:
            first = last
    elapsed = (time.monotonic_ns() - start) / 1e9
    _check(provider.preview_snapshot().frames_replaced == count - 1, "slot replacements")
    _verify_jpeg(first)
    if last is not first:
        _verify_jpeg(last)
    return first, last, {"generation": initial.generation, "frames": count,
                         "observed_fps": round(count / elapsed, 3), "jpeg_decoded": True}


def run(root, device_id, frames=10):
    if type(frames) is not int or not 1 <= frames <= 100:
        raise ValueError("use 1–100 preview frames per phase")
    root = bench_root(root)
    if any(root.iterdir()):
        raise ValueError("capture priority probe requires a new empty BENCH root")
    provider = Picamera2Provider(CameraBinding("CAM01", PROVIDER_ID, device_id))
    cat = Catalogue(root)
    manager = None
    output = {"root": str(root), "request_id": "preview-priority:" + str(uuid4())}
    try:
        with Recovery(cat) as recovery:
            while not recovery.done:
                recovery.step()
            _check(recovery.complete, "incomplete recovery")
        stages = []
        def progress(stage, op):
            if stage in ("FOCUSING", "ACQUIRING", "SAVING"):
                snap = provider.preview_snapshot()
                _check(snap.state == PreviewState.STOPPED and snap.frame is None
                       and provider.status().owns_device is True, "preview not paused during capture")
            stages.append(stage)
        manager = CameraManager(provider, cat, authority_check=lambda scope: scope == BENCH_SCOPE,
                                progress=progress, preview_priority=True)
        provider.initialize()
        provider.start_preview()
        _, before, output["before"] = _sample(provider, frames)
        t0 = time.monotonic_ns()
        result = manager.capture(output["request_id"], BENCH_SCOPE, L09)
        output["capture_wall_ms"] = (time.monotonic_ns() - t0) / 1e6
        output["capture"] = result
        output["stages"] = stages.copy()
        _check(result["state"] == "COMPLETED" and result.get("preview_recovery", {}).get("state") == "RESUMED"
               and cat.settled_receipt(result["receipt"]["operation_id"]) == result["receipt"],
               "capture/restore/receipt mismatch")
        first, after, output["after"] = _sample(provider, frames)
        _check(before.generation != after.generation, "stale preview generation")
        output["inter_frame_gap_ms"] = (first.published_monotonic_ns - before.published_monotonic_ns) / 1e6
        _check(output["inter_frame_gap_ms"] > 0, "invalid monotonic frame gap")
        replay = manager.capture(output["request_id"], BENCH_SCOPE, L09)
        _check(replay["replay"] and replay["receipt"] == result["receipt"]
               and provider.preview_snapshot().frame is after and stages == output["stages"],
               "replay modified preview or receipt")
        output["replay_unchanged"] = True
        _check(len(result["files"]) == 2, "DNG and sidecar required")
        extensions = set()
        for item in result["files"]:
            path = root / item["relative_path"]
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            _check(path.stat().st_size == item["expected_bytes"] and digest == item["sha256"]
                   and cat.media(item["id"])["state"] == "COMMITTED", "committed file mismatch")
            extensions.add(path.suffix)
            if path.suffix == ".json":
                metadata = json.loads(path.read_text())
                _check(metadata["configuration"]["resolution"] == list(L09.resolution)
                       and metadata["requested_profile"]["resolution"] == list(L09.resolution),
                       "native still geometry mismatch")
                output["capture_metadata"] = metadata
        _check(extensions == {".dng", ".json"}, "unexpected media types")
        output["files_verified"] = True
        output["result"] = "BENCH_CAPTURE_PRIORITY_PASS"
    except Exception as exc:
        output.update(result="BENCH_CAPTURE_PRIORITY_FAILED", error=getattr(exc, "code", type(exc).__name__),
                      detail=str(exc)[:512], manager_state=manager.state if manager else None)
        if manager and manager.state == "PENDING_STORAGE":
            output["warning"] = "Retained original in owner RAM only until exit; reconcile durable stages, do not recapture."
    finally:
        try:
            provider.release()
            output["owner_released"] = (provider.status().state == ProviderState.UNAVAILABLE
                                        and provider.status().owns_device is False
                                        and provider.preview_snapshot().state == PreviewState.STOPPED
                                        and provider.preview_snapshot().frame is None)
            _check(output["owner_released"], "provider release not confirmed")
        except Exception as exc:
            output.update(result="BENCH_CAPTURE_PRIORITY_FAILED", release_error=str(exc)[:512])
        try:
            output["storage"] = cat.diagnostics()
            output["clean_shutdown"] = cat.clean_shutdown()
            _check(output["clean_shutdown"] and output["storage"]["capacity"]["reserved_bytes"] == 0
                   and output["storage"]["unsettled_commits"] == output["storage"]["pending_media"] == 0,
                   "storage shutdown incomplete")
        except Exception as exc:
            output.update(result="BENCH_CAPTURE_PRIORITY_FAILED", shutdown_error=str(exc)[:512])
            cat.close()
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True)
    parser.add_argument("--device-id", required=True)
    parser.add_argument("--frames", type=int, default=10)
    args = parser.parse_args()
    try:
        output = run(args.root, args.device_id, args.frames)
    except Exception as exc:
        output = {"result": "BENCH_CAPTURE_PRIORITY_FAILED", "detail": str(exc)[:512]}
    print(json.dumps(output, indent=2, allow_nan=False), flush=True)
    return 0 if output["result"] == "BENCH_CAPTURE_PRIORITY_PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
