"""Canonical group policy and atomic subscription plan checks."""
import unittest

from app.gateways.data_gateway import DataGateway
from app.protocol import ErrorCode, ProtocolError
from app.sessions.subscriptions import MAX_INTERVAL_MS, SubscriptionPlan


class SubscriptionTests(unittest.TestCase):
    def setUp(self):
        self.plan = SubscriptionPlan(DataGateway().registry_payload()["groups"])

    def subscribe(self, group, interval, **extra):
        return self.plan.change("state.subscribe", {"group": group, "interval_ms": interval, **extra})

    def rejected(self, code, kind, payload):
        before = self.plan.snapshot()
        with self.assertRaises(ProtocolError) as error:
            self.plan.change(kind, payload)
        self.assertEqual(error.exception.code, code)
        self.assertEqual(self.plan.snapshot(), before)

    def test_registered_rates_and_static(self):
        for group, minimum in (("computing", 1000), ("storage", 5000), ("network", 1000)):
            self.assertEqual(self.subscribe(group, 100, request_id="req-01"), {
                "group": group, "active": True, "mode": "PERIODIC", "interval_ms": minimum, "request_id": "req-01"
            })
        self.assertEqual(self.subscribe("test", None), {
            "group": "test", "active": True, "mode": "STATIC", "interval_ms": None
        })
        self.assertEqual(self.plan.snapshot(), {"computing": 1000, "storage": 5000, "network": 1000, "test": None})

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

    def test_static_unsubscribe_and_independent_groups(self):
        self.subscribe("test", None)
        self.subscribe("network", 1000)
        self.assertEqual(self.plan.change("state.unsubscribe", {"group": "test", "request_id": "r"}), {
            "group": "test", "active": False, "mode": "STATIC", "interval_ms": None, "request_id": "r"
        })
        self.assertEqual(self.plan.snapshot(), {"network": 1000})

    def test_invalid_rate_does_not_change_existing_plan(self):
        self.subscribe("storage", 7000)
        for rate in (None, 0, -1, True, 1.0, "1000", MAX_INTERVAL_MS + 1):
            self.rejected(ErrorCode.INVALID_REQUEST, "state.subscribe", {"group": "storage", "interval_ms": rate})
        self.rejected(ErrorCode.INVALID_REQUEST, "state.subscribe", {"group": "storage"})
        self.rejected(ErrorCode.INVALID_REQUEST, "state.subscribe", {"group": "test", "interval_ms": 1000})
        self.rejected(ErrorCode.INVALID_REQUEST, "state.subscribe", {"group": "test"})
        self.assertEqual(self.plan.snapshot(), {"storage": 7000})

    def test_unknown_group_and_bad_payload(self):
        self.subscribe("network", 1200)
        for kind in ("state.subscribe", "state.unsubscribe"):
            self.rejected(ErrorCode.UNKNOWN_DATA_GROUP, kind, {"group": "unregistered", "interval_ms": 1000})
            for bad in (None, [], "", 11, "bad group"):
                self.rejected(ErrorCode.INVALID_REQUEST, kind, {"group": bad, "interval_ms": 1000})
            self.rejected(ErrorCode.INVALID_REQUEST, kind, {"group": "network", "request_id": False})
        self.rejected(ErrorCode.INVALID_REQUEST, "state.unsubscribe", {"group": "network", "interval_ms": 1000})
        self.rejected(ErrorCode.UNSUPPORTED_TYPE, "control.request", {})

    def test_separate_plans_and_snapshot_copy(self):
        other = SubscriptionPlan(DataGateway().registry_payload()["groups"])
        self.subscribe("computing", 1200)
        copied = self.plan.snapshot()
        copied.clear()
        self.assertEqual(self.plan.snapshot(), {"computing": 1200})
        self.assertEqual(other.snapshot(), {})
        other.change("state.subscribe", {"group": "test", "interval_ms": None})
        self.assertEqual(self.plan.snapshot(), {"computing": 1200})


if __name__ == "__main__":
    unittest.main()
