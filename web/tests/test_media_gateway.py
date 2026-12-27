"""V05.D.2.2: real SQLite, actual Web middleware/ASGI, no hardware or network."""
import asyncio
from contextlib import closing
import hashlib
import io
import ipaddress
import json
from pathlib import Path
import secrets
import sqlite3
import tempfile
import time
import unittest
from expected_logs import expected_logs
from unittest.mock import patch, Mock
from uuid import uuid4

from app import main
from app.gateways.media_gateway import CHUNK_BYTES, MAX_ACTIVE_READS, MediaGateway
from app.sessions.preview import COOKIE, Role, Session
from storage.catalogue import Catalogue
from storage.publication import Publication
from storage.reader import OpenedMedia
from storage.recovery import Recovery

HOST = "192.168.10.2:8000"
ORIGIN = "https://" + HOST


class MediaGatewayTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cat = Catalogue(self.root, reserve_bytes=0)
        self.addCleanup(self.cat.close)
        with Recovery(self.cat) as recovery:
            while not recovery.done:
                recovery.step()
        self.data = bytes(range(256)) * (CHUNK_BYTES * 3 // 256 + 1)
        self.context = {"namespace": "BENCH", "mission_id": None, "distance": None}
        self.row = self.make_media()
        self.id = self.row["id"]
        self.gateway = MediaGateway(self.root)
        self.tokens = {role: secrets.token_urlsafe(32) for role in Role}
        self.sessions = {token: Session(role, time.monotonic() + 60)
                         for role, token in self.tokens.items()}
        for obj, name, value in ((main, "media_gateway", self.gateway),
                                 (main.access, "origin", ORIGIN),
                                 (main.access, "host", HOST),
                                 (main.access, "network", ipaddress.IPv4Network("192.168.10.0/24")),
                                 (main.access, "native", Mock(available=True)),
                                 (main.access, "sessions", self.sessions)):
            patcher = patch.object(obj, name, value, create=True)
            patcher.start()
            self.addCleanup(patcher.stop)

    def make_media(self, *, kind="WORKING", commit=True):
        op = self.cat.admit(str(uuid4()), "bench", {}, len(self.data) * 2)
        fid = self.cat.register_frame(op["id"], "CAM01", self.context)
        row = self.cat.register_media(op["id"], kind=kind, extension="dng",
                                      expected_bytes=len(self.data),
                                      sha256=hashlib.sha256(self.data).hexdigest(), frame_id=fid)
        self.cat.append_metadata(row["id"], self.context, expected_revision=0)
        Publication(self.cat).publish(row["id"], io.BytesIO(self.data))
        if commit:
            Publication(self.cat).commit_set(op["id"], [row["id"]])
        return row

    async def request(self, action="original", *, media_id=None, role=Role.INSPECTOR,
                      headers=(), method="GET", scheme="https", host=HOST,
                      client="192.168.10.3", on_send=None, disconnected=None,
                      events=None, diagnostic=False, query=b""):
        path = "/api/v1/media/diagnostic" if diagnostic else f"/api/v1/media/{media_id if media_id is not None else self.id}/{action}"
        raw = [(b"host", host.encode())] + list(headers)
        if role is not None:
            raw.append((b"cookie", f"{COOKIE}={self.tokens[role]}".encode()))
        scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.4"},
                 "http_version": "1.1", "method": method, "scheme": scheme,
                 "path": path, "raw_path": path.encode(), "root_path": "",
                 "query_string": query, "headers": raw,
                 "client": (client, 23100), "server": ("192.168.10.2", 8000)}
        events = [] if events is None else events
        disconnected = disconnected or asyncio.Event()
        first = True
        async def receive():
            nonlocal first
            if first:
                first = False
                return {"type": "http.request", "body": b"", "more_body": False}
            await disconnected.wait()
            return {"type": "http.disconnect"}
        async def send(message):
            events.append(message)
            if on_send:
                await on_send(message)
        async with asyncio.timeout(5):
            await main.app(scope, receive, send)
        start = next((e for e in events if e["type"] == "http.response.start"), None)
        chunks = [e.get("body", b"") for e in events if e["type"] == "http.response.body"]
        return (None if start is None else start["status"],
                {} if start is None else dict(start["headers"]), b"".join(chunks))

    def assert_error(self, result, status, code):
        actual, headers, body = result
        self.assertEqual(actual, status)
        self.assertEqual(json.loads(body)["error"]["code"], code)
        self.assertEqual(headers[b"cache-control"], b"no-store")
        self.assertNotIn(str(self.root).encode(), body)

    async def test_diagnostic_page_roles_and_cursor(self):
        page={"items":[],"next_cursor":None}
        self.gateway._media_socket="/unused/test-only"
        self.gateway._media_access=object()
        with patch("storage.media_delivery.list_diagnostic",return_value=page) as read:
            self.assert_error(await self.request(diagnostic=True,role=None),401,"AUTH_REQUIRED")
            self.assert_error(await self.request(diagnostic=True,role=Role.OBSERVER),403,"FORBIDDEN")
            self.assert_error(await self.request(diagnostic=True,query=b"cursor=not-a-cursor"),400,"INVALID_REQUEST")
            read.assert_not_called()
            for role in (Role.INSPECTOR,Role.DEVELOPER):
                status,headers,data=await self.request(diagnostic=True,role=role)
                self.assertEqual(status,200)
                self.assertEqual(json.loads(data),page)
                self.assertEqual(headers[b"cache-control"],b"no-store")
            self.assertEqual(read.call_count,2)

    async def test_full_original_both_roles(self):
        for role in (Role.INSPECTOR, Role.DEVELOPER):
            status, headers, data = await self.request(role=role)
            self.assertEqual(status, 200)
            self.assertEqual(data, self.data)
            self.assertEqual(headers[b"content-length"], str(len(data)).encode())
            self.assertEqual(headers[b"accept-ranges"], b"bytes")
            self.assertEqual(headers[b"content-type"], b"application/octet-stream")
            self.assertEqual(headers[b"content-disposition"],
                             f'attachment; filename="{self.id}.dng"'.encode())
            self.assertEqual(headers[b"cache-control"], b"no-store")
            self.assertEqual(self.gateway._active, 0)

    async def test_metadata_latest_and_exact_context(self):
        self.cat.append_metadata(self.id, {"changed": True}, expected_revision=1)
        status, _, data = await self.request("metadata")
        self.assertEqual(status, 200)
        value = json.loads(data)["media"]
        self.assertEqual(value["media_id"], self.id)
        self.assertEqual(value["capture_context"], self.context)
        self.assertEqual(value["metadata"], {"changed": True})
        self.assertEqual(value["metadata_revision"], 2)
        self.assertEqual(value["sealed_metadata_revision"], 1)
        self.assertEqual(value["expected_sha256"], hashlib.sha256(self.data).hexdigest())
        self.assertIsInstance(value["committed_ns"], str)
        self.assertNotIn("relative_path", value)

    async def test_no_session_no_disk(self):
        with patch.object(self.gateway, "_get_reader", side_effect=AssertionError("disk")):
            for action in ("metadata", "original", "thumbnail", "playback"):
                self.assert_error(await self.request(action, role=None), 401, "AUTH_REQUIRED")

    async def test_local_preview_not_public_media(self):
        with patch.object(main.access, "origin", None):
            self.assert_error(await self.request(role=None, scheme="http", client="127.0.0.1"),
                              401, "AUTH_REQUIRED")
            self.assert_error(await self.request(scheme="http", client="127.0.0.1"),
                              403, "FORBIDDEN")

    async def test_observer_deny_before_catalogue_lookup(self):
        with patch.object(self.gateway, "_get_reader", side_effect=AssertionError("disk")):
            for action in ("metadata", "original", "thumbnail", "playback"):
                for media_id in (self.id, str(uuid4())):
                    self.assert_error(await self.request(action, role=Role.OBSERVER, media_id=media_id),
                                      403, "FORBIDDEN")

    async def test_transport_wrong_host_scheme_subnet(self):
        for kw in ({"host": "other:8000"}, {"scheme": "http"}, {"client": "10.1.1.1"}):
            self.assert_error(await self.request(**kw), 403, "FORBIDDEN")

    async def test_expired_session(self):
        self.sessions[self.tokens[Role.INSPECTOR]] = Session(Role.INSPECTOR, time.monotonic() - 1)
        self.assert_error(await self.request(), 401, "AUTH_REQUIRED")

    async def test_no_mutating_routes(self):
        for method in ("POST", "DELETE", "PUT", "HEAD"):
            self.assert_error(await self.request(method=method), 403, "FORBIDDEN")

    async def test_missing_and_invalid_id(self):
        self.assert_error(await self.request(media_id=str(uuid4())), 404, "DATA_UNAVAILABLE")
        self.assert_error(await self.request(media_id="not-a-uuid"), 400, "INVALID_REQUEST")

    async def test_unsettled_media_not_visible(self):
        row = self.make_media(commit=False)
        self.assert_error(await self.request(media_id=row["id"]), 404, "DATA_UNAVAILABLE")
        self.assert_error(await self.request("metadata", media_id=row["id"]), 404, "DATA_UNAVAILABLE")

    async def test_missing_file_historical_metadata_retained(self):
        (self.root / self.row["relative_path"]).unlink()
        status, _, data = await self.request("metadata")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data)["media"]["availability"], "VERIFIED")
        self.assert_error(await self.request(), 404, "DATA_UNAVAILABLE")

    async def test_cache_not_original_and_missing_derivatives(self):
        row = self.make_media(kind="CACHE")
        self.assert_error(await self.request(media_id=row["id"]), 404, "DATA_UNAVAILABLE")
        for action in ("thumbnail", "playback"):
            self.assert_error(await self.request(action), 404, "DATA_UNAVAILABLE")

    async def test_disabled_root(self):
        with patch.object(main, "media_gateway", MediaGateway()):
            self.assert_error(await self.request(), 503, "DATA_UNAVAILABLE")

    async def test_single_ranges(self):
        for value, start, end in ((b"bytes=2-10", 2, 10), (b"bytes=4-", 4, len(self.data)-1),
                                   (b"bytes=-12", len(self.data)-12, len(self.data)-1),
                                   (b"bytes=1-99999999", 1, len(self.data)-1)):
            status, headers, data = await self.request(headers=[(b"range", value)])
            self.assertEqual(status, 206)
            self.assertEqual(data, self.data[start:end+1])
            self.assertEqual(headers[b"content-range"],
                             f"bytes {start}-{end}/{len(self.data)}".encode())
            self.assertEqual(int(headers[b"content-length"]), len(data))

    async def test_invalid_multiple_ranges(self):
        for value in (b"bytes=3-2", b"bytes=-0", b"bytes=99999999-", b"bytes=0-1,4-5",
                      b"items=0-1", b"bytes=9999999999999999999999999999999-", b"bytes=-"):
            result = await self.request(headers=[(b"range", value)])
            self.assert_error(result, 416, "INVALID_REQUEST")
            self.assertEqual(result[1][b"content-range"], f"bytes */{len(self.data)}".encode())
        self.assert_error(await self.request(headers=[(b"range", b"bytes=0-1"),
                                                     (b"range", b"bytes=2-3")]), 416, "INVALID_REQUEST")

    async def test_if_range_no_current_validator_falls_back_to_full(self):
        status, _, data = await self.request(headers=[(b"range", b"bytes=0-1"),
                                                       (b"if-range", b'"old"')])
        self.assertEqual((status, data), (200, self.data))

    async def test_revoke_after_metadata_read(self):
        from storage.reader import MediaReader
        original = MediaReader.get_media
        def read(reader, media_id):
            value = original(reader, media_id)
            # Controlled fault injection, real session identity check.
            self.sessions.pop(self.tokens[Role.INSPECTOR], None)
            return value
        with patch.object(MediaReader, "get_media", read):
            self.assert_error(await self.request("metadata"), 401, "AUTH_REQUIRED")
        self.assertEqual(self.gateway._active, 0)

    async def test_revoke_during_stream_does_not_finish(self):
        events = []
        async def revoke(message):
            if message["type"] == "http.response.body" and message.get("body"):
                self.sessions.pop(self.tokens[Role.INSPECTOR], None)
        with self.assertRaises(Exception):
            await self.request(on_send=revoke, events=events)
        data = b"".join(e.get("body", b"") for e in events if e["type"] == "http.response.body")
        self.assertLess(len(data), len(self.data))
        self.assertEqual(self.gateway._active, 0)

    async def test_same_role_replacement_fences_original_session(self):
        events = []
        async def replace(message):
            if message["type"] == "http.response.body" and message.get("body"):
                self.sessions[self.tokens[Role.INSPECTOR]] = Session(Role.INSPECTOR, time.monotonic()+60)
        with self.assertRaises(Exception):
            await self.request(on_send=replace, events=events)
        self.assertLess(sum(len(e.get("body", b"")) for e in events), len(self.data))
        self.assertEqual(self.gateway._active, 0)

    async def test_disconnect_releases_read_slot_and_descriptor(self):
        disconnected = asyncio.Event()
        opened = []
        original = OpenedMedia.read_at
        def observed(file, *args):
            opened.append(file)
            return original(file, *args)
        async def disconnect(message):
            if message["type"] == "http.response.body" and message.get("body"):
                disconnected.set()
        with patch.object(OpenedMedia, "read_at", observed):
            await self.request(on_send=disconnect, disconnected=disconnected)
        self.assertTrue(opened)
        self.assertTrue(all(f._fd is None for f in opened))
        self.assertEqual(self.gateway._active, 0)

    async def test_send_failure_closes_reader(self):
        opened = []
        original = OpenedMedia.read_at
        def observed(file, *args):
            opened.append(file)
            return original(file, *args)
        async def fail(message):
            if message["type"] == "http.response.body" and message.get("body"):
                raise OSError("client transport failed")
        with patch.object(OpenedMedia, "read_at", observed):
            with self.assertRaises(Exception):
                await self.request(on_send=fail)
        self.assertTrue(opened)
        self.assertTrue(all(f._fd is None for f in opened))
        self.assertEqual(self.gateway._active, 0)

    @expected_logs("app.gateways.media_gateway", ("WARNING", "Media transfer interrupted: MEDIA_CHANGED"))
    async def test_file_changes_midstream_abort_without_success(self):
        events = []
        changed = False
        async def mutate(message):
            nonlocal changed
            if message["type"] == "http.response.body" and message.get("body") and not changed:
                changed = True
                (self.root / self.row["relative_path"]).unlink()
        with self.assertRaises(Exception):
            await self.request(on_send=mutate, events=events)
        self.assertTrue(changed)
        self.assertLess(sum(len(e.get("body", b"")) for e in events), len(self.data))
        self.assertEqual(self.gateway._active, 0)

    async def test_limit_with_two_slow_streams(self):
        block = asyncio.Event()
        observed = 0
        both = asyncio.Event()
        async def slow(message):
            nonlocal observed
            if message["type"] == "http.response.start":
                observed += 1
                if observed == MAX_ACTIVE_READS:
                    both.set()
                await block.wait()
        tasks = [asyncio.create_task(self.request(role=role, on_send=slow))
                 for role in (Role.INSPECTOR, Role.DEVELOPER)]
        try:
            await asyncio.wait_for(both.wait(), 3)
            self.assert_error(await self.request("metadata"), 429, "RATE_LIMITED")
        finally:
            block.set()
            await asyncio.gather(*tasks)
        self.assertEqual(self.gateway._active, 0)

    async def test_logical_catalogue_unchanged(self):
        self.assertTrue(self.cat.clean_shutdown())
        with closing(sqlite3.connect((self.root / "catalogue.sqlite3").as_uri()+"?mode=ro", uri=True)) as db:
            before = list(db.iterdump())
        await self.request("metadata")
        await self.request()
        with closing(sqlite3.connect((self.root / "catalogue.sqlite3").as_uri()+"?mode=ro", uri=True)) as db:
            self.assertEqual(list(db.iterdump()), before)
