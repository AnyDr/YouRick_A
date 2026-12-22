"""Small Preview-specific limits around Uvicorn's existing SansIO transport."""
import asyncio

from uvicorn.protocols.websockets.websockets_sansio_impl import WebSocketsSansIOProtocol

MAX_FRAGMENTS = 32
MAX_PENDING_MESSAGES = 32
MAX_RECEIVE_BYTES = 64 * 1024
# Uvicorn also queues connect/disconnect and shutdown notifications.
LIFECYCLE_RESERVE = 4


class _TransportLimit(Exception):
    pass


class BoundedStateProtocol(WebSocketsSansIOProtocol):
    """Keep upstream framing, TLS, flow control, ASGI and keepalive intact."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.queue = asyncio.Queue(maxsize=MAX_PENDING_MESSAGES + LIFECYCLE_RESERVE)
        self.limit_exceeded = False

    def data_received(self, data: bytes) -> None:
        if self.limit_exceeded or self.transport.is_closing():
            return
        try:
            # Bound the parser's temporary batch before it creates Frame objects.
            # This is a per-callback policy, not a TCP/TLS/kernel memory bound.
            if len(data) > MAX_RECEIVE_BYTES:
                raise _TransportLimit("receive batch")
            super().data_received(data)
        except _TransportLimit as exc:
            self.limit_exceeded = True
            self.disconnected = True
            self.frames.clear()
            # Do not deliver old queued data after an overflow. The upstream
            # connection_lost callback supplies the terminal ASGI notification.
            while not self.queue.empty():
                self.queue.get_nowait()
            self.logger.warning("Preview WebSocket transport limit: %s", exc)
            # Do not add a close-handshake write to a potentially blocked socket.
            # The peer sees an abnormal disconnect; its Preview session survives.
            self.transport.abort()

    def handle_cont(self, event) -> None:
        if len(self.frames) >= MAX_FRAGMENTS:
            raise _TransportLimit("message fragments")
        super().handle_cont(event)

    def send_receive_event_to_app(self) -> None:
        # Count before joining/decoding/enqueueing, with room for lifecycle events.
        if not self.close_sent and self.queue.qsize() >= MAX_PENDING_MESSAGES:
            raise _TransportLimit("pending messages")
        super().send_receive_event_to_app()

    def connection_lost(self, exc: Exception | None) -> None:
        self.frames.clear()
        super().connection_lost(exc)
