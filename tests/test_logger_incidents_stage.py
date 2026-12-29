"""Fixed release scope, manifest and exact receipt checks without installed access."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from deployment.logger import stage_incidents as s


class StageTests(unittest.TestCase):
    def manifest(self, folder):
        items = s.entries(Path("/unused"))
        old, files = {}, {}
        for n, (pos, (_, mode)) in enumerate(items.items()):
            # Include absent files and an existing identical previous file.
            name = str(n)
            (folder / "candidate" / name).write_bytes(b"new")
            old[str(pos)] = None if n else s.stage.sha(folder / "candidate" / name)
            if not n:
                (folder / "previous" / name).write_bytes(b"new")
            files[str(pos)] = {"name": name, "mode": mode, "old": old[str(pos)],
                               "new": s.stage.sha(folder / "candidate" / name)}
        data = {"schema": 1, "phase": "STAGED", "baseline": {"old": old}, "files": files}
        data["approval"] = s.stage.token({k:v for k,v in data.items() if k != "phase"})
        return data

    def test_scope_and_archive_tamper(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("previous", "candidate"):
                (root / name).mkdir(mode=0o700)
            original = s.stage.sha
            with patch.object(s.stage, "trusted"), patch.object(
                    s.stage, "sha", side_effect=lambda p, mode=None: original(p)):
                data = self.manifest(root)
                s.verify_bundle(root, data)
                (root / "candidate/1").write_bytes(b"changed")
                with self.assertRaisesRegex(RuntimeError, "Release archive changed"):
                    s.verify_bundle(root, data)

    def test_receipt_identity_required(self):
        before = {"records": [{"event_id": "id", "sha256": "old"}]}
        with patch.object(s, "ledger", return_value={"records": before["records"]}):
            s.verify_receipts(before)
        with patch.object(s, "ledger", return_value={"records": [{"event_id": "id", "sha256": "new"}]}):
            with self.assertRaisesRegex(RuntimeError, "Previously committed receipt changed"):
                s.verify_receipts(before)


if __name__ == "__main__":
    unittest.main()
