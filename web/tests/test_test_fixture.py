"""Static fixture checks. No runtime source selection, API, server or hardware."""
import json
from pathlib import Path
import tempfile
import unittest

from app.data_registry import load_registry
from app.data_state import Provenance, Source, Validity
from static_fixture import load_test_fixture

# Known LIVE assignments for the isolated preview contract test. The actual
# gateway must pass its complete configured assignment set even during outages.
OS_LIVE_IDS = frozenset({
    "system.safety.status",
    "system.identity.model", "system.uptime", "system.cpu.utilization",
    "system.cpu.cores", "system.cpu.temperature", "system.cpu.load_average",
    "system.cooling.fan_speed", "system.memory.total", "system.memory.available",
    "system.memory.swap.total", "system.memory.swap.free", "system.storage.total",
    "system.storage.free", "system.storage.used", "network.interfaces", "network.profile",
})
APPROVED_VALUES = {
    "power.battery.a.voltage": 19.4,
    "power.battery.a.current": 2.8,
    "power.battery.a.soc": 82,
    "power.battery.a.temperature": 28.5,
    "power.battery.b.voltage": 18.6,
    "power.battery.b.current": 0.0,
    "power.battery.b.soc": 46,
    "power.battery.b.temperature": 25.2,
    "power.battery.dji.soc": 74,
    "motion.velocity.x.measured": 0.18,
    "motion.velocity.y.measured": 0.0,
    "motion.yaw_rate.measured": 0.0,
    "motion.blade_station": 12.5,
    "navigation.clearance.front": 1.25,
    "navigation.clearance.rear": 0.85,
    "navigation.clearance.left": 0.42,
    "navigation.clearance.right": 0.38,
    "navigation.attitude.roll": -2.5,
    "navigation.attitude.pitch": 4.2,
    "navigation.attitude.yaw": 12.8,
    "peripherals.ptz.pan.measured": 15,
    "peripherals.ptz.tilt.measured": -10,
    "peripherals.esp32.temperature": 42.5,
    "network.wifi.rssi": -58,
}


class TestFixtureTests(unittest.TestCase):
    def setUp(self):
        self.registry = load_registry()

    def load_raw(self, raw, *, live_ids=OS_LIVE_IDS):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.json"
            path.write_text(raw, encoding="utf-8")
            return load_test_fixture(self.registry, path=path, live_ids=live_ids)

    def load_values(self, values, *, live_ids=OS_LIVE_IDS):
        return self.load_raw(json.dumps({"schema_version": 1, "values": values}), live_ids=live_ids)

    def test_approved_values_registered_and_separate(self):
        records = load_test_fixture(self.registry, live_ids=OS_LIVE_IDS)
        self.assertEqual(len(records), 24)
        self.assertEqual({key: record.value for key, record in records.items()}, APPROVED_VALUES)
        self.assertTrue(set(records).isdisjoint(OS_LIVE_IDS))
        self.assertGreaterEqual(self.registry.revision, 2)
        self.assertEqual(set(self.registry.entries) - OS_LIVE_IDS - set(records), {"robot.program.status"})

    def test_every_record_explicitly_fixture(self):
        records = load_test_fixture(self.registry, live_ids=OS_LIVE_IDS)
        for record in records.values():
            with self.subTest(id=record.data_id):
                self.assertEqual((record.source, record.provenance, record.validity),
                                 (Source.TEST, Provenance.FIXTURE, Validity.VALID))
                view = record.snapshot(self.registry, now_ns=60_000_000_000)
                self.assertEqual(view["validity"], "VALID")
                for key in ("measurement_time", "received_time", "age_ms", "received_age_ms"):
                    self.assertIsNone(view[key])

    def test_all_initial_live_ids_rejected_even_without_live_samples(self):
        for data_id in OS_LIVE_IDS:
            with self.subTest(data_id=data_id), self.assertRaisesRegex(ValueError, "assigned LIVE"):
                self.load_values({data_id: 0})
        # The loader does not take health or sample-availability inputs.

    def test_future_live_assignment_conflict(self):
        assigned = OS_LIVE_IDS | {"power.battery.a.voltage"}
        with self.assertRaisesRegex(ValueError, "assigned LIVE"):
            load_test_fixture(self.registry, live_ids=assigned)

    def test_live_assignment_required_and_valid(self):
        with self.assertRaises(TypeError):
            load_test_fixture(self.registry)
        for ids in (None, "system.cpu.temperature", {"unknown.id"}):
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                load_test_fixture(self.registry, live_ids=ids)

    def test_invalid_fixture_rejected_as_whole(self):
        for values in (
            {"power.battery.a.voltage": 19.4, "unknown.parameter": 0},
            {"power.battery.a.voltage": 19.4, "power.battery.b.voltage": "bad"},
            {"power.battery.a.voltage": 19.4, "power.battery.b.voltage": None},
            {"power.battery.a.voltage": True},
            {"power.battery.a.voltage": float("inf")},
        ):
            with self.subTest(values=values), self.assertRaises(ValueError):
                self.load_values(values)

    def test_duplicate_keys_rejected(self):
        for raw in (
            '{"schema_version":1,"schema_version":1,"values":{}}',
            '{"schema_version":1,"values":{"power.battery.a.voltage":19.4,"power.battery.a.voltage":0}}',
        ):
            with self.subTest(raw=raw), self.assertRaisesRegex(ValueError, "Duplicate JSON key"):
                self.load_raw(raw)

    def test_bad_header(self):
        for document in ([], {}, {"schema_version": 2, "values": {}},
                         {"schema_version": True, "values": {}},
                         {"schema_version": 1, "values": []},
                         {"schema_version": 1, "values": {}, "editable": True}):
            with self.subTest(document=document), self.assertRaises(ValueError):
                self.load_raw(json.dumps(document))

    def test_zero_and_empty_fixture_are_not_errors(self):
        records = self.load_values({"power.battery.b.current": 0.0})
        self.assertEqual(records["power.battery.b.current"].value, 0)
        self.assertEqual(len(self.load_values({})), 0)

    def test_fixture_mapping_immutable(self):
        records = load_test_fixture(self.registry, live_ids=OS_LIVE_IDS)
        with self.assertRaises(TypeError):
            records["power.battery.b.current"] = None


if __name__ == "__main__":
    unittest.main()
