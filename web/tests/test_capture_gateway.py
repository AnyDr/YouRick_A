"""D.3.3: Web authority admission and bounded fake capture; no hardware."""
import asyncio
import importlib.util
from pathlib import Path
import tempfile
from threading import Event, Thread, current_thread
import time
import unittest
from expected_logs import expected_logs
from unittest.mock import AsyncMock
from uuid import uuid4

from app.gateways.capture_gateway import CaptureGateway, CaptureView, Intent, WorkerView, intent_from


def uid():
    return str(uuid4())


def intent():
    return Intent(uid(), "CAM01", "L09_BENCH", 1, "TEST_BENCH")


async def until(condition, timeout=3):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return
        await asyncio.sleep(.005)
    raise AssertionError("condition timed out")


class Bridge:
    def __init__(self):
        self.generation = uid()
        self.activity = "IDLE"
        self.owner = None
        self.calls = []
        self.view = None
        self.fail_start = False
        self.query_gate = None
        self.stale = False

    def record(self, name):
        if self.owner is None:
            self.owner = current_thread()
        assert self.owner is current_thread()
        self.calls.append(name)

    def status(self):
        self.record("status")
        return WorkerView(self.generation, "CAM01", "READY", self.activity,
                          time.monotonic_ns() - (1_000_000_000 if self.stale else 0))

    def start(self, i, generation):
        self.record("start")
        assert generation == self.generation
        self.activity = "ACTIVE"
        self.view = CaptureView(i.request_id, "WAITING_AUTHORITY", challenge=self.challenge("ADMISSION"))
        if self.fail_start:
            raise TimeoutError("lost reply")
        return self.view

    @staticmethod
    def challenge(point):
        return uid(), point, time.monotonic_ns() + 1_000_000_000

    def decide(self, i, generation, challenge, allow, deadline):
        self.record((challenge[1], allow))
        assert generation == self.generation and challenge == self.view.challenge
        if allow:
            assert time.monotonic_ns() < deadline <= challenge[2]
        else:
            assert deadline is None
        if allow and challenge[1] == "ADMISSION":
            self.view = CaptureView(i.request_id, "WAITING_AUTHORITY", challenge=self.challenge("BEFORE_EXPOSURE"))
        else:
            self.activity = "IDLE"
            self.view = CaptureView(i.request_id, "COMPLETED" if allow else "CANCELLED",
                                    receipt={"frame_id": uid()} if allow else None)
        return self.view

    def query(self, rid, generation):
        self.record("query")
        assert generation == self.generation
        if self.query_gate is not None:
            assert self.query_gate.wait(2)
        return self.view if self.view and self.view.request_id == rid else CaptureView(rid, "NOT_FOUND")

    def close(self):
        self.record("close")


class GatewayTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.bridge = Bridge()
        path = Path.home().resolve() / "yorik-vision-gateway-test" / "worker.sock"
        self.gateway = CaptureGateway(path, media_root=path.parent / "storage", bridge_factory=lambda _: self.bridge)
        self.authority = True
        self.power = True
        self.network = True
        self.probe = AsyncMock(return_value=True)

    async def asyncTearDown(self):
        if self.bridge.query_gate:
            self.bridge.query_gate.set()
        await self.gateway.close()

    def submit(self, i):
        return self.gateway.submit(i, lambda: self.authority, lambda: self.power, lambda: self.network, self.probe)

    async def finish(self, i):
        await until(lambda: not self.gateway._active())
        return await self.gateway.query(i.request_id)

    async def test_disabled_and_mismatched_storage(self):
        for gateway in (CaptureGateway(), CaptureGateway(self.gateway.path, media_root="/tmp/wrong")):
            i = intent()
            self.assertEqual(gateway.submit(i, lambda: True, lambda: True, lambda: True, self.probe).state, "REJECTED")
            self.assertEqual(await gateway.conflict_probe(), not gateway.enabled)
            await gateway.close()
        self.assertEqual(self.bridge.calls, [])

    async def test_reserved_before_network_wait_and_duplicate(self):
        blocked = asyncio.Event()
        self.probe.side_effect = blocked.wait
        i = intent()
        self.assertEqual(self.submit(i).state, "RECEIVED")
        self.assertEqual(self.submit(i).state, "RECEIVED")
        self.assertEqual(self.submit(intent()).state, "BUSY")
        self.assertFalse(await self.gateway.conflict_probe())
        self.assertFalse(self.gateway.conflict_current())
        self.assertEqual(self.bridge.calls, [])
        blocked.set()
        view = await self.finish(i)
        self.assertEqual(view.state, "COMPLETED")
        self.assertEqual(self.submit(i), view)
        self.assertEqual(self.bridge.calls.count("start"), 1)
        self.assertIn(("ADMISSION", True), self.bridge.calls)
        self.assertIn(("BEFORE_EXPOSURE", True), self.bridge.calls)
        self.assertNotIn("challenge", view.public())
        self.assertTrue(await self.gateway.conflict_probe())

    async def test_revocation_after_first_checkpoint(self):
        self.bridge.query_gate = Event()
        i = intent()
        self.submit(i)
        await until(lambda: ("ADMISSION", True) in self.bridge.calls)
        self.authority = False
        self.bridge.query_gate.set()
        self.assertEqual((await self.finish(i)).state, "CANCELLED")
        self.assertIn(("BEFORE_EXPOSURE", False), self.bridge.calls)
        self.assertNotIn(("BEFORE_EXPOSURE", True), self.bridge.calls)

    async def test_pre_admission_conflicts(self):
        self.power = False
        self.assertEqual(self.submit(intent()).error_code, "COMMAND_CONFLICT")
        self.power = True
        self.network = False
        self.assertEqual(self.submit(intent()).error_code, "COMMAND_CONFLICT")
        self.network = True
        self.probe.return_value = False
        i = intent()
        self.submit(i)
        self.assertEqual((await self.finish(i)).error_code, "COMMAND_CONFLICT")
        self.assertEqual(self.bridge.calls, [])

    async def test_activity_and_stale_observation_fail_closed(self):
        for state in ("ACTIVE", "UNSETTLED", None):
            self.bridge.activity = state
            self.assertFalse(await self.gateway.conflict_probe())
        self.bridge.activity = "IDLE"
        self.bridge.stale = True
        self.assertFalse(await self.gateway.conflict_probe())
        self.bridge.stale = False
        self.assertTrue(await self.gateway.conflict_probe())

    @expected_logs("app.gateways.capture_gateway", ("WARNING", "Capture handoff failed: TimeoutError"))
    async def test_lost_start_response_no_retry_not_found_not_clear(self):
        self.bridge.fail_start = True
        i = intent()
        self.submit(i)
        await until(lambda: not self.gateway._active())
        self.assertEqual(self.gateway._latest.state, "OUTCOME_UNKNOWN")
        self.bridge.view = None
        self.bridge.activity = "IDLE"
        self.assertEqual((await self.gateway.query(i.request_id)).state, "OUTCOME_UNKNOWN")
        self.assertFalse(await self.gateway.conflict_probe())
        self.assertEqual(self.submit(intent()).state, "BUSY")
        self.bridge.view = CaptureView(i.request_id, "COMPLETED", receipt={"frame_id": uid()})
        self.assertEqual((await self.gateway.query(i.request_id)).state, "COMPLETED")
        self.assertTrue(await self.gateway.conflict_probe())
        self.assertEqual(self.bridge.calls.count("start"), 1)

    async def test_close_retires_authority_and_transport(self):
        self.bridge.query_gate = Event()
        i = intent()
        self.submit(i)
        await until(lambda: "query" in self.bridge.calls)
        close = asyncio.create_task(self.gateway.close())
        await asyncio.sleep(.01)
        self.assertFalse(close.done())
        self.bridge.query_gate.set()
        await close
        self.assertNotIn(("BEFORE_EXPOSURE", True), self.bridge.calls)
        self.assertEqual(self.bridge.calls[-1], "close")

    def test_exact_intent_schema(self):
        data = {"command_id": "camera.capture", "request_id": uid(), "generation": uid(),
                "lease_id": uid(), "camera_id": "CAM01", "preset_id": "L09_BENCH", "preset_revision": 1}
        self.assertEqual(intent_from(data, "TRUSTED").scope, "TRUSTED")
        for extra in ({"scope": "FORGED"}, {"preset_revision": True}, {"command_id": "motion.start"}):
            self.assertIsNone(intent_from({**data, **extra}, "TRUSTED"))


class StatusRouteTests(unittest.IsolatedAsyncioTestCase):
    async def test_authorized_read_only_and_revoked_session(self):
        import ipaddress
        import json
        import secrets
        from unittest.mock import patch
        from app import main
        from app.sessions.preview import COOKIE, Role, Session
        from test_state_connection import HOST, ORIGIN
        rid = uid()
        tokens = {role: secrets.token_urlsafe(32) for role in Role}
        sessions = {token: Session(role, time.monotonic() + 60) for role, token in tokens.items()}
        query = AsyncMock(return_value=CaptureView(rid, "COMPLETED", challenge=(uid(), "ADMISSION", 1)))
        async def call(role, method="GET"):
            path = "/api/v1/development/capture/" + rid
            headers = [(b"host", HOST.encode())]
            if role:
                headers.append((b"cookie", f"{COOKIE}={tokens[role]}".encode()))
            scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.4"},
                     "http_version": "1.1", "method": method, "scheme": "https", "path": path,
                     "raw_path": path.encode(), "root_path": "", "query_string": b"", "headers": headers,
                     "client": ("192.168.10.3", 123), "server": ("192.168.10.2", 8000)}
            events = []
            async def receive():
                return {"type": "http.request", "body": b"", "more_body": False}
            async def send(event):
                events.append(event)
            await main.app(scope, receive, send)
            status = next(e["status"] for e in events if e["type"] == "http.response.start")
            body = json.loads(b"".join(e.get("body", b"") for e in events if e["type"] == "http.response.body"))
            return status, body
        with patch.object(main.access, "origin", ORIGIN), patch.object(main.access, "host", HOST, create=True), \
                patch.object(main.access, "network", ipaddress.IPv4Network("192.168.10.0/24"), create=True), \
                patch.object(main.access, "native", type("ReadOnlyNative", (), {"available":True})()), \
                patch.object(main.access, "sessions", sessions), patch.object(main.capture_gateway, "query", query):
            self.assertEqual((await call(None))[0], 401)
            self.assertEqual((await call(Role.OBSERVER))[0], 403)
            self.assertEqual((await call(Role.INSPECTOR, "POST"))[0], 403)
            query.assert_not_awaited()
            for role in (Role.INSPECTOR, Role.DEVELOPER):
                status, body = await call(role)
                self.assertEqual(status, 200)
                self.assertEqual(body["state"], "COMPLETED")
                self.assertNotIn("challenge", body)
            async def replace(_):
                sessions[tokens[Role.INSPECTOR]] = Session(Role.INSPECTOR, time.monotonic() + 60)
                return CaptureView(rid, "COMPLETED")
            query.side_effect = replace
            self.assertEqual((await call(Role.INSPECTOR))[0], 401)


@unittest.skipUnless(all(importlib.util.find_spec(x) for x in ("vision_worker_v1_pb2", "ycl_transport_v1_pb2", "zmq")),
                     "generated Protobuf and PyZMQ required for private IPC test")
class NativeGatewayTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_wire_fake_camera_durable_receipt(self):
        from storage.catalogue import Catalogue
        from vision.bench_capture import L09
        from vision.worker import CameraWorker, serve
        from test_vision_capture_execution import BINDING, FakeProvider
        with tempfile.TemporaryDirectory(prefix="yorik-vision-", dir=Path.home()) as tmp:
            root = Path(tmp)
            data = root / "storage"
            data.mkdir(mode=0o700)
            stop = Event()
            providers = []
            def provider(binding):
                result = FakeProvider(binding)
                providers.append(result)
                return result
            worker = CameraWorker(data, BINDING, stop, provider_factory=provider,
                                  catalogue_factory=lambda p: Catalogue(p, reserve_bytes=0), capture_profile=L09)
            thread = Thread(target=serve, args=(root / "worker.sock", worker))
            gateway = CaptureGateway(root / "worker.sock", media_root=data)
            thread.start()
            try:
                await until(lambda: worker.snapshot().capture_activity == "IDLE")
                i = Intent(uid(), BINDING.camera_id, L09.preset_id, L09.revision, "TEST_BENCH")
                self.assertEqual(gateway.submit(i, lambda: True, lambda: True, lambda: True,
                                                AsyncMock(return_value=True)).state, "RECEIVED")
                await until(lambda: not gateway._active(), timeout=6)
                result = await gateway.query(i.request_id)
                self.assertEqual(result.state, "COMPLETED", result)
                self.assertTrue(result.receipt["original_media_id"])
                self.assertEqual(providers[0].events.count("capture"), 1)
                self.assertTrue(await gateway.conflict_probe())
            finally:
                await gateway.close()
                stop.set()
                thread.join(5)
                self.assertFalse(thread.is_alive())
