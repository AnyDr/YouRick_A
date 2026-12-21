"""Gateway unit checks and isolated loopback HTTP smoke (no hardware commands)."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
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

    def test_registry_assignments_groups_and_generation(self):
        payload = self.gateway.registry_payload()
        self.assertEqual(len(payload["registry"]["parameters"]), 39)
        self.assertEqual({k for k,v in payload["assignments"].items() if v == "LIVE"}, LIVE_IDS)
        self.assertEqual(list((g["id"],g["interval_ms"],len(g["data_ids"])) for g in payload["groups"]),
                         [("computing",1000,11),("storage",5000,3),("network",1000,1),("test",None,24)])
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
                                               log_level="error", lifespan="off"))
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

    def get(self,path,method="GET"):
        req=Request(f"http://127.0.0.1:{self.port}{PREFIX}{path}",method=method)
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
        self.assertEqual(len(registry["registry"]["parameters"]),39)
        for group,count in (("computing",11),("storage",3),("network",1),("test",24)):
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

    def test_existing_auth_guard_applies_to_new_routes(self):
        # Exercise the actual middleware decision without provisioning or using any PIN.
        access=self.main.access
        with patch.object(access,"origin","https://127.0.0.1:443"),              patch.object(access,"allows_transport",return_value=True),              patch.object(access,"valid_session",return_value=False):
            self.assertEqual(self.get("/data/registry")[0],401)
            self.assertEqual(self.get("/data/snapshot/test")[0],401)
        with patch.object(access,"origin","https://127.0.0.1:443"),              patch.object(access,"allows_transport",return_value=True),              patch.object(access,"valid_session",return_value=True):
            self.assertEqual(self.get("/data/registry")[0],200)

    def test_invalid_gateway_config_does_not_break_legacy(self):
        with patch.object(self.main,"_gateway",None), patch.object(self.main,"_gateway_attempted",False),              patch.object(self.main,"DataGateway",side_effect=ValueError("test fixture error")):
            with self.assertLogs("app.main",level="ERROR"):
                self.assertEqual(self.get("/data/registry")[0],503)
            self.assertEqual(self.get("/data/snapshot/test")[0],503)
            self.assertEqual(self.get("/computing")[0],200)


if __name__ == "__main__":
    unittest.main()
