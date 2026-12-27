"""A.3.1 typed read-only preview and actual isolated IPC with fake native camera."""
from dataclasses import replace
from pathlib import Path
import tempfile
from threading import Event, Thread
import time
import unittest
from uuid import uuid4

import ycl_transport_v1_pb2 as ycl
import vision_worker_v1_pb2 as wire

from libraries.ycl.protocol import ProtocolError
from libraries.ycl.transport import LocalDealer, TransportError, MAX_MESSAGE_BYTES
from storage.catalogue import Catalogue
from vision.capture_profiles import L09
from vision.preview_protocol import (PreviewClient, make_preview_request, respond_preview,
                                     validate_preview_reply, PREVIEW_MAX_AGE_NS)
from vision.provider import CameraBinding, PreviewFrame, PreviewSnapshot, PreviewState, PREVIEW_SIZE
from vision.providers.picamera2 import Picamera2Provider
from vision.worker import CameraWorker, serve
from vision.worker_protocol import VisionClient
from test_camera_preview import Backend, Native, Request
from test_vision_capture_execution import wait_until
from test_vision_capture_execution_wire import decision_payload, start_payload


def uid():
    return str(uuid4())


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.gen, self.source, self.stream = uid(), uid(), uid()

    def frame(self, *, size=100_000, age=0):
        now = time.monotonic_ns() - age
        return PreviewFrame(self.stream, 1, PREVIEW_SIZE, b"\xff\xd8" + b"x" * (size - 4) + b"\xff\xd9",
                            now - 1, now, None)

    def request(self, known=None):
        return make_preview_request(self.source, self.gen, "CAM01", known=known)

    def response(self, request, snap):
        return validate_preview_reply(respond_preview(request.SerializeToString(), self.gen, "CAM01",
                                                       lambda: snap), request)

    def streaming(self, frame):
        return PreviewSnapshot(PreviewState.STREAMING, self.stream, frame, 1)

    def test_discovery_is_header_only_and_never_reads_camera(self):
        req=make_preview_request(self.source,None,"CAM01",discover=True)
        def forbidden():
            self.fail("discovery cannot read frame source")
        result=validate_preview_reply(respond_preview(req.SerializeToString(),self.gen,"CAM01",forbidden),req)
        self.assertEqual(result.header.result,ycl.OK)
        self.assertEqual(result.header.worker_generation,self.gen)
        self.assertFalse(result.HasField("observation"))

    def test_large_frame_and_unchanged(self):
        frame = self.frame()
        snap = self.streaming(frame)
        r = self.response(self.request(), snap)
        self.assertEqual(r.observation.jpeg, frame.jpeg)
        self.assertEqual(r.observation.availability, wire.PREVIEW_FRAME)
        self.assertGreater(len(r.SerializeToString()), MAX_MESSAGE_BYTES)
        r = self.response(self.request((self.stream, 1)), snap)
        self.assertEqual(r.observation.availability, wire.PREVIEW_UNCHANGED)
        self.assertFalse(r.observation.jpeg)

    def test_stale_paused_and_error_no_bytes(self):
        for snap, expected in ((self.streaming(self.frame(age=PREVIEW_MAX_AGE_NS + 1)), wire.PREVIEW_STALE),
                               (PreviewSnapshot(PreviewState.PAUSED), wire.PREVIEW_PAUSED),
                               (PreviewSnapshot(PreviewState.STOPPED), wire.PREVIEW_STOPPED),
                               (PreviewSnapshot(PreviewState.STARTING), wire.PREVIEW_WAITING),
                               (PreviewSnapshot(PreviewState.ERROR, error_code="FAIL"), wire.PREVIEW_ERROR)):
            r = self.response(self.request(), snap)
            self.assertEqual(r.observation.availability, expected)
            self.assertFalse(r.observation.jpeg)
            self.assertFalse(r.observation.HasField("generation"))

    def test_generation_target_and_cursor_refused_without_read(self):
        for mutator, expected in ((lambda r: setattr(r.header, "expected_worker_generation", uid()), ycl.STALE_GENERATION),
                                  (lambda r: r.header.ClearField("expected_worker_generation"), ycl.INVALID_REQUEST),
                                  (lambda r: setattr(r, "camera_id", "CAM02"), ycl.INVALID_REQUEST),
                                  (lambda r: setattr(r, "known_sequence", 2), ycl.INVALID_REQUEST)):
            req = self.request()
            mutator(req)
            def forbidden():
                self.fail("invalid request reached frame source")
            r = validate_preview_reply(respond_preview(req.SerializeToString(), self.gen, "CAM01", forbidden), req)
            self.assertEqual(r.header.result, expected)
            self.assertFalse(r.HasField("observation"))

    def test_bad_frame_and_forged_reply_rejected(self):
        r = self.response(self.request(), self.streaming(replace(self.frame(), jpeg=b"bad")))
        self.assertEqual(r.observation.availability, wire.PREVIEW_ERROR)
        req = self.request()
        r = self.response(req, self.streaming(self.frame()))
        r.observation.width = 12
        with self.assertRaises(ProtocolError):
            validate_preview_reply(r.SerializeToString(), req)

    def test_unchanged_is_generation_specific(self):
        r = self.response(self.request((uid(), 30)), self.streaming(self.frame()))
        self.assertEqual(r.observation.availability, wire.PREVIEW_FRAME)
        r = self.response(self.request((self.stream, 2)), self.streaming(self.frame()))
        self.assertEqual(r.header.result, ycl.INVALID_REQUEST)


class LargePreviewRequest(Request):
    def save(self, name, output, *, format):
        assert name == "main" and format == "jpeg"
        output.write(b"\xff\xd8" + b"x" * 100_000 + b"\xff\xd9")


class TimedNative(Native):
    def wait(self, job, *, timeout):
        if job != "preview":
            return super().wait(job, timeout=timeout)
        time.sleep(.02)
        self.backend.sequence += 1
        return LargePreviewRequest(self.backend)


class TimedBackend(Backend):
    def __call__(self, position):
        assert position == 0
        self.events.append("open")
        return TimedNative(self)


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.data = self.root / "storage"
        self.data.mkdir(mode=0o700)
        self.stop = Event()
        self.backend = TimedBackend()
        self.binding = CameraBinding("CAM01", "picamera2", self.backend.id)
        self.worker = CameraWorker(self.data, self.binding, self.stop,
                                  provider_factory=lambda binding: Picamera2Provider(binding, backend_loader=lambda: self.backend),
                                  catalogue_factory=lambda path: Catalogue(path, reserve_bytes=0),
                                  capture_profile=L09, preview_enabled=True)
        self.result = []
        self.thread = Thread(target=lambda: self.result.append(serve(self.root / "worker.sock", self.worker)))
        self.thread.start()
        self.addCleanup(self.finish)
        wait_until(lambda: self.worker.snapshot(), lambda s: s.capture_activity == "IDLE")
        self.control = VisionClient(self.root / "worker.sock")
        self.addCleanup(self.control.close)
        self.video = PreviewClient(self.root / "preview.sock")
        self.addCleanup(self.video.close)
        self.gen = self.control.status().header.worker_generation

    def finish(self):
        self.stop.set()
        self.thread.join(5)
        self.assertFalse(self.thread.is_alive())

    def latest(self):
        return self.video.latest(expected_generation=self.gen).observation

    def capture(self, payload):
        return self.control.capture(payload, expected_generation=self.gen)

    def query(self, rid):
        return self.capture(wire.CaptureStatusRequest(request_id=rid)).capture_status

    def test_capture_priority_on_actual_channels(self):
        before = wait_until(self.latest, lambda x: x.availability == wire.PREVIEW_FRAME)
        rid = uid()
        self.assertEqual(self.capture(start_payload(rid)).capture_status.state, wire.CAPTURE_ACCEPTED)
        adm = wait_until(lambda: self.query(rid), lambda x: x.state == wire.CAPTURE_WAITING_AUTHORITY
                         and x.challenge.checkpoint == wire.ADMISSION)
        self.assertEqual(self.capture(decision_payload(adm)).header.result, ycl.OK)
        exp = wait_until(lambda: self.query(rid), lambda x: x.state == wire.CAPTURE_WAITING_AUTHORITY
                         and x.challenge.checkpoint == wire.BEFORE_EXPOSURE)
        paused = self.latest()
        self.assertEqual(paused.availability, wire.PREVIEW_PAUSED)
        self.assertFalse(paused.jpeg)
        self.assertEqual(self.capture(decision_payload(exp)).header.result, ycl.OK)
        complete = wait_until(lambda: self.query(rid), lambda x: x.state == wire.CAPTURE_COMPLETED)
        after = wait_until(self.latest, lambda x: x.availability == wire.PREVIEW_FRAME)
        self.assertGreater(len(after.jpeg), MAX_MESSAGE_BYTES)
        self.assertNotEqual(before.generation, after.generation)
        self.assertEqual(self.capture(start_payload(rid)).capture_status.receipt, complete.receipt)
        self.assertEqual(self.backend.events.count("capture"), 1)
        self.assertEqual(self.backend.events.count("open"), 1)
        self.finish()
        self.assertTrue(self.result[0].clean_shutdown)
        self.assertFalse((self.root / "preview.sock").exists())

    def test_control_limit_and_preview_stale_generation(self):
        with LocalDealer(self.root / "worker.sock") as dealer:
            with self.assertRaises(TransportError):
                dealer.exchange(b"x" * (MAX_MESSAGE_BYTES + 1))
        r = self.video.latest(expected_generation=uid())
        self.assertEqual(r.header.result, ycl.STALE_GENERATION)
        self.assertEqual(self.control.status().header.result, ycl.OK)

    def test_slow_reader_does_not_stop_control(self):
        import zmq
        context = zmq.Context()
        sock = context.socket(zmq.DEALER)
        sock.setsockopt(zmq.LINGER, 0)
        sock.setsockopt(zmq.SNDHWM, 1)
        sock.setsockopt(zmq.RCVHWM, 1)
        sock.connect("ipc://" + str(self.root / "preview.sock"))
        try:
            request = make_preview_request(uid(), self.gen, "CAM01")
            for _ in range(40):
                try:
                    sock.send(request.SerializeToString(), zmq.DONTWAIT)
                except zmq.Again:
                    pass
                self.assertEqual(self.control.status().header.result, ycl.OK)
            self.assertEqual(self.worker.snapshot().state, "READY")
        finally:
            sock.close()
            context.term()
        self.assertEqual(wait_until(self.latest, lambda x: x.availability == wire.PREVIEW_FRAME).availability, wire.PREVIEW_FRAME)


if __name__ == "__main__":
    unittest.main()
