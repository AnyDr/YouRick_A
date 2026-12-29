"""Offline release inventory contracts; no installed runtime or CAN."""
from contextlib import contextmanager
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from deployment.motion import registry11_inventory as release


class InventoryTests(unittest.TestCase):
    def revisions(self):
        old = {"schema_version": 1, "registry_revision": 10,
               "parameters": [{"id": f"old.{i}", "unit": "s"} for i in range(50)]}
        new = {"schema_version": 1, "registry_revision": 11,
               "parameters": old["parameters"] + [{"id": f"new.{i}"} for i in range(20)]}
        return old, new

    def transition(self, old, new):
        a, b = json.dumps(old).encode(), json.dumps(new).encode()
        with patch.object(release, "OLD_BLOB", release.blob(a)), \
             patch.object(release, "NEW_BLOB", release.blob(b)):
            release.policy_transition(a, b)

    def test_exact_candidate_registry(self):
        self.assertEqual(release.blob(release.REGISTRY.read_bytes()), release.NEW_BLOB)

    def test_additive_transition(self):
        self.transition(*self.revisions())

    def test_modified_old_field_rejected(self):
        old, new = self.revisions()
        new["parameters"][0] = {"id": "old.0", "unit": "m"}
        with self.assertRaisesRegex(RuntimeError, "definitions changed"):
            self.transition(old, new)

    def test_removed_id_rejected(self):
        old, new = self.revisions()
        new["parameters"][0] = {"id": "other"}
        with self.assertRaisesRegex(RuntimeError, "ID removed"):
            self.transition(old, new)

    def test_duplicate_id_rejected(self):
        old, new = self.revisions()
        new["parameters"][-1] = new["parameters"][-2]
        with self.assertRaisesRegex(RuntimeError, "cardinality"):
            self.transition(old, new)

    def test_wrong_blob_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "revision content"):
            release.policy_transition(b"{}", b"{}")

    def test_candidate_fixed_scope(self):
        build = Path("/candidate")
        entries = release.files(build)
        executable = {p.name for p, (_, mode) in entries.items() if mode == 0o755}
        self.assertEqual(executable, {"yorik_motion", "yorik_sdh", "yorik_system_monitor",
                                     "yorik_ssm", "yorik_robot_logic", "yorik_sch"})
        self.assertEqual({p for p in entries if p.name == "data_registry.json"},
                         set(release.REGISTRIES))
        self.assertFalse(any(str(p).startswith("/etc/") for p in entries))

    @contextmanager
    def historical_client_fixture(self):
        # The Registry 10 -> 11 exchange pins its historical MAN client.
        # Subsequent releases legitimately change the live checkout client.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "libraries/sch/client.py"
            source.parent.mkdir(parents=True)
            source.write_bytes(b"# Historical SCH client fixture\n")
            with patch.object(release, "ROOT", root), \
                 patch.object(release, "SCH_CLIENT_BLOB", release.blob(source.read_bytes())):
                yield source

    def test_man_binding_and_client_added_without_mutating_receipt(self):
        build = Path("/candidate")
        expected = {"files": {"old": "hash"}, "bindings": {release.SCH_BINDING_KEY: "binding"}}
        with self.historical_client_fixture(), \
             patch.object(release.stage, "sha", side_effect=["binding", "client"]):
            expanded = release.release_candidate(build, expected)
        self.assertEqual(expected["files"], {"old": "hash"})
        self.assertEqual(expanded["files"][str(release.SCH_BINDING)], "binding")
        self.assertEqual(expanded["files"][str(release.SCH_CLIENT)], "client")
        self.assertEqual(set(release.release_files(build)) - set(release.files(build)),
                         {release.SCH_BINDING, release.SCH_CLIENT})

    def test_man_binding_mismatch_rejected(self):
        with self.historical_client_fixture(), \
             patch.object(release.stage, "sha", return_value="changed"):
            with self.assertRaisesRegex(RuntimeError, "Candidate SCH binding differs"):
                release.release_candidate(Path("/candidate"),
                    {"files": {}, "bindings": {release.SCH_BINDING_KEY: "binding"}})

    def test_man_client_mismatch_rejected(self):
        with self.historical_client_fixture() as source, \
             patch.object(release.stage, "sha") as sha:
            source.write_bytes(b"# Changed client\n")
            with self.assertRaisesRegex(RuntimeError, "Candidate SCH client differs"):
                release.release_candidate(Path("/candidate"),
                    {"files": {}, "bindings": {release.SCH_BINDING_KEY: "binding"}})
            sha.assert_not_called()

    def test_same_head_receipt(self):
        with patch.object(release.stage, "checkout_head", return_value="current"), \
             patch.object(release.stage, "read_small", return_value="current\n"), \
             patch.object(release.stage, "command") as command:
            self.assertEqual(release.candidate_head(Path("/candidate")), "current")
            command.assert_not_called()

    def test_inventory_only_fix_keeps_original_build_head(self):
        with patch.object(release.stage, "checkout_head", return_value="corrected"), \
             patch.object(release.stage, "read_small", return_value=release.INITIAL_BUILD_HEAD), \
             patch.object(release.stage, "command", side_effect=["", "\n".join(sorted(release.INVENTORY_FIX_PATHS))]):
            self.assertEqual(release.candidate_head(Path("/candidate")), release.INITIAL_BUILD_HEAD)

    def test_initial_build_rejects_runtime_change(self):
        with patch.object(release.stage, "checkout_head", return_value="corrected"), \
             patch.object(release.stage, "read_small", return_value=release.INITIAL_BUILD_HEAD), \
             patch.object(release.stage, "command", side_effect=["", "core/motion/service.cpp"]):
            with self.assertRaisesRegex(RuntimeError, "beyond inventory correction"):
                release.candidate_head(Path("/candidate"))

    def test_unrelated_build_rejected(self):
        with patch.object(release.stage, "checkout_head", return_value="corrected"), \
             patch.object(release.stage, "read_small", return_value="unrelated"):
            with self.assertRaisesRegex(RuntimeError, "Build HEAD differs"):
                release.candidate_head(Path("/candidate"))

    def test_stale_receipt_refused_before_operational_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / release.RECEIPT).write_text('{"head": "old"}')
            with patch.object(release.os, "getresuid", return_value=(0, 0, 0)), \
                 patch.object(release, "candidate", return_value={"head": "new"}):
                with self.assertRaisesRegex(RuntimeError, "Candidate changed"):
                    release.installed(root)


if __name__ == "__main__":
    unittest.main()
