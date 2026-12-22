"""ASGI State lifecycle tests with real PreviewAccess checks; no device dispatch."""
import asyncio
import ipaddress
import os
import secrets
import time
import unittest
from unittest.mock import patch

from fastapi import Request, WebSocket

from app.gateways.data_gateway import DataGateway, DataUnavailable
from app.protocol import STATE_SERVER_TYPES, decode_message, encode_message
from app.sessions.preview import COOKIE, PreviewAccess
from app.sessions.state import MAX_STATE_CONNECTIONS, StateConnections


HOST = "192.168.10.2:8000"
ORIGIN = "https://" + HOST


class SocketPeer:
    """ASGI scope + event queues, not a TLS or browser simulation."""
    def __init__(self, *, token=None, origin=ORIGIN, host=HOST,
                 scheme="wss", client="192.168.10.3"):
        headers = [(b"host", host.encode())]
        if origin is not None:
            headers.append((b"origin", origin.encode()))
        if token is not None:
            headers.append((b"cookie", f"{COOKIE}={token}".encode()))
        self.scope = {"type": "websocket", "scheme": scheme, "path": "/ws/v1/state",
                      "root_path": "", "query_string": b"", "headers": headers,
                      "client": (client, 12345) if client is not None else None,
                      "server": ("192.168.10.2", 8000), "subprotocols": []}
        self.incoming = asyncio.Queue()
        self.outgoing = asyncio.Queue()
        self.incoming.put_nowait({"type": "websocket.connect"})
        self.socket = WebSocket(self.scope, self.incoming.get, self.outgoing.put)
        self.task = None

    def start(self, pool, access, provider):
        self.task = asyncio.create_task(pool.serve(self.socket, access, provider))
        return self

    async def event(self):
        return await asyncio.wait_for(self.outgoing.get(), 4)

    async def hello(self):
        assert (await self.event())["type"] == "websocket.accept"
        message = await self.event()
        assert message["type"] == "websocket.send"
        return decode_message(message["text"], allowed_types=STATE_SERVER_TYPES)

    async def reply(self, text):
        await self.incoming.put({"type": "websocket.receive", "text": text})
        event = await self.event()
        assert event["type"] == "websocket.send"
        return decode_message(event["text"], allowed_types=STATE_SERVER_TYPES)

    async def disconnect(self):
        await self.incoming.put({"type": "websocket.disconnect", "code": 1000})
        await asyncio.wait_for(self.task, 4)

    async def closed(self):
        event = await self.event()
        assert event["type"] == "websocket.close"
        await asyncio.wait_for(self.task, 4)
        return event["code"]


class StateConnectionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        with patch.dict(os.environ, {"YORIK_PREVIEW_ORIGIN": ""}):
            self.access = PreviewAccess()
        self.access.origin = ORIGIN
        self.access.host = HOST
        self.access.network = ipaddress.IPv4Network("192.168.10.0/24")
        self.pool = StateConnections()
        self.gateway = DataGateway()
        self.peers = []

    async def asyncTearDown(self):
        for peer in self.peers:
            if not peer.task.done():
                peer.task.cancel()
                await asyncio.gather(peer.task, return_exceptions=True)
        self.assertEqual(self.pool.active_count, 0)

    def token(self):
        value = secrets.token_urlsafe(32)
        self.access.sessions[value] = time.monotonic() + 60
        return value

    def peer(self, *, provider=None, **options):
        peer = SocketPeer(**options).start(self.pool, self.access, provider or (lambda: self.gateway))
        self.peers.append(peer)
        return peer

    async def test_authorized_hello_and_fresh_stream_on_reconnect(self):
        token = self.token()
        peer = self.peer(token=token)
        hello = await peer.hello()
        self.assertEqual((hello["version"], hello["type"], hello["seq"]), ("1.0", "state.hello", 1))
        payload = hello["payload"]
        self.assertEqual(payload["preview_generation"], self.gateway.generation)
        self.assertEqual(payload["registry_revision"], 3)
        self.assertIsNone(payload["robot_id"])
        self.assertFalse(payload["hardware_dispatch"])
        self.assertEqual(payload["mode"], "DEVELOPMENT")
        self.assertEqual(self.pool.active_count, 1)
        await peer.disconnect()
        self.assertEqual(self.pool.active_count, 0)
        again = self.peer(token=token)
        self.assertNotEqual((await again.hello())["stream_id"], hello["stream_id"])
        await again.disconnect()

    async def test_handshake_rejects_bad_transport_origin_and_session(self):
        token = self.token()
        for options in ({"token": None}, {"token": "x" * 43},
                        {"token": token, "origin": None}, {"token": token, "origin": "https://evil.test"},
                        {"token": token, "host": "different:8000"}, {"token": token, "scheme": "ws"},
                        {"token": token, "client": "192.168.11.3"}, {"token": token, "client": None}):
            peer = self.peer(**options, provider=lambda: self.fail("Forbidden client reached Gateway"))
            self.assertEqual(await peer.closed(), 1008)
            self.assertEqual(self.pool.active_count, 0)

    async def test_session_logout_closes_idle_peer(self):
        token = self.token()
        peer = self.peer(token=token)
        await peer.hello()
        # Real logout implementation removes the same token; no PIN needed.
        request = Request({**peer.scope, "type": "http", "method": "POST", "scheme": "https"})
        self.assertEqual(self.access.logout(request).status_code, 200)
        self.assertEqual(await peer.closed(), 1008)
        self.assertNotIn(token, self.access.sessions)

    async def test_session_expiry_closes_idle_peer(self):
        token = self.token()
        peer = self.peer(token=token)
        await peer.hello()
        self.access.sessions[token] = time.monotonic() - 1
        self.assertEqual(await peer.closed(), 1008)

    async def test_duplicate_and_capacity_do_not_evict(self):
        tokens = [self.token() for _ in range(MAX_STATE_CONNECTIONS + 1)]
        peers = [self.peer(token=token) for token in tokens[:-1]]
        await asyncio.gather(*(peer.hello() for peer in peers))
        self.assertEqual(self.pool.active_count, MAX_STATE_CONNECTIONS)
        self.assertEqual(await self.peer(token=tokens[0]).closed(), 1013)
        self.assertEqual(await self.peer(token=tokens[-1]).closed(), 1013)
        self.assertTrue(all(not peer.task.done() for peer in peers))
        await peers[0].disconnect()
        replacement = self.peer(token=tokens[-1])
        await replacement.hello()
        await replacement.disconnect()
        await asyncio.gather(*(peer.disconnect() for peer in peers[1:]))

    async def test_unimplemented_messages_rejected_and_repeated_cleanup(self):
        token = self.token()
        for _ in range(12):
            peer = self.peer(token=token)
            await peer.hello()
            error = await peer.reply('{"version":"1.0","type":"control.request","payload":{}}')
            self.assertEqual(error["type"], "state.error")
            self.assertEqual(error["payload"]["error"]["code"], "UNSUPPORTED_TYPE")
            self.assertEqual(await peer.closed(), 1008)
            self.assertEqual(self.pool.active_count, 0)

    async def test_subscription_ack_sequence_and_no_sampling(self):
        token = self.token()
        peer = self.peer(token=token)
        stream = (await peer.hello())["stream_id"]
        with patch.object(self.gateway, "snapshot", side_effect=AssertionError("Subscription sampled data")):
            for seq, (kind, payload, interval, active) in enumerate((
                ("state.subscribe", {"group": "computing", "interval_ms": 100, "request_id": "r1"}, 1000, True),
                ("state.subscribe", {"group": "computing", "interval_ms": 2000, "request_id": "r2"}, 2000, True),
                ("state.unsubscribe", {"group": "computing", "request_id": "r3"}, None, False),
                ("state.subscribe", {"group": "test", "interval_ms": None}, None, True),
                ("state.unsubscribe", {"group": "test"}, None, False),
            ), start=2):
                ack = await peer.reply(encode_message(kind, payload, stream_id=stream))
                self.assertEqual((ack["type"], ack["stream_id"], ack["seq"]), ("state.subscription", stream, seq))
                self.assertEqual(ack["payload"]["interval_ms"], interval)
                self.assertEqual(ack["payload"]["active"], active)
                self.assertEqual(ack["payload"].get("request_id"), payload.get("request_id"))
        await peer.disconnect()

    async def test_invalid_subscription_error_stream_alive_and_exact_sequence(self):
        peer = self.peer(token=self.token())
        stream = (await peer.hello())["stream_id"]
        bad = await peer.reply(encode_message("state.subscribe", {"group": "unknown", "interval_ms": 1,
                                                                  "request_id": "bad1"}, stream_id=stream))
        self.assertEqual((bad["type"], bad["seq"]), ("state.error", 2))
        self.assertEqual(bad["payload"]["error"]["code"], "UNKNOWN_DATA_GROUP")
        self.assertEqual(bad["payload"]["error"]["request_id"], "bad1")
        malformed = await peer.reply(encode_message("state.subscribe", {"group": "test", "interval_ms": 1000},
                                                    stream_id=stream))
        self.assertEqual(malformed["payload"]["error"]["code"], "INVALID_REQUEST")
        self.assertEqual(malformed["seq"], 3)
        ack = await peer.reply(encode_message("state.subscribe", {"group": "test", "interval_ms": None}, stream_id=stream))
        self.assertEqual((ack["type"], ack["seq"]), ("state.subscription", 4))
        await peer.disconnect()

    async def test_wrong_stream_rejected_and_connection_closed(self):
        peer = self.peer(token=self.token())
        await peer.hello()
        error = await peer.reply(encode_message("state.subscribe", {"group": "computing", "interval_ms": 1000},
                                                stream_id="old-stream"))
        self.assertEqual(error["payload"]["error"]["code"], "INVALID_MESSAGE")
        self.assertEqual(await peer.closed(), 1008)

    async def test_revocation_prevents_late_ack(self):
        token = self.token()
        peer = self.peer(token=token)
        stream = (await peer.hello())["stream_id"]
        self.access.sessions.pop(token)
        await peer.incoming.put({"type": "websocket.receive", "text": encode_message(
            "state.subscribe", {"group": "computing", "interval_ms": 1000}, stream_id=stream)})
        self.assertEqual(await peer.closed(), 1008)

    async def test_cancelled_handler_releases_admission(self):
        token = self.token()
        peer = self.peer(token=token)
        await peer.hello()
        peer.task.cancel()
        await asyncio.gather(peer.task, return_exceptions=True)
        self.assertEqual(self.pool.active_count, 0)
        replacement = self.peer(token=token)
        await replacement.hello()
        await replacement.disconnect()

    async def test_gateway_failure_releases_admission(self):
        token = self.token()
        def unavailable():
            raise DataUnavailable("test unavailable")
        self.assertEqual(await self.peer(token=token, provider=unavailable).closed(), 1011)
        peer = self.peer(token=token)
        await peer.hello()
        await peer.disconnect()

    async def test_expired_before_upgrade_during_gateway_init(self):
        token = self.token()
        def revoke():
            self.access.sessions[token] = time.monotonic() - 1
            return self.gateway
        self.assertEqual(await self.peer(token=token, provider=revoke).closed(), 1008)

    async def test_loopback_requires_exact_origin_and_literal_local_host(self):
        self.access.origin = None
        for options in ({"origin": "http://evil.test", "host": "evil.test"},
                        {"origin": None, "host": "127.0.0.1:8000"},
                        {"origin": "http://evil.test", "host": "127.0.0.1:8000"}):
            peer = self.peer(client="127.0.0.1", scheme="ws", **options)
            self.assertEqual(await peer.closed(), 1008)
        peer = self.peer(client="127.0.0.1", scheme="ws", host="127.0.0.1:8000",
                         origin="http://127.0.0.1:8000")
        await peer.hello()
        duplicate = self.peer(client="127.0.0.1", scheme="ws", host="127.0.0.1:8000",
                              origin="http://127.0.0.1:8000")
        self.assertEqual(await duplicate.closed(), 1013)
        await peer.disconnect()


if __name__ == "__main__":
    unittest.main()
