"""Explicit, isolated CAM01 owner probe. No streaming, autofocus or capture."""

import argparse
from dataclasses import asdict
import json
import time

from vision.provider import CameraBinding, ProviderError, ProviderState
from vision.providers.picamera2 import PROVIDER_ID, Picamera2Provider


def _print(value):
    print(json.dumps(value, indent=2, allow_nan=False), flush=True)


def probe(device_id, cycles, *, provider_factory=Picamera2Provider):
    if type(cycles) is not int or cycles not in (1, 2):
        raise ValueError("probe permits one or two cycles")
    provider = provider_factory(CameraBinding("CAM01", PROVIDER_ID, device_id))
    results = []
    first_caps = None
    for number in range(1, cycles + 1):
        try:
            start = time.perf_counter_ns()
            caps = provider.initialize()
            init_ms = (time.perf_counter_ns() - start) / 1e6
            try:
                ready = provider.status()
            finally:
                start = time.perf_counter_ns()
                provider.release()
                release_ms = (time.perf_counter_ns() - start) / 1e6
            released = provider.status()
            if (ready.state != ProviderState.READY or ready.owns_device is not True
                    or ready.capture_ready or released.state != ProviderState.UNAVAILABLE
                    or released.owns_device is not False):
                raise ProviderError("LIFECYCLE_MISMATCH", "unexpected owner state")
        except ProviderError as exc:
            return {"result": "PROBE_FAILED", "error": exc.code, "detail": exc.detail,
                    "status": asdict(provider.status()), "cycles": results,
                    "capabilities": asdict(first_caps) if first_caps is not None else None}
        cycle = {"cycle": number, "initialize_ms": round(init_ms, 3),
                 "release_ms": round(release_ms, 3), "ready": asdict(ready),
                 "released": asdict(released)}
        if first_caps is None:
            first_caps = caps
        else:
            cycle["capabilities_equal_to_first"] = caps == first_caps
            if caps != first_caps:
                cycle["capabilities"] = asdict(caps)
        results.append(cycle)
    return {"result": "OWNER_PROBE_PASS", "cycles": results,
            "capabilities": asdict(first_caps),
            "capture_tested": False, "stream_started": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cli = parser.add_subparsers(dest="action", required=True)
    cli.add_parser("list", help="enumerate native physical device IDs without acquisition")
    owner = cli.add_parser("owner", help="open, inspect and release only the explicitly bound CAM01")
    owner.add_argument("--device-id", required=True)
    owner.add_argument("--cycles", type=int, choices=(1, 2), default=2)
    args = parser.parse_args()
    if args.action == "list":
        try:
            output = {"result": "DISCOVERY_OK", "devices": [asdict(device) for device in
                                                            Picamera2Provider.discover()]}
        except ProviderError as exc:
            output = {"result": "DISCOVERY_FAILED", "error": exc.code, "detail": exc.detail}
    else:
        try:
            output = probe(args.device_id, args.cycles)
        except ValueError as exc:
            output = {"result": "PROBE_FAILED", "error": "INVALID_BINDING", "detail": str(exc)}
    _print(output)
    return 0 if output["result"] in ("DISCOVERY_OK", "OWNER_PROBE_PASS") else 1


if __name__ == "__main__":
    raise SystemExit(main())
