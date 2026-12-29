"""Registry 11 staging invariants; no live service or CAN access."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from deployment.motion import registry11_stage as release


def report():
    return {
        "candidate": {"files": {"a": "candidate"}, "bindings": {"web-generated/a_pb2.py": "binding"}},
        "inspection_head": "inspection", "installed": {"a": "old"},
        "web": {"app": "old-app", "dist": "old-dist"},
        "preserved": {"/installed/a_pb2.py": "binding"},
        "units": {"motion.service": {"MainPID": "123"}},
        "unit_files": {"unit": "hash"}, "identities": {"sch": {"generation": "one"}},
        "motion": {"sch": "one", "motion": "two", "generation": "three",
                   "epochs": {"battery": "epoch"}, "validity": {"battery": "UNAVAILABLE"},
                   "producer_sequence": {"battery": 10}},
        "can0": {
            "ifname": "can0", "ifindex": 3, "flags": ["UP", "NO-CARRIER"],
            "link_type": "can", "parentbus": "spi", "parentdev": "spi0.0",
            "mtu": 16, "txqlen": 128, "operstate": "DOWN",
            "linkinfo": {"info_kind": "can", "info_data": {
                "clock": 40000000, "restart_ms": 0, "state": "BUS-OFF",
                "berr_counter": {"tx": 256, "rx": 0},
                "bittiming": {"bitrate": 1000000, "sample_point": "0.750",
                              "tq": 25, "prop_seg": 14, "phase_seg1": 15,
                              "phase_seg2": 10, "sjw": 5, "brp": 1}}}
        }
    }


class StageTests(unittest.TestCase):
    def test_approval_excludes_transient_can_and_sample_state(self):
        before = report()
        after = deepcopy(before)
        after["inspection_head"] = "new-inspector"
        after["motion"]["producer_sequence"]["battery"] = 20
        after["motion"]["validity"]["battery"] = "VALID"
        after["can0"]["flags"] = ["UP", "LOWER_UP"]
        after["can0"]["linkinfo"]["info_data"]["state"] = "ERROR-ACTIVE"
        after["can0"]["linkinfo"]["info_data"]["berr_counter"]["tx"] = 0
        self.assertEqual(release.stable(before), release.stable(after))

    def test_approval_binds_owners_files_and_generation(self):
        before = report()
        for key, subkey, value in (("units", "motion.service", {"MainPID": "999"}),
                                   ("motion", "generation", "new"),
                                   ("installed", "a", "new-hash")):
            after = deepcopy(before)
            after[key][subkey] = value
            self.assertNotEqual(release.stable(before), release.stable(after))

    def test_unexpected_can_configuration_rejected(self):
        for key, value in (("restart_ms", 1000), ("ctrlmode", ["LISTEN-ONLY"]),
                           ("clock", 20000000)):
            value_report = report()
            value_report["can0"]["linkinfo"]["info_data"][key] = value
            with self.assertRaisesRegex(RuntimeError, "Unexpected CAN0 setup"):
                release.stable(value_report)

    def test_bus_off_is_not_an_inventory_rejection(self):
        self.assertEqual(release.stable(report())["can0"]["restart_ms"], 0)

    def test_can_down_rejected(self):
        value = report()
        value["can0"]["flags"] = ["NO-CARRIER"]
        with self.assertRaisesRegex(RuntimeError, "Unexpected CAN0 setup"):
            release.stable(value)

    def test_binding_preservation(self):
        baseline = release.stable(report())
        release.verify_bindings(baseline)
        baseline["preserved"]["/installed/a_pb2.py"] = "different"
        with self.assertRaisesRegex(RuntimeError, "Preserved generated binding differs"):
            release.verify_bindings(baseline)

    def test_wrong_approval_refused_before_any_system_access(self):
        with patch.object(release.os, "getresuid", return_value=(0, 0, 0)), \
             patch.object(release.stage, "trusted") as trusted:
            with self.assertRaisesRegex(RuntimeError, "Inventory approval mismatch"):
                release.prepare(Path("/candidate"), report(), "wrong")
            trusted.assert_not_called()

    def test_archive_names_and_scope_fixed(self):
        scope = release.entries(Path("/candidate"))
        self.assertEqual(len(scope), len(release.inv.release_files(Path("/other"))))
        self.assertEqual(scope, release.entries(Path("/other")))
        self.assertEqual(len({entry["name"] for entry in scope.values()}), len(scope))
        for dest in (release.inv.SCH_BINDING, release.inv.SCH_CLIENT):
            self.assertEqual(scope[str(dest)]["mode"], 0o644)

    def test_web_tree_symlink_rejected_before_copy(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            source = path / "source"
            source.mkdir()
            (source / "bad").symlink_to("/nonexistent")
            with self.assertRaises(RuntimeError):
                release.copy_tree(source, path / "target", "anything", previous=False)
            self.assertFalse((path / "target").exists())


if __name__ == "__main__":
    unittest.main()
