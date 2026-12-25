"""E.3 queue, schema migration and offline processing on real SQLite/files."""

import hashlib
import io
import json
from pathlib import Path
import tempfile
from threading import Event
import unittest
from unittest.mock import patch
from uuid import uuid4

from storage.catalogue import Catalogue, Conflict, WriterBusy, InvalidCatalogue
from storage.publication import Publication
from storage.reader import MediaReader, MediaReadError
from storage.recovery import Recovery
from vision import processing_catalogue as processing
from vision import processing_scheduler as scheduler


def sha(data):
    return hashlib.sha256(data).hexdigest()


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cat = Catalogue(self.root, reserve_bytes=0)
        self.addCleanup(lambda: self.cat.close())
        with Recovery(self.cat) as recovery:
            while not recovery.done:
                recovery.step()
        self.sources = [self.capture(n) for n in range(3)]
        self.assertTrue(self.cat.clean_shutdown())
        self.cat = Catalogue(self.root, reserve_bytes=0, migrate_v3=True)
        self.queue = scheduler.Scheduler(self.cat)
        self.queue.reconcile()
        mocked = patch.object(processing.engine, "process_bench", side_effect=self.fake_engine)
        self.codec = mocked.start()
        self.addCleanup(mocked.stop)

    def capture(self, n):
        original = f"fixture DNG {n}".encode()
        a, b, frame = (str(uuid4()) for _ in range(3))
        op = self.cat.admit(f"capture-{n}", "bench", {}, 65536)["id"]
        context = {"schema": 1, "namespace": "BENCH", "mission_id": None,
                   "operation_id": op, "frame_id": frame, "original_media_id": a, "metadata_media_id": b,
                   "original": {"extension": "dng", "bytes": len(original), "sha256": sha(original)},
                   "configuration": {"resolution": [48, 32]},
                   "actual": {"colour_gains": [2.3, 1.35], "validity": {"colour_gains": "OBSERVED"}}}
        sidecar = json.dumps(context).encode()
        self.cat.register_frame(op, "CAM01", context, frame_id=frame)
        for mid, extension, data in ((a, "dng", original), (b, "json", sidecar)):
            self.cat.register_media(op, kind="WORKING", extension=extension, expected_bytes=len(data),
                                    sha256=sha(data), media_id=mid, frame_id=frame)
            self.cat.append_metadata(mid, context, expected_revision=0)
            Publication(self.cat).publish(mid, io.BytesIO(data))
        receipt = Publication(self.cat).commit_set(op, [a, b])
        return a, b, original, sidecar, receipt

    def fake_engine(self, original, metadata, metadata_hash, output):
        data = original.read_bytes()
        context = json.loads(metadata.read_bytes())
        self.assertEqual(sha(data), context["original"]["sha256"])
        self.assertEqual(sha(metadata.read_bytes()), metadata_hash)
        result = output / "result"
        result.mkdir()
        derivative = b"fixture TIFF " + data
        (result / "derivative.tiff").write_bytes(derivative)
        report = {"schema": 1, "namespace": "BENCH", "recipe": processing.engine.RECIPE,
                  "source": {key: context[key] for key in ("original_media_id", "metadata_media_id", "frame_id", "operation_id")},
                  "metadata_sha256": metadata_hash, "original_sha256": sha(data), "originals_unchanged": True,
                  "derivative": {"file": "derivative.tiff", "sha256": sha(derivative), "bytes": len(derivative),
                                 "resolution": [48, 32], "bit_depth": 16}}
        (result / "report.json").write_text(json.dumps(report))
        return report

    def enqueue(self, n):
        return self.queue.enqueue(*self.sources[n][:2])

    def reopen(self, *, clean=False):
        if clean:
            self.assertTrue(self.cat.clean_shutdown())
        else:
            self.cat.close()
        self.cat = Catalogue(self.root, reserve_bytes=0)
        self.queue = scheduler.Scheduler(self.cat)
        self.queue.reconcile()

    def assert_sources(self):
        for a, b, original, sidecar, receipt in self.sources:
            self.assertEqual(self.cat.settled_receipt(receipt["operation_id"]), receipt)
            self.assertEqual((self.root / "working" / (a + ".dng")).read_bytes(), original)
            self.assertEqual((self.root / "working" / (b + ".json")).read_bytes(), sidecar)
            self.assertEqual(MediaReader(self.root).get_media(a).expected_sha256, sha(original))

    def test_explicit_migration_preserves_sources_and_reopens(self):
        self.assertEqual(self.cat.diagnostics()["schema_version"], 4)
        self.assertEqual(self.queue.status()["mode"], "PAUSED")
        self.assert_sources()
        self.reopen(clean=True)
        self.assertEqual(self.cat.diagnostics()["schema_version"], 4)
        self.assert_sources()

    def test_fifo_duplicate_pause_resume_and_completed_receipts(self):
        jobs = [self.enqueue(n) for n in range(3)]
        self.assertFalse(self.enqueue(0)["created"])
        self.assertEqual(self.queue.status()["remaining"], 3)
        stop, events = Event(), []
        def pause_after_first(event):
            events.append(event)
            if event["event"] == "COMPLETED":
                stop.set()
        self.assertTrue(self.queue.run(stop, emit=pause_after_first))
        self.assertEqual(self.queue.status()["counts"], {"QUEUED": 2, "PROCESSING": 0, "COMPLETED": 1, "FAILED": 0})
        self.assertEqual(self.queue.status()["mode"], "PAUSED")
        self.reopen(clean=True)
        self.assertEqual(self.codec.call_count, 1)
        self.assertTrue(self.queue.run(Event(), emit=events.append))
        completed = [x for x in events if x["event"] == "COMPLETED"]
        self.assertEqual([x["request_id"] for x in completed], [j["request_id"] for j in jobs])
        self.assertEqual([x["counts"]["COMPLETED"] for x in completed], [1, 2, 3])
        self.assertTrue(all(x["elapsed_ms"] >= 0 for x in completed))
        for job in jobs:
            row = self.queue._job(job["request_id"])
            self.assertEqual(row["state"], "COMPLETED")
            self.assertEqual(row["attempts"], 1)
            self.assertIsNotNone(self.cat.settled_receipt(row["operation_id"]))
        self.assertFalse(self.enqueue(1)["created"])
        self.assertTrue(self.queue.run(Event()))
        self.assertEqual(self.codec.call_count, 3)
        self.assert_sources()
        self.assertTrue(self.cat.clean_shutdown())

    def test_pending_and_history_limits_duplicates_still_return_existing(self):
        with patch.object(scheduler, "MAX_PENDING", 2):
            self.enqueue(0)
            self.enqueue(1)
            self.assertFalse(self.enqueue(1)["created"])
            with self.assertRaisesRegex(Conflict, "capacity"):
                self.enqueue(2)
        with patch.object(scheduler, "MAX_RECORDS", 2):
            with self.assertRaisesRegex(Conflict, "capacity"):
                self.enqueue(2)
        self.codec.assert_not_called()

    def test_restart_after_claim_is_paused_without_native_replay(self):
        job = self.enqueue(0)
        self.queue._set_mode("RUNNING")
        self.assertEqual(self.queue._claim()["state"], "PROCESSING")
        self.reopen()
        self.assertEqual(self.queue.status()["mode"], "PAUSED")
        self.assertEqual(self.queue._job(job["request_id"])["state"], "QUEUED")
        self.codec.assert_not_called()
        self.assertTrue(self.queue.run(Event()))
        self.assertEqual(self.queue._job(job["request_id"])["attempts"], 2)
        self.codec.assert_called_once()

    def test_restart_after_durable_commit_before_queue_completion(self):
        job = self.enqueue(0)
        self.queue._set_mode("RUNNING")
        active = self.queue._claim()
        result = self.queue._execute(active)
        self.reopen()
        recovered = self.queue._job(job["request_id"])
        self.assertEqual(recovered["state"], "COMPLETED")
        self.assertEqual(recovered["operation_id"], result["receipt"]["operation_id"])
        self.assertEqual(self.cat.settled_receipt(recovered["operation_id"]), result["receipt"])
        self.assertEqual(recovered["attempts"], 1)
        self.codec.assert_called_once()
        self.assertEqual(self.queue.status()["mode"], "PAUSED")

    def test_failure_retains_originals_explicit_retry(self):
        job = self.enqueue(0)
        self.enqueue(1)
        self.codec.side_effect = RuntimeError("decode failed")
        self.assertFalse(self.queue.run(Event()))
        self.assertEqual(self.queue._job(job["request_id"])["state"], "FAILED")
        self.assertEqual(self.queue.status()["remaining"], 1)
        self.assert_sources()
        self.reopen(clean=True)
        self.codec.side_effect = self.fake_engine
        with patch.object(scheduler, "MAX_PENDING", 2):
            with self.assertRaisesRegex(Conflict, "capacity"):
                self.enqueue(2)
            self.queue.retry(job["request_id"])
        self.assertTrue(self.queue.run(Event()))
        self.assertEqual(self.queue._job(job["request_id"])["attempts"], 2)
        self.assertEqual(self.queue.status()["counts"]["COMPLETED"], 2)
        self.assertEqual(self.codec.call_count, 3)
        self.assert_sources()

    def test_retained_publication_blocks_next_job_until_retry(self):
        first = self.enqueue(0)
        second = self.enqueue(1)
        publish = Publication.publish
        def fail_report(instance, mid, stream):
            if instance.catalogue.media(mid)["relative_path"].endswith(".json"):
                raise OSError("before report write")
            return publish(instance, mid, stream)
        with patch.object(Publication, "publish", fail_report):
            self.assertFalse(self.queue.run(Event()))
        self.reopen()
        with self.assertRaisesRegex(Conflict, "explicit retry"):
            self.queue.run(Event())
        self.assertEqual(self.queue._job(second["request_id"])["state"], "QUEUED")
        self.queue.retry(first["request_id"])
        self.assertTrue(self.queue.run(Event(), max_jobs=1))
        self.assertEqual(self.queue._job(first["request_id"])["state"], "COMPLETED")
        self.codec.assert_called_once()
        self.assertEqual(self.queue.status()["remaining"], 1)
        self.assertTrue(self.queue.run(Event()))
        self.assertEqual(self.codec.call_count, 2)
        self.assert_sources()

    def test_missing_durable_receipt_never_completes(self):
        job = self.enqueue(0)
        with patch.object(processing, "process_catalogue", return_value={"request_id": job["request_id"], "receipt": None}):
            self.assertFalse(self.queue.run(Event()))
        row = self.queue._job(job["request_id"])
        self.assertEqual(row["state"], "FAILED")
        self.assertIsNone(row["operation_id"])
        self.codec.assert_not_called()

    def test_reader_refuses_modified_schema4(self):
        self.cat._db.execute("CREATE TABLE unexpected (x INTEGER)")
        with self.assertRaises(MediaReadError):
            MediaReader(self.root).get_media(self.sources[0][0])

    def test_recipe_change_fails_without_codec(self):
        job = self.enqueue(0)
        with patch.dict(processing.engine.RECIPE, {"revision": 99}):
            self.assertFalse(self.queue.run(Event()))
        self.assertIn("identity changed", self.queue._job(job["request_id"])["error"])
        self.codec.assert_not_called()

    def test_unrelated_operation_refuses_recovery(self):
        self.cat.admit("unrelated", "bench", {}, 128)
        with self.assertRaisesRegex(Conflict, "unrelated"):
            self.queue.reconcile()
        self.codec.assert_not_called()

    def test_shutdown_refuses_running_and_exclusive_writer(self):
        with self.assertRaises(WriterBusy):
            Catalogue(self.root, reserve_bytes=0)
        self.queue._set_mode("RUNNING")
        self.assertFalse(self.cat.clean_shutdown())
        self.reopen()
        self.assertTrue(self.cat.clean_shutdown())

    def test_stop_before_run_and_max_jobs(self):
        self.enqueue(0)
        self.enqueue(1)
        stop = Event()
        stop.set()
        self.assertTrue(self.queue.run(stop))
        self.codec.assert_not_called()
        self.assertTrue(self.queue.run(Event(), max_jobs=1))
        self.assertEqual(self.queue.status()["remaining"], 1)
        self.codec.assert_called_once()

    def test_schema3_default_is_not_implicitly_migrated(self):
        with tempfile.TemporaryDirectory() as root:
            with Catalogue(root, reserve_bytes=0) as cat:
                self.assertEqual(cat.schema_version, 3)
                with self.assertRaisesRegex(Conflict, "explicit"):
                    scheduler.Scheduler(cat)
            with Catalogue(root, reserve_bytes=0) as cat:
                self.assertEqual(cat.schema_version, 3)
            with Catalogue(root, reserve_bytes=0, migrate_v3=True) as cat:
                self.assertEqual(cat.schema_version, 4)
                cat._db.execute("CREATE TABLE unexpected (x INTEGER)")
            with self.assertRaises(InvalidCatalogue):
                Catalogue(root, reserve_bytes=0)


if __name__ == "__main__":
    unittest.main()
