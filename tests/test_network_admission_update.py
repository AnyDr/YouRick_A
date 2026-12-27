"""Nonprivileged checks of the optional historical network-rule baseline."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"deployment/core"))
import update_network_admission as u


class NetworkAdmissionUpdateTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.rule=Path(temp.name)/"50-yorik-network.rules"
        self.other=Path(temp.name)/"required.py"
        self.inventory={self.rule:(Path("/candidate/rule"),0o644)}
        source=u.SOURCE[u.RULE]
        for name,value in (("RULE",self.rule),("SOURCE",{self.rule:source}),
                           ("trusted",lambda p:None)):
            patcher=patch.object(u,name,value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_absence_only_allowed_for_rule_before_exchange(self):
        self.assertEqual(u.observe(self.inventory,pre_exchange=True),{self.rule:None})
        with patch.object(u,"installed_sha",side_effect=FileNotFoundError) as sha:
            with self.assertRaises(FileNotFoundError):
                u.observe(self.inventory)
            sha.assert_called_once_with(self.rule,0o644)
            sha.reset_mock()
            with self.assertRaises(FileNotFoundError):
                u.observe({**self.inventory,self.other:(Path("/candidate/required"),0o644)},
                          pre_exchange=True)
            sha.assert_called_once_with(self.other,0o644)

    def test_existing_rule_must_match_historical_blob(self):
        self.rule.write_text("unexpected")
        with patch.object(u,"match",side_effect=RuntimeError("Unexpected revision")) as match:
            with self.assertRaisesRegex(RuntimeError,"Unexpected revision"):
                u.observe(self.inventory,pre_exchange=True)
            match.assert_called_once_with(self.rule,u.OLD[u.SOURCE[self.rule]])
        with patch.object(u,"match") as match,patch.object(u,"installed_sha",return_value="sha"):
            self.assertEqual(u.observe(self.inventory,pre_exchange=True),{self.rule:"sha"})
            match.assert_called_once()

    def test_dangling_symlink_is_not_absence(self):
        self.rule.symlink_to(self.other)
        with patch.object(u,"match",side_effect=RuntimeError("Untrusted rule")) as match:
            with self.assertRaisesRegex(RuntimeError,"Untrusted rule"):
                u.observe(self.inventory,pre_exchange=True)
            match.assert_called_once()
