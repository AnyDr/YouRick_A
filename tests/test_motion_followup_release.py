"""Offline checks for the follow-up release boundary; no systemctl or CAN."""
from contextlib import ExitStack
from copy import deepcopy
from unittest import TestCase, main, mock

from deployment.motion import followup_release as f


def manifest():
    return {"phase": "STAGED", "approval": "approved",
            "baseline": {"units": {f.c.MOTION: {"DropInPaths": "/existing.conf"}},
                         "unit_files": {}, "identities": {}, "motion": {},
                         "installed": {str(f.SCH): "old"}, "web": {"app": "old"},
                         "candidate": {"files": {str(f.SCH): "new"}, "web": {"app": "new"}}},
            "extras": {str(p): "digest" for p in f.EXTRAS}}


class ScopeTests(TestCase):
    def test_only_new_boot_drop_in_added_to_layout(self):
        data = manifest()
        with mock.patch.object(f.c, "exists", return_value=True):
            view = f.view(data)
        self.assertIn(str(f.DROP), view["baseline"]["unit_files"])
        self.assertEqual(data["baseline"]["unit_files"], {})
        self.assertEqual(set(f.SCOPE), {str(f.SCH)})

    def test_new_and_previous_boot_file_expectations(self):
        data = manifest()
        with mock.patch.object(f.c, "exists", return_value=False):
            f.extra_state(data, "old")
            f.extra_state(data, "known")
            with self.assertRaises(RuntimeError):
                f.extra_state(data, "new")
        with mock.patch.object(f.c, "exists", return_value=True), mock.patch.object(f.stage, "sha", return_value="alien"):
            with self.assertRaises(RuntimeError):
                f.extra_state(data, "known")

    def test_exchange_cannot_begin_without_owner_absence(self):
        with mock.patch.object(f.r, "verify_blocked"), mock.patch.object(f, "view"), \
             mock.patch.object(f.c, "absent", side_effect=RuntimeError("owner present")), \
             mock.patch.object(f.r, "verify_files") as verify:
            with self.assertRaisesRegex(RuntimeError, "owner present"):
                f.exchange(manifest(), "new")
            verify.assert_not_called()


class TransactionTests(TestCase):
    def setUp(self):
        self.data = manifest()
        self.calls = []
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        for obj, names in ((f, ("checkout", "unchanged", "extra_state", "block", "exchange", "finish", "view", "current_units")),
                           (f.r, ("other_fences", "verify_files", "unit_layout", "stop", "start", "can_now", "expected_can", "motion_evidence")),
                           (f.c, ("exists", "owner_checks", "ready_peripherals", "remove_exact", "props"))):
            for name in names:
                self.stack.enter_context(mock.patch.object(obj, name,
                    side_effect=lambda *a, n=name, **kw: self.calls.append(n)))
        f.view.side_effect = lambda d: deepcopy(d)
        f.current_units.side_effect = lambda: self.data["baseline"]["units"]
        f.c.exists.side_effect = lambda *_: False
        f.c.owner_checks.side_effect = lambda: (None, lambda: {}, None)
        f.r.motion_evidence.side_effect = lambda *_: {"sch": "s", "motion": "m", "generation": "g", "epochs": {}}
        self.data["baseline"]["motion"] = f.pair(f.r.motion_evidence({}, "new"))
        f.r.can_now.side_effect = f.r.expected_can.side_effect = lambda *_: "can"
        f.r.start.side_effect = lambda *_: self.calls.append("start") or {}
        f.c.props.side_effect = lambda *_: {"ActiveState": "active", "SubState": "exited", "Result": "success"}
        self.stack.enter_context(mock.patch.object(f, "phase", side_effect=lambda d, p: d.update(phase=p)))

    def test_apply_and_rollback_both_keep_registry11(self):
        f.apply(self.data, "approved", "new")
        self.assertLess(self.calls.index("block"), self.calls.index("stop"))
        self.assertLess(self.calls.index("stop"), self.calls.index("exchange"))
        self.assertLess(self.calls.index("exchange"), self.calls.index("start"))
        f.r.start.assert_called_once()
        self.assertEqual(f.r.start.call_args.args[1], "new")
        self.data["phase"] = "APPLIED"
        f.apply(self.data, "approved", "old")
        v, registry, _ = f.r.start.call_args.args
        self.assertEqual(registry, "new")
        self.assertEqual(v["baseline"]["candidate"]["files"], {str(f.SCH): "old"})

    def test_stop_failure_cannot_exchange_or_start(self):
        f.r.stop.side_effect = RuntimeError("owner present")
        with self.assertRaisesRegex(RuntimeError, "owner present"):
            f.apply(self.data, "approved", "new")
        f.exchange.assert_not_called()
        f.r.start.assert_not_called()

    def test_unapproved_or_changed_can_fail_before_stop(self):
        with self.assertRaises(RuntimeError):
            f.apply(self.data, "wrong", "new")
        f.r.can_now.side_effect = lambda: "different"
        with self.assertRaisesRegex(RuntimeError, "CAN configuration changed"):
            f.apply(self.data, "approved", "new")
        f.r.stop.assert_not_called()


if __name__ == "__main__":
    main()
