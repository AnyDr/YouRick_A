"""Gateway unit checks and isolated loopback HTTP smoke (no hardware commands)."""
import asyncio
from datetime import datetime, timedelta, timezone
import json
import ipaddress
import secrets
import os
from pathlib import Path
import socket
import tempfile
from threading import Thread
import time
import unittest
from unittest.mock import patch, Mock
from urllib.error import HTTPError
from urllib.request import build_opener, ProxyHandler, Request

from app.gateways.data_gateway import DataGateway, DataUnavailable, LIVE_IDS, UnknownGroup
from sdh_fixture import FixtureSdh, fixture_gateway
from app.protocol import MAX_STATE_REQUEST_BYTES, REST_TYPES, STATE_SERVER_TYPES, decode_message, encode_message, read_boot_id
from app.sessions.preview import COOKIE, Role, Session


BASE = datetime(2026, 12, 21, 20, tzinfo=timezone.utc)
PREFIX = "/api/v1/development"
CPU = "system.cpu.utilization"


class Clock:
    def __init__(self):
        self.ns = 0

    def now(self):
        return self.ns

    def utc(self):
        return BASE + timedelta(microseconds=self.ns // 1000)

    def advance(self, ms):
        self.ns += ms * 1_000_000


def by_id(snapshot):
    return {entry["id"]: entry for entry in snapshot["records"]}


class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.source = FixtureSdh(clock=self.clock.now, wall_clock=self.clock.utc)
        self.profile = {"active":"standalone","confirmed":"development","phase":"PENDING","status_revision":"1-2-3-4-5"}
        self.source.values["network.profile"] = self.profile
        self.gateway = fixture_gateway(source=self.source, clock=self.clock.now, wall_clock=self.clock.utc)

    def test_production_gateway_never_assigns_or_publishes_fixture(self):
        gateway = DataGateway(sdh_consumer=self.source,
                              clock=self.clock.now, wall_clock=self.clock.utc)
        payload = gateway.registry_payload()
        self.assertEqual(payload["assignments"],
                         {i: "LIVE" if i in LIVE_IDS else None for i in gateway.registry.entries})
        self.assertEqual({group["id"] for group in payload["groups"]},
                         {"computing","identity","safety","storage","storage_capacity","network","network_profile","program","vision","vision_configuration","storage_service","storage_service_capacity","dji_battery","motion_velocity"})
        for available in (True, False):
            self.source.available = available
            with self.assertRaises(UnknownGroup):
                gateway.snapshot("test")
            self.assertTrue(all(r["source"] != "TEST"
                                for r in gateway.snapshot("computing")["records"]))

    def test_motion_groups_use_real_source_contract_and_no_fixture_fallback(self):
        from app.sessions.permissions import observer_group_allowed
        for group, producer, provenance, keys in (
            ("dji_battery", "motion.propulsion.battery", "REPORTED", ["power.battery.dji.soc"]),
            ("motion_velocity", "motion.propulsion.velocity", "CALCULATED",
             ["motion.velocity.x.measured", "motion.velocity.y.measured", "motion.yaw_rate.measured"]),
        ):
            self.assertFalse(observer_group_allowed(group))
            records = self.gateway.snapshot(group)["records"]
            self.assertEqual([r["id"] for r in records], keys)
            self.assertTrue(all(r["source"] == "LIVE" and r["producer"] == producer
                                and r["provenance"] == provenance for r in records))
            self.source.available = False
            self.assertTrue(all(r["validity"] == "SIGNAL_LOST"
                                for r in self.gateway.snapshot(group)["records"]))
            self.source.available = True
        self.assertTrue(set(by_id(self.gateway.snapshot("test"))).isdisjoint(
            {"power.battery.dji.soc", "motion.velocity.x.measured",
             "motion.velocity.y.measured", "motion.yaw_rate.measured"}))

    def test_explicit_source_required(self):
        with self.assertRaisesRegex(ValueError, "Explicit SDH"):
            DataGateway(sdh_consumer=None)
        with self.assertRaises(TypeError):
            DataGateway()

    def test_network_profile_quality_and_isolation(self):
        records = by_id(self.gateway.snapshot("network_profile"))
        self.assertEqual(records["network.profile"]["value"], self.profile)
        self.assertEqual(records["network.profile"]["source"], "LIVE")
        self.source.publish("network.profile", None)
        self.assertEqual(by_id(self.gateway.snapshot("network_profile"))["network.profile"]["validity"], "UNKNOWN")
        self.assertEqual(by_id(self.gateway.snapshot("network"))["network.interfaces"]["validity"], "VALID")
        transition = {**self.profile,"phase":"TRANSITION","active":None}
        self.source.publish("network.profile",transition)
        self.assertEqual(by_id(self.gateway.snapshot("network_profile"))["network.profile"]["value"],transition)
        self.source.available = False
        self.assertEqual(by_id(self.gateway.snapshot("network_profile"))["network.profile"]["validity"], "SIGNAL_LOST")

    def test_registry_assignments_groups_and_generation(self):
        payload = self.gateway.registry_payload()
        self.assertEqual(len(payload["registry"]["parameters"]), 50)
        self.assertEqual({k for k,v in payload["assignments"].items() if v == "LIVE"}, LIVE_IDS)
        self.assertEqual(payload["assignments"]["robot.program.status"],"LIVE")
        self.assertEqual([(g["id"],g["interval_ms"],len(g["data_ids"])) for g in payload["groups"]],
                         [("computing",1000,8),("identity",None,3),("safety",None,1),("storage",5000,2),("storage_capacity",None,1),("network",None,1),("network_profile",None,1),("program",None,1),("vision",None,5),("vision_configuration",None,1),("storage_service",None,1),("storage_service_capacity",5000,1),("dji_battery",1000,1),("motion_velocity",100,3),("test",None,20)])
        self.assertEqual(self.gateway.snapshot("test")["preview_generation"], payload["preview_generation"])
        self.assertEqual(self.gateway.snapshot("test")["registry_revision"], payload["registry"]["registry_revision"])
        self.assertNotEqual(fixture_gateway().generation, self.gateway.generation)

    def test_sequences_follow_sdh_publication_not_http_reads(self):
        first = self.gateway.snapshot("computing")
        self.assertEqual(first["sample_sequence"], 1)
        self.clock.advance(999)
        self.assertEqual(self.gateway.snapshot("computing")["sample_sequence"], 1)
        self.clock.advance(1)
        self.assertEqual(self.gateway.snapshot("computing")["sample_sequence"], 2)
        self.assertEqual(self.gateway.snapshot("test")["sample_sequence"], 1)

    def test_fixture_static_and_reject_overlap(self):
        first = by_id(self.gateway.snapshot("test"))
        self.clock.advance(99999)
        second = by_id(self.gateway.snapshot("test"))
        self.assertEqual({k:r["value"] for k,r in first.items()},{k:r["value"] for k,r in second.items()})
        self.assertTrue(all(r["validity"] == "VALID" and r["source"]=="TEST" and r["measurement_time"] is None
                            for r in second.values()))
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"fixture.json"
            path.write_text(json.dumps({"schema_version":1,"values":{"system.cpu.temperature":20}}))
            with self.assertRaisesRegex(ValueError,"assigned LIVE"):
                fixture_gateway(fixture_path=path)

    def test_unknown_group(self):
        with self.assertRaises(UnknownGroup):
            self.gateway.snapshot("unknown")


class GatewayHTTPTests(unittest.TestCase):
    """Actual Uvicorn loopback smoke using existing deps, not HTTPX/TestClient."""
    @classmethod
    def setUpClass(cls):
        import uvicorn
        # Do not reuse the operator's LAN TLS/PIN configuration in a test server.
        with patch.dict(os.environ, {"YORIK_PREVIEW_ORIGIN": ""}):
            from app import main
        cls.main=main
        # The real HTTP/WSS app uses only the explicit synthetic SDH reader in
        # this isolated test server. Native IPC is covered by accept_sdh_web.
        main.close_data_gateway()
        factory = patch("app.gateways.sdh_consumer.configured_consumer", side_effect=lambda *_: FixtureSdh())
        factory.start()
        cls.addClassCleanup(factory.stop)
        cls.addClassCleanup(main.close_data_gateway)
        cls.socket=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
        cls.socket.bind(("127.0.0.1",0))
        cls.port=cls.socket.getsockname()[1]
        cls.server=uvicorn.Server(uvicorn.Config(main.app, host="127.0.0.1",port=cls.port,
                                               log_level="error", lifespan="off", ws="auto",
                                               ws_max_size=MAX_STATE_REQUEST_BYTES, ws_per_message_deflate=False,
                                               limit_concurrency=32))
        cls.thread=Thread(target=cls.server.run,kwargs={"sockets":[cls.socket]},daemon=True)
        cls.thread.start()
        deadline=time.monotonic()+5
        while not cls.server.started and cls.thread.is_alive() and time.monotonic()<deadline:
            time.sleep(.02)
        if not cls.server.started:
            cls.server.should_exit=True
            cls.thread.join(timeout=5)
            cls.socket.close()
            raise RuntimeError("Loopback HTTP test server failed to start")
        cls.opener=build_opener(ProxyHandler({}))

    @classmethod
    def tearDownClass(cls):
        cls.server.should_exit=True
        cls.thread.join(timeout=5)
        cls.socket.close()
        if cls.thread.is_alive():
            raise RuntimeError("Loopback test server failed to stop")

    def get(self,path,method="GET",*,prefix=PREFIX,headers=None):
        req=Request(f"http://127.0.0.1:{self.port}{prefix}{path}",method=method,headers=headers or {})
        try:
            with self.opener.open(req,timeout=5) as response:
                return response.status,json.load(response),response.headers
        except HTTPError as error:
            with error:
                return error.code,json.load(error),error.headers

    def test_actual_loopback_http_sdh_samples_and_removed_os_routes(self):
        status, registry, headers=self.get("/data/registry")
        self.assertEqual(status,200)
        self.assertEqual(headers["Cache-Control"],"no-store")
        self.assertEqual(len(registry["registry"]["parameters"]),50)
        for group,count in (("computing",8),("identity",3),("safety",1),("storage",2),("storage_capacity",1),("network",1),("network_profile",1)):
            status, data, _=self.get("/data/snapshot/"+group)
            self.assertEqual(status,200)
            self.assertEqual(len(data["records"]),count)
            self.assertEqual(data["sample_sequence"],1)
            self.assertEqual(data["preview_generation"],registry["preview_generation"])
            self.assertEqual(data["registry_revision"],registry["registry"]["registry_revision"])
            self.assertTrue(all(r["source"]=="LIVE" for r in data["records"]))
        time.sleep(1.1)
        status,data,_=self.get("/data/snapshot/computing")
        self.assertEqual(status,200)
        self.assertGreaterEqual(data["sample_sequence"],2)
        actual=by_id(data)
        self.assertEqual(actual[CPU]["validity"],"VALID")
        self.assertEqual(actual["system.uptime"]["validity"],"VALID")
        self.assertEqual(by_id(self.get("/data/snapshot/identity")[1])["system.memory.total"]["validity"],"VALID")
        self.assertEqual(actual[CPU]["value"], 33.5)
        self.assertEqual(actual["system.cpu.temperature"]["producer"], "system.monitor.computing")
        self.assertEqual(self.get("/computing")[0],404)
        self.assertEqual(self.get("/network")[0],404)
        self.assertEqual(self.get("/data/snapshot/no_such_group")[0],404)
        self.assertEqual(self.get("/data/snapshot/test")[0],404)
        self.assertEqual(self.get("/data/registry","POST")[0],403)

    def test_versioned_info_is_minimal_and_independent_of_gateway(self):
        with patch.object(self.main, "get_data_gateway", side_effect=AssertionError("Info accessed Gateway")):
            status, body, headers = self.get("/info", prefix="/api/v1")
            self.assertEqual(status, 200)
            self.assertEqual(headers["Cache-Control"], "no-store")
            self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
            self.assertEqual(headers["X-Frame-Options"], "DENY")
            self.assertEqual(headers.get_content_type(), "application/json")
            self.assertEqual(decode_message(json.dumps(body), allowed_types=REST_TYPES), {
                "version": "1.0", "type": "rest.info",
                "payload": {"robot_id": None, "boot_id": read_boot_id(), "backend_version": self.main.BACKEND_VERSION,
                            "mode": "DEVELOPMENT", "hardware_dispatch": False},
            })
        with patch.object(self.main, "read_boot_id", return_value=None):
            self.assertIsNone(self.get("/info", prefix="/api/v1")[1]["payload"]["boot_id"])

    def test_versioned_registry_identical_to_legacy(self):
        status, body, headers = self.get("/registry", prefix="/api/v1")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(headers.get_content_type(), "application/json")
        raw = decode_message(json.dumps(body), allowed_types=REST_TYPES)
        self.assertEqual(raw["type"], "rest.registry")
        legacy_status, legacy, _ = self.get("/data/registry")
        self.assertEqual(legacy_status, 200)
        self.assertEqual(raw["payload"], legacy)
        self.assertEqual(len(raw["payload"]["registry"]["parameters"]), 50)
        self.assertEqual(list(raw["payload"]["assignments"].values()).count("LIVE"), 30)
        self.assertEqual(list(raw["payload"]["assignments"].values()).count("TEST"), 0)
        self.assertEqual(list(raw["payload"]["assignments"].values()).count(None), 20)

    def test_versioned_routes_require_authorized_transport(self):
        access = self.main.access
        # The real LAN guard rejects plain HTTP even when the source is inside
        # the configured network; no PIN, TLS config or actual session is used.
        with patch.object(access, "origin", "https://127.0.0.1:443"), \
                patch.object(access, "network", ipaddress.IPv4Network("127.0.0.0/8"), create=True), \
                patch.object(access, "host", "127.0.0.1:443", create=True):
            for path in ("/info", "/registry"):
                status, body, headers = self.get(path, prefix="/api/v1")
                self.assertEqual(status, 403)
                self.assertEqual(body["error"]["code"], "FORBIDDEN")
                self.assertEqual(headers["Cache-Control"], "no-store")

    def test_versioned_info_public_registry_session_required(self):
        access = self.main.access
        token = secrets.token_urlsafe(32)
        # Isolate access decision from TLS; exercise real cookie/expiry logic.
        with patch.object(access, "origin", "https://127.0.0.1:443"), \
                patch.object(access, "allows_transport", return_value=True), \
                patch.object(access, "native", Mock(available=True)), \
                patch.object(access, "sessions", {token: Session(Role.INSPECTOR, time.monotonic() + 60)}):
            self.assertEqual(self.get("/info", prefix="/api/v1")[0], 200)
            status, body, headers = self.get("/registry", prefix="/api/v1")
            self.assertEqual(status, 401)
            self.assertEqual(body["error"]["code"], "AUTH_REQUIRED")
            self.assertEqual(headers["Cache-Control"], "no-store")
            self.assertNotIn("payload", body)
            headers = {"Cookie": f"{COOKIE}={token}"}
            self.assertEqual(self.get("/registry", prefix="/api/v1", headers=headers)[0], 200)
            access.sessions[token] = Session(Role.INSPECTOR, time.monotonic() - 1)
            self.assertEqual(self.get("/registry", prefix="/api/v1", headers=headers)[0], 401)
            access.sessions.pop(token)
            self.assertEqual(self.get("/registry", prefix="/api/v1", headers=headers)[0], 401)
            self.assertEqual(self.get("/data/registry")[1]["state"], "AUTH_REQUIRED")

    def test_public_session_coarse_flags_only_and_shared_cache(self):
        access = self.main.access
        clock = Clock()
        source = FixtureSdh(clock=clock.now, wall_clock=clock.utc)
        gateway = fixture_gateway(source=source, clock=clock.now, wall_clock=clock.utc)
        with patch.object(access, "origin", "https://127.0.0.1:443"), \
                patch.object(access, "allows_transport", return_value=True), \
                patch.object(access, "valid_session", return_value=False) as valid, \
                patch.object(self.main, "get_data_gateway", return_value=gateway):
            status, body, headers = self.get("/session")
            self.assertEqual(status, 200)
            self.assertEqual(body, {"state": "AUTH_REQUIRED", "hardware_dispatch": False,
                                    "storage_available": True, "camera_availability":{"inspection":"UNKNOWN","course":"UNKNOWN","ready":None}})
            self.assertEqual(headers["Cache-Control"], "no-store")
            self.assertEqual(self.get("/session")[1], body)
            self.assertEqual(gateway.snapshot("storage")["sample_sequence"], 1)
            source.publish("camera.cam01.status",{"state":"READY","owns_device":True,"model":"private-sensor"})
            self.assertEqual(self.get("/session")[1]["camera_availability"],{"inspection":"PARTIAL","course":"UNKNOWN","ready":1})
            self.assertNotIn("private-sensor",str(self.get("/session")[1]))
            self.assertEqual(self.get("/registry", prefix="/api/v1")[0], 401)
            self.assertEqual(self.get("/data/snapshot/storage")[0], 401)
            for raw in ({"total_bytes": 0, "free_bytes": 0, "used_bytes": 0},
                        {"total_bytes": 1000, "free_bytes": 800, "used_bytes": 300},
                        {"total_bytes": 1000, "free_bytes": None, "used_bytes": 0}):
                source.values.update({"system.storage.total": raw["total_bytes"],
                                      "system.storage.free": raw["free_bytes"],
                                      "system.storage.used": raw["used_bytes"]})
                clock.advance(5000)
                self.assertIs(self.get("/session")[1]["storage_available"], False)
            valid.return_value = True
            self.assertEqual(self.get("/session")[1],
                             {"state": "AUTHENTICATED", "hardware_dispatch": False})

    def test_public_storage_timeout_single_flight_and_recovery(self):
        from threading import Event
        release = Event()
        started = Event()
        calls = []
        def slow():
            calls.append(1)
            started.set()
            release.wait(5)
            return True
        async def scenario():
            with patch.object(self.main, "_public_storage_task", None), \
                    patch.object(self.main, "_storage_available", side_effect=slow):
                try:
                    results = await asyncio.gather(*[self.main.public_storage_available() for _ in range(5)])
                    self.assertTrue(started.is_set())
                    self.assertEqual(results, [None] * 5)
                    self.assertIsNone(await self.main.public_storage_available())
                    self.assertEqual(len(calls), 1)
                    release.set()
                    self.assertTrue(await self.main._public_storage_task)
                    self.assertTrue(await self.main.public_storage_available())
                finally:
                    release.set()
        asyncio.run(scenario())

    def test_versioned_routes_read_only_and_error_shape(self):
        for path in ("/info", "/registry"):
            for method in ("POST", "PUT", "DELETE"):
                status, body, _ = self.get(path, method, prefix="/api/v1")
                self.assertEqual(status, 403)
                self.assertEqual(body["error"]["code"], "FORBIDDEN")
        self.assertEqual(self.get("/data/registry", "POST")[1]["state"], "FORBIDDEN")
        with patch.object(self.main, "get_data_gateway", side_effect=DataUnavailable("private detail")):
            status, body, _ = self.get("/registry", prefix="/api/v1")
            self.assertEqual(status, 503)
            self.assertEqual(body, {"error": {"code": "DATA_UNAVAILABLE", "message": "Data unavailable"}})
            self.assertEqual(self.get("/info", prefix="/api/v1")[0], 200)
        with patch.object(self.main, "encode_message", side_effect=self.main.ProtocolError(self.main.ErrorCode.INVALID_MESSAGE)):
            with self.assertLogs("app.main", level="ERROR"):
                self.assertEqual(self.get("/registry", prefix="/api/v1")[0], 503)

    def test_actual_loopback_websocket_hello_and_origin_guard(self):
        import websockets
        from websockets.exceptions import InvalidHandshake

        async def run():
            uri = f"ws://127.0.0.1:{self.port}/ws/v1/state"
            origin = f"http://127.0.0.1:{self.port}"
            for rejected_origin in (None, "http://evil.test"):
                with self.assertRaises(InvalidHandshake):
                    async with websockets.connect(uri, origin=rejected_origin, proxy=None, open_timeout=3):
                        self.fail("Forbidden Origin upgraded")
            async with websockets.connect(uri, origin=origin, proxy=None, open_timeout=3) as ws:
                hello = decode_message(await asyncio.wait_for(ws.recv(), 3), allowed_types=STATE_SERVER_TYPES)
                self.assertEqual((hello["type"], hello["seq"]), ("state.hello", 1))
                self.assertEqual(hello["payload"]["boot_id"], read_boot_id())
                self.assertFalse(hello["payload"]["hardware_dispatch"])
                heartbeat = decode_message(await asyncio.wait_for(ws.recv(), 3), allowed_types=STATE_SERVER_TYPES)
                self.assertEqual((heartbeat["type"], heartbeat["seq"], heartbeat["stream_id"], heartbeat["payload"]),
                                 ("state.heartbeat", 2, hello["stream_id"], {}))
                with self.assertRaises(InvalidHandshake):
                    async with websockets.connect(uri, origin=origin, proxy=None, open_timeout=3):
                        self.fail("Duplicate local session upgraded")
            # Closing the connection releases the only local admission.
            deadline = asyncio.get_running_loop().time() + 3
            while self.main.state_connections.active_count and asyncio.get_running_loop().time() < deadline:
                await asyncio.sleep(.01)
            self.assertEqual(self.main.state_connections.active_count, 0)
            async with websockets.connect(uri, origin=origin, proxy=None, open_timeout=3) as ws:
                second = decode_message(await asyncio.wait_for(ws.recv(), 3), allowed_types=STATE_SERVER_TYPES)
                self.assertNotEqual(second["stream_id"], hello["stream_id"])

        asyncio.run(run())

    def test_actual_loopback_websocket_subscription_roundtrip(self):
        import websockets

        async def run():
            uri = f"ws://127.0.0.1:{self.port}/ws/v1/state"
            origin = f"http://127.0.0.1:{self.port}"
            # Previous loopback test may be finishing its close handshake.
            deadline = asyncio.get_running_loop().time() + 3
            while self.main.state_connections.active_count and asyncio.get_running_loop().time() < deadline:
                await asyncio.sleep(.01)
            self.assertEqual(self.main.state_connections.active_count, 0)
            async with websockets.connect(uri, origin=origin, proxy=None, open_timeout=3) as ws:
                hello = decode_message(await asyncio.wait_for(ws.recv(), 3), allowed_types=STATE_SERVER_TYPES)
                stream = hello["stream_id"]
                seq = 1

                async def next_data():
                    nonlocal seq
                    deadline = asyncio.get_running_loop().time() + 4
                    while True:
                        received = decode_message(await asyncio.wait_for(ws.recv(),
                                                  max(0, deadline - asyncio.get_running_loop().time())),
                                                  allowed_types=STATE_SERVER_TYPES)
                        seq += 1
                        self.assertEqual((received["seq"], received["stream_id"]), (seq, stream))
                        if received["type"] != "state.heartbeat":
                            return received
                        self.assertEqual(received["payload"], {})

                network_sequence = None
                for kind, payload, expected_type, interval in (
                    ("state.subscribe", {"group": "storage", "interval_ms": 100}, "state.subscription", 5000),
                    ("state.subscribe", {"group": "network", "interval_ms": None}, "state.subscription", None),
                    ("state.subscribe", {"group": "test", "interval_ms": None}, "state.error", None),
                    ("state.unsubscribe", {"group": "storage"}, "state.subscription", None),
                    ("state.subscribe", {"group": "unknown", "interval_ms": 100}, "state.error", None),
                ):
                    await ws.send(encode_message(kind, payload, stream_id=stream))
                    received = await next_data()
                    self.assertEqual((received["type"], received["seq"], received["stream_id"]),
                                     (expected_type, seq, stream))
                    if expected_type == "state.subscription":
                        self.assertEqual(received["payload"]["interval_ms"], interval)
                        if kind == "state.subscribe":
                            snapshot = await next_data()
                            self.assertEqual((snapshot["type"], snapshot["seq"], snapshot["payload"]["group"]),
                                             ("state.snapshot", seq, payload["group"]))
                            if payload["group"] == "network":
                                network_sequence = snapshot["payload"]["sample_sequence"]
                    else:
                        self.assertEqual(received["payload"]["error"]["code"], "UNKNOWN_DATA_GROUP")

                await ws.send(encode_message("state.resync", {"request_id": "loopback-sync"}, stream_id=stream))
                resynced = await next_data()
                self.assertEqual((resynced["type"], resynced["payload"]["group"],
                                  resynced["payload"]["request_id"]),
                                 ("state.snapshot", "network", "loopback-sync"))
                self.assertGreaterEqual(resynced["payload"]["sample_sequence"], network_sequence)

        asyncio.run(run())

    def test_actual_loopback_websocket_message_size_and_fragmentation(self):
        import websockets
        from websockets.exceptions import ConnectionClosedError

        async def vacant():
            deadline = asyncio.get_running_loop().time() + 3
            while self.main.state_connections.active_count and asyncio.get_running_loop().time() < deadline:
                await asyncio.sleep(.01)
            self.assertEqual(self.main.state_connections.active_count, 0)

        async def run():
            uri = f"ws://127.0.0.1:{self.port}/ws/v1/state"
            origin = f"http://127.0.0.1:{self.port}"
            for fragmented in (False, True):
                await vacant()
                async with websockets.connect(uri, origin=origin, proxy=None, open_timeout=3) as ws:
                    hello = decode_message(await asyncio.wait_for(ws.recv(), 3), allowed_types=STATE_SERVER_TYPES)
                    self.assertIsNone(ws.response.headers.get("Sec-WebSocket-Extensions"))
                    base = encode_message("state.unsubscribe", {"group": "network"}, stream_id=hello["stream_id"])
                    exact = base + " " * (MAX_STATE_REQUEST_BYTES - len(base.encode("utf-8")))
                    await ws.send([exact[:2000], exact[2000:]] if fragmented else exact)
                    reply = decode_message(await asyncio.wait_for(ws.recv(), 3), allowed_types=STATE_SERVER_TYPES)
                    self.assertEqual(reply["type"], "state.subscription")
                    too_large = exact + " "
                    with self.assertRaises(ConnectionClosedError) as error:
                        await ws.send([too_large[:2000], too_large[2000:]] if fragmented else too_large)
                        await asyncio.wait_for(ws.recv(), 3)
                    self.assertEqual(error.exception.rcvd.code, 1009)
            await vacant()
        asyncio.run(run())
        self.assertEqual(self.get("/data/registry")[0], 200)

    def test_actual_loopback_websocket_flood_closes_and_releases(self):
        import websockets
        from websockets.exceptions import ConnectionClosed

        async def run():
            uri = f"ws://127.0.0.1:{self.port}/ws/v1/state"
            origin = f"http://127.0.0.1:{self.port}"
            deadline = asyncio.get_running_loop().time() + 3
            while self.main.state_connections.active_count and asyncio.get_running_loop().time() < deadline:
                await asyncio.sleep(.01)
            self.assertEqual(self.main.state_connections.active_count, 0)
            async with websockets.connect(uri, origin=origin, proxy=None, open_timeout=3) as ws:
                hello = decode_message(await asyncio.wait_for(ws.recv(), 3), allowed_types=STATE_SERVER_TYPES)
                text = encode_message("state.unsubscribe", {"group": "network"}, stream_id=hello["stream_id"])
                try:
                    for _ in range(100):
                        await ws.send(text)
                except ConnectionClosed:
                    pass
                acks = 0
                error_count = 0
                with self.assertRaises(ConnectionClosed) as closed:
                    while True:
                        msg = decode_message(await asyncio.wait_for(ws.recv(), 3), allowed_types=STATE_SERVER_TYPES)
                        if msg["type"] == "state.subscription":
                            acks += 1
                        elif msg["type"] == "state.error":
                            self.assertEqual(msg["payload"]["error"]["code"], "RATE_LIMITED")
                            error_count += 1
                self.assertEqual(closed.exception.rcvd.code, 1008)
                self.assertEqual(acks, 20)
                self.assertEqual(error_count, 1)
            deadline = asyncio.get_running_loop().time() + 3
            while self.main.state_connections.active_count and asyncio.get_running_loop().time() < deadline:
                await asyncio.sleep(.01)
            self.assertEqual(self.main.state_connections.active_count, 0)
            async with websockets.connect(uri, origin=origin, proxy=None, open_timeout=3) as ws:
                hello2 = decode_message(await asyncio.wait_for(ws.recv(), 3), allowed_types=STATE_SERVER_TYPES)
                self.assertNotEqual(hello2["stream_id"], hello["stream_id"])
        asyncio.run(run())
        self.assertEqual(self.get("/data/registry")[0], 200)

    def test_existing_auth_guard_applies_to_new_routes(self):
        # Exercise the actual middleware decision without provisioning or using any PIN.
        access=self.main.access
        with patch.object(access,"origin","https://127.0.0.1:443"),              patch.object(access,"allows_transport",return_value=True),              patch.object(access,"valid_session",return_value=False):
            self.assertEqual(self.get("/data/registry")[0],401)
            self.assertEqual(self.get("/data/snapshot/test")[0],401)
        with patch.object(access,"origin","https://127.0.0.1:443"),              patch.object(access,"allows_transport",return_value=True),              patch.object(access,"valid_session",return_value=True), patch.object(access,"role",return_value=Role.INSPECTOR):
            self.assertEqual(self.get("/data/registry")[0],200)

    def test_invalid_gateway_config_fails_closed_without_stopping_info(self):
        with patch.object(self.main,"_gateway",None), patch.object(self.main,"_gateway_attempted",False),              patch.object(self.main,"DataGateway",side_effect=ValueError("test fixture error")):
            with self.assertLogs("app.main",level="ERROR"):
                self.assertEqual(self.get("/data/registry")[0],503)
            self.assertEqual(self.get("/data/snapshot/test")[0],503)
            self.assertEqual(self.get("/computing")[0],404)
            self.assertEqual(self.get("/info", prefix="/api/v1")[0],200)


if __name__ == "__main__":
    unittest.main()
