"""Incident cutover invariants: no installed paths, systemd or hardware touched."""
import copy
from contextlib import ExitStack
from pathlib import Path
import unittest
from unittest.mock import patch, Mock

from deployment.logger import apply_incidents as a


class IncidentReleaseTests(unittest.TestCase):
    def setUp(self):
        self.items = a.s.entries(Path("/unused"))
        self.files = {str(p): {"old": None if p.name == "logger_events.py" else "old",
                               "new": "new", "mode": mode}
                      for p, (_, mode) in self.items.items()}
        self.data = {"phase": "STAGED", "approval": "token",
                     "baseline": {"motion": "pair"}, "files": self.files,
                     "ledger": {"records": [{"event_id": "old"}]}}
        self.prior = {"parent": True}

    def test_rollback_retains_compatible_ledger_only(self):
        for p in self.items:
            self.assertEqual(a.target_key(str(p), "new"), "new")
            want = "new" if p.is_relative_to(a.s.INSTALL) or p.name == "yorik-logger.conf" else "old"
            self.assertEqual(a.target_key(str(p), "rollback"), want, str(p))
        self.assertEqual(sum(a.server_file(n) for n in self.files), 6)

    def test_known_state_rejects_unarchived_file(self):
        observed = {n: v["old"] for n, v in self.files.items()}
        with patch.object(a.s, "snapshot", return_value=observed):
            self.assertEqual(a.verify_files(self.data, "old"), observed)
            observed[next(iter(observed))] = "unknown"
            with self.assertRaisesRegex(RuntimeError, "Unexpected artifact"):
                a.verify_files(self.data, "known")

    def test_motion_receipt_correlates_current_instance(self):
        event = {"source": "MOTION", "instance": "new", "code": "MOTION_PHASE"}
        self.assertTrue(a.motion_receipt({"records": [event]}, "new"))
        self.assertFalse(a.motion_receipt({"records": [event]}, "old"))
        self.assertFalse(a.motion_receipt({"records": [{**event, "source": "WEB"}]}, "new"))

    def test_start_requires_new_logger_before_dependents_and_current_motion_receipt(self):
        old = {"monitor": {"generation": "old-sdh"}, "sch": {"generation": "old-sch"},
               "ssm": {"epoch": "old-safe"}, "logic": {"epoch": "old-logic"}}
        new = {"monitor": {"generation": "new-sdh"}, "sch": {"generation": "new-sch"},
               "ssm": {"epoch": "new-safe"}, "logic": {"epoch": "new-logic"}}
        self.data["baseline"].update(identities=old, motion={"motion": "old-motion", "epochs": {"a": "old"}})
        self.data["ledger"]["generation"] = "old-logger"
        current = {"generation": "new-logger", "records": [
            {"source": "MOTION", "instance": "new-motion", "code": "MOTION_PHASE"}]}
        trace = Mock()
        def ready(predicate):
            self.assertTrue(predicate(current))
            return current
        with ExitStack() as stack:
            for name in ("verify_blocked", "verify_files", "retained", "logger_absent",
                         "capabilities", "verify_process_grants"):
                stack.enter_context(patch.object(a, name, getattr(trace, name)))
            stack.enter_context(patch.object(a.c, "absent"))
            stack.enter_context(patch.object(a.c, "exists", return_value=False))
            stack.enter_context(patch.object(a.c, "create_exact"))
            stack.enter_context(patch.object(a.c, "ctl", trace.ctl))
            stack.enter_context(patch.object(a.c, "props", return_value={"ActiveState": "active", "MainPID": "1"}))
            stack.enter_context(patch.object(a.c, "owner_checks", return_value=(None, lambda: new, None)))
            stack.enter_context(patch.object(a.c, "ready_peripherals"))
            stack.enter_context(patch.object(a.r, "motion_evidence", return_value={"motion": "new-motion", "epochs": {"a": "new"}}))
            stack.enter_context(patch.object(a.s, "verify_receipts", trace.receipts))
            stack.enter_context(patch.object(a.s, "ledger", return_value=current))
            stack.enter_context(patch.object(a, "wait_ledger", side_effect=ready))
            result = a.start(self.data, self.prior, "new")
        first, second = trace.ctl.call_args_list
        self.assertEqual(first.args, ("start", a.LOGGER))
        self.assertEqual(second.args, ("start", *reversed(a.r.STOP_ORDER)))
        self.assertTrue(result["motion_event"])
        self.assertEqual(result["web_event"], "PENDING_OWNER_CONNECTION")
        self.assertEqual(trace.receipts.call_count, 2)

    def test_explicit_approval_before_any_operation(self):
        with patch.object(a, "checkout") as check:
            with self.assertRaisesRegex(RuntimeError, "approval"):
                a.apply(self.data, "wrong", "new")
            check.assert_not_called()

    def run_exchange(self, fault=False, rollback=False):
        data = copy.deepcopy(self.data)
        if rollback:
            data["phase"] = "APPLIED"
        trace = Mock()
        stack = ExitStack()
        with stack:
            for name in ("checkout", "retained", "verify_files", "block", "stop",
                         "exchange", "provision", "verify_blocked", "finish"):
                stack.enter_context(patch.object(a, name, getattr(trace, name)))
            stack.enter_context(patch.object(a, "parent", return_value=self.prior))
            stack.enter_context(patch.object(a.r, "other_fences"))
            stack.enter_context(patch.object(a.s, "baseline", return_value=data["baseline"]))
            stack.enter_context(patch.object(a.s, "verify_receipts"))
            stack.enter_context(patch.object(a.c, "ctl", trace.ctl))
            stack.enter_context(patch.object(a.c, "remove_exact", trace.remove_exact))
            stack.enter_context(patch.object(a, "phase", trace.phase))
            stack.enter_context(patch.object(a, "start", trace.start))
            trace.start.return_value = {}
            if fault:
                trace.exchange.side_effect = RuntimeError("exchange failed")
                with self.assertRaisesRegex(RuntimeError, "exchange failed"):
                    a.apply(data, "token", "new")
            else:
                a.apply(data, "token", "rollback" if rollback else "new")
        return trace

    def test_stop_exchange_provision_before_start(self):
        trace = self.run_exchange()
        methods = [m[0] for m in trace.mock_calls]
        for first, second in (("block", "stop"), ("stop", "exchange"), ("exchange", "provision"),
                              ("provision", "verify_blocked"), ("verify_blocked", "start"),
                              ("start", "finish")):
            self.assertLess(methods.index(first), methods.index(second))

    def test_failure_refences_without_restart(self):
        trace = self.run_exchange(fault=True)
        self.assertEqual(trace.block.call_count, 2)
        self.assertEqual(trace.stop.call_count, 2)
        trace.start.assert_not_called()
        trace.finish.assert_not_called()

    def test_rollback_explicitly_selects_producer_only(self):
        trace = self.run_exchange(rollback=True)
        self.assertEqual(trace.exchange.call_args.args[-1], "rollback")
        self.assertEqual(trace.start.call_args.args[-1], "rollback")


if __name__ == "__main__":
    unittest.main()
