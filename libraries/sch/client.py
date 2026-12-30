"""Supervised logical SCH clients. No physical commands or local lease owner.

The supervisor has a separate Linux capability from the Web adapter. Only
it may activate/retire, after confirming the old adapter process is stopped.
Neither client automatically repeats a mutating request or changes generation.
"""
import asyncio
from dataclasses import dataclass
from pathlib import Path
from time import monotonic_ns
from uuid import uuid4

import sch_command_v1_pb2 as wire
import ycl_transport_v1_pb2 as transport_wire
from libraries.ycl.protocol import (
    VERSION, ProtocolError, _valid_id, make_request_header, parse_message, validate_reply_header,
)
from libraries.ycl.transport import LocalDealer, LocalSubscriber, SharedAccess

WIRE_LIMIT = 8192
RPC_MS = 250
COMMAND_REGISTRY_REVISION = 7
PENDING_LIMIT = 8
EVENT_AGE_NS = 1_000_000_000
NOTICE_LIMIT = 512
NOTICE_FRESHNESS_NS = 3_000_000_000


@dataclass(frozen=True)
class AdapterGrant:
    generation: str
    instance: str
    active: bool
    fault: bool


@dataclass(frozen=True)
class OwnershipNotice:
    revision: int
    sequence: int
    published_ns: int
    gap: bool
    capture_revision: int = 0


class OwnershipNoticeCursor:
    """One current grant; notices only wake a correlated query, never authorize."""
    def __init__(self, grant, *, namespace="TEST"):
        if (not grant.active or grant.fault or not _valid_id(grant.generation)
                or not _valid_id(grant.instance) or namespace not in ("TEST", "LIVE")):
            raise ValueError("current SCH adapter grant required")
        self.grant, self.namespace = grant, namespace
        self.last = None

    def ingest(self, data, *, now_ns=None):
        notice = parse_message(wire.OwnershipNotice, data, max_message_bytes=NOTICE_LIMIT)
        if (notice.protocol_version != VERSION or notice.namespace_id != self.namespace
                or notice.sch_generation != self.grant.generation
                or notice.adapter_instance != self.grant.instance or not notice.adapter_active):
            raise ProtocolError("OWNERSHIP_NOTICE_FENCE")
        if not notice.ownership_revision or not notice.publication_sequence or not notice.published_monotonic_ns:
            raise ProtocolError("INVALID_OWNERSHIP_NOTICE")
        previous = self.last
        if previous is not None and notice.publication_sequence <= previous.sequence:
            return None  # duplicate/lower notices cannot renew liveness
        now = monotonic_ns() if now_ns is None else now_ns
        if not 0 <= now - notice.published_monotonic_ns < NOTICE_FRESHNESS_NS:
            raise ProtocolError("OWNERSHIP_NOTICE_STALE")
        if previous is not None and (notice.ownership_revision < previous.revision
                                    or notice.capture_revision < previous.capture_revision
                                    or notice.published_monotonic_ns < previous.published_ns):
            raise ProtocolError("INVALID_OWNERSHIP_NOTICE_ORDER")
        value = OwnershipNotice(
            notice.ownership_revision, notice.publication_sequence, notice.published_monotonic_ns,
            previous is not None and notice.publication_sequence != previous.sequence + 1,
            notice.capture_revision)
        self.last = value
        return value


class OwnershipNoticeReader:
    """Single-thread YCL SUB using exactly the existing Web capability."""
    def __init__(self, command_path, grant, access, *, namespace="TEST"):
        self.cursor = OwnershipNoticeCursor(grant, namespace=namespace)
        self._subscriber = LocalSubscriber(Path(command_path).with_name("ownership.sock"), access=access)

    def receive(self, timeout_ms=1000):
        data = self._subscriber.receive(timeout_ms)
        return None if data is None else self.cursor.ingest(data)

    def close(self):
        self._subscriber.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


class _Peer:
    def __init__(self, path, source, access, *, namespace="TEST"):
        if not isinstance(access, SharedAccess) or not _valid_id(source):
            raise ValueError("explicit SCH capability and instance required")
        if namespace not in ("TEST", "LIVE"):
            raise ValueError("explicit SCH namespace required")
        self.namespace = namespace
        self.path, self.source, self.access = Path(path), source, access

    def request(self, field, payload, generation):
        req = wire.Request()
        req.header.CopyFrom(make_request_header(self.source, RPC_MS, expected_generation=generation))
        getattr(req, field).CopyFrom(payload)
        return req

    def exchange(self, field, payload, reply_field, generation, *, deadline_ns=None):
        req = self.request(field, payload, generation)
        timeout_ms = RPC_MS
        if deadline_ns is not None:
            remaining = deadline_ns - monotonic_ns()
            if not 0 < remaining <= 100_000_000:
                raise ProtocolError("DEADLINE_EXPIRED")
            req.header.deadline_monotonic_ns = deadline_ns
            timeout_ms = min(RPC_MS, (remaining + 999_999) // 1_000_000)
        # One complete exchange per socket, on its creating thread. A timeout
        # leaves no outstanding reply on the next (status-only) exchange.
        with LocalDealer(self.path, access=self.access) as dealer:
            reply = parse_message(wire.Reply, dealer.exchange(req.SerializeToString(), timeout_ms),
                                  max_message_bytes=WIRE_LIMIT)
        if not reply.HasField("header"):
            raise ProtocolError("MISSING_HEADER")
        validate_reply_header(reply.header, req.header)
        if reply.header.result != transport_wire.OK:
            raise ProtocolError(reply.error_code or transport_wire.ResultCode.Name(reply.header.result))
        if (reply.namespace_id != self.namespace or reply.error_code or
                reply.WhichOneof("payload") != reply_field):
            raise ProtocolError("INVALID_SCH_REPLY")
        return reply


class LifecycleClient:
    """Trusted supervisor only. A timeout is resolved by explicit status, not retry."""
    def __init__(self, path, source, access, *, namespace="TEST"):
        self._peer = _Peer(path, source, access, namespace=namespace)

    def _call(self, action, previous=None, generation=None):
        expected = "" if previous is None else previous.instance
        r = self._peer.exchange("adapter_lifecycle",
            wire.AdapterLifecycle(action=action, expected_adapter_instance=expected),
            "adapter_status", previous.generation if previous else generation)
        s = r.adapter_status
        if (s.adapter_instance and not _valid_id(s.adapter_instance)
                or s.active and not s.adapter_instance or s.adapter_fault and not s.active):
            raise ProtocolError("INVALID_ADAPTER_STATUS")
        result = AdapterGrant(r.header.worker_generation, s.adapter_instance,
                              s.active, s.adapter_fault)
        if previous is not None:
            if action == wire.ADAPTER_ACTIVATE:
                if not result.active or result.fault or result.instance == previous.instance:
                    raise ProtocolError("INVALID_ACTIVATION")
            elif result.active or result.instance != previous.instance:
                raise ProtocolError("INVALID_RETIREMENT")
        return result

    def status(self, generation=None):
        return self._call(wire.ADAPTER_STATUS, generation=generation)

    def activate(self, previous):
        if previous.active:
            raise ValueError("retire former process first")
        return self._call(wire.ADAPTER_ACTIVATE, previous)

    def retire(self, previous):
        if not previous.active:
            raise ValueError("no active adapter")
        return self._call(wire.ADAPTER_RETIRE, previous)


@dataclass(frozen=True)
class SafetyGrant:
    generation: str
    instance: str
    active: bool


class SafetyLifecycleClient:
    """Same trusted supervisor channel; no mutation retry or generation adoption."""
    def __init__(self, path, source, access, *, namespace="TEST"):
        self._peer = _Peer(path, source, access, namespace=namespace)

    def _call(self, action, previous=None, generation=None):
        r = self._peer.exchange("safety_lifecycle",
            wire.SafetyLifecycle(action=action,
                                 expected_instance=previous.instance if previous else ""),
            "safety_status", previous.generation if previous else generation)
        s = r.safety_status
        if (s.instance and not _valid_id(s.instance)) or (s.active and not s.instance):
            raise ProtocolError("INVALID_SSM_STATUS")
        result = SafetyGrant(r.header.worker_generation, s.instance, s.active)
        if previous is not None:
            if action == wire.ADAPTER_ACTIVATE:
                if not result.active or result.instance == previous.instance:
                    raise ProtocolError("INVALID_SSM_ACTIVATION")
            elif result.active or result.instance != previous.instance:
                raise ProtocolError("INVALID_SSM_RETIREMENT")
        return result

    def status(self, generation=None):
        return self._call(wire.ADAPTER_STATUS, generation=generation)

    def activate(self, previous):
        if previous.active:
            raise ValueError("retire former SSM first")
        return self._call(wire.ADAPTER_ACTIVATE, previous)

    def retire(self, previous):
        if not previous.active:
            raise ValueError("no active SSM")
        return self._call(wire.ADAPTER_RETIRE, previous)


@dataclass(frozen=True)
class LogicGrant:
    generation: str
    instance: str
    active: bool
    ready: bool


class LogicLifecycleClient:
    """Trusted supervisor for the real Robot Logic process, not a command client."""
    def __init__(self, path, source, access):
        self._peer = _Peer(path, source, access, namespace="LIVE")

    def _call(self, action, previous=None, generation=None):
        reply = self._peer.exchange("logic_lifecycle",
            wire.LogicLifecycle(action=action, expected_instance=previous.instance if previous else ""),
            "logic_status", previous.generation if previous else generation)
        status = reply.logic_status
        if ((status.instance and not _valid_id(status.instance)) or
                (status.active and not status.instance) or (status.ready and not status.active)):
            raise ProtocolError("INVALID_LOGIC_STATUS")
        result = LogicGrant(reply.header.worker_generation, status.instance, status.active, status.ready)
        if previous is not None:
            if action == wire.ADAPTER_ACTIVATE:
                if not result.active or result.ready or result.instance == previous.instance:
                    raise ProtocolError("INVALID_LOGIC_ACTIVATION")
            elif result.active or result.ready or result.instance != previous.instance:
                raise ProtocolError("INVALID_LOGIC_RETIREMENT")
        return result

    def status(self, generation=None):
        return self._call(wire.ADAPTER_STATUS, generation=generation)

    def activate(self, previous):
        if previous.active:
            raise ValueError("retire former Robot Logic process first")
        return self._call(wire.ADAPTER_ACTIVATE, previous)

    def retire(self, previous):
        if not previous.active:
            raise ValueError("no active Robot Logic process")
        return self._call(wire.ADAPTER_RETIRE, previous)


@dataclass(frozen=True)
class EventResult:
    snapshot: wire.OwnershipSnapshot
    reconciled: bool


class AsyncOwnershipClient:
    """One event-loop owner, bounded serialized events, no local authorization.

    A cancelled/overflowed/stale/unconfirmed event may hide a loss or logout:
    retire locally, stop sending events, and require trusted process retirement.
    SCH's own warning/lease/expiry continues independently.
    """
    def __init__(self, path, grant, access, *, namespace="TEST"):
        if not grant.active or grant.fault or not _valid_id(grant.generation):
            raise ValueError("fresh supervisor grant required")
        self._peer = _Peer(path, grant.instance, access, namespace=namespace)
        self._generation = grant.generation
        self._loop = asyncio.get_running_loop()
        self._lock = asyncio.Lock()
        self._pending = 0
        self._motion_inflight = False
        self._sequence = 0
        self._ready = False
        self._failed = False

    @property
    def failed(self):
        return self._failed

    def retire(self):
        """Stop local event admissions; only the supervisor can recover."""
        self._failed = True

    def _admit(self):
        if asyncio.get_running_loop() is not self._loop:
            raise RuntimeError("SCH adapter event-loop ownership")
        if self._failed:
            raise ProtocolError("ADAPTER_RETIRED")
        if self._pending >= PENDING_LIMIT:
            self._failed = True
            raise ProtocolError("ADAPTER_OVERFLOW")
        self._pending += 1

    def _check(self):
        if self._failed:
            raise ProtocolError("ADAPTER_RETIRED")

    async def _rpc(self, field, payload):
        # The synchronous YCL socket is created and destroyed in one executor
        # call. The event loop is not blocked; admission is bounded above.
        r = await asyncio.to_thread(self._peer.exchange, field, payload, "ownership", self._generation)
        self._check()
        v = r.ownership
        if (not _valid_id(v.generation) or v.state not in
                (wire.FREE, wire.HELD, wire.INHIBITED, wire.TRANSFER_PENDING, wire.RESERVED)
                or not v.code or v.adapter_retired):
            raise ProtocolError("INVALID_OR_RETIRED_OWNERSHIP")
        if (v.state == wire.HELD and not _valid_id(v.lease_id)
                or v.state != wire.HELD and v.lease_id
                or v.state in (wire.HELD, wire.RESERVED, wire.TRANSFER_PENDING)
                and (not _valid_id(v.subject_session_id) or not v.deadline_monotonic_ns
                     or v.subject_role not in (wire.INSPECTOR, wire.DEVELOPER))
                or v.logical_authority and (v.state != wire.HELD or v.link_warning or v.protection_active)):
            raise ProtocolError("INVALID_LOGICAL_AUTHORITY")
        return v

    async def _query(self):
        v = await self._rpc("ownership_query", wire.OwnershipQuery())
        if v.code != "OK":
            raise ProtocolError("INVALID_OWNERSHIP_QUERY")
        return v

    async def snapshot(self):
        self._admit()
        try:
            async with self._lock:
                self._check()
                v = await self._query()
                if v.adapter_sequence != self._sequence:
                    raise ProtocolError("ADAPTER_SEQUENCE_MISMATCH")
                self._ready = True
                return v
        except BaseException:
            self._failed = True
            raise
        finally:
            self._pending -= 1

    async def event(self, event):
        # The caller is trusted Web code. Freeze immediately; never replace the
        # observed timestamp after waiting, and never retry with a new sequence.
        self._admit()
        try:
            value = wire.OwnershipEvent()
            value.CopyFrom(event)
            if value.adapter_sequence or not value.observed_monotonic_ns:
                raise ValueError("caller must supply observation, not sequence")
            async with self._lock:
                self._check()
                if not self._ready or not 0 <= monotonic_ns() - value.observed_monotonic_ns < EVENT_AGE_NS:
                    raise ProtocolError("ADAPTER_NOT_READY_OR_STALE_EVENT")
                value.adapter_sequence = self._sequence + 1
                reconciled = False
                try:
                    v = await self._rpc("ownership_event", value)
                except Exception:
                    # Only one status exchange, same generation and instance.
                    # If not consumed, the event is never resent.
                    self._check()
                    v = await self._query()
                    reconciled = True
                if (v.adapter_sequence != value.adapter_sequence or not v.last_event_code
                        or not reconciled and v.code != v.last_event_code):
                    raise ProtocolError("UNCONFIRMED_ADAPTER_EVENT")
                self._sequence = value.adapter_sequence
                if reconciled:
                    v.code = v.last_event_code
                return EventResult(v, reconciled)
        except BaseException:
            self._failed = True
            raise
        finally:
            self._pending -= 1

    async def motion(self, session_id, credential, pair, context, gesture, sequence, issued, deadline, axes):
        """One independent bounded RPC on the existing CMD endpoint.
        Motion does not mutate adapter event sequence. SCH checks the current
        source and lease for every request; ownership events need not wait for
        motion receipts on the adapter event lock.
        """
        if asyncio.get_running_loop() is not self._loop:
            raise RuntimeError("SCH adapter event-loop ownership")
        if self._peer.namespace not in ("TEST", "LIVE") or len(pair)!=2 or len(context)!=2 or not all(_valid_id(x) for x in
                (session_id, credential, *pair, *context)):
            return "MOTION_UNAVAILABLE"
        if not self._ready or self._failed:
            return "MOTION_UNAVAILABLE"
        if not 0 < issued <= monotonic_ns() < deadline or deadline-issued > 100_000_000:
            return "MOTION_TIME_FENCE"
        if self._motion_inflight:
            return "MOTION_BUSY"
        self._motion_inflight = True
        try:
            self._check()
            if monotonic_ns() >= deadline:
                return "MOTION_TIME_FENCE"
            value = wire.MotionInput(
                context=wire.Context(session_id=session_id, lease_id=context[1], epoch=context[0]),
                credential_epoch=credential, state_stream_id=pair[0], control_stream_id=pair[1],
                gesture=gesture, issued_monotonic_ns=issued)
            if axes is None:
                value.release.sequence = sequence
            else:
                value.axes.sequence = sequence
                value.axes.drive, value.axes.slide, value.axes.turn = axes
            r = await asyncio.to_thread(self._peer.exchange, "motion_input", value,
                "motion_input_receipt", self._generation, deadline_ns=deadline)
            self._check()
            if monotonic_ns() >= deadline:
                return "MOTION_UNCONFIRMED"
            code = r.motion_input_receipt.code
            return code if code in ("ADMITTED","MOTION_DENIED","MOTION_CONTEXT_FENCE",
                "MOTION_TIME_FENCE","INVALID_MOTION_RELEASE","INVALID_MOTION_SEQUENCE",
                "INVALID_MOTION_AXES") else "MOTION_UNCONFIRMED"
        except asyncio.CancelledError:
            # to_thread may still be completing an immutable request; never
            # reuse the adapter after an externally cancelled exchange.
            self.retire()
            raise
        except ProtocolError as error:
            if error.code == "MOTION_NOT_CONFIGURED":
                return error.code
            if error.code == "DEADLINE_EXPIRED":
                return "MOTION_TIME_FENCE"
            return "MOTION_UNCONFIRMED"
        except Exception:
            return "MOTION_UNCONFIRMED"
        finally:
            self._motion_inflight = False

    async def reset_motion_fault(self, session_id, credential, pair, context, request_id):
        """One explicit, bounded recovery request. No retry or readiness claim."""
        from vision.capture_authority import sch_request_id
        if asyncio.get_running_loop() is not self._loop:
            raise RuntimeError("SCH adapter event-loop ownership")
        if (self._peer.namespace!="LIVE" or not sch_request_id(request_id) or
                len(pair)!=2 or len(context)!=2 or not all(_valid_id(x) for x in
                    (session_id, credential, *pair, *context))):
            raise ValueError("Invalid motion fault reset")
        generation, deadline, _ = request_id.split(":")
        if generation!=self._generation:
            return "GENERATION_CHANGED"
        deadline=int(deadline)
        now=monotonic_ns()
        if not now<deadline<=now+3_000_000_000:
            return "MOTION_TIME_FENCE"
        if not self._ready or self._failed:
            return "MOTION_UNAVAILABLE"
        if self._motion_inflight:
            return "MOTION_BUSY"
        self._motion_inflight=True
        try:
            self._check()
            # Preserve the terminal deadline and the existing 100 ms native
            # exchange limit. Never create a motion credit from this request.
            deadline=min(deadline,monotonic_ns()+100_000_000)
            if monotonic_ns()>=deadline:
                return "MOTION_TIME_FENCE"
            value=wire.MotionFaultReset(
                context=wire.Context(session_id=session_id,lease_id=context[1],epoch=context[0]),
                credential_epoch=credential,state_stream_id=pair[0],control_stream_id=pair[1])
            r=await asyncio.to_thread(self._peer.exchange,"motion_fault_reset",value,
                "motion_fault_reset_receipt",self._generation,deadline_ns=deadline)
            self._check()
            if monotonic_ns()>=deadline:
                return "MOTION_UNCONFIRMED"
            code=r.motion_fault_reset_receipt.code
            return code if code in ("ADMITTED","MOTION_CONTEXT_FENCE","MOTION_RESET_NOT_READY") else "MOTION_UNCONFIRMED"
        except asyncio.CancelledError:
            self.retire()
            raise
        except ProtocolError as error:
            if error.code=="MOTION_NOT_CONFIGURED":
                return error.code
            if error.code=="DEADLINE_EXPIRED":
                return "MOTION_TIME_FENCE"
            return "MOTION_UNCONFIRMED"
        except Exception:
            return "MOTION_UNCONFIRMED"
        finally:
            self._motion_inflight=False

    async def select_motion_speed(self, session_id, credential, pair, context, request_id, revision, percent):
        """One stopped-IDLE configuration request, no retry and no local grant."""
        from vision.capture_authority import sch_request_id
        if (self._peer.namespace!="LIVE" or not sch_request_id(request_id) or
                len(pair)!=2 or len(context)!=2 or not all(_valid_id(x) for x in
                    (session_id, credential, *pair, *context)) or
                type(revision) is not int or not 1<=revision<=9007199254740991 or
                type(percent) is not int or percent not in (25,50,75,100)):
            raise ValueError("Invalid motion speed selection")
        generation, deadline, _ = request_id.split(":")
        if generation!=self._generation:
            return "GENERATION_CHANGED"
        deadline=int(deadline)
        now=monotonic_ns()
        if not now<deadline<=now+3_000_000_000:
            return "MOTION_TIME_FENCE"
        if not self._ready or self._failed:
            return "MOTION_UNAVAILABLE"
        if self._pending or self._lock.locked():
            return "MOTION_BUSY"
        self._admit()
        try:
            async with self._lock:
                self._check()
                # Never extend the terminal deadline. The existing bounded
                # explicit-deadline exchange also limits local dispatch to 100 ms.
                deadline=min(deadline,monotonic_ns()+100_000_000)
                if monotonic_ns()>=deadline:
                    return "MOTION_TIME_FENCE"
                value=wire.MotionSpeedSelect(
                    context=wire.Context(session_id=session_id,lease_id=context[1],epoch=context[0]),
                    credential_epoch=credential,state_stream_id=pair[0],control_stream_id=pair[1],
                    expected_revision=revision,max_speed_percent=percent)
                try:
                    r=await asyncio.to_thread(self._peer.exchange,"motion_speed_select",value,
                        "motion_speed_receipt",self._generation,deadline_ns=deadline)
                    self._check()
                    if monotonic_ns()>=deadline:
                        return "MOTION_UNCONFIRMED"
                    code=r.motion_speed_receipt.code
                    return code if code in ("OK","MOTION_CONTEXT_FENCE","MOTION_SPEED_NOT_READY",
                        "MOTION_SPEED_REVISION_CHANGED","INVALID_MOTION_SPEED",
                        "MOTION_SPEED_REVISION_EXHAUSTED") else "MOTION_UNCONFIRMED"
                except ProtocolError as error:
                    if error.code=="MOTION_NOT_CONFIGURED":
                        return error.code
                    if error.code=="DEADLINE_EXPIRED":
                        return "MOTION_TIME_FENCE"
                    return "MOTION_UNCONFIRMED"
                except Exception:
                    return "MOTION_UNCONFIRMED"
        finally:
            self._pending-=1

    async def select_mode(self, session_id, generation, lease_id, mode, revision, logic_instance):
        """One logical submission, bound to current SCH ownership and SDH revision.

        An unconfirmed reply is never replayed. The caller observes completion via
        the published Robot Logic state, not the admission receipt.
        """
        if self._peer.namespace != "LIVE" or mode not in ("MAN", "AUTO"):
            raise ValueError("Operational mode selection required")
        if not all(_valid_id(x) for x in (session_id, generation, lease_id, logic_instance)):
            raise ValueError("Invalid program identity")
        if type(revision) is not int or not 1 <= revision <= 9007199254740991:
            raise ValueError("Invalid program revision")
        self._admit()
        try:
            async with self._lock:
                self._check()
                v = await self._query()
                if v.adapter_sequence != self._sequence:
                    self._failed = True
                    raise ProtocolError("ADAPTER_SEQUENCE_MISMATCH")
                if (not v.logical_authority or
                        v.subject_session_id != session_id or v.generation != generation or
                        v.lease_id != lease_id):
                    return "AUTHORITY_DENIED"
                action = wire.SELECT_MAN if mode == "MAN" else wire.SELECT_AUTO
                deadline = monotonic_ns()+2_000_000_000
                request_id = f"{self._generation}:{deadline}:{uuid4()}"
                submit = wire.Submit(request_id=request_id, command_id="program.transition",
                    context=wire.Context(session_id=session_id, lease_id=lease_id, epoch=generation),
                    program=wire.ProgramTransition(action=action, expected_revision=revision,
                                                   expected_logic_instance=logic_instance),
                    start_by_monotonic_ns=deadline, registry_revision=COMMAND_REGISTRY_REVISION)
                try:
                    reply = await asyncio.to_thread(self._peer.exchange, "submit", submit, "result", self._generation)
                    self._check()
                    result = reply.result
                    if result.code != "OK":
                        return "REJECTED"
                    if (not result.HasField("operation") or result.operation.request_id != request_id
                            or not result.operation.operational_logic
                            or result.operation.command_id != "program.transition"
                            or result.operation.program != submit.program
                            or result.operation.state != wire.QUEUED):
                        return "UNCONFIRMED"
                    return "ADMITTED"
                except Exception:
                    return "UNCONFIRMED"  # no retry, state comes from SDH
        finally:
            self._pending -= 1

    async def capture(self, session_id, generation, lease_id, request_id,
                      camera_id="CAM01", preset_id="L09_DIAGNOSTIC", preset_revision=1):
        """One diagnostic admission, using the caller's immutable Request ID."""
        from vision.capture_authority import sch_request_id
        if not sch_request_id(request_id) or self._peer.namespace!="LIVE":
            raise ValueError("Invalid live capture")
        if request_id.split(":")[0]!=self._generation:
            return capture_unknown(request_id, "GENERATION_CHANGED")
        if not all(_valid_id(x) for x in (session_id,generation,lease_id)):
            raise ValueError("Invalid control identity")
        self._admit()
        try:
            async with self._lock:
                self._check()
                v=await self._query()
                if v.adapter_sequence!=self._sequence:
                    self._failed=True
                    raise ProtocolError("ADAPTER_SEQUENCE_MISMATCH")
                if not v.logical_authority or (v.subject_session_id,v.generation,v.lease_id)!=(session_id,generation,lease_id):
                    return {"request_id":request_id,"namespace":"LIVE","state":"REJECTED","error_code":"AUTHORITY_DENIED"}
                submit=wire.Submit(request_id=request_id,command_id="camera.capture",
                    context=wire.Context(session_id=session_id,lease_id=lease_id,epoch=generation),
                    capture=wire.Capture(camera_id=camera_id,preset_id=preset_id,preset_revision=preset_revision),
                    start_by_monotonic_ns=int(request_id.split(":")[1]),registry_revision=COMMAND_REGISTRY_REVISION)
                try:
                    r=await asyncio.to_thread(self._peer.exchange,"submit",submit,"result",self._generation)
                    self._check()
                    return capture_public(r.result,self._generation,request_id)
                except Exception:
                    return capture_unknown(request_id)
        finally:
            self._pending-=1

    async def network(self, session_id, generation, lease_id, request_id, confirm, value, revision):
        from vision.capture_authority import sch_request_id
        if (self._peer.namespace!="LIVE" or not sch_request_id(request_id)
                or request_id.split(":")[0]!=self._generation
                or not all(_valid_id(x) for x in (session_id,generation,lease_id))):
            return "NETWORK_AUTHORITY_DENIED"
        self._admit()
        try:
            async with self._lock:
                self._check()
                v=await self._query()
                if v.adapter_sequence!=self._sequence:
                    self._failed=True
                    raise ProtocolError("ADAPTER_SEQUENCE_MISMATCH")
                if (not v.logical_authority or v.subject_role!=wire.DEVELOPER or
                    (v.subject_session_id,v.generation,v.lease_id)!=(session_id,generation,lease_id)):
                    return "NETWORK_AUTHORITY_DENIED"
                submit=wire.Submit(request_id=request_id,command_id="network.profile",
                    context=wire.Context(session_id=session_id,lease_id=lease_id,epoch=generation),
                    network=wire.NetworkMaintenanceRequest(action=wire.NetworkMaintenanceRequest.CONFIRM if confirm else wire.NetworkMaintenanceRequest.SWITCH,value=value,status_revision=revision),
                    start_by_monotonic_ns=int(request_id.split(":")[1]),registry_revision=COMMAND_REGISTRY_REVISION)
                try:
                    r=await asyncio.to_thread(self._peer.exchange,"submit",submit,"result",self._generation)
                    self._check()
                    result=r.result
                    if result.HasField("operation") or any((result.test_permit_until_monotonic_ns,
                        result.logical_permit_until_monotonic_ns,result.capture_prepare_until_monotonic_ns,
                        result.capture_exposure_until_monotonic_ns,result.configuration_permit_until_monotonic_ns)):
                        raise ProtocolError("NETWORK_RESULT_DOMAIN")
                    if result.code not in ("NETWORK_ACCEPTED","NETWORK_AUTHORITY_DENIED","NETWORK_BUSY",
                        "NETWORK_STATUS_CHANGED","NETWORK_PHASE_OR_TARGET","NETWORK_FENCE_FAILED",
                        "NETWORK_NOT_STARTED","NETWORK_NOT_READY","NETWORK_OUTCOME_UNKNOWN"):
                        raise ProtocolError("NETWORK_RESULT_CODE")
                    return result.code
                except Exception:
                    return "NETWORK_OUTCOME_UNKNOWN"
        finally:
            self._pending-=1

    async def power(self, session_id, generation, lease_id, request_id, action):
        from vision.capture_authority import sch_request_id
        if not sch_request_id(request_id) or self._peer.namespace!="LIVE" or action not in ("SHUTDOWN","REBOOT"):
            raise ValueError("Invalid live power request")
        base={"request_id":request_id,"namespace":"LIVE","action":action}
        if request_id.split(":")[0]!=self._generation:
            return {**base,"state":"OUTCOME_UNKNOWN","reason":"GENERATION_CHANGED"}
        if not all(_valid_id(x) for x in (session_id,generation,lease_id)):
            raise ValueError("Invalid control identity")
        self._admit()
        try:
            async with self._lock:
                self._check()
                v=await self._query()
                if v.adapter_sequence!=self._sequence:
                    self._failed=True
                    raise ProtocolError("ADAPTER_SEQUENCE_MISMATCH")
                if not v.logical_authority or (v.subject_session_id,v.generation,v.lease_id)!=(session_id,generation,lease_id):
                    return {**base,"state":"REJECTED","reason":"AUTHORITY_DENIED"}
                submit=wire.Submit(request_id=request_id,command_id="system.power",
                    context=wire.Context(session_id=session_id,lease_id=lease_id,epoch=generation),
                    power=wire.PowerRequest(action=wire.PowerAction.Value(action)),
                    start_by_monotonic_ns=int(request_id.split(":")[1]),registry_revision=COMMAND_REGISTRY_REVISION)
                try:
                    r=await asyncio.to_thread(self._peer.exchange,"submit",submit,"result",self._generation)
                    self._check()
                    result=r.result
                    if not result.HasField("operation") and result.code and result.code!="OK":
                        return {**base,"state":"REJECTED","reason":result.code}
                    if result.code!="OK" or not result.HasField("operation") or any((
                            result.test_permit_until_monotonic_ns,result.logical_permit_until_monotonic_ns,
                            result.capture_prepare_until_monotonic_ns,result.capture_exposure_until_monotonic_ns,
                            result.configuration_permit_until_monotonic_ns)):
                        raise ProtocolError("POWER_RESULT_DOMAIN")
                    view=power_public(result.operation)
                    if view["request_id"]!=request_id or view["action"]!=action:
                        raise ProtocolError("POWER_RESULT_IDENTITY")
                    return view
                except Exception:
                    return {**base,"state":"OUTCOME_UNKNOWN","reason":"SCH_UNCONFIRMED"}
        finally:
            self._pending-=1

    async def configuration(self, session_id, generation, lease_id, request_id,
                            preset_id, preset_revision, expected_revision):
        from vision.capture_authority import sch_request_id
        from vision.capture_profiles import operational_preset
        operational_preset(f"{preset_id}@{preset_revision}")
        if (not sch_request_id(request_id) or self._peer.namespace!="LIVE"
                or type(preset_revision) is not int or type(expected_revision) is not int
                or not 1<=expected_revision<9007199254740991
                or not all(_valid_id(x) for x in (session_id,generation,lease_id))):
            raise ValueError("Invalid live configuration")
        if request_id.split(":")[0]!=self._generation:
            return configuration_unknown(request_id,"GENERATION_CHANGED")
        self._admit()
        try:
            async with self._lock:
                self._check()
                v=await self._query()
                if v.adapter_sequence!=self._sequence:
                    self._failed=True
                    raise ProtocolError("ADAPTER_SEQUENCE_MISMATCH")
                if not v.logical_authority or (v.subject_session_id,v.generation,v.lease_id)!=(session_id,generation,lease_id):
                    return {"request_id":request_id,"state":"REJECTED","reason":"AUTHORITY_DENIED"}
                submit=wire.Submit(request_id=request_id,command_id="vision.preset.select",
                    context=wire.Context(session_id=session_id,lease_id=lease_id,epoch=generation),
                    configuration=wire.ConfigurationSelection(preset_id=preset_id,preset_revision=preset_revision,
                        expected_revision=expected_revision),
                    start_by_monotonic_ns=int(request_id.split(":")[1]),registry_revision=COMMAND_REGISTRY_REVISION)
                try:
                    r=await asyncio.to_thread(self._peer.exchange,"submit",submit,"result",self._generation)
                    self._check()
                    return configuration_public(r.result,self._generation,request_id)
                except Exception:
                    return configuration_unknown(request_id)
        finally:
            self._pending-=1

    async def configuration_status(self, request_id):
        from vision.capture_authority import sch_request_id
        if not sch_request_id(request_id) or self._peer.namespace!="LIVE":
            raise ValueError("Invalid configuration lookup")
        if request_id.split(":")[0]!=self._generation:
            return configuration_unknown(request_id,"GENERATION_CHANGED")
        self._admit()
        try:
            async with self._lock:
                self._check()
                try:
                    r=await asyncio.to_thread(self._peer.exchange,"lookup",wire.Lookup(request_id=request_id),
                                             "result",self._generation)
                    self._check()
                    return configuration_public(r.result,self._generation,request_id)
                except Exception:
                    return configuration_unknown(request_id)
        finally:
            self._pending-=1

    async def capture_status(self, request_id):
        from vision.capture_authority import sch_request_id
        if not sch_request_id(request_id) or self._peer.namespace!="LIVE":
            raise ValueError("Invalid live capture lookup")
        if request_id.split(":")[0]!=self._generation:
            return capture_unknown(request_id,"GENERATION_CHANGED")
        self._admit()
        try:
            async with self._lock:
                self._check()
                try:
                    r=await asyncio.to_thread(self._peer.exchange,"lookup",wire.Lookup(request_id=request_id),
                                             "result",self._generation)
                    self._check()
                    return capture_public(r.result,self._generation,request_id)
                except Exception:
                    return capture_unknown(request_id)
        finally:
            self._pending-=1


def power_public(op):
    from vision.capture_authority import sch_request_id
    if (op.command_id!="system.power" or not op.HasField("power") or
            not sch_request_id(op.request_id) or not _valid_id(op.operation_id) or
            op.power.action not in (wire.SHUTDOWN,wire.REBOOT) or
            op.state not in (wire.PREPARING,wire.EXECUTING,wire.COMPLETED,wire.FAILED,wire.UNCERTAIN) or
            (op.state==wire.COMPLETED and op.reason!="OS_REQUEST_ACCEPTED")):
        raise ProtocolError("INVALID_POWER_OPERATION")
    return {"request_id":op.request_id,"namespace":"LIVE","action":wire.PowerAction.Name(op.power.action),
            "state":wire.State.Name(op.state),"reason":op.reason}


def capture_unknown(request_id, code="SCH_UNCONFIRMED"):
    return {"request_id":request_id,"namespace":"LIVE","state":"OUTCOME_UNKNOWN","error_code":code}


def capture_public(result, generation, request_id):
    """Read-only receipt projection. Never export executor permits."""
    if (not result.code or result.test_permit_until_monotonic_ns or
            result.logical_permit_until_monotonic_ns or result.capture_prepare_until_monotonic_ns or
            result.capture_exposure_until_monotonic_ns or result.configuration_permit_until_monotonic_ns):
        raise ProtocolError("CAPTURE_RESULT_DOMAIN")
    view={"request_id":request_id,"namespace":"LIVE"}
    if not result.HasField("operation"):
        if result.code=="OK":
            raise ProtocolError("MISSING_CAPTURE_OPERATION")
        return {**view,"state":"NOT_FOUND" if result.code=="NOT_FOUND" else "REJECTED",
                "error_code":result.code}
    op=CaptureExecutorClient.operation(result,generation,request_id)
    if not op.HasField("capture"):
        raise ProtocolError("CAPTURE_RESULT_DOMAIN")
    view.update(state=wire.State.Name(op.state),operation_id=op.operation_id,
                error_code=None if result.code=="OK" else result.code,
                reason=op.reason,confirmed_unstarted=op.confirmed_unstarted)
    if op.state==wire.COMPLETED:
        r=op.storage_receipt
        if (not op.HasField("storage_receipt") or r.operation_id!=op.storage_operation_id or
                not all(_valid_id(x) for x in (r.operation_id,r.frame_id,r.original_media_id,r.metadata_media_id)) or
                not all((r.original_metadata_revision,r.sidecar_metadata_revision,r.committed_realtime_ns))):
            raise ProtocolError("INVALID_DURABLE_CAPTURE_RECEIPT")
        view["receipt"]={"operation_id":r.operation_id,"frame_id":r.frame_id,
            "original_media_id":r.original_media_id,"metadata_media_id":r.metadata_media_id,
            "original_metadata_revision":r.original_metadata_revision,
            "sidecar_metadata_revision":r.sidecar_metadata_revision,
            "committed_realtime_ns":str(r.committed_realtime_ns)}
    return view


def configuration_unknown(request_id, reason="SCH_UNCONFIRMED"):
    return {"request_id":request_id,"state":"OUTCOME_UNKNOWN","reason":reason}


def configuration_value(value):
    from vision.capture_authority import sch_request_id
    from vision.capture_profiles import operational_preset
    try:
        operational_preset(f"{value.preset_id}@{value.preset_revision}")
    except ValueError as exc:
        raise ProtocolError("INVALID_CONFIGURATION_RECIPE") from exc
    if (not 1<=value.revision<=9007199254740991
            or value.request_id!="PROVISION" and not sch_request_id(value.request_id)):
        raise ProtocolError("INVALID_CONFIGURATION_READBACK")
    return {"preset_id":value.preset_id,"preset_revision":value.preset_revision,
            "revision":value.revision,"request_id":value.request_id}


def configuration_public(result, generation, request_id):
    if (not result.code or any((result.test_permit_until_monotonic_ns,result.logical_permit_until_monotonic_ns,
            result.capture_prepare_until_monotonic_ns,result.capture_exposure_until_monotonic_ns,
            result.configuration_permit_until_monotonic_ns))):
        raise ProtocolError("CONFIGURATION_RESULT_DOMAIN")
    base={"request_id":request_id}
    if not result.HasField("operation"):
        if result.code=="OK":
            raise ProtocolError("MISSING_CONFIGURATION_OPERATION")
        return {**base,"state":"NOT_FOUND" if result.code=="NOT_FOUND" else "REJECTED","reason":result.code}
    op=CaptureExecutorClient.operation(result,generation,request_id)
    if not op.HasField("configuration"):
        raise ProtocolError("CONFIGURATION_RESULT_DOMAIN")
    view={**base,"state":wire.State.Name(op.state),"reason":op.reason}
    if op.HasField("configuration_result"):
        value=configuration_value(op.configuration_result)
        view["active"]={k:value[k] for k in ("preset_id","preset_revision","revision")}
    if op.state==wire.COMPLETED and "active" not in view:
        raise ProtocolError("MISSING_CONFIGURATION_RESULT")
    return view


@dataclass(frozen=True)
class CaptureGrant:
    generation: str
    instance: str
    active: bool


class CaptureLifecycleClient:
    """Root supervisor only. No command authority or automatic replay."""
    def __init__(self, path, source, access):
        self._peer = _Peer(path, source, access, namespace="LIVE")

    def _call(self, action, previous=None, generation=None):
        reply = self._peer.exchange("capture_lifecycle", wire.CaptureLifecycle(
            action=action, expected_instance=previous.instance if previous else ""),
            "capture_status", previous.generation if previous else generation)
        s = reply.capture_status
        if (s.instance and not _valid_id(s.instance)) or (s.active and not s.instance):
            raise ProtocolError("INVALID_VISION_STATUS")
        result = CaptureGrant(reply.header.worker_generation, s.instance, s.active)
        if previous is not None:
            if action == wire.ADAPTER_ACTIVATE:
                if not result.active or result.instance == previous.instance:
                    raise ProtocolError("INVALID_VISION_ACTIVATION")
            elif result.active or result.instance != previous.instance:
                raise ProtocolError("INVALID_VISION_RETIREMENT")
        return result

    def status(self, generation=None):
        return self._call(wire.ADAPTER_STATUS, generation=generation)

    def activate(self, previous):
        if previous.active:
            raise ValueError("retire former Vision owner first")
        return self._call(wire.ADAPTER_ACTIVATE, previous)

    def retire(self, previous):
        if not previous.active:
            raise ValueError("no active Vision owner")
        return self._call(wire.ADAPTER_RETIRE, previous)


class CaptureExecutorClient:
    """Dedicated Vision capability. Every mutation is exactly one exchange; no retries."""
    def __init__(self, path, grant, access):
        if not grant.active or not _valid_id(grant.generation) or not _valid_id(grant.instance):
            raise ValueError("fresh Vision grant required")
        self.grant = grant
        self._peer = _Peer(path, grant.instance, access, namespace="LIVE")

    def observe_configuration(self, active):
        observation=wire.ConfigurationObservation()
        if active is not None:
            configuration_value(active)
            observation.active.CopyFrom(active)
        answer=self._peer.exchange("configuration_observe",observation,"configuration_observation",
                                   self.grant.generation).configuration_observation
        if answer!=observation:
            raise ProtocolError("CONFIGURATION_OBSERVATION_FENCE")

    @staticmethod
    def operation(result, generation, request_id=None, operation_id=None):
        from vision.capture_authority import sch_request_id
        from vision.capture_profiles import operational_preset
        if not result.HasField("operation"):
            raise ProtocolError("MISSING_CAMERA_OPERATION")
        op=result.operation
        if (not sch_request_id(op.request_id) or op.request_id.split(":")[0]!=generation
                or int(op.request_id.split(":")[1])!=op.start_by_monotonic_ns
                or not _valid_id(op.operation_id) or op.operational_logic or op.logical_confirmation
                or op.test_confirmation or op.lane!=wire.NORMAL
                or request_id is not None and op.request_id!=request_id
                or operation_id is not None and op.operation_id!=operation_id):
            raise ProtocolError("CAMERA_OPERATION_FENCE")
        if op.HasField("configuration"):
            q=op.configuration
            try:
                operational_preset(f"{q.preset_id}@{q.preset_revision}")
            except ValueError as exc:
                raise ProtocolError("INVALID_CONFIGURATION_RECIPE") from exc
            if (op.command_id!="vision.preset.select" or op.operational_capture
                    or not op.HasField("configuration_before")
                    or not _valid_id(op.configuration_source)
                    or op.configuration_role not in (wire.INSPECTOR,wire.DEVELOPER)):
                raise ProtocolError("CONFIGURATION_OPERATION_FENCE")
            before=configuration_value(op.configuration_before)
            if before["revision"]!=q.expected_revision:
                raise ProtocolError("CONFIGURATION_REVISION_FENCE")
            if op.HasField("configuration_result"):
                configuration_value(op.configuration_result)
        elif op.HasField("capture"):
            c=op.capture
            try:
                operational_preset(f"{c.preset_id}@{c.preset_revision}")
            except ValueError as exc:
                # The retired diagnostic ID is readable for historical evidence,
                # not an active selection or a new exposure after cutover.
                if (c.preset_id,c.preset_revision)!=("L09_DIAGNOSTIC",1):
                    raise ProtocolError("CAPTURE_PROFILE_FENCE") from exc
            if not op.operational_capture or op.command_id!="camera.capture" or c.camera_id!="CAM01":
                raise ProtocolError("CAPTURE_OPERATION_FENCE")
        else:
            raise ProtocolError("CAMERA_OPERATION_DOMAIN")
        return op

    def call(self, field, payload):
        r=self._peer.exchange(field,payload,"result",self.grant.generation).result
        prep,expose,config=(r.capture_prepare_until_monotonic_ns,r.capture_exposure_until_monotonic_ns,
                            r.configuration_permit_until_monotonic_ns)
        if (not r.code or r.test_permit_until_monotonic_ns or r.logical_permit_until_monotonic_ns
                or sum(bool(x) for x in (prep,expose,config))>1
                or any((prep,expose,config)) and (r.replay or r.code!="OK")
                or prep and field!="capture_prepare" or expose and field!="begin"
                or config and field!="configuration_begin"):
            raise ProtocolError("CAMERA_PERMIT_DOMAIN")
        if r.HasField("operation"):
            op=self.operation(r,self.grant.generation)
            if (prep and (op.state!=wire.PREPARING or not op.HasField("capture"))
                    or expose and (op.state!=wire.EXECUTING or not op.HasField("capture"))
                    or config and (op.state!=wire.EXECUTING or not op.HasField("configuration"))):
                raise ProtocolError("CAMERA_PERMIT_STATE")
        if field in ("capture_prepare","begin","configuration_begin") and r.code=="OK":
            if not {"capture_prepare":prep,"begin":expose,"configuration_begin":config}[field]:
                raise ProtocolError("MISSING_CAMERA_PERMIT")
        return r
