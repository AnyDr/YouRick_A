"""E.2.2 actual SQLite, file publication, recovery and read-only access.

The native codec is substituted here; E.2.1 tests/target cover the codec itself.
"""

from contextlib import closing
import hashlib
import io
import os
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from storage.catalogue import Catalogue, Conflict, InsufficientSpace, WriterBusy
from storage.publication import Publication, IntegrityError
from storage.reader import MediaReader, MediaReadError
from storage.recovery import Recovery
from vision import processing_catalogue as processing


def sha(data):
    return hashlib.sha256(data).hexdigest()


class CatalogueProcessingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cat = Catalogue(self.root, reserve_bytes=0)
        self.addCleanup(lambda: self.cat.close())
        with Recovery(self.cat) as recovery:
            while not recovery.done:
                recovery.step()
        self.original = b"fixture DNG"
        self.a, self.b, self.frame = (str(uuid4()) for _ in range(3))
        op = self.cat.admit("capture", "bench", {}, 65536)
        self.source_op = op["id"]
        self.context = {"schema": 1, "namespace": "BENCH", "mission_id": None,
                        "operation_id": self.source_op, "frame_id": self.frame,
                        "original_media_id": self.a, "metadata_media_id": self.b,
                        "original": {"extension": "dng", "bytes": len(self.original), "sha256": sha(self.original)},
                        "configuration": {"resolution": [48, 32]},
                        "actual": {"colour_gains": [2.3, 1.35], "validity": {"colour_gains": "OBSERVED"}}}
        self.sidecar = json.dumps(self.context).encode()
        self.cat.register_frame(self.source_op, "CAM01", self.context, frame_id=self.frame)
        for mid, extension, data in ((self.a, "dng", self.original), (self.b, "json", self.sidecar)):
            self.cat.register_media(self.source_op, kind="WORKING", extension=extension,
                                    expected_bytes=len(data), sha256=sha(data), media_id=mid, frame_id=self.frame)
            self.cat.append_metadata(mid, self.context, expected_revision=0)
            Publication(self.cat).publish(mid, io.BytesIO(data))
        self.capture_receipt = Publication(self.cat).commit_set(self.source_op, [self.a, self.b])
        self.real_engine = processing.engine.process_bench
        mocked = patch.object(processing.engine, "process_bench", side_effect=self.fake_engine)
        self.codec = mocked.start()
        self.addCleanup(mocked.stop)

    def fake_engine(self, original, metadata, metadata_hash, output):
        self.assertEqual(original.read_bytes(), self.original)
        self.assertEqual(metadata.read_bytes(), self.sidecar)
        self.assertEqual(metadata_hash, sha(self.sidecar))
        result = output / "result"
        result.mkdir()
        data = b"fake TIFF bytes (native engine covered separately)"
        (result / "derivative.tiff").write_bytes(data)
        report = {"schema": 1, "namespace": "BENCH", "recipe": processing.engine.RECIPE,
                  "source": {key: self.context[key] for key in ("original_media_id", "metadata_media_id", "frame_id", "operation_id")},
                  "metadata_sha256": metadata_hash, "original_sha256": sha(self.original),
                  "originals_unchanged": True,
                  "derivative": {"file": "derivative.tiff", "sha256": sha(data), "bytes": len(data),
                                 "resolution": [48, 32], "bit_depth": 16}}
        (result / "report.json").write_text(json.dumps(report))
        return report

    def process(self):
        return processing.process_catalogue(self.cat, self.a, self.b)

    def reopen(self):
        self.cat.close()
        self.cat = Catalogue(self.root, reserve_bytes=0)

    def assert_original(self):
        self.assertEqual(self.cat.settled_receipt(self.source_op), self.capture_receipt)
        self.assertEqual((self.root / "working" / (self.a + ".dng")).read_bytes(), self.original)
        self.assertEqual((self.root / "working" / (self.b + ".json")).read_bytes(), self.sidecar)

    def assert_unpublished(self):
        self.assertEqual(len(list((self.root / "working").iterdir())), 2)
        self.assertIsNone(self.cat.next_operation("ADMITTED"))
        self.assertIsNone(self.cat.next_operation("SEALED"))
        self.assert_original()

    def test_commit_links_and_replay_after_clean_restart(self):
        result = self.process()
        self.assertFalse(result["replay"])
        self.assertEqual(result["result"], "BENCH_DERIVATIVE_COMMITTED")
        self.assertEqual(len(result["files"]), 2)
        self.assertNotEqual(result["receipt"]["operation_id"], self.source_op)
        for row in result["files"]:
            with MediaReader(self.root).open_media(row["id"]) as opened:
                self.assertIsNone(opened.record.frame_id)
                self.assertEqual(sha(opened.read_at(0)), row["expected_sha256"])
                self.assertEqual(opened.record.metadata["source"]["frame_id"], self.frame)
            with closing(sqlite3.connect(self.root / "catalogue.sqlite3")) as db:
                links = db.execute("SELECT source_id FROM media_sources WHERE media_id=?", (row["id"],)).fetchall()
            self.assertEqual({x[0] for x in links}, {self.a, self.b})
        self.assert_original()
        self.assertFalse((self.root / processing.WORKSPACE).exists())
        self.assertTrue(self.cat.clean_shutdown())
        self.reopen()
        replay = self.process()
        self.assertTrue(replay["replay"])
        self.assertEqual(result["receipt"], replay["receipt"])
        self.assertEqual(result["files"], replay["files"])
        self.codec.assert_called_once()
        self.assertEqual(self.cat.diagnostics()["capacity"]["reserved_bytes"], 0)
        self.assertTrue(self.cat.clean_shutdown())

    def test_swapped_ids_and_missing_source_never_process(self):
        with self.assertRaises(ValueError):
            processing.process_catalogue(self.cat, self.b, self.a)
        with self.assertRaises(MediaReadError):
            processing.process_catalogue(self.cat, self.a, str(uuid4()))
        self.codec.assert_not_called()
        self.assert_unpublished()

    def test_tampered_source_same_length(self):
        (self.root / "working" / (self.a + ".dng")).write_bytes(b"!" * len(self.original))
        with self.assertRaisesRegex(Conflict, "SHA-256"):
            self.process()
        self.codec.assert_not_called()
        self.assertFalse((self.root / processing.WORKSPACE).exists())
        self.assertIsNone(self.cat.next_operation("ADMITTED"))

    def test_capacity_denial_and_engine_fault_do_not_register(self):
        with patch.object(processing, "TEMP_BUDGET", 10**15), self.assertRaises(InsufficientSpace):
            self.process()
        self.codec.assert_not_called()
        self.codec.side_effect = RuntimeError("decode failed")
        with self.assertRaisesRegex(RuntimeError, "decode failed"):
            self.process()
        self.assert_unpublished()
        self.assertFalse((self.root / processing.WORKSPACE).exists())

    def test_replay_after_first_file_published(self):
        publish = Publication.publish
        def fail_second(instance, mid, stream):
            if instance.catalogue.media(mid)["relative_path"].endswith(".json"):
                raise OSError("interrupted before report write")
            return publish(instance, mid, stream)
        with patch.object(Publication, "publish", fail_second), self.assertRaises(OSError):
            self.process()
        op = self.cat.next_operation("SEALED")
        path = self.root / processing.WORKSPACE
        self.assertTrue((path / "ready.json").exists())
        self.assertIsNone(self.cat.settled_receipt(op["id"]))
        ids = set(json.loads(self.cat.set_record(op["id"])["members"]))
        for mid in ids:
            with self.assertRaises(MediaReadError):
                MediaReader(self.root).get_media(mid)
        self.reopen()
        result = self.process()
        self.assertTrue(result["replay"])
        self.assertEqual(result["receipt"]["operation_id"], op["id"])
        self.assertEqual(set(result["receipt"]["members"]), ids)
        self.codec.assert_called_once()
        self.assert_original()

    def test_recovery_after_both_files_published_before_ack(self):
        with patch.object(Publication, "commit_set", side_effect=OSError("before ACK")), self.assertRaises(OSError):
            self.process()
        op = self.cat.next_operation("SEALED")
        self.reopen()
        result = self.process()
        self.assertEqual(result["receipt"]["operation_id"], op["id"])
        self.assertTrue(result["replay"])
        self.codec.assert_called_once()
        self.assertFalse((self.root / processing.WORKSPACE).exists())

    def test_restart_after_partial_registration(self):
        register = Catalogue.register_media
        def fail_second(instance, operation_id, **kwargs):
            if kwargs["extension"] == "json":
                raise OSError("before second registration")
            return register(instance, operation_id, **kwargs)
        with patch.object(Catalogue, "register_media", fail_second), self.assertRaises(OSError):
            self.process()
        op = self.cat.next_operation("ADMITTED")
        self.reopen()
        result = self.process()
        self.assertEqual(result["receipt"]["operation_id"], op["id"])
        self.assertTrue(result["replay"])
        self.codec.assert_called_once()
        self.assert_original()

    def test_restart_after_final_root_sync_fence_failure(self):
        with patch.object(Catalogue, "_confirm_root_sync", side_effect=OSError("sync fence failed")), self.assertRaises(OSError):
            self.process()
        unsettled = self.cat.next_unsettled()["operation_id"]
        self.assertIsNone(self.cat.settled_receipt(unsettled))
        self.reopen()
        result = self.process()
        self.assertEqual(result["receipt"]["operation_id"], unsettled)
        self.assertTrue(result["replay"])
        self.codec.assert_called_once()
        self.assertIsNone(self.cat.next_unsettled())

    @unittest.skipUnless(os.path.isfile(processing.engine.MAGICK) and os.path.isfile(processing.engine.PRLIMIT),
                         "native ImageMagick/prlimit unavailable")
    def test_native_filter_to_catalogue_with_synthetic_decoded_image(self):
        self.codec.side_effect = self.real_engine
        run = processing.engine._run
        def fake_libraw(args, work):
            if args[0] == "/usr/bin/dpkg-query":
                return "fixture-version"
            if args[0] == processing.engine.RAW:
                return run([processing.engine.MAGICK, "-size", "48x32", "xc:#a4521e",
                            "-depth", "16", "TIFF:decoded.tiff"], work)
            return run(args, work)
        with patch.object(processing.engine, "_run", side_effect=fake_libraw):
            result = self.process()
        tiff = next(row for row in result["files"] if row["relative_path"].endswith(".tiff"))
        report = next(row for row in result["files"] if row["relative_path"].endswith(".json"))
        data = json.loads((self.root / report["relative_path"]).read_bytes())
        self.assertEqual(data["derivative"]["sha256"], tiff["expected_sha256"])
        self.assertEqual(data["derivative"]["resolution"], [48, 32])
        self.assert_original()

    def test_partial_stage_preserved_without_ack(self):
        def partial(instance, mid, stream):
            stage = self.root / "staging"
            (stage / (mid + ".part")).write_bytes(b"partial")
            raise OSError("interrupted inside write")
        with patch.object(Publication, "publish", partial), self.assertRaises(OSError):
            self.process()
        op = self.cat.next_operation("SEALED")
        self.reopen()
        with self.assertRaises(IntegrityError):
            self.process()
        self.assertIsNone(self.cat.settled_receipt(op["id"]))
        self.assertTrue((self.root / processing.WORKSPACE / "ready.json").exists())
        self.assertEqual([x.read_bytes() for x in (self.root / "staging").iterdir()], [b"partial"])
        self.codec.assert_called_once()
        self.assert_original()

    def test_unrelated_pending_refused_and_writer_exclusive(self):
        self.cat.admit("other", "bench", {}, 10)
        with self.assertRaisesRegex(Conflict, "unrelated"):
            self.process()
        self.codec.assert_not_called()
        with self.assertRaises(WriterBusy):
            Catalogue(self.root, reserve_bytes=0)

    def test_committed_derivative_corruption_refuses_replay(self):
        result = self.process()
        row = next(r for r in result["files"] if r["relative_path"].endswith(".tiff"))
        (self.root / row["relative_path"]).write_bytes(b"corrupt")
        with self.assertRaises(IntegrityError):
            self.process()
        self.codec.assert_called_once()
        self.assert_original()


if __name__ == "__main__":
    unittest.main()
