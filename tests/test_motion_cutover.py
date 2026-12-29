"""Release transaction checks without systemd, root, hardware or CAN."""
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from deployment.motion import cutover as c


def digest(data):
    return hashlib.sha256(data).hexdigest()


class TransactionTests(unittest.TestCase):
    def setUp(self):
        self.baseline = {"monitor": {"generation": "old-sdh"}, "sch": {"generation": "old-sch"}}
        self.after = {"monitor": {"generation": "new-sdh"}, "sch": {"generation": "new-sch"}}
        self.inv = {"head": "head", "identities": self.baseline}
        self.data = {"phase": "STAGED", "approval": "approved", "inventory": self.inv}
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.calls = []
        self.mocks = {}
        for name in ("verify_files", "verify_unit_files", "other_fences", "preserved", "can_ready",
                     "block", "stop", "verify_blocked", "exchange", "provision", "ctl",
                     "layout", "start", "ready_peripherals", "motion_evidence", "finish", "remove_exact", "refence"):
            mock = self.stack.enter_context(patch.object(c, name))
            mock.side_effect = lambda *a, _name=name, **kw: self.calls.append((_name, a[1:] if a and a[0] is self.data else a, kw))
            self.mocks[name] = mock
        self.mocks["preserved"].side_effect = lambda *_: {"logger": 99}
        self.mocks["start"].side_effect = self.start
        self.mocks["motion_evidence"].side_effect = lambda *_: {"validity": {"battery": "VALID"}}
        self.mocks["finish"].side_effect = lambda data, new: self.phase(data, "APPLIED" if new else "ROLLED_BACK")
        self.stack.enter_context(patch.object(c, "phase", side_effect=self.phase))
        self.stack.enter_context(patch.object(c, "exists", return_value=False))
        self.stack.enter_context(patch.object(c.stage, "checkout_head", return_value="head"))
        self.stack.enter_context(patch.object(c.stage, "installed_inventory", return_value={"identities": self.baseline}))
        self.stack.enter_context(patch.object(c, "owner_checks", return_value=(Mock(), lambda: self.baseline, Mock())))

    def start(self, data, *, new):
        self.calls.append(("start", (), {"new": new}))
        return self.after

    def phase(self, data, new):
        self.calls.append(("phase", (new,), {}))
        data["phase"] = new

    def test_apply_stops_before_exchange_and_starts_after_provision(self):
        c.apply(self.data, "approved")
        labels = [x[0] for x in self.calls]
        self.assertLess(labels.index("block"), labels.index("stop"))
        self.assertLess(labels.index("stop"), labels.index("exchange"))
        self.assertLess(labels.index("exchange"), labels.index("provision"))
        self.assertLess(labels.index("provision"), labels.index("start"))
        self.assertEqual(self.data["phase"], "APPLIED")
        self.mocks["exchange"].assert_called_once_with(self.data, "new")
        self.mocks["refence"].assert_not_called()

    def test_failed_stop_never_exchanges(self):
        self.mocks["stop"].side_effect = RuntimeError("owner present")
        with self.assertRaisesRegex(RuntimeError, "owner present"):
            c.apply(self.data, "approved")
        self.mocks["exchange"].assert_not_called()
        self.mocks["start"].assert_not_called()
        self.mocks["refence"].assert_called_once_with(self.data)
        self.assertEqual(self.data["phase"], "MAINTENANCE")

    def test_failed_start_never_claims_applied_or_auto_rolls_back(self):
        self.mocks["start"].side_effect = RuntimeError("startup failed")
        with self.assertRaisesRegex(RuntimeError, "startup failed"):
            c.apply(self.data, "approved")
        self.mocks["exchange"].assert_called_once_with(self.data, "new")
        self.mocks["finish"].assert_not_called()
        self.mocks["refence"].assert_called_once_with(self.data)
        self.assertEqual(self.data["phase"], "STARTING")

    def test_rollback_restores_only_old_profile_after_stop(self):
        self.data["phase"] = "STARTING"
        c.rollback(self.data, "approved")
        labels = [x[0] for x in self.calls]
        self.assertLess(labels.index("stop"), labels.index("exchange"))
        self.mocks["exchange"].assert_called_once_with(self.data, "old")
        self.mocks["start"].assert_called_once_with(self.data, new=False)
        self.mocks["provision"].assert_not_called()
        self.assertEqual(self.data["phase"], "ROLLED_BACK")

    def test_wrong_approval_never_blocks_or_mutates(self):
        with self.assertRaises(RuntimeError):
            c.apply(self.data, "wrong")
        self.mocks["block"].assert_not_called()
        self.mocks["exchange"].assert_not_called()

    def test_staged_abandonment_no_service_change(self):
        c.rollback(self.data, "approved")
        self.mocks["block"].assert_not_called()
        self.mocks["stop"].assert_not_called()
        self.mocks["exchange"].assert_not_called()
        self.assertEqual(self.data["phase"], "ROLLED_BACK")


class FileExchangeTests(unittest.TestCase):
    def test_load_accepts_staging_schema_and_rejects_tampered_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundle = root / "bundle"
            bundle.mkdir(mode=0o700)
            for name in ("previous", "candidate"):
                (bundle / name).mkdir(mode=0o700)
            dest = root / "artifact"
            entries = {dest: (root / "source", 0o644, True)}
            inv = {"files": {str(dest): {"old": digest(b"old"), "new": digest(b"new"), "mode": 0o644}},
                   "units": {name: {} for name in (*c.AFFECTED, *c.PRESERVED)}}
            data = {"phase": "STAGED", "inventory": inv, "approval": c.stage.token(inv),
                    "archives": {str(dest): "00-artifact"}}
            manifest = bundle / "manifest.json"
            manifest.write_bytes(c.stage.canonical(data))
            manifest.chmod(0o600)
            (bundle / "previous/00-artifact").write_bytes(b"old")
            (bundle / "candidate/00-artifact").write_bytes(b"new")
            original_sha = c.stage.sha
            with patch.object(c, "BUNDLE", bundle), patch.object(c, "expected_entries", return_value=entries), \
                 patch.object(c.stage, "trusted"), \
                 patch.object(c.stage, "sha", side_effect=lambda path, mode=None: original_sha(path)):
                self.assertEqual(c.load(), data)
                (bundle / "candidate/00-artifact").write_bytes(b"tampered")
                with self.assertRaisesRegex(RuntimeError, "Candidate archive changed"):
                    c.load()

    def test_exchange_roundtrip_preserves_unknown_and_restores_exact_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundle = root / "bundle"
            for name in ("previous", "candidate"):
                (bundle / name).mkdir(parents=True)
            existing, added = root / "existing", root / "added"
            existing.write_bytes(b"old")
            (bundle / "previous/e").write_bytes(b"old")
            (bundle / "candidate/e").write_bytes(b"new")
            (bundle / "candidate/a").write_bytes(b"added")
            data = {"inventory": {"files": {
                str(existing): {"old": digest(b"old"), "new": digest(b"new"), "mode": 0o644},
                str(added): {"old": None, "new": digest(b"added"), "mode": 0o644},
            }}, "archives": {str(existing): "e", str(added): "a"}}
            original_sha = c.stage.sha
            with patch.object(c, "BUNDLE", bundle), patch.object(c.stage, "trusted"), \
                 patch.object(c.stage, "sha", side_effect=lambda path, mode=None: original_sha(path)):
                c.exchange(data, "new")
                self.assertEqual(existing.read_bytes(), b"new")
                self.assertEqual(added.read_bytes(), b"added")
                added.write_bytes(b"unrelated")
                with self.assertRaisesRegex(RuntimeError, "Unexpected installed artifact"):
                    c.exchange(data, "old")
                self.assertEqual(existing.read_bytes(), b"new")  # no partial restore
                self.assertEqual(added.read_bytes(), b"unrelated")
                added.write_bytes(b"added")
                c.exchange(data, "old")
                self.assertEqual(existing.read_bytes(), b"old")
                self.assertFalse(added.exists())

    def test_stop_order_keeps_sdh_alive_until_motion_retired(self):
        order = []
        with patch.object(c, "verify_blocked"), patch.object(c, "absent") as absent, \
             patch.object(c, "props", return_value={"LoadState": "loaded"}), \
             patch.object(c, "ctl", side_effect=lambda *a, **k: order.append(a)):
            c.stop({})
        self.assertEqual([x[1] for x in order], list(c.STOP_ORDER))
        self.assertLess(c.STOP_ORDER.index("yorik-sch.service"), c.STOP_ORDER.index(c.MOTION))
        self.assertLess(c.STOP_ORDER.index(c.MOTION), c.STOP_ORDER.index("yorik-sdh.service"))
        absent.assert_called_once()

    def test_unknown_loaded_dropin_refuses_mixed_layout(self):
        unit = c.AFFECTED[0]
        before = {"FragmentPath": "/etc/systemd/system/" + unit,
                  "DropInPaths": "", "UnitFileState": "enabled"}
        data = {"inventory": {"units": {unit: before}}}
        changed = dict(before, DropInPaths="/etc/systemd/system/unknown.conf")
        with patch.object(c, "verify_unit_files"), patch.object(c, "props", return_value=changed):
            with self.assertRaisesRegex(RuntimeError, "Unknown or inconsistent unit layout"):
                c.verify_mixed_layout(data, loaded=False)

    def test_gate_requires_permit_or_no_marker(self):
        # The real systemd parser truth table is checked separately using
        # systemd-analyze condition; guard the exact source contract here.
        self.assertIn(b"ConditionPathExists=|!", c.GATE_BYTES)
        self.assertIn(b"ConditionPathExists=|" + str(c.PERMIT).encode(), c.GATE_BYTES)
        self.assertNotEqual(c.MARK.parent, c.PERMIT.parent)

    def test_can_preflight_is_read_only_and_rejects_wrong_queue(self):
        link = {"flags": ["UP"], "mtu": 16, "txqlen": 128, "linkinfo": {
            "info_kind": "can", "info_data": {"state": "ERROR-ACTIVE",
            "bittiming": {"bitrate": 1000000, "sample_point": "0.750"}}}}
        with patch.object(c.stage, "command", return_value=json.dumps([link])) as command:
            c.can_ready()
            command.assert_called_once_with("ip", "-j", "-details", "link", "show", "can0")
            link["txqlen"] = 10
            command.return_value = json.dumps([link])
            with self.assertRaises(RuntimeError):
                c.can_ready()


if __name__ == "__main__":
    unittest.main()
