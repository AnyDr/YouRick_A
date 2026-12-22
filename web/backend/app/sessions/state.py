"""Read-only State connection and subscription lifecycle; no acquisition or dispatch."""
import asyncio
from collections.abc import Callable
from uuid import uuid4

from fastapi import WebSocket, WebSocketDisconnect

from app.gateways.data_gateway import DataGateway, DataUnavailable
from app.protocol import ErrorCode, ProtocolError, decode_message, encode_message, error_body, read_boot_id, valid_id
from app.sessions.preview import COOKIE, PreviewAccess
from app.sessions.subscriptions import SUBSCRIPTION_TYPES, SubscriptionPlan

MAX_STATE_CONNECTIONS = 5
SESSION_CHECK_SECONDS = 1.0
IO_TIMEOUT_SECONDS = 3.0


class StateConnections:
    """One instance in the single Backend event loop; admission has no await."""

    def __init__(self) -> None:
        # Never publish or log these opaque session keys. None = local Preview.
        self._active: dict[str | None, str] = {}

    @property
    def active_count(self) -> int:
        return len(self._active)

    @staticmethod
    def _authorized(socket: WebSocket, access: PreviewAccess) -> bool:
        return not access.origin or access.valid_session(socket)

    @staticmethod
    async def _close(socket: WebSocket, code: int) -> None:
        try:
            await asyncio.wait_for(socket.close(code=code), IO_TIMEOUT_SECONDS)
        except (WebSocketDisconnect, OSError, RuntimeError, TimeoutError):
            # Peer or transport may already be gone. Always release admission.
            pass

    async def serve(self, socket: WebSocket, access: PreviewAccess,
                    gateway_provider: Callable[[], DataGateway]) -> None:
        # HTTP middleware does not run for WebSocket; verify before upgrade.
        if not access.allows_state_socket(socket) or not self._authorized(socket, access):
            await self._close(socket, 1008)
            return
        key = socket.cookies.get(COOKIE, "") if access.origin else None
        if key in self._active or len(self._active) >= MAX_STATE_CONNECTIONS:
            await self._close(socket, 1013)
            return
        stream_id = uuid4().hex
        self._active[key] = stream_id
        receive: asyncio.Task | None = None
        try:
            # One existing Gateway, initialized once; never acquire LIVE samples.
            gateway = await asyncio.to_thread(gateway_provider)
            plan = SubscriptionPlan(gateway.registry_payload()["groups"])
            hello = encode_message("state.hello", {
                "robot_id": None,
                "boot_id": read_boot_id(),
                "preview_generation": gateway.generation,
                "registry_revision": gateway.registry.revision,
                "mode": "DEVELOPMENT",
                "hardware_dispatch": False,
            }, stream_id=stream_id, seq=1)
            if not self._authorized(socket, access):
                await self._close(socket, 1008)
                return
            await asyncio.wait_for(socket.accept(), IO_TIMEOUT_SECONDS)
            if not self._authorized(socket, access):
                await self._close(socket, 1008)
                return
            await asyncio.wait_for(socket.send_text(hello), IO_TIMEOUT_SECONDS)
            sequence = 1
            # One pending read; the connection handler is the only sender.
            # Session checks continue when the client is idle.
            receive = asyncio.create_task(socket.receive())
            while self._authorized(socket, access):
                done, _ = await asyncio.wait({receive}, timeout=SESSION_CHECK_SECONDS)
                if not self._authorized(socket, access):
                    break
                if not done:
                    continue
                message = receive.result()
                if message["type"] == "websocket.disconnect":
                    return

                fatal = False
                request_id = None
                try:
                    raw = decode_message(message.get("text"), allowed_types=SUBSCRIPTION_TYPES)
                    if raw["stream_id"] != stream_id:
                        raise ProtocolError(ErrorCode.INVALID_MESSAGE)
                except ProtocolError as error:
                    # Invalid framing, wrong stream or unsupported type: reject
                    # without interpretation and close the inconsistent stream.
                    kind, payload = "state.error", error_body(error.code)
                    fatal = True
                else:
                    candidate = raw["payload"].get("request_id")
                    if valid_id(candidate):
                        request_id = candidate
                    try:
                        payload = plan.change(raw["type"], raw["payload"])
                        kind = "state.subscription"
                    except ProtocolError as error:
                        # Valid stream, invalid subscription: no change to plan.
                        kind, payload = "state.error", error_body(error.code, request_id)

                if not self._authorized(socket, access):
                    break
                sequence += 1
                text = encode_message(kind, payload, stream_id=stream_id, seq=sequence)
                await asyncio.wait_for(socket.send_text(text), IO_TIMEOUT_SECONDS)
                if fatal:
                    break
                receive = asyncio.create_task(socket.receive())
            await self._close(socket, 1008)
        except (WebSocketDisconnect, OSError):
            pass
        except (DataUnavailable, ProtocolError, TimeoutError):
            await self._close(socket, 1011)
        finally:
            try:
                if receive is not None:
                    receive.cancel()
                    await asyncio.gather(receive, return_exceptions=True)
            finally:
                self._active.pop(key, None)
