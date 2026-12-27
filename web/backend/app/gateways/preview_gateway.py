"""A.3.2 private BENCH preview cache. No browser route or command authority."""

import asyncio
from dataclasses import dataclass, replace
import logging
from pathlib import Path
from threading import Event, Lock, Thread
import time

from vision.capture_authority import uuid4_id

LOG = logging.getLogger(__name__)
IPC_TIMEOUT_MS = 300
POLL_S = .1
RECONNECT_S = .5
# Independent Web freshness ceiling; the wire client also validates publication age.
MAX_AGE_NS = 500_000_000


@dataclass(frozen=True)
class FrameMetadata:
    generation: str
    sequence: int
    acquired_ns: int
    published_ns: int
    sensor_timestamp_ns: int | None
    width: int
    height: int

    @property
    def cursor(self):
        return self.generation, self.sequence


@dataclass(frozen=True)
class PreviewFrame:
    metadata: FrameMetadata
    jpeg: bytes


@dataclass(frozen=True)
class Observation:
    state: str
    metadata: FrameMetadata | None = None
    jpeg: bytes = b""
    error_code: str | None = None


@dataclass(frozen=True)
class PreviewView:
    state: str
    worker_generation: str | None = None
    frame: PreviewFrame | None = None
    error_code: str | None = None


class PreviewConnectionError(RuntimeError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


class PreviewBridge:
    """Only invoked by the gateway owner thread; lazy native imports."""

    def __init__(self, path, *, access=None):
        import vision_worker_v1_pb2 as wire
        import ycl_transport_v1_pb2 as ycl
        from vision.preview_protocol import PreviewClient
        from vision.worker_protocol import VisionClient
        self.wire, self.ycl = wire, ycl
        self.control_factory = VisionClient
        self.control_path = path.with_name("worker.sock")
        self.client = PreviewClient(path, access=access)
        self.access = access

    def _checked(self, reply):
        if reply.header.result != self.ycl.OK:
            raise PreviewConnectionError(self.ycl.ResultCode.Name(reply.header.result))
        return reply

    def discover(self):
        # A separate, short-lived status client; never shares CaptureGateway's
        # transport, executor, or authority identity.
        if self.access is not None:
            return self._checked(self.client.discover(timeout_ms=IPC_TIMEOUT_MS)).header.worker_generation
        control = self.control_factory(self.control_path)
        try:
            r = self._checked(control.status(IPC_TIMEOUT_MS))
            if r.status.state != self.wire.READY or r.status.camera_id != "CAM01":
                raise PreviewConnectionError("WORKER_NOT_READY")
            return r.header.worker_generation
        finally:
            control.close()

    def latest(self, generation, known):
        reply = self._checked(self.client.latest(expected_generation=generation,
                              known=known, timeout_ms=IPC_TIMEOUT_MS))
        o = reply.observation
        state = self.wire.PreviewAvailability.Name(o.availability).removeprefix("PREVIEW_")
        metadata = None
        if state in ("FRAME", "UNCHANGED"):
            metadata = FrameMetadata(o.generation, o.sequence, o.acquired_monotonic_ns,
                                     o.published_monotonic_ns,
                                     o.sensor_timestamp_ns if o.HasField("sensor_timestamp_ns") else None,
                                     o.width, o.height)
        return Observation(state, metadata, o.jpeg, o.error_code if o.HasField("error_code") else None)

    def close(self):
        self.client.close()


class PreviewGateway:
    """One owner thread, one outstanding read, one immutable current frame."""

    def __init__(self, socket_path=None, *, capture_socket=None, bridge_factory=PreviewBridge,
                 clock=time.monotonic_ns, live_access=None):
        self.enabled = bool(socket_path)
        self.path = Path(socket_path) if socket_path else None
        self.configured = bool(self.path and self.path.is_absolute()
                               and self.path.name == "preview.sock"
                               and self.path.parent.parent == Path.home().resolve()
                               and self.path.parent.name.startswith("yorik-vision-")
                               and (not capture_socket or Path(capture_socket) == self.path.with_name("worker.sock")))
        self.namespace = "LIVE" if live_access is not None else "BENCH"
        if live_access is not None:
            self.configured = self.path == Path("/run/yorik-vision/preview/preview.sock") and not capture_socket
            self._factory = lambda path: bridge_factory(path, access=live_access)
        else:
            self._factory = bridge_factory
        self._clock = clock
        self._lock = Lock()
        self._stop = Event()
        self._thread = None
        self._cleanup_failed = False
        self._view = (PreviewView("CONNECTING") if self.configured else
                      PreviewView("ERROR", error_code="PREVIEW_CONFIG_INVALID") if self.enabled else
                      PreviewView("DISABLED"))

    def start(self):
        with self._lock:
            if not self.configured or self._thread is not None or self._stop.is_set():
                return
            thread = Thread(target=self._run, name="vision-preview-ipc")
            thread.start()
            self._thread = thread

    def snapshot(self):
        # Even if IPC is blocked, an expired frame is not a current frame.
        with self._lock:
            view = self._view
            if view.frame is not None and not self._fresh(view.frame.metadata):
                return replace(view, state="STALE", frame=None)
            return view

    def _fresh(self, metadata):
        return 0 <= self._clock() - metadata.published_ns <= MAX_AGE_NS

    def _publish(self, view):
        with self._lock:
            if not self._stop.is_set():
                self._view = view

    def _apply(self, generation, previous, observation):
        if observation.state in ("FRAME", "UNCHANGED"):
            metadata = observation.metadata
            if metadata is None:
                raise PreviewConnectionError("PREVIEW_METADATA_MISSING")
            if observation.state == "UNCHANGED":
                if previous is None or metadata != previous.metadata or observation.jpeg:
                    raise PreviewConnectionError("PREVIEW_CURSOR_MISMATCH")
                frame = previous  # never renew publication time
            else:
                frame = PreviewFrame(metadata, observation.jpeg)
            if not self._fresh(metadata):
                return PreviewView("STALE", generation)
            return PreviewView("STREAMING", generation, frame)
        if observation.state not in ("WAITING", "PAUSED", "STOPPED", "STALE", "ERROR"):
            raise PreviewConnectionError("PREVIEW_STATE_INVALID")
        return PreviewView(observation.state, generation, error_code=observation.error_code)

    def _run(self):
        last_failure = None
        while not self._stop.is_set():
            bridge = None
            try:
                bridge = self._factory(self.path)
                generation = bridge.discover()
                if not uuid4_id(generation):
                    raise PreviewConnectionError("PREVIEW_GENERATION_INVALID")
                self._publish(PreviewView("CONNECTING", generation))
                while not self._stop.is_set():
                    started = time.monotonic()
                    previous = self.snapshot().frame
                    known = previous.metadata.cursor if previous else None
                    observation = bridge.latest(generation, known)
                    self._publish(self._apply(generation, previous, observation))
                    last_failure = None
                    # Skip missed periods; no backlog/catch-up burst.
                    self._stop.wait(max(0, POLL_S - (time.monotonic() - started)))
            except Exception as exc:
                code = getattr(exc, "code", type(exc).__name__)
                self._publish(PreviewView("UNAVAILABLE", error_code=str(code)[:128]))
                if code != last_failure and not self._stop.is_set():
                    LOG.warning("Preview connection unavailable: %s", code)
                last_failure = code
            finally:
                if bridge is not None:
                    try:
                        bridge.close()
                    except Exception:
                        # Do not accumulate native clients after uncertain cleanup.
                        self._cleanup_failed = True
                        self._publish(PreviewView("ERROR", error_code="PREVIEW_CLEANUP_FAILED"))
                        LOG.exception("Preview client cleanup failed")
                        return
            self._stop.wait(RECONNECT_S)

    async def close(self):
        with self._lock:
            self._stop.set()
            if self.configured:
                self._view = PreviewView("STOPPED")
            thread = self._thread
        if thread is not None:
            # Never block the Web event loop or close native sockets cross-thread.
            await asyncio.to_thread(thread.join)
            if self._cleanup_failed:
                raise PreviewConnectionError("PREVIEW_CLEANUP_FAILED")
