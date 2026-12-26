"""Coordinated migration guards; no real service or root mutation."""
from pathlib import Path
import os
import tempfile
import unittest
from unittest.mock import patch

from deployment.core import update_registry5 as update


class MigrationTests(unittest.TestCase):
    def setUp(self):
        printer=patch.object(update,"print",create=True)
        printer.start()
        self.addCleanup(printer.stop)

    def test_inventory_fixed_and_no_secret_paths(self):
        entries=update.specs(*(Path("/candidate") for _ in range(5)))
        self.assertTrue(update.NEW <= entries.keys())
        self.assertIn(update.CORE/"data_registry.json",entries)
        self.assertIn(update.CMD/"contracts/data_registry.json",entries)
        self.assertNotIn(update.UNITS/update.WEB,entries)
        self.assertFalse(any("credentials" in p.parts or "deps" in p.parts for p in entries))
        self.assertTrue(all(p.is_absolute() for p in entries))

    def test_baseline_mismatch_stops_before_stage_or_service_mutation(self):
        with patch.object(update,"baseline",return_value={"one":"old"}), \
             patch.object(update,"stage_all") as stage, patch.object(update,"ctl") as ctl:
            with self.assertRaisesRegex(RuntimeError,"baseline mismatch"):
                update.apply({},{"one":"wrong"})
            stage.assert_not_called()
            ctl.assert_not_called()

    def test_stop_failure_keeps_start_fence_and_no_exchange(self):
        with tempfile.TemporaryDirectory() as work:
            folder=Path(work)
            (folder/"lock").touch()
            expected={"one":"old"}
            with patch.object(update,"JOURNAL",folder), \
                 patch.object(update,"baseline",return_value=expected), \
                 patch.object(update,"stage_all",return_value={}), \
                 patch.object(update,"idle_network"), \
                 patch.object(update,"block_start") as gate, \
                 patch.object(update,"unblock_start") as release, \
                 patch.object(update,"ctl",side_effect=RuntimeError("stop failed")), \
                 patch.object(update,"observe") as obs, \
                 patch.object(update,"exchange") as swap:
                old_umask=os.umask(0o022)
                try:
                    with self.assertRaisesRegex(RuntimeError,"stop failed"):
                        update.apply({},expected)
                finally:
                    os.umask(old_umask)
                gate.assert_called_once()
                release.assert_not_called()
                obs.assert_not_called()
                swap.assert_not_called()

    def test_gate_persistent_and_complete_before_reload(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work)
            marker=root/".migration"
            def ctl(*args):
                self.assertTrue(marker.is_file())
                self.assertTrue(all(p.is_file() for p in update.gate_paths()))
            with patch.object(update,"UNITS",root),patch.object(update,"MARK",marker), \
                 patch.object(update,"trusted"),patch.object(update,"ctl",side_effect=ctl), \
                 patch.object(update,"properties",side_effect=lambda u,*k:{"DropInPaths":str(root/(u+".d")/update.GATE)}):
                update.block_start()
                for path in update.gate_paths():
                    self.assertEqual(path.read_text(),"[Unit]\nConditionPathExists=!"+str(marker)+"\n")
            with patch.object(update,"UNITS",root),patch.object(update,"MARK",marker), \
                 patch.object(update,"root_file"),patch.object(update,"ctl"):
                update.unblock_start()
                self.assertFalse(marker.exists())
                self.assertFalse(any(p.exists() for p in update.gate_paths()))


if __name__=="__main__":
    unittest.main()
