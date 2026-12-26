"""No actual credentials, systemd or persistent changes."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"deployment/sch"))
import retire_qualification as retire


class RetireTests(unittest.TestCase):
    def fixture(self, root):
        for name in (".", "home", "home/.local", "home/.local/share", "home/.local/share/yorik-web"):
            path = root/name
            path.mkdir(exist_ok=True)
            path.chmod(0o700 if name == "." else 0o750)
        for name, mode in (("server.pem", 0o644), ("server.key", 0o400), ("pins.json", 0o600),
                           ("home/.local/share/yorik-web/preview-pin.json", 0o400),
                           ("home/.local/share/yorik-web/developer-pin.json", 0o400)):
            path = root/name
            path.write_text("fixture, not a credential")
            path.chmod(mode)

    def verify(self, path):
        return retire.verify_artifacts(path, os.getuid(), os.getgid(),
                                       root_uid=os.getuid(), root_gid=os.getgid())

    def test_exact_inventory_or_absent(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)/"qualification"
            self.assertFalse(self.verify(root))
            self.fixture(root)
            self.assertTrue(self.verify(root))
            (root/"unexpected").touch()
            with self.assertRaises(RuntimeError):
                self.verify(root)

    def test_reject_link_mode_and_mount(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)/"qualification"
            self.fixture(root)
            f = root/"server.key"
            f.chmod(0o644)
            with self.assertRaises(RuntimeError):
                self.verify(root)
            f.chmod(0o400)
            with patch.object(retire.os.path, "ismount", return_value=True):
                with self.assertRaises(RuntimeError):
                    self.verify(root)
            f.unlink()
            f.symlink_to(root/"server.pem")
            with self.assertRaises(RuntimeError):
                self.verify(root)

    def test_unexpected_release_never_mutates(self):
        with patch.object(retire, "preflight"), patch.object(retire, "inventory", return_value={}), \
             patch.object(retire, "apply") as apply, patch.object(retire.shutil, "rmtree") as remove:
            with self.assertRaisesRegex(RuntimeError, "Unexpected installed Web release"):
                retire.main()
            apply.assert_not_called()
            remove.assert_not_called()
