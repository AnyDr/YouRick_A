"""V05.D.2.3: read-only CAM01 C.3 acceptance on the existing HTTPS service.

Run from repository root with PYTHONPATH=web/backend:tests:. .
PINs are read interactively, never stored or printed. No server launch,
service restart, command dispatch, network change or data mutation here.
"""
import argparse
from dataclasses import dataclass
import getpass
import hashlib
from http.cookiejar import CookieJar
import ipaddress
import json
import os
from pathlib import Path
import ssl
import subprocess
import sys
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import (HTTPSHandler, HTTPRedirectHandler, HTTPCookieProcessor,
                            ProxyHandler, Request, build_opener)

from accept_storage_read import index_snapshot, verify
from storage.catalogue import MAX_JSON_BYTES
from storage.reader import MediaReader

SESSION = "/api/v1/development/session"
MEDIA = "/api/v1/media/"
CHUNK = 256 * 1024
JSON_LIMIT = 4 * MAX_JSON_BYTES
SERVICE = "yorik-web.service"


@dataclass(frozen=True)
class Fixture:
    original_id: str
    metadata_id: str
    original_bytes: int
    metadata_bytes: int
    original_sha: str
    metadata_sha: str


C3 = Fixture("09fb9afe-fa31-466c-a223-b4b59f550840",
             "0dfccc95-ebd2-4e9b-aafa-4d8044e333f2",
             23888608, 2236,
             "6f9ec00fef860ec6d8e58d28db673d3004708f6b0a51b27ac8b438aa27c1b6c1",
             "d5980d68b59a0c17b3958245cb5ae07d1ebe587a173a2fb47c80cf78d08f8e67")


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def validate_origin(origin):
    parsed = urlsplit(origin)
    host = ipaddress.IPv4Address(parsed.hostname)
    check(host.is_private and not host.is_loopback and parsed.port == 8000
          and origin == f"https://{host}:8000", "Use the existing private HTTPS origin on port 8000")
    return origin


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Client:
    def __init__(self, origin, context):
        self.origin = origin
        self.jar = CookieJar()
        self.opener = build_opener(ProxyHandler({}), HTTPSHandler(context=context),
                                   HTTPCookieProcessor(self.jar), NoRedirect())

    def open(self, path, *, post=None, headers=None):
        check(path.startswith("/api/v1/") and not path.startswith("//"), "Invalid fixed API path")
        h = {"Origin": self.origin, **(headers or {})}
        body = None
        if post is not None:
            h["Content-Type"] = "application/json"
            body = json.dumps(post).encode("utf-8")
        request = Request(self.origin + path, data=body, headers=h)
        try:
            return self.opener.open(request, timeout=10)
        except HTTPError as error:
            return error

    def json(self, path, *, post=None, status=200, headers=None):
        with self.open(path, post=post, headers=headers) as response:
            check(response.code == status, f"Unexpected HTTP {response.code}; expected {status}")
            data = response.read(JSON_LIMIT + 1)
            check(len(data) <= JSON_LIMIT, "JSON exceeds acceptance bound")
            check(response.headers.get_content_type() == "application/json", "Expected JSON")
            check(response.headers.get("Cache-Control") == "no-store", "Missing no-store")
            return json.loads(data)

    def cookie(self):
        req = Request(self.origin + MEDIA + "session-check")
        self.jar.add_cookie_header(req)
        cookie = req.get_header("Cookie")
        check(bool(cookie), "Missing secure session cookie")
        return cookie

    def logout(self):
        if any(self.jar):
            value = self.json(SESSION + "/logout", post={})
            check(value.get("state") == "AUTH_REQUIRED", "Logout not confirmed")


def denied(client, path, status, code, *, headers=None):
    value = client.json(path, status=status, headers=headers)
    check(value.get("error", {}).get("code") == code, "Unexpected error code")


def original(path, client, size, expected_sha, *, first=None, last=None, expected_data=None):
    headers = {} if first is None else {"Range": f"bytes={first}-{last}"}
    expected = size if first is None else last - first + 1
    digest = hashlib.sha256()
    count = 0
    start = time.perf_counter_ns()
    with client.open(path, headers=headers) as response:
        check(response.code == (200 if first is None else 206), "Original HTTP status")
        check(response.headers.get_content_type() == "application/octet-stream", "Original type")
        check(response.headers.get("Content-Length") == str(expected), "Wrong Content-Length")
        check(response.headers.get("Accept-Ranges") == "bytes", "Missing range support")
        check(response.headers.get("Cache-Control") == "no-store", "Missing no-store")
        check(response.headers.get("X-Content-Type-Options") == "nosniff", "Missing nosniff")
        check(response.headers.get("Content-Disposition", "").startswith("attachment;"), "Not attachment")
        if first is not None:
            check(response.headers.get("Content-Range") == f"bytes {first}-{last}/{size}", "Wrong Content-Range")
        while True:
            block = response.read(CHUNK)
            if not block:
                break
            if expected_data is not None:
                check(block == expected_data[count:count + len(block)], "Range bytes differ")
            count += len(block)
            check(count <= expected, "Response exceeds expected size")
            digest.update(block)
    elapsed = (time.perf_counter_ns() - start) / 1e6
    check(count == expected, "Incomplete response")
    check(digest.hexdigest() == expected_sha, "Response SHA-256 differs")
    return {"bytes": count, "sha256": digest.hexdigest(), "elapsed_through_hash_ms": round(elapsed, 3),
            "effective_mib_s": round(count / 1048576 / (elapsed / 1000), 3)}


def verify_metadata(client, path, record):
    from dataclasses import asdict
    expected = asdict(record)
    expected["committed_ns"] = str(record.committed_ns)
    expected["availability_checked_ns"] = (None if record.availability_checked_ns is None
                                             else str(record.availability_checked_ns))
    value = client.json(path)
    check(value == {"version": "1.0", "media": expected}, "HTTP metadata differs from catalogue")


def interrupt(client, path):
    # A client-aborted read; do not infer how much the server already buffered.
    deadline = time.monotonic() + 5
    while True:
        with client.open(path) as response:
            if response.code == 429:
                check(time.monotonic() < deadline, "Read slot did not recover")
            else:
                check(response.code == 200 and len(response.read(CHUNK)) == CHUNK, "Interrupted read setup")
                return
        time.sleep(0.1)


def run(origin, ca, root, inspector_pin, developer_pin, fixture=C3):
    root = Path(root)
    ids = (fixture.original_id, fixture.metadata_id)
    reader = MediaReader(root)
    before = index_snapshot(root, ids)
    check(before[0][1] == "CLEAN_SHUTDOWN" and before[3]["reservations"] == 0
          and before[3]["unsettled_commits"] == 0, "Bench catalogue not settled")
    r1, r2 = (reader.get_media(id) for id in ids)
    check(r1.expected_bytes == fixture.original_bytes and r2.expected_bytes == fixture.metadata_bytes
          and r1.expected_sha256 == fixture.original_sha and r2.expected_sha256 == fixture.metadata_sha
          and r1.camera_id == r2.camera_id == "CAM01" and r1.frame_id == r2.frame_id
          and r1.operation_id == r2.operation_id and r1.capture_context == r2.capture_context
          and r1.capture_context["namespace"] == "BENCH" and r1.capture_context["mission_id"] is None,
          "Unexpected bench fixture")
    op = MEDIA + fixture.original_id
    side = MEDIA + fixture.metadata_id
    context = ssl.create_default_context(cafile=str(ca))
    anonymous, inspector, observer = (Client(origin, context) for _ in range(3))
    results = {}
    check(anonymous.json("/api/v1/info")["payload"]["hardware_dispatch"] is False,
          "Unexpected enabled hardware dispatch")
    check(anonymous.json("/api/v1/info")["payload"]["backend_version"] == "0.1.16-dev",
          "Expected deployed Media Gateway version")
    denied(anonymous, op + "/metadata", 401, "AUTH_REQUIRED")
    denied(anonymous, op + "/original", 401, "AUTH_REQUIRED")
    print("PASS TLS, deployed version and anonymous denial", flush=True)
    try:
        # No retry or lockout testing on the running service.
        check(inspector.json(SESSION + "/login", post={"pin": inspector_pin}).get("role") == "INSPECTOR",
              "Inspector login failed")
        verify_metadata(inspector, op + "/metadata", r1)
        verify_metadata(inspector, side + "/metadata", r2)
        results["inspector_dng"] = original(op + "/original", inspector, fixture.original_bytes, fixture.original_sha)
        results["inspector_json"] = original(side + "/original", inspector, fixture.metadata_bytes, fixture.metadata_sha)
        print("PASS Inspector metadata and both full originals", flush=True)

        first, last = CHUNK - 13, CHUNK + 25
        with reader.open_media(fixture.original_id) as opened:
            local = opened.read_at(first, last - first + 1)
        results["range"] = original(op + "/original", inspector, fixture.original_bytes,
                                    hashlib.sha256(local).hexdigest(), first=first, last=last,
                                    expected_data=local)
        with inspector.open(op + "/original", headers={"Range": f"bytes={fixture.original_bytes}-"}) as response:
            check(response.code == 416 and response.headers.get("Content-Range") == f"bytes */{fixture.original_bytes}",
                  "Invalid Range not rejected")
        for action in ("thumbnail", "playback"):
            denied(inspector, op + "/" + action, 404, "DATA_UNAVAILABLE")
        print("PASS Range exact bytes, 416 and unavailable derivatives", flush=True)

        check(observer.json(SESSION + "/observe", post={}).get("role") == "OBSERVER", "Observer admission")
        for action in ("metadata", "original", "thumbnail", "playback"):
            denied(observer, op + "/" + action, 403, "FORBIDDEN")
        old_observer = observer.cookie()
        check(observer.json(SESSION + "/developer", post={"pin": developer_pin}).get("role") == "DEVELOPER",
              "Developer elevation failed")
        denied(anonymous, op + "/metadata", 401, "AUTH_REQUIRED", headers={"Cookie": old_observer})
        verify_metadata(observer, op + "/metadata", r1)
        results["developer_dng"] = original(op + "/original", observer, fixture.original_bytes, fixture.original_sha)
        print("PASS Observer BENCH denial, Developer elevation and revoked cookie", flush=True)

        for _ in range(3):
            interrupt(inspector, op + "/original")
        # A full verified read after repeated aborted client reads. Do not
        # claim a server-side timing or exact number of already buffered bytes.
        deadline = time.monotonic() + 5
        while True:
            with inspector.open(op + "/metadata") as response:
                if response.code == 200:
                    break
                check(response.code == 429 and time.monotonic() < deadline, "Media path did not recover")
            time.sleep(0.1)
        results["after_interrupt_dng"] = original(op + "/original", inspector,
                                                  fixture.original_bytes, fixture.original_sha)
        print("PASS repeated client aborts and subsequent complete read", flush=True)

        stale = inspector.cookie()
        inspector.logout()
        denied(anonymous, op + "/original", 401, "AUTH_REQUIRED", headers={"Cookie": stale})
        stale = observer.cookie()
        observer.logout()
        denied(anonymous, op + "/metadata", 401, "AUTH_REQUIRED", headers={"Cookie": stale})
        print("PASS both logged-out credentials rejected", flush=True)
    finally:
        # Try both cleanups even if one fails; never logout a pre-existing HUD
        # browser session. Only this process's fresh independent cookies.
        try:
            inspector.logout()
        finally:
            observer.logout()

    original_record, _, _ = verify(reader, fixture.original_id, fixture.original_sha)
    side_record, _, sidecar = verify(reader, fixture.metadata_id, fixture.metadata_sha, json_sidecar=True)
    check(original_record == r1 and side_record == r2
          and json.loads(sidecar) == r1.capture_context == r1.metadata == r2.metadata,
          "Local source/context changed")
    after = index_snapshot(root, ids)
    check(before == after, "Catalogue changed")
    return {"result": "MEDIA_HTTPS_TARGET_PASS", "origin": origin, "files": results,
            "catalogue_logical_state_unchanged": True, "capture_context_matches": True,
            "storage_marker": after[0][1], "catalogue_counts": after[3],
            "limitations": ["Pi self-client over existing verified HTTPS, not tablet Wi-Fi",
                            "client abort and recovery, not proof of server-side revocation timing",
                            "no camera access, capture, archive scan or physical command"]}


def service_sample():
    state = subprocess.check_output(["systemctl", "is-active", SERVICE], text=True, timeout=3).strip()
    pid = int(subprocess.check_output(["systemctl", "show", "-p", "MainPID", "--value", SERVICE],
                                      text=True, timeout=3).strip())
    check(state == "active" and pid > 0, "Web service not active")
    proc = Path("/proc") / str(pid)
    # Same service user; inspect only named configuration values, never print
    # the process environment or any credential.
    names = (b"YORIK_PREVIEW_ORIGIN=", b"YORIK_MEDIA_ROOT=")
    env = dict(item.split(b"=", 1) for item in (proc / "environ").read_bytes().split(b"\0")
               if item.startswith(names))
    origin = env.get(b"YORIK_PREVIEW_ORIGIN", b"").decode()
    root = env.get(b"YORIK_MEDIA_ROOT", b"").decode()
    stat = (proc / "stat").read_text().rsplit(")", 1)[1].split()
    info = {}
    for line in (proc / "status").read_text().splitlines():
        key, _, val = line.partition(":")
        if key in ("VmRSS", "VmHWM", "Threads"):
            info[key] = int(val.split()[0])
    return {"pid": pid, "start_ticks": int(stat[19]), "cpu_ticks": int(stat[11]) + int(stat[12]),
            "rss_kib": info["VmRSS"], "peak_rss_kib": info["VmHWM"], "threads": info["Threads"],
            "service": state}, origin, root


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.home() / "yorik-cam01-JY9LkB")
    parser.add_argument("--ca", type=Path, default=Path.home() / ".local/share/yorik-pki/ca.pem")
    args = parser.parse_args()
    root = args.root.expanduser().absolute()
    check(root == Path.home().resolve() / "yorik-cam01-JY9LkB", "Use the existing C.3 fixture only")
    check(sys.stdin.isatty(), "Run interactively; no PINs on stdin pipes or command line")
    before, origin, configured_root = service_sample()
    validate_origin(origin)
    check(configured_root == str(root), "Existing service does not use this bench root")
    check(args.ca.is_file(), "Existing CA unavailable")
    inspector = getpass.getpass("Inspector PIN: ")
    developer = getpass.getpass("Developer PIN: ")
    for pin in (inspector, developer):
        check(len(pin) == 6 and pin.isascii() and pin.isdecimal(), "Invalid PIN format, no request made")
    measured_before, measured_origin, measured_root = service_sample()
    check((measured_before["pid"], measured_before["start_ticks"], measured_origin, measured_root)
          == (before["pid"], before["start_ticks"], origin, configured_root),
          "Web service changed while waiting for PINs")
    before = measured_before
    start = time.monotonic()
    report = run(origin, args.ca, root, inspector, developer)
    after, origin_after, root_after = service_sample()
    check((after["pid"], after["start_ticks"], origin_after, root_after)
          == (before["pid"], before["start_ticks"], origin, configured_root), "Web service changed during test")
    elapsed = time.monotonic() - start
    cpu_ms = (after["cpu_ticks"] - before["cpu_ticks"]) * 1000 / os.sysconf("SC_CLK_TCK")
    report.update({"service_before": before, "service_after": after, "elapsed_s": round(elapsed, 3),
                   "service_cpu_ms": round(cpu_ms, 3),
                   "service_cpu_pct_one_core": round(cpu_ms / (elapsed * 10), 3)})
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
