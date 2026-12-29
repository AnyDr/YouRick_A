"""No systemd, CAN or installed paths: Web exchange/rollback contracts."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, call

P = Path(__file__).resolve().parents[1] / "deployment/motion/web_release.py"
spec = importlib.util.spec_from_file_location("motion_web_release", P)
r = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r)


class WebReleaseTests(unittest.TestCase):
    def setUp(self):
        self.data = {"old": "prior", "new": "candidate", "phase": "PREPARED"}

    def test_pair_accepts_both_complete_profiles_not_mixed(self):
        r.validate_pair(self.data, "prior", "candidate")
        r.validate_pair(self.data, "candidate", "prior")
        for a, b in [("prior", "prior"), ("candidate", "candidate"), ("unknown", "prior")]:
            with self.assertRaises(RuntimeError):
                r.validate_pair(self.data, a, b)

    def test_real_atomic_directory_exchange_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            live, archive = root / "web", root / "archive"
            live.mkdir()
            archive.mkdir()
            slot = archive / "alternate"
            slot.mkdir()
            for path, value in ((live, "old"), (slot, "new")):
                (path / "index").write_text(value)
            data = {"old": r.digest(live), "new": r.digest(slot)}
            def pair(d):
                current, alternate = r.digest(live), r.digest(slot)
                r.validate_pair(d, current, alternate)
                return current, alternate
            with patch.multiple(r, LIVE=live, ARCHIVE=archive, SLOT=slot, pair=pair):
                r.exchange_to(data, "new", data["old"])
                self.assertEqual((live / "index").read_text(), "new")
                self.assertEqual((slot / "index").read_text(), "old")
                r.exchange_to(data, "old", data["new"])
                self.assertEqual((live / "index").read_text(), "old")
                self.assertEqual((slot / "index").read_text(), "new")
                r.exchange_to(data, "old", data["old"])
                self.assertEqual((live / "index").read_text(), "old")

    def test_switch_only_web_and_reject_failed_retirement(self):
        idle = {"ActiveState": "inactive", "MainPID": "0"}
        for active in (True, False):
            with patch.multiple(r, snapshot=lambda _: {}, pair=lambda _: ("prior", "candidate")), \
                 patch.object(r, "properties", return_value=idle), \
                 patch.object(r, "grant", return_value={"active": active, "fault": False}), \
                 patch.object(r.Identities, "load") as ids, patch.object(r, "no_process"), \
                 patch.object(r, "phase"), patch.object(r, "exchange_to") as change, \
                 patch.object(r, "ready", return_value={}), patch.object(r, "ctl") as ctl:
                ids.return_value.web_uid = 555
                if active:
                    with self.assertRaisesRegex(RuntimeError, "grant not retired"):
                        r.switch(self.data, {}, "new")
                    change.assert_not_called()
                    ctl.assert_called_once_with("stop", r.WEB)
                else:
                    # Final pair is checked independently; fake unchanged
                    # digest deliberately fails, and cannot report APPLIED.
                    with self.assertRaisesRegex(RuntimeError, "artifact changed"):
                        r.switch(self.data, {}, "new")
                    change.assert_called_once()
                    self.assertEqual(ctl.call_args_list, [call("stop", r.WEB), call("start", r.WEB)])

    def test_successful_switch_reports_applied(self):
        with patch.object(r, "snapshot", return_value={"pid": 1}), \
             patch.object(r, "pair", side_effect=[("prior", "candidate"), ("prior", "candidate"), ("candidate", "prior")]), \
             patch.object(r, "properties", return_value={"ActiveState": "inactive", "MainPID": "0"}), \
             patch.object(r, "grant", return_value={"active": False, "fault": False}), \
             patch.object(r.Identities, "load"), patch.object(r, "no_process"), \
             patch.object(r, "phase") as phase, patch.object(r, "ctl") as ctl, \
             patch.object(r, "ready", return_value={"motion": "same"}), patch.object(r, "exchange_to"):
            r.switch(self.data, {}, "new")
            self.assertEqual(phase.call_args_list, [call(self.data, "SWITCHING"), call(self.data, "APPLIED")])
            self.assertEqual(ctl.call_args_list, [call("stop", r.WEB), call("start", r.WEB)])

    def test_baseline_drift_prevents_exchange(self):
        with patch.object(r, "snapshot", side_effect=[{"pid": 1}, {"pid": 2}]), \
             patch.object(r, "pair", return_value=("prior", "candidate")), \
             patch.object(r, "properties", return_value={"ActiveState": "inactive", "MainPID": "0"}), \
             patch.object(r, "grant", return_value={"active": False, "fault": False}), \
             patch.object(r.Identities, "load"), patch.object(r, "no_process"), \
             patch.object(r, "phase"), patch.object(r, "ctl"), patch.object(r, "exchange_to") as change:
            with self.assertRaisesRegex(RuntimeError, "Baseline changed"):
                r.switch(self.data, {}, "new")
            change.assert_not_called()


if __name__ == "__main__":
    unittest.main()
