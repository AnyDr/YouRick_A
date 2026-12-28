"""Disposable LIVE-schema tests; no production paths, IPC or service."""
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from logger.store import (EventStore, Capacity, StoreError, LIVE_NORMAL, LIVE_CRITICAL,
                          LIVE_FREE_RESERVE, PAGE_BYTES)
from test_logger_store import event


class LiveStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="yorik-logger-live-schema-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def store(self, create=True):
        return EventStore(self.root, normal_limit=LIVE_NORMAL, critical_limit=LIVE_CRITICAL,
                          namespace="LIVE", create=create)

    def test_namespace_fixed_limits_and_reopen(self):
        e = event(namespace="LIVE")
        ample = SimpleNamespace(f_bavail=LIVE_FREE_RESERVE + 2 * 1024**3, f_frsize=1)
        with self.store() as s:
            self.assertEqual(s.status()["max_db_bytes"], (64 + 8 * 25000) * PAGE_BYTES)
            self.assertLess(2 * s.status()["max_db_bytes"], 2 * 10**9)
            with self.assertRaises(ValueError):
                s.append(event())
            with patch("logger.store.os.statvfs", return_value=ample):
                receipt, created = s.append(e)
            self.assertTrue(created)
        with self.assertRaises(StoreError):
            EventStore(self.root, normal_limit=16, critical_limit=8)
        with self.assertRaises(ValueError):
            EventStore(self.root, normal_limit=16, critical_limit=8, namespace="LIVE")
        with self.store(False) as s:
            self.assertEqual(s.append(e), (receipt, False))
            self.assertEqual(s.page(1)[0][0].event, e)

    def test_filesystem_reserve_refuses_new_ids_not_prior_receipts(self):
        e = event(namespace="LIVE")
        ample = SimpleNamespace(f_bavail=LIVE_FREE_RESERVE + 2 * 1024**3, f_frsize=1)
        low = SimpleNamespace(f_bavail=LIVE_FREE_RESERVE, f_frsize=1)
        with self.store() as s:
            with patch("logger.store.os.statvfs", return_value=ample):
                receipt, _ = s.append(e)
            with patch("logger.store.os.statvfs", return_value=low):
                for severity in ("NOTICE", "CRITICAL"):
                    with self.assertRaises(Capacity):
                        s.append(event(namespace="LIVE", severity=severity))
                self.assertEqual(s.append(e), (receipt, False))
                self.assertTrue(s.available)
                self.assertEqual(s.status()["rejected_capacity"], 2)
                self.assertEqual(s.status()["normal_count"], 1)
                self.assertEqual(s.status()["critical_count"], 0)

    def test_test_ledger_rejects_live_event_without_mutation(self):
        with EventStore(self.root, normal_limit=16, critical_limit=8, create=True) as s:
            with self.assertRaises(ValueError):
                s.append(event(namespace="LIVE"))
            self.assertEqual(s.page(16), ([], None))
        with self.assertRaises(StoreError):
            self.store(False)
