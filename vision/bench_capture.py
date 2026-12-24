"""Isolated system-Python CAM01 single capture; not an operational command API."""

import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
import stat
import time

from storage.catalogue import Catalogue
from storage.recovery import Recovery
from vision.manager import CameraManager
from vision.provider import CameraBinding, CaptureProfile
from vision.providers.picamera2 import PROVIDER_ID, Picamera2Provider

# Provisional L09 bench reference only. Lighting remains manually controlled.
L09 = CaptureProfile("L09_BENCH", 1, (4608, 2592), 50000,
                     1.1228070259094238, (2.30, 1.35))
BENCH_SCOPE = "LOCAL_CAM01_BENCH"


def bench_root(value):
    path = Path(value).expanduser().absolute()
    info = path.lstat()
    if (path.resolve(strict=True) != path or path.parent != Path.home().resolve()
            or not path.name.startswith("yorik-cam01-") or not stat.S_ISDIR(info.st_mode)
            or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700):
        raise ValueError("use a dedicated private ~/yorik-cam01-* directory (mktemp -d)")
    # A dedicated prefix is not permission to initialize unrelated files.
    if not (path / "catalogue.sqlite3").exists() and any(path.iterdir()):
        raise ValueError("new bench root must be empty")
    return path


def run(root, device_id, request_id):
    root = bench_root(root)
    provider = Picamera2Provider(CameraBinding("CAM01", PROVIDER_ID, device_id))
    result = {"root": str(root), "request_id": request_id}
    catalogue = Catalogue(root)
    manager = None
    try:
        start = time.perf_counter_ns()
        with Recovery(catalogue) as recovery:
            while not recovery.done:
                recovery.step()
            if not recovery.complete:
                raise RuntimeError("storage recovery incomplete")
            result["startup_recovery"] = {"mode": recovery.mode, "counts": dict(recovery.counts),
                                          "ms": (time.perf_counter_ns() - start) / 1e6}
        manager = CameraManager(provider, catalogue, authority_check=lambda scope: scope == BENCH_SCOPE)
        start = time.perf_counter_ns()
        capture = manager.capture(request_id, BENCH_SCOPE, L09)
        result["capture"] = capture
        result["wall_through_ack_ms"] = (time.perf_counter_ns() - start) / 1e6
        if capture["state"] == "COMPLETED":
            for item in capture["files"]:
                if item["relative_path"].endswith(".json"):
                    result["capture_metadata"] = json.loads(
                        catalogue.metadata(item["id"])[0]["payload"])
                    break
        result["result"] = ("DURABLE_CAPTURE" if capture["state"] == "COMPLETED"
                            else "RECONCILIATION_REQUIRED")
    except Exception as exc:
        result.update(result="CAPTURE_FAILED", error=getattr(exc, "code", type(exc).__name__),
                      detail=str(exc)[:512], manager_state=manager.state if manager else None)
        if manager and manager.state == "PENDING_STORAGE":
            result["warning"] = ("Original retained in live manager memory only until process exit; "
                                 "durable files/stages retained. Do not retry with a new request ID.")
    finally:
        try:
            result["provider_before_release"] = asdict(provider.status())
            provider.release()
            result["provider_after_release"] = asdict(provider.status())
        except Exception as exc:
            result.update(result="RELEASE_FAILED", release_error=str(exc)[:512])
        try:
            result["storage"] = catalogue.diagnostics()
            result["clean_shutdown"] = catalogue.clean_shutdown()
        except Exception as exc:
            result.update(result="STORAGE_SHUTDOWN_FAILED", shutdown_error=str(exc)[:512])
            catalogue.close()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True)
    parser.add_argument("--device-id", required=True)
    parser.add_argument("--request-id", required=True)
    args = parser.parse_args()
    try:
        result = run(args.root, args.device_id, args.request_id)
    except Exception as exc:
        result = {"result": "BENCH_FAILED", "detail": str(exc)[:512]}
    print(json.dumps(result, indent=2, allow_nan=False), flush=True)
    return 0 if result["result"] == "DURABLE_CAPTURE" else 1


if __name__ == "__main__":
    raise SystemExit(main())
