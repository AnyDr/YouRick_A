"""SDH gateway projection and fault handling; no deployed service."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Event, current_thread
import time
import os
import unittest
from expected_logs import expected_logs
from unittest.mock import patch

from app.data_registry import load_registry
from app.gateways.data_gateway import DataGateway, DataUnavailable, SDH_PRODUCERS, UnknownGroup
from app.gateways.sdh_consumer import Frame, SdhConsumer, project_snapshot, valid_diagnostic

CPU = "system.cpu.utilization"
PROFILE = "network.profile"
INTERFACES = "network.interfaces"
BASE = "2026-12-26T01:00:00+00:00"


def frame(generation="old", version=1, ns=1_000_000_000, empty=False):
    records = {data_id: {
        "id": data_id, "value": None, "validity": "UNINITIALIZED", "source": None,
        "provenance": None, "producer": None, "measurement_time": None, "received_time": None,
        "publication_time": BASE, "age_ms": None, "received_age_ms": None
    } for data_id in SDH_PRODUCERS}
    if not empty:
        records[CPU].update(value=33.5, validity="VALID", source="LIVE",
                            provenance="CALCULATED", producer=SDH_PRODUCERS[CPU],
                            received_time=BASE, age_ms=200, received_age_ms=100)
        records[INTERFACES].update(value={"interfaces": []}, validity="VALID", source="LIVE",
                                  provenance="REPORTED", producer=SDH_PRODUCERS[INTERFACES],
                                  received_time=BASE, received_age_ms=100)
        records[PROFILE].update(value={"active":"development","confirmed":"development","phase":"STABLE","status_revision":"1-2-3-4-5"}, validity="VALID", source="LIVE",
                                provenance="REPORTED", producer=SDH_PRODUCERS[PROFILE], received_time=BASE, received_age_ms=100)
    return Frame(generation, version, ns, records)


def by_id(body):
    return {r["id"]: r for r in body["records"]}


class Source:
    def __init__(self):
        self.now = 1_000_000_000
        self.frame, self.available = None, False

    def view(self):
        return self.frame, self.available, self.now


class ProjectionTests(unittest.TestCase):
    def setUp(self):
        self.source = Source()
        self.gateway = DataGateway(sdh_consumer=self.source,
            clock=lambda: self.source.now, wall_clock=lambda: datetime.fromisoformat(BASE))

    def test_diagnostic_schema_and_uninitialized_camera_scope(self):
        camera = {"state":"READY","capture_ready":False,"owns_device":True,
                  "preview_state":"STREAMING","model":"imx708","error_code":None,"revision":1}
        self.assertTrue(valid_diagnostic("camera.cam01.status", camera))
        self.assertFalse(valid_diagnostic("camera.cam01.status", {**camera, "device_path":"/dev/test"}))
        self.assertFalse(valid_diagnostic("camera.cam01.status", {**camera, "revision":True}))
        storage = {"state":"READY","writer_ready":True,"writable":None,"unresolved_count":0,
                   "capacity_state":"NORMAL","error_code":None,"revision":1}
        self.assertTrue(valid_diagnostic("storage.service.status", storage))
        self.assertFalse(valid_diagnostic("storage.service.status", {**storage,"state":"FAILED"}))
        capacity = {"total_bytes":1000,"free_bytes":300,"reserved_bytes":50,"reserve_bytes":50,
                    "admissible_bytes":200,"pressure":"NORMAL"}
        self.assertTrue(valid_diagnostic("storage.service.capacity", capacity))
        self.assertFalse(valid_diagnostic("storage.service.capacity", {**capacity,"admissible_bytes":201}))
        self.source.frame, self.source.available = frame(), True
        records = self.gateway.snapshot("vision")["records"]
        self.assertEqual(len(records),5)
        self.assertTrue(all(r["validity"]=="UNINITIALIZED" and r["source"] is None for r in records))
        self.assertEqual(SDH_PRODUCERS["camera.cam05.status"],"vision.video.cam05")

    def test_initial_unavailable_no_fallback(self):
        for group in ("computing", "storage", "program", "network", "network_profile", "identity", "safety", "storage_capacity"):
            with self.assertRaises(DataUnavailable):
                self.gateway.snapshot(group)
        with self.assertRaises(UnknownGroup):
            self.gateway.snapshot("test")

    def test_five_readers_preserve_source_times(self):
        self.source.frame, self.source.available = frame(), True
        self.source.now += 350_000_000
        with ThreadPoolExecutor(max_workers=5) as pool:
            bodies = list(pool.map(lambda _: self.gateway.snapshot("computing"), range(5)))
            networks = list(pool.map(lambda _: self.gateway.snapshot("network"), range(5)))
        self.assertTrue(all(b == bodies[0] for b in bodies))
        self.assertTrue(all(b == networks[0] for b in networks))
        record = by_id(bodies[0])[CPU]
        self.assertEqual((record["age_ms"], record["received_age_ms"]), (550, 450))
        self.assertEqual(record["received_time"], BASE)
        self.assertEqual(record["publication_time"], BASE)
        # Consumers cannot mutate the latest source.
        by_id(networks[0])[INTERFACES]["value"]["interfaces"].append("bad")
        self.assertEqual(by_id(self.gateway.snapshot("network"))[INTERFACES]["value"], {"interfaces":[]})

    def test_group_sample_sequence_ignores_unrelated_versions_and_tracks_source_epoch(self):
        from copy import deepcopy
        self.source.frame, self.source.available = frame(), True
        first = self.gateway.snapshot("computing")
        storage = self.gateway.snapshot("storage")
        records = deepcopy(self.source.frame.records)
        # Another group's observation increments the global SDH version.
        records[INTERFACES]["value"] = {"interfaces": [{"name": "eth0"}]}
        self.source.frame = Frame("old", 2, self.source.now, records)
        self.assertEqual(self.gateway.snapshot("computing")["sample_sequence"], first["sample_sequence"])
        self.assertEqual(self.gateway.snapshot("storage")["sample_sequence"], storage["sample_sequence"])
        # A same-value producer restart must not be hidden by equal receipt
        # timestamps (UTC precision is not the producer identity).
        self.source.frame = Frame("old", 3, self.source.now, records, {CPU: ("fresh-epoch", 1)})
        advanced = self.gateway.snapshot("computing")
        self.assertGreater(advanced["sample_sequence"], first["sample_sequence"])
        self.assertEqual(self.gateway.snapshot("storage")["sample_sequence"], storage["sample_sequence"])
        self.source.frame = Frame("old", 4, self.source.now, records, {CPU: ("fresh-epoch", 1)})
        self.assertEqual(self.gateway.snapshot("computing")["sample_sequence"], advanced["sample_sequence"])

    def test_loss_then_new_generation_empty_then_fresh(self):
        self.source.frame, self.source.available = frame(), True
        before = self.gateway.snapshot("computing")
        self.source.now += 500_000_000
        self.source.available = False
        lost = self.gateway.snapshot("computing")
        self.assertGreater(lost["sample_sequence"], before["sample_sequence"])
        self.assertEqual(by_id(lost)[CPU]["validity"], "SIGNAL_LOST")
        self.assertEqual(by_id(lost)[CPU]["received_time"], BASE)
        self.assertEqual(by_id(lost)[CPU]["value"], 33.5)
        network = by_id(self.gateway.snapshot("network"))
        self.assertEqual(network[INTERFACES]["validity"], "SIGNAL_LOST")
        self.assertEqual(by_id(self.gateway.snapshot("network_profile"))[PROFILE]["validity"], "SIGNAL_LOST")
        self.source.frame = frame("new", 0, self.source.now, empty=True)
        self.source.available = True
        initial = self.gateway.snapshot("computing")
        self.assertGreater(initial["sample_sequence"], lost["sample_sequence"])
        self.assertEqual(initial["preview_generation"], before["preview_generation"])
        self.assertEqual(by_id(initial)[CPU]["validity"], "UNINITIALIZED")
        self.assertIsNone(by_id(initial)[CPU]["value"])
        self.source.frame = frame("new", 1, self.source.now)
        new = self.gateway.snapshot("computing")
        self.assertGreater(new["sample_sequence"], initial["sample_sequence"])
        self.assertEqual(by_id(new)[CPU]["validity"], "VALID")

    def test_observer_empty_live_assignment_not_test_or_private_data(self):
        from app.sessions.permissions import snapshot_view
        from app.sessions.preview import Role
        self.source.frame, self.source.available = frame(empty=True), True
        body = self.gateway.snapshot("computing")
        self.assertTrue(all(r["validity"] == "UNINITIALIZED" for r in
                            snapshot_view(body, Role.OBSERVER)["records"]))
        for key, value in (("source", "TEST"), ("value", 999), ("producer", "private"),
                           ("id", "power.battery.a.voltage"), ("received_time", BASE)):
            bad = self.gateway.snapshot("computing")
            bad["records"][0][key] = value
            with self.assertRaises(DataUnavailable):
                snapshot_view(bad, Role.OBSERVER)
        with self.assertRaises(UnknownGroup):
            self.gateway.snapshot("test")
        # Independently test the authorization boundary with an explicit
        # malformed publication, not a removed production source.
        bad = self.gateway.snapshot("computing")
        bad["group"] = "test"
        with self.assertRaises(DataUnavailable):
            snapshot_view(bad, Role.OBSERVER)

    def test_age_without_new_publication(self):
        initial = frame()
        registry = self.gateway.registry
        self.assertEqual(initial.record(CPU, registry, initial.publication_ns, True)["validity"], "VALID")
        limit = registry.entries[CPU]["freshness_limit_ms"]
        self.assertEqual(initial.record(CPU, registry, initial.publication_ns + limit*1_000_000,
                                        True)["validity"], "STALE")


class ThreadTests(unittest.TestCase):
    def test_watch_ignores_aggregate_publication_and_notifies_source_evidence(self):
        source = SdhConsumer(None, None, max_age_ns=2_500_000_000)
        notifications = []
        program = "robot.program.status"
        remove = source.watch((program,), lambda: notifications.append(True))
        def publish(value, connected=True):
            with source._lock:
                source._frame, source._connected = value, connected
                source._notify_locked()
        first = frame()
        publish(first)
        self.assertEqual(len(notifications), 1)
        unrelated = frame(version=2, ns=2_000_000_000)
        unrelated.records[CPU]["value"] = 42.0
        publish(unrelated)
        self.assertEqual(len(notifications), 1)
        # Construct a separate frame, as the real projector always does.
        from copy import deepcopy
        source_frame = frame(version=3, ns=3_000_000_000)
        source_frame.records[program] = deepcopy(unrelated.records[program])
        source_frame.records[program].update(value={"mode":"MAN"}, validity="VALID", source="LIVE",
            producer=SDH_PRODUCERS[program], provenance="REPORTED", received_time=BASE)
        publish(source_frame)
        self.assertEqual(len(notifications), 2)
        publish(source_frame, False)
        self.assertEqual(len(notifications), 3)
        remove()
        publish(source_frame)
        self.assertEqual(len(notifications), 3)

    @expected_logs("app.gateways.sdh_consumer", ("WARNING", "SDH read unavailable: RuntimeError"))
    def test_single_owner_reconnect_and_bounded_close(self):
        fail = Event()
        clients = []
        retired = Event()

        class Client:
            def __init__(self):
                self.owner = current_thread()
                self.index = len(clients)
                self.closed = False
                clients.append(self)
                if self.index:
                    assert clients[-2].closed

            def check(self):
                assert current_thread() is self.owner and not self.closed

            def sync(self):
                self.check()
                return frame(str(self.index), ns=time.monotonic_ns())

            def poll(self, timeout):
                self.check()
                if self.index == 0 and fail.wait(timeout/1000):
                    raise RuntimeError("simulated failure")
                time.sleep(.02)
                return self.sync()

            def close(self):
                self.check()
                self.closed = True
                if self.index == 0:
                    retired.set()

        source = SdhConsumer(Client, lambda x: x, max_age_ns=2_500_000_000)
        source.start()
        self.addCleanup(source.close)

        def wait(predicate):
            deadline = time.monotonic()+3
            while time.monotonic()<deadline:
                if predicate():
                    return
                time.sleep(.01)
            self.fail("source did not converge")

        wait(lambda: source.view()[1])
        fail.set()
        self.assertTrue(retired.wait(2))
        wait(lambda: source.view()[0].generation == "1" and source.view()[1])
        source.close()
        self.assertTrue(all(c.closed for c in clients))
        self.assertFalse(source.view()[1])
        self.assertTrue(all(c.owner is clients[0].owner for c in clients))


    @expected_logs("app.gateways.sdh_consumer", ("WARNING", "SDH read unavailable: RuntimeError"))
    def test_reconnect_cannot_regress_same_generation(self):
        fail = Event()
        rejected = Event()
        initial = frame("same", 10, time.monotonic_ns())
        clients = []

        class Client:
            def __init__(self):
                self.index = len(clients)
                clients.append(self)

            def sync(self):
                if self.index == 0:
                    return initial
                return frame("same", 9, time.monotonic_ns())

            def poll(self, timeout):
                if fail.wait(timeout/1000):
                    raise RuntimeError("retire reader")
                return initial

            def close(self):
                if self.index:
                    rejected.set()

        source = SdhConsumer(Client, lambda value: value, max_age_ns=2_500_000_000)
        source.start()
        self.addCleanup(source.close)
        deadline = time.monotonic()+2
        while not source.view()[1] and time.monotonic()<deadline:
            time.sleep(.01)
        self.assertTrue(source.view()[1])
        fail.set()
        self.assertTrue(rejected.wait(2))
        newest, available, _ = source.view()
        self.assertEqual(newest.version, 10)
        self.assertFalse(available)


class SdhOnlyTests(unittest.TestCase):
    def test_single_sdh_source_no_raw_os_routes_and_lifecycle(self):
        from app import main
        source = Source()
        source.start, source.close = unittest.mock.Mock(), unittest.mock.Mock()
        with (patch.dict(os.environ, {"YORIK_DATA_SOURCE":"SDH"}),
              patch.object(main, "_gateway", None), patch.object(main, "_gateway_attempted", False),
              patch("app.gateways.sdh_consumer.configured_consumer", return_value=source) as factory):
            gateway = main.get_data_gateway()
            self.assertIs(gateway, main.get_data_gateway())
            factory.assert_called_once()
            source.start.assert_called_once()
            routes = {route.path for route in main.app.routes}
            self.assertNotIn("/api/v1/development/computing", routes)
            self.assertNotIn("/api/v1/development/network", routes)
            self.assertEqual(len(gateway.registry_payload()["registry"]["parameters"]), len(load_registry().entries))
            with self.assertRaises(DataUnavailable):
                gateway.snapshot("computing")
            main.close_data_gateway()
            source.close.assert_called_once()
            self.assertIsNone(main._gateway)

    def test_missing_sdh_dependency_fails_closed(self):
        from app import main
        source = Source()
        source.start, source.close = unittest.mock.Mock(), unittest.mock.Mock()
        with (patch.dict(os.environ, {"YORIK_DATA_SOURCE":"SDH"}),
              patch.object(main, "_gateway", None), patch.object(main, "_gateway_attempted", False),
              patch("app.gateways.sdh_consumer.configured_consumer",
                    side_effect=[ImportError("test"), source]) as factory):
            with self.assertLogs("app.main", level="ERROR") as logs:
                with self.assertRaises(DataUnavailable):
                    main.get_data_gateway()
            self.assertEqual([(r.levelname, r.getMessage()) for r in logs.records],
                             [("ERROR", "Preview data gateway initialization failed")])
            self.assertIsNone(main._gateway)
            with self.assertRaises(DataUnavailable):
                main.get_data_gateway()
            factory.assert_called_once()  # do not retry an invalid local configuration on HUD requests
            main.close_data_gateway()
            self.assertIsNotNone(main.get_data_gateway())
            self.assertEqual(factory.call_count, 2)
            main.close_data_gateway()
            source.close.assert_called_once()

    @expected_logs("app.gateways.sdh_consumer", ("WARNING", "SDH read unavailable: FileNotFoundError"))
    def test_gateway_starts_before_sdh_and_recovers_without_replacement(self):
        from app import main
        allow_reader, attempted = Event(), Event()

        class Client:
            def sync(self):
                return frame("new", ns=time.monotonic_ns())

            def poll(self, timeout):
                time.sleep(.02)
                return self.sync()

            def close(self):
                pass

        def connect():
            if not allow_reader.is_set():
                attempted.set()
                raise FileNotFoundError("isolated endpoint absent")
            return Client()

        source = SdhConsumer(connect, lambda x: x, max_age_ns=2_500_000_000)
        with (patch.object(main, "_gateway", None), patch.object(main, "_gateway_attempted", False),
              patch("app.gateways.sdh_consumer.configured_consumer", return_value=source) as factory):
            try:
                gateway = main.get_data_gateway()
                self.assertTrue(attempted.wait(2))
                with self.assertRaises(DataUnavailable):
                    gateway.snapshot("computing")
                allow_reader.set()
                deadline = time.monotonic()+3
                while not source.view()[1] and time.monotonic()<deadline:
                    time.sleep(.01)
                self.assertTrue(source.view()[1])
                self.assertIs(main.get_data_gateway(), gateway)
                self.assertEqual(by_id(gateway.snapshot("computing"))[CPU]["value"], 33.5)
                factory.assert_called_once()
            finally:
                main.close_data_gateway()

    def test_obsolete_source_marker_rejected(self):
        from app.gateways.sdh_consumer import configured_consumer
        with self.assertRaisesRegex(ValueError, "SDH required"):
            configured_consumer(load_registry(), SDH_PRODUCERS, {"YORIK_DATA_SOURCE": "LEGACY"})


try:
    import sdh_state_v1_pb2 as wire
except ImportError:
    wire = None


@unittest.skipIf(wire is None, "generated SDH Protobuf runtime required")
class WireTests(unittest.TestCase):
    def setUp(self):
        self.registry = load_registry()
        self.snapshot = wire.Snapshot(schema_version=1, registry_revision=self.registry.revision,
            generation="11111111-1111-4111-8111-111111111111", version=1,
            publication_utc_ns=1798246800000000000, publication_monotonic_ns=1_000_000_000,
            store_mode=wire.LIVE)
        for data_id in SDH_PRODUCERS:
            self.snapshot.records.add(id=data_id, validity=wire.UNINITIALIZED)

    def test_real_wire_types_and_invalid_projection(self):
        record = next(r for r in self.snapshot.records if r.id == CPU)
        record.validity, record.source, record.provenance = wire.VALID, wire.LIVE, wire.CALCULATED
        record.producer = SDH_PRODUCERS[CPU]
        record.value.real = 14.5
        record.received_utc_ns = self.snapshot.publication_utc_ns
        record.received_age_ms = 25
        result = project_snapshot(self.snapshot, self.registry, SDH_PRODUCERS, wire)
        self.assertEqual(result.records[CPU]["value"], 14.5)
        self.assertIsNone(result.records[CPU]["age_ms"])
        record.value.text = "14.5"
        with self.assertRaises(ValueError):
            project_snapshot(self.snapshot, self.registry, SDH_PRODUCERS, wire)
        record.value.real = 14.5
        record.producer = "wrong.owner"
        with self.assertRaises(ValueError):
            project_snapshot(self.snapshot, self.registry, SDH_PRODUCERS, wire)

    def test_network_profile_redaction_and_independent_quality(self):
        record = next(r for r in self.snapshot.records if r.id == PROFILE)
        record.validity, record.source, record.provenance = wire.VALID, wire.LIVE, wire.REPORTED
        record.producer = SDH_PRODUCERS[PROFILE]
        record.received_utc_ns = self.snapshot.publication_utc_ns
        record.received_age_ms = 25
        for key, value in (("confirmed","development"),("phase","TRANSITION"),("status_revision","1-2-3-4-5")):
            record.value.object.entries.add(key=key).value.text = value
        record.value.object.entries.add(key="active").value.null_value = True
        result = project_snapshot(self.snapshot,self.registry,SDH_PRODUCERS,wire)
        self.assertEqual(result.records[PROFILE]["validity"],"VALID")
        self.assertIsNone(result.records[PROFILE]["value"]["active"])
        record.value.object.entries.add(key="transaction_id").value.text = "private"
        result = project_snapshot(self.snapshot,self.registry,SDH_PRODUCERS,wire)
        self.assertEqual(result.records[PROFILE]["validity"],"INVALID")
        self.assertIsNone(result.records[PROFILE]["value"])
        self.assertEqual(result.records[CPU]["validity"],"UNINITIALIZED")

    def test_duplicate_nested_keys_rejected(self):
        record = next(r for r in self.snapshot.records if r.id == INTERFACES)
        record.validity, record.source, record.provenance = wire.VALID, wire.LIVE, wire.REPORTED
        record.producer = SDH_PRODUCERS[INTERFACES]
        for _ in range(2):
            record.value.object.entries.add(key="interfaces").value.array.SetInParent()
        with self.assertRaises(ValueError):
            project_snapshot(self.snapshot, self.registry, SDH_PRODUCERS, wire)


if __name__ == "__main__":
    unittest.main()
