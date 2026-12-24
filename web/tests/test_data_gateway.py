"""Gateway unit checks and isolated loopback HTTP smoke (no hardware commands)."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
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
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import build_opener, ProxyHandler, Request

from app.gateways.data_gateway import DataGateway, DataUnavailable, LIVE_IDS, UnknownGroup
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


def computing_sample(total=100, idle=50):
    return {
        "model": "Pi test", "uptime_seconds": 10.1,
        "cpu_times": {"cpu": {"total": total, "idle": idle},
                      "cpu0": {"total": total, "idle": idle}},
        "load_average": [0.2, 0.3, 0.4], "temperature_c": 46.5, "fan_rpm": 0.0,
        "memory": {"total_bytes": 1000,"available_bytes": 600,
                   "swap_total_bytes": 0,"swap_free_bytes": 0},
        "sample_time": "2000-01-01T00:00:00Z",
    }


def by_id(snapshot):
    return {entry["id"]: entry for entry in snapshot["records"]}


class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.samples = [computing_sample(), computing_sample(200, 75)]
        self.calls = {"computing": 0, "storage": 0, "network": 0}
        self.storage = {"total_bytes": 1000, "free_bytes": 700, "used_bytes": 250}
        self.network = {"interfaces": [{"name": "eth0", "state": "down", "ipv4": None, "wireless": False}]}
        self.gateway = DataGateway(
            computing_reader=self.read_computing, storage_reader=self.read_storage,
            network_reader=self.read_network, clock=self.clock.now, wall_clock=self.clock.utc
        )

    def read_computing(self):
        index = min(self.calls["computing"], len(self.samples)-1)
        self.calls["computing"] += 1
        value = self.samples[index]
        if isinstance(value, Exception):
            raise value
        return deepcopy(value)

    def read_storage(self):
        self.calls["storage"] += 1
        return deepcopy(self.storage)

    def read_network(self):
        self.calls["network"] += 1
        return deepcopy(self.network)

    def test_network_profile_quality_and_isolation(self):
        self.network["profile"] = {"active":"standalone","confirmed":"development","phase":"PENDING"}
        records = by_id(self.gateway.snapshot("network"))
        self.assertEqual(records["network.profile"]["value"], self.network["profile"])
        self.assertEqual(records["network.profile"]["source"], "LIVE")
        self.network["profile"]["id"] = "private transaction"
        self.clock.advance(1000)
        records = by_id(self.gateway.snapshot("network"))
        self.assertEqual(records["network.profile"]["validity"], "INVALID")
        self.assertIsNone(records["network.profile"]["value"])
        self.assertEqual(records["network.interfaces"]["validity"], "VALID")
        self.network.pop("profile")
        self.clock.advance(1000)
        self.assertEqual(by_id(self.gateway.snapshot("network"))["network.profile"]["validity"], "UNKNOWN")

    def test_registry_assignments_groups_and_generation(self):
        payload = self.gateway.registry_payload()
        self.assertEqual(len(payload["registry"]["parameters"]), 40)
        self.assertEqual({k for k,v in payload["assignments"].items() if v == "LIVE"}, LIVE_IDS)
        self.assertEqual(list((g["id"],g["interval_ms"],len(g["data_ids"])) for g in payload["groups"]),
                         [("computing",1000,11),("storage",5000,3),("network",1000,2),("test",None,24)])
        self.assertEqual(self.gateway.snapshot("test")["preview_generation"], payload["preview_generation"])
        self.assertEqual(self.gateway.snapshot("test")["registry_revision"], payload["registry"]["registry_revision"])
        self.assertNotEqual(DataGateway().generation, self.gateway.generation)

    def test_cpu_baseline_cache_and_provenance(self):
        first = by_id(self.gateway.snapshot("computing"))
        self.assertEqual(first[CPU]["validity"],"UNINITIALIZED")
        self.assertIsNone(first[CPU]["value"])
        self.assertEqual(first["system.cooling.fan_speed"]["value"],0)
        self.assertIsNone(first["system.cpu.temperature"]["measurement_time"])
        self.assertIsNone(first["system.cpu.temperature"]["age_ms"])
        self.clock.advance(999)
        self.assertEqual(by_id(self.gateway.snapshot("computing"))[CPU]["validity"],"UNINITIALIZED")
        self.assertEqual(self.calls["computing"],1)
        self.clock.advance(1)
        second = by_id(self.gateway.snapshot("computing"))
        self.assertEqual(second[CPU]["value"],75.0)
        self.assertEqual(second[CPU]["provenance"],"CALCULATED")
        self.assertEqual(second["system.cpu.cores"]["value"],{"cpu0":75.0})
        self.assertEqual(second[CPU]["validity"],"VALID")
        self.assertEqual(self.calls["computing"],2)

    def test_shared_cache_concurrent_clients(self):
        with ThreadPoolExecutor(max_workers=8) as executor:
            snapshots = list(executor.map(lambda _: self.gateway.snapshot("computing"), range(24)))
        self.assertEqual(self.calls["computing"],1)
        self.assertTrue(all(by_id(s)[CPU]["validity"]=="UNINITIALIZED" for s in snapshots))

    def test_sequences_track_successful_acquisition_not_publication(self):
        self.assertEqual(self.gateway.snapshot("computing")["sample_sequence"], 1)
        self.assertEqual(self.gateway.snapshot("storage")["sample_sequence"], 1)
        self.clock.advance(999)
        self.assertEqual(self.gateway.snapshot("computing")["sample_sequence"], 1)
        self.clock.advance(1)
        self.assertEqual(self.gateway.snapshot("computing")["sample_sequence"], 2)
        self.samples.append(OSError("source failure"))
        self.clock.advance(1000)
        with self.assertLogs("app.gateways.data_gateway", level="ERROR"):
            with self.assertRaises(DataUnavailable):
                self.gateway.snapshot("computing")
        self.samples.append(computing_sample(300, 150))
        self.clock.advance(1000)
        self.assertEqual(self.gateway.snapshot("computing")["sample_sequence"], 3)
        self.assertEqual(self.gateway.snapshot("storage")["sample_sequence"], 1)
        self.assertEqual(self.gateway.snapshot("test")["sample_sequence"], 1)
        self.clock.advance(10000)
        self.assertEqual(self.gateway.snapshot("test")["sample_sequence"], 1)

    def test_storage_and_network_independent_rates(self):
        self.gateway.snapshot("storage")
        self.gateway.snapshot("network")
        self.clock.advance(1000)
        self.gateway.snapshot("storage")
        self.gateway.snapshot("network")
        self.assertEqual(self.calls,{"computing":0,"storage":1,"network":2})
        self.clock.advance(4000)
        self.gateway.snapshot("storage")
        self.assertEqual(self.calls["storage"],2)
        self.assertEqual(by_id(self.gateway.snapshot("storage"))["system.storage.free"]["value"],700)

    def test_absence_invalid_and_zero_are_distinct(self):
        self.samples[0].update(temperature_c=None, fan_rpm=12.5, load_average=[1,2])
        self.samples[0]["memory"]["available_bytes"]=-1
        observed=by_id(self.gateway.snapshot("computing"))
        for id, validity in (
            ("system.cpu.temperature","UNKNOWN"),("system.cooling.fan_speed","INVALID"),
            ("system.cpu.load_average","INVALID"),("system.memory.available","INVALID")
        ):
            self.assertEqual((observed[id]["validity"],observed[id]["value"],observed[id]["source"]),
                             (validity,None,"LIVE"))
        self.assertEqual(observed["system.memory.swap.total"]["value"],0)
        self.assertEqual(observed["system.memory.swap.total"]["validity"],"VALID")

    def test_cpu_reset_and_invalid_counter_delta(self):
        self.samples.extend([computing_sample(10,5),computing_sample(20,25),computing_sample(30,8)])
        self.gateway.snapshot("computing")
        self.clock.advance(1000)
        self.gateway.snapshot("computing")
        self.clock.advance(1000)
        self.assertEqual(by_id(self.gateway.snapshot("computing"))[CPU]["validity"],"UNINITIALIZED")
        self.clock.advance(1000)
        self.assertEqual(by_id(self.gateway.snapshot("computing"))[CPU]["validity"],"INVALID")
        self.clock.advance(1000)
        self.assertEqual(by_id(self.gateway.snapshot("computing"))[CPU]["validity"],"UNINITIALIZED")

    def test_cpu_impossible_delta_and_new_core(self):
        self.samples[1]=computing_sample(110, 75)  # idle delta > total delta
        self.gateway.snapshot("computing")
        self.clock.advance(1000)
        self.assertEqual(by_id(self.gateway.snapshot("computing"))[CPU]["validity"],"INVALID")
        self.samples.append(computing_sample(210, 100))
        self.clock.advance(1000)
        self.assertEqual(by_id(self.gateway.snapshot("computing"))[CPU]["validity"],"UNINITIALIZED")
        self.samples.append(computing_sample(310, 125))
        self.samples[-1]["cpu_times"]["cpu1"]={"total":100,"idle":20}
        self.clock.advance(1000)
        cores=by_id(self.gateway.snapshot("computing"))["system.cpu.cores"]
        self.assertEqual(cores["value"],{"cpu0":75.0,"cpu1":None})

    def test_semantically_impossible_os_values_invalid(self):
        self.samples[0]["uptime_seconds"]=-1
        self.samples[0]["memory"]["available_bytes"]=2000
        self.storage["free_bytes"]=2000
        c=by_id(self.gateway.snapshot("computing"))
        s=by_id(self.gateway.snapshot("storage"))
        for r in (c["system.uptime"],c["system.memory.available"],s["system.storage.free"]):
            self.assertEqual((r["validity"],r["value"]),("INVALID",None))

    def test_network_nested_validation(self):
        self.network["interfaces"][0]["wireless"]="false"
        r=by_id(self.gateway.snapshot("network"))["network.interfaces"]
        self.assertEqual((r["validity"],r["value"]),("INVALID",None))
        self.network={"interfaces":[]}
        self.clock.advance(1000)
        self.assertEqual(by_id(self.gateway.snapshot("network"))["network.interfaces"]["value"],{"interfaces":[]})

    def test_source_failure_throttled_and_no_test_fallback(self):
        self.samples=[computing_sample(),OSError("test read failure"),computing_sample(300,100)]
        self.gateway.snapshot("computing")
        self.clock.advance(1000)
        with self.assertLogs("app.gateways.data_gateway",level="ERROR"):
            with self.assertRaises(DataUnavailable):
                self.gateway.snapshot("computing")
        with self.assertRaises(DataUnavailable):
            self.gateway.snapshot("computing")
        self.assertEqual(self.calls["computing"],2)
        static=by_id(self.gateway.snapshot("test"))
        self.assertTrue(set(static).isdisjoint(LIVE_IDS))
        self.clock.advance(1000)
        self.assertEqual(by_id(self.gateway.snapshot("computing"))[CPU]["validity"],"UNINITIALIZED")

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
                DataGateway(fixture_path=path)

    def test_unknown_group(self):
        with self.assertRaises(UnknownGroup):
            self.gateway.snapshot("unknown")
        self.assertEqual(sum(self.calls.values()),0)


class GatewayHTTPTests(unittest.TestCase):
    """Actual Uvicorn loopback smoke using existing deps, not HTTPX/TestClient."""
    @classmethod
    def setUpClass(cls):
        import uvicorn
        # Do not reuse the operator's LAN TLS/PIN configuration in a test server.
        with patch.dict(os.environ, {"YORIK_PREVIEW_ORIGIN": ""}):
            from app import main
        cls.main=main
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

    def test_actual_linux_http_samples_and_legacy(self):
        status, registry, headers=self.get("/data/registry")
        self.assertEqual(status,200)
        self.assertEqual(headers["Cache-Control"],"no-store")
        self.assertEqual(len(registry["registry"]["parameters"]),40)
        for group,count in (("computing",11),("storage",3),("network",2),("test",24)):
            status, data, _=self.get("/data/snapshot/"+group)
            self.assertEqual(status,200)
            self.assertEqual(len(data["records"]),count)
            self.assertEqual(data["sample_sequence"],1)
            self.assertEqual(data["preview_generation"],registry["preview_generation"])
            self.assertEqual(data["registry_revision"],registry["registry"]["registry_revision"])
            self.assertTrue(all(r["source"]==("TEST" if group=="test" else "LIVE") for r in data["records"]))
        time.sleep(1.1)
        status,data,_=self.get("/data/snapshot/computing")
        self.assertEqual(status,200)
        self.assertGreaterEqual(data["sample_sequence"],2)
        actual=by_id(data)
        self.assertEqual(actual[CPU]["validity"],"VALID")
        self.assertEqual(actual["system.uptime"]["validity"],"VALID")
        self.assertEqual(actual["system.memory.total"]["validity"],"VALID")
        print("LIVE OS:", {id:actual[id]["value"] for id in (CPU,"system.cpu.temperature","system.cooling.fan_speed","system.memory.total")})
        status,legacy,_=self.get("/computing")
        self.assertEqual((status,legacy["source"]),(200,"LIVE_OS_DEVELOPMENT"))
        self.assertIn("system_storage",legacy)
        status,legacy,_=self.get("/network")
        self.assertEqual((status,legacy["source"]),(200,"LIVE_OS_DEVELOPMENT_NETWORK"))
        self.assertEqual(self.get("/data/snapshot/no_such_group")[0],404)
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
        self.assertEqual(len(raw["payload"]["registry"]["parameters"]), 40)
        self.assertEqual(list(raw["payload"]["assignments"].values()).count("LIVE"), 16)
        self.assertEqual(list(raw["payload"]["assignments"].values()).count("TEST"), 24)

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

    def test_public_session_storage_flag_only_and_shared_cache(self):
        access = self.main.access
        clock = Clock()
        sample = {"total_bytes": 1000, "free_bytes": 700, "used_bytes": 250}
        calls = []
        def read_storage():
            calls.append(1)
            return sample
        gateway = DataGateway(storage_reader=read_storage, clock=clock.now, wall_clock=clock.utc)
        with patch.object(access, "origin", "https://127.0.0.1:443"), \
                patch.object(access, "allows_transport", return_value=True), \
                patch.object(access, "valid_session", return_value=False) as valid, \
                patch.object(self.main, "get_data_gateway", return_value=gateway):
            status, body, headers = self.get("/session")
            self.assertEqual(status, 200)
            self.assertEqual(body, {"state": "AUTH_REQUIRED", "hardware_dispatch": False,
                                    "storage_available": True})
            self.assertEqual(headers["Cache-Control"], "no-store")
            self.assertEqual(self.get("/session")[1], body)
            gateway.snapshot("storage")
            self.assertEqual(len(calls), 1)
            self.assertEqual(self.get("/registry", prefix="/api/v1")[0], 401)
            self.assertEqual(self.get("/data/snapshot/storage")[0], 401)
            for raw in ({"total_bytes": 0, "free_bytes": 0, "used_bytes": 0},
                        {"total_bytes": 1000, "free_bytes": 800, "used_bytes": 300},
                        {"total_bytes": 1000, "free_bytes": None, "used_bytes": 0}):
                sample = raw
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

                for kind, payload, expected_type, interval in (
                    ("state.subscribe", {"group": "storage", "interval_ms": 100}, "state.subscription", 5000),
                    ("state.subscribe", {"group": "test", "interval_ms": None}, "state.subscription", None),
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
                    else:
                        self.assertEqual(received["payload"]["error"]["code"], "UNKNOWN_DATA_GROUP")

                await ws.send(encode_message("state.resync", {"request_id": "loopback-sync"}, stream_id=stream))
                resynced = await next_data()
                self.assertEqual((resynced["type"], resynced["payload"]["group"],
                                  resynced["payload"]["sample_sequence"], resynced["payload"]["request_id"]),
                                 ("state.snapshot", "test", 1, "loopback-sync"))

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
                    base = encode_message("state.unsubscribe", {"group": "test"}, stream_id=hello["stream_id"])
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
                text = encode_message("state.unsubscribe", {"group": "test"}, stream_id=hello["stream_id"])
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

    def test_invalid_gateway_config_does_not_break_legacy(self):
        with patch.object(self.main,"_gateway",None), patch.object(self.main,"_gateway_attempted",False),              patch.object(self.main,"DataGateway",side_effect=ValueError("test fixture error")):
            with self.assertLogs("app.main",level="ERROR"):
                self.assertEqual(self.get("/data/registry")[0],503)
            self.assertEqual(self.get("/data/snapshot/test")[0],503)
            self.assertEqual(self.get("/computing")[0],200)


if __name__ == "__main__":
    unittest.main()
