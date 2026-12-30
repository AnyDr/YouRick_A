"""Installer acceptance at source level; no installed mutation or hardware."""
from contextlib import ExitStack
from copy import deepcopy
import json
from pathlib import Path
import tempfile
from unittest import TestCase, main, mock

from deployment import install as d


class RequestTests(TestCase):
    def setUp(self):
        self.req = json.loads((d.ROOT / "deployment/release_manifest.json").read_text())

    def test_actual_b6_scope(self):
        self.assertEqual(d.validate_request(self.req), self.req)
        self.assertEqual(set(self.req["artifacts"]), {"motion", "sch", "libraries/sch/client.py",
            "binding/sch_command_v1", "web"})

    def test_unknown_paths_commands_duplicate_empty_bad_hash_and_traversal(self):
        for bad in ({"artifacts": ["/etc/passwd"]}, {"artifacts": ["motion", "motion"]},
                    {"artifacts": []}, {"id": "../older"}, {"commands": ["reboot"]},
                    {"qualification_log": "bad"}, {"probes": {"../../etc/passwd": "a"*64}}):
            with self.subTest(bad=bad), self.assertRaises(RuntimeError):
                d.validate_request({**self.req, **bad})

    def test_existing_copies_only_explicit_binding_closure(self):
        build = Path("/candidate")
        cat = d.catalog(build)
        installed = {}
        for key in ("motion", "sch", "libraries/sch/client.py",
                    "binding/sch_command_v1"):
            installed[key] = ([row for row in cat[key] if row[0] == d.inv.SCH_BINDING]
                              if key.startswith("binding/") else cat[key])
        # B6 target has no standalone Motion Python binding; its native
        # consumers and the build receipt still cover the Motion contract.
        receipt = {"files": {str(cat[k][0][0]): "same" for k in ("motion", "sch")},
                   "bindings": {"web-generated/" + rows[0][0].name: "same"
                     for k, rows in installed.items() if k.startswith("binding/")}}
        with mock.patch.object(d.stage, "sha", return_value="same"), \
             mock.patch.object(d, "git", return_value=d.inv.blob(
                 (d.ROOT/"libraries/sch/client.py").read_bytes())):
            items = d.select(build, self.req, receipt, installed)
            self.assertEqual(len(items), 4)
            self.assertNotIn("binding/motion_command_v1", installed)
            self.assertFalse(d.logger_selected(items))
            self.assertNotIn(d.inv.CORE/"bin/yorik_ssm", items)
            with self.assertRaisesRegex(RuntimeError, "No installed"):
                d.select(build, {**self.req, "artifacts": ["sdh"]}, receipt, installed)
            with self.assertRaisesRegex(RuntimeError, "No installed destination for binding/motion_command_v1"):
                d.select(build, {**self.req, "artifacts": [*self.req["artifacts"],
                       "binding/motion_command_v1"]}, receipt, installed)
        # Both selected and unchanged counterpart copies must be checked.
        unselected = cat["binding/sdh_state_v1"][:2]
        installed["binding/sdh_state_v1"] = unselected
        receipt["bindings"]["web-generated/sdh_state_v1_pb2.py"] = "new"
        with mock.patch.object(d.stage, "sha", return_value="same"), \
             mock.patch.object(d, "git", return_value=d.inv.blob(
                 (d.ROOT/"libraries/sch/client.py").read_bytes())), \
             self.assertRaisesRegex(RuntimeError, "Select changed installed binding"):
            d.select(build, self.req, receipt, installed)

    def test_lightweight_receipt_needs_no_registry11_build(self):
        import hashlib
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "source-head").write_text("a"*40 + "\n")
            (root / "qualification.log").write_text("tests\nPASS\n")
            (root / "motion").mkdir()
            (root / "motion/yorik_motion").write_bytes(b"candidate")
            with mock.patch.object(d.stage, "checkout_head", return_value="a"*40):
                req = d.describe(root, "motion-next", ["motion"], "PASS", [])
            self.assertEqual(req["artifact_hashes"],
                {"motion": hashlib.sha256(b"candidate").hexdigest()})
            self.assertIsNone(req["build_receipt"])
            with mock.patch.object(d, "checkout"), \
                 mock.patch.object(d.inv, "blob", return_value=d.inv.NEW_BLOB), \
                 mock.patch.object(d, "regenerate", return_value={}), \
                 mock.patch.object(d.stage, "build_inventory") as legacy_build:
                receipt = d.candidate(root, req)
                self.assertEqual(receipt["files"][str(d.NATIVE["motion"][0])],
                                 req["artifact_hashes"]["motion"])
                legacy_build.assert_not_called()
                (root / "qualification.log").write_text("FAIL\n")
                with self.assertRaisesRegex(RuntimeError, "Qualification log"):
                    d.candidate(root, req)

    def test_changed_wire_requires_native_consumers(self):
        build = Path("/candidate")
        key = "binding/motion_command_v1"
        installed = {key: d.catalog(build)[key][:1]}
        dest, src, _ = installed[key][0]
        receipt = {"bindings": {"web-generated/" + dest.name: "new"}}
        with mock.patch.object(d.stage, "sha", side_effect=lambda p, *_: "new" if p == src else "old"):
            with self.assertRaisesRegex(RuntimeError, "Select wire consumers"):
                d.select(build, {**self.req, "artifacts": [key]}, receipt, installed)

    def test_logger_and_vision_share_the_catalog(self):
        cat = d.catalog(Path("/candidate"))
        self.assertTrue(d.logger_selected([cat["logger/store.py"][0][0]]))
        self.assertFalse(d.logger_selected([cat["vision/manager.py"][0][0]]))
        self.assertEqual(cat["storage/media_delivery.py"][0][1],
                         cat["storage/media_delivery.py"][1][1])
        self.assertEqual(d.units({"logger": False}), d.r.STOP_ORDER)
        self.assertEqual(d.units({"logger": True}), (*d.r.STOP_ORDER, d.incident.LOGGER))


class PreservedUnitsTests(TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.rows = {unit: {"ActiveState": "active",
                           "MainPID": "120" if unit == d.incident.LOGGER else "0",
                           "FragmentPath": "/etc/systemd/system/" + unit,
                           "DropInPaths": "", "UnitFileState": "enabled"}
                     for unit in d.c.PRESERVED}
        self.data = {"logger": False, "baseline": {"units": deepcopy(self.rows),
                     "preserved": {}}, "retained_exec": {}}
        self.stack.enter_context(mock.patch.object(d.c, "props",
            side_effect=lambda unit, *_: self.rows[unit]))
        self.stack.enter_context(mock.patch.object(d, "check_known"))
        self.stack.enter_context(mock.patch.object(d.r, "can_now", return_value={"same": True}))
        self.stack.enter_context(mock.patch.object(d.r, "expected_can", return_value={"same": True}))

    def test_completed_oneshots_are_preserved(self):
        self.assertEqual(d.preserved(self.data), self.rows)

    def test_inactive_oneshot_missing_logger_and_unit_drift_rejected(self):
        for unit, key, bad in (
            ("yorik-network-boot.service", "ActiveState", "inactive"),
            ("yorik-operator-isolation.service", "ActiveState", "failed"),
            ("yorik-network-boot.service", "MainPID", "123"),
            (d.incident.LOGGER, "MainPID", "0"),
            ("yorik-operator-isolation.service", "DropInPaths", "/unexpected.conf"),
        ):
            with self.subTest(unit=unit, key=key):
                old = self.rows[unit][key]
                self.rows[unit][key] = bad
                try:
                    with self.assertRaisesRegex(RuntimeError, "Independent owner changed"):
                        d.preserved(self.data)
                finally:
                    self.rows[unit][key] = old

    def test_logger_update_only_excludes_logger(self):
        self.data["logger"] = True
        self.rows[d.incident.LOGGER]["ActiveState"] = "inactive"
        self.assertEqual(set(d.preserved(self.data)), set(d.c.PRESERVED) - {d.incident.LOGGER})


class LifecycleTests(TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.folder = Path("/release/r")
        self.data = {"phase": "STAGED", "approval": "approved", "head": "head",
             "parent": {"path": "/previous", "sha256": "parent"},
             "request": {"source_head": "source"}, "logger": False,
             "ledger": {"generation": "log"}, "baseline": {"units": {}, "identities": {},
               "motion": {}, "installed": {"bin": "old"}, "web": {"app": "old"},
               "candidate": {"files": {"bin": "new"}, "web": {"app": "new"}}}}
        self.calls = []
        for obj, names in (
            (d, ("checkout", "preserved", "phase", "layout", "block", "stop", "exchange", "start")),
            (d.r, ("other_fences", "verify_files", "motion_evidence")),
            (d.c, ("exists", "owner_checks", "ready_peripherals", "remove_exact", "ctl")),
            (d.f, ("current_units", "pair")),
            (d.incident.s, ("verify_receipts", "ledger")),
            (d.stage, ("sha",)),
        ):
            for name in names:
                self.stack.enter_context(mock.patch.object(obj, name,
                    side_effect=lambda *a, n=name, **kw: self.calls.append(n)))
        d.checkout.side_effect = lambda _: "head"
        d.stage.sha.side_effect = lambda *a: "parent"
        d.phase.side_effect = lambda folder, data, value: data.update(phase=value)
        d.preserved.side_effect = lambda *_: {"logger": "same"}
        d.c.exists.side_effect = lambda _: False
        d.c.owner_checks.side_effect = lambda: (None, lambda: {}, None)
        d.f.current_units.side_effect = lambda: {}
        d.f.pair.side_effect = lambda _: {}
        d.r.motion_evidence.side_effect = lambda *a, **kw: {}
        d.start.side_effect = lambda *a: self.calls.append("start") or {"motion": "new"}
        d.incident.s.ledger.side_effect = lambda: {"generation": "log"}

    def test_single_transaction_apply_rollback(self):
        d.apply(self.folder, self.data, "approved", "new")
        self.assertEqual(self.data["phase"], "APPLIED")
        self.assertLess(self.calls.index("block"), self.calls.index("stop"))
        self.assertLess(self.calls.index("stop"), self.calls.index("exchange"))
        self.assertLess(self.calls.index("exchange"), self.calls.index("start"))
        d.exchange.assert_called_once_with(self.folder, self.data, "new")
        d.apply(self.folder, self.data, "approved", "old")
        self.assertEqual(self.data["phase"], "ROLLED_BACK")
        self.assertEqual(d.start.call_args.args[0]["baseline"]["candidate"]["files"], {"bin": "old"})

    def test_wrong_approval_changed_parent_or_owner_no_mutation(self):
        with self.assertRaisesRegex(RuntimeError, "approval"):
            d.apply(self.folder, self.data, "wrong", "new")
        d.stage.sha.side_effect = lambda *a: "drift"
        with self.assertRaisesRegex(RuntimeError, "parent changed"):
            d.apply(self.folder, self.data, "approved", "new")
        d.stage.sha.side_effect = lambda *a: "parent"
        d.f.current_units.side_effect = lambda: {"new": "pid"}
        with self.assertRaisesRegex(RuntimeError, "PIDs changed"):
            d.apply(self.folder, self.data, "approved", "new")
        d.block.assert_not_called()
        d.exchange.assert_not_called()

    def test_retirement_failure_does_not_exchange(self):
        d.stop.side_effect = RuntimeError("retirement missing")
        with self.assertRaisesRegex(RuntimeError, "retirement missing"):
            d.apply(self.folder, self.data, "approved", "new")
        self.assertEqual(self.data["phase"], "MAINTENANCE")
        d.exchange.assert_not_called()

    def test_start_failure_refenced_without_automatic_rollback(self):
        d.start.side_effect = RuntimeError("start missing")
        with self.assertRaisesRegex(RuntimeError, "start missing"):
            d.apply(self.folder, self.data, "approved", "new")
        self.assertEqual(self.data["phase"], "MAINTENANCE")
        self.assertEqual(d.block.call_count, 2)
        self.assertEqual(d.stop.call_count, 2)
        d.exchange.assert_called_once()
        d.start.assert_called_once()


class ArchiveTests(TestCase):
    def test_retained_inventory_rolls_forward_or_back(self):
        data = {"archives": {"motion": {"mode": 0o755}}, "retained_exec": {"sdh": "same"},
                "baseline": {"preserved": {"binding": "same"}, "installed": {"motion": "old"},
                             "web": {"app": "old", "dist": "same"}, "candidate": {"files": {"motion": "new"},
                                                                  "web": {"app": "new", "dist": "same"}}}}
        self.assertEqual(d.known(data, "new"),
                         {"binding": ("same", 0o644), "sdh": ("same", 0o755), "motion": ("new", 0o755)})
        self.assertEqual(d.known(data, "old")["motion"], ("old", 0o755))
        self.assertEqual(d.web_changes(data), {"app"} if "app" in d.release.WEB_PATHS else set())

    def test_unchanged_web_needs_no_backup(self):
        data = {"baseline": {"installed": {}, "candidate": {"files": {}, "web": {"app": "x", "dist": "y"}},
                             "web": {"app": "x", "dist": "y"}}}
        self.assertEqual(d.web_changes(data), set())


if __name__ == "__main__":
    main()
