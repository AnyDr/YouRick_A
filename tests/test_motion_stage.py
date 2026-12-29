"""Offline release staging invariants, no installed files or services."""
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from deployment.motion import stage


class StageTests(unittest.TestCase):
    def test_initial_installer_refuses_new_shared_registry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "contracts").mkdir()
            (root / "contracts/data_registry.json").write_text('{"registry_revision": 11}')
            with patch.object(stage, "ROOT", root), patch.object(stage, "installed_inventory") as inspect:
                with self.assertRaisesRegex(RuntimeError, "coordinated Registry upgrade"):
                    stage.inspect(Path("/unused"))
                inspect.assert_not_called()

    def test_inventory_token_is_canonical_and_sensitive(self):
        a = {"head": "one", "files": {"a": 1, "b": 2}}
        b = {"files": {"b": 2, "a": 1}, "head": "one"}
        self.assertEqual(stage.token(a), stage.token(b))
        b["files"]["a"] = 3
        self.assertNotEqual(stage.token(a), stage.token(b))

    def test_new_path_cannot_already_exist(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dest = root / "existing"
            dest.write_text("untouched")
            src = root / "candidate"
            src.write_text("new")
            with patch.object(stage, "trusted"):
                with self.assertRaisesRegex(RuntimeError, "Unexpected artifact presence"):
                    stage.file_inventory({dest: (src, 0o644, False)})
            self.assertEqual(dest.read_text(), "untouched")

    def test_absent_destination_is_only_inventoried(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dest = root / "not-installed"
            src = root / "candidate"
            src.write_text("new")
            with patch.object(stage, "trusted"):
                result = stage.file_inventory({dest: (src, 0o644, False)})
            self.assertEqual(result[str(dest)]["new"], hashlib.sha256(b"new").hexdigest())
            self.assertIsNone(result[str(dest)]["old"])
            self.assertFalse(dest.exists())

    def test_build_receipt_cannot_supply_extra_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "build.json").write_text('{"/unexpected": "x"}')
            with self.assertRaisesRegex(RuntimeError, "Unexpected build receipt inventory"):
                stage.build_inventory(root)

    def test_build_receipt_detects_replaced_artifact(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            receipt = {}
            for name in stage.BUILD_FILES:
                p = root / name
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b"fixture")
                receipt[name] = hashlib.sha256(b"fixture").hexdigest()
            (root / "build.json").write_text(json.dumps(receipt))
            self.assertEqual(stage.build_inventory(root), receipt)
            (root / stage.BUILD_FILES[0]).write_bytes(b"changed")
            with self.assertRaisesRegex(RuntimeError, "Build artifact changed"):
                stage.build_inventory(root)

    def test_archive_rejects_hash_change_and_symlinks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source"
            source.write_bytes(b"changed")
            with self.assertRaisesRegex(RuntimeError, "Source hash changed"):
                stage.copy_verified(source, root / "candidate", 0o644, hashlib.sha256(b"old").hexdigest())
            link = root / "link"
            link.symlink_to(source)
            with self.assertRaises(OSError):
                stage.sha(link)

    def test_stage_archives_exact_previous_and_candidate_without_exchange(self):
        import json
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            build = root / "build"
            build.mkdir()
            source = build / "runtime"
            source.write_bytes(b"new")
            old = root / "installed"
            old.write_bytes(b"old")
            bundle = root / "bundle"
            old_hash = hashlib.sha256(b"old").hexdigest()
            new_hash = hashlib.sha256(b"new").hexdigest()
            baseline = {"build": {"runtime": new_hash},
                        "files": {str(old): {"old": old_hash, "new": new_hash, "mode": 0o644}}}
            entries = {old: (source, 0o644, True)}
            def copy(src, dst, mode, expected):
                self.assertEqual(hashlib.sha256(src.read_bytes()).hexdigest(), expected)
                shutil.copyfile(src, dst)
            with patch.object(stage, "BUNDLE", bundle), patch.object(stage, "trusted"), \
                 patch.object(stage, "inspect", return_value=baseline), patch.object(stage, "items", return_value=entries), \
                 patch.object(stage, "copy_verified", side_effect=copy), patch.object(stage, "verify_generated"), \
                 patch.object(stage.subprocess, "run") as qual:
                stage.stage(build, stage.token(baseline))
            qual.assert_called_once()
            self.assertEqual(old.read_bytes(), b"old")
            manifest = json.loads((bundle / "manifest.json").read_text())
            self.assertEqual(manifest["phase"], "STAGED")
            name = manifest["archives"][str(old)]
            self.assertEqual((bundle / "previous" / name).read_bytes(), b"old")
            self.assertEqual((bundle / "candidate" / name).read_bytes(), b"new")

    def test_staging_refuses_stale_approval_before_qualification(self):
        baseline = {"head": "actual"}
        with patch.object(stage, "inspect", return_value=baseline), \
             patch.object(stage.subprocess, "run") as run:
            with self.assertRaisesRegex(RuntimeError, "Inventory changed"):
                stage.stage(Path("/unused"), "stale")
            run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
