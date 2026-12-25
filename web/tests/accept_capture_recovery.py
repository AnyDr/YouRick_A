"""D.4: recover the settled D.3.4 receipt through HTTPS, without capture.
Only session login/logout mutate Web session state; all media/status requests
are GET. Run on the isolated Pi with the existing catalogue and a new Worker.
"""
import argparse
import getpass
import json
import os
from pathlib import Path
import ssl
import sys
import time

from accept_capture_wss import (ONE, STATUS, check_web_socket, private_root,
                                process_sample, verify_pair, worker_status)
from accept_media_https import (Client, JSON_LIMIT, MEDIA, SESSION, check, denied,
                                original, service_sample, validate_origin, verify_metadata)
from accept_storage_read import index_snapshot
from storage.reader import MediaReader

REQUEST = "32290ddd-f2a1-452b-8e54-1fd4027c09fa"


def identity(sample):
    return sample["pid"], sample["start_ticks"]


def stable_hashes(files):
    return [{k: v for k, v in item.items() if k != "elapsed_through_hash_ms"} for item in files]


def historical_status(client, expected):
    start = time.monotonic()
    history = []
    while time.monotonic() - start < 5:
        with client.open(STATUS + expected["request_id"]) as response:
            check(response.code in (200, 409), f"Historical lookup HTTP {response.code}")
            data = response.read(JSON_LIMIT + 1)
            check(len(data) <= JSON_LIMIT
                  and response.headers.get_content_type() == "application/json"
                  and response.headers.get("Cache-Control") == "no-store", "Invalid historical response")
            result = json.loads(data)
            check(result.get("request_id") == expected["request_id"]
                  and result.get("namespace") == "BENCH", "Historical lookup identity differs")
            history.append({"state": result.get("state"), "elapsed_ms": (time.monotonic()-start)*1000})
            if response.code == 200:
                check(result == expected, "Recovered receipt differs")
                return result, history
            check(result.get("state") == "BUSY" and result.get("error_code") in
                  ("LOOKUP_PENDING", "LOOKUP_BUSY"), "Unexpected historical lookup result")
        time.sleep(0.1)
    raise AssertionError("Historical lookup did not settle; never resubmit capture")


def idle_worker(root, reference):
    status = worker_status(root)
    check(status["generation"] != reference["worker_status_after"]["generation"]
          and status["camera_state"] == "CAMERA_UNAVAILABLE"
          and status["owns_device"] is False and status["capture_ready"] is False
          and status["recovery_mode"] == "SKIPPED_CLEAN", "Expected fresh clean, unowned Worker")
    return status


def accept(root, pid, ca, reference, pin):
    expected = reference["receipt"]
    ids = tuple(expected["receipt"][k] for k in ("original_media_id", "metadata_media_id"))
    before, origin, data = service_sample()
    validate_origin(origin)
    check(data == str(root/"storage") and identity(before) != identity(reference["web_after"]),
          "Expected new Web process on exact storage root")
    check_web_socket(before["pid"], root)
    cmdline = (Path("/proc")/str(pid)/"cmdline").read_bytes().split(b"\0")
    check(b"vision.worker" in cmdline and b"--bench-capture" in cmdline
          and os.fsencode(root) in cmdline, "Wrong Worker process")
    worker_before = process_sample(pid)
    check(identity(worker_before) != identity(reference["worker_after"]), "Expected new Worker process")
    status_before = idle_worker(root, reference)
    snapshot = index_snapshot(root/"storage", ids)
    check(snapshot[0][1] == "ACTIVE" and snapshot[3] == ONE, "Expected settled active catalogue")
    reader = MediaReader(root/"storage")
    records, hashes, sidecar = verify_pair(reader, expected)
    check(stable_hashes(hashes) == stable_hashes(reference["local_files"])
          and sidecar == reference["capture_metadata"], "Reference media differs")
    context = ssl.create_default_context(cafile=str(ca))
    anonymous, observer, inspector = (Client(origin, context) for _ in range(3))
    check(anonymous.json("/api/v1/info")["payload"]["backend_version"] == "0.1.17-dev", "Wrong Backend")
    denied(anonymous, STATUS + REQUEST, 401, "AUTH_REQUIRED")
    try:
        check(observer.json(SESSION+"/observe", post={}).get("role") == "OBSERVER", "Observer login failed")
        denied(observer, STATUS+REQUEST, 403, "FORBIDDEN")
        denied(observer, MEDIA+ids[0]+"/metadata", 403, "FORBIDDEN")
        observer.logout()
        check(inspector.json(SESSION+"/login", post={"pin": pin}).get("role") == "INSPECTOR", "Inspector login failed")
        receipt, history = historical_status(inspector, expected)
        transfers = []
        for record, media_id in zip(records, ids):
            path = MEDIA + media_id
            verify_metadata(inspector, path+"/metadata", record)
            transfers.append(original(path+"/original", inspector, record.expected_bytes, record.expected_sha256))
        inspector.logout()
    finally:
        try:
            inspector.logout()
        finally:
            observer.logout()
    after, end_origin, end_data = service_sample()
    check((identity(before), origin, data) == (identity(after), end_origin, end_data), "Web changed")
    check_web_socket(after["pid"], root)
    worker_after = process_sample(pid)
    status_after = idle_worker(root, reference)
    check(identity(worker_before) == identity(worker_after) and status_before == status_after, "Worker changed")
    _, final_hashes, final_sidecar = verify_pair(reader, expected)
    check(stable_hashes(final_hashes) == stable_hashes(hashes) and final_sidecar == sidecar
          and snapshot == index_snapshot(root/"storage", ids), "Catalogue or media changed")
    return {"result": "CAM01_HISTORICAL_RECOVERY_PASS", "root": str(root), "receipt": receipt,
            "history": history, "catalogue_counts": snapshot[3], "catalogue_logical_state_unchanged": True,
            "local_files": final_hashes, "https_files": transfers, "web_before": before, "web_after": after,
            "worker_before": worker_before, "worker_after": worker_after,
            "worker_status_before": status_before, "worker_status_after": status_after,
            "limitations": ["settled historical operation, not a lost in-flight capture response",
                            "Pi self-client, no HUD or tablet Wi-Fi",
                            "camera unowned in before/after observations; no capture command sent",
                            "clean shutdown checked separately"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--worker-pid", required=True, type=int)
    parser.add_argument("--ca", type=Path, default=Path.home()/".local/share/yorik-pki/ca.pem")
    args = parser.parse_args()
    root = private_root(args.root)
    check(root == Path.home()/"yorik-vision-d34-6YghrR" and args.worker_pid > 1
          and sys.stdin.isatty() and args.ca.is_file(), "Use existing isolated D.3.4 fixture interactively")
    report = Path(str(root)+".wss.log").read_text()
    reference = json.loads(report[report.index("{"):])
    check(reference["result"] == "CAM01_WSS_CAPTURE_PASS" and reference["root"] == str(root)
          and reference["receipt"]["request_id"] == REQUEST
          and reference["receipt"]["state"] == "COMPLETED"
          and reference["catalogue_counts"] == ONE, "Invalid D.3.4 reference")
    pin = getpass.getpass("Inspector PIN: ")
    check(len(pin) == 6 and pin.isascii() and pin.isdecimal(), "Invalid PIN format")
    print(json.dumps(accept(root, args.worker_pid, args.ca, reference, pin), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
