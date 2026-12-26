"""Canonical group policy and atomic subscription plan checks."""
import unittest

from sdh_fixture import fixture_gateway
from app.protocol import ErrorCode, ProtocolError
from app.sessions.subscriptions import MAX_INTERVAL_MS, SubscriptionPlan


class SubscriptionTests(unittest.TestCase):
    def setUp(self):
        self.plan = SubscriptionPlan(fixture_gateway().registry_payload()["groups"])

    def subscribe(self, group, interval, **extra):
        return self.plan.change("state.subscribe", {"group": group, "interval_ms": interval, **extra})

    def rejected(self, code, kind, payload):
        before = self.plan.snapshot()
        with self.assertRaises(ProtocolError) as error:
            self.plan.change(kind, payload)
        self.assertEqual(error.exception.code, code)
        self.assertEqual(self.plan.snapshot(), before)

    def test_registered_rates_and_static(self):
        for group, minimum in (("computing", 1000), ("storage", 5000)):
            self.assertEqual(self.subscribe(group, 100, request_id="req-01"), {
                "group": group, "active": True, "mode": "PERIODIC", "interval_ms": minimum, "request_id": "req-01"
            })
        self.assertEqual(self.subscribe("network", None), {"group":"network","active":True,"mode":"ON_CHANGE","interval_ms":None})
        self.assertEqual(self.subscribe("test", None), {
            "group": "test", "active": True, "mode": "STATIC", "interval_ms": None
        })
        self.assertEqual(self.plan.snapshot(), {"computing": 1000, "storage": 5000, "network": None, "test": None})

    def test_idempotent_update_and_release(self):
        for _ in range(100):
            self.subscribe("computing", 3000)
            self.subscribe("computing", 3000)
            self.assertEqual(self.plan.snapshot(), {"computing": 3000})
            self.subscribe("computing", 200)
            self.assertEqual(self.plan.snapshot(), {"computing": 1000})
            for _ in range(2):
                response = self.plan.change("state.unsubscribe", {"group": "computing"})
                self.assertEqual(response, {"group": "computing", "active": False,
                                            "mode": "PERIODIC", "interval_ms": None})
                self.assertEqual(self.plan.snapshot(), {})

    def test_deadline_is_anchored_and_skips_missed_ticks(self):
        self.plan.change("state.subscribe", {"group":"computing","interval_ms":1000}, now=10.0)
        _, entry = self.plan.next_due()
        entry.attempted(10.25)
        self.assertEqual(entry.due_at, 11.0)
        entry.attempted(13.4)
        self.assertEqual(entry.due_at, 14.0)
        entry.sample_sequence = 1
        self.plan.change("state.subscribe", {"group":"computing","interval_ms":2000}, now=14.1)
        self.assertAlmostEqual(entry.due_at, 16.1)
        # Completion of a read from before the interval change cannot defer
        # the new deadline an additional period.
        entry.attempted(14.2)
        self.assertAlmostEqual(entry.due_at, 16.1)
        entry.attempted(16.2)
        self.assertAlmostEqual(entry.due_at, 18.1)

    def test_static_unsubscribe_and_independent_groups(self):
        self.subscribe("test", None)
        self.subscribe("network", None)
        self.assertEqual(self.plan.change("state.unsubscribe", {"group": "test", "request_id": "r"}), {
            "group": "test", "active": False, "mode": "STATIC", "interval_ms": None, "request_id": "r"
        })
        self.assertEqual(self.plan.snapshot(), {"network": None})

    def test_invalid_rate_does_not_change_existing_plan(self):
        self.subscribe("storage", 7000)
        for rate in (None, 0, -1, True, 1.0, "1000", MAX_INTERVAL_MS + 1):
            self.rejected(ErrorCode.INVALID_REQUEST, "state.subscribe", {"group": "storage", "interval_ms": rate})
        self.rejected(ErrorCode.INVALID_REQUEST, "state.subscribe", {"group": "storage"})
        self.rejected(ErrorCode.INVALID_REQUEST, "state.subscribe", {"group": "test", "interval_ms": 1000})
        self.rejected(ErrorCode.INVALID_REQUEST, "state.subscribe", {"group": "test"})
        self.assertEqual(self.plan.snapshot(), {"storage": 7000})

    def test_unknown_group_and_bad_payload(self):
        self.subscribe("network", None)
        for kind in ("state.subscribe", "state.unsubscribe"):
            self.rejected(ErrorCode.UNKNOWN_DATA_GROUP, kind, {"group": "unregistered", "interval_ms": 1000})
            for bad in (None, [], "", 11, "bad group"):
                self.rejected(ErrorCode.INVALID_REQUEST, kind, {"group": bad, "interval_ms": 1000})
            self.rejected(ErrorCode.INVALID_REQUEST, kind, {"group": "network", "request_id": False})
        self.rejected(ErrorCode.INVALID_REQUEST, "state.unsubscribe", {"group": "network", "interval_ms": 1000})
        self.rejected(ErrorCode.UNSUPPORTED_TYPE, "control.request", {})

    def test_resync_preserves_cursor_error_policy_and_scope(self):
        self.subscribe("computing", 3000)
        self.subscribe("test", None)
        _, network = self.plan.next_due()
        network.sample_sequence = 7
        network.error = ErrorCode.DATA_UNAVAILABLE
        network.attempted(10)
        _, static = self.plan.next_due()
        static.sample_sequence = 1
        static.attempted(10)
        self.plan.resync({"request_id": "sync"}, now=20)
        self.assertEqual(self.plan.snapshot(), {"computing": 3000, "test": None})
        for entry in (network, static):
            self.assertTrue(entry.snapshot_required)
            self.assertEqual((entry.resync_request_id, entry.due_at), ("sync", 20))
        self.assertEqual((network.sample_sequence, network.error), (7, ErrorCode.DATA_UNAVAILABLE))
        self.assertEqual(static.sample_sequence, 1)
        self.plan.change("state.subscribe", {"group": "computing", "interval_ms": 4000}, now=21)
        self.assertEqual((network.interval_ms, network.due_at), (4000, 20))
        self.plan.change("state.unsubscribe", {"group": "computing"})
        self.assertFalse(self.plan.is_current("computing", network))
        self.plan.change("state.unsubscribe", {"group": "test"})
        self.subscribe("storage", 5000)
        _, storage = self.plan.next_due()
        self.assertIsNone(storage.resync_request_id)
        self.plan.resync({"request_id": "next"}, now=30)
        self.assertEqual(storage.resync_request_id, "next")

    def test_resync_invalid_and_overlap_are_atomic(self):
        with self.assertRaises(ProtocolError) as error:
            self.plan.resync({"request_id": "valid"}, now=1)
        self.assertEqual(error.exception.code, ErrorCode.INVALID_REQUEST)
        self.subscribe("network", None)
        _, entry = self.plan.next_due()
        for payload in ({}, {"request_id": False}, {"request_id": "bad id"},
                        {"request_id": "r", "group": "test"}, {"request_id": "r", "interval_ms": 1}):
            with self.assertRaises(ProtocolError) as error:
                self.plan.resync(payload, now=2)
            self.assertEqual(error.exception.code, ErrorCode.INVALID_REQUEST)
            self.assertEqual(entry.due_at, 0)
            self.assertIsNone(entry.resync_request_id)
        self.plan.resync({"request_id": "first"}, now=3)
        with self.assertRaises(ProtocolError) as error:
            self.plan.resync({"request_id": "second"}, now=4)
        self.assertEqual(error.exception.code, ErrorCode.RATE_LIMITED)
        self.assertEqual((entry.resync_request_id, entry.due_at), ("first", 3))

    def test_resync_cadence_boundary_survives_release_and_invalid_requests(self):
        self.subscribe("test", None)
        self.plan.resync({"request_id": "first"}, now=10.0)
        self.plan.change("state.unsubscribe", {"group": "test"})
        self.subscribe("test", None)
        _, entry = self.plan.next_due()
        with self.assertRaises(ProtocolError) as error:
            self.plan.resync({"request_id": "early"}, now=10.999)
        self.assertEqual(error.exception.code, ErrorCode.RATE_LIMITED)
        self.assertIsNone(entry.resync_request_id)
        self.plan.resync({"request_id": "boundary"}, now=11.0)
        self.assertEqual(entry.resync_request_id, "boundary")

    def test_separate_plans_and_snapshot_copy(self):
        other = SubscriptionPlan(fixture_gateway().registry_payload()["groups"])
        self.subscribe("computing", 1200)
        copied = self.plan.snapshot()
        copied.clear()
        self.assertEqual(self.plan.snapshot(), {"computing": 1200})
        self.assertEqual(other.snapshot(), {})
        other.change("state.subscribe", {"group": "test", "interval_ms": None})
        self.assertEqual(self.plan.snapshot(), {"computing": 1200})


if __name__ == "__main__":
    unittest.main()
