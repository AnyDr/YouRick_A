"""Bounded logical Control transport; direct capture dispatch retired."""
import asyncio
import logging
from dataclasses import dataclass, field
from vision.capture_profiles import OPERATIONAL_PRESETS, operational_preset
from time import monotonic, monotonic_ns
from uuid import uuid4

from fastapi import WebSocket, WebSocketDisconnect

from app.protocol import CONTROL_CLIENT_TYPES, ProtocolError, decode_message, encode_message, valid_id
from app.gateways.capture_gateway import CaptureView
from app.gateways.logger_events import link_end_reason
from vision.capture_authority import uuid4_id, sch_request_id
from app.sessions.native_ownership import NativeUnavailable, canonical
from app.sessions.motion import MotionIngress, MAX_MOTION_REQUESTS
from app.sessions.preview import COOKIE, PreviewAccess, Session
from app.sessions.state import StateConnections, StateRequestWindow, IO_TIMEOUT_SECONDS


LOG = logging.getLogger(__name__)
HEARTBEAT_DIAGNOSTIC_SLOW_MS = 500  # observation only; no deadline change


@dataclass
class ControlPeer:
    session: Session
    token: str
    state_stream: str | None = None
    control_stream: str | None = None
    diagnostic_id: str = field(default_factory=lambda: str(uuid4()))
    lost: bool = False
    loss_origin: str | None = None
    bound: bool = False
    delivered_revision: int = 0
    sync_revision: int = 0
    captures: dict[str, dict] = field(default_factory=dict)
    capture_revision: int = -1
    configuration: dict | None = None
    configuration_revision: int = -1
    wake: asyncio.Event = field(default_factory=asyncio.Event)
    motion: MotionIngress = field(default_factory=MotionIngress)


# Unknown and UNCERTAIN are not successful or confirmed-unstarted outcomes.
# They remain visible; only a changed source revision or explicit resync queries.
CAPTURE_TERMINAL = frozenset({"COMPLETED","REJECTED","EXPIRED","FAILED","CANCELLED"})

def configuration_settled(receipt):
    return receipt["state"] in CAPTURE_TERMINAL or receipt["state"]=="NOT_FOUND" or (
        receipt["state"]=="OUTCOME_UNKNOWN" and receipt.get("reason")=="GENERATION_CHANGED")


CAMERAS = frozenset({"CAM01","CAM02","CAM03","CAM04","CAM05"})

def capture_catalog():
    return [{"preset_id":p.preset_id,"preset_revision":p.revision,
             "label":entry.label,"camera_ids":["CAM01"],"resolution":list(p.resolution),
             "exposure_us":p.exposure_us,"analogue_gain":p.analogue_gain,
             "colour_gains":None if p.colour_gains is None else list(p.colour_gains)}
            for entry in OPERATIONAL_PRESETS for p in (entry.profile,)]


def registered_recipe(p):
    if (type(p.get("preset_id")) is not str or type(p.get("preset_revision")) is not int):
        return False
    try:
        operational_preset(f"{p['preset_id']}@{p['preset_revision']}")
        return True
    except ValueError:
        return False


def capture_target(p):
    return (type(p) is dict and set(p)=={"request_id","camera_id","preset_id","preset_revision"}
            and sch_request_id(p["request_id"]) and type(p["camera_id"]) is str
            and p["camera_id"] in CAMERAS and registered_recipe(p))

def capture_group(p):
    """Validate the entire bounded intent before submitting any member."""
    if set(p)!={"generation","lease_id","group_id","targets"}:
        raise ValueError("Invalid group fields")
    group,targets=p["group_id"],p["targets"]
    if not uuid4_id(group) or not group.endswith("00") or type(targets) is not list or not 1<=len(targets)<=5:
        raise ValueError("Invalid capture group")
    if not all(capture_target(t) for t in targets) or len({t["camera_id"] for t in targets})!=len(targets):
        raise ValueError("Invalid capture targets")
    identities=[t["request_id"].split(":") for t in targets]
    if (len({tuple(i[:2]) for i in identities})!=1 or
            any(i[2]!=group[:-2]+t["camera_id"][-2:] for i,t in zip(identities,targets))):
        raise ValueError("Invalid group correlation")
    return targets


class ControlConnections:
    def __init__(self, state: StateConnections, *, events=None) -> None:
        self.state = state
        self.events = events
        self._active: dict[str, ControlPeer] = {}
        self.state.control_lost = self.state_lost
        self._view = None  # confirmed read-only projection; never grants authority

    def source_lost(self):
        self._view = None
        for peer in self._active.values():
            peer.motion.reset()
            peer.wake.set()

    async def notice(self, view, access):
        """One confirmed source revision, coalesced latest-value wake per peer.
        Only SCH can grant. No per-terminal read loop or replay of actions.
        """
        import sch_command_v1_pb2 as wire
        # A previous one-shot SYNCHRONIZE may have returned a newer revision
        # than the announcement's snapshot. Never regress that projection.
        if self._view is not None and view.ownership_revision < self._view.ownership_revision:
            view = self._view
        if view.state in (wire.FREE, wire.INHIBITED) and not view.protection_active:
            for peer in tuple(self._active.values()):
                if (peer.bound and not peer.lost and peer.session.is_inspector
                        and self.ready(peer.session) and access._session_is_current(peer.session)
                        and peer.sync_revision < view.ownership_revision
                        and peer.delivered_revision <= view.ownership_revision):
                    peer.sync_revision = view.ownership_revision
                    # The Inspector alone can automatically receive a vacant
                    # lease. SCH decides whether this state actually allows it.
                    view = await access.native.event("SYNCHRONIZE", peer.session,
                        pair=(peer.state_stream, peer.control_stream),
                        ownership_generation=view.generation)
                    if view.code in ("STREAM_FENCE", "SESSION_FENCE"):
                        peer.lost = True
                    break
        self._view = view
        for peer in self._active.values():
            peer.motion.reconcile(view, peer.session.session_id,
                live=getattr(access.native,"namespace",None)=="LIVE")
            if peer.bound:
                peer.wake.set()

    def ready(self, session: Session) -> bool:
        return any(peer.session is session and not peer.lost and peer.state_stream is not None
                   and self.state.synchronized(peer.token, peer.state_stream)
                   for peer in self._active.values())

    async def _native_loss(self, peer, access, origin="control"):
        if access.native is None or peer.lost or peer.state_stream is None:
            return
        peer.motion.reset()
        peer.loss_origin = origin
        peer.lost = True  # deduplicate State and Control closes before awaiting
        peer.wake.set()
        try:
            await access.native.event("LOST", peer.session,
                                      pair=(peer.state_stream, peer.control_stream))
        except NativeUnavailable:
            LOG.warning("CONTROL_LOST_IPC_FAILED origin=%s", origin)
            pass  # client is retired; native monotonic expiry remains active

    async def state_lost(self, token, stream, access):
        peer = self._active.get(token)
        if peer is not None and peer.state_stream == stream:
            await self._native_loss(peer, access, "state")

    async def _native_message(self, access, peer, kind, payload, stream):
        """Map authenticated WSS observations to native events, not policy."""
        native, session = access.native, peer.session
        p = payload
        if peer.state_stream is None:
            if kind != "control.bind" or set(p) != {"state_stream"} or not valid_id(p["state_stream"]):
                return None
            if not self.state.synchronized(peer.token, p["state_stream"]):
                return None
            # Server-issued stream identity must be bound to this exact cookie.
            peer.state_stream, peer.control_stream = p["state_stream"], stream
            pair = (peer.state_stream, stream)
            v = await native.event("BIND", session, pair=pair)
            if v.code != "OK" or not self.ready(session) or not access._session_is_current(session):
                return None
            v = await native.event("SYNCHRONIZE", session, pair=pair,
                                   ownership_generation=v.generation)
            return v, v.code in ("OK", "NO_AUTOMATIC_GRANT")
        if not self.ready(session):
            return None
        pair = (peer.state_stream, stream)
        if kind == "control.heartbeat" and set(p) == {"generation", "lease_id", "sequence"}:
            if type(p["sequence"]) is not int or not 0 < p["sequence"] < 2**64:
                return None
            v = await native.event("HEARTBEAT", session, pair=pair,
                                   ownership_generation=canonical(p["generation"]),
                                   lease_id=canonical(p["lease_id"]), heartbeat_sequence=p["sequence"])
        elif kind == "control.take" and set(p) == {"generation"}:
            generation = canonical(p["generation"])
            if not session.is_developer:
                return await native.snapshot(), False
            v = await native.snapshot()
            if not self.ready(session) or not access._session_is_current(session):
                return None
            # Only native SCH decides eligibility; completion here is explicitly
            # logical TEST handover, never verified physical standstill.
            import sch_command_v1_pb2 as wire
            action = "TAKEOVER" if v.state == wire.HELD else "REQUEST_CONTROL"
            v = await native.event(action, session, pair=pair, ownership_generation=generation)
            if action == "TAKEOVER" and v.code == "OK":
                if not self.ready(session) or not access._session_is_current(session):
                    return None
                v = await native.event("COMPLETE_TAKEOVER", session, pair=pair,
                                       ownership_generation=v.generation)
        elif kind == "control.release" and set(p) == {"generation", "lease_id"}:
            v = await native.event("RELEASE", session, pair=pair,
                                   ownership_generation=canonical(p["generation"]),
                                   lease_id=canonical(p["lease_id"]))
        else:
            return None
        if v.code in ("SESSION_FENCE", "STREAM_FENCE"):
            return None
        return v, v.code == "OK"

    async def serve(self, socket: WebSocket, access: PreviewAccess) -> None:
        session = access.session(socket)
        if (access.native is None or not access.native.available or not access.origin
                or not access.allows_state_socket(socket) or session is None
                or not (session.is_inspector or session.is_developer)):
            await StateConnections._close(socket, 1008)
            return
        token = socket.cookies.get(COOKIE, "")
        if token in self._active or len(self._active) >= 5:
            await StateConnections._close(socket, 1013)
            return
        peer = ControlPeer(session, token)
        self._active[token] = peer
        stream = uuid4().hex
        seq = 0
        last_rx = last_tx = heartbeat_rx = heartbeat_ack = None
        heartbeat_native_start = heartbeat_native_end = heartbeat_send_start = heartbeat_send_end = None
        heartbeat_slow = False
        last_kind = None
        reason = "authorization_or_protocol_fence"
        peer_close = None
        requests = StateRequestWindow()
        motion_requests = StateRequestWindow(MAX_MOTION_REQUESTS)

        def current() -> bool:
            return access.session(socket) is session

        async def send(kind: str, payload: dict) -> None:
            nonlocal seq, last_tx
            if not current():
                raise WebSocketDisconnect(1008)
            if (kind in ("control.hello","control.snapshot","control.update") and
                    getattr(access.native,"namespace",None)=="LIVE"):
                payload={**payload,"capture_clock":{"sch_generation":access.native.grant.generation,
                                                   "monotonic_ns":str(monotonic_ns())}}
            seq += 1
            await asyncio.wait_for(socket.send_text(encode_message(kind, payload, stream_id=stream, seq=seq)),
                                   IO_TIMEOUT_SECONDS)
            last_tx = monotonic()

        # Motion has one replaceable nonzero slot, one dominating RELEASE,
        # and at most one native RPC. The existing loop is the only WSS writer.
        # Neither native admission nor credit issuance blocks socket receive.
        motion_task = None
        motion_item = None

        def motion_available():
            namespace = getattr(access.native,"namespace",None)
            return (peer.bound and self.ready(session) and not peer.lost and
                    (namespace=="TEST" or (namespace=="LIVE" and
                        session.role in ("INSPECTOR","DEVELOPER") and
                        peer.motion.live_revision is not None)))

        async def submit_motion(item):
            g = item.gesture
            return await access.native.motion(session,(peer.state_stream,stream),
                g.context,g.issued,item.sequence,item.issued,item.deadline,item.axes)

        async def advance_motion():
            nonlocal motion_task, motion_item
            if motion_task is not None and motion_task.done():
                code = motion_task.result()
                receipt = peer.motion.complete(motion_item,code)
                motion_task = motion_item = None
                if receipt and motion_available():
                    await send("control.motion.receipt",receipt)
            if not motion_available():
                return
            event = peer.motion.tick()
            if event:
                await send(*event)
            if motion_task is None:
                motion_item = peer.motion.take()
                if motion_item is not None:
                    motion_task = asyncio.create_task(submit_motion(motion_item))

        close_code = 1008  # expired credential, stale pair or rejected request
        receive_task = wake_task = None
        try:
            await asyncio.wait_for(socket.accept(), IO_TIMEOUT_SECONDS)
            await send("control.hello", {"hardware_dispatch": False, **(
                {"capture_presets":capture_catalog()} if getattr(access.native,"namespace",None)=="LIVE" else {}), **(
                {"motion_test":True} if getattr(access.native,"namespace",None)=="TEST" else {})})
            while current() and not peer.lost:
                if peer.bound:
                    if not self.ready(session):
                        break
                    await advance_motion()
                if receive_task is None:
                    receive_task = asyncio.create_task(socket.receive())
                if not peer.bound:
                    event = await asyncio.wait_for(receive_task, 2.0)
                    receive_task = None
                else:
                    # Exactly one receive and one coalesced wake per socket;
                    # one writer preserves ACK/update order even during a race.
                    wake_task = asyncio.create_task(peer.wake.wait())
                    waiters = (receive_task,wake_task) if motion_task is None else (receive_task,wake_task,motion_task)
                    timeout = max(0,session.expires-monotonic())
                    if motion_available() and (delay:=peer.motion.delay()) is not None:
                        timeout = min(timeout,delay)
                    done, _ = await asyncio.wait(waiters,
                        return_when=asyncio.FIRST_COMPLETED, timeout=timeout)
                    wake_task.cancel()
                    await asyncio.gather(wake_task, return_exceptions=True)
                    wake_task = None
                    if not current() or not self.ready(session) or peer.lost:
                        break
                    if receive_task not in done:
                        if peer.wake.is_set():
                            peer.wake.clear()
                            view = self._view
                            revision = getattr(access.native,"capture_revision",0)
                            if peer.captures and revision != peer.capture_revision:
                                peer.capture_revision = revision
                                for rid, previous in tuple(peer.captures.items()):
                                    receipt = await access.native.capture_status(rid)
                                    if not current() or not self.ready(session):
                                        return
                                    if receipt != previous:
                                        await send("control.receipt", receipt)
                                        peer.captures[rid] = receipt
                                    if receipt["state"] in CAPTURE_TERMINAL:
                                        del peer.captures[rid]
                            if peer.configuration and revision != peer.configuration_revision:
                                peer.configuration_revision=revision
                                receipt=await access.native.configuration_status(peer.configuration["request_id"])
                                if not current() or not self.ready(session):
                                    return
                                if receipt!=peer.configuration:
                                    await send("control.configuration.receipt",receipt)
                                    peer.configuration=receipt
                                if configuration_settled(receipt):
                                    peer.configuration=None
                            if view is None:
                                if not access.native.available:
                                    reason = "native_source_lost"
                                    break
                            elif view.ownership_revision > peer.delivered_revision:
                                await send("control.update", access.native.public(view, session, False))
                                peer.delivered_revision = view.ownership_revision
                                # Autonomous expiry retired the old native pair.
                                # A new authenticated pair, not a heartbeat,
                                # is required to recover a reservation.
                                import sch_command_v1_pb2 as wire
                                if (view.state == wire.RESERVED and
                                        view.subject_session_id == canonical(session.session_id)):
                                    reason = "native_reserved"
                                    break
                            else:
                                await send("control.liveness", {})
                        continue
                    event = receive_task.result()
                    receive_task = None
                last_rx = monotonic()
                if event["type"] == "websocket.disconnect":
                    reason, peer_close = "peer_disconnect", event.get("code")
                    return
                if not current():
                    break
                raw = decode_message(event.get("text"), allowed_types=CONTROL_CLIENT_TYPES)
                if raw["stream_id"] != stream:
                    break
                kind, p = raw["type"], raw["payload"]
                last_kind = kind
                if kind == "control.heartbeat":
                    heartbeat_rx = last_rx
                    heartbeat_native_start = heartbeat_native_end = heartbeat_send_start = heartbeat_send_end = None
                if kind in ("control.motion.clock.request", "control.motion.input"):
                    # RELEASE bypasses the motion rate budget. No new credit
                    # or nonzero input is dispatched for a retired request.
                    if kind.endswith(".request") or p.get("kind")!="RELEASE":
                        motion_requests.admit(asyncio.get_running_loop().time())
                    if not peer.bound or not self.ready(session):
                        break
                    if not motion_available():
                        peer.motion.reset()
                        rid=canonical(p.get("request_id"))
                        if kind.endswith(".request"):
                            await send("control.motion.clock",peer.motion.clock_reply(rid,"MOTION_UNAVAILABLE"))
                        else:
                            sequence=p.get("sequence")
                            if type(sequence) is not int or not 0<sequence<2**53:
                                raise ValueError("Invalid motion sequence")
                            await send("control.motion.receipt",peer.motion.receipt(rid,sequence,"MOTION_UNAVAILABLE"))
                        continue
                    if kind.endswith(".request"):
                        reply=peer.motion.open(p)
                        if reply:
                            await send("control.motion.clock",reply)
                    else:
                        receipt=peer.motion.input(p)
                        if receipt:
                            await send("control.motion.receipt",receipt)
                    continue
                requests.admit(asyncio.get_running_loop().time())
                if kind=="control.motion.fault.reset":
                    if (not peer.bound or not self.ready(session) or
                            session.role not in ("INSPECTOR","DEVELOPER") or
                            set(p)!={"request_id","generation","lease_id"} or
                            not sch_request_id(p["request_id"])):
                        break
                    context=canonical(p["generation"]),canonical(p["lease_id"])
                    if peer.motion.gesture or peer.motion.pending or peer.motion.release or peer.motion.inflight:
                        # Let existing RELEASE/expiry settle. No extra STOP
                        # or mutation of the current motion lane here.
                        code="MOTION_BUSY"
                    else:
                        code=await access.native.reset_motion_fault(session,(peer.state_stream,stream),
                            context,p["request_id"])
                    if not current() or not self.ready(session) or peer.lost:
                        break
                    await send("control.motion.fault.receipt",{"request_id":p["request_id"],"code":code})
                    continue
                if kind=="control.motion.speed.select":
                    if (not peer.bound or not self.ready(session) or
                            session.role not in ("INSPECTOR","DEVELOPER") or
                            set(p)!={"request_id","generation","lease_id","expected_revision","max_speed_percent"} or
                            not sch_request_id(p["request_id"]) or type(p["expected_revision"]) is not int or
                            not 1<=p["expected_revision"]<=9007199254740991 or
                            type(p["max_speed_percent"]) is not int or p["max_speed_percent"] not in (25,50,75,100)):
                        break
                    context=canonical(p["generation"]),canonical(p["lease_id"])
                    code=await access.native.select_motion_speed(session,(peer.state_stream,stream),context,
                        p["request_id"],p["expected_revision"],p["max_speed_percent"])
                    if not current() or not self.ready(session) or peer.lost:
                        break
                    await send("control.motion.speed.receipt",{"request_id":p["request_id"],"code":code})
                    continue
                if kind in ("control.configuration.select","control.configuration.status") and self.ready(session):
                    rid=p.get("request_id")
                    if session.role not in ("INSPECTOR","DEVELOPER") or not sch_request_id(rid):
                        break
                    if kind=="control.configuration.select":
                        if (set(p)!={"request_id","generation","lease_id","preset_id","preset_revision","expected_revision"}
                                or not registered_recipe(p) or type(p["expected_revision"]) is not int
                                or not 1<=p["expected_revision"]<9007199254740991):
                            break
                        if peer.configuration is not None:
                            if peer.configuration["request_id"]==rid:
                                await send("control.configuration.receipt",peer.configuration)
                            else:
                                await send("control.configuration.receipt",{"request_id":rid,
                                    "state":"REJECTED","reason":"CONFIGURATION_PENDING"})
                            continue
                        peer.configuration_revision=getattr(access.native,"capture_revision",0)
                        receipt=await access.native.configuration(session,canonical(p["generation"]),
                            canonical(p["lease_id"]),rid,p["preset_id"],p["preset_revision"],p["expected_revision"])
                    else:
                        if set(p)!={"request_id"} or (peer.configuration and peer.configuration["request_id"]!=rid):
                            break
                        peer.configuration_revision=getattr(access.native,"capture_revision",0)
                        receipt=await access.native.configuration_status(rid)
                    if not current() or not self.ready(session):
                        return
                    peer.configuration=None if configuration_settled(receipt) else receipt
                    await send("control.configuration.receipt",receipt)
                    continue
                if kind=="control.power" and self.ready(session):
                    rid=p.get("request_id")
                    if (session.role not in ("INSPECTOR","DEVELOPER") or
                            set(p)!={"request_id","generation","lease_id","action"} or
                            not sch_request_id(rid) or p["action"] not in ("SHUTDOWN","REBOOT")):
                        break
                    receipt=await access.native.power(session,canonical(p["generation"]),
                                                     canonical(p["lease_id"]),rid,p["action"])
                    if not current() or not self.ready(session):
                        return
                    await send("control.power.receipt",receipt)
                    continue
                if kind == "control.capture.status" and self.ready(session):
                    rid = p.get("request_id")
                    if session.role not in ("INSPECTOR","DEVELOPER") or set(p)!={"request_id"} or not sch_request_id(rid):
                        break
                    if rid not in peer.captures and len(peer.captures)>=5:
                        break
                    if not peer.captures:
                        peer.capture_revision=getattr(access.native,"capture_revision",0)
                    receipt=await access.native.capture_status(rid)
                    if not current() or not self.ready(session):
                        break
                    if receipt["state"] in CAPTURE_TERMINAL:
                        peer.captures.pop(rid,None)
                    else:
                        peer.captures[rid]=receipt
                    await send("control.receipt",receipt)
                    continue
                if kind in ("control.request","control.capture.group") and self.ready(session):
                    rid = p.get("request_id")
                    if kind=="control.request" and uuid4_id(rid):
                        # Retired isolated protocol cannot invoke LIVE capture.
                        await send("control.receipt", CaptureView(
                            rid,"REJECTED",error_code="CAPTURE_UNAVAILABLE").public())
                        continue
                    if session.role not in ("INSPECTOR","DEVELOPER"):
                        break
                    if kind=="control.capture.group":
                        targets=capture_group(p)
                    else:
                        if (set(p)!={"command_id","request_id","generation","lease_id","camera_id","preset_id","preset_revision"}
                                or p["command_id"]!="camera.capture"):
                            break
                        target={k:p[k] for k in ("request_id","camera_id","preset_id","preset_revision")}
                        if not capture_target(target):
                            break
                        targets=[target]
                    generation,lease=canonical(p["generation"]),canonical(p["lease_id"])
                    if peer.captures:
                        # Reconciliation, never re-admission, while any result is unconfirmed.
                        for target in targets:
                            rid=target["request_id"]
                            if rid in peer.captures:
                                await send("control.receipt",peer.captures[rid])
                            else:
                                await send("control.receipt",{"request_id":rid,"namespace":"LIVE","state":"REJECTED","error_code":"CAPTURE_BUSY"})
                        continue
                    peer.capture_revision=getattr(access.native,"capture_revision",0)
                    for target in targets:
                        rid=target["request_id"]
                        if not current() or not self.ready(session):
                            return
                        # SCH independently authorizes every member. Unbound camera or
                        # profile must be refused by SCH, not silently omitted by Web.
                        receipt=await access.native.capture(session,generation,lease,rid,
                            target["camera_id"],target["preset_id"],target["preset_revision"])
                        if not current() or not self.ready(session):
                            return
                        if receipt["state"] not in CAPTURE_TERMINAL:
                            peer.captures[rid]=receipt
                        await send("control.receipt",receipt)
                    continue
                if kind == "control.heartbeat":
                    heartbeat_native_start = monotonic()
                result = await self._native_message(access, peer, kind, p, stream)
                if kind == "control.heartbeat":
                    heartbeat_native_end = monotonic()
                if result is None or not self.ready(session) or not current():
                    break
                view, accepted = result
                peer.motion.reconcile(view, session.session_id,
                    live=getattr(access.native,"namespace",None)=="LIVE")
                if view.ownership_revision < peer.delivered_revision:
                    access.native.retire()
                    raise NativeUnavailable("Ownership response regressed")
                if kind == "control.heartbeat":
                    heartbeat_send_start = monotonic()
                await send("control.snapshot", access.native.public(view, session, accepted))
                if kind == "control.heartbeat":
                    heartbeat_send_end = monotonic()
                    if accepted:
                        heartbeat_ack = heartbeat_send_end
                    total_ms = (heartbeat_send_end-heartbeat_rx)*1000
                    slow = total_ms >= HEARTBEAT_DIAGNOSTIC_SLOW_MS
                    if slow != heartbeat_slow:
                        heartbeat_slow = slow
                        LOG.warning("CONTROL_HEARTBEAT_TIMING diagnostic_id=%s slow=%s total_ms=%.1f native_elapsed_ms=%.1f send_elapsed_ms=%.1f",
                                    peer.diagnostic_id,slow,total_ms,
                                    (heartbeat_native_end-heartbeat_native_start)*1000,
                                    (heartbeat_send_end-heartbeat_send_start)*1000)
                        if self.events is not None and getattr(access.native,"namespace",None)=="LIVE":
                            self.events.offer("CONTROL_HEARTBEAT_DELAY" if slow else "CONTROL_HEARTBEAT_NORMAL",
                                              "RESPONSE_ELAPSED",session.role,peer.diagnostic_id,
                                              "WARNING" if slow else "NOTICE")
                peer.delivered_revision = view.ownership_revision
                if not peer.bound:
                    peer.bound = True
                    peer.sync_revision = view.ownership_revision
                    if self.events is not None and getattr(access.native,"namespace",None)=="LIVE":
                        self.events.offer("CONTROL_LINK_BOUND","PAIR_SYNCHRONIZED",
                                          session.role,peer.diagnostic_id)
                    LOG.info("CONTROL_LINK_BOUND diagnostic_id=%s",peer.diagnostic_id)
                    # A newer confirmed revision may have arrived during bind.
                    if self._view is not None and self._view.ownership_revision > peer.delivered_revision:
                        peer.wake.set()
        except NativeUnavailable:
            reason, close_code = "native_unavailable", 4002
        except (ProtocolError, ValueError):
            reason, close_code = "protocol_error", 1002
        except TimeoutError:
            reason, close_code = "io_timeout", 4001
        except (WebSocketDisconnect, OSError) as error:
            reason = type(error).__name__
            peer_close = getattr(error, "code", None)
        finally:
            now = monotonic()
            def age(t):
                return None if t is None else int((now-t)*1000)
            def elapsed(a,b):
                return None if a is None or b is None else int((b-a)*1000)
            LOG.warning("CONTROL_LINK_END reason=%s origin=%s local_code=%s peer_code=%s last_kind=%s rx_age_ms=%s tx_age_ms=%s heartbeat_rx_age_ms=%s heartbeat_ack_age_ms=%s diagnostic_id=%s heartbeat_native_start_age_ms=%s heartbeat_native_end_age_ms=%s heartbeat_send_start_age_ms=%s heartbeat_send_end_age_ms=%s heartbeat_native_elapsed_ms=%s heartbeat_send_elapsed_ms=%s",
                        reason, peer.loss_origin or "control", close_code, peer_close if type(peer_close) is int else None,
                        last_kind, age(last_rx), age(last_tx), age(heartbeat_rx), age(heartbeat_ack),peer.diagnostic_id,
                        age(heartbeat_native_start), age(heartbeat_native_end), age(heartbeat_send_start),
                        age(heartbeat_send_end), elapsed(heartbeat_native_start,heartbeat_native_end),
                        elapsed(heartbeat_send_start,heartbeat_send_end))
            if self.events is not None and getattr(access.native,"namespace",None)=="LIVE":
                observed_reason=link_end_reason(reason,peer.loss_origin or "control",peer_close)
                severity="NOTICE" if observed_reason in ("PEER_NORMAL_CLOSE","PEER_GOING_AWAY") else "WARNING"
                self.events.offer("CONTROL_LINK_END",observed_reason,session.role,peer.diagnostic_id,severity)
            for task in (receive_task, wake_task):
                if task is not None:
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
            # An old socket closing after credential rotation cannot revoke
            # the newly rotated session or a different owner's lease.
            try:
                await self._native_loss(peer, access)
            finally:
                # The bounded in-flight native request may finish after LOST.
                # Do not cancel to_thread and/or replay it on a new socket.
                if motion_task is not None:
                    await asyncio.gather(motion_task,return_exceptions=True)
                self._active.pop(token, None)
                if not access.native.available:
                    close_code = 4002
                await StateConnections._close(socket, close_code)
