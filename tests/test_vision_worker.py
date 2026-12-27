"""D.1.3 isolated status/owner lifecycle tests, no native camera/IPC binding."""

from pathlib import Path
import tempfile
from threading import Event, Thread, current_thread
import time
import unittest
from unittest.mock import patch, Mock
from uuid import uuid4

import ycl_transport_v1_pb2 as ycl
import vision_worker_v1_pb2 as wire

from libraries.ycl.protocol import (ProtocolError, make_health_request, validate_health_reply)
from libraries.ycl.transport import RoutedMessage, TransportError
from storage.catalogue import Catalogue
from storage.recovery import Recovery
from vision.provider import CameraBinding, CameraStatus, ProviderState
from vision.providers.picamera2 import Picamera2Provider
from vision.worker import CameraWorker, serve, isolated_root
from vision.worker_protocol import (VisionClient, WorkerSnapshot, make_status_request, respond_vision,
                                    validate_status_reply)

BINDING = CameraBinding("CAM01", "picamera2", "/fake/test")


def wait_for(worker, state):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        s = worker.snapshot()
        if s.state == state:
            return s
        time.sleep(.005)
    raise AssertionError(worker.snapshot())


class StatusTests(unittest.TestCase):
    def setUp(self):
        self.gen = str(uuid4())
        self.req = make_status_request(str(uuid4()), 1000)
        self.snapshot = WorkerSnapshot(BINDING, "STARTING", time.monotonic_ns(), "NOT_OPEN")

    def exchange(self, req=None, snapshot=None):
        req = self.req if req is None else req
        return validate_status_reply(respond_vision(req.SerializeToString(), self.gen,
                                                    snapshot or self.snapshot), req)

    def test_startup_unknown_not_false(self):
        s = self.exchange().status
        self.assertEqual(s.state, wire.STARTING)
        self.assertEqual(s.camera_state, wire.CAMERA_UNSPECIFIED)
        self.assertFalse(s.HasField("owns_device"))
        self.assertFalse(s.HasField("capture_ready"))
        self.assertFalse(s.HasField("clean_shutdown"))

    def test_ready_distinct_from_camera_and_health(self):
        snap = WorkerSnapshot(BINDING, "READY", time.monotonic_ns(), "STORAGE_READY",
                              CameraStatus(BINDING, ProviderState.UNAVAILABLE, False, False,
                                           time.time_ns()), "SKIPPED_CLEAN")
        s = self.exchange(snapshot=snap).status
        self.assertEqual(s.state, wire.READY)
        self.assertEqual(s.camera_state, wire.CAMERA_UNAVAILABLE)
        self.assertTrue(s.HasField("owns_device"))
        self.assertFalse(s.owns_device)
        self.assertFalse(s.capture_ready)

    def test_existing_health_envelope(self):
        req = make_health_request(str(uuid4()), 1000)
        reply = validate_health_reply(respond_vision(req.SerializeToString(), self.gen,
                                                    self.snapshot), req)
        self.assertEqual(reply.header.result, ycl.OK)

    def test_wrong_generation(self):
        self.req.header.expected_worker_generation = str(uuid4())
        r = self.exchange()
        self.assertEqual(r.header.result, ycl.STALE_GENERATION)
        self.assertFalse(r.HasField("status"))

    def test_wrong_version(self):
        self.req.header.protocol_version = 2
        self.assertEqual(self.exchange().header.result, ycl.UNSUPPORTED_VERSION)

    def test_expired_request_rejected(self):
        self.req.header.deadline_monotonic_ns = 1
        r = wire.VisionReply.FromString(respond_vision(self.req.SerializeToString(),
                                                       self.gen, self.snapshot))
        self.assertEqual(r.header.result, ycl.DEADLINE_EXPIRED)
        self.assertFalse(r.HasField("status"))

    def test_missing_or_unknown_payload(self):
        self.req.ClearField("status")
        self.assertEqual(self.exchange().header.result, ycl.INVALID_REQUEST)
        r = wire.VisionReply.FromString(respond_vision(
            self.req.SerializeToString() + b"\x22\x00", self.gen, self.snapshot))
        self.assertEqual(r.header.result, ycl.INVALID_REQUEST)

    def test_malformed_rejected(self):
        for data in (b"\x80", b"\x1a\x00", b"x" * 65537):
            with self.assertRaises(ProtocolError):
                respond_vision(data, self.gen, self.snapshot)

    def test_contradictory_status_rejected(self):
        bad = WorkerSnapshot(BINDING, "READY", time.monotonic_ns(), "STORAGE_ERROR")
        with self.assertRaisesRegex(ProtocolError, "INVALID_STATUS"):
            self.exchange(snapshot=bad)

    def test_client_retires_on_invalid_reply_without_retry(self):
        with patch("vision.worker_protocol.LocalDealer") as dealer:
            dealer.return_value.exchange.return_value = b"\x80"
            client = VisionClient("/fake")
            with self.assertRaises(ProtocolError):
                client.status()
            dealer.return_value.exchange.assert_called_once()
            dealer.return_value.close.assert_called_once()

    def test_wrong_correlation_rejected(self):
        r = wire.VisionReply.FromString(respond_vision(self.req.SerializeToString(),
                                                       self.gen, self.snapshot))
        r.header.correlation_id = str(uuid4())
        with self.assertRaisesRegex(ProtocolError, "CORRELATION_MISMATCH"):
            validate_status_reply(r.SerializeToString(), self.req)


class OwnerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.stop = Event()
        self.native = Mock(side_effect=AssertionError("native camera must not open"))
        self.owner_threads = []

    def provider(self, binding):
        self.owner_threads.append(current_thread())
        return Picamera2Provider(binding, backend_loader=self.native)

    def catalogue(self, root):
        self.owner_threads.append(current_thread())
        return Catalogue(root, reserve_bytes=0)

    def start(self, **kw):
        worker = CameraWorker(self.root, BINDING, self.stop,
                              provider_factory=kw.pop("provider_factory", self.provider),
                              catalogue_factory=kw.pop("catalogue_factory", self.catalogue), **kw)
        thread = Thread(target=worker.run)
        thread.start()
        self.addCleanup(self.finish, thread)
        return worker, thread

    def finish(self, thread):
        self.stop.set()
        thread.join(3)
        self.assertFalse(thread.is_alive())

    def test_real_catalogue_single_owner_and_clean_reopen(self):
        worker, thread = self.start()
        status = wait_for(worker, "READY")
        self.assertEqual(status.recovery_mode, "STARTUP")
        self.assertFalse(status.camera.owns_device)
        self.assertFalse(status.camera.capture_ready)
        self.assertEqual(self.owner_threads, [thread, thread])
        self.assertFalse(self.native.called)
        self.finish(thread)
        self.assertEqual(worker.snapshot().state, "STOPPED")
        self.assertTrue(worker.snapshot().clean_shutdown)
        self.stop.clear()
        second, thread2 = self.start()
        self.assertEqual(wait_for(second, "READY").recovery_mode, "SKIPPED_CLEAN")
        self.finish(thread2)
        self.assertTrue(second.snapshot().clean_shutdown)

    def test_storage_open_failure(self):
        worker, thread = self.start(catalogue_factory=Mock(side_effect=OSError("disk fault")))
        thread.join(3)
        self.assertEqual(worker.snapshot().state, "ERROR")
        self.assertEqual(worker.snapshot().storage_state, "STORAGE_ERROR")
        self.assertEqual(worker.snapshot().error_code, "STORAGE_OPEN_FAILED")
        self.assertIsNone(worker.snapshot().camera)

    def test_recovery_failure_never_ready_or_opens_camera(self):
        worker, thread = self.start(recovery_factory=Mock(side_effect=OSError("recovery fault")))
        thread.join(3)
        s = worker.snapshot()
        self.assertEqual(s.state, "ERROR")
        self.assertEqual(s.error_code, "STORAGE_RECOVERY_FAILED")
        self.assertFalse(s.clean_shutdown)
        self.assertEqual(len(self.owner_threads), 1)

    def test_unresolved_operation_preserved_and_not_ready(self):
        with Catalogue(self.root, reserve_bytes=0) as cat:
            with Recovery(cat) as recovery:
                while not recovery.done:
                    recovery.step()
            operation = cat.admit("unresolved", "bench", {}, 1024)["id"]
        worker, thread = self.start()
        thread.join(3)
        s = worker.snapshot()
        self.assertEqual(s.state, "ERROR")
        self.assertEqual(s.error_code, "STORAGE_RECONCILIATION_REQUIRED")
        self.assertFalse(s.clean_shutdown)
        self.assertFalse(self.native.called)
        with Catalogue(self.root, reserve_bytes=0) as cat:
            self.assertEqual(cat.operation(operation)["state"], "ADMITTED")

    def test_blocked_recovery_snapshot_does_not_wait(self):
        entered, unblock = Event(), Event()

        def recovery(cat):
            entered.set()
            if not unblock.wait(3):
                raise RuntimeError("test timed out")
            return Recovery(cat)

        worker, thread = self.start(recovery_factory=recovery)
        try:
            self.assertTrue(entered.wait(2))
            s = worker.snapshot()
            self.assertEqual(s.state, "STARTING")
            self.assertEqual(s.storage_state, "RECOVERING")
            self.assertIsNone(s.camera)
            req = make_status_request(str(uuid4()), 1000)
            response = validate_status_reply(respond_vision(req.SerializeToString(), str(uuid4()), s), req)
            self.assertEqual(response.status.state, wire.STARTING)
        finally:
            unblock.set()
        wait_for(worker, "READY")
        self.finish(thread)

    def test_provider_setup_error(self):
        worker, thread = self.start(provider_factory=Mock(side_effect=ValueError("provider fault")))
        thread.join(3)
        self.assertEqual(worker.snapshot().state, "ERROR")
        self.assertEqual(worker.snapshot().error_code, "PROVIDER_SETUP_FAILED")
        self.assertTrue(worker.snapshot().clean_shutdown)

    def test_stopping_snapshot_until_owner_releases(self):
        entered, unblock = Event(), Event()

        def factory(binding):
            p = self.provider(binding)
            original = p.release

            def release():
                entered.set()
                if not unblock.wait(3):
                    raise RuntimeError("test timed out")
                original()
            p.release = release
            return p

        worker, thread = self.start(provider_factory=factory)
        wait_for(worker, "READY")
        self.stop.set()
        try:
            self.assertTrue(entered.wait(2))
            s = worker.snapshot()
            self.assertEqual(s.state, "STOPPING")
            self.assertIsNone(s.clean_shutdown)
        finally:
            unblock.set()
        self.finish(thread)
        self.assertTrue(worker.snapshot().clean_shutdown)

    def test_release_failure_not_clean_worker_stop(self):
        def factory(binding):
            p = self.provider(binding)
            p.release = Mock(side_effect=OSError("release fault"))
            return p

        worker, thread = self.start(provider_factory=factory)
        wait_for(worker, "READY")
        self.finish(thread)
        self.assertEqual(worker.snapshot().state, "ERROR")
        self.assertEqual(worker.snapshot().error_code, "PROVIDER_RELEASE_FAILED")
        self.assertIsNone(worker.snapshot().camera)

    def test_deny_all_manager_authority(self):
        from vision.manager import CameraManager
        captured = []

        def make(*args, **kwargs):
            captured.append(kwargs["authority_check"])
            return CameraManager(*args, **kwargs)

        with patch("vision.worker.CameraManager", side_effect=make):
            worker, thread = self.start()
            wait_for(worker, "READY")
            self.assertFalse(captured[0]("any_scope"))
            self.finish(thread)
        self.assertFalse(self.native.called)

    def test_diagnostic_preview_survives_storage_and_camera_absence(self):
        from test_camera_preview import Backend
        from vision.provider import PreviewState
        backend = Backend()
        binding = CameraBinding("CAM01", "picamera2", backend.id)
        present = Event()
        inventory = backend.global_camera_info
        backend.global_camera_info = lambda: inventory() if present.is_set() else []
        worker = CameraWorker(None, binding, self.stop,
                              provider_factory=lambda b: Picamera2Provider(b, backend_loader=lambda: backend),
                              preview_enabled=True, retry_missing=True,
                              storage_factory=Mock(side_effect=OSError("missing storage")),
                              storage_lookup=Mock(side_effect=AssertionError("no capture lookup")))
        thread = Thread(target=worker.run)
        thread.start()
        self.addCleanup(self.finish, thread)
        missing = wait_for(worker, "READY")
        self.assertEqual(missing.storage_state, "STORAGE_ERROR")
        self.assertEqual(missing.camera.state, ProviderState.UNAVAILABLE)
        self.assertFalse(missing.camera.owns_device)
        self.assertIsNone(worker.capture_execution)
        present.set()
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            if worker.preview_snapshot().state == PreviewState.STREAMING:
                break
            time.sleep(.005)
        else:
            self.fail("CAM01 was not rediscovered")
        self.assertEqual(backend.events.count("open"), 1)
        self.finish(thread)
        self.assertEqual(worker.snapshot().state,"STOPPED")


class ServeTests(unittest.TestCase):
    def test_bind_failure_never_starts_owner(self):
        worker = Mock()
        with patch("vision.worker.LocalRouter", side_effect=TransportError("ENDPOINT_OWNED")):
            with self.assertRaises(TransportError):
                serve("/fake", worker)
        worker.run.assert_not_called()

    def test_malformed_and_unroutable_do_not_end_service(self):
        req = make_health_request(str(uuid4()), 1000)
        stop = Event()
        worker = Mock(stop=stop)
        worker.run.side_effect = stop.wait
        worker.snapshot.return_value = WorkerSnapshot(BINDING, "STARTING", time.monotonic_ns(),
                                                      "NOT_OPEN")
        router = Mock()
        router.__enter__ = Mock(return_value=router)
        router.__exit__ = Mock(return_value=False)

        def finish():
            stop.set()
            time.sleep(.005)
            return None

        router.receive.side_effect = [TransportError("INVALID_FRAMING"),
                                      RoutedMessage(b"r", b"\x80"),
                                      RoutedMessage(b"r", req.SerializeToString()),
                                      RoutedMessage(b"r", req.SerializeToString())]
        sequence = iter(router.receive.side_effect)
        def receive(_):
            item = next(sequence, None)
            if isinstance(item, Exception):
                raise item
            return finish() if item is None else item
        router.receive.side_effect = receive
        router.reply.side_effect = [TransportError("ROUTE_UNAVAILABLE"), None]
        with patch("vision.worker.LocalRouter", return_value=router):
            serve("/fake", worker)
        self.assertEqual(router.reply.call_count, 2)

    def test_bad_root_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaises(ValueError):
                isolated_root(root)


if __name__ == "__main__":
    unittest.main()
