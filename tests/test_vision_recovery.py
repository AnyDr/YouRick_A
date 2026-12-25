"""Exercise D.1.4 fixture verification on the real owner/SQLite without IPC."""

from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Event, Thread
import time
import unittest
from unittest.mock import patch

from accept_vision_recovery import seed, verify_fixture
from storage.catalogue import Catalogue
from vision.provider import CameraBinding
from vision.providers.picamera2 import Picamera2Provider
from vision.worker import CameraWorker

BINDING = CameraBinding("CAM01", "picamera2", "/fake/recovery")


class FixtureTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="yorik-vision-", dir=Path.home())
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    @staticmethod
    def catalogue(root):
        # Only the test fixture has zero disk reserve so small tmpfs works.
        return Catalogue(root, reserve_bytes=0)

    def verify_cycle(self, partial):
        with patch("accept_vision_recovery.Catalogue", self.catalogue):
            operation, row, payload = seed(self.root, partial=partial)
        stop = Event()

        def provider(binding):
            def forbidden():
                raise AssertionError("native camera must not be accessed")
            return Picamera2Provider(binding, backend_loader=forbidden)

        worker = CameraWorker(self.root / "storage", BINDING, stop,
                              provider_factory=provider, catalogue_factory=self.catalogue)
        thread = Thread(target=worker.run)
        thread.start()
        try:
            expected = "ERROR" if partial else "READY"
            deadline = time.monotonic() + 3
            while worker.snapshot().state != expected:
                self.assertLess(time.monotonic(), deadline, worker.snapshot())
                time.sleep(.005)
            if partial:
                self.assertEqual(worker.snapshot().error_code, "STORAGE_RECONCILIATION_REQUIRED")
            else:
                self.assertFalse(worker.snapshot().camera.owns_device)
        finally:
            stop.set()
            thread.join(3)
            self.assertFalse(thread.is_alive())
        result = verify_fixture(self.root, operation, row, payload, partial=partial)
        self.assertEqual(result["storage_marker"], "ACTIVE" if partial else "CLEAN_SHUTDOWN")
        return result

    def test_sealed_fixture_recovered(self):
        self.assertEqual(self.verify_cycle(False)["operation_state"], "COMMITTED")

    def test_partial_fixture_preserved(self):
        self.assertEqual(self.verify_cycle(True)["operation_state"], "SEALED")

    def test_worker_cli_explicit_bench_profile_only(self):
        from types import SimpleNamespace
        from vision.bench_capture import L09
        from vision.capture_profiles import L09B
        from vision.worker import main

        argv = ["vision.worker", "--root", str(self.root), "--device-id", BINDING.device_id]
        with patch("vision.worker.CameraWorker") as worker, \
                patch("vision.worker.serve", return_value=SimpleNamespace(state="STOPPED", clean_shutdown=True)), \
                patch("vision.worker.signal.signal"):
            with patch.object(sys, "argv", argv):
                self.assertEqual(main(), 0)
                self.assertIsNone(worker.call_args.kwargs["capture_profile"])
            with patch.object(sys, "argv", argv + ["--bench-capture"]):
                self.assertEqual(main(), 0)
                self.assertEqual(worker.call_args.kwargs["capture_profile"], L09)
            with patch.object(sys, "argv", argv + ["--bench-capture", "--bench-profile", "L09B_BENCH@1"]):
                self.assertEqual(main(), 0)
                self.assertEqual(worker.call_args.kwargs["capture_profile"], L09B)

    def test_worker_cli_invalid_profile_does_not_initialize_storage(self):
        from vision.worker import main

        argv = ["vision.worker", "--root", str(self.root)]
        for extra in (["--device-id", BINDING.device_id, "--bench-profile", "L09B_BENCH@1"],
                      ["--device-id", BINDING.device_id, "--bench-capture", "--bench-profile", "L09B_BENCH@2"],
                      ["--reconcile-endpoint", "--bench-profile", "L09B_BENCH@1"]):
            with self.subTest(extra=extra), patch.object(sys, "argv", argv + extra):
                with self.assertRaises(SystemExit) as exc:
                    main()
                self.assertEqual(exc.exception.code, 2)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_reconcile_rejects_bench_capture_flag(self):
        from vision.worker import main

        with patch.object(sys, "argv", ["vision.worker", "--root", str(self.root),
                                       "--reconcile-endpoint", "--bench-capture"]):
            with self.assertRaises(SystemExit) as exc:
                main()
            self.assertEqual(exc.exception.code, 2)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_reconcile_cli_absent_does_not_initialize_storage(self):
        run = subprocess.run([sys.executable, "-B", "-m", "vision.worker",
                              "--root", str(self.root), "--reconcile-endpoint"],
                             capture_output=True, text=True, timeout=5)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("VISION_ENDPOINT_ABSENT", run.stdout)
        self.assertEqual(list(self.root.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
