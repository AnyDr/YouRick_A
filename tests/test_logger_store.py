"""S01.C.1 isolated SQLite unit tests, no YCL or hardware."""
from dataclasses import replace
from pathlib import Path
import tempfile
import sqlite3
import time
import unittest
from uuid import uuid4

from logger.store import (Event, EventStore, Capacity, Conflict, StoreError,
                          MAX_PAGE_RECORDS, MAX_EVENT_BYTES, PAGE_BYTES)


def event(**changes):
    values = dict(event_id=str(uuid4()), namespace="TEST", source="SCH",
                  producer_instance=str(uuid4()), boot_id=str(uuid4()),
                  observed_monotonic_ns=time.monotonic_ns(), severity="NOTICE",
                  phase="ADMITTED", code="COMMAND_ADMITTED", role="INSPECTOR")
    values.update(changes)
    return Event(**values)


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="yorik-logger-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def store(self, create=True, normal=4, critical=2):
        return EventStore(self.root, normal_limit=normal, critical_limit=critical, create=create)

    def test_receipt_reopen_and_lost_ack_dedup(self):
        e = event(request_id="generation:123:nonce", operation_id=str(uuid4()))
        with self.store() as s:
            r, created = s.append(e)
            self.assertTrue(created)
            self.assertEqual(s.lookup(e.event_id).receipt, r)
        with self.store(False) as s:
            second, created = s.append(e)
            self.assertFalse(created)
            self.assertEqual(second, r)
            self.assertEqual(s.lookup(e.event_id).event, e)
            self.assertEqual(s.status()["normal_count"], 1)

    def test_additive_sources_keep_old_receipts_and_reopen(self):
        old = event()
        motion = event(source="MOTION", code="MOTION_CONTROL_FAULT",
                       severity="CRITICAL", phase="RAISED", condition_id="FEEDBACK")
        web = event(source="WEB", code="CONTROL_LINK_END",
                    severity="WARNING", reason_code="PEER_TIMEOUT")
        with self.store() as s:
            prior, _ = s.append(old)
        with self.store(False) as s:
            motion_receipt, _ = s.append(motion)
            web_receipt, _ = s.append(web)
        with self.store(False) as s:
            for e, receipt in ((old, prior), (motion, motion_receipt), (web, web_receipt)):
                self.assertEqual(s.lookup(e.event_id).event, e)
                self.assertEqual(s.append(e), (receipt, False))
            self.assertEqual(s.status()["normal_count"], 2)
            self.assertEqual(s.status()["critical_count"], 1)

    def test_conflict_does_not_replace(self):
        e = event()
        with self.store() as s:
            r, _ = s.append(e)
            with self.assertRaises(Conflict):
                s.append(replace(e, code="COMMAND_REJECTED"))
            self.assertEqual(s.lookup(e.event_id).receipt, r)
            self.assertEqual(s.lookup(e.event_id).event, e)
            self.assertEqual(s.status()["rejected_conflict"], 1)

    def test_separate_class_quota_and_duplicate_when_full(self):
        normal = event()
        critical = event(severity="CRITICAL", phase="RAISED", condition_id="FAULT_1")
        with self.store(normal=1, critical=1) as s:
            r, _ = s.append(normal)
            with self.assertRaises(Capacity):
                s.append(event())
            cr, _ = s.append(critical)
            with self.assertRaises(Capacity):
                s.append(event(severity="CRITICAL"))
            self.assertEqual(s.append(normal), (r, False))
            self.assertEqual(s.append(critical), (cr, False))
            self.assertEqual(s.status()["rejected_capacity"], 2)
            self.assertEqual(s.status()["normal_count"], 1)
            self.assertEqual(s.status()["critical_count"], 1)
        with self.store(False, normal=1, critical=1) as s:
            self.assertEqual(s.status()["normal_count"], 1)
            self.assertEqual(s.status()["critical_count"], 1)

    def test_page_exclusive_cursor_stable_after_append(self):
        with self.store(normal=8) as s:
            for _ in range(5):
                s.append(event())
            first, before = s.page(2)
            self.assertEqual([x.receipt.sequence for x in first], [5, 4])
            self.assertEqual(before, 4)
            s.append(event())
            second, before = s.page(2, before)
            self.assertEqual([x.receipt.sequence for x in second], [3, 2])
            third, before = s.page(2, before)
            self.assertEqual([x.receipt.sequence for x in third], [1])
            self.assertIsNone(before)
            self.assertIsNone(s.lookup(str(uuid4())))
            for limit in (0, MAX_PAGE_RECORDS + 1, True):
                with self.assertRaises(ValueError):
                    s.page(limit)

    def test_invalid_namespace_source_phase_role_times_ids_tokens(self):
        for changes in (
            {"namespace": "UNKNOWN"}, {"source": "UNKNOWN"}, {"severity": "SUCCESS"},
            {"phase": "RAISED"}, {"phase": "UNKNOWN"}, {"role": "ADMIN"},
            {"observed_monotonic_ns": 0}, {"observed_utc_ns": -1},
            {"event_id": "not-uuid"}, {"producer_instance": "invalid"},
            {"code": "arbitrary message / path"}, {"request_id": "a" * 129},
            {"operation_id": ""}, {"condition_id": "/etc/secret"},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                event(**changes)
        self.assertIsNone(event().observed_utc_ns)
        maximal = event(code="A" * 64, reason_code="B" * 64,
                        request_id="x" * 128, operation_id="y" * 128,
                        condition_id="z" * 128, observed_utc_ns=(1 << 63)-1)
        self.assertLessEqual(len(maximal.body()), MAX_EVENT_BYTES)

    def test_single_writer_and_no_implicit_creation_or_migration(self):
        with self.assertRaises(FileNotFoundError):
            self.store(False)
        with self.store() as s:
            with self.assertRaises(StoreError):
                self.store(False)
            s.append(event())
        with self.assertRaises(StoreError):
            self.store(True)
        with self.assertRaises(StoreError):
            self.store(False, normal=5)
        with self.store(False) as s:
            self.assertEqual(s.status()["normal_count"], 1)

    def test_symlink_db_rejected(self):
        other = self.root / "other"
        other.write_bytes(b"untouched")
        (self.root / "events.sqlite3").symlink_to(other)
        with self.assertRaises(StoreError):
            self.store(False)
        self.assertEqual(other.read_bytes(), b"untouched")

    def test_failed_commit_no_receipt_and_reopen(self):
        good, bad = event(), event()
        with self.store() as s:
            good_receipt, _ = s.append(good)
            def reject_commit(action, arg1, *_):
                if action == sqlite3.SQLITE_TRANSACTION and arg1 == "COMMIT":
                    return sqlite3.SQLITE_DENY
                return sqlite3.SQLITE_OK
            s._db.set_authorizer(reject_commit)  # fault fixture; no production API
            with self.assertRaises(sqlite3.Error):
                s.append(bad)
            self.assertFalse(s.status()["available"])
            self.assertEqual(s.status()["uncertain_writes"], 1)
            with self.assertRaises(StoreError):
                s.lookup(bad.event_id)
            with self.assertRaises(StoreError):
                s.append(event())
            s._db.set_authorizer(None)
        with self.store(False) as s:
            self.assertEqual(s.lookup(good.event_id).receipt, good_receipt)
            self.assertIsNone(s.lookup(bad.event_id))
            self.assertTrue(s.append(bad)[1])

    def test_sqlite_full_no_false_receipt(self):
        # Force SQLITE_FULL on a disposable DB, without consuming real disk.
        good = []
        failed = None
        with self.store(normal=128) as s:
            pages = s._db.execute("PRAGMA page_count").fetchone()[0]
            s._db.execute(f"PRAGMA max_page_count={pages}")
            for _ in range(128):
                e = event(request_id="r"*128, operation_id="o"*128,
                          condition_id="c"*128, reason_code="R"*64)
                try:
                    receipt, _ = s.append(e)
                    good.append((e, receipt))
                except sqlite3.Error as exc:
                    self.assertEqual(exc.sqlite_errorcode, sqlite3.SQLITE_FULL)
                    failed = e
                    break
            self.assertIsNotNone(failed)
            self.assertFalse(s.status()["available"])
        with self.store(False, normal=128) as s:
            for e, r in good:
                self.assertEqual(s.lookup(e.event_id).receipt, r)
            self.assertIsNone(s.lookup(failed.event_id))

    def test_configured_main_db_cap_and_maximal_events(self):
        with self.store(normal=64, critical=8) as s:
            for i in range(72):
                e = event(severity="NOTICE" if i < 64 else "CRITICAL",
                          code="A"*64, reason_code="B"*64, request_id="x"*128,
                          operation_id="y"*128, condition_id="z"*128)
                self.assertTrue(s.append(e)[1])
            self.assertEqual(s.status()["normal_count"], 64)
            self.assertEqual(s.status()["critical_count"], 8)
            self.assertEqual(s._db.execute("PRAGMA max_page_count").fetchone()[0] * PAGE_BYTES,
                             s.status()["max_db_bytes"])
            self.assertLessEqual((self.root / "events.sqlite3").stat().st_size,
                                 s.status()["max_db_bytes"])

    def test_corrupted_payload_is_not_read_as_valid_event(self):
        e = event()
        with self.store() as s:
            s.append(e)
            s._db.execute("UPDATE events SET body=? WHERE event_id=?", (b"{}", e.event_id))
            with self.assertRaises(StoreError):
                s.lookup(e.event_id)
            with self.assertRaises(StoreError):
                s.page(1)


if __name__ == "__main__":
    unittest.main()
