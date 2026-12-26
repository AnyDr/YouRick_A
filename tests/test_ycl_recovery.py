"""Explicit stale endpoint recovery: mocked policy and native Linux cases."""

import errno
import io
import os
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch

from libraries.ycl.transport import (LocalRouter, SharedAccess, TransportError, _acquire_endpoint_lock,
                                     _confirm_inactive, _kernel_endpoint_present,
                                     reconcile_stale_endpoint)

HEADER = b"Num       RefCount Protocol Flags    Type St Inode Path\n"
ROW = b"00000000: 00000002 00000000 00010000 0001 01 12345 "


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "worker.sock"
        self.lock = self.path.with_suffix(".sock.lock")

    def create_lock(self):
        os.close(_acquire_endpoint_lock(self.path, create=True))

    def test_absence_without_lock_is_noop(self):
        self.assertEqual(reconcile_stale_endpoint(self.path), "ABSENT")
        self.assertFalse(self.lock.exists())

    def test_absence_with_lock_keeps_lock(self):
        self.create_lock()
        self.assertEqual(reconcile_stale_endpoint(self.path), "ABSENT")
        self.assertTrue(self.lock.exists())

    def test_non_socket_and_symlink_not_removed(self):
        self.path.write_bytes(b"do not delete")
        with self.assertRaises(ValueError):
            reconcile_stale_endpoint(self.path)
        self.assertEqual(self.path.read_bytes(), b"do not delete")
        self.path.unlink()
        self.path.symlink_to(self.lock)
        with self.assertRaises(ValueError):
            reconcile_stale_endpoint(self.path)
        self.assertTrue(self.path.is_symlink())

    def test_lock_fenced_even_when_endpoint_absent(self):
        fd = _acquire_endpoint_lock(self.path, create=True)
        try:
            with self.assertRaisesRegex(TransportError, "ENDPOINT_OWNED"):
                reconcile_stale_endpoint(self.path)
        finally:
            os.close(fd)

    def test_invalid_lock_is_not_removed(self):
        self.lock.write_bytes(b"keep")
        self.lock.chmod(0o644)
        with self.assertRaises(ValueError):
            reconcile_stale_endpoint(self.path)
        self.assertEqual(self.lock.read_bytes(), b"keep")

    def test_missing_lock_never_authorizes_unlink(self):
        with patch("libraries.ycl.transport._socket_identity", return_value=(1, 2, 3)):
            with self.assertRaisesRegex(TransportError, "ENDPOINT_LOCK_MISSING"):
                reconcile_stale_endpoint(self.path)

    def mock_target(self):
        # Actual lock and test file; native socket identity only is simulated.
        self.create_lock()
        self.path.write_bytes(b"fixture")
        return patch("libraries.ycl.transport._path", return_value=self.path)

    def test_removal_holds_same_lock(self):
        with self.mock_target(), patch("libraries.ycl.transport._socket_identity",
                                        return_value=(1, 2, 3)), \
                patch("libraries.ycl.transport._confirm_inactive") as inactive:
            def check(path):
                with self.assertRaisesRegex(TransportError, "ENDPOINT_OWNED"):
                    _acquire_endpoint_lock(path, create=False)
            inactive.side_effect = check
            self.assertEqual(reconcile_stale_endpoint(self.path), "REMOVED_STALE")
            self.assertFalse(self.path.exists())
            self.assertTrue(self.lock.exists())

    def test_shared_non_owner_refused_before_any_path_access(self):
        access = SharedAccess(max(1, os.getuid() + 1), max(1, os.getgid()))
        with patch("libraries.ycl.transport._path") as path:
            with self.assertRaisesRegex(ValueError, "IPC_RECONCILE_OWNER_REQUIRED"):
                reconcile_stale_endpoint(self.path, access=access)
            path.assert_not_called()

    def test_shared_owner_absent_validates_layout(self):
        access = SharedAccess(501, 502)
        with patch("libraries.ycl.transport.os.getuid", return_value=501), \
                patch("libraries.ycl.transport.os.geteuid", return_value=501), \
                patch("libraries.ycl.transport._shared_path", return_value=self.path) as validate:
            self.assertEqual(reconcile_stale_endpoint(self.path, access=access), "ABSENT")
            validate.assert_called_once_with(self.path, access, allow_absent=True)

    def test_shared_socket_permissions_rechecked_before_delete(self):
        access = SharedAccess(max(1, os.getuid()), max(1, os.getgid()))
        with self.mock_target(), patch("libraries.ycl.transport.os.getuid", return_value=access.owner), \
                patch("libraries.ycl.transport.os.geteuid", return_value=access.owner), \
                patch("libraries.ycl.transport._acquire_endpoint_lock",
                      side_effect=lambda *a, **k: os.open(self.lock, os.O_RDONLY)), \
                patch("libraries.ycl.transport._socket_identity", return_value=(1, 2, 3)), \
                patch("libraries.ycl.transport._confirm_inactive"), \
                patch("libraries.ycl.transport._shared_path",
                      side_effect=[self.path, ValueError("IPC_SHARED_PERMISSIONS")]) as validate:
            with self.assertRaisesRegex(ValueError, "IPC_SHARED_PERMISSIONS"):
                reconcile_stale_endpoint(self.path, access=access)
            self.assertEqual(validate.call_count, 2)
        self.assertTrue(self.path.exists())

    def test_replaced_socket_never_removed(self):
        with self.mock_target(), patch("libraries.ycl.transport._socket_identity",
                                        side_effect=[(1, 2, 3), (1, 2, 4)]), \
                patch("libraries.ycl.transport._confirm_inactive"):
            with self.assertRaisesRegex(TransportError, "ENDPOINT_CHANGED"):
                reconcile_stale_endpoint(self.path)
        self.assertEqual(self.path.read_bytes(), b"fixture")

    def test_replaced_lock_never_unlinks_socket(self):
        def replace_lock(_):
            moved = self.lock.with_name("old.lock")
            self.lock.rename(moved)
            self.create_lock()
        with self.mock_target(), patch("libraries.ycl.transport._socket_identity",
                                        return_value=(1, 2, 3)), \
                patch("libraries.ycl.transport._confirm_inactive", side_effect=replace_lock):
            with self.assertRaisesRegex(TransportError, "ENDPOINT_CHANGED"):
                reconcile_stale_endpoint(self.path)
        self.assertTrue(self.path.exists())

    def test_unknown_probe_never_unlinks(self):
        with self.mock_target(), patch("libraries.ycl.transport._socket_identity",
                                        return_value=(1, 2, 3)), \
                patch("libraries.ycl.transport._confirm_inactive",
                      side_effect=TransportError("ENDPOINT_PROBE_FAILED")):
            with self.assertRaisesRegex(TransportError, "ENDPOINT_PROBE_FAILED"):
                reconcile_stale_endpoint(self.path)
        self.assertTrue(self.path.exists())

    def test_kernel_registry(self):
        for address, expected in ((os.fsencode(self.path), True), (b"./worker.sock", True),
                                  (b"/other/worker.sock", False), (b"@worker.sock", False)):
            with self.subTest(address=address), patch("builtins.open",
                        return_value=io.BytesIO(HEADER + ROW + address + b"\n")):
                self.assertEqual(_kernel_endpoint_present(self.path), expected)

    def test_invalid_registry_fails_closed(self):
        for data in (b"bad header\n", HEADER + b"invalid\n"):
            with patch("builtins.open", return_value=io.BytesIO(data)):
                with self.assertRaisesRegex(TransportError, "ENDPOINT_PROBE_FAILED"):
                    _kernel_endpoint_present(self.path)

    def test_probe_only_accepts_refusal_and_absent_registry(self):
        for code, result in ((errno.ECONNREFUSED, None), (0, "ENDPOINT_ACTIVE"),
                             (errno.EAGAIN, "ENDPOINT_PROBE_FAILED"),
                             (errno.ENOENT, "ENDPOINT_PROBE_FAILED"),
                             (errno.EACCES, "ENDPOINT_PROBE_FAILED")):
            with self.subTest(code=code), patch("libraries.ycl.transport._kernel_endpoint_present",
                                              return_value=False), \
                    patch("libraries.ycl.transport.socket.socket") as native:
                native.return_value.__enter__.return_value.connect_ex.return_value = code
                if result:
                    with self.assertRaisesRegex(TransportError, result):
                        _confirm_inactive(self.path)
                else:
                    _confirm_inactive(self.path)

    def test_registration_reappears_after_probe(self):
        with patch("libraries.ycl.transport._kernel_endpoint_present",
                   side_effect=[False, True]), patch("libraries.ycl.transport.socket.socket") as native:
            native.return_value.__enter__.return_value.connect_ex.return_value = errno.ECONNREFUSED
            with self.assertRaisesRegex(TransportError, "ENDPOINT_ACTIVE"):
                _confirm_inactive(self.path)

    def test_os_error_fails_closed(self):
        with patch("libraries.ycl.transport._kernel_endpoint_present", side_effect=OSError("denied")):
            with self.assertRaisesRegex(TransportError, "ENDPOINT_PROBE_FAILED"):
                _confirm_inactive(self.path)


class NativeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "worker.sock"

    def lock(self):
        os.close(_acquire_endpoint_lock(self.path, create=True))

    def test_actual_stale_then_rebind(self):
        self.lock()
        with socket.socket(socket.AF_UNIX) as native:
            native.bind(str(self.path))
        with self.assertRaisesRegex(TransportError, "ENDPOINT_EXISTS"):
            LocalRouter(self.path)
        self.assertEqual(reconcile_stale_endpoint(self.path), "REMOVED_STALE")
        with LocalRouter(self.path):
            self.assertTrue(self.path.is_socket())

    def test_actual_live_router_not_removed(self):
        with LocalRouter(self.path):
            identity = self.path.stat().st_ino
            with self.assertRaisesRegex(TransportError, "ENDPOINT_OWNED"):
                reconcile_stale_endpoint(self.path)
            self.assertEqual(self.path.stat().st_ino, identity)

    def test_actual_native_bound_not_listening_and_listening(self):
        self.lock()
        with socket.socket(socket.AF_UNIX) as native:
            native.bind(str(self.path))
            for listening in (False, True):
                if listening:
                    native.listen(1)
                with self.assertRaisesRegex(TransportError, "ENDPOINT_ACTIVE"):
                    reconcile_stale_endpoint(self.path)
                self.assertTrue(self.path.is_socket())

    def test_actual_stale_without_lock_not_removed(self):
        with socket.socket(socket.AF_UNIX) as native:
            native.bind(str(self.path))
        with self.assertRaisesRegex(TransportError, "ENDPOINT_LOCK_MISSING"):
            reconcile_stale_endpoint(self.path)
        self.assertTrue(self.path.is_socket())


if __name__ == "__main__":
    unittest.main()
