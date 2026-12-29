"""No hardware: exact IDLE baseline, fixed exchange scope and paired transaction."""
from contextlib import ExitStack
from copy import deepcopy
from pathlib import Path
from unittest import TestCase, main, mock

from deployment.motion import stabilization_release as s


def manifest():
    scope = s.i.scope()
    return {"phase": "STAGED", "approval": "approved", "head": "head", "parent": "parent",
            "archives": scope, "baseline": {"units": {}, "identities": {},
                "motion": {"sch": "s", "motion": "m", "generation": "g", "epochs": {}},
                "installed": {p: "old" for p in scope}, "web": {"app": "old", "dist": "old"},
                "candidate": {"files": {p: "new" for p in scope}, "web": {"app": "old", "dist": "new"}}}}


class ScopeTests(TestCase):
    def test_only_two_binaries_from_build(self):
        build = Path("/tmp/build")
        sources = s.sources(build)
        self.assertEqual({p for p, (src, _) in sources.items() if src != p}, s.CHANGE)
        self.assertEqual(set(sources), set(s.i.DESTS))
        self.assertEqual(len(s.CHANGE), 2)

    def test_parent_must_be_exact_applied_idle(self):
        with mock.patch.object(s.i, "load", return_value={"phase": "APPLIED", "head": s.BASE_HEAD}), \
             mock.patch.object(s.stage, "sha", return_value="parent"):
            self.assertEqual(s.parent()[1], "parent")
        for prior in ({"phase": "STAGED", "head": s.BASE_HEAD},
                      {"phase": "APPLIED", "head": "unknown"}):
            with mock.patch.object(s.i, "load", return_value=prior):
                with self.assertRaisesRegex(RuntimeError, "Expected applied IDLE"):
                    s.parent()

    def test_parent_hash_and_control_drop(self):
        data = manifest()
        with mock.patch.object(s, "parent", return_value=({}, "other")):
            with self.assertRaisesRegex(RuntimeError, "manifest changed"):
                s.verify_parent(data)
        with mock.patch.object(s, "parent", return_value=({}, "parent")), \
             mock.patch.object(s.c, "exists", return_value=False):
            with self.assertRaisesRegex(RuntimeError, "CONTROL profile missing"):
                s.verify_parent(data)


class InventoryTests(TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.prior = manifest()
        self.prior["baseline"]["unit_files"] = {str(s.i.DROP): s.i.DROP_HASH}
        self.prior["baseline"]["preserved"] = {}
        self.prior["baseline"]["units"] = {s.c.MOTION: {"DropInPaths": str(s.i.DROP)}}
        for path in self.prior["archives"]:
            self.prior["baseline"]["candidate"]["files"][path] = "installed"
        self.receipt = {"head": "head", "files": {p: "installed" for p in self.prior["archives"]},
                        "web": {"app": "old", "dist": "new-dist"}, "bindings": {}}
        for path in s.CHANGE:
            self.receipt["files"][str(path)] = "new-bin"
        self.receipt["files"][str(s.inv.CORE / "bin/yorik_ssm")] = "rebuilt-not-exchanged"
        for obj, name, value in (
            (s, "parent", (self.prior, "parent")), (s, "checkout", "head"),
            (s.i, "view", deepcopy(self.prior)), (s.i, "read_candidate", self.receipt),
            (s.r, "other_fences", None), (s.r, "verify_files", None),
            (s.r, "unit_layout", None), (s.r, "preserved", None),
            (s.r, "can_now", {}), (s.r, "expected_can", {}),
            (s.r, "motion_evidence", self.prior["baseline"]["motion"]),
            (s.c, "owner_checks", (None, lambda: {}, None)), (s.c, "ready_peripherals", None),
            (s.f, "current_units", self.prior["baseline"]["units"]),
        ):
            self.stack.enter_context(mock.patch.object(obj, name, return_value=value))
        self.stack.enter_context(mock.patch.object(s.c, "exists", side_effect=lambda p: p == s.i.DROP))

    def test_candidate_retains_existing_hashes(self):
        # The installed app must match the candidate app, but dist changes.
        data, _ = s.inspect(Path("/tmp/build"))
        base = data["baseline"]
        for path in data["archives"]:
            expected = "new-bin" if Path(path) in s.CHANGE else "installed"
            self.assertEqual(base["candidate"]["files"][path], expected)
        self.assertEqual(base["candidate"]["web"], self.receipt["web"])
        self.assertEqual(data["parent"], "parent")
        s.r.verify_files.assert_called_once_with(self.prior, "new")
        s.r.motion_evidence.assert_called_once_with({}, "new", control=True)
        self.assertEqual(data["approval"], s.stage.token({k: v for k,v in data.items() if k not in ("phase","approval")}))

    def test_backend_or_retained_contract_change_rejected(self):
        self.receipt["web"]["app"] = "unexpected"
        with self.assertRaisesRegex(RuntimeError, "Backend changes"):
            s.inspect(Path("/tmp/build"))
        self.receipt["web"]["app"] = "old"
        self.receipt["files"][str(s.inv.SCH_BINDING)] = "unexpected"
        with self.assertRaisesRegex(RuntimeError, "Retained control artifact differs"):
            s.inspect(Path("/tmp/build"))


class TransactionTests(TestCase):
    def setUp(self):
        self.data = manifest()
        self.calls = []
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        for obj, names in (
            (s, ("checkout", "verify_parent")),
            (s.i, ("block", "phase", "finish", "exchange")),
            (s.r, ("other_fences", "verify_files", "preserved", "can_now", "expected_can", "unit_layout",
                   "motion_evidence", "stop", "exchange", "start")),
            (s.c, ("exists", "owner_checks", "ready_peripherals", "remove_exact")),
            (s.f, ("current_units",)),
        ):
            for name in names:
                self.stack.enter_context(mock.patch.object(obj, name,
                    side_effect=lambda *a, n=name, **kw: self.calls.append(n)))
        s.checkout.side_effect = lambda: "head"
        s.i.phase.side_effect = lambda data, phase, **kw: data.update(phase=phase)
        s.c.exists.side_effect = lambda _: False
        s.f.current_units.side_effect = lambda: self.data["baseline"]["units"]
        s.c.owner_checks.side_effect = lambda: (None, lambda: {}, None)
        s.r.motion_evidence.side_effect = lambda *a, **k: self.data["baseline"]["motion"]
        s.r.start.side_effect = lambda *a, **k: self.calls.append("start") or {}

    def test_both_directions_keep_control_and_archive(self):
        s.apply(self.data, "approved", "new")
        self.assertLess(self.calls.index("block"), self.calls.index("stop"))
        self.assertLess(self.calls.index("stop"), self.calls.index("exchange"))
        self.assertLess(self.calls.index("exchange"), self.calls.index("start"))
        s.r.exchange.assert_called_once_with(self.data, "new", bundle=s.BUNDLE)
        s.i.exchange.assert_not_called()  # historical drop-in mutation not used
        self.assertEqual(s.r.start.call_args.kwargs, {"control": True})
        self.assertEqual(s.r.stop.call_args.kwargs, {"allow_control": True})
        self.data["phase"] = "APPLIED"
        s.apply(self.data, "approved", "old")
        self.assertEqual(s.r.start.call_args.kwargs, {"control": True})
        self.assertEqual(s.r.start.call_args.args[0]["baseline"]["candidate"]["files"],
                         self.data["baseline"]["installed"])
        s.i.finish.assert_called_with(self.data, "old", bundle=s.BUNDLE)

    def test_preflight_bad_approval_or_stale_owner_no_mutation(self):
        with self.assertRaisesRegex(RuntimeError, "approval"):
            s.apply(self.data, "wrong", "new")
        s.f.current_units.side_effect = lambda: {"changed": 1}
        with self.assertRaisesRegex(RuntimeError, "PIDs changed"):
            s.apply(self.data, "approved", "new")
        s.i.block.assert_not_called()
        s.r.stop.assert_not_called()
        s.r.exchange.assert_not_called()

    def test_retirement_unconfirmed_no_exchange(self):
        s.r.stop.side_effect = RuntimeError("retirement missing")
        with self.assertRaisesRegex(RuntimeError, "retirement missing"):
            s.apply(self.data, "approved", "new")
        s.r.exchange.assert_not_called()
        s.r.start.assert_not_called()
        s.i.finish.assert_not_called()
        self.assertEqual(self.data["phase"], "MAINTENANCE")

    def test_start_failure_refences_without_retry(self):
        s.r.start.side_effect = RuntimeError("new pair not ready")
        with self.assertRaisesRegex(RuntimeError, "new pair not ready"):
            s.apply(self.data, "approved", "new")
        s.r.start.assert_called_once()
        self.assertEqual(s.i.block.call_count, 2)
        s.i.finish.assert_not_called()
        self.assertEqual(self.data["phase"], "MAINTENANCE")


if __name__ == "__main__":
    main()
