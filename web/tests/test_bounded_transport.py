"""Finite local transport-bound tests; no physical dispatch or external traffic."""
import asyncio
import socket
from threading import Thread
import time
import unittest
from unittest.mock import Mock, patch

import uvicorn
from uvicorn.protocols.websockets.websockets_sansio_impl import WebSocketsSansIOProtocol
from uvicorn.server import ServerState
import websockets
from websockets.exceptions import ConnectionClosed

from app.sessions.bounded_transport import (
    BoundedStateProtocol, LIFECYCLE_RESERVE, MAX_FRAGMENTS,
    MAX_PENDING_MESSAGES, MAX_RECEIVE_BYTES,
)


async def echo(scope, receive, send):
    await receive()
    await send({"type": "websocket.accept"})
    while True:
        event = await receive()
        if event["type"] == "websocket.disconnect":
            return
        await send({"type": "websocket.send", "text": event["text"]})


class BoundsTests(unittest.IsolatedAsyncioTestCase):
    def make_protocol(self):
        p = BoundedStateProtocol(uvicorn.Config(echo, ws=BoundedStateProtocol,
                                                ws_max_size=4096,
                                                ws_per_message_deflate=False),
                                 ServerState(), {})
        p.transport = Mock()
        p.transport.is_closing.return_value = False
        p.connections.add(p)
        return p

    async def test_batch_boundary_before_parser(self):
        p = self.make_protocol()
        with patch.object(WebSocketsSansIOProtocol, "data_received") as base:
            p.data_received(b"x" * MAX_RECEIVE_BYTES)
            base.assert_called_once()
            with self.assertLogs(p.logger.name, level="WARNING") as logs:
                p.data_received(b"x" * (MAX_RECEIVE_BYTES + 1))
            self.assertEqual(logs.output, ["WARNING:uvicorn.error:Preview WebSocket transport limit: receive batch"])
            p.transport.abort.assert_called_once()
            p.data_received(b"x")
            base.assert_called_once()
        p.connection_lost(None)
        self.assertEqual(p.queue.get_nowait()["type"], "websocket.disconnect")
        self.assertNotIn(p, p.connections)

    async def test_queue_boundary_and_terminal_reserve(self):
        p = self.make_protocol()
        p.curr_msg_data_type = "text"
        def receive_one(_):
            p.frames = [b"a"]
            p.send_receive_event_to_app()
        with patch.object(WebSocketsSansIOProtocol, "data_received", side_effect=receive_one):
            for _ in range(MAX_PENDING_MESSAGES):
                p.data_received(b"a")
            self.assertEqual(p.queue.qsize(), MAX_PENDING_MESSAGES)
            self.assertEqual(p.queue.maxsize, MAX_PENDING_MESSAGES + LIFECYCLE_RESERVE)
            self.assertFalse(p.limit_exceeded)
            with self.assertLogs(p.logger.name, level="WARNING") as logs:
                p.data_received(b"a")
            self.assertEqual(logs.output, ["WARNING:uvicorn.error:Preview WebSocket transport limit: pending messages"])
            self.assertTrue(p.limit_exceeded)
            self.assertTrue(p.queue.empty())
            p.transport.abort.assert_called_once()
        p.connection_lost(None)
        self.assertEqual(p.queue.get_nowait()["type"], "websocket.disconnect")
        self.assertTrue(p.queue.empty())
        self.assertNotIn(p, p.connections)
        # A normal loss must still enqueue its terminal event with a full
        # application-data budget (no transport-limit cleanup occurred).
        p = self.make_protocol()
        for _ in range(MAX_PENDING_MESSAGES):
            p.queue.put_nowait({"type": "websocket.receive", "text": "a"})
        p.connection_lost(None)
        self.assertEqual(p.queue.qsize(), MAX_PENDING_MESSAGES + 1)
        for _ in range(MAX_PENDING_MESSAGES):
            self.assertEqual(p.queue.get_nowait()["type"], "websocket.receive")
        self.assertEqual(p.queue.get_nowait()["type"], "websocket.disconnect")

    async def test_partial_frames_cleared_on_connection_lost(self):
        p = self.make_protocol()
        p.frames = [b"x"] * MAX_FRAGMENTS
        p.connection_lost(None)
        self.assertEqual(p.frames, [])
        self.assertEqual(p.queue.get_nowait()["type"], "websocket.disconnect")


class LoopbackBoundsTests(unittest.TestCase):
    def test_fragment_boundary_and_peer_isolation(self):
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            echo, host="127.0.0.1", port=port, lifespan="off",
            ws=BoundedStateProtocol, ws_max_size=4096,
            ws_per_message_deflate=False, log_level="error",
        ))
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 5
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(.02)
            self.assertTrue(server.started)
            async def run():
                uri = f"ws://127.0.0.1:{port}/"
                async with websockets.connect(uri, proxy=None) as healthy:
                    async with websockets.connect(uri, proxy=None) as peer:
                        # Iterable send adds a final empty continuation.
                        await peer.send(["a"] * (MAX_FRAGMENTS - 1))
                        self.assertEqual(await asyncio.wait_for(peer.recv(), 3),
                                         "a" * (MAX_FRAGMENTS - 1))
                        with self.assertRaises(ConnectionClosed):
                            await peer.send(["a"] * MAX_FRAGMENTS)
                            await asyncio.wait_for(peer.recv(), 3)
                    await healthy.send("healthy")
                    self.assertEqual(await asyncio.wait_for(healthy.recv(), 3), "healthy")
                    async with websockets.connect(uri, proxy=None) as recovered:
                        await recovered.send("recovered")
                        self.assertEqual(await asyncio.wait_for(recovered.recv(), 3), "recovered")
                        await recovered.send("a" * 4096)
                        self.assertEqual(await asyncio.wait_for(recovered.recv(), 3), "a" * 4096)
                        with self.assertRaises(ConnectionClosed) as closed:
                            await recovered.send("a" * 4097)
                            await asyncio.wait_for(recovered.recv(), 3)
                        self.assertEqual(closed.exception.rcvd.code, 1009)
            asyncio.run(run())
        finally:
            server.should_exit = True
            thread.join(5)
            sock.close()
        self.assertFalse(thread.is_alive())
        self.assertEqual(len(server.server_state.connections), 0)
        self.assertEqual(len(server.server_state.tasks), 0)


if __name__ == "__main__":
    unittest.main()
