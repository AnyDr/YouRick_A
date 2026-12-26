import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"deployment/sch"))
import update_web
from update_web import digest, exchange, sync_tree


class WebReleaseTests(unittest.TestCase):
    def test_digest_content_and_paths_and_atomic_exchange(self):
        with tempfile.TemporaryDirectory() as work:
            a,b = (Path(work)/name for name in ("a","b"))
            for root in (a,b):
                # Model the installed tree independently of the caller's umask.
                root.mkdir(mode=0o755)
                root.chmod(0o755)
                (root/"app.py").write_text("one")
                (root/"app.py").chmod(0o644)
            original = digest(a,os.getuid())
            self.assertEqual(original,digest(b))
            (b/"app.py").write_text("two")
            updated = digest(b)
            self.assertNotEqual(original,updated)
            sync_tree(b)
            exchange(a,b)
            self.assertEqual(digest(a),updated)
            self.assertEqual(digest(b),original)
            (b/"app.py").rename(b/"different.py")
            self.assertNotEqual(original,digest(b))

    def test_no_links_and_untrusted_permissions(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work)
            (root/"file").write_text("one")
            (root/"file").chmod(0o666)
            with self.assertRaises(RuntimeError):
                digest(root,os.getuid())
            (root/"file").chmod(0o644)
            root.chmod(0o770)
            with self.assertRaises(RuntimeError):
                digest(root,os.getuid())
            root.chmod(0o700)
            (root/"link").symlink_to(root/"file")
            with self.assertRaises(RuntimeError):
                digest(root)


    def test_baseline_mismatch_stops_before_service_mutation(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work)
            (root/"lock").touch()
            stage=root/"stage"
            stage.mkdir()
            (stage/"app.py").write_text("new")
            with patch.object(update_web,"JOURNAL",root), patch.object(update_web,"idle_network"), patch.object(update_web,"ctl") as ctl:
                with self.assertRaisesRegex(RuntimeError,"baseline changed"):
                    update_web.apply(root/"live",stage,{},"expected",lambda:"different")
                ctl.assert_not_called()
            self.assertTrue(stage.is_dir())
            self.assertFalse((root/"live").exists())
