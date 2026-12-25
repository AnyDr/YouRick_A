"""V06.A.2: real durable catalogue and fake native camera mode transitions."""

import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from test_camera_preview import Backend
from storage.catalogue import Catalogue, Conflict, InsufficientSpace
from storage.recovery import Recovery
from vision.capture_authority import Checkpoint
from vision.capture_profiles import L09, L09B
from vision.manager import CameraManager
from vision.provider import CameraBinding, PreviewState, ProviderState, ProviderError
from vision.providers.picamera2 import Picamera2Provider


class CapturePriorityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.cat = Catalogue(self.temp.name, reserve_bytes=0)
        self.addCleanup(self.cat.close)
        with Recovery(self.cat) as recovery:
            while not recovery.done:
                recovery.step()
            self.assertTrue(recovery.complete)
        self.backend = Backend()
        self.p = Picamera2Provider(CameraBinding("CAM01", "picamera2", self.backend.id),
                                    backend_loader=lambda: self.backend)
        self.addCleanup(self.p.release)
        self.p.initialize()
        self.p.start_preview()
        self.first = self.p.poll_preview()
        self.authorized = True
        self.manager = CameraManager(self.p, self.cat,
                                     checkpoint_check=self.checkpoint, preview_priority=True)

    def checkpoint(self, scope, checkpoint, operation_id):
        return self.authorized is True

    def capture(self, request="new", profile=L09):
        return self.manager.capture(request, "scope", profile)

    def unchanged(self):
        self.assertIs(self.p.preview_snapshot().frame, self.first)
        self.assertEqual(self.p.preview_snapshot().state, PreviewState.STREAMING)
        self.assertEqual(self.backend.events.count("stop"), 0)

    def resumed(self):
        snapshot = self.p.preview_snapshot()
        self.assertEqual(snapshot.state, PreviewState.STREAMING)
        self.assertIsNone(snapshot.frame)
        self.assertNotEqual(snapshot.generation, self.first.generation)
        self.assertFalse(self.p.status().capture_ready)
        self.assertTrue(self.p.status().owns_device)
        self.assertEqual(self.backend.events.count("open"), 1)
        self.assertNotIn("close", self.backend.events)

    def test_commit_then_resume_and_replay_without_pause(self):
        original_commit = self.manager.publication.commit_set
        def commit(*args, **kwargs):
            self.assertEqual(self.p.preview_snapshot().state, PreviewState.STOPPED)
            self.assertIsNone(self.p.preview_snapshot().frame)
            return original_commit(*args, **kwargs)
        original_resume = self.p.resume_preview_after_capture
        def resume():
            op = self.cat.operation_by_request("new")
            self.assertEqual(op["state"], "COMMITTED")
            self.assertIsNotNone(self.cat.settled_receipt(op["id"]))
            original_resume()
        with patch.object(self.manager.publication, "commit_set", side_effect=commit), \
                patch.object(self.p, "resume_preview_after_capture", side_effect=resume):
            result = self.capture()
        self.assertEqual(result["state"], "COMPLETED")
        self.assertEqual(result["preview_recovery"]["state"], "RESUMED")
        self.assertEqual(self.cat.capacity()["reserved_bytes"], 0)
        self.resumed()
        second = self.p.poll_preview()
        self.assertEqual(second.sequence, 1)
        events = list(self.backend.events)
        replay = self.capture()
        self.assertTrue(replay["replay"])
        self.assertEqual(replay["receipt"], result["receipt"])
        self.assertNotIn("preview_recovery", replay)
        self.assertIs(self.p.preview_snapshot().frame, second)
        self.assertEqual(events, self.backend.events)
        self.assertEqual(self.backend.events.count("capture"), 1)

    def test_repeated_new_capture_each_generation(self):
        a = self.capture()
        generation = self.p.poll_preview().generation
        b = self.capture("second")
        self.assertNotEqual(a["receipt"], b["receipt"])
        self.assertNotEqual(generation, self.p.poll_preview().generation)
        self.assertEqual(self.backend.events.count("capture"), 2)
        self.assertEqual(self.backend.events.count("open"), 1)

    def test_admission_denial_does_not_pause(self):
        self.authorized = False
        with self.assertRaisesRegex(ProviderError, "AUTHORITY_DENIED"):
            self.capture()
        self.unchanged()

    def test_capacity_denial_does_not_pause(self):
        with patch.object(self.cat, "admit", side_effect=InsufficientSpace("capacity")):
            with self.assertRaises(InsufficientSpace):
                self.capture()
        self.unchanged()

    def test_conflict_after_capture_does_not_pause(self):
        self.capture()
        frame = self.p.poll_preview()
        events = list(self.backend.events)
        with self.assertRaises(Conflict):
            self.capture(profile=L09B)
        self.assertIs(self.p.preview_snapshot().frame, frame)
        self.assertEqual(self.backend.events, events)

    def test_authority_loss_before_exposure_cancels_then_resumes(self):
        self.manager.checkpoint_check = lambda scope, checkpoint, op: checkpoint == Checkpoint.ADMISSION
        with self.assertRaisesRegex(ProviderError, "AUTHORITY_DENIED"):
            self.capture()
        self.assertEqual(self.cat.operation_by_request("new")["state"], "CANCELLED")
        self.assertNotIn("capture", self.backend.events)
        self.resumed()

    def test_cancel_failure_refuses_restore(self):
        self.manager.checkpoint_check = lambda scope, checkpoint, op: checkpoint == Checkpoint.ADMISSION
        with patch.object(self.cat, "cancel_unused", side_effect=OSError("cancel failed")):
            with self.assertRaises(OSError):
                self.capture()
        self.assertEqual(self.p.preview_snapshot().state, PreviewState.STOPPED)
        self.assertNotIn("capture", self.backend.events)

    def test_pause_failure_no_exposure(self):
        self.backend.fail = "stop"
        with self.assertRaisesRegex(ProviderError, "PREVIEW_STOP_FAILED"):
            self.capture()
        self.assertEqual(self.cat.operation_by_request("new")["state"], "CANCELLED")
        self.assertNotIn("capture", self.backend.events)
        self.assertEqual(self.p.preview_snapshot().state, PreviewState.ERROR)

    def test_af_failure_no_restore(self):
        self.backend.fail = "af_timeout"
        with self.assertRaisesRegex(ProviderError, "AF_FAILED"):
            self.capture()
        self.assertEqual(self.cat.operation_by_request("new")["state"], "CANCELLED")
        self.assertEqual(self.p.preview_snapshot().state, PreviewState.STOPPED)
        self.assertEqual(self.p.status().state, ProviderState.ERROR)
        self.assertNotIn("capture", self.backend.events)

    def test_capture_uncertain_no_restore(self):
        self.backend.fail = "capture_timeout"
        with self.assertRaisesRegex(ProviderError, "CAPTURE_UNCERTAIN"):
            self.capture()
        self.assertEqual(self.manager.state, "UNCERTAIN")
        self.assertEqual(self.p.preview_snapshot().state, PreviewState.STOPPED)
        self.assertEqual(self.p.status().state, ProviderState.ERROR)

    def test_storage_pending_and_explicit_retry_no_implicit_restore(self):
        with patch.object(self.manager.publication, "publish", side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                self.capture()
        self.assertEqual(self.manager.state, "PENDING_STORAGE")
        self.assertEqual(self.p.preview_snapshot().state, PreviewState.STOPPED)
        replay = self.capture()
        self.assertEqual(replay["state"], "COMPLETED")
        self.assertTrue(replay["replay"])
        self.assertEqual(self.backend.events.count("capture"), 1)
        self.assertEqual(self.p.preview_snapshot().state, PreviewState.STOPPED)

    def test_resume_failure_keeps_durable_receipt(self):
        original_resume = self.p.resume_preview_after_capture
        def resume():
            self.backend.fail = "stop"
            original_resume()
        with patch.object(self.p, "resume_preview_after_capture", side_effect=resume):
            result = self.capture()
        self.assertEqual(result["state"], "COMPLETED")
        self.assertEqual(self.manager.state, "COMPLETED")
        self.assertEqual(result["preview_recovery"]["error_code"], "PREVIEW_RESUME_STOP_FAILED")
        self.assertEqual(self.cat.settled_receipt(result["receipt"]["operation_id"]), result["receipt"])
        self.assertEqual(self.p.preview_snapshot().state, PreviewState.ERROR)
        self.assertEqual(self.p.status().state, ProviderState.ERROR)

    def test_resume_start_failure_preserves_receipt(self):
        original_resume = self.p.resume_preview_after_capture
        def resume():
            self.backend.fail = "start"
            original_resume()
        with patch.object(self.p, "resume_preview_after_capture", side_effect=resume):
            result = self.capture()
        self.assertEqual(result["state"], "COMPLETED")
        self.assertEqual(result["preview_recovery"]["error_code"], "PREVIEW_START_FAILED")
        self.assertEqual(self.p.preview_snapshot().state, PreviewState.ERROR)
        self.assertEqual(self.cat.settled_receipt(result["receipt"]["operation_id"]), result["receipt"])

    def test_release_error_preserves_still_and_blocks_resume(self):
        self.backend.fail = "request_release"
        result = self.capture()
        self.assertEqual(result["state"], "COMPLETED")
        self.assertEqual(result["preview_recovery"]["state"], "BLOCKED")
        self.assertEqual(result["preview_recovery"]["error_code"], "REQUEST_RELEASE_FAILED")
        self.assertEqual(self.p.preview_snapshot().state, PreviewState.STOPPED)
        self.assertEqual(self.p.status().state, ProviderState.ERROR)

    def test_shutdown_suppresses_restore_after_commit(self):
        self.manager._preview_resume_allowed = lambda: False
        result = self.capture()
        self.assertEqual(result["state"], "COMPLETED")
        self.assertEqual(result["preview_recovery"]["error_code"], "WORKER_STOPPING")
        self.assertEqual(self.p.preview_snapshot().state, PreviewState.STOPPED)
        self.assertEqual(self.cat.settled_receipt(result["receipt"]["operation_id"]), result["receipt"])

    def test_default_manager_does_not_pause(self):
        manager = CameraManager(self.p, self.cat, authority_check=lambda _: True)
        with self.assertRaisesRegex(ProviderError, "PREVIEW_ACTIVE"):
            manager.capture("default", "scope", L09)
        self.unchanged()


class PriorityProbeTests(unittest.TestCase):
    def test_full_probe_with_fake_native(self):
        from vision.capture_priority_probe import run
        backend = Backend()
        def factory(binding):
            return Picamera2Provider(binding, backend_loader=lambda: backend)
        with tempfile.TemporaryDirectory() as root:
            with patch("vision.capture_priority_probe.bench_root", return_value=Path(root)), \
                    patch("vision.capture_priority_probe.Picamera2Provider", side_effect=factory), \
                    patch("vision.capture_priority_probe._verify_jpeg"), \
                    patch("vision.capture_priority_probe.Catalogue", side_effect=lambda root: Catalogue(root, reserve_bytes=0)):
                result = run(root, backend.id, 3)
            self.assertEqual(result["result"], "BENCH_CAPTURE_PRIORITY_PASS", result)
            self.assertTrue(result["files_verified"])
            self.assertTrue(result["replay_unchanged"])
            self.assertTrue(result["clean_shutdown"])
            self.assertEqual(backend.events.count("open"), 1)
            self.assertEqual(backend.events.count("capture"), 1)
            self.assertEqual(backend.events.count("close"), 1)

    def test_probe_rejects_nonempty_root_before_native(self):
        from vision.capture_priority_probe import run
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)
            (path / "untouched").write_text("data")
            with patch("vision.capture_priority_probe.bench_root", return_value=path), \
                    patch("vision.capture_priority_probe.Picamera2Provider") as factory:
                with self.assertRaisesRegex(ValueError, "new empty"):
                    run(root, "camera")
                factory.assert_not_called()


if __name__ == "__main__":
    unittest.main()
