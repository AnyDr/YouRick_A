from contextlib import closing
import errno
import hashlib
import io
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from storage.catalogue import (APPLICATION_ID, Catalogue, Conflict, InsufficientSpace,
                               InvalidCatalogue, _SCHEMA_V1)
from storage.publication import CHUNK_BYTES, IntegrityError, Publication


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.cat = Catalogue(self.root, reserve_bytes=0)
        self.addCleanup(self.cat.close)
        self.pub = Publication(self.cat)
        self.op = self.cat.admit("request-a", "bench", {"purpose": "test"}, 8 * CHUNK_BYTES)

    def media(self, data=b"working bytes", *, frame_id=None, kind="WORKING",
              extension="dng", metadata=True, operation=None, source_ids=()):
        op = operation or self.op
        row = self.cat.register_media(op["id"], kind=kind, extension=extension,
                                      expected_bytes=len(data), sha256=hashlib.sha256(data).hexdigest(),
                                      frame_id=frame_id, source_ids=source_ids)
        if metadata:
            self.cat.append_metadata(row["id"], {"telemetry": None}, expected_revision=0)
        return row

    def publish(self, row, data=b"working bytes"):
        return self.pub.publish(row["id"], io.BytesIO(data))

    def commit(self, *rows):
        return self.pub.commit_set(self.op["id"], [row["id"] for row in rows])

    def path(self, row):
        return self.root / row["relative_path"]

    def stage(self, row):
        return self.root / "staging" / (row["id"] + ".part")

    def reopen(self):
        self.cat.close()
        self.cat = Catalogue(self.root, reserve_bytes=0)
        self.addCleanup(self.cat.close)
        self.pub = Publication(self.cat)

    def test_complete_set_is_atomic_and_receipt_reissued(self):
        frame = self.cat.register_frame(self.op["id"], "CAM01", {"sensor_ns": 10})
        a = self.media(frame_id=frame)
        b = self.media(b"metadata file", frame_id=frame, extension="json")
        self.assertIsNone(self.publish(a))
        self.assertIsNone(self.publish(b, b"metadata file"))
        self.assertEqual(self.cat.diagnostics()["pending_media"], 2)
        self.assertEqual(self.cat.capacity()["reserved_bytes"], 8 * CHUNK_BYTES)
        ack = self.commit(a, b)
        self.assertEqual(ack["members"], {a["id"]: 1, b["id"]: 1})
        self.assertIsInstance(ack["committed_ns"], int)
        self.assertEqual(self.cat.operation(self.op["id"])["state"], "COMMITTED")
        self.assertEqual(self.cat.media(a["id"])["state"], "COMMITTED")
        self.assertEqual(self.cat.capacity()["reserved_bytes"], 0)
        self.assertEqual(self.cat.diagnostics()["pending_media"], 0)
        self.assertEqual(self.path(a).read_bytes(), b"working bytes")
        self.assertEqual(self.path(b).read_bytes(), b"metadata file")
        self.assertFalse(self.stage(a).exists())
        self.reopen()
        self.assertEqual(self.commit(b, a), ack)
        self.assertEqual(self.cat.admit("request-a", "bench", {"purpose": "test"},
                                       8 * CHUNK_BYTES)["state"], "COMMITTED")
        self.assertFalse(self.cat.admit("request-a", "bench", {"purpose": "test"},
                                        8 * CHUNK_BYTES)["created"])

    def test_idempotent_publish_and_conflicting_stream(self):
        a = self.media()
        self.publish(a)
        info = self.path(a).stat()
        self.publish(a)
        self.assertEqual(self.path(a).stat().st_ino, info.st_ino)
        with self.assertRaises(IntegrityError):
            self.publish(a, b"WRONG content")
        self.assertEqual(self.path(a).read_bytes(), b"working bytes")
        self.commit(a)
        self.publish(a)
        self.assertEqual(self.path(a).stat().st_ino, info.st_ino)

    def test_incomplete_registration_rejects_subset(self):
        a, b = self.media(), self.media()
        self.publish(a)
        with self.assertRaises(Conflict):
            self.commit(a)
        self.assertEqual(self.cat.operation(self.op["id"])["state"], "ADMITTED")
        self.assertEqual(self.cat.media(b["id"])["state"], "PENDING")

    def test_partial_set_sealed_and_resume_after_restart(self):
        a, b = self.media(), self.media(b"second frame")
        self.publish(a)
        with self.assertRaises(FileNotFoundError):
            self.commit(a, b)
        self.assertEqual(self.cat.operation(self.op["id"])["state"], "SEALED")
        self.assertEqual(self.cat.capacity()["reserved_bytes"], 8 * CHUNK_BYTES)
        self.reopen()
        with self.assertRaises(Conflict):
            self.media()
        with self.assertRaises(Conflict):
            self.cat.register_frame(self.op["id"], "CAM01", {})
        with self.assertRaises(Conflict):
            self.commit(a)
        self.publish(b, b"second frame")
        self.assertEqual(len(self.commit(a, b)["members"]), 2)

    def test_metadata_required_and_snapshot_preserved(self):
        a = self.media(metadata=False)
        self.publish(a)
        with self.assertRaises(Conflict):
            self.commit(a)
        self.cat.append_metadata(a["id"], {"range": None}, expected_revision=0)
        self.cat.seal_set(self.op["id"], [a["id"]])
        self.cat.append_metadata(a["id"], {"range": 120}, expected_revision=1)
        ack = self.commit(a)
        self.assertEqual(ack["members"][a["id"]], 1)
        self.assertEqual(len(self.cat.metadata(a["id"])), 2)

    def test_unrepresented_frame_rejected(self):
        self.cat.register_frame(self.op["id"], "CAM01", {})
        a = self.media()
        self.publish(a)
        with self.assertRaises(Conflict):
            self.commit(a)

    def test_wrong_operation_and_duplicate_ids_rejected(self):
        a = self.media()
        other = self.cat.admit("request-b", "bench", {}, 100)
        b = self.media(operation=other)
        for ids in ([a["id"], a["id"]], [a["id"], b["id"]], [b["id"]], []):
            with self.subTest(ids=ids), self.assertRaises((Conflict, ValueError)):
                self.pub.commit_set(self.op["id"], ids)

    def test_retry_after_commit_refuses_missing_or_corrupt_file(self):
        a = self.media()
        self.publish(a)
        self.commit(a)
        self.path(a).write_bytes(b"X" * a["expected_bytes"])
        with self.assertRaises(IntegrityError):
            self.commit(a)
        self.path(a).unlink()
        with self.assertRaises(FileNotFoundError):
            self.commit(a)
        with self.assertRaises(Conflict):
            self.publish(a)

    def test_wrong_final_collision_preserved(self):
        a = self.media()
        self.path(a).parent.mkdir()
        self.path(a).write_bytes(b"unrelated data")
        with self.assertRaises(IntegrityError):
            self.publish(a)
        self.assertEqual(self.path(a).read_bytes(), b"unrelated data")
        self.assertFalse(self.stage(a).exists())

    def test_short_stream_preserved_and_no_ack(self):
        a = self.media()
        with self.assertRaises(IntegrityError):
            self.publish(a, b"partial")
        self.assertEqual(self.stage(a).read_bytes(), b"partial")
        self.assertFalse(self.path(a).exists())
        with self.assertRaises(IntegrityError):
            self.publish(a)
        self.assertEqual(self.stage(a).read_bytes(), b"partial")
        self.assertEqual(self.cat.capacity()["reserved_bytes"], 8 * CHUNK_BYTES)

    def test_overlong_and_wrong_hash_never_publish(self):
        for data in (b"working bytes!", b"X" * len(b"working bytes")):
            a = self.media()
            with self.subTest(data=data), self.assertRaises(IntegrityError):
                self.publish(a, data)
            self.assertTrue(self.stage(a).exists())
            self.assertFalse(self.path(a).exists())

    def test_transport_read_failure_preserves_stage(self):
        a = self.media()
        class Broken(io.BytesIO):
            def read(self, size=-1):
                raise OSError(errno.EIO, "read failed")
        with self.assertRaises(OSError):
            self.pub.publish(a["id"], Broken())
        self.assertTrue(self.stage(a).exists())
        self.assertFalse(self.path(a).exists())

    def test_write_enospc_preserves_partial_stage(self):
        a = self.media()
        real_fdopen = os.fdopen
        class FailingWriter:
            def __init__(self, stream):
                self.stream = stream
            def __enter__(self):
                return self
            def __exit__(self, *_):
                self.stream.close()
            def write(self, data):
                self.stream.write(data[:3])
                raise OSError(errno.ENOSPC, "simulated full disk")

        def fdopen(fd, mode, **kwargs):
            stream = real_fdopen(fd, mode, **kwargs)
            return FailingWriter(stream) if mode == "wb" else stream

        with patch("storage.publication.os.fdopen", side_effect=fdopen):
            with self.assertRaises(OSError) as exc:
                self.publish(a)
        self.assertEqual(exc.exception.errno, errno.ENOSPC)
        self.assertEqual(self.stage(a).read_bytes(), b"wor")
        self.assertFalse(self.path(a).exists())
        self.assertEqual(self.cat.media(a["id"])["state"], "PENDING")

    def test_atomic_no_clobber_on_late_collision(self):
        a = self.media()
        real_link = os.link
        def link(*args, **kwargs):
            self.path(a).write_bytes(b"colliding file")
            real_link(*args, **kwargs)
        with patch("storage.publication.os.link", side_effect=link):
            with self.assertRaises(IntegrityError):
                self.publish(a)
        self.assertEqual(self.path(a).read_bytes(), b"colliding file")
        self.assertEqual(self.stage(a).read_bytes(), b"working bytes")

    def test_capacity_rechecked_before_creation(self):
        a = self.media()
        with patch("storage.catalogue.shutil.disk_usage",
                   return_value=shutil._ntuple_diskusage(100, 99, 1)):
            with self.assertRaises(InsufficientSpace):
                self.publish(a)
        self.assertFalse(self.stage(a).exists())
        self.assertFalse(self.path(a).exists())

    def test_capacity_does_not_double_count_own_reservation(self):
        a = self.media()
        with patch("storage.catalogue.shutil.disk_usage",
                   return_value=shutil._ntuple_diskusage(100, 80, 20)):
            self.publish(a)
        self.assertTrue(self.path(a).exists())

    def test_capacity_protects_other_reservations(self):
        a = self.media()
        self.cat.admit("request-b", "bench", {}, 15)
        with patch("storage.catalogue.shutil.disk_usage",
                   return_value=shutil._ntuple_diskusage(100, 80, 20)):
            with self.assertRaises(InsufficientSpace):
                self.publish(a)

    def test_fsync_failure_no_commit(self):
        a = self.media()
        self.publish(a)
        with patch("storage.publication.os.fsync", side_effect=OSError(errno.EIO, "sync failed")):
            with self.assertRaises(OSError):
                self.commit(a)
        self.assertEqual(self.cat.operation(self.op["id"])["state"], "SEALED")
        self.assertEqual(self.cat.media(a["id"])["state"], "PENDING")
        self.assertEqual(self.cat.capacity()["reserved_bytes"], 8 * CHUNK_BYTES)
        self.commit(a)

    def test_link_failure_retains_complete_stage_for_retry(self):
        a = self.media()
        with patch("storage.publication.os.link", side_effect=OSError(errno.ENOSPC, "disk full")):
            with self.assertRaises(OSError):
                self.publish(a)
        self.assertEqual(self.stage(a).read_bytes(), b"working bytes")
        self.assertFalse(self.path(a).exists())
        self.reopen()
        self.publish(a)
        self.assertFalse(self.stage(a).exists())
        self.commit(a)

    def test_dir_fsync_failure_after_link_preserves_both_names(self):
        a = self.media()
        real_link = os.link
        real_fsync = os.fsync
        linked = False
        def link(*args, **kwargs):
            nonlocal linked
            real_link(*args, **kwargs)
            linked = True
        def fsync(fd):
            if linked:
                raise OSError(errno.EIO, "directory sync failed")
            real_fsync(fd)
        with patch("storage.publication.os.link", side_effect=link), \
             patch("storage.publication.os.fsync", side_effect=fsync):
            with self.assertRaises(OSError):
                self.publish(a)
        self.assertTrue(self.stage(a).exists())
        self.assertTrue(self.path(a).exists())
        self.assertEqual(self.stage(a).stat().st_ino, self.path(a).stat().st_ino)
        self.reopen()
        self.publish(a)
        self.commit(a)
        # Recovery is responsible for a redundant stage left by interruption.
        self.assertTrue(self.stage(a).exists())

    def test_sqlite_commit_failure_leaves_files_and_reservation(self):
        a = self.media()
        self.publish(a)
        self.cat.seal_set(self.op["id"], [a["id"]])
        self.cat._db.execute("""CREATE TEMP TRIGGER fail_commit BEFORE UPDATE ON operations
                             WHEN NEW.state='COMMITTED' BEGIN SELECT RAISE(ABORT,'test failure'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.commit(a)
        self.assertEqual(self.cat.media(a["id"])["state"], "PENDING")
        self.assertEqual(self.cat.operation(self.op["id"])["state"], "SEALED")
        self.assertEqual(self.cat.capacity()["reserved_bytes"], 8 * CHUNK_BYTES)
        self.assertTrue(self.path(a).is_file())
        self.reopen()
        self.commit(a)

    def test_root_sync_failure_after_catalogue_commit_withholds_ack(self):
        a = self.media()
        self.publish(a)
        real_fsync = os.fsync
        def fsync(fd):
            if self.cat.operation(self.op["id"])["state"] == "COMMITTED":
                raise OSError(errno.EIO, "final root sync failed")
            real_fsync(fd)
        with patch("storage.publication.os.fsync", side_effect=fsync):
            with self.assertRaises(OSError):
                self.commit(a)
        self.assertEqual(self.cat.operation(self.op["id"])["state"], "COMMITTED")
        self.reopen()
        receipt = self.commit(a)
        self.assertEqual(self.commit(a), receipt)

    def test_symlink_directory_and_file_rejected(self):
        a = self.media()
        outside = self.root / "outside"
        outside.mkdir()
        self.path(a).parent.symlink_to(outside, target_is_directory=True)
        with self.assertRaises(OSError):
            self.publish(a)
        self.assertEqual(list(outside.iterdir()), [])
        self.path(a).parent.unlink()
        self.path(a).parent.mkdir()
        target = outside / "unrelated"
        target.write_bytes(b"working bytes")
        self.path(a).symlink_to(target)
        with self.assertRaises(OSError):
            self.publish(a)
        self.assertEqual(target.read_bytes(), b"working bytes")

    def test_staged_symlink_rejected(self):
        a = self.media()
        self.stage(a).parent.mkdir()
        target = self.root / "unrelated"
        target.write_bytes(b"working bytes")
        self.stage(a).symlink_to(target)
        with self.assertRaises(OSError):
            self.publish(a)
        self.assertEqual(target.read_bytes(), b"working bytes")

    def test_bounded_reads_and_format_independent(self):
        data = b"v" * (2 * CHUNK_BYTES + 123)
        a = self.media(data, extension="mkv")
        class Bounded(io.BytesIO):
            def read(self, size=-1):
                if not 0 < size <= CHUNK_BYTES:
                    raise AssertionError("unbounded read")
                return super().read(size)
        self.pub.publish(a["id"], Bounded(data))
        self.commit(a)
        self.assertEqual(hashlib.sha256(self.path(a).read_bytes()).hexdigest(),
                         a["expected_sha256"])

    def test_configured_member_limit(self):
        self.cat.max_media_per_operation = 1
        self.media()
        with self.assertRaises(Conflict):
            self.media()

    def test_duplicate_registration_after_commit_returns_same_ids(self):
        frame = self.cat.register_frame(self.op["id"], "CAM01", {})
        a = self.media(frame_id=frame)
        self.publish(a)
        self.commit(a)
        self.assertEqual(self.cat.register_frame(self.op["id"], "CAM01", {}, frame_id=frame), frame)
        self.assertEqual(self.cat.register_media(
            self.op["id"], kind="WORKING", extension="dng", expected_bytes=a["expected_bytes"],
            sha256=a["expected_sha256"], frame_id=frame, media_id=a["id"])["state"], "COMMITTED")
        with self.assertRaises(Conflict):
            self.media()


class MigrationTests(unittest.TestCase):
    def test_explicit_migration_preserves_v1_records(self):
        with tempfile.TemporaryDirectory() as root:
            db_path = Path(root) / "catalogue.sqlite3"
            op, frame, media, other, derived = (str(uuid4()) for _ in range(5))
            with closing(sqlite3.connect(db_path)) as db, db:
                db.execute("PRAGMA foreign_keys=ON")
                for statement in _SCHEMA_V1:
                    db.execute(statement)
                db.execute(f"PRAGMA application_id={APPLICATION_ID}")
                db.execute("PRAGMA user_version=1")
                db.execute("INSERT INTO operations VALUES (?,?,?,?,?,?,?)",
                           (op, "request-a", "bench", "{}", 100, "ADMITTED", 1))
                db.execute("INSERT INTO operations VALUES (?,?,?,?,?,?,?)",
                           (other, "request-b", "bench", "{}", 100, "CANCELLED", 2))
                db.execute("INSERT INTO reservations VALUES (?,?)", (op, 100))
                db.execute("INSERT INTO frames VALUES (?,?,?,?)", (frame, op, "CAM01", "{}"))
                db.execute("INSERT INTO media VALUES (?,?,?,?,?,?,?,?)",
                           (media, op, frame, "WORKING", f"working/{media}.dng", 1,
                            hashlib.sha256(b"a").hexdigest(), "PENDING"))
                db.execute("INSERT INTO metadata VALUES (?,?,?,?)", (media, 1, "{}", 1))
                db.execute("INSERT INTO media VALUES (?,?,?,?,?,?,?,?)",
                           (derived, op, frame, "ARCHIVE", f"archive/{derived}.jpg", 1,
                            hashlib.sha256(b"b").hexdigest(), "PENDING"))
                db.execute("INSERT INTO media_sources VALUES (?,?)", (derived, media))
                db.execute("INSERT INTO metadata VALUES (?,?,?,?)", (derived, 1, "{}", 1))
            with self.assertRaises(InvalidCatalogue):
                Catalogue(root)
            with Catalogue(root, reserve_bytes=0, migrate_v1=True) as cat:
                self.assertEqual(cat.operation(op)["state"], "ADMITTED")
                self.assertEqual(cat.operation(other)["state"], "CANCELLED")
                self.assertEqual(cat.capacity()["reserved_bytes"], 100)
                self.assertEqual(cat.media(media)["frame_id"], frame)
                self.assertEqual(cat.metadata(media)[0]["revision"], 1)
                pub = Publication(cat)
                self.assertEqual(cat.register_media(
                    op, kind="ARCHIVE", extension="jpg", expected_bytes=1,
                    sha256=hashlib.sha256(b"b").hexdigest(), frame_id=frame,
                    source_ids=[media], media_id=derived)["id"], derived)
                pub.publish(media, io.BytesIO(b"a"))
                pub.publish(derived, io.BytesIO(b"b"))
                self.assertEqual(pub.commit_set(op, [media, derived])["members"],
                                 {media: 1, derived: 1})
            with Catalogue(root, reserve_bytes=0) as cat:
                self.assertEqual(cat.diagnostics()["schema_version"], 2)
                self.assertEqual(cat.operation(op)["state"], "COMMITTED")

    def test_failed_migration_rolls_back_old_schema(self):
        with tempfile.TemporaryDirectory() as root:
            db_path = Path(root) / "catalogue.sqlite3"
            with closing(sqlite3.connect(db_path)) as db, db:
                for statement in _SCHEMA_V1:
                    db.execute(statement)
                db.execute(f"PRAGMA application_id={APPLICATION_ID}")
                db.execute("PRAGMA user_version=1")
                # Simulate an existing inconsistent v1 DB created outside the owner.
                db.execute("INSERT INTO reservations VALUES (?,?)", (str(uuid4()), 100))
            with self.assertRaises(sqlite3.IntegrityError):
                Catalogue(root, migrate_v1=True)
            with closing(sqlite3.connect(db_path)) as db, db:
                self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 1)
                self.assertEqual(db.execute("SELECT COUNT(*) FROM reservations").fetchone()[0], 1)
                objects = {row[0] for row in db.execute(
                    "SELECT sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")}
                self.assertEqual(objects, set(_SCHEMA_V1))


if __name__ == "__main__":
    unittest.main()
