"""Bounded Preview Control Lease transport; isolated capture only, no motion."""
import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from uuid import uuid4

from fastapi import WebSocket, WebSocketDisconnect

from app.protocol import CONTROL_CLIENT_TYPES, ProtocolError, decode_message, encode_message, valid_id
from app.gateways.capture_gateway import CaptureView, intent_from
from vision.capture_authority import uuid4_id
from app.sessions.ownership import OwnershipState
from app.sessions.native_ownership import NativeUnavailable, canonical
from app.sessions.preview import COOKIE, PreviewAccess, Session
from app.sessions.state import StateConnections, StateRequestWindow, IO_TIMEOUT_SECONDS


@dataclass
class ControlPeer:
    session: Session
    token: str
    state_stream: str | None = None
    control_stream: str | None = None
    lost: bool = False


class ControlConnections:
    def __init__(self, state: StateConnections, power_idle: Callable[[], bool], *,
                 capture=None, network_local_idle=None, network_probe=None) -> None:
        self.state = state
        self.power_idle = power_idle
        self.capture = capture
        self.network_local_idle = network_local_idle
        self.network_probe = network_probe
        self._active: dict[str, ControlPeer] = {}
        self.state.control_lost = self.state_lost

    def ready(self, session: Session) -> bool:
        return any(peer.session is session and not peer.lost and peer.state_stream is not None
                   and self.state.synchronized(peer.token, peer.state_stream)
                   for peer in self._active.values())

    def recovery_ready(self, generation: str, session: Session) -> bool:
        # Preview has no hardware command/actuator path. This permits logical
        # handover only, not verified physical standstill or operational readiness.
        return self.ready(session) and self.power_idle()

    async def _native_loss(self, peer, access):
        if access.native is None or peer.lost or peer.state_stream is None:
            return
        peer.lost = True  # deduplicate State and Control closes before awaiting
        try:
            await access.native.event("LOST", peer.session,
                                      pair=(peer.state_stream, peer.control_stream))
        except NativeUnavailable:
            pass  # client is retired; native monotonic expiry remains active

    async def state_lost(self, token, stream, access):
        peer = self._active.get(token)
        if peer is not None and peer.state_stream == stream:
            await self._native_loss(peer, access)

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
        if kind == "control.status" and not p:
            v = await native.snapshot()
            if not self.ready(session) or not access._session_is_current(session):
                return None
            v = await native.event("SYNCHRONIZE", session, pair=pair,
                                   ownership_generation=v.generation)
            if v.code in ("STREAM_FENCE", "SESSION_FENCE"):
                return None  # need a fresh authenticated pair
            return v, v.code in ("OK", "NO_AUTOMATIC_GRANT")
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
        if (not access.origin or not access.allows_state_socket(socket) or session is None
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
        requests = StateRequestWindow()
        control = access.ownership

        def current() -> bool:
            return access.session(socket) is session

        async def send(kind: str, payload: dict) -> None:
            nonlocal seq
            if not current():
                raise WebSocketDisconnect(1008)
            seq += 1
            await asyncio.wait_for(socket.send_text(encode_message(kind, payload, stream_id=stream, seq=seq)),
                                   IO_TIMEOUT_SECONDS)

        close_code = 1008  # expired credential, stale pair or rejected request
        try:
            await asyncio.wait_for(socket.accept(), IO_TIMEOUT_SECONDS)
            await send("control.hello", {"hardware_dispatch": False})
            while current():
                event = await asyncio.wait_for(socket.receive(), 2.0)
                if event["type"] == "websocket.disconnect":
                    return
                if not current():
                    break
                requests.admit(asyncio.get_running_loop().time())
                raw = decode_message(event.get("text"), allowed_types=CONTROL_CLIENT_TYPES)
                if raw["stream_id"] != stream:
                    break
                kind, p = raw["type"], raw["payload"]
                if access.native is not None:
                    if kind == "control.request" and self.ready(session):
                        rid = p.get("request_id")
                        if not uuid4_id(rid):
                            break
                        # No direct BENCH capture and no native command
                        # admission before the readiness/executor gates.
                        await send("control.receipt", CaptureView(
                            rid, "REJECTED", error_code="CAPTURE_UNAVAILABLE").public())
                        continue
                    result = await self._native_message(access, peer, kind, p, stream)
                    if result is None or not self.ready(session) or not current():
                        break
                    view, accepted = result
                    await send("control.snapshot", access.native.public(view, session, accepted))
                    continue
                accepted = True
                if peer.state_stream is None:
                    if kind != "control.bind" or set(p) != {"state_stream"} or not valid_id(p["state_stream"]):
                        break
                    if not self.state.synchronized(token, p["state_stream"]):
                        break
                    peer.state_stream = p["state_stream"]
                    control.synchronized_control(session)
                elif not self.ready(session):
                    break
                elif kind == "control.status" and not p:
                    control.synchronized_control(session)
                elif kind == "control.heartbeat" and set(p) == {"generation", "lease_id", "sequence"}:
                    accepted = control.heartbeat(session, generation=p["generation"], lease_id=p["lease_id"], sequence=p["sequence"])
                elif kind == "control.take" and set(p) == {"generation"} and valid_id(p["generation"]):
                    if not session.is_developer or not self.power_idle():
                        accepted = False
                    elif control.snapshot().state == OwnershipState.HELD:
                        accepted = control.begin_takeover(session, generation=p["generation"])
                        if accepted:
                            accepted = control.complete_takeover(session, generation=control.snapshot().generation)
                    else:
                        accepted = control.request_control(session, generation=p["generation"])
                elif kind == "control.request":
                    rid = p.get("request_id")
                    if not uuid4_id(rid):
                        break
                    generation, lease_id = p.get("generation"), p.get("lease_id")
                    def authorized(generation=generation, lease_id=lease_id):
                        # Bind the original request epoch, not mutable loop locals.
                        return (current() and self._active.get(token) is peer and self.ready(session)
                                and not control.snapshot().link_warning
                                and not control.snapshot().protection_active
                                and control.owns(session, generation=generation, lease_id=lease_id))
                    if not valid_id(generation) or not valid_id(lease_id):
                        result = CaptureView(rid, "REJECTED", error_code="INVALID_REQUEST")
                    elif not authorized():
                        result = CaptureView(rid, "REJECTED", error_code="AUTHORITY_DENIED")
                    else:
                        # Existing noncredential identities, never client-supplied scope/cookie.
                        scope = f"PREVIEW:{session.session_id}:{generation}:{lease_id}"
                        intent = intent_from(p, scope)
                        if intent is None:
                            result = CaptureView(rid, "REJECTED", error_code="INVALID_REQUEST")
                        elif self.capture is None:
                            result = CaptureView(rid, "REJECTED", error_code="CAPTURE_UNAVAILABLE")
                        else:
                            result = self.capture.submit(intent, authorized, self.power_idle,
                                                         self.network_local_idle,
                                                         lambda: self.network_probe(access.origin))
                    await send("control.receipt", result.public())
                    continue
                elif kind == "control.release" and set(p) == {"generation", "lease_id"}:
                    accepted = session.is_developer and control.release(session, generation=p["generation"], lease_id=p["lease_id"])
                else:
                    break
                view = control.snapshot()
                owned = view.owner_session_id == session.session_id and control.owns(
                    session, generation=view.generation, lease_id=view.lease_id)
                await send("control.snapshot", {"state": view.state.value, "generation": view.generation,
                           "lease_id": view.lease_id if owned else None, "owner_role": view.owner_role.value if view.owner_role is not None else None,
                           "owned": owned, "link_warning": view.link_warning, "reason": view.reason,
                           "protection_active": view.protection_active, "accepted": accepted,
                           "reserved_role": view.reserved_role.value if view.reserved_role is not None else None,
                           "reservation_seconds": view.reservation_seconds,
                           "hardware_dispatch": False})
        except NativeUnavailable:
            close_code = 4002
        except (ProtocolError, ValueError):
            close_code = 1002
        except TimeoutError:
            close_code = 4001
        except (WebSocketDisconnect, OSError):
            pass
        finally:
            # An old socket closing after credential rotation cannot revoke
            # the newly rotated session or a different owner's lease.
            try:
                if access.native is not None:
                    await self._native_loss(peer, access)
                else:
                    view = control.snapshot()
                    if view.lease_id is not None:
                        control.control_lost(session, generation=view.generation, lease_id=view.lease_id)
            finally:
                self._active.pop(token, None)
                if access.native is not None and not access.native.available:
                    close_code = 4002
                await StateConnections._close(socket, close_code)
