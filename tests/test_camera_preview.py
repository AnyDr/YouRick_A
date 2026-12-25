"""V06.A.1: fake native preview lifecycle, no camera or storage access."""

from threading import Thread
from io import BytesIO
from dataclasses import replace
import unittest
from unittest.mock import patch

import test_camera_capture as still
from vision.bench_capture import L09
from vision.preview_probe import probe, _verify_jpeg
from vision.provider import (CameraBinding, ProviderError, ProviderState, PreviewState,
                             PREVIEW_SIZE, PREVIEW_MAX_BYTES, PREVIEW_WAIT_S)
from vision.providers.picamera2 import Picamera2Provider


class Request(still.FakeRequest):
    def get_metadata(self):
        return {"SensorTimestamp": self.backend.sequence}

    def save(self, name, output, *, format):
        assert name == "main" and format == "jpeg"
        if self.backend.fail == "encode":
            raise OSError("codec")
        if self.backend.fail == "oversize":
            output.write(b"x" * (PREVIEW_MAX_BYTES + 1))
        elif self.backend.fail == "bad_jpeg":
            output.write(b"bad")
        else:
            output.write(b"\xff\xd8" + bytes([self.backend.sequence % 256]) + b"\xff\xd9")


class Native(still.Native):
    def create_video_configuration(self, **kwargs):
        self.backend.config = kwargs
        return kwargs

    def camera_configuration(self):
        if self.backend.config.get("raw") is not None:
            return super().camera_configuration()
        result = dict(self.backend.config)
        if self.backend.fail == "geometry":
            result["main"] = {"size": (1, 1), "format": "BGR888"}
        if self.backend.fail == "queue":
            result["queue"] = True
        return result

    def start(self):
        super().start()
        if self.backend.fail == "start":
            raise OSError("start")

    def stop(self):
        super().stop()
        if self.backend.fail == "stop":
            raise OSError("stop")

    def capture_request(self, *, wait, flush):
        if self.backend.config.get("raw") is not None:
            return super().capture_request(wait=wait, flush=flush)
        assert wait is False and flush is False
        return "preview"

    def wait(self, job, *, timeout):
        if job != "preview":
            return super().wait(job, timeout=timeout)
        self.backend.timeouts.append((job, timeout))
        if self.backend.fail == "timeout":
            raise TimeoutError("preview")
        self.backend.sequence += 1
        return Request(self.backend)


class Backend(still.Backend):
    sequence = 0

    def __call__(self, position):
        assert position == 0
        self.events.append("open")
        return Native(self)


class PreviewTests(unittest.TestCase):
    def setUp(self):
        self.backend = Backend()
        self.provider = self.make_provider(CameraBinding("CAM01", "picamera2", self.backend.id))
        self.addCleanup(self.provider.release)

    def make_provider(self, binding):
        return Picamera2Provider(binding, backend_loader=lambda: self.backend)

    def start(self):
        self.provider.initialize()
        self.provider.start_preview()

    def test_latest_slot_and_restart(self):
        self.start()
        p = self.provider
        cfg = self.backend.config
        self.assertEqual(cfg["main"], {"size": PREVIEW_SIZE, "format": "BGR888"})
        self.assertIsNone(cfg["raw"])
        self.assertIsNone(cfg["display"])
        self.assertIsNone(cfg["encode"])
        self.assertEqual(cfg["buffer_count"], 3)
        self.assertFalse(cfg["queue"])
        self.assertEqual(self.backend.sent, {"AeEnable": True, "AwbEnable": True, "AfMode": 2,
                                             "FrameDurationLimits": (100000, 100000)})
        self.assertIsNone(p.preview_snapshot().frame)
        first = p.poll_preview()
        last = p.poll_preview()
        self.assertEqual((first.sequence, last.sequence), (1, 2))
        self.assertEqual(first.generation, last.generation)
        self.assertNotEqual(first.jpeg, last.jpeg)
        self.assertIs(p.preview_snapshot().frame, last)
        self.assertEqual(p.preview_snapshot().frames_replaced, 1)
        self.assertEqual(self.backend.timeouts, [("preview", PREVIEW_WAIT_S)] * 2)
        self.assertEqual(self.backend.events.count("request_release"), 2)
        self.assertFalse(p.status().capture_ready)
        p.stop_preview()
        self.assertIsNone(p.preview_snapshot().frame)
        self.assertTrue(p.status().owns_device)
        p.start_preview()
        self.assertIsNone(p.preview_snapshot().frame)
        again = p.poll_preview()
        self.assertNotEqual(again.generation, last.generation)
        self.assertEqual(again.sequence, 1)
        self.assertEqual(self.backend.events.count("open"), 1)
        p.release()
        self.assertIsNone(p.preview_snapshot().frame)
        self.assertEqual(p.status().state, ProviderState.UNAVAILABLE)

    def test_explicit_stop_before_capture(self):
        self.start()
        p = self.provider
        p.poll_preview()
        before = list(self.backend.events)
        with self.assertRaisesRegex(ProviderError, "PREVIEW_ACTIVE"):
            p.configure(L09)
        with self.assertRaisesRegex(ProviderError, "STREAM_ACTIVE"):
            p.start_preview()
        with self.assertRaisesRegex(ProviderError, "NOT_CAPTURE_READY"):
            p.capture(5, 1024)
        self.assertEqual(self.backend.events, before)
        p.stop_preview()
        p.configure(L09)
        p.autofocus(10)
        self.assertTrue(p.capture(5, 1024).payload.startswith(b"II*"))
        with self.assertRaisesRegex(ProviderError, "STREAM_ACTIVE"):
            p.start_preview()

    def test_reader_thread_cannot_drive_native(self):
        self.start()
        frame = self.provider.poll_preview()
        observed = []
        def read():
            observed.append(self.provider.preview_snapshot().frame)
            for operation in (self.provider.start_preview, self.provider.poll_preview,
                              self.provider.stop_preview, self.provider.release):
                try:
                    operation()
                except ProviderError as exc:
                    observed.append(exc.code)
        t = Thread(target=read)
        t.start()
        t.join()
        self.assertEqual(observed, [frame] + ["WRONG_THREAD"] * 4)

    def test_frame_faults_clear_slot_and_require_release(self):
        for fault in ("timeout", "encode", "oversize", "bad_jpeg", "request_release"):
            with self.subTest(fault=fault):
                self.start()
                self.provider.poll_preview()
                self.backend.fail = fault
                with self.assertRaisesRegex(ProviderError, "PREVIEW_.*FAILED"):
                    self.provider.poll_preview()
                self.assertEqual(self.provider.preview_snapshot().state, PreviewState.ERROR)
                self.assertIsNone(self.provider.preview_snapshot().frame)
                self.assertEqual(self.provider.status().state, ProviderState.ERROR)
                with self.assertRaises(ProviderError):
                    self.provider.poll_preview()
                with self.assertRaises(ProviderError):
                    self.provider.stop_preview()
                self.backend.fail = None
                self.provider.release()

    def test_start_faults(self):
        for fault in ("geometry", "queue", "start"):
            with self.subTest(fault=fault):
                self.provider.initialize()
                self.backend.fail = fault
                with self.assertRaisesRegex(ProviderError, "PREVIEW_START_FAILED"):
                    self.provider.start_preview()
                self.assertIsNone(self.provider.preview_snapshot().frame)
                self.assertEqual(self.provider.preview_snapshot().state, PreviewState.ERROR)
                self.backend.fail = None
                self.provider.release()

    def test_stop_fault_invalidates_slot(self):
        self.start()
        self.provider.poll_preview()
        self.backend.fail = "stop"
        with self.assertRaisesRegex(ProviderError, "PREVIEW_STOP_FAILED"):
            self.provider.stop_preview()
        self.assertIsNone(self.provider.preview_snapshot().frame)
        self.assertEqual(self.provider.preview_snapshot().state, PreviewState.ERROR)
        self.backend.fail = None

    def test_probe_two_cycles(self):
        with patch("vision.preview_probe._verify_jpeg") as verify:
            result = probe(self.backend.id, 3, provider_factory=self.make_provider)
        self.assertEqual(result["result"], "BENCH_PREVIEW_PASS")
        self.assertEqual(verify.call_count, 4)
        self.assertEqual(self.backend.events.count("open"), 1)
        self.assertEqual(self.backend.events.count("close"), 1)
        self.assertEqual([x["frames_replaced"] for x in result["cycles"]], [2, 2])

    def test_independent_jpeg_decode(self):
        from PIL import Image
        self.start()
        frame = self.provider.poll_preview()
        with BytesIO() as output:
            Image.new("RGB", PREVIEW_SIZE, "red").save(output, format="JPEG")
            _verify_jpeg(replace(frame, jpeg=output.getvalue()))
        with self.assertRaises(Exception):
            _verify_jpeg(frame)

    def test_no_preview_implicit_acquire(self):
        with self.assertRaises(ProviderError):
            self.provider.start_preview()
        with self.assertRaises(ProviderError):
            self.provider.poll_preview()
        self.provider.stop_preview()
        self.assertEqual(self.backend.events, [])


if __name__ == "__main__":
    unittest.main()
