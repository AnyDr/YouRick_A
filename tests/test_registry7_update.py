"""Registry 7 migration is limited to the policy and compiled consumers."""
from pathlib import Path
import unittest
from unittest.mock import patch
from deployment.core import update_registry7 as update


class MigrationTests(unittest.TestCase):
    def test_inventory(self):
        entries = update.specs(*(Path("/candidate") for _ in range(4)))
        self.assertEqual(len(entries), 9)
        self.assertTrue(set(update.REGISTRIES) <= entries.keys())
        self.assertNotIn(update.CMD/"bin/yorik_sch", entries)
        self.assertFalse(any("credentials" in p.parts or "generated" in p.parts or
                             str(p).startswith("/etc/") for p in entries))

    def test_baseline_mismatch_stops_before_mutation(self):
        with patch.object(update, "baseline", return_value={"one":"old"}), \
             patch.object(update, "stage_all") as stage, patch.object(update, "ctl") as ctl:
            with self.assertRaisesRegex(RuntimeError, "baseline mismatch"):
                update.apply({}, {"one":"wrong"})
            stage.assert_not_called()
            ctl.assert_not_called()


if __name__ == "__main__":
    unittest.main()
