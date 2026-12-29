"""Read-only State connection, subscriptions and coherent group publication."""
import asyncio
import logging
from collections import deque
from collections.abc import Callable
from threading import Lock
from uuid import uuid4

from fastapi import WebSocket, WebSocketDisconnect

from app.data_registry import positive_integer
from app.gateways.data_gateway import DataGateway, DataUnavailable, UnknownGroup
from app.protocol import ErrorCode, ProtocolError, STATE_CLIENT_TYPES, decode_message, encode_message, error_body, read_boot_id, valid_id
from app.sessions.preview import COOKIE, PreviewAccess
from app.sessions.permissions import registry_view, snapshot_view, scoped_generation, state_allowed
from app.sessions.subscriptions import ActiveSubscription, SubscriptionPlan

LOG = logging.getLogger(__name__)

MAX_STATE_CONNECTIONS = 5
MAX_STATE_REQUESTS_PER_SECOND = 20
SESSION_CHECK_SECONDS = 1.0
HEARTBEAT_SECONDS = 1.0  # State transport liveness only; not a data or control deadline.
IO_TIMEOUT_SECONDS = 3.0
SAMPLE_WAIT_SECONDS = 2.5  # Existing Preview request timeout; not a physical deadline.


class StateRequestWindow:
    """Bounded receive-attempt timestamps, not a queue of messages."""

    def __init__(self, limit: int = MAX_STATE_REQUESTS_PER_SECOND) -> None:
        self._received: deque[float] = deque(maxlen=limit)

    def admit(self, now: float) -> None:
        while self._received and now - self._received[0] >= 1.0:
            self._received.popleft()
        if len(self._received) >= self._received.maxlen:
            raise ProtocolError(ErrorCode.RATE_LIMITED)
        self._received.append(now)


class ChangeWake:
    """Coalesce cross-thread notifications into one loop wake, never a queue."""
    def __init__(self, loop):
        self.loop = loop
        self.event = asyncio.Event()
        self.lock = Lock()
        self.queued = False

    def notify(self):
        with self.lock:
            if not self.queued:
                self.queued = True
                self.loop.call_soon_threadsafe(self._wake)

    def _wake(self):
        with self.lock:
            self.queued = False
        self.event.set()


def semantic_records(records):
    return [{key: record[key] for key in
             ("id", "value", "validity", "source", "producer", "provenance")}
            for record in records]


class StateConnections:
    """One instance in the single Backend event loop; admission has no await."""

    def __init__(self) -> None:
        # Never publish or log these opaque session keys. None = local Preview.
        self._active: dict[str | None, str] = {}
        self._ready: dict[str | None, str] = {}
        # Coalesce simultaneous Gateway calls only while in flight. Gateway owns
        # cached data. A disconnected/slow waiter cannot create extra read jobs.
        self._reads: dict[str, asyncio.Task] = {}
        self.control_lost = None

    @property
    def active_count(self) -> int:
        return len(self._active)

    def synchronized(self, token: str, stream: str) -> bool:
        return self._active.get(token) == stream and self._ready.get(token) == stream

    def _read(self, gateway: DataGateway, group: str) -> asyncio.Task:
        task = self._reads.get(group)
        if task is None:
            task = asyncio.create_task(asyncio.to_thread(gateway.snapshot, group))
            self._reads[group] = task

            def finished(done: asyncio.Task) -> None:
                if self._reads.get(group) is done:
                    self._reads.pop(group)
                if not done.cancelled():
                    done.exception()  # Retrieve even if every waiter disconnected.

            task.add_done_callback(finished)
        return task

    @staticmethod
    def _authorized(socket: WebSocket, access: PreviewAccess) -> bool:
        return not access.origin or state_allowed(access.role(socket))

    @staticmethod
    async def _close(socket: WebSocket, code: int) -> None:
        try:
            await asyncio.wait_for(socket.close(code=code), IO_TIMEOUT_SECONDS)
        except (WebSocketDisconnect, OSError, RuntimeError, TimeoutError):
            pass

    async def serve(self, socket: WebSocket, access: PreviewAccess,
                    gateway_provider: Callable[[], DataGateway]) -> None:
        if not access.allows_state_socket(socket) or not self._authorized(socket, access):
            await self._close(socket, 1008)
            return
        role = access.role(socket) if access.origin else None
        key = socket.cookies.get(COOKIE, "") if access.origin else None
        if key in self._active or len(self._active) >= MAX_STATE_CONNECTIONS:
            await self._close(socket, 1013)
            return
        stream_id = uuid4().hex
        self._active[key] = stream_id
        receive: asyncio.Task | None = None
        pending: dict[str, tuple[ActiveSubscription, asyncio.Task, float]] = {}
        watches = {}
        wakes = {}
        dirty = set()
        loop = asyncio.get_running_loop()
        sequence = 0
        last_sent = loop.time()
        requests = StateRequestWindow()
        close_code = 1008
        reason = "authorization_or_protocol_fence"
        peer_close = None
        last_received = None

        async def send(kind: str, payload: dict) -> bool:
            nonlocal sequence, last_sent
            if not self._authorized(socket, access):
                return False
            text = encode_message(kind, payload, stream_id=stream_id, seq=sequence + 1)
            await asyncio.wait_for(socket.send_text(text), IO_TIMEOUT_SECONDS)
            sequence += 1
            last_sent = loop.time()
            return True

        try:
            gateway = await asyncio.to_thread(gateway_provider)
            groups = registry_view(gateway.registry_payload(), role)["groups"]
            plan = SubscriptionPlan(groups)
            required = {group["id"] for group in groups}
            live = {group["id"] for group in groups if group["mode"] != "STATIC"}
            event_groups = {group["id"] for group in groups if group["mode"] == "ON_CHANGE"}
            settled: set[str] = set()

            def settle(group: str) -> None:
                settled.add(group)
                if settled == required:
                    self._ready[key] = stream_id
            if not self._authorized(socket, access):
                await self._close(socket, 1008)
                return
            await asyncio.wait_for(socket.accept(), IO_TIMEOUT_SECONDS)
            if not await send("state.hello", {
                "robot_id": None,
                "boot_id": read_boot_id(),
                "preview_generation": scoped_generation(gateway.generation, role),
                "registry_revision": gateway.registry.revision,
                "mode": "DEVELOPMENT",
                "hardware_dispatch": False,
            }):
                await self._close(socket, 1008)
                return

            for group in event_groups:
                wake = ChangeWake(loop)
                watches[group] = (wake, gateway.watch(group, wake.notify))
                wakes[group] = asyncio.create_task(wake.event.wait())
            receive = asyncio.create_task(socket.receive())
            while self._authorized(socket, access):
                now = loop.time()
                due = plan.next_due(pending)
                while due is not None and due[1].due_at <= now:
                    group, entry = due
                    pending[group] = (entry, self._read(gateway, group), now + SAMPLE_WAIT_SECONDS)
                    due = plan.next_due(pending)

                waiters = {receive, *wakes.values(), *(item[1] for item in pending.values())}
                timeout = min(SESSION_CHECK_SECONDS, max(0, last_sent + HEARTBEAT_SECONDS - now))
                if pending:
                    timeout = min(timeout, *(max(0, item[2] - now) for item in pending.values()))
                if due is not None:
                    timeout = min(timeout, max(0, due[1].due_at - now))
                done, _ = await asyncio.wait(waiters, timeout=timeout,
                                             return_when=asyncio.FIRST_COMPLETED)
                if not self._authorized(socket, access):
                    break

                # Requests before a ready publication: unsubscribe ACK is a
                # hard boundary. In-flight data never resurrects an old entry.
                if receive in done:
                    message = receive.result()
                    last_received = loop.time()
                    if message["type"] == "websocket.disconnect":
                        reason, peer_close = "peer_disconnect", message.get("code")
                        return
                    fatal = False
                    request_id = None
                    try:
                        requests.admit(loop.time())
                        raw = decode_message(message.get("text"), allowed_types=STATE_CLIENT_TYPES)
                        if raw["stream_id"] != stream_id:
                            raise ProtocolError(ErrorCode.INVALID_MESSAGE)
                    except ProtocolError as error:
                        kind, payload = "state.error", error_body(error.code)
                        fatal = True
                        reason = "protocol_" + error.code.value
                        if error.code == ErrorCode.MESSAGE_TOO_LARGE:
                            close_code = 1009
                    else:
                        candidate = raw["payload"].get("request_id")
                        if valid_id(candidate):
                            request_id = candidate
                        try:
                            if raw["type"] == "state.resync":
                                plan.resync(raw["payload"], now=loop.time())
                                kind = None  # Correlated group Snapshot/error is the response.
                            else:
                                payload = plan.change(raw["type"], raw["payload"], now=loop.time())
                                kind = "state.subscription"
                        except ProtocolError as error:
                            kind, payload = "state.error", error_body(error.code, request_id)
                    if (kind is not None and not await send(kind, payload)) or fatal:
                        break
                    receive = asyncio.create_task(socket.receive())

                for group, (entry, task, deadline) in list(pending.items()):
                    if not plan.is_current(group, entry):
                        del pending[group]
                    elif task.done() or loop.time() >= deadline:
                        del pending[group]
                        entry.attempted(loop.time())
                        resync_id = entry.resync_request_id
                        # A timed-out read can finish only in the shared bounded
                        # in-flight slot; never cancel or spawn replacements over it.
                        try:
                            if not task.done():
                                raise DataUnavailable("Preview sample wait expired")
                            body = task.result()
                            sample_sequence = body.get("sample_sequence")
                            if (body.get("group") != group
                                    or body.get("preview_generation") != gateway.generation
                                    or body.get("registry_revision") != gateway.registry.revision
                                    or not positive_integer(sample_sequence)):
                                raise DataUnavailable("Inconsistent Preview sample")
                            newer = sample_sequence > entry.sample_sequence
                            if resync_id is not None and not newer and (
                                    sample_sequence < entry.sample_sequence or entry.error is not None):
                                raise DataUnavailable("Resync cannot recover from an old sample")
                            if newer or resync_id is not None:
                                kind = "state.snapshot" if entry.snapshot_required or entry.sample_sequence == 0 else "state.delta"
                                view = snapshot_view(body, role)
                                payload = view if resync_id is None else {**view, "request_id": resync_id}
                                semantic = semantic_records(view["records"])
                                receipts = {r["id"]: (r["received_time"], r["measurement_time"])
                                            for r in view["records"]}
                                if (group in event_groups and kind == "state.delta" and entry.error is None
                                        and entry.semantic == semantic
                                        and entry.receipts is not None
                                        and any(entry.receipts.get(key) != value for key, value in receipts.items())
                                        and all(record["source"] == "LIVE" for record in view["records"])):
                                    # Independent producer liveness evidence, not a repeated state value.
                                    # An unchanged invalid field stays invalid; unchanged receipts
                                    # must not extend other fields' freshness at the consumer.
                                    kind = "state.event"
                                    payload = {**view, "event": "SOURCE_FRESHNESS", "records": [
                                        {key: record[key] for key in ("id", "measurement_time", "received_time",
                                            "publication_time", "age_ms", "received_age_ms")}
                                        for record in view["records"]]}
                                if not await send(kind, payload):
                                    await self._close(socket, close_code)
                                    return
                                entry.semantic = semantic
                                entry.receipts = receipts
                                if kind == "state.snapshot":
                                    settle(group)
                                entry.sample_sequence = sample_sequence
                                entry.error = None
                                entry.snapshot_required = False
                                entry.resync_request_id = None
                        except (DataUnavailable, UnknownGroup, ProtocolError) as error:
                            code = (error.code if isinstance(error, ProtocolError) else
                                    ErrorCode.UNKNOWN_DATA_GROUP if isinstance(error, UnknownGroup) else
                                    ErrorCode.DATA_UNAVAILABLE)
                            if entry.error != code or resync_id is not None:
                                if not await send("state.error", {**error_body(code, resync_id), "group": group}):
                                    await self._close(socket, close_code)
                                    return
                                entry.error = code
                                if group in live:
                                    settle(group)
                            # This correlated attempt has ended; periodic
                            # recovery still owes a Snapshot with a newer sample.
                            entry.resync_request_id = None

                for group, task in list(wakes.items()):
                    if task.done():
                        wake, _ = watches[group]
                        wake.event.clear()
                        wakes[group] = asyncio.create_task(wake.event.wait())
                        dirty.add(group)
                for group in list(dirty):
                    if group not in pending:
                        plan.changed(group, loop.time())
                        dirty.remove(group)

                # Prefer eligible ACK/data/error. An idle heartbeat uses the
                # same ordered sender, including while a source read is pending.
                # It says nothing about telemetry freshness or robot readiness.
                if loop.time() - last_sent >= HEARTBEAT_SECONDS:
                    if not await send("state.heartbeat", {}):
                        break
            await self._close(socket, close_code)
        except (DataUnavailable, ProtocolError, TimeoutError) as error:
            reason, close_code = type(error).__name__, 1011
            # TimeoutError is an OSError subclass: attempt a bounded close
            # before the ordinary disconnect handler.
            await self._close(socket, 1011)
        except (WebSocketDisconnect, OSError) as error:
            reason = type(error).__name__
            peer_close = getattr(error, "code", None)
        finally:
            now = loop.time()
            LOG.warning("STATE_LINK_END reason=%s local_code=%s peer_code=%s tx_age_ms=%s rx_age_ms=%s sequence=%s",
                        reason, close_code, peer_close if type(peer_close) is int else None,
                        int((now-last_sent)*1000), None if last_received is None else int((now-last_received)*1000), sequence)
            try:
                for _, remove in watches.values():
                    remove()
                tasks = [*wakes.values(), *([receive] if receive is not None else [])]
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
            finally:
                self._ready.pop(key, None)
                self._active.pop(key, None)
                if self.control_lost is not None and key is not None:
                    await self.control_lost(key, stream_id, access)
