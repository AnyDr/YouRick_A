"""IDLE release transaction tests: mock all systemd/CAN/installed mutations."""
from contextlib import ExitStack
from copy import deepcopy
from unittest import TestCase, main, mock
from uuid import uuid4

from deployment.motion import idle_release as i


def manifest():
    scope = i.scope()
    return {"phase": "STAGED", "approval": "approved", "head": "head", "archives": scope,
            "baseline": {"units": {i.c.MOTION: {"DropInPaths": "/existing.conf"}},
                         "unit_files": {}, "identities": {}, "motion": {},
                         "installed": {p: "old" for p in scope}, "web": {"app": "old"},
                         "candidate": {"files": {p: "new" for p in scope}, "web": {"app": "new"}}}}


class ScopeTests(TestCase):
    def test_fixed_scope_and_drop_in(self):
        data = manifest()
        self.assertEqual(len(i.scope()), 7)
        self.assertIn(str(i.inv.CORE / "bin/yorik_ssm"), i.scope())
        self.assertIn(str(i.inv.SCH_BINDING), i.scope())
        self.assertIn(str(i.inv.SCH_CLIENT), i.scope())
        with mock.patch.object(i.c, "exists", return_value=True), mock.patch.object(i.c, "exact_file") as check:
            v = i.view(data)
        check.assert_called_once_with(i.DROP, i.DROP_BYTES)
        self.assertIn(str(i.DROP), v["baseline"]["unit_files"])
        self.assertEqual(data["baseline"]["unit_files"], {})
        self.assertEqual(i.DROP_BYTES, b"[Service]\nEnvironment=YORIK_MOTION_CONTROL=1\n")

    def test_control_pair_retirement_is_only_explicit(self):
        body = {"sch": str(uuid4()), "motion": str(uuid4()), "phase": "RETIRED", "mode": "CONTROL",
                "grant": {"generation": str(uuid4()), "epochs": {p: str(uuid4()) for p in i.r.NEW_GROUPS}}}
        with self.assertRaises(RuntimeError):
            i.r.retired_pair(body)
        i.r.retired_pair(body, allow_control=True)
        for bad in ({**body, "phase": "SCH_RESERVED"}, {**body, "mode": "control"}, {**body, "extra": 1}):
            with self.assertRaises(RuntimeError):
                i.r.retired_pair(bad, allow_control=True)

    def test_mismatched_runtime_mode_fails_before_process_probe(self):
        import json
        identity = {"monitor": {"generation": "g"}, "sch": {"generation": "s"}}
        for mode, control in (("CONTROL", False), ("TELEMETRY_ONLY", True), ("invalid", True)):
            with mock.patch.object(i.stage, "command", return_value=json.dumps(
                    {"generation": "g", "sch": "s", "mode": mode})), \
                 mock.patch.object(i.c, "props") as props:
                with self.assertRaisesRegex(RuntimeError, "pair mode mismatch"):
                    i.c.motion_evidence(identity, 15, control=control)
                props.assert_not_called()

    def test_control_evidence_checks_explicit_native_mode(self):
        evidence = {"epochs": {p: str(uuid4()) for p in i.r.NEW_GROUPS},
                    "validity": {str(n): "VALID" for n in range(24)},
                    "producer_sequence": {str(n): 1 for n in range(24)}}
        with mock.patch.object(i.c, "motion_evidence", return_value=evidence) as check:
            i.r.motion_evidence({}, "new", control=True)
        check.assert_called_once_with({}, motion_argv_size=15, control=True)

    def test_exchange_keeps_gate_and_changes_drop_after_files(self):
        calls = []
        data = manifest()
        with mock.patch.object(i, "view", side_effect=lambda d: d), \
             mock.patch.object(i.r, "exchange", side_effect=lambda *a, **k: calls.append("files")), \
             mock.patch.object(i.c, "create_exact", side_effect=lambda *a: calls.append("add")), \
             mock.patch.object(i.c, "remove_exact", side_effect=lambda *a: calls.append("remove")), \
             mock.patch.object(i.c, "ctl", side_effect=lambda *a: calls.append("reload")), \
             mock.patch.object(i.r, "verify_blocked", side_effect=lambda *a: calls.append("verify")):
            i.exchange(data, "new")
            i.exchange(data, "old")
        self.assertEqual(calls, ["files", "add", "reload", "verify", "files", "remove", "reload", "verify"])


class TransactionTests(TestCase):
    def setUp(self):
        self.data = manifest()
        self.calls = []
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        for obj, names in ((i, ("checkout", "view", "block", "exchange", "finish", "phase")),
                           (i.f, ("current_units",)),
                           (i.r, ("other_fences", "verify_files", "unit_layout", "stop", "start",
                                  "can_now", "expected_can", "motion_evidence", "preserved")),
                           (i.c, ("exists", "owner_checks", "ready_peripherals", "remove_exact"))):
            for name in names:
                self.stack.enter_context(mock.patch.object(obj, name,
                    side_effect=lambda *a, n=name, **kw: self.calls.append(n)))
        i.view.side_effect = lambda d: deepcopy(d)
        i.checkout.side_effect = lambda: "head"
        i.phase.side_effect = lambda d, p: d.update(phase=p)
        i.f.current_units.side_effect = lambda: self.data["baseline"]["units"]
        i.c.exists.side_effect = lambda *_: False
        i.c.owner_checks.side_effect = lambda: (None, lambda: {}, None)
        i.r.motion_evidence.side_effect = lambda *_: {"sch": "s", "motion": "m", "generation": "g", "epochs": {}}
        self.data["baseline"]["motion"] = i.f.pair(i.r.motion_evidence({}, "new"))
        i.r.can_now.side_effect = i.r.expected_can.side_effect = lambda *_: "can"
        i.r.start.side_effect = lambda *a, **kw: self.calls.append("start") or {}

    def test_apply_and_rollback_select_different_paired_modes(self):
        i.apply(self.data, "approved", "new")
        self.assertLess(self.calls.index("block"), self.calls.index("stop"))
        self.assertLess(self.calls.index("stop"), self.calls.index("exchange"))
        self.assertLess(self.calls.index("exchange"), self.calls.index("start"))
        self.assertEqual(i.r.start.call_args.kwargs, {"control": True})
        self.assertEqual(i.r.stop.call_args.kwargs, {"allow_control": False})
        self.data["phase"] = "APPLIED"
        i.apply(self.data, "approved", "old")
        self.assertEqual(i.r.start.call_args.kwargs, {"control": False})
        self.assertEqual(i.r.stop.call_args.kwargs, {"allow_control": True})
        self.assertEqual(i.r.start.call_args.args[0]["baseline"]["candidate"]["files"],
                         self.data["baseline"]["installed"])

    def test_no_exchange_if_owner_not_stopped(self):
        i.r.stop.side_effect = RuntimeError("owner present")
        with self.assertRaisesRegex(RuntimeError, "owner present"):
            i.apply(self.data, "approved", "new")
        i.exchange.assert_not_called()
        i.r.start.assert_not_called()

    def test_no_mutation_for_bad_approval_or_can_change(self):
        with self.assertRaises(RuntimeError):
            i.apply(self.data, "wrong", "new")
        i.r.can_now.side_effect = lambda: "different"
        with self.assertRaisesRegex(RuntimeError, "CAN configuration changed"):
            i.apply(self.data, "approved", "new")
        i.block.assert_not_called()
        i.r.stop.assert_not_called()

    def test_start_failure_refences_without_retry(self):
        i.r.start.side_effect = RuntimeError("mode mismatch")
        with self.assertRaisesRegex(RuntimeError, "mode mismatch"):
            i.apply(self.data, "approved", "new")
        i.r.start.assert_called_once()
        self.assertEqual(i.block.call_count, 2)
        self.assertEqual(i.r.stop.call_args.kwargs, {"allow_control": True})
        i.finish.assert_not_called()


if __name__ == "__main__":
    main()
