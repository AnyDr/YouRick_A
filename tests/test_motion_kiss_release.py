"""KISS release-scope and transaction orchestration; no services or CAN."""
from contextlib import ExitStack
from pathlib import Path
from unittest import TestCase, main, mock

from deployment.motion import kiss_release as k


class ScopeTests(TestCase):
    def test_only_affected_artifacts_and_existing_changed_bindings(self):
        motion = k.inv.CORE / "generated/motion_command_v1_pb2.py"
        known = {str(p): ("sha", 0o644) for p in k.REQUIRED | {motion}}
        with mock.patch.object(k.c, "exists", side_effect=lambda p: str(p) in known):
            result = k.sources(Path("/build"), known)
        self.assertEqual(set(result), k.REQUIRED | {motion})
        self.assertEqual({p for p, (_, mode) in result.items() if mode == 0o755}, set(k.BINARIES))
        self.assertEqual(result[motion][0], Path("/build/web-generated/motion_command_v1_pb2.py"))

    def test_untracked_binding_missing_dependency_and_unknown_path_rejected(self):
        with mock.patch.object(k.c, "exists", return_value=True):
            with self.assertRaisesRegex(RuntimeError, "Untracked changed binding"):
                k.sources(Path("/build"), {str(p): ("sha", 0o644) for p in k.REQUIRED})
        with self.assertRaisesRegex(RuntimeError, "Missing installed"):
            k.sources(Path("/build"), {})
        with self.assertRaisesRegex(RuntimeError, "Unexpected KISS exchange"):
            k.scope(k.REQUIRED | {Path("/etc/unknown")})

    def test_previous_incident_overlay_is_authoritative(self):
        path = str(k.inv.CORE / "bin/yorik_motion")
        other = str(k.inv.SCH_BINDING)
        prior = {"archives": {path: {"mode": 0o755}}, "baseline": {
            "candidate": {"files": {path: "older"}, "web": {}}, "preserved": {other: "preserved"}}}
        current = {"baseline": {"common_bindings": {}}, "files": {path: {"new": "latest", "mode": 0o755}}}
        self.assertEqual(k.known_files(current, prior), {path: ("latest", 0o755), other: ("preserved", 0o644)})


class TransactionTests(TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.data = {"phase": "STAGED", "approval": "approved", "head": "head", "parent": "parent",
                     "ledger": {"generation": "log"}, "baseline": {
                         "units": {}, "identities": {}, "motion": {},
                         "installed": {"bin": "old"}, "web": {"app": "old"},
                         "candidate": {"files": {"bin": "new"}, "web": {"app": "new"}}}}
        self.calls = []
        for obj, names in (
            (k, ("checkout", "parent", "preserved", "phase")),
            (k.r, ("other_fences", "verify_files", "unit_layout", "motion_evidence", "block", "stop", "exchange", "start")),
            (k.c, ("exists", "owner_checks", "ready_peripherals", "remove_exact", "ctl")),
            (k.f, ("current_units", "pair")),
            (k.incident, ("verify_process_grants", "wait_ledger")),
            (k.incident.s, ("verify_receipts", "ledger")),
        ):
            for name in names:
                self.stack.enter_context(mock.patch.object(obj, name,
                    side_effect=lambda *a, n=name, **kw: self.calls.append(n)))
        k.checkout.side_effect = lambda: "head"
        k.parent.side_effect = lambda: ({}, {}, "parent")
        k.preserved.side_effect = lambda *_: {"logger": "same"}
        k.phase.side_effect = lambda data, phase: data.update(phase=phase)
        k.c.exists.side_effect = lambda _: False
        k.c.owner_checks.side_effect = lambda: (None, lambda: {}, None)
        k.f.current_units.side_effect = lambda: {}
        k.f.pair.side_effect = lambda _: {}
        k.r.motion_evidence.side_effect = lambda *a, **kw: {}
        k.r.start.side_effect = lambda *a, **kw: self.calls.append("start") or {"motion": "new"}
        k.incident.s.ledger.side_effect = lambda: {"generation": "log"}

    def test_apply_and_rollback_preserve_control_and_independent_owner(self):
        k.apply(self.data, "approved", "new")
        self.assertEqual(self.data["phase"], "APPLIED")
        self.assertLess(self.calls.index("block"), self.calls.index("stop"))
        self.assertLess(self.calls.index("stop"), self.calls.index("exchange"))
        self.assertLess(self.calls.index("exchange"), self.calls.index("start"))
        k.r.exchange.assert_called_once_with(self.data, "new", bundle=k.BUNDLE)
        k.r.start.assert_called_once()
        self.assertEqual(k.r.start.call_args.kwargs, {"control": True})
        k.apply(self.data, "approved", "old")
        self.assertEqual(self.data["phase"], "ROLLED_BACK")
        self.assertEqual(k.r.start.call_args.args[0]["baseline"]["candidate"]["files"], {"bin": "old"})
        self.assertEqual(k.r.start.call_args.kwargs, {"control": True})
        k.incident.verify_process_grants.assert_called_with("new")

    def test_bad_approval_or_changed_units_no_mutation(self):
        with self.assertRaisesRegex(RuntimeError, "approval"):
            k.apply(self.data, "wrong", "new")
        k.f.current_units.side_effect = lambda: {"unexpected": True}
        with self.assertRaisesRegex(RuntimeError, "PIDs changed"):
            k.apply(self.data, "approved", "new")
        k.r.block.assert_not_called()
        k.r.exchange.assert_not_called()

    def test_failed_retirement_no_exchange(self):
        k.r.stop.side_effect = RuntimeError("retirement missing")
        with self.assertRaisesRegex(RuntimeError, "retirement missing"):
            k.apply(self.data, "approved", "new")
        self.assertEqual(self.data["phase"], "MAINTENANCE")
        k.r.exchange.assert_not_called()
        k.r.start.assert_not_called()

    def test_failed_start_refenced_without_restart(self):
        k.r.start.side_effect = RuntimeError("start missing")
        with self.assertRaisesRegex(RuntimeError, "start missing"):
            k.apply(self.data, "approved", "new")
        self.assertEqual(self.data["phase"], "MAINTENANCE")
        self.assertEqual(k.r.block.call_count, 2)
        self.assertEqual(k.r.stop.call_count, 2)
        k.r.start.assert_called_once()


if __name__ == "__main__":
    main()
