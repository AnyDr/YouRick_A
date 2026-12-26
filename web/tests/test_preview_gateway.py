"""Private Web preview cache tests; no ZMQ, generated modules or camera."""
import asyncio
import importlib.util
from dataclasses import replace
from pathlib import Path
from queue import Queue
from threading import Event, get_ident
import time
import unittest
from expected_logs import expected_logs
from uuid import uuid4
from unittest.mock import patch

from app.gateways.preview_gateway import (FrameMetadata, MAX_AGE_NS, Observation,
                                           PreviewGateway, PreviewView)

PATH = Path.home().resolve() / "yorik-vision-gateway-test" / "preview.sock"


def wait(predicate, timeout=3):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(.005)
    raise AssertionError("observation timeout")


class FakeBridge:
    def __init__(self, factory):
        self.factory = factory
        self.owner = get_ident()
        self.generation = str(uuid4())
        self.incoming = Queue()
        self.requests = Queue()
        self.closed = Event()
        factory.instances.put(self)

    def discover(self):
        assert self.owner == get_ident()
        return self.generation

    def latest(self, generation, known):
        assert self.owner == get_ident() and generation == self.generation
        self.requests.put(known)
        value = self.incoming.get(timeout=1)
        if isinstance(value, Exception):
            raise value
        return value

    def close(self):
        assert self.owner == get_ident()
        self.closed.set()


class Factory:
    def __init__(self):
        self.instances = Queue()

    def __call__(self, path):
        assert path == PATH
        return FakeBridge(self)


class PreviewGatewayTests(unittest.TestCase):
    def setUp(self):
        self.now = 10_000_000_000
        self.factory = Factory()
        self.gateway = PreviewGateway(PATH, bridge_factory=self.factory, clock=lambda: self.now)
        self.addCleanup(lambda: asyncio.run(self.gateway.close()))
        self.metadata = FrameMetadata(str(uuid4()), 1, self.now-2, self.now-1, None, 640, 360)

    def start(self):
        self.gateway.start()
        self.gateway.start()
        bridge = self.factory.instances.get(timeout=2)
        self.assertIsNone(bridge.requests.get(timeout=2))
        return bridge

    def publish(self, bridge, observation):
        bridge.incoming.put(observation)
        return bridge.requests.get(timeout=2)

    def frame(self):
        return Observation("FRAME", self.metadata, b"jpeg")

    def test_explicit_opt_in_and_matching_path(self):
        for path, capture, state in ((None, None, "DISABLED"),
                                     ("preview.sock", None, "ERROR"),
                                     (PATH.with_name("worker.sock"), None, "ERROR"),
                                     (PATH, "/wrong/worker.sock", "ERROR"),
                                     (PATH, PATH.with_name("worker.sock"), "CONNECTING")):
            g = PreviewGateway(path, capture_socket=capture)
            self.assertEqual(g.snapshot().state, state)
            if state != "CONNECTING":
                g.start()
                self.assertIsNone(g._thread)
            asyncio.run(g.close())

    def test_one_slot_unchanged_does_not_refresh_and_expires_during_read(self):
        b = self.start()
        self.assertEqual(self.publish(b, self.frame()), self.metadata.cursor)
        original = self.gateway.snapshot().frame
        self.assertEqual(self.publish(b, Observation("UNCHANGED", self.metadata)), self.metadata.cursor)
        self.assertIs(self.gateway.snapshot().frame, original)
        self.now = self.metadata.published_ns + MAX_AGE_NS + 1
        self.assertEqual(self.gateway.snapshot().state, "STALE")
        self.assertIsNone(self.gateway.snapshot().frame)
        self.assertIsNone(self.publish(b, Observation("UNCHANGED", self.metadata)))
        b.incoming.put(Observation("WAITING"))

    def test_non_frame_states_drop_cache_and_cursor(self):
        b = self.start()
        for state in ("PAUSED", "WAITING", "STALE", "STOPPED", "ERROR"):
            self.assertEqual(self.publish(b, self.frame()), self.metadata.cursor)
            self.assertIsNone(self.publish(b, Observation(state, error_code="FAIL" if state == "ERROR" else None)))
            view = self.gateway.snapshot()
            self.assertEqual(view.state, state)
            self.assertIsNone(view.frame)
        b.incoming.put(Observation("WAITING"))

    def test_changed_preview_generation_replaces_frame(self):
        b = self.start()
        self.publish(b, self.frame())
        new = replace(self.metadata, generation=str(uuid4()))
        self.assertEqual(self.publish(b, Observation("FRAME", new, b"new")), new.cursor)
        self.assertEqual(self.gateway.snapshot().frame.jpeg, b"new")
        b.incoming.put(Observation("WAITING"))

    @expected_logs("app.gateways.preview_gateway", ("WARNING", "Preview connection unavailable: RuntimeError"))
    def test_disconnect_clears_and_reconnect_has_new_worker_fence(self):
        b = self.start()
        self.publish(b, self.frame())
        b.incoming.put(RuntimeError("lost"))
        wait(lambda: self.gateway.snapshot().state == "UNAVAILABLE")
        self.assertIsNone(self.gateway.snapshot().frame)
        self.assertTrue(b.closed.wait(1))
        second = self.factory.instances.get(timeout=2)
        self.assertIsNone(second.requests.get(timeout=2))
        self.assertNotEqual(b.generation, second.generation)
        self.assertEqual(b.owner, second.owner)
        new = replace(self.metadata, generation=str(uuid4()))
        self.publish(second, Observation("FRAME", new, b"new"))
        self.assertEqual(self.gateway.snapshot().worker_generation, second.generation)
        second.incoming.put(Observation("WAITING"))

    @expected_logs("app.gateways.preview_gateway", ("WARNING", "Preview connection unavailable: PREVIEW_CURSOR_MISMATCH"))
    def test_unchanged_with_mutated_metadata_fails_closed(self):
        b = self.start()
        self.publish(b, self.frame())
        b.incoming.put(Observation("UNCHANGED", replace(self.metadata, published_ns=self.now)))
        wait(lambda: self.gateway.snapshot().state == "UNAVAILABLE")
        self.assertEqual(self.gateway.snapshot().error_code, "PREVIEW_CURSOR_MISMATCH")
        self.assertIsNone(self.gateway.snapshot().frame)
        self.assertTrue(b.closed.wait(2))

    @unittest.skipUnless(importlib.util.find_spec("fastapi"), "Web runtime required")
    def test_application_lifespan_keeps_capture_cleanup_on_preview_failure(self):
        from app import main
        calls = []
        class Preview:
            def start(self):
                calls.append("preview_start")
            async def close(self):
                calls.append("preview_close")
                raise RuntimeError("close fault")
        class Capture:
            async def close(self):
                calls.append("capture_close")
        async def run():
            with patch.object(main, "preview_gateway", Preview()), patch.object(main, "capture_gateway", Capture()), \
                    patch.object(main, "get_data_gateway"), patch.object(main, "close_data_gateway"):
                async with main.lifespan(main.app):
                    calls.append("running")
        with self.assertRaisesRegex(RuntimeError, "close fault"):
            asyncio.run(run())
        self.assertEqual(calls, ["preview_start", "running", "preview_close", "capture_close"])

    @expected_logs('app.gateways.preview_gateway',
                   ('WARNING', 'Preview connection unavailable: RuntimeError'),
                   ('ERROR', 'Preview client cleanup failed'),
                   )
    def test_cleanup_failure_stops_reconnect(self):
        class Broken(FakeBridge):
            def close(self):
                super().close()
                raise RuntimeError("close fault")
        factory = Factory()
        g = PreviewGateway(PATH, bridge_factory=lambda _: Broken(factory))
        g.start()
        try:
            b = factory.instances.get(timeout=2)
            b.requests.get(timeout=2)
            b.incoming.put(RuntimeError("lost"))
            wait(lambda: g.snapshot().error_code == "PREVIEW_CLEANUP_FAILED")
            self.assertIsNone(g.snapshot().frame)
            self.assertTrue(b.closed.is_set())
            self.assertTrue(factory.instances.empty())
        finally:
            with self.assertRaisesRegex(RuntimeError, "PREVIEW_CLEANUP_FAILED"):
                asyncio.run(g.close())

    def test_shutdown_fences_inflight_reply_without_blocking_event_loop(self):
        b = self.start()
        self.publish(b, self.frame())
        async def shutdown():
            task = asyncio.create_task(self.gateway.close())
            await asyncio.sleep(.02)
            self.assertFalse(task.done())
            self.assertEqual(self.gateway.snapshot(), PreviewView("STOPPED"))
            b.incoming.put(self.frame())
            await asyncio.wait_for(task, 2)
        asyncio.run(shutdown())
        self.assertTrue(b.closed.is_set())
        self.assertEqual(self.gateway.snapshot(), PreviewView("STOPPED"))
        self.gateway.start()
        self.assertTrue(self.factory.instances.empty())


if __name__ == "__main__":
    unittest.main()
