"""Isolated Storage contract tests using real files and SQLite, no camera."""
import hashlib
from pathlib import Path
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch
from uuid import uuid4

from storage.catalogue import Catalogue, Conflict, InvalidCatalogue, WriterBusy, _json
from storage.publication import IntegrityError
from storage.reader import MediaReadError
from storage.service import StorageOwner, SpoolRef, FRAME_BYTES, RESERVATION_BYTES


def uid():
    return str(uuid4())


def fixture(spool, request_id, operation_id, camera="CAM01"):
    frame, original, metadata = uid(), uid(), uid()
    image = b"II*\0" + b"diagnostic fixture" * 100
    context = {"schema": 1, "namespace": "TEST", "material_purpose": "TEST", "mission_id": None,
               "request_id": request_id, "operation_id": operation_id, "frame_id": frame,
               "original_media_id": original, "metadata_media_id": metadata,
               "binding": {"camera_id": camera}, "requested_profile": {"preset_id": "L09", "revision": 1},
               "acquired_host_realtime_ns": 1798329600000000000,
               "original": {"extension": "dng", "bytes": len(image), "sha256": hashlib.sha256(image).hexdigest()}}
    refs = []
    for media, payload, extension in ((original, image, "dng"), (metadata, _json(context).encode(), "json")):
        ref = SpoolRef(media, len(payload), hashlib.sha256(payload).hexdigest(), extension)
        (spool / ref.name).write_bytes(payload)
        refs.append(ref)
    return frame, *refs


class StorageServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="yorik-storage-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.data, self.spool = self.root / "data", self.root / "spool"
        for p in (self.data, self.spool):
            p.mkdir(mode=0o700)
        self.owner = self.open()
        self.addCleanup(lambda: self.owner.close())

    def open(self):
        owner = StorageOwner(self.data, self.spool, reserve_bytes=0,
                             max_unsettled=2, spool_budget_bytes=2 * FRAME_BYTES)
        self.assertTrue(owner.recover())
        return owner

    def admit(self, request="request1", camera="CAM01"):
        return self.owner.admit(request, "isolated", camera, "L09", 1)

    def test_exact_receipt_without_spool_and_read_only(self):
        a = self.admit(camera="CAM02")
        args = fixture(self.spool, "request1", a["operation_id"], "CAM02")
        r = self.owner.commit("request1", "isolated", a["operation_id"], *args)
        self.assertEqual(r["state"], "COMMITTED")
        self.assertEqual(r, self.owner.reader.lookup_operation("request1", "isolated"))
        for ref in args[1:]:
            rec = self.owner.reader.get_media(ref.media_id)
            self.assertEqual(rec.expected_sha256, ref.sha256)
            self.assertTrue((self.spool / ref.name).exists())
            (self.spool / ref.name).unlink()
        paths = list((self.data / "TEST").glob("*/CAM02/*"))
        self.assertEqual(len(paths), 2)
        self.assertEqual(r, self.owner.commit("request1", "isolated", a["operation_id"], *args))
        self.assertEqual(self.admit(camera="CAM02"), {**r, "created": False})
        self.assertTrue(self.owner.close(clean=True))
        self.owner = self.open()
        self.assertEqual(r, self.owner.reader.lookup_operation("request1", "isolated"))

    def test_outstanding_bound_conflict_and_independent_read(self):
        a = self.admit()
        self.admit("request2")
        with self.assertRaises(WriterBusy):
            self.admit("request3")
        self.assertEqual(self.admit(), {**a, "created": False})
        with self.assertRaises(Conflict):
            self.admit(camera="CAM02")
        with self.assertRaises(MediaReadError):
            self.owner.reader.lookup_operation("request1", "other")
        seen = []
        def read():
            seen.append(self.owner.reader.lookup_operation("request1", "isolated"))
            seen.append(self.owner.reader.storage_status(0))
        with self.owner.catalogue._transaction():
            t = Thread(target=read)
            t.start()
            t.join(2)
            self.assertFalse(t.is_alive(), "read depended on writer lock")
        self.assertEqual(seen[0]["state"], "RESERVED")
        self.assertEqual(seen[1]["capacity"]["reserved_bytes"], 2 * RESERVATION_BYTES)
        self.assertEqual(seen[1]["unsettled_count"], 2)

    def test_cancel_and_abandon_retained_identities(self):
        a = self.admit()
        op, generation = a["operation_id"], uid()
        self.assertEqual(self.owner.cancel_unused("request1", "isolated", op, generation, "proved never started")["state"], "CANCELLED")
        self.assertEqual(self.admit()["state"], "CANCELLED")
        self.owner.cancel_unused("request1", "isolated", op, generation, "proved never started")
        with self.assertRaises(Conflict):
            self.owner.cancel_unused("request1", "isolated", op, uid(), "proved never started")
        b = self.admit("request2")
        args = fixture(self.spool, "request2", b["operation_id"])
        self.owner.catalogue.resolve_abandoned(b["operation_id"], actor="maintenance", reason="unknown exposure",
                                               evidence={"source": "isolated fault test"})
        self.assertEqual(self.owner.reader.lookup_operation("request2", "isolated")["state"], "ABANDONED")
        with self.assertRaises(Conflict):
            self.owner.commit("request2", "isolated", b["operation_id"], *args)
        self.assertEqual(self.owner.reader.storage_status(0)["unsettled_count"], 0)
        self.assertTrue(all((self.spool / r.name).exists() for r in args[1:]))
        self.assertTrue(self.owner.close(clean=True))
        self.owner = self.open()
        self.assertEqual(self.admit("request2")["state"], "ABANDONED")

    def test_failed_member_recovery_and_retry(self):
        a = self.admit()
        args = fixture(self.spool, "request1", a["operation_id"])
        publish = self.owner.publication.publish
        def fail_second(media_id, stream):
            if media_id == args[2].media_id:
                raise OSError("injected write failure")
            return publish(media_id, stream)
        with patch.object(self.owner.publication, "publish", side_effect=fail_second):
            with self.assertRaises(OSError):
                self.owner.commit("request1", "isolated", a["operation_id"], *args)
        self.assertEqual(self.owner.reader.lookup_operation("request1", "isolated")["state"], "UNSETTLED")
        self.assertFalse(self.owner.close(clean=True))
        self.owner = self.open()
        self.assertEqual(self.owner.reader.lookup_operation("request1", "isolated")["state"], "UNSETTLED")
        self.assertEqual(self.owner.commit("request1", "isolated", a["operation_id"], *args)["state"], "COMMITTED")

    def test_root_sync_fence_withholds_read_receipt_until_recovery(self):
        a = self.admit()
        args = fixture(self.spool, "request1", a["operation_id"])
        with patch.object(self.owner.catalogue, "_confirm_root_sync", side_effect=OSError("lost sync fence")):
            with self.assertRaises(OSError):
                self.owner.commit("request1", "isolated", a["operation_id"], *args)
        self.assertEqual(self.owner.reader.lookup_operation("request1", "isolated")["state"], "UNSETTLED")
        with self.assertRaises(Conflict):
            self.owner.catalogue.resolve_abandoned(a["operation_id"], actor="maintenance", reason="uncertain",
                                                   evidence={"source": "fault test"})
        self.assertFalse(self.owner.close(clean=True))
        self.owner = self.open()
        recovered = self.owner.reader.lookup_operation("request1", "isolated")
        self.assertEqual(recovered["state"], "COMMITTED")
        self.assertEqual(recovered, self.owner.commit("request1", "isolated", a["operation_id"], *args))

    def test_scope_and_integrity_failure_never_commits(self):
        a = self.admit()
        args = fixture(self.spool, "request1", a["operation_id"])
        with self.assertRaises(Conflict):
            self.owner.commit("request1", "other", a["operation_id"], *args)
        p = self.spool / args[1].name
        p.write_bytes(b"x" * args[1].size)
        with self.assertRaises(IntegrityError):
            self.owner.commit("request1", "isolated", a["operation_id"], *args)
        self.assertNotEqual(self.owner.reader.lookup_operation("request1", "isolated")["state"], "COMMITTED")
        p.unlink()
        p.symlink_to(self.spool / args[2].name)
        with self.assertRaises(OSError):
            self.owner.commit("request1", "isolated", a["operation_id"], *args)

    def test_schema_explicit_no_migration(self):
        self.owner.close()
        other = self.root / "old"
        other.mkdir(mode=0o700)
        with Catalogue(other, diagnostic_layout=True):
            pass
        with self.assertRaises(InvalidCatalogue):
            StorageOwner(other, self.spool, reserve_bytes=0, max_unsettled=2, spool_budget_bytes=2 * FRAME_BYTES)
        self.owner = self.open()


if __name__ == "__main__":
    unittest.main()
