"""VISION-DEBT-05: isolated BENCH command handoff, not SCH or lease authority.

All admissions and authority checks are on the existing Web event loop. One
bounded IPC exchange at a time; the existing VisionClient is owned by one
private executor thread. No browser socket, writer, or command backlog here.
"""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import logging
from pathlib import Path
import time

from vision.capture_authority import PERMIT_MAX_NS, identifier, uuid4_id

LOG = logging.getLogger(__name__)
CAPTURE_STATUS_PREFIX = "/api/v1/development/capture"
IPC_TIMEOUT_MS = 300
IDLE_MAX_NS = 500_000_000
POLL_S = .025
OPERATION_TIMEOUT_S = 60.0  # observation budget, not physical cancellation
TERMINAL = frozenset({"COMPLETED", "CANCELLED", "REJECTED", "FAILED_UNSTARTED", "CONFLICT", "BUSY"})
UNSETTLED = frozenset({"PENDING_STORAGE", "UNCERTAIN"})


@dataclass(frozen=True)
class Intent:
    request_id: str
    camera_id: str
    preset_id: str
    preset_revision: int
    scope: str


@dataclass(frozen=True)
class WorkerView:
    generation: str
    camera_id: str
    state: str
    activity: str | None
    observed_ns: int


@dataclass(frozen=True)
class CaptureView:
    request_id: str
    state: str
    operation_id: str | None = None
    error_code: str | None = None
    challenge: tuple[str, str, int] | None = None
    receipt: dict | None = None

    def public(self):
        # Never expose trusted challenges, lease scope or IPC source identity.
        result = {"request_id": self.request_id, "state": self.state, "namespace": "BENCH"}
        for name in ("operation_id", "error_code", "receipt"):
            value = getattr(self, name)
            if value is not None:
                result[name] = value
        return result


def intent_from(payload, scope):
    if (type(payload) is not dict or set(payload) != {"command_id", "request_id", "generation", "lease_id",
                                                  "camera_id", "preset_id", "preset_revision"}
            or payload["command_id"] != "camera.capture" or not uuid4_id(payload["request_id"])
            or not identifier(payload["camera_id"]) or not identifier(payload["preset_id"])
            or type(payload["preset_revision"]) is not int or not 1 <= payload["preset_revision"] <= 2**32-1
            or not identifier(scope)):
        return None
    return Intent(payload["request_id"], payload["camera_id"], payload["preset_id"],
                  payload["preset_revision"], scope)


class VisionBridge:
    """Existing typed YCL client; all methods run on the same executor thread."""
    def __init__(self, path):
        # Default disabled Web service does not import generated modules or ZMQ.
        import vision_worker_v1_pb2 as wire
        import ycl_transport_v1_pb2 as ycl
        from vision.worker_protocol import VisionClient
        self.wire, self.ycl = wire, ycl
        self.client = VisionClient(path)

    def close(self):
        self.client.close()

    def _checked(self, reply):
        if reply.header.result != self.ycl.OK:
            raise RuntimeError(self.ycl.ResultCode.Name(reply.header.result))
        return reply

    def status(self):
        r = self._checked(self.client.status(IPC_TIMEOUT_MS))
        s, w = r.status, self.wire
        activity = (w.CaptureActivity.Name(s.capture_activity).removeprefix("CAPTURE_ACTIVITY_")
                    if s.HasField("capture_activity") else None)
        return WorkerView(r.header.worker_generation, s.camera_id, w.WorkerState.Name(s.state),
                          activity, s.observed_monotonic_ns)

    def _exchange(self, payload, generation):
        r = self._checked(self.client.capture(payload, expected_generation=generation, timeout_ms=IPC_TIMEOUT_MS))
        s, w = r.capture_status, self.wire
        challenge = None
        if s.HasField("challenge"):
            c = s.challenge
            challenge = (c.challenge_id, w.AuthorityCheckpoint.Name(c.checkpoint), c.deadline_monotonic_ns)
        receipt = None
        if s.HasField("receipt"):
            x = s.receipt
            receipt = {"frame_id": x.frame_id, "original_media_id": x.original_media_id,
                       "metadata_media_id": x.metadata_media_id,
                       "original_metadata_revision": x.original_metadata_revision,
                       "sidecar_metadata_revision": x.sidecar_metadata_revision,
                       # JSON browser envelope cannot represent ns integers exactly.
                       "committed_realtime_ns": str(x.committed_realtime_ns)}
        return CaptureView(s.request_id, w.CaptureState.Name(s.state).removeprefix("CAPTURE_"),
                           s.operation_id if s.HasField("operation_id") else None,
                           s.error_code if s.HasField("error_code") else None, challenge, receipt)

    def start(self, intent, generation):
        return self._exchange(self.wire.CaptureStart(request_id=intent.request_id,
                              camera_id=intent.camera_id, preset_id=intent.preset_id,
                              preset_revision=intent.preset_revision, authority_scope=intent.scope), generation)

    def query(self, request_id, generation):
        return self._exchange(self.wire.CaptureStatusRequest(request_id=request_id), generation)

    def decide(self, intent, generation, challenge, allow, permit_deadline_ns):
        cid, point, _ = challenge
        p = self.wire.CaptureDecision(request_id=intent.request_id, authority_scope=intent.scope,
                                     challenge_id=cid, checkpoint=self.wire.AuthorityCheckpoint.Value(point),
                                     decision=self.wire.PERMIT if allow else self.wire.DENY)
        if allow:
            p.permit_deadline_monotonic_ns = permit_deadline_ns
        return self._exchange(p, generation)


class CaptureGateway:
    def __init__(self, socket_path=None, *, media_root=None, bridge_factory=VisionBridge):
        self.enabled = bool(socket_path)
        self.path = Path(socket_path) if socket_path else None
        self.configured = bool(self.path and self.path.is_absolute() and self.path.name == "worker.sock"
                               and self.path.parent.parent == Path.home().resolve()
                               and self.path.parent.name.startswith("yorik-vision-")
                               and media_root and Path(media_root) == self.path.parent / "storage")
        self.bridge_factory = bridge_factory
        self._pool = None
        self._bridge = None  # only touched by the single executor thread
        self._exchange_busy = False
        self._task = None
        self._intent = None
        self._latest = None
        self._uncertain = None
        self._idle_at = None
        self._closed = False

    def _native(self, method, args):
        try:
            if self._bridge is None:
                self._bridge = self.bridge_factory(self.path)
            return getattr(self._bridge, method)(*args)
        except Exception:
            self._close_native()
            raise

    def _close_native(self):
        bridge, self._bridge = self._bridge, None
        if bridge is not None:
            bridge.close()

    async def _exchange(self, method, *args):
        if self._closed or not self.configured or self._exchange_busy:
            raise RuntimeError("IPC_UNAVAILABLE")
        self._exchange_busy = True
        if self._pool is None:
            self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="vision-ipc")
        future = asyncio.get_running_loop().run_in_executor(self._pool, self._native, method, args)
        # Even cancellation cannot release the slot before the actual bounded IPC ends.
        future.add_done_callback(self._exchange_done)
        return await asyncio.shield(future)

    def _exchange_done(self, future):
        self._exchange_busy = False
        if future.cancelled() or future.exception() is not None:
            self._idle_at = None  # failed transport is not a fresh idle observation

    def _active(self):
        return self._task is not None and not self._task.done()

    def _worker_idle(self, view):
        return (view.state == "READY" and view.activity == "IDLE" and uuid4_id(view.generation)
                and 0 <= time.monotonic_ns() - view.observed_ns <= IDLE_MAX_NS)

    def conflict_current(self):
        """Synchronous final gate immediately before existing adapter admission."""
        return (not self.enabled or (not self._closed and not self._active() and not self._exchange_busy
                and self._uncertain is None and self._idle_at is not None
                and 0 <= time.monotonic_ns() - self._idle_at <= IDLE_MAX_NS))

    async def conflict_probe(self):
        """Fresh Worker observation, not a cached pre-restart permit."""
        if not self.enabled:
            return True
        if self._closed or self._active() or self._exchange_busy or self._uncertain is not None:
            return False
        self._idle_at = None
        try:
            view = await self._exchange("status")
            if self._worker_idle(view) and not self._active():
                self._idle_at = view.observed_ns
        except Exception:
            return False
        return self.conflict_current()

    def submit(self, intent, authorized, power_idle, network_local_idle, network_probe):
        """Synchronous receipt/admission: establish pending before any untrusted await."""
        rid = intent.request_id
        if not authorized():
            return CaptureView(rid, "REJECTED", error_code="AUTHORITY_DENIED")
        if not self.enabled or not self.configured or self._closed:
            return CaptureView(rid, "REJECTED", error_code="CAPTURE_UNAVAILABLE")
        if self._intent is not None and rid == self._intent.request_id:
            return (self._latest if self._intent == intent else
                    CaptureView(rid, "CONFLICT", error_code="REQUEST_CONFLICT"))
        if self._active() or self._exchange_busy or self._uncertain is not None:
            return CaptureView(rid, "BUSY", error_code="CAPTURE_BUSY")
        if not power_idle() or not network_local_idle():
            return CaptureView(rid, "REJECTED", error_code="COMMAND_CONFLICT")
        self._idle_at = None
        self._intent = intent
        self._latest = CaptureView(rid, "RECEIVED")
        self._task = asyncio.create_task(self._run(intent, authorized, power_idle, network_local_idle, network_probe))
        return self._latest

    async def _run(self, intent, authorized, power_idle, network_local_idle, network_probe):
        sent = False
        rid = intent.request_id
        def allowed():
            return not self._closed and authorized() and power_idle() and network_local_idle()
        try:
            network_ready = await network_probe()
            if not authorized():
                self._latest = CaptureView(rid, "REJECTED", error_code="AUTHORITY_DENIED")
                return
            if not network_ready or not allowed():
                self._latest = CaptureView(rid, "REJECTED", error_code="COMMAND_CONFLICT")
                return
            view = await self._exchange("status")
            if not authorized():
                self._latest = CaptureView(rid, "REJECTED", error_code="AUTHORITY_DENIED")
                return
            if not allowed():
                self._latest = CaptureView(rid, "REJECTED", error_code="COMMAND_CONFLICT")
                return
            if not self._worker_idle(view) or view.camera_id != intent.camera_id:
                self._latest = CaptureView(rid, "REJECTED", error_code="CAPTURE_UNAVAILABLE")
                return
            generation = view.generation
            sent = True  # a failed exchange may already have reached the worker
            self._latest = await self._exchange("start", intent, generation)
            deadline = time.monotonic() + OPERATION_TIMEOUT_S
            last_challenge = None
            while True:
                obs = self._latest
                if obs.state in TERMINAL:
                    return
                if obs.state in UNSETTLED:
                    self._uncertain = rid
                    return
                if self._closed or time.monotonic() >= deadline or obs.state == "NOT_FOUND":
                    raise RuntimeError("CAPTURE_OUTCOME_UNKNOWN")
                c = obs.challenge
                if c is not None and c[0] != last_challenge:
                    last_challenge = c[0]
                    now = time.monotonic_ns()
                    if now < c[2]:
                        allow = allowed()
                        permit = min(now + PERMIT_MAX_NS, c[2]) if allow else None
                        # Absolute deadline is made on the authoritative event loop;
                        # the executor may not renew a stale permit after scheduling.
                        self._latest = await self._exchange("decide", intent, generation, c, allow, permit)
                        if self._latest.state in TERMINAL or self._latest.state in UNSETTLED:
                            continue
                await asyncio.sleep(POLL_S)
                self._latest = await self._exchange("query", rid, generation)
        except asyncio.CancelledError:
            if sent:
                self._uncertain = rid
                self._latest = CaptureView(rid, "OUTCOME_UNKNOWN", error_code="CAPTURE_OUTCOME_UNKNOWN")
            raise
        except Exception as exc:
            LOG.warning("Capture handoff failed: %s", type(exc).__name__)
            if sent:
                self._uncertain = rid
                self._latest = CaptureView(rid, "OUTCOME_UNKNOWN", error_code="CAPTURE_OUTCOME_UNKNOWN")
            else:
                self._latest = CaptureView(rid, "REJECTED", error_code="CAPTURE_UNAVAILABLE")

    async def query(self, request_id):
        if not self.enabled or not self.configured or self._closed:
            return CaptureView(request_id, "REJECTED", error_code="CAPTURE_UNAVAILABLE")
        latest = self._latest if self._latest and self._latest.request_id == request_id else None
        if self._active() or self._exchange_busy:
            return latest or CaptureView(request_id, "BUSY", error_code="LOOKUP_BUSY")
        if latest and self._uncertain != request_id:
            return latest
        try:
            view = await self._exchange("status")
            if not uuid4_id(view.generation):
                raise ValueError("invalid generation")
            # Never resubmit start or permit on recovery/new generation.
            obs = await self._exchange("query", request_id, view.generation)
            if self._uncertain == request_id and obs.state in TERMINAL - {"BUSY", "CONFLICT"}:
                # The matching durable result resolves this request. A separate
                # fresh IDLE observation remains required before a conflicting action.
                self._uncertain = None
                self._latest = obs
            elif self._uncertain == request_id and obs.state in ("NOT_FOUND", "BUSY", "CONFLICT"):
                # Missing/temporarily unavailable lookup is not evidence that the
                # former request was never executed. Preserve the ambiguous result.
                return latest
            return obs
        except Exception:
            return latest or CaptureView(request_id, "OUTCOME_UNKNOWN", error_code="LOOKUP_UNAVAILABLE")

    async def close(self):
        self._closed = True
        self._idle_at = None
        if self._active():
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
        if self._pool is not None:
            # At most one bounded in-flight exchange, followed by socket cleanup
            # on its owning thread. No forced native operation cancellation.
            try:
                await asyncio.get_running_loop().run_in_executor(self._pool, self._close_native)
            finally:
                self._pool.shutdown(wait=True)
                self._pool = None
