"""Deterministic data-state tests: no hardware, server, scheduler or sleep."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import json
import unittest

from app.data_registry import MAX_SAFE_INTEGER, REGISTRY_PATH, load_registry
from app.data_state import Provenance, Source, Validity, make_record

ID = "system.cpu.temperature"
START = 5_000_000_000
UTC = datetime(2026, 12, 21, 20, tzinfo=timezone.utc)


class DataStateTests(unittest.TestCase):
    def setUp(self):
        self.registry = load_registry()

    def live(self, **kwargs):
        options = dict(value=46.5, validity=Validity.VALID, source=Source.LIVE,
                       provenance=Provenance.MEASURED, producer="linux.thermal",
                       received_monotonic_ns=START, received_time=UTC)
        options.update(kwargs)
        return make_record(self.registry, ID, **options)

    def at(self, record, elapsed_ms=0, **kwargs):
        return record.snapshot(self.registry, now_ns=START + elapsed_ms * 1_000_000, **kwargs)

    def test_all_seven_validities(self):
        for state in Validity:
            with self.subTest(state=state):
                options = dict(validity=state)
                if state in (Validity.VALID, Validity.STALE, Validity.SIGNAL_LOST):
                    record = self.live(**options)
                else:
                    record = make_record(self.registry, ID, **options)
                self.assertEqual(self.at(record)["validity"], state.value)

    def test_null_and_zero(self):
        self.assertEqual(self.at(self.live(value=0))["value"], 0)
        record = make_record(self.registry, ID)
        self.assertIsNone(self.at(record)["value"])
        self.assertIsNone(self.at(record)["received_age_ms"])
        with self.assertRaises(ValueError):
            self.live(value=None)

    def test_invalid_data_or_metadata_rejected(self):
        for options in ({"value": "46"}, {"value": float("nan")},
                        {"validity": "MADE_UP"}, {"source": "FAKE"},
                        {"provenance": "FAKE"}, {"producer": ""},
                        {"validity": Validity.INVALID},
                        {"received_monotonic_ns": None}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.live(**options)
        with self.assertRaises(ValueError):
            make_record(self.registry, "system.not.registered")

    def test_freshness_boundary_and_last_known(self):
        record = self.live()
        self.assertEqual(self.at(record, 2999)["validity"], "VALID")
        stale = self.at(record, 3000)
        self.assertEqual(stale["validity"], "STALE")
        self.assertEqual(stale["value"], 46.5)
        self.assertEqual(self.at(record, 8000)["received_age_ms"], 8000)
        self.assertIsNone(stale["age_ms"])

    def test_registry_individual_limit(self):
        data = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        next(p for p in data["parameters"] if p["id"] == ID)["freshness_limit_ms"] = 5000
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "registry.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            registry = load_registry(path)
        record = self.live()
        self.assertEqual(record.snapshot(registry, now_ns=START + 3_000_000_000)["validity"], "VALID")
        self.assertEqual(record.snapshot(registry, now_ns=START + 5_000_000_000)["validity"], "STALE")

    def test_known_measurement_age(self):
        record = self.live(measurement_age_at_receipt_ms=2500, measurement_time=UTC)
        self.assertEqual(self.at(record, 499)["validity"], "VALID")
        stale = self.at(record, 500)
        self.assertEqual(stale["age_ms"], 3000)
        self.assertEqual(stale["received_age_ms"], 500)
        self.assertEqual(stale["validity"], "STALE")

    def test_wall_clock_and_publication_do_not_refresh(self):
        record = self.live()
        before = self.at(record, 3000, publication_time=UTC - timedelta(days=1))
        after = self.at(record, 3000, publication_time=UTC + timedelta(days=1))
        for key in ("validity", "received_time", "received_age_ms", "age_ms"):
            self.assertEqual(before[key], after[key])
        self.assertEqual(after["validity"], "STALE")
        self.assertNotEqual(before["publication_time"], after["publication_time"])

    def test_loss_latched_until_replacement(self):
        record = self.live().mark_signal_lost()
        self.assertEqual(self.at(record, 1)["validity"], "SIGNAL_LOST")
        self.assertEqual(self.at(record, 1)["value"], 46.5)
        self.assertEqual(self.at(record, 7000)["validity"], "SIGNAL_LOST")
        new_sample = self.live(received_monotonic_ns=START + 7_000_000_000, value=42)
        self.assertEqual(self.at(new_sample, 7000)["validity"], "VALID")
        self.assertEqual(self.at(record, 7000)["source"], "LIVE")

    def test_loss_without_first_sample(self):
        record = make_record(self.registry, ID, source=Source.LIVE,
                             producer="linux.thermal").mark_signal_lost()
        self.assertEqual(self.at(record)["validity"], "SIGNAL_LOST")
        self.assertIsNone(record.value)
        self.assertIsNone(self.at(record)["received_age_ms"])

    def test_test_fixture_does_not_expire_or_get_measurement_age(self):
        record = make_record(self.registry, ID, value=21, validity=Validity.VALID,
                             source=Source.TEST, provenance=Provenance.FIXTURE,
                             producer="fixture")
        view = self.at(record, 999999)
        self.assertEqual((view["source"], view["provenance"], view["validity"]),
                         ("TEST", "FIXTURE", "VALID"))
        self.assertIsNone(view["age_ms"])
        self.assertIsNone(view["measurement_time"])
        with self.assertRaises(ValueError):
            record.mark_signal_lost()
        for options in ({"measurement_time": UTC}, {"measurement_age_at_receipt_ms": 0},
                        {"provenance": Provenance.MEASURED}, {"validity": Validity.STALE},
                        {"validity": Validity.SIGNAL_LOST}):
            kwargs = dict(value=21, validity=Validity.VALID, source=Source.TEST,
                          provenance=Provenance.FIXTURE, producer="fixture")
            kwargs.update(options)
            with self.subTest(options=options), self.assertRaises(ValueError):
                make_record(self.registry, ID, **kwargs)

    def test_source_and_provenance_consistent(self):
        for options in ({"source": None}, {"provenance": None},
                        {"provenance": Provenance.FIXTURE}, {"source": Source.TEST}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.live(**options)
        for provenance in (Provenance.MEASURED, Provenance.CALCULATED,
                           Provenance.REPORTED, Provenance.CONFIRMED_APPLIED):
            self.assertEqual(self.at(self.live(provenance=provenance))["provenance"], provenance.value)

    def test_unknown_clock_and_bad_timestamps(self):
        for options in ({"received_monotonic_ns": -1},
                        {"received_monotonic_ns": True},
                        {"measurement_age_at_receipt_ms": -1},
                        {"measurement_time": datetime(2026, 12, 21)}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.live(**options)
        with self.assertRaises(ValueError):
            self.at(self.live(), -1)

    def test_reported_nonvalid_status_not_promoted_by_clock(self):
        for state in (Validity.UNKNOWN, Validity.INVALID, Validity.UNAVAILABLE):
            record = self.live(value=None, validity=state)
            self.assertEqual(self.at(record, 4000)["validity"], state.value)
            self.assertIsNone(self.at(record, 4000)["value"])
        self.assertEqual(self.at(self.live(validity=Validity.STALE), 0)["validity"], "STALE")

    def test_wall_timestamp_is_not_measurement_age(self):
        record = self.live(measurement_time=UTC - timedelta(days=1))
        self.assertIsNone(self.at(record)["age_ms"])
        self.assertEqual(self.at(record)["validity"], "VALID")
        self.assertEqual(self.at(record, 3000)["validity"], "STALE")

    def test_age_json_range(self):
        record = self.live(measurement_age_at_receipt_ms=MAX_SAFE_INTEGER)
        with self.assertRaises(ValueError):
            self.at(record, 1)

    def test_structured_sample_isolated(self):
        value = {"cpu0": 10}
        record = make_record(self.registry, "system.cpu.cores", value=value,
                             validity=Validity.VALID, source=Source.LIVE,
                             provenance=Provenance.CALCULATED, producer="linux.cpu",
                             received_monotonic_ns=START)
        value["cpu0"] = 99
        view = self.at(record)
        self.assertEqual(view["value"], {"cpu0": 10})
        view["value"]["cpu0"] = 100
        self.assertEqual(record.value, {"cpu0": 10})


if __name__ == "__main__":
    unittest.main()
