from contextlib import closing
from datetime import datetime, timezone
import errno
import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from storage.catalogue import (APPLICATION_ID, Catalogue, Conflict, DIAGNOSTIC_SCHEMA_VERSION,
                               InvalidCatalogue, _SCHEMA_V2)
from storage.publication import CHUNK_BYTES, IntegrityError, Publication
from storage.reader import MediaReadError, MediaReader
from storage.recovery import Recovery


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.cat = Catalogue(self.root, reserve_bytes=0)
        self.addCleanup(self.cat.close)
        self.pub = Publication(self.cat)
        self.run_scan()

    def run_scan(self, **kwargs):
        with Recovery(self.cat, **kwargs) as scan:
            for _ in range(1000):
                result = scan.step()
                self.assertLessEqual(result["records"], scan.max_records)
                self.assertLessEqual(result["read_bytes"], scan.max_bytes)
                if result["done"]:
                    return result
            self.fail("scan did not finish")

    def reopen(self):
        self.cat.close()
        self.cat = Catalogue(self.root, reserve_bytes=0)
        self.addCleanup(self.cat.close)
        self.pub = Publication(self.cat)

    def media(self, data=b"media bytes", *, op=None, request=None):
        op = op or self.cat.admit(request or str(uuid4()), "bench", {}, len(data) * 2)
        row = self.cat.register_media(op["id"], kind="WORKING", extension="dng",
                                      expected_bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
        self.cat.append_metadata(row["id"], {"telemetry": None}, expected_revision=0)
        return op, row

    def path(self, row):
        return self.root / row["relative_path"]

    def stage(self, row):
        return self.root / "staging" / (row["id"] + ".part")

    def stage_data(self, row, data):
        self.stage(row).parent.mkdir(exist_ok=True)
        self.stage(row).write_bytes(data)

    def commit(self, op, row, data=b"media bytes"):
        self.pub.publish(row["id"], io.BytesIO(data))
        return self.pub.commit_set(op["id"], [row["id"]])

    def test_clean_restart_does_not_read_or_scan_archive(self):
        op, row = self.media()
        self.commit(op, row)
        self.assertTrue(self.cat.clean_shutdown())
        self.path(row).write_bytes(b"X" * row["expected_bytes"])
        self.reopen()
        self.assertEqual(self.cat.previous_shutdown, "CLEAN_SHUTDOWN")
        with patch("storage.publication._verify_steps", side_effect=AssertionError("archive read")), \
             patch("storage.recovery.os.scandir", side_effect=AssertionError("archive scan")):
            result = self.run_scan()
        self.assertEqual(result["mode"], "SKIPPED_CLEAN")
        self.assertEqual(result["read_bytes"], 0)
        self.assertEqual(self.cat.availability(row["id"])["status"], "VERIFIED")
        result = self.run_scan(full_audit=True)
        self.assertEqual(result["counts"]["CORRUPT"], 1)
        self.assertEqual(self.cat.availability(row["id"])["status"], "CORRUPT")
        self.assertEqual(self.cat.operation(op["id"])["state"], "COMMITTED")

    def test_dirty_restart_checks_only_pending_not_archive(self):
        old_op, old = self.media()
        self.commit(old_op, old)
        new_op, new = self.media()
        self.pub.publish(new["id"], io.BytesIO(b"media bytes"))
        self.cat.seal_set(new_op["id"], [new["id"]])
        self.path(old).unlink()
        old_check = self.cat.availability(old["id"])["checked_ns"]
        self.reopen()
        self.assertEqual(self.cat.previous_shutdown, "ACTIVE")
        result = self.run_scan()
        self.assertEqual(result["counts"]["RECONCILED_SET"], 1)
        self.assertEqual(self.cat.operation(new_op["id"])["state"], "COMMITTED")
        self.assertEqual(self.cat.availability(old["id"])["checked_ns"], old_check)
        self.assertEqual(self.cat.availability(old["id"])["status"], "VERIFIED")
        self.assertTrue(self.cat.clean_shutdown())

    def test_explicit_audit_records_missing_availability_without_changing_receipt(self):
        op, row = self.media()
        receipt = self.commit(op, row)
        self.path(row).unlink()
        result = self.run_scan(full_audit=True)
        self.assertEqual(result["counts"]["MISSING"], 1)
        check = self.cat.availability(row["id"])
        self.assertIsInstance(check["checked_ns"], int)
        self.assertEqual(check["status"], "MISSING")
        self.reopen()
        self.assertEqual(self.cat.availability(row["id"]), check)
        self.assertEqual(self.cat.set_record(op["id"])["committed_ns"], receipt["committed_ns"])
        self.assertEqual(self.cat.operation(op["id"])["state"], "COMMITTED")

    def test_unknown_new_root_requires_targeted_startup(self):
        with tempfile.TemporaryDirectory() as root:
            with Catalogue(root, reserve_bytes=0) as cat:
                self.assertEqual(cat.previous_shutdown, "UNKNOWN")
                self.assertTrue(cat.needs_startup_recovery)
                self.assertFalse(cat.clean_shutdown())

    def test_plain_close_never_marks_clean(self):
        self.reopen()
        self.assertEqual(self.cat.previous_shutdown, "ACTIVE")
        self.assertTrue(self.cat.needs_startup_recovery)

    def test_unsettled_operation_prevents_clean_marker(self):
        self.media()
        self.assertFalse(self.cat.clean_shutdown())
        self.reopen()
        self.assertEqual(self.cat.previous_shutdown, "ACTIVE")

    def test_complete_stage_sealed_recovery_without_source(self):
        op, row = self.media()
        self.stage_data(row, b"media bytes")
        self.cat.seal_set(op["id"], [row["id"]])
        self.reopen()
        result = self.run_scan()
        self.assertEqual(result["counts"]["RESTORED"], 1)
        self.assertEqual(result["counts"]["RECONCILED_SET"], 1)
        self.assertEqual(self.path(row).read_bytes(), b"media bytes")
        self.assertFalse(self.stage(row).exists())
        self.assertEqual(self.cat.media(row["id"])["state"], "COMMITTED")
        self.assertEqual(self.cat.capacity()["reserved_bytes"], 0)

    def test_unsealed_never_auto_commits_even_if_all_registered_valid(self):
        op, row = self.media()
        self.stage_data(row, b"media bytes")
        self.reopen()
        result = self.run_scan()
        self.assertEqual(result["counts"]["UNSEALED"], 1)
        self.assertTrue(self.path(row).exists())
        self.assertEqual(self.cat.operation(op["id"])["state"], "ADMITTED")
        self.assertEqual(self.cat.availability(row["id"])["status"], "VERIFIED")
        self.assertGreater(self.cat.capacity()["reserved_bytes"], 0)

    def test_partial_stage_preserved_and_no_ack(self):
        op, row = self.media()
        self.stage_data(row, b"partial")
        self.cat.seal_set(op["id"], [row["id"]])
        self.reopen()
        result = self.run_scan()
        self.assertEqual(result["counts"]["CORRUPT"], 1)
        self.assertEqual(result["counts"]["INCOMPLETE_SET"], 1)
        self.assertEqual(self.stage(row).read_bytes(), b"partial")
        self.assertFalse(self.path(row).exists())
        self.assertEqual(self.cat.operation(op["id"])["state"], "SEALED")
        self.assertEqual(self.cat.availability(row["id"])["status"], "CORRUPT")
        self.assertGreater(self.cat.capacity()["reserved_bytes"], 0)

    def test_multi_member_incomplete_keeps_verified_original(self):
        op = self.cat.admit("multi", "bench", {}, 100)
        _, a = self.media(op=op)
        _, b = self.media(op=op)
        self.pub.publish(a["id"], io.BytesIO(b"media bytes"))
        self.cat.seal_set(op["id"], [a["id"], b["id"]])
        self.reopen()
        self.run_scan()
        self.assertEqual(self.cat.operation(op["id"])["state"], "SEALED")
        self.assertEqual(self.cat.availability(a["id"])["status"], "VERIFIED")
        self.assertEqual(self.cat.availability(b["id"])["status"], "MISSING")
        self.assertTrue(self.path(a).exists())

    def test_corrupt_final_never_replaced_by_good_stage(self):
        op, row = self.media()
        self.path(row).parent.mkdir()
        self.path(row).write_bytes(b"bad")
        self.stage_data(row, b"media bytes")
        self.reopen()
        self.run_scan()
        self.assertEqual(self.path(row).read_bytes(), b"bad")
        self.assertEqual(self.stage(row).read_bytes(), b"media bytes")
        self.assertEqual(self.cat.availability(row["id"])["status"], "CORRUPT")

    def test_redundant_stage_removed_only_if_same_inode(self):
        op, row = self.media()
        self.pub.publish(row["id"], io.BytesIO(b"media bytes"))
        os.link(self.path(row), self.stage(row))
        self.reopen()
        result = self.run_scan()
        self.assertEqual(result["counts"]["REDUNDANT_STAGE_REMOVED"], 1)
        self.assertFalse(self.stage(row).exists())
        self.assertEqual(self.path(row).read_bytes(), b"media bytes")
        self.stage_data(row, b"independent copy")
        self.reopen()
        self.run_scan()
        self.assertEqual(self.stage(row).read_bytes(), b"independent copy")

    def test_committed_missing_final_restored_from_stage(self):
        op, row = self.media()
        receipt = self.commit(op, row)
        os.link(self.path(row), self.stage(row))
        self.path(row).unlink()
        self.reopen()
        result = self.run_scan()
        self.assertEqual(result["counts"]["RESTORED"], 1)
        self.assertEqual(self.pub.commit_set(op["id"], [row["id"]]), receipt)
        self.assertEqual(self.cat.capacity()["reserved_bytes"], 0)

    def test_orphan_staging_detected_automatically_final_only_in_audit(self):
        staging = self.root / "staging"
        archive = self.root / "archive"
        staging.mkdir()
        archive.mkdir()
        stage = staging / "unknown.part"
        final = archive / "unknown.jpg"
        stage.write_bytes(b"stage")
        final.write_bytes(b"final")
        self.reopen()
        result = self.run_scan()
        self.assertEqual(result["counts"]["ORPHAN"], 1)
        self.assertEqual(result["samples"][0]["reference"], "staging/unknown.part")
        result = self.run_scan(full_audit=True)
        self.assertEqual(result["counts"]["ORPHAN"], 2)
        self.assertEqual(stage.read_bytes(), b"stage")
        self.assertEqual(final.read_bytes(), b"final")

    def test_orphan_report_persists_without_clean_startup_rescan(self):
        staging = self.root / "staging"
        staging.mkdir()
        for index in range(20):
            (staging / f"orphan-{index}.part").write_bytes(b"untouched")
        self.reopen()
        result = self.run_scan()
        self.assertEqual(result["counts"]["ORPHAN"], 20)
        self.assertEqual(len(result["samples"]), 16)
        report = self.cat.recovery_report("STARTUP")
        self.assertTrue(report["complete"])
        self.assertEqual(report["counts"]["ORPHAN"], 20)
        self.assertTrue(self.cat.clean_shutdown())
        self.reopen()
        self.assertEqual(self.run_scan()["mode"], "SKIPPED_CLEAN")
        self.assertEqual(self.cat.recovery_report("STARTUP"), report)
        self.assertEqual(len(list(staging.iterdir())), 20)

    def test_bounded_incremental_reads_and_entries(self):
        data = b"v" * (3 * CHUNK_BYTES + 123)
        op, row = self.media(data)
        self.commit(op, row, data)
        result = self.run_scan(full_audit=True, max_records=1, max_bytes=CHUNK_BYTES)
        self.assertEqual(result["counts"]["VERIFIED"], 1)
        self.assertEqual(self.cat.availability(row["id"])["status"], "VERIFIED")

    def test_scan_cancel_leaves_recovery_required(self):
        op, row = self.media()
        self.reopen()
        scan = Recovery(self.cat, max_records=1)
        self.assertFalse(scan.step()["done"])
        with self.assertRaises(Conflict):
            Recovery(self.cat)
        with self.assertRaises(Conflict):
            self.cat.clean_shutdown()
        scan.close()
        self.assertTrue(self.cat.needs_startup_recovery)

    def test_symlink_stage_directory_rejected_not_followed(self):
        target = self.root / "unmanaged"
        target.mkdir()
        (target / "unrelated").write_bytes(b"untouched")
        (self.root / "staging").symlink_to(target, target_is_directory=True)
        self.reopen()
        result = self.run_scan()
        self.assertFalse(result["complete"])
        self.assertTrue(self.cat.needs_startup_recovery)
        self.assertEqual(result["counts"]["SCAN_ERROR"], 1)
        self.assertEqual((target / "unrelated").read_bytes(), b"untouched")

    def test_io_error_is_not_corruption(self):
        op, row = self.media()
        self.commit(op, row)
        with patch("storage.publication.os.fsync", side_effect=OSError(errno.EIO, "io")):
            result = self.run_scan(full_audit=True)
        self.assertEqual(result["counts"]["IO_ERROR"], 1)
        self.assertEqual(self.cat.availability(row["id"])["status"], "IO_ERROR")
        self.assertTrue(self.path(row).exists())

    def test_unsettled_commit_after_root_sync_failure_reconciled(self):
        op, row = self.media()
        self.pub.publish(row["id"], io.BytesIO(b"media bytes"))
        real_fsync = os.fsync
        def fsync(fd):
            if self.cat.operation(op["id"])["state"] == "COMMITTED":
                raise OSError(errno.EIO, "root sync failed")
            real_fsync(fd)
        with patch("storage.publication.os.fsync", side_effect=fsync):
            with self.assertRaises(OSError):
                self.pub.commit_set(op["id"], [row["id"]])
        self.assertEqual(self.cat.diagnostics()["unsettled_commits"], 1)
        self.reopen()
        self.run_scan()
        self.assertEqual(self.cat.diagnostics()["unsettled_commits"], 0)
        self.assertTrue(self.cat.clean_shutdown())

    def test_failed_stage_sync_before_ack_retains_stage(self):
        op, row = self.media()
        self.stage_data(row, b"media bytes")
        self.cat.seal_set(op["id"], [row["id"]])
        self.reopen()
        with patch("storage.publication.os.link", side_effect=OSError(errno.ENOSPC, "full")):
            result = self.run_scan()
        self.assertEqual(result["counts"]["IO_ERROR"], 1)
        self.assertTrue(self.stage(row).exists())
        self.assertFalse(self.path(row).exists())
        self.assertEqual(self.cat.operation(op["id"])["state"], "SEALED")

    def test_full_audit_does_not_repair_or_finalize(self):
        op, row = self.media()
        self.stage_data(row, b"media bytes")
        self.cat.seal_set(op["id"], [row["id"]])
        self.run_scan(full_audit=True)
        self.assertTrue(self.stage(row).exists())
        self.assertFalse(self.path(row).exists())
        self.assertEqual(self.cat.operation(op["id"])["state"], "SEALED")

    def test_changed_during_incremental_verification_rejected(self):
        data = b"x" * (2 * CHUNK_BYTES)
        op, row = self.media(data)
        self.commit(op, row, data)
        with Recovery(self.cat, full_audit=True, max_bytes=CHUNK_BYTES) as scan:
            result = scan.step()
            self.assertEqual(result["read_bytes"], CHUNK_BYTES)
            self.path(row).write_bytes(b"y" * len(data))
            while not result["done"]:
                result = scan.step()
        self.assertEqual(self.cat.availability(row["id"])["status"], "CORRUPT")


class MigrationTests(unittest.TestCase):
    def test_v2_explicit_migration_preserves_receipt_without_claiming_availability(self):
        with tempfile.TemporaryDirectory() as root:
            db_path = Path(root) / "catalogue.sqlite3"
            op, media = str(uuid4()), str(uuid4())
            with closing(sqlite3.connect(db_path)) as db, db:
                for statement in _SCHEMA_V2:
                    db.execute(statement)
                db.execute(f"PRAGMA application_id={APPLICATION_ID}")
                db.execute("PRAGMA user_version=2")
                db.execute("INSERT INTO operations VALUES (?,?,?,?,?,?,?)",
                           (op, "request-a", "bench", "{}", 100, "COMMITTED", 1))
                db.execute("INSERT INTO media VALUES (?,?,?,?,?,?,?,?)",
                           (media, op, None, "WORKING", f"working/{media}.dng", 1,
                            hashlib.sha256(b"a").hexdigest(), "COMMITTED"))
                db.execute("INSERT INTO metadata VALUES (?,?,?,?)", (media, 1, "{}", 1))
                db.execute("INSERT INTO publication_sets VALUES (?,?,?,?)",
                           (op, json.dumps({media: 1}), 2, 3))
            with self.assertRaises(InvalidCatalogue):
                Catalogue(root)
            with Catalogue(root, reserve_bytes=0, migrate_v2=True) as cat:
                self.assertEqual(cat.diagnostics()["schema_version"], 3)
                self.assertEqual(cat.previous_shutdown, "UNKNOWN")
                self.assertEqual(cat.availability(media)["status"], "UNVERIFIED")
                self.assertEqual(cat.set_record(op)["committed_ns"], 3)
                self.assertEqual(cat.operation(op)["state"], "COMMITTED")
            with Catalogue(root, reserve_bytes=0) as cat:
                self.assertEqual(cat.set_record(op)["committed_ns"], 3)


class CrashBoundaryTests(unittest.TestCase):
    def test_abrupt_exit_at_acquisition_and_publication_boundaries(self):
        program = r"""
import hashlib, io, json, os, sys
from unittest.mock import patch
from storage.catalogue import Catalogue
from storage.publication import Publication

root, boundary, mode = sys.argv[1:]
diagnostic = mode == "TEST"
data = b"crash test bytes"
cat = Catalogue(root, reserve_bytes=0, diagnostic_layout=diagnostic)
pub = Publication(cat)
op = cat.admit("crash-request", "bench", {}, 100)
def stop(*args, **kwargs):
    os._exit(23)

if boundary == "admitted":
    print(json.dumps({"op": op["id"], "media": None}), flush=True)
    stop()
frame_id = cat.register_frame(op["id"], "CAM01", {
    "material_purpose": "TEST", "mission_id": None,
    "acquired_host_realtime_ns": 1798415999000000000,
}) if diagnostic else None
row = cat.register_media(op["id"], kind="WORKING", extension="dng", frame_id=frame_id,
                         expected_bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
cat.append_metadata(row["id"], {}, expected_revision=0)
print(json.dumps({"op": op["id"], "media": row["id"]}), flush=True)
if boundary == "registered":
    stop()
if boundary == "unsealed":
    pub.publish(row["id"], io.BytesIO(data))
    stop()

cat.seal_set(op["id"], [row["id"]])
if boundary == "partial":
    def short_write(source, row, destination=None):
        destination.write(data[:3])
        destination.flush()
        stop()
    with patch("storage.publication._consume", side_effect=short_write):
        pub.publish(row["id"], io.BytesIO(data))
if boundary == "staged":
    with patch("storage.publication.os.link", side_effect=stop):
        pub.publish(row["id"], io.BytesIO(data))
if boundary == "linked":
    original = os.link
    def link(*args, **kwargs):
        original(*args, **kwargs)
        stop()
    with patch("storage.publication.os.link", side_effect=link):
        pub.publish(row["id"], io.BytesIO(data))
if boundary == "directory_synced":
    with patch("storage.publication.os.unlink", side_effect=stop):
        pub.publish(row["id"], io.BytesIO(data))
pub.publish(row["id"], io.BytesIO(data))
if boundary == "published":
    stop()
if boundary == "before_sql_commit":
    with patch.object(cat, "_commit_verified_set", side_effect=stop):
        pub.commit_set(op["id"], [row["id"]])
if boundary == "after_sql_commit":
    original = cat._commit_verified_set
    def commit(*args, **kwargs):
        original(*args, **kwargs)
        stop()
    with patch.object(cat, "_commit_verified_set", side_effect=commit):
        pub.commit_set(op["id"], [row["id"]])
if boundary == "root_synced":
    with patch.object(cat, "_confirm_root_sync", side_effect=stop):
        pub.commit_set(op["id"], [row["id"]])
if boundary == "receipt_persisted":
    original = cat._confirm_root_sync
    def confirm(*args, **kwargs):
        original(*args, **kwargs)
        stop()
    with patch.object(cat, "_confirm_root_sync", side_effect=confirm):
        pub.commit_set(op["id"], [row["id"]])
raise AssertionError(boundary)
"""
        boundaries = ("admitted", "registered", "unsealed", "partial", "staged", "linked",
                      "directory_synced", "published", "before_sql_commit", "after_sql_commit",
                      "root_synced", "receipt_persisted")
        for mode, boundary in ((mode, boundary) for mode in ("LEGACY", "TEST") for boundary in boundaries):
            with self.subTest(mode=mode, boundary=boundary), tempfile.TemporaryDirectory() as root:
                result = subprocess.run(
                    [sys.executable, "-B", "-c", program, root, boundary, mode],
                    cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode, 23, result.stderr)
                ids = json.loads(result.stdout)
                with Catalogue(root, reserve_bytes=0, diagnostic_layout=mode == "TEST") as cat:
                    self.assertEqual(cat.previous_shutdown, "ACTIVE")
                    with Recovery(cat) as scan:
                        for _ in range(100):
                            outcome = scan.step()
                            if outcome["done"]:
                                break
                        self.assertTrue(outcome["done"])
                    op = cat.operation(ids["op"])
                    retry = cat.admit("crash-request", "bench", {}, 100)
                    self.assertFalse(retry["created"])
                    self.assertEqual(retry["id"], op["id"])
                    if boundary in ("admitted", "registered", "unsealed", "partial"):
                        self.assertNotEqual(op["state"], "COMMITTED")
                        self.assertEqual(cat.capacity()["reserved_bytes"], 100)
                        if boundary == "partial":
                            stage = Path(root) / "staging" / (ids["media"] + ".part")
                            self.assertEqual(stage.read_bytes(), b"cra")
                        elif boundary == "unsealed":
                            row = cat.media(ids["media"])
                            self.assertEqual((Path(root) / row["relative_path"]).read_bytes(),
                                             b"crash test bytes")
                    else:
                        self.assertEqual(op["state"], "COMMITTED")
                        self.assertEqual(cat.capacity()["reserved_bytes"], 0)
                        self.assertEqual(cat.diagnostics()["unsettled_commits"], 0)
                        row = cat.media(ids["media"])
                        self.assertEqual((Path(root) / row["relative_path"]).read_bytes(),
                                         b"crash test bytes")
                        self.assertEqual(Publication(cat).commit_set(op["id"], [row["id"]])["members"],
                                         {row["id"]: 1})


class DiagnosticLayoutTests(unittest.TestCase):
    """Isolated bytes/metadata fixtures; no camera or operational commands."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.reopen()
        self.scan()
        self.context = {
            "material_purpose": "TEST", "mission_id": None,
            "acquired_host_realtime_ns": int(datetime(2026, 12, 27, 23, 59, 59,
                                                       tzinfo=timezone.utc).timestamp()) * 1_000_000_000,
        }

    def reopen(self):
        if hasattr(self, "cat"):
            self.cat.close()
        self.cat = Catalogue(self.root, reserve_bytes=0, diagnostic_layout=True)
        self.addCleanup(self.cat.close)
        self.pub = Publication(self.cat)

    def scan(self, **kwargs):
        with Recovery(self.cat, max_records=2, **kwargs) as recovery:
            for _ in range(1000):
                result = recovery.step()
                self.assertLessEqual(result["records"], 2)
                self.assertLessEqual(result["read_bytes"], recovery.max_bytes)
                if result["done"]:
                    return result
            self.fail("diagnostic recovery exceeded test bound")

    def pair(self, camera="CAM01", context=None):
        context = self.context if context is None else context
        op = self.cat.admit(str(uuid4()), "diagnostic", {"material_purpose": "TEST"}, 1000)
        frame_id = self.cat.register_frame(op["id"], camera, context)
        pairs = []
        for extension, content in (("dng", b"raw fixture"), ("json", json.dumps(context).encode())):
            row = self.cat.register_media(op["id"], kind="WORKING", extension=extension,
                                          expected_bytes=len(content), sha256=hashlib.sha256(content).hexdigest(),
                                          frame_id=frame_id)
            self.cat.append_metadata(row["id"], context, expected_revision=0)
            pairs.append((row, content))
        return op, pairs

    def commit(self, op, pairs):
        ids = [row["id"] for row, _ in pairs]
        self.cat.seal_set(op["id"], ids)
        for row, content in pairs:
            self.pub.publish(row["id"], io.BytesIO(content))
        return self.pub.commit_set(op["id"], ids)

    def test_roundtrip_actual_capture_day_camera_and_exact_receipt(self):
        for camera, timestamp, day in (("CAM01", self.context["acquired_host_realtime_ns"], "2026-12-27"),
                                       ("CAM02", self.context["acquired_host_realtime_ns"] + 2_000_000_000,
                                        "2026-12-28")):
            context = {**self.context, "acquired_host_realtime_ns": timestamp}
            op, pairs = self.pair(camera, context)
            receipt = self.commit(op, pairs)
            self.reopen()
            self.scan()
            # Registration and commit may be retried on a later day; no second
            # file or path derived from the current host clock is admitted.
            with patch("storage.catalogue.time.time_ns", return_value=timestamp + 172_800_000_000_000):
                for row, content in pairs:
                    suffix = row["relative_path"].rsplit(".", 1)[-1]
                    self.assertEqual(row["relative_path"],
                                     f"TEST/{day}/{camera}/{row['frame_id']}_{row['id']}.{suffix}")
                    replay = self.cat.register_media(op["id"], kind="WORKING", extension=suffix,
                                                    expected_bytes=len(content), sha256=row["expected_sha256"],
                                                    frame_id=row["frame_id"], media_id=row["id"])
                    self.assertEqual(replay["relative_path"], row["relative_path"])
                    self.pub.publish(row["id"], io.BytesIO(content))
                    with MediaReader(self.root).open_media(row["id"]) as opened:
                        self.assertEqual(opened.read_at(0), content)
                        self.assertEqual(opened.record.capture_context, context)
                        self.assertFalse(hasattr(opened.record, "relative_path"))
                self.assertEqual(self.pub.commit_set(op["id"], [row["id"] for row, _ in pairs]), receipt)
            self.assertEqual(len(list((self.root / "TEST" / day / camera).iterdir())), 2)
        self.assertFalse((self.root / "working").exists())
        self.assertFalse((self.root / "archive").exists())

    def test_layout_version_fences_without_legacy_migration(self):
        self.assertEqual(self.cat.schema_version, DIAGNOSTIC_SCHEMA_VERSION)
        self.cat.close()
        with self.assertRaises(InvalidCatalogue):
            Catalogue(self.root, reserve_bytes=0)
        self.reopen()
        with tempfile.TemporaryDirectory() as old:
            with Catalogue(old, reserve_bytes=0) as cat:
                self.assertEqual(cat.schema_version, 3)
                op = cat.admit("old", "bench", {}, 100)
                with self.assertRaises(ValueError):
                    cat.register_frame(op["id"], "CAM01", self.context)
            with self.assertRaises(InvalidCatalogue):
                Catalogue(old, diagnostic_layout=True)
            with Catalogue(old, reserve_bytes=0) as cat:
                self.assertEqual(cat.schema_version, 3)
                self.assertEqual(cat.operation(op["id"])["state"], "ADMITTED")

    def test_populated_root_without_catalogue_is_not_initialized(self):
        with tempfile.TemporaryDirectory() as root:
            unindexed = Path(root) / "TEST"
            unindexed.mkdir()
            material = unindexed / "previous.dng"
            material.write_bytes(b"existing original")
            with self.assertRaises(InvalidCatalogue):
                Catalogue(root, diagnostic_layout=True)
            self.assertEqual(material.read_bytes(), b"existing original")

    def test_invalid_identity_date_and_archive_denied(self):
        op = self.cat.admit("invalid", "diagnostic", {}, 1000)
        for camera, context in (
                ("CAM00", self.context), ("../../outside", self.context), ("cam01", self.context),
                ("CAM01", {**self.context, "mission_id": "mission"}),
                ("CAM01", {**self.context, "acquired_host_realtime_ns": None}),
                ("CAM01", {**self.context, "acquired_host_realtime_ns": 0}),
                ("CAM01", {**self.context, "acquired_host_realtime_ns": True})):
            with self.subTest(camera=camera, context=context), self.assertRaises(ValueError):
                self.cat.register_frame(op["id"], camera, context)
        frame = self.cat.register_frame(op["id"], "CAM01", self.context)
        with self.assertRaises(ValueError):
            self.cat.register_media(op["id"], kind="ARCHIVE", extension="jpg", expected_bytes=10,
                                    sha256="a" * 64, frame_id=frame)
        cache = self.cat.register_media(op["id"], kind="CACHE", extension="jpg", expected_bytes=10,
                                        sha256="a" * 64, frame_id=frame)
        self.assertTrue(cache["relative_path"].startswith("TEST/2026-12-27/CAM01/"))
        self.assertFalse((self.root / "TEST").exists())

    def test_wrong_registered_date_is_not_treated_as_an_alternative_path(self):
        op, pairs = self.pair()
        self.commit(op, pairs)
        row, data = pairs[0]
        old = self.root / row["relative_path"]
        forged = row["relative_path"].replace("2026-12-27", "2026-12-28")
        (self.root / forged).parent.mkdir(parents=True)
        # Even a byte-identical file at another valid-looking day is not this
        # frame's registered path.
        (self.root / forged).write_bytes(data)
        with self.cat._transaction():
            self.cat._db.execute("UPDATE media SET relative_path=? WHERE id=?", (forged, row["id"]))
        with self.assertRaises(IntegrityError):
            self.pub.commit_set(op["id"], [item["id"] for item, _ in pairs])
        with self.assertRaises(MediaReadError) as caught:
            MediaReader(self.root).get_media(row["id"])
        self.assertEqual(caught.exception.code, "CATALOGUE_INVALID")
        self.assertEqual(old.read_bytes(), data)

    def test_symlink_ancestor_refuses_publication_and_read(self):
        op, pairs = self.pair()
        outside = self.root / "outside"
        outside.mkdir()
        (self.root / "TEST").mkdir()
        date_dir = self.root / "TEST" / "2026-12-27"
        date_dir.symlink_to(outside, target_is_directory=True)
        with self.assertRaises(OSError):
            self.commit(op, pairs)
        self.assertEqual(list(outside.iterdir()), [])
        self.assertIsNone(self.cat.settled_receipt(op["id"]))
        date_dir.unlink()
        self.commit(op, pairs)
        reader = MediaReader(self.root)
        with reader.open_media(pairs[0][0]["id"]) as opened:
            date_dir.rename(outside / "relocated")
            date_dir.symlink_to(outside / "relocated", target_is_directory=True)
            with self.assertRaises(MediaReadError) as caught:
                opened.read_at(0)
            self.assertEqual(caught.exception.code, "MEDIA_CHANGED")
        with self.assertRaises(MediaReadError):
            with reader.open_media(pairs[0][0]["id"]):
                self.fail("ancestor symlink followed")

    def test_staged_pair_recovery_and_only_explicit_full_audit_scans_test(self):
        op, pairs = self.pair()
        stage = self.root / "staging"
        stage.mkdir()
        for row, data in pairs:
            (stage / (row["id"] + ".part")).write_bytes(data)
        self.cat.seal_set(op["id"], [row["id"] for row, _ in pairs])
        self.reopen()
        result = self.scan()
        self.assertEqual(result["counts"]["RESTORED"], 2)
        self.assertEqual(result["counts"]["RECONCILED_SET"], 1)
        receipt = self.cat.settled_receipt(op["id"])
        self.assertIsNotNone(receipt)
        orphan = self.root / "TEST" / "2026-12-27" / "CAM01" / "unregistered.dng"
        orphan.write_bytes(b"retain orphan")
        bad = self.root / "TEST" / "not-a-day"
        bad.mkdir()
        (bad / "unscanned").write_bytes(b"leave alone")
        self.assertTrue(self.cat.clean_shutdown())
        self.reopen()
        with patch("storage.recovery.os.scandir", side_effect=AssertionError("unexpected clean boot scan")):
            self.assertEqual(self.scan()["mode"], "SKIPPED_CLEAN")
        result = self.scan(full_audit=True)
        self.assertEqual(result["counts"]["VERIFIED"], 2)
        self.assertEqual(result["counts"]["ORPHAN"], 2)
        self.assertEqual(orphan.read_bytes(), b"retain orphan")
        self.assertEqual(self.cat.settled_receipt(op["id"]), receipt)


if __name__ == "__main__":
    unittest.main()
