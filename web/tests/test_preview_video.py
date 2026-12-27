"""A.4 actual ASGI endpoint with fake current frames; no native camera/IPC."""
import asyncio
from dataclasses import replace
import ipaddress
import json
import secrets
import time
import unittest
from unittest.mock import patch, Mock
from uuid import uuid4

from app import main
from app.gateways.preview_gateway import FrameMetadata, PreviewFrame, PreviewView, MAX_AGE_NS
from app.gateways.preview_video import VIDEO_PATH, STATUS_PATH, BOUNDARY
from app.sessions.preview import COOKIE, Role, Session

HOST = "192.168.10.2:8000"
ORIGIN = "https://" + HOST


class FakeGateway:
    configured = True

    def __init__(self):
        self.worker = str(uuid4())
        self.generation = str(uuid4())
        self.calls = 0
        self.set_frame(1)

    def set_frame(self, sequence):
        now = time.monotonic_ns()
        m = FrameMetadata(self.generation, sequence, now-1, now, None, 640, 360)
        self.view = PreviewView("STREAMING", self.worker, PreviewFrame(m, b"\xff\xd8"+bytes([sequence])+b"\xff\xd9"))

    def snapshot(self):
        self.calls += 1
        return self.view


class PreviewVideoTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.gateway = FakeGateway()
        self.tokens = {role: secrets.token_urlsafe(32) for role in Role}
        self.sessions = {token: Session(role, time.monotonic()+60)
                         for role, token in self.tokens.items()}
        for obj, name, value in ((main, "preview_gateway", self.gateway),
                                 (main.access, "origin", ORIGIN),
                                 (main.access, "host", HOST),
                                 (main.access, "network", ipaddress.IPv4Network("192.168.10.0/24")),
                                 (main.access, "native", Mock(available=True)),
                                 (main.access, "sessions", self.sessions)):
            p = patch.object(obj, name, value, create=True)
            p.start()
            self.addCleanup(p.stop)

    async def request(self, role=Role.INSPECTOR, *, method="GET", scheme="https", host=HOST,
                      client="192.168.10.3", headers=(), query=b"", on_send=None,
                      events=None, disconnect=None, path=VIDEO_PATH, token=None):
        raw = [(b"host", host.encode()), *headers]
        if role is not None:
            raw.append((b"cookie", f"{COOKIE}={(token or self.tokens[role])}".encode()))
        scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.4"},
                 "http_version": "1.1", "method": method, "scheme": scheme,
                 "path": path, "raw_path": path.encode(), "root_path": "",
                 "query_string": query, "headers": raw, "client": (client, 23100),
                 "server": ("192.168.10.2", 8000)}
        events = [] if events is None else events
        disconnect = disconnect or asyncio.Event()
        first = True
        async def receive():
            nonlocal first
            if first:
                first = False
                return {"type": "http.request", "body": b"", "more_body": False}
            await disconnect.wait()
            return {"type": "http.disconnect"}
        async def send(message):
            events.append(message)
            if on_send:
                await on_send(message)
        async with asyncio.timeout(3):
            await main.app(scope, receive, send)
        start = next(e for e in events if e["type"] == "http.response.start")
        return start["status"], dict(start["headers"]), [e["body"] for e in events if e["type"] == "http.response.body"]

    def error(self, result, status, code):
        actual, headers, body = result
        self.assertEqual(actual, status)
        self.assertEqual(headers[b"cache-control"], b"no-store")
        self.assertEqual(json.loads(b"".join(body))["error"]["code"], code)

    async def test_no_session_and_wrong_transport_never_read_source(self):
        self.error(await self.request(None), 401, "AUTH_REQUIRED")
        for kwargs in ({"scheme": "http"}, {"host": "evil.invalid"}, {"client": "192.168.11.3"},
                       {"headers": [(b"origin", b"https://evil.invalid")]},
                       {"headers": [(b"host", HOST.encode())]},
                       {"headers": [(b"sec-fetch-site", b"cross-site")]},
                       {"method": "HEAD"}, {"method": "POST"}):
            self.error(await self.request(**kwargs), 403, "FORBIDDEN")
        with patch.object(main.access, "origin", None):
            self.error(await self.request(), 403, "FORBIDDEN")
        self.assertEqual(self.gateway.calls, 0)

    async def test_fixed_hostname_video_matches_origin(self):
        with patch.object(main.access, "hostname_alias", True):
            host="yorik-a.local:8000"
            status, _, _ = await self.request(host=host, headers=[(b"origin", b"https://yorik-a.local:8000")],
                                              path=STATUS_PATH)
            self.assertEqual(status, 200)
            self.error(await self.request(host=host, headers=[(b"origin", ORIGIN.encode())],
                                          path=STATUS_PATH), 403, "FORBIDDEN")
            self.error(await self.request(host=HOST, headers=[(b"origin", b"https://yorik-a.local:8000")],
                                          path=STATUS_PATH), 403, "FORBIDDEN")

    async def test_invalid_queries_and_range(self):
        self.error(await self.request(query=b"x=1"), 400, "INVALID_REQUEST")
        self.error(await self.request(headers=[(b"range", b"bytes=0-5")]), 400, "INVALID_REQUEST")
        self.assertEqual(self.gateway.calls, 0)

    async def test_disabled_paused_and_stale_fail_closed_before_headers(self):
        self.gateway.configured = False
        self.error(await self.request(), 503, "DATA_UNAVAILABLE")
        self.gateway.configured = True
        self.gateway.view = PreviewView("PAUSED", self.gateway.worker)
        self.error(await self.request(), 503, "DATA_UNAVAILABLE")
        self.gateway.set_frame(1)
        f = self.gateway.view.frame
        self.gateway.view = replace(self.gateway.view, frame=replace(f, metadata=replace(
            f.metadata, published_ns=time.monotonic_ns()-MAX_AGE_NS-1)))
        self.error(await self.request(), 503, "DATA_UNAVAILABLE")

    async def test_all_roles_multipart_headers_and_pause(self):
        for role in Role:
            self.gateway.set_frame(1)
            async def send(message):
                if message.get("more_body"):
                    self.gateway.view = PreviewView("PAUSED", self.gateway.worker)
            code, headers, chunks = await self.request(role, on_send=send)
            self.assertEqual(code, 200)
            self.assertEqual(headers[b"content-type"], f"multipart/x-mixed-replace; boundary={BOUNDARY}".encode())
            self.assertEqual(headers[b"cross-origin-resource-policy"], b"same-origin")
            self.assertEqual(headers[b"cache-control"], b"no-store")
            self.assertEqual(len(chunks), 2)
            self.assertIn(b"Content-Length: 5\r\n", chunks[0])
            self.assertIn(b"X-Preview-Sequence: 1\r\n", chunks[0])
            self.assertTrue(chunks[0].endswith(b"\xff\xd8\x01\xff\xd9\r\n"))
            self.assertEqual(chunks[-1], f"--{BOUNDARY}--\r\n".encode())

    async def test_logout_or_elevation_after_headers_no_image(self):
        for replacement in (None, Session(Role.INSPECTOR, time.monotonic()+60)):
            self.sessions[self.tokens[Role.INSPECTOR]] = Session(Role.INSPECTOR, time.monotonic()+60)
            async def send(message):
                if message["type"] == "http.response.start":
                    if replacement is None:
                        self.sessions.pop(self.tokens[Role.INSPECTOR])
                    else:
                        self.sessions[self.tokens[Role.INSPECTOR]] = replacement
            status, _, chunks = await self.request(on_send=send)
            self.assertEqual(status, 200)
            self.assertEqual(chunks, [f"--{BOUNDARY}--\r\n".encode()])

    async def test_revocation_after_first_part(self):
        async def send(message):
            if message.get("more_body"):
                self.sessions.pop(self.tokens[Role.INSPECTOR])
                self.gateway.set_frame(2)
        _, _, chunks = await self.request(on_send=send)
        self.assertEqual(len(chunks), 2)
        self.assertNotIn(b"X-Preview-Sequence: 2", b"".join(chunks))

    async def test_session_expiry_stops_next_frame(self):
        self.sessions[self.tokens[Role.INSPECTOR]] = Session(Role.INSPECTOR, time.monotonic()+.2)
        async def send(message):
            if message.get("more_body"):
                await asyncio.sleep(.22)
                self.gateway.set_frame(2)
        _, _, chunks = await self.request(on_send=send)
        self.assertEqual(len(chunks), 2)
        self.assertNotIn(b"X-Preview-Sequence: 2", b"".join(chunks))

    async def test_no_duplicate_and_no_backlog_after_slow_send(self):
        seen = []
        async def send(message):
            if message.get("more_body"):
                seen.append(message["body"])
                if len(seen) == 1:
                    # Source advances during the actual ASGI send; skip to latest.
                    self.gateway.set_frame(2)
                    await asyncio.sleep(.035)
                    self.gateway.set_frame(5)
                else:
                    self.gateway.view = PreviewView("WAITING", self.gateway.worker)
        _, _, chunks = await self.request(on_send=send)
        self.assertEqual(len(chunks), 3)
        self.assertIn(b"X-Preview-Sequence: 5\r\n", chunks[1])
        self.assertNotIn(b"X-Preview-Sequence: 2\r\n", b"".join(chunks))

    async def test_unchanged_frame_expires_and_is_not_replayed(self):
        _, _, chunks = await self.request()
        self.assertEqual(len(chunks), 2)

    async def test_generation_change_ends_old_stream(self):
        for worker in (False, True):
            self.gateway.set_frame(1)
            async def send(message):
                if message.get("more_body"):
                    if worker:
                        self.gateway.worker = str(uuid4())
                    else:
                        self.gateway.generation = str(uuid4())
                    self.gateway.set_frame(2)
            _, _, chunks = await self.request(on_send=send)
            self.assertEqual(len(chunks), 2)

    async def test_two_independent_viewers_duplicate_denied_and_disconnect_releases(self):
        events = [asyncio.Event(), asyncio.Event()]
        disconnect = [asyncio.Event(), asyncio.Event()]
        async def consume(role, i):
            async def send(message):
                if message.get("more_body"):
                    events[i].set()
                    await disconnect[i].wait()
            return await self.request(role, on_send=send, disconnect=disconnect[i])
        tasks = [asyncio.create_task(consume(role, i)) for i, role in enumerate((Role.INSPECTOR, Role.DEVELOPER))]
        try:
            await asyncio.wait_for(asyncio.gather(*(e.wait() for e in events)), 1)
            self.error(await self.request(), 429, "RATE_LIMITED")
            self.error(await self.request(Role.DEVELOPER), 429, "RATE_LIMITED")
        finally:
            for e in disconnect:
                e.set()
            await asyncio.gather(*tasks)
        self.gateway.set_frame(1)
        async def pause(message):
            if message.get("more_body"):
                self.gateway.view = PreviewView("PAUSED", self.gateway.worker)
        self.assertEqual((await self.request(on_send=pause))[0], 200)

    async def test_status_is_authorized_and_distinguishes_pause_and_stale(self):
        self.error(await self.request(None, path=STATUS_PATH), 401, "AUTH_REQUIRED")
        for role in Role:
            code, _, body = await self.request(role, path=STATUS_PATH)
            self.assertEqual(code, 200)
            self.assertEqual(json.loads(b"".join(body)), {"camera_id": "CAM01", "namespace": "BENCH", "state": "STREAMING"})
        self.gateway.view = PreviewView("PAUSED", self.gateway.worker)
        self.assertEqual(json.loads(b"".join((await self.request(Role.OBSERVER, path=STATUS_PATH))[2]))["state"], "PAUSED")
        self.gateway.configured = False
        self.assertEqual(json.loads(b"".join((await self.request(Role.OBSERVER, path=STATUS_PATH))[2]))["state"], "UNAVAILABLE")

    async def test_five_distinct_sessions_and_sixth_limit(self):
        tokens = [self.tokens[Role.INSPECTOR], self.tokens[Role.DEVELOPER]]
        for _ in range(4):
            token = secrets.token_urlsafe(32)
            self.sessions[token] = Session(Role.OBSERVER, time.monotonic()+60)
            tokens.append(token)
        entered = [asyncio.Event() for _ in range(5)]
        done = [asyncio.Event() for _ in range(5)]
        async def hold(i):
            async def send(message):
                if message.get("more_body"):
                    entered[i].set()
                    await done[i].wait()
            return await self.request(Role.OBSERVER, token=tokens[i], on_send=send, disconnect=done[i])
        tasks = [asyncio.create_task(hold(i)) for i in range(5)]
        try:
            await asyncio.wait_for(asyncio.gather(*(e.wait() for e in entered)), 1)
            self.error(await self.request(Role.OBSERVER, token=tokens[5]), 429, "RATE_LIMITED")
        finally:
            for e in done:
                e.set()
            await asyncio.gather(*tasks)

    async def test_actual_send_timeout_releases_slot(self):
        async def blocked(message):
            if message.get("more_body"):
                await asyncio.sleep(2)
        with self.assertRaises(BaseExceptionGroup) as error:
            await self.request(on_send=blocked)
        self.assertTrue(any(isinstance(exc, TimeoutError) for exc in error.exception.exceptions))
        self.gateway.set_frame(1)
        async def pause(message):
            if message.get("more_body"):
                self.gateway.view = PreviewView("PAUSED", self.gateway.worker)
        self.assertEqual((await self.request(on_send=pause))[0], 200)


if __name__ == "__main__":
    unittest.main()
