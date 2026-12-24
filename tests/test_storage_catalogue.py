from contextlib import closing
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from storage.catalogue import (Catalogue, Conflict, InsufficientSpace,
                               InvalidCatalogue, WriterBusy, DEFAULT_RESERVE)

HASH = "a" * 64


class CatalogueTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.cat = Catalogue(self.root, reserve_bytes=10)
        self.addCleanup(self.cat.close)
        self.space = patch("storage.catalogue.shutil.disk_usage",
                           return_value=shutil._ntuple_diskusage(1000, 100, 900))
        self.usage = self.space.start()
        self.addCleanup(self.space.stop)

    def admit(self, request="req-1", size=100, parameters=None, scope="session-1"):
        return self.cat.admit(request, scope, parameters or {"camera": "CAM01"}, size)

    def media(self, op, **kwargs):
        options = dict(kind="WORKING", extension="dng", expected_bytes=20, sha256=HASH)
        options.update(kwargs)
        return self.cat.register_media(op["id"], **options)

    def reopen(self):
        self.cat.close()
        self.cat = Catalogue(self.root, reserve_bytes=10)
        self.addCleanup(self.cat.close)

    def test_creation_settings(self):
        d = self.cat.diagnostics()
        self.assertEqual(d["schema_version"], 3)
        self.assertEqual(d["journal_mode"], "wal")
        self.assertEqual(d["synchronous"], 2)
        self.assertTrue(d["foreign_keys"])
        self.assertEqual(d["pending_media"], 0)
        self.assertEqual(DEFAULT_RESERVE, 30 * 1024**3)
        self.assertEqual(self.cat.checkpoint()[0], 0)
        self.assertEqual(os.stat(self.root / "catalogue.sqlite3").st_mode & 0o777, 0o600)

    def test_writer_exclusive_and_released(self):
        with self.assertRaises(WriterBusy):
            Catalogue(self.root)
        self.reopen()
        self.assertEqual(self.cat.diagnostics()["schema_version"], 3)

    def test_persistence_and_duplicate_after_restart(self):
        op = self.admit(parameters={"a": 1, "b": 2})
        self.reopen()
        self.assertTrue(op["created"])
        self.assertEqual(self.admit(parameters={"b": 2, "a": 1}), {**op, "created": False})
        self.assertEqual(self.cat.capacity()["reserved_bytes"], 100)
        self.assertEqual(self.cat.operation(op["id"]),
                         {k: v for k, v in op.items() if k != "created"})

    def test_conflicting_parameters_scope_or_size(self):
        self.admit()
        for kwargs in ({"size": 101}, {"parameters": {"x": 1}}, {"scope": "other"}):
            with self.subTest(kwargs=kwargs), self.assertRaises(Conflict):
                self.admit(**kwargs)
        self.assertEqual(self.cat.capacity()["reserved_bytes"], 100)

    def test_unique_operations_and_exact_capacity(self):
        first = self.admit(size=889)
        with self.assertRaises(InsufficientSpace):
            self.admit("req-2", size=2)
        second = self.admit("req-2", size=1)
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(self.cat.capacity()["admissible_bytes"], 0)

    def test_pressure_thresholds_and_absolute_floor(self):
        for free, pressure in ((201, "NORMAL"), (200, "WARNING"),
                               (101, "WARNING"), (100, "CRITICAL"), (9, "CRITICAL")):
            self.usage.return_value = shutil._ntuple_diskusage(1000, 1000-free, free)
            self.assertEqual(self.cat.capacity()["pressure"], pressure)
        with self.assertRaises(InsufficientSpace):
            self.admit(size=1)

    def test_cancellation_persists_tombstone(self):
        op = self.admit()
        with self.assertRaises(Conflict):
            self.cat.cancel_unused(op["id"], confirmed_unstarted=False)
        self.cat.cancel_unused(op["id"], confirmed_unstarted=True)
        self.reopen()
        retry = self.admit()
        self.assertEqual(retry["state"], "CANCELLED")
        self.assertFalse(retry["created"])
        self.assertEqual(self.cat.capacity()["reserved_bytes"], 0)
        with self.assertRaises(Conflict):
            self.media(op)

    def test_no_release_after_reported_exposure(self):
        op = self.admit()
        self.cat.register_frame(op["id"], "CAM01", {"sensor_ns": 10})
        with self.assertRaises(Conflict):
            self.cat.cancel_unused(op["id"], confirmed_unstarted=True)
        self.assertEqual(self.cat.capacity()["reserved_bytes"], 100)

    def test_frame_deduplication(self):
        op = self.admit()
        fid = self.cat.register_frame(op["id"], "CAM01", {"timestamp": None})
        self.reopen()
        self.assertEqual(self.cat.register_frame(op["id"], "CAM01", {"timestamp": None},
                                                 frame_id=fid), fid)
        with self.assertRaises(Conflict):
            self.cat.register_frame(op["id"], "CAM02", {}, frame_id=fid)

    def test_media_and_source_links(self):
        op = self.admit()
        frame = self.cat.register_frame(op["id"], "CAM01", {})
        original = self.media(op, frame_id=frame)
        derivative = self.media(op, kind="ARCHIVE", extension="jpg", frame_id=frame,
                                source_ids=[original["id"]])
        self.assertEqual(derivative["state"], "PENDING")
        self.assertFalse((self.root / derivative["relative_path"]).exists())
        self.reopen()
        self.assertEqual(self.media(op, kind="ARCHIVE", extension="jpg", frame_id=frame,
                                    source_ids=[original["id"]], media_id=derivative["id"]), derivative)
        with self.assertRaises(Conflict):
            self.media(op, kind="ARCHIVE", extension="jpg", frame_id=frame,
                       source_ids=[], media_id=derivative["id"])

    def test_missing_source_rolls_back_media_insert(self):
        op = self.admit(size=20)
        with self.assertRaises(sqlite3.IntegrityError):
            self.media(op, source_ids=[str(uuid4())])
        self.assertEqual(self.cat.diagnostics()["pending_media"], 0)
        self.media(op)
        with self.assertRaises(InsufficientSpace):
            self.media(op)

    def test_cross_operation_frame_rejected(self):
        a, b = self.admit(), self.admit("req-2")
        frame = self.cat.register_frame(a["id"], "CAM01", {})
        with self.assertRaises(sqlite3.IntegrityError):
            self.media(b, frame_id=frame)

    def test_metadata_revision_and_foreign_key(self):
        m = self.media(self.admit())
        self.assertEqual(self.cat.append_metadata(m["id"], {"range": None}, expected_revision=0), 1)
        self.assertEqual(self.cat.append_metadata(m["id"], {"range": 120}, expected_revision=1), 2)
        with self.assertRaises(Conflict):
            self.cat.append_metadata(m["id"], {}, expected_revision=1)
        with self.assertRaises(sqlite3.IntegrityError):
            self.cat.append_metadata(str(uuid4()), {}, expected_revision=0)
        self.reopen()
        self.assertEqual([r["revision"] for r in self.cat.metadata(m["id"])], [1, 2])

    def test_invalid_data_and_path_inputs(self):
        for size in (-1, 0, True, 2**63):
            with self.assertRaises(ValueError):
                self.admit(size=size)
        with self.assertRaises(ValueError):
            self.admit(parameters={"bad": float("nan")})
        op = self.admit()
        for options in ({"extension": "../dng"}, {"sha256": "wrong"}, {"kind": "ANY"},
                        {"media_id": "../file"}, {"expected_bytes": 0}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.media(op, **options)
        self.assertEqual(self.cat.diagnostics()["pending_media"], 0)

    def test_capacity_failure_does_not_create_operation(self):
        self.usage.side_effect = OSError("disk unavailable")
        with self.assertRaises(OSError):
            self.admit()
        self.usage.side_effect = None
        self.assertEqual(self.cat.admit("req-1", "session-1", {"camera": "CAM01"}, 100)["state"],
                         "ADMITTED")

    def test_abrupt_process_exit_preserves_committed_reservation(self):
        self.cat.close()
        program = """
import os, sys
from storage.catalogue import Catalogue
cat = Catalogue(sys.argv[1], reserve_bytes=0)
cat.admit("crash-test", "bench", {"camera":"CAM01"}, 10)
# Simulate a process crash during a separate, uncommitted metadata transaction.
cat._db.execute("BEGIN IMMEDIATE")
cat._db.execute("UPDATE operations SET state='CANCELLED'")
os._exit(17)
"""
        result = subprocess.run([sys.executable, "-B", "-c", program, str(self.root)],
                                cwd=Path(__file__).resolve().parents[1], timeout=10)
        self.assertEqual(result.returncode, 17)
        self.reopen()
        op = self.cat.admit("crash-test", "bench", {"camera": "CAM01"}, 10)
        self.assertEqual(op["state"], "ADMITTED")
        self.assertFalse(op["created"])
        self.assertEqual(self.cat.capacity()["reserved_bytes"], 10)

    def test_unknown_schema_fails_without_migration(self):
        self.cat.close()
        with closing(sqlite3.connect(self.root / "catalogue.sqlite3")) as db, db:
            db.execute("PRAGMA user_version=9")
        with self.assertRaises(InvalidCatalogue):
            Catalogue(self.root)
        with closing(sqlite3.connect(self.root / "catalogue.sqlite3")) as db, db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 9)

    def test_modified_schema_with_matching_version_rejected(self):
        self.cat.close()
        with closing(sqlite3.connect(self.root / "catalogue.sqlite3")) as db, db:
            db.execute("DROP INDEX frames_operation")
        with self.assertRaises(InvalidCatalogue):
            Catalogue(self.root)

    def test_unrelated_database_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            with closing(sqlite3.connect(Path(root) / "catalogue.sqlite3")) as db, db:
                db.execute("CREATE TABLE unrelated(a)")
            with self.assertRaises(InvalidCatalogue):
                Catalogue(root)

    def test_symlink_database_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            target = Path(root) / "target"
            target.write_bytes(b"test")
            (Path(root) / "catalogue.sqlite3").symlink_to(target)
            with self.assertRaises(InvalidCatalogue):
                Catalogue(root)
            self.assertEqual(target.read_bytes(), b"test")


if __name__ == "__main__":
    unittest.main()
