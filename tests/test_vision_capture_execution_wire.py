"""D.3.2 actual typed worker exchanges; fake provider, no hardware or Web service."""

from pathlib import Path
import tempfile
import subprocess
import sys
from threading import Event, Thread
import time
import unittest
from unittest.mock import patch

import vision_worker_v1_pb2 as wire
import ycl_transport_v1_pb2 as ycl

from storage.catalogue import Catalogue
from storage.client import StorageClient
from storage.service import FRAME_BYTES
from vision.storage_capture import CaptureStorage
from vision.bench_capture import L09
from vision.capture_contract import make_capture_request, validate_capture_reply
from vision.worker import CameraWorker, serve
from vision.worker_protocol import (VisionClient, make_status_request, respond_vision,
                                    validate_status_reply)
from test_vision_capture_execution import BINDING, FakeProvider, uid, wait_until


def start_payload(rid):
    return wire.CaptureStart(request_id=rid, camera_id=BINDING.camera_id, preset_id=L09.preset_id,
                             preset_revision=L09.revision, authority_scope="TEST_BENCH")


def decision_payload(status, allow=True):
    c = status.challenge
    payload = wire.CaptureDecision(request_id=status.request_id, authority_scope="TEST_BENCH",
                                   challenge_id=c.challenge_id, checkpoint=c.checkpoint,
                                   decision=wire.PERMIT if allow else wire.DENY)
    if allow:
        payload.permit_deadline_monotonic_ns = min(time.monotonic_ns() + 200_000_000,
                                                    c.deadline_monotonic_ns)
    return payload


class WireExecutionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.stop = Event()
        self.provider = None
        self.generation, self.source, self.rid = uid(), uid(), uid()
        self.worker = self.make_worker()
        self.thread = Thread(target=self.worker.run)
        self.thread.start()
        self.addCleanup(self.finish, self.thread)
        wait_until(self.worker.snapshot, lambda s: s.capture_activity == "IDLE")

    def make_worker(self, enabled=True):
        def provider(binding):
            self.provider = FakeProvider(binding)
            return self.provider
        return CameraWorker(self.root, BINDING, self.stop, provider_factory=provider,
                            catalogue_factory=lambda p: Catalogue(p, reserve_bytes=0),
                            capture_profile=L09 if enabled else None)

    def finish(self, thread):
        self.stop.set()
        thread.join(5)
        self.assertFalse(thread.is_alive())

    def exchange(self, payload, source=None, generation=None):
        req = make_capture_request(source or self.source, generation or self.generation, payload)
        response = respond_vision(req.SerializeToString(), self.generation, self.worker.snapshot(),
                                  capture=self.worker.capture_execution)
        return validate_capture_reply(response, req)

    def query(self, rid=None):
        return self.exchange(wire.CaptureStatusRequest(request_id=rid or self.rid)).capture_status

    def wait(self, state, checkpoint=None):
        return wait_until(self.query, lambda s: s.state == state and
                          (checkpoint is None or s.challenge.checkpoint == checkpoint))

    def status(self):
        req = make_status_request(self.source, 1000, expected_generation=self.generation)
        return validate_status_reply(respond_vision(req.SerializeToString(), self.generation,
                                                    self.worker.snapshot()), req).status

    def admission(self):
        r = self.exchange(start_payload(self.rid))
        self.assertEqual(r.capture_status.state, wire.CAPTURE_ACCEPTED)
        return self.wait(wire.CAPTURE_WAITING_AUTHORITY, wire.ADMISSION)

    def exposure(self):
        c = self.admission()
        self.assertEqual(self.exchange(decision_payload(c)).header.result, ycl.OK)
        return self.wait(wire.CAPTURE_WAITING_AUTHORITY, wire.BEFORE_EXPOSURE)

    def test_full_typed_capture_and_worker_activity(self):
        self.assertEqual(self.status().capture_activity, wire.CAPTURE_ACTIVITY_IDLE)
        c = self.exposure()
        s = self.status()
        self.assertEqual(s.capture_activity, wire.CAPTURE_ACTIVITY_ACTIVE)
        self.assertEqual(s.capture_request_id, self.rid)
        self.assertEqual(self.exchange(decision_payload(c)).header.result, ycl.OK)
        result = self.wait(wire.CAPTURE_COMPLETED)
        self.assertTrue(result.HasField("receipt"))
        self.assertEqual(self.exchange(start_payload(self.rid)).capture_status, result)
        self.assertEqual(self.status().capture_activity, wire.CAPTURE_ACTIVITY_IDLE)
        self.assertEqual(self.provider.events.count("capture"), 1)

    def test_invalid_stale_and_wrong_source_permit(self):
        c = self.admission()
        self.assertEqual(self.exchange(decision_payload(c), generation=uid()).header.result,
                         ycl.STALE_GENERATION)
        self.assertEqual(self.exchange(decision_payload(c), source=uid()).header.result, ycl.INVALID_REQUEST)
        wrong = decision_payload(c)
        wrong.authority_scope = "OTHER_SCOPE"
        self.assertEqual(self.exchange(wrong).header.result, ycl.INVALID_REQUEST)
        self.assertEqual(self.query().challenge.challenge_id, c.challenge.challenge_id)
        self.assertEqual(self.exchange(decision_payload(c, False)).header.result, ycl.OK)
        self.wait(wire.CAPTURE_REJECTED)
        self.assertEqual(self.provider.events, [])

    def test_duplicate_decision_and_busy(self):
        c = self.admission()
        self.assertEqual(self.exchange(start_payload(self.rid)).capture_status, c)
        self.assertEqual(self.exchange(start_payload(uid())).capture_status.state, wire.CAPTURE_BUSY)
        p = decision_payload(c)
        self.assertEqual(self.exchange(p).header.result, ycl.OK)
        self.assertEqual(self.exchange(p).header.result, ycl.INVALID_REQUEST)
        c2 = self.wait(wire.CAPTURE_WAITING_AUTHORITY, wire.BEFORE_EXPOSURE)
        self.assertEqual(self.exchange(decision_payload(c2, False)).header.result, ycl.OK)
        self.wait(wire.CAPTURE_CANCELLED)

    def test_stop_during_authority_wait(self):
        c = self.exposure()
        self.stop.set()
        self.assertEqual(self.exchange(decision_payload(c)).header.result, ycl.INVALID_REQUEST)
        self.finish(self.thread)
        self.assertTrue(self.worker.snapshot().clean_shutdown)
        self.assertEqual(self.query().state, wire.CAPTURE_CANCELLED)
        self.assertNotIn("capture", self.provider.events)

    def test_missing_generation_never_admits(self):
        req = make_capture_request(self.source, self.generation, start_payload(self.rid))
        req.header.ClearField("expected_worker_generation")
        r = wire.VisionReply.FromString(respond_vision(req.SerializeToString(), self.generation,
                       self.worker.snapshot(), capture=self.worker.capture_execution))
        self.assertEqual(r.header.result, ycl.INVALID_REQUEST)
        self.assertEqual(self.status().capture_activity, wire.CAPTURE_ACTIVITY_IDLE)

    def test_disabled_default_worker(self):
        self.finish(self.thread)
        self.stop.clear()
        self.worker = self.make_worker(False)
        thread = Thread(target=self.worker.run)
        thread.start()
        self.addCleanup(self.finish, thread)
        wait_until(self.worker.snapshot, lambda s: s.state == "READY")
        self.assertEqual(self.status().capture_activity, wire.CAPTURE_ACTIVITY_DISABLED)
        self.assertEqual(self.exchange(start_payload(self.rid)).header.result, ycl.INVALID_REQUEST)
        self.assertEqual(self.provider.events, [])

    def test_client_no_retry_on_invalid_response(self):
        with patch("vision.worker_protocol.LocalDealer") as dealer:
            client = VisionClient("/fake")
            dealer.return_value.exchange.return_value = b"\x80"
            from libraries.ycl.protocol import ProtocolError
            with self.assertRaises(ProtocolError):
                client.capture(start_payload(self.rid), expected_generation=self.generation)
            dealer.return_value.exchange.assert_called_once()
            dealer.return_value.close.assert_called_once()

    def test_client_capture_exchange_single_call(self):
        with patch("vision.worker_protocol.LocalDealer") as dealer:
            client = VisionClient("/fake")
            dealer.return_value.exchange.side_effect = lambda data, _: respond_vision(
                data, self.generation, self.worker.snapshot(), capture=self.worker.capture_execution)
            reply = client.capture(start_payload(self.rid), expected_generation=self.generation)
            self.assertEqual(reply.capture_status.state, wire.CAPTURE_ACCEPTED)
            dealer.return_value.exchange.assert_called_once()


class NativeIPCExecutionTests(unittest.TestCase):
    def test_actual_router_dealer_worker_single_capture_and_clean_stop(self):
        with tempfile.TemporaryDirectory(prefix="yorik-d32-") as temp:
            root = Path(temp)
            storage = root / "storage"
            storage.mkdir(mode=0o700)
            stop = Event()
            worker = CameraWorker(storage, BINDING, stop, provider_factory=FakeProvider,
                                  catalogue_factory=lambda p: Catalogue(p, reserve_bytes=0), capture_profile=L09)
            results, errors = [], []
            def run():
                try:
                    results.append(serve(root / "worker.sock", worker))
                except BaseException as exc:
                    errors.append(exc)
            thread = Thread(target=run)
            thread.start()
            client = None
            try:
                wait_until(lambda: ((root / "worker.sock").exists(), errors), lambda x: x[0] or x[1])
                if errors:
                    raise errors[0]
                client = VisionClient(root / "worker.sock")
                initial = wait_until(client.status, lambda r: r.status.capture_activity == wire.CAPTURE_ACTIVITY_IDLE)
                gen = initial.header.worker_generation
                rid = uid()
                def exchange(p):
                    r = client.capture(p, expected_generation=gen)
                    self.assertEqual(r.header.result, ycl.OK)
                    return r.capture_status
                self.assertEqual(exchange(start_payload(rid)).state, wire.CAPTURE_ACCEPTED)
                for point in (wire.ADMISSION, wire.BEFORE_EXPOSURE):
                    c = wait_until(lambda: exchange(wire.CaptureStatusRequest(request_id=rid)),
                                   lambda s: s.state == wire.CAPTURE_WAITING_AUTHORITY and s.challenge.checkpoint == point)
                    exchange(decision_payload(c))
                completed = wait_until(lambda: exchange(wire.CaptureStatusRequest(request_id=rid)),
                                       lambda s: s.state == wire.CAPTURE_COMPLETED)
                self.assertEqual(exchange(start_payload(rid)), completed)
            finally:
                if client is not None:
                    client.close()
                stop.set()
                thread.join(5)
                self.assertFalse(thread.is_alive())
            self.assertFalse(errors)
            self.assertTrue(results[0].clean_shutdown)
            self.assertFalse((root / "worker.sock").exists())
            with Catalogue(storage, reserve_bytes=0) as cat:
                self.assertEqual(cat.operation_by_request(rid)["id"], completed.operation_id)
                self.assertEqual(len(cat.settled_receipt(completed.operation_id)["members"]), 2)


class IndependentStorageWireTests(unittest.TestCase):
    def test_native_ipc_storage_and_vision_distinct_owners(self):
        with tempfile.TemporaryDirectory(prefix="yorik-storage-") as directory, tempfile.TemporaryDirectory() as vision_dir:
            root, vp = Path(directory), Path(vision_dir)
            for name in ("data", "spool", "ipc"):
                (root / name).mkdir(mode=0o700)
            args = [sys.executable, "-B", "-m", "storage.runtime", "--isolated-root", str(root),
                    "--reserve-bytes", "0", "--max-unsettled", "2",
                    "--spool-budget-bytes", str(2 * FRAME_BYTES)]
            storage = subprocess.Popen(args)
            stop, results, errors, providers = Event(), [], [], []
            def run():
                try:
                    with StorageClient(root / "ipc") as history:
                        def lookup(rid, scope):
                            return history.lookup(rid, scope, generation=history.status()["generation"])
                        def factory(generation, observe):
                            return CaptureStorage(StorageClient(root / "ipc"), root / "spool",
                                                  generation, on_status=observe)
                        def provider(binding):
                            p = FakeProvider(binding)
                            providers.append(p)
                            return p
                        worker = CameraWorker(None, BINDING, stop, provider_factory=provider,
                                              capture_profile=L09, storage_factory=factory, storage_lookup=lookup)
                        results.append(serve(vp / "worker.sock", worker))
                except BaseException as exc:
                    errors.append(exc)
            thread = Thread(target=run)
            client = None
            try:
                from libraries.ycl.transport import TransportError
                with StorageClient(root / "ipc") as read:
                    deadline = time.monotonic() + 10
                    while time.monotonic() < deadline and storage.poll() is None:
                        try:
                            if read.status(timeout_ms=300)["writer_ready"]:
                                break
                        except TransportError:
                            pass
                    else:
                        self.fail("Storage startup failed")
                thread.start()
                wait_until(lambda: ((vp / "worker.sock").exists(), errors), lambda x: x[0] or x[1])
                self.assertFalse(errors)
                client = VisionClient(vp / "worker.sock")
                status = wait_until(client.status, lambda r: r.status.capture_activity == wire.CAPTURE_ACTIVITY_IDLE)
                self.assertTrue(status.status.independent_storage)
                self.assertTrue(status.status.HasField("storage_observed_ns"))
                generation = status.header.worker_generation
                def exchange(p):
                    reply = client.capture(p, expected_generation=generation)
                    self.assertEqual(reply.header.result, ycl.OK)
                    return reply.capture_status
                rid = uid()
                def query(request_id=rid):
                    return exchange(wire.CaptureStatusRequest(request_id=request_id, authority_scope="TEST_BENCH"))
                def permit(point, request_id=rid):
                    challenge = wait_until(lambda: query(request_id),
                                           lambda s: s.state == wire.CAPTURE_WAITING_AUTHORITY and s.challenge.checkpoint == point)
                    exchange(decision_payload(challenge))
                self.assertEqual(exchange(start_payload(rid)).state, wire.CAPTURE_ACCEPTED)
                permit(wire.ADMISSION)
                permit(wire.BEFORE_EXPOSURE)
                completed = wait_until(query, lambda s: s.state == wire.CAPTURE_COMPLETED)
                self.assertEqual(providers[0].events.count("capture"), 1)
                self.assertFalse(list((root / "spool").iterdir()))
                self.assertFalse((vp / "catalogue.sqlite3").exists())
                other = uid()
                self.assertEqual(exchange(start_payload(other)).state, wire.CAPTURE_ACCEPTED)
                challenge = wait_until(lambda: query(other), lambda s: s.state == wire.CAPTURE_WAITING_AUTHORITY)
                # History uses the independent Storage read endpoint even while
                # the camera owner is waiting for new authority.
                self.assertEqual(query(rid), completed)
                self.assertEqual(exchange(wire.CaptureStatusRequest(request_id=rid)).state, wire.CAPTURE_REJECTED)
                exchange(decision_payload(challenge, allow=False))
                wait_until(lambda: query(other), lambda s: s.state == wire.CAPTURE_REJECTED)
                storage.terminate()
                self.assertEqual(storage.wait(10), 0)
                offline = uid()
                self.assertEqual(exchange(start_payload(offline)).state, wire.CAPTURE_ACCEPTED)
                permit(wire.ADMISSION, offline)
                wait_until(lambda: query(offline), lambda s: s.state == wire.CAPTURE_FAILED_UNSTARTED)
                self.assertEqual(client.status().status.state, wire.READY)
                self.assertEqual(client.status().status.storage_state, wire.STORAGE_ERROR)
                self.assertEqual(providers[0].events.count("capture"), 1)
            finally:
                if client is not None:
                    client.close()
                stop.set()
                if thread.ident is not None:
                    thread.join(10)
                    self.assertFalse(thread.is_alive())
                if storage.poll() is None:
                    storage.kill()
                    storage.wait(5)
            self.assertFalse(errors)
            self.assertEqual(results[0].state, "STOPPED")
            self.assertIsNone(results[0].clean_shutdown)  # Vision does not own Storage shutdown


if __name__ == "__main__":
    unittest.main()
