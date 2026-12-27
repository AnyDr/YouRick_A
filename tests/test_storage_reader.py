"""V05.D.2.1: actual read-only SQLite and safe bounded file reads."""

from contextlib import closing
import hashlib
import io
import os
from pathlib import Path
import sqlite3
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch
from uuid import uuid4

from storage.catalogue import Catalogue, MAX_JSON_BYTES, WriterBusy
from storage.publication import CHUNK_BYTES, Publication
from storage.reader import MediaReadError, MediaReader
from storage.recovery import Recovery


class ReaderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.cat = Catalogue(self.root, reserve_bytes=0)
        self.addCleanup(self.cat.close)
        with Recovery(self.cat) as recovery:
            while not recovery.done:
                recovery.step()
        self.reader = MediaReader(self.root)
        self.payload = b"immutable test bytes"
        self.context = {"namespace": "BENCH", "mission_id": None, "distance": None}

    def media(self, *, payload=None, commit=True, kind="WORKING", extension="dng",
              frame=True, metadata=True):
        payload = self.payload if payload is None else payload
        op = self.cat.admit(str(uuid4()), "bench", {}, len(payload) * 2)
        fid = self.cat.register_frame(op["id"], "CAM01", self.context) if frame else None
        row = self.cat.register_media(op["id"], kind=kind, extension=extension,
                                      expected_bytes=len(payload), sha256=hashlib.sha256(payload).hexdigest(),
                                      frame_id=fid)
        if metadata:
            self.cat.append_metadata(row["id"], self.context, expected_revision=0)
        Publication(self.cat).publish(row["id"], io.BytesIO(payload))
        if commit:
            Publication(self.cat).commit_set(op["id"], [row["id"]])
        return op, row

    def path(self, row):
        return self.root / row["relative_path"]

    def error(self, code, fn, *args):
        with self.assertRaises(MediaReadError) as caught:
            fn(*args)
        self.assertEqual(caught.exception.code, code)

    def open(self, media_id):
        with self.reader.open_media(media_id):
            pass

    def sql(self, sql, args=()):
        # Deliberate corruption/fault fixture; not a reader operation.
        with closing(sqlite3.connect(self.root / "catalogue.sqlite3")) as db:
            with db:
                db.execute(sql, args)

    def test_committed_record_and_latest_revision(self):
        op, row = self.media()
        latest = {**self.context, "note": "new revision"}
        self.cat.append_metadata(row["id"], latest, expected_revision=1)
        record = self.reader.get_media(row["id"])
        self.assertEqual(record.operation_id, op["id"])
        self.assertEqual(record.frame_id, row["frame_id"])
        self.assertEqual(record.camera_id, "CAM01")
        self.assertEqual(record.capture_context, self.context)
        self.assertEqual(record.metadata, latest)
        self.assertEqual((record.sealed_metadata_revision, record.metadata_revision), (1, 2))
        self.assertEqual(record.expected_sha256, row["expected_sha256"])
        self.assertEqual(record.committed_ns, self.cat.set_record(op["id"])["committed_ns"])
        self.assertEqual(record.availability, "VERIFIED")
        self.assertEqual(record.availability_checked_ns,
                         self.cat.availability(row["id"])["checked_ns"])
        self.assertFalse(hasattr(record, "relative_path"))

    def test_reads_while_writer_active_no_writer_lock_or_state_change(self):
        op, row = self.media()
        before = self.cat.diagnostics()
        lock = (self.root / ".catalogue.lock").stat()
        observation = self.cat.availability(row["id"])
        with self.reader.open_media(row["id"]) as opened:
            self.assertEqual(opened.read_at(0), self.payload)
            # Writer continues, even while a file descriptor is held by reader.
            self.cat.append_metadata(row["id"], {"updated": True}, expected_revision=1)
            self.assertEqual(opened.record.metadata_revision, 1)
            self.assertEqual(self.reader.get_media(row["id"]).metadata_revision, 2)
            self.cat.admit("new-op", "bench", {}, 5)
            with self.assertRaises(WriterBusy):
                Catalogue(self.root)
        self.assertEqual(self.cat.availability(row["id"]), observation)
        self.assertEqual(self.cat.diagnostics()["capacity"]["reserved_bytes"],
                         before["capacity"]["reserved_bytes"] + 5)
        self.assertEqual((self.root / ".catalogue.lock").stat().st_ino, lock.st_ino)

    def test_uncommitted_writer_revision_not_visible(self):
        _, row = self.media()
        self.cat._db.execute("BEGIN IMMEDIATE")
        try:
            self.cat._db.execute("INSERT INTO metadata VALUES (?,?,?,?)",
                                 (row["id"], 2, '{"new":true}', 1))
            self.assertEqual(self.reader.get_media(row["id"]).metadata_revision, 1)
        finally:
            self.cat._db.execute("ROLLBACK")

    def test_reader_can_be_called_from_independent_thread(self):
        _, row = self.media()
        result = []
        def read():
            with self.reader.open_media(row["id"]) as opened:
                result.append(opened.read_at(0))
        thread = Thread(target=read)
        thread.start()
        thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(result, [self.payload])

    def test_clean_marker_not_changed_no_recovery(self):
        _, row = self.media()
        self.assertTrue(self.cat.clean_shutdown())
        with closing(sqlite3.connect((self.root / "catalogue.sqlite3").as_uri() + "?mode=ro",
                                     uri=True)) as db:
            prior = db.execute("SELECT * FROM storage_session").fetchone()
        with self.reader.open_media(row["id"]) as opened:
            self.assertEqual(opened.read_at(0), self.payload)
        with closing(sqlite3.connect((self.root / "catalogue.sqlite3").as_uri() + "?mode=ro",
                                     uri=True)) as db:
            self.assertEqual(db.execute("SELECT * FROM storage_session").fetchone(), prior)
            self.assertEqual(prior[1], "CLEAN_SHUTDOWN")

    def test_pending_even_when_file_exists_not_readable(self):
        op, row = self.media(commit=False)
        self.error("NOT_COMMITTED", self.reader.get_media, row["id"])
        self.cat.seal_set(op["id"], [row["id"]])
        self.error("NOT_COMMITTED", self.open, row["id"])

    def test_unsettled_sql_commit_never_readable(self):
        op, row = self.media(commit=False)
        seal = self.cat.seal_set(op["id"], [row["id"]])
        self.cat._commit_verified_set(op["id"], seal)
        self.error("NOT_COMMITTED", self.open, row["id"])
        self.cat._confirm_root_sync(op["id"])
        self.assertEqual(self.reader.get_media(row["id"]).committed_ns,
                         self.cat.set_record(op["id"])["committed_ns"])

    def test_unknown_and_invalid_ids(self):
        self.error("NOT_FOUND", self.reader.get_media, str(uuid4()))
        for value in (None, "/etc/passwd", "../working", str(uuid4()).upper(), "not-a-uuid"):
            self.error("INVALID_MEDIA_ID", self.reader.get_media, value)

    def test_index_retained_when_file_missing(self):
        _, row = self.media()
        self.path(row).unlink()
        record = self.reader.get_media(row["id"])
        self.assertEqual(record.availability, "VERIFIED")  # previous observation only
        self.error("MEDIA_MISSING", self.open, row["id"])
        self.assertEqual(self.cat.availability(row["id"])["status"], "VERIFIED")

    def test_known_bad_or_unverified_availability_blocks_bytes(self):
        _, row = self.media()
        for status in ("MISSING", "CORRUPT", "IO_ERROR"):
            self.cat.record_availability(row["id"], status)
            self.assertEqual(self.reader.get_media(row["id"]).availability, status)
            self.error("MEDIA_UNAVAILABLE", self.open, row["id"])
        self.sql("DELETE FROM media_availability WHERE media_id=?", (row["id"],))
        self.assertEqual(self.reader.get_media(row["id"]).availability, "UNVERIFIED")
        self.error("MEDIA_UNAVAILABLE", self.open, row["id"])

    def test_bounded_positional_read_and_context_close(self):
        data = b"a" * CHUNK_BYTES + b"tail"
        _, row = self.media(payload=data)
        with self.reader.open_media(row["id"]) as opened:
            self.assertEqual(opened.read_at(CHUNK_BYTES, 100), b"tail")
            self.assertEqual(opened.read_at(0), b"a" * CHUNK_BYTES)
            self.assertEqual(opened.read_at(len(data)), b"")
            self.assertEqual(opened.read_at(2, 1), b"a")
            for offset, size in ((-1, 1), (len(data)+1, 1), (0, 0), (0, CHUNK_BYTES+1),
                                 (True, 1), (0, True)):
                with self.assertRaises(ValueError):
                    opened.read_at(offset, size)
        self.error("MEDIA_CLOSED", opened.read_at, 0)

    def test_close_on_caller_exception(self):
        _, row = self.media()
        with self.assertRaisesRegex(RuntimeError, "caller fault"):
            with self.reader.open_media(row["id"]) as opened:
                raise RuntimeError("caller fault")
        self.error("MEDIA_CLOSED", opened.read_at, 0)

    def test_size_mismatch(self):
        _, row = self.media()
        self.path(row).write_bytes(b"short")
        self.error("MEDIA_INVALID", self.open, row["id"])

    def test_symlink_media_and_fifo_refused_without_blocking(self):
        _, row = self.media()
        path = self.path(row)
        other = self.root / "other"
        other.write_bytes(self.payload)
        path.unlink()
        path.symlink_to(other)
        self.error("MEDIA_IO_ERROR", self.open, row["id"])
        path.unlink()
        os.mkfifo(path, 0o600)
        self.error("MEDIA_INVALID", self.open, row["id"])

    def test_symlink_media_directory_refused(self):
        _, row = self.media()
        directory = self.root / "working"
        renamed = self.root / "renamed"
        directory.rename(renamed)
        directory.symlink_to(renamed, target_is_directory=True)
        self.error("MEDIA_IO_ERROR", self.open, row["id"])

    def test_replaced_media_detected_while_open(self):
        _, row = self.media()
        path = self.path(row)
        with self.reader.open_media(row["id"]) as opened:
            path.rename(self.root / "old")
            path.write_bytes(self.payload)
            self.error("MEDIA_CHANGED", opened.read_at, 0)

    def test_in_place_change_detected_while_open(self):
        _, row = self.media()
        with self.reader.open_media(row["id"]) as opened:
            self.path(row).write_bytes(b"x" * len(self.payload))
            self.error("MEDIA_CHANGED", opened.read_at, 0)

    def test_directory_replacement_detected_while_open(self):
        _, row = self.media()
        with self.reader.open_media(row["id"]) as opened:
            (self.root / "working").rename(self.root / "old-dir")
            (self.root / "working").mkdir()
            self.error("MEDIA_CHANGED", opened.read_at, 0)

    def test_no_rehash_on_open_recorded_hash_not_current_proof(self):
        _, row = self.media()
        altered = b"x" * len(self.payload)
        self.path(row).write_bytes(altered)  # same-size mutation before open
        with self.reader.open_media(row["id"]) as opened:
            self.assertEqual(opened.read_at(0), altered)
            self.assertNotEqual(hashlib.sha256(altered).hexdigest(), opened.record.expected_sha256)

    def test_generic_archive_or_cache_without_frame(self):
        for kind, extension in (("ARCHIVE", "mp4"), ("CACHE", "jpg")):
            _, row = self.media(kind=kind, extension=extension, frame=False)
            with self.reader.open_media(row["id"]) as opened:
                self.assertEqual(opened.record.kind, kind)
                self.assertEqual(opened.record.extension, extension)
                self.assertIsNone(opened.record.capture_context)
                self.assertIsNone(opened.record.frame_id)

    def test_invalid_managed_path_refused(self):
        _, row = self.media()
        self.sql("UPDATE media SET relative_path=? WHERE id=?", ("../outside", row["id"]))
        self.error("CATALOGUE_INVALID", self.reader.get_media, row["id"])

    def test_invalid_seal_or_missing_sealed_metadata_refused(self):
        op, row = self.media()
        self.sql("UPDATE publication_sets SET members=? WHERE operation_id=?", ("{}", op["id"]))
        self.error("CATALOGUE_INVALID", self.reader.get_media, row["id"])
        self.sql("UPDATE publication_sets SET members=? WHERE operation_id=?",
                 ('{"' + row["id"] + '":1}', op["id"]))
        self.cat.append_metadata(row["id"], {"new": True}, expected_revision=1)
        self.sql("DELETE FROM metadata WHERE media_id=? AND revision=1", (row["id"],))
        self.error("CATALOGUE_INVALID", self.reader.get_media, row["id"])

    def test_oversized_or_invalid_latest_metadata_refused(self):
        _, row = self.media()
        for payload in ("not json", "[]", '{"x":NaN}', '{"x":1,"x":2}', "x" * (MAX_JSON_BYTES+1)):
            self.sql("UPDATE metadata SET payload=? WHERE media_id=?", (payload, row["id"]))
            self.error("CATALOGUE_INVALID", self.reader.get_media, row["id"])

    def test_bad_catalogue_identity_or_schema_refused(self):
        _, row = self.media()
        self.sql("PRAGMA user_version=1")
        self.error("CATALOGUE_INVALID", self.reader.get_media, row["id"])
        self.sql("PRAGMA user_version=3")
        self.sql("CREATE TABLE unexpected (id INT)")
        self.error("CATALOGUE_INVALID", self.reader.get_media, row["id"])

    def test_missing_database_does_not_create(self):
        with tempfile.TemporaryDirectory() as root:
            reader = MediaReader(root)
            self.error("CATALOGUE_UNAVAILABLE", reader.get_media, str(uuid4()))
            self.assertEqual(list(Path(root).iterdir()), [])

    def test_database_symlink_refused(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root) / "catalogue.sqlite3"
            p.symlink_to(self.root / "catalogue.sqlite3")
            self.error("CATALOGUE_INVALID", MediaReader(root).get_media, str(uuid4()))

    def test_database_sidecar_symlink_refused(self):
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root)
            (directory / "catalogue.sqlite3").write_bytes(b"fixture")
            wal = directory / "catalogue.sqlite3-wal"
            wal.symlink_to(self.root / "catalogue.sqlite3")
            self.error("CATALOGUE_INVALID", MediaReader(root).get_media, str(uuid4()))
            self.assertTrue(wal.is_symlink())

    def test_root_replacement_refused(self):
        with tempfile.TemporaryDirectory() as parent:
            root = Path(parent) / "root"
            root.mkdir(mode=0o700)
            reader = MediaReader(root)
            root.rename(Path(parent) / "old")
            root.mkdir(mode=0o700)
            self.error("CATALOGUE_INVALID", reader.get_media, str(uuid4()))

    def test_nonprivate_and_symlink_root_refused(self):
        self.root.chmod(0o755)
        self.error("CATALOGUE_INVALID", MediaReader, self.root)
        self.root.chmod(0o700)
        with tempfile.TemporaryDirectory() as parent:
            alias = Path(parent) / "alias"
            alias.symlink_to(self.root, target_is_directory=True)
            self.error("CATALOGUE_INVALID", MediaReader, alias)

    def test_no_read_whole_catalogue_or_hash_of_file(self):
        _, row = self.media()
        with patch("storage.publication._verify_steps", side_effect=AssertionError("rehash")):
            with self.reader.open_media(row["id"]) as opened:
                self.assertEqual(opened.read_at(0, 1), self.payload[:1])


if __name__ == "__main__":
    unittest.main()

class DiagnosticPageTests(unittest.TestCase):
    def test_committed_pairs_only_and_keyset_pages(self):
        with tempfile.TemporaryDirectory() as work, Catalogue(work,reserve_bytes=0,service_layout=True) as cat:
            with Recovery(cat) as recovery:
                while not recovery.done: recovery.step()
            def capture(namespace="LIVE", committed=True, camera="CAM01"):
                raw,meta,frame=[str(uuid4()) for _ in range(3)]
                data=b"test dng"; sidecar=b"test metadata"
                context={"namespace":namespace,"material_purpose":"TEST","mission_id":None,
                         "acquired_host_realtime_ns":1798345282361629329,
                         "original_media_id":raw,"metadata_media_id":meta}
                op=cat.admit(str(uuid4()),"bench",{},len(data)+len(sidecar))
                cat.register_frame(op["id"],camera,context,frame_id=frame)
                for media_id,extension,payload in ((raw,"dng",data),(meta,"json",sidecar)):
                    cat.register_media(op["id"],kind="WORKING",extension=extension,
                        expected_bytes=len(payload),sha256=hashlib.sha256(payload).hexdigest(),
                        frame_id=frame,media_id=media_id)
                    cat.append_metadata(media_id,context,expected_revision=0)
                    Publication(cat).publish(media_id,io.BytesIO(payload))
                if committed: Publication(cat).commit_set(op["id"],[raw,meta])
                return raw
            expected={capture(),capture(camera="CAM05"),capture()}
            capture(namespace="BENCH");capture(committed=False)
            reader=MediaReader(work)
            first=reader.diagnostic_page(limit=2)
            self.assertEqual(len(first["items"]),2)
            stamp,media_id=first["next_cursor"].split(":")
            last=reader.diagnostic_page((int(stamp),media_id),limit=2)
            self.assertEqual(len(last["items"]),1)
            self.assertIsNone(last["next_cursor"])
            self.assertEqual({x["media_id"] for x in first["items"]+last["items"]},expected)
            self.assertTrue(all(x["availability"]=="VERIFIED" for x in first["items"]+last["items"]))
            with self.assertRaises(ValueError):reader.diagnostic_page(limit=17)
