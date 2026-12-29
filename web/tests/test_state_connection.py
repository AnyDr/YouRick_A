"""ASGI State lifecycle tests with real PreviewAccess checks; no device dispatch."""
import asyncio
import ipaddress
import os
import secrets
import time
from threading import Event
import unittest
from unittest.mock import patch, Mock, AsyncMock

from fastapi import Request, WebSocket

from app.gateways.data_gateway import DataUnavailable
from sdh_fixture import fixture_gateway
from app.protocol import ErrorCode, MAX_STATE_REQUEST_BYTES, ProtocolError, STATE_SERVER_TYPES, decode_message, encode_message
from app.sessions.preview import COOKIE, PreviewAccess, Role, Session
from app.sessions.state import MAX_STATE_CONNECTIONS, MAX_STATE_REQUESTS_PER_SECOND, StateConnections, StateRequestWindow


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
        self.sequence = 0
        self.stream = None

    def start(self, pool, access, provider):
        self.task = asyncio.create_task(pool.serve(self.socket, access, provider))
        return self

    async def event(self, timeout=4):
        return await asyncio.wait_for(self.outgoing.get(), timeout)

    async def hello(self):
        assert (await self.event())["type"] == "websocket.accept"
        message = await self.event()
        assert message["type"] == "websocket.send"
        hello = decode_message(message["text"], allowed_types=STATE_SERVER_TYPES)
        self.stream = hello["stream_id"]
        assert hello["seq"] == 1
        self.sequence = 1
        return hello

    async def next_message(self, timeout=4, *, include_heartbeat=False):
        deadline = asyncio.get_running_loop().time() + timeout
        while True:
            event = await self.event(max(0, deadline - asyncio.get_running_loop().time()))
            assert event["type"] == "websocket.send"
            message = decode_message(event["text"], allowed_types=STATE_SERVER_TYPES)
            assert message["stream_id"] == self.stream
            self.sequence += 1
            assert message["seq"] == self.sequence
            if include_heartbeat or message["type"] != "state.heartbeat":
                return message
            assert message["payload"] == {}

    async def reply(self, text):
        await self.incoming.put({"type": "websocket.receive", "text": text})
        return await self.next_message()

    async def disconnect(self):
        await self.incoming.put({"type": "websocket.disconnect", "code": 1000})
        await asyncio.wait_for(self.task, 4)

    async def closed(self):
        event = await self.event()
        assert event["type"] == "websocket.close"
        await asyncio.wait_for(self.task, 4)
        return event["code"]


async def subscribe_initial(peer, group, *, timeout=8):
    """Subscribe using authorized Registry metadata, then verify the initial snapshot."""
    name, interval = group["id"], group["interval_ms"]
    await peer.incoming.put({"type":"websocket.receive", "text":encode_message(
        "state.subscribe", {"group":name,"interval_ms":interval}, stream_id=peer.stream)})
    end = asyncio.get_running_loop().time() + timeout
    ack = False
    while asyncio.get_running_loop().time() < end:
        message = await peer.next_message(timeout=max(.01, end-asyncio.get_running_loop().time()))
        kind, body = message["type"], message["payload"]
        if body.get("group") != name:
            continue
        if kind == "state.subscription":
            if not (body["active"] is True and body["mode"] == group["mode"]
                    and body["interval_ms"] == interval):
                raise AssertionError("Unexpected subscription ACK: " + name)
            ack = True
        elif kind == "state.snapshot":
            if not ack or [r["id"] for r in body["records"]] != group["data_ids"]:
                raise AssertionError("Invalid initial snapshot: " + name)
            return body
        elif kind == "state.error":
            raise AssertionError("Initial state rejected: " + name)
    raise AssertionError("Initial state not synchronized: " + name)


async def wait_synchronized(pool, token, stream, *, timeout=1):
    """ASGI send can be observed just before the server marks the group settled."""
    async with asyncio.timeout(timeout):
        while not pool.synchronized(token, stream):
            await asyncio.sleep(.01)


class StateRequestWindowTests(unittest.TestCase):
    def test_rolling_window_boundary_and_bounded_history(self):
        window = StateRequestWindow()
        for _ in range(MAX_STATE_REQUESTS_PER_SECOND):
            window.admit(10.0)
        for _ in range(100):
            with self.assertRaises(ProtocolError) as error:
                window.admit(10.999)
            self.assertEqual(error.exception.code, ErrorCode.RATE_LIMITED)
            self.assertEqual(len(window._received), MAX_STATE_REQUESTS_PER_SECOND)
        window.admit(11.0)
        self.assertEqual(list(window._received), [11.0])
        for i in range(1, 100):
            window.admit(11.0 + i)
        self.assertEqual(len(window._received), 1)


class StateConnectionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        with patch.dict(os.environ, {"YORIK_PREVIEW_ORIGIN": ""}):
            self.access = PreviewAccess(native=Mock(available=True, session_event=AsyncMock()))
        self.access.origin = ORIGIN
        self.access.host = HOST
        self.access.network = ipaddress.IPv4Network("192.168.10.0/24")
        self.pool = StateConnections()
        self.gateway = fixture_gateway()
        self.peers = []

    async def asyncTearDown(self):
        for peer in self.peers:
            if not peer.task.done():
                peer.task.cancel()
                await asyncio.gather(peer.task, return_exceptions=True)
        await asyncio.wait_for(asyncio.gather(*list(self.pool._reads.values()), return_exceptions=True), 4)
        # A task may already be finished while its done callback is queued.
        await asyncio.sleep(0)
        self.assertFalse(self.pool._reads)
        self.assertEqual(self.pool.active_count, 0)

    def token(self):
        value = secrets.token_urlsafe(32)
        self.access.sessions[value] = Session(Role.INSPECTOR, time.monotonic() + 60)
        return value

    def peer(self, *, provider=None, **options):
        peer = SocketPeer(**options).start(self.pool, self.access, provider or (lambda: self.gateway))
        self.peers.append(peer)
        return peer

    async def test_link_end_diagnostics_without_cookie(self):
        token = self.token()
        peer = self.peer(token=token)
        await peer.hello()
        with self.assertLogs("app.sessions.state", level="WARNING") as logs:
            await peer.incoming.put({"type": "websocket.disconnect", "code": 4101})
            await asyncio.wait_for(peer.task, 4)
        line = "\n".join(logs.output)
        self.assertIn("STATE_LINK_END reason=peer_disconnect", line)
        self.assertIn("peer_code=4101", line)
        self.assertNotIn(token, line)

    async def test_authorized_hello_and_fresh_stream_on_reconnect(self):
        token = self.token()
        peer = self.peer(token=token)
        hello = await peer.hello()
        self.assertEqual((hello["version"], hello["type"], hello["seq"]), ("1.0", "state.hello", 1))
        payload = hello["payload"]
        self.assertEqual(payload["preview_generation"], self.gateway.generation)
        self.assertEqual(payload["registry_revision"], 11)
        self.assertIsNone(payload["robot_id"])
        self.assertFalse(payload["hardware_dispatch"])
        self.assertEqual(payload["mode"], "DEVELOPMENT")
        self.assertEqual(self.pool.active_count, 1)
        await peer.disconnect()
        self.assertEqual(self.pool.active_count, 0)
        again = self.peer(token=token)
        self.assertNotEqual((await again.hello())["stream_id"], hello["stream_id"])
        await again.disconnect()

    async def test_native_scope_requires_every_authorized_group_before_control(self):
        from app.gateways.data_gateway import DataGateway
        from app.sessions.permissions import registry_view
        from sdh_fixture import FixtureSdh

        # No isolated STATIC group: same Registry projection as the native
        # integration, with explicit synthetic source only for this unit test.
        gateway = DataGateway(sdh_consumer=FixtureSdh())
        roles = (Role.INSPECTOR,Role.DEVELOPER,Role.OBSERVER,Role.OBSERVER,Role.OBSERVER)
        sessions = []
        for role in roles:
            token = self.token()
            self.access.sessions[token] = Session(role, time.monotonic()+60)
            peer = self.peer(token=token, provider=lambda:gateway)
            groups = registry_view(gateway.registry_payload(), role)["groups"]
            self.assertEqual(len(groups),11 if role == Role.OBSERVER else 16)
            self.assertEqual(groups[-1]["id"],"storage_service_capacity" if role == Role.OBSERVER else "motion_diagnostics")
            sessions.append((peer,token,groups))

        await asyncio.gather(*(peer.hello() for peer,_,_ in sessions))

        async def incomplete(peer, token, groups):
            for group in groups[:-1]:
                await subscribe_initial(peer,group)
            self.assertFalse(self.pool.synchronized(token,peer.stream))

        await asyncio.gather(*(incomplete(*session) for session in sessions))
        self.assertEqual(self.pool.active_count,5)
        self.assertTrue(all(not self.pool.synchronized(token,peer.stream)
                            for peer,token,_ in sessions))

        async def complete(peer, token, groups):
            await subscribe_initial(peer,groups[-1])
            await wait_synchronized(self.pool,token,peer.stream)

        await asyncio.gather(*(complete(*session) for session in sessions))
        self.assertTrue(all(self.pool.synchronized(token,peer.stream)
                            for peer,token,_ in sessions))
        await asyncio.gather(*(peer.disconnect() for peer,_,_ in sessions))
        self.assertFalse(any(self.pool.synchronized(token,peer.stream)
                             for peer,token,_ in sessions))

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
        self.assertEqual((await self.access.logout(request)).status_code, 200)
        self.assertEqual(await peer.closed(), 1008)
        self.assertNotIn(token, self.access.sessions)

    async def test_session_expiry_closes_idle_peer(self):
        token = self.token()
        peer = self.peer(token=token)
        await peer.hello()
        self.access.sessions[token] = Session(Role.INSPECTOR, time.monotonic() - 1)
        self.assertEqual(await peer.closed(), 1008)

    async def test_duplicate_and_capacity_do_not_evict(self):
        # Synthetic sessions isolate WSS capacity from the independent role admission caps.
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

    async def test_idle_heartbeat_sequenced_without_acquisition(self):
        peer = self.peer(token=self.token())
        with patch.object(self.gateway, "snapshot", wraps=self.gateway.snapshot) as read:
            hello = await peer.hello()
            started = asyncio.get_running_loop().time()
            for seq in (2, 3):
                heartbeat = await peer.next_message(include_heartbeat=True)
                self.assertEqual((heartbeat["type"], heartbeat["seq"], heartbeat["payload"]),
                                 ("state.heartbeat", seq, {}))
                self.assertEqual(heartbeat["stream_id"], hello["stream_id"])
            self.assertGreaterEqual(asyncio.get_running_loop().time() - started, 1.8)
            read.assert_not_called()
        await peer.disconnect()

    async def test_ack_activity_postpones_heartbeat(self):
        peer = self.peer(token=self.token())
        stream = (await peer.hello())["stream_id"]
        req = encode_message("state.unsubscribe", {"group": "test"}, stream_id=stream)
        for _ in range(3):
            await asyncio.sleep(.35)
            await peer.incoming.put({"type": "websocket.receive", "text": req})
            ack = await peer.next_message(include_heartbeat=True)
            self.assertEqual(ack["type"], "state.subscription")
        self.assertEqual((await peer.next_message(include_heartbeat=True))["type"], "state.heartbeat")
        await peer.disconnect()

    async def test_snapshot_activity_postpones_heartbeat(self):
        peer = self.peer(token=self.token())
        stream = (await peer.hello())["stream_id"]
        loop = asyncio.get_running_loop()
        sample = loop.create_future()
        body = self.gateway.snapshot("test")
        with patch.object(self.pool, "_read", return_value=sample):
            await peer.reply(encode_message("state.subscribe", {"group": "test", "interval_ms": None},
                                            stream_id=stream))
            await asyncio.sleep(.4)
            sample.set_result(body)
            # A completed read must interrupt the wait for incoming traffic.
            snapshot = await peer.next_message(timeout=.35, include_heartbeat=True)
            self.assertEqual(snapshot["type"], "state.snapshot")
            self.assertEqual(snapshot["payload"], body)
            sent = loop.time()
            heartbeat = await peer.next_message(include_heartbeat=True)
            self.assertEqual(heartbeat["type"], "state.heartbeat")
            self.assertGreaterEqual(loop.time() - sent, .9)
        await peer.disconnect()

    async def test_heartbeat_during_pending_gateway_read(self):
        peer = self.peer(token=self.token())
        stream = (await peer.hello())["stream_id"]
        release = Event()
        started = Event()
        original = self.gateway.snapshot
        def read(group):
            started.set()
            if not release.wait(5):
                raise DataUnavailable("test reader timeout")
            return original(group)
        with patch.object(self.gateway, "snapshot", side_effect=read) as mock:
            try:
                ack = await peer.reply(encode_message("state.subscribe", {"group": "network", "interval_ms": None},
                                                      stream_id=stream))
                self.assertEqual(ack["type"], "state.subscription")
                self.assertEqual((await peer.next_message(include_heartbeat=True))["type"], "state.heartbeat")
                self.assertTrue(started.is_set())
                self.assertEqual(mock.call_count, 1)
                self.assertIn("network", self.pool._reads)
            finally:
                release.set()
            self.assertEqual((await peer.next_message())["type"], "state.snapshot")
        await peer.disconnect()

    async def test_subscription_ack_then_all_group_snapshots(self):
        peer = self.peer(token=self.token())
        stream = (await peer.hello())["stream_id"]
        ids = set()
        for group, interval, count in (("computing",100,8),("identity",None,3),("safety",None,1),("storage",100,2),
                                       ("storage_capacity",None,1),("network",None,1),("network_profile",None,1),("dji_battery",1000,5),("motion_velocity",100,9),("motion_imu",100,9),("motion_diagnostics",1000,1),("test",None,20)):
            # Exercise all groups without violating the existing 20 requests/s
            # limit (subscribe + unsubscribe per group).
            if group == "motion_imu":
                await asyncio.sleep(1.05)
            ack = await peer.reply(encode_message("state.subscribe", {"group": group, "interval_ms": interval},
                                                  stream_id=stream))
            self.assertEqual(ack["type"], "state.subscription")
            snapshot = await peer.next_message()
            self.assertEqual(snapshot["type"], "state.snapshot")
            payload = snapshot["payload"]
            self.assertEqual(payload["group"], group)
            self.assertEqual(len(payload["records"]), count)
            self.assertEqual(payload["preview_generation"], self.gateway.generation)
            self.assertEqual(payload["registry_revision"], 11)
            self.assertTrue(all(r["source"] == ("TEST" if group == "test" else "LIVE") for r in payload["records"]))
            ids.update(r["id"] for r in payload["records"])
            ack = await peer.reply(encode_message("state.unsubscribe", {"group": group}, stream_id=stream))
            self.assertEqual((ack["type"], ack["payload"]["active"]), ("state.subscription", False))
        self.assertEqual(len(ids), 61)
        await peer.disconnect()

    async def test_static_once_duplicate_subscribe_and_unsubscribe(self):
        peer = self.peer(token=self.token())
        stream = (await peer.hello())["stream_id"]
        req = encode_message("state.subscribe", {"group": "test", "interval_ms": None}, stream_id=stream)
        with patch.object(self.gateway, "snapshot", wraps=self.gateway.snapshot) as read:
            self.assertEqual((await peer.reply(req))["type"], "state.subscription")
            self.assertEqual((await peer.next_message())["type"], "state.snapshot")
            self.assertEqual((await peer.reply(req))["type"], "state.subscription")
            self.assertEqual((await peer.next_message(include_heartbeat=True))["type"], "state.heartbeat")
            self.assertEqual(read.call_count, 1)
            await peer.reply(encode_message("state.unsubscribe", {"group": "test"}, stream_id=stream))
            await peer.reply(req)
            self.assertEqual((await peer.next_message())["type"], "state.snapshot")
            self.assertEqual(read.call_count, 2)
        await peer.disconnect()

    async def test_delta_only_new_sequence_and_full_group(self):
        peer = self.peer(token=self.token())
        stream = (await peer.hello())["stream_id"]
        original = self.gateway.snapshot
        first = original("computing")
        calls = 0
        def read(group):
            nonlocal calls
            calls += 1
            return first if calls <= 2 else original(group)
        with patch.object(self.gateway, "snapshot", side_effect=read):
            await peer.reply(encode_message("state.subscribe", {"group": "computing", "interval_ms": 1000},
                                            stream_id=stream))
            initial = await peer.next_message()
            delta = await peer.next_message(timeout=8)
            self.assertEqual(initial["type"], "state.snapshot")
            self.assertEqual(delta["type"], "state.delta")
            self.assertGreater(delta["payload"]["sample_sequence"], initial["payload"]["sample_sequence"])
            self.assertEqual(len(delta["payload"]["records"]), 8)
            self.assertGreaterEqual(calls, 3)
        await peer.disconnect()

    async def test_program_on_change_without_periodic_delivery(self):
        peer = self.peer(token=self.token())
        stream = (await peer.hello())["stream_id"]
        source = self.gateway._sdh
        man = {"mode":"MAN", "program":"IDLE", "revision":1}
        auto = {**man,"mode":"AUTO","revision":2}
        source.publish_program(man)
        ack = await peer.reply(encode_message("state.subscribe", {"group":"program","interval_ms":None},
                                             stream_id=stream))
        self.assertEqual(ack["payload"]["mode"], "ON_CHANGE")
        initial = await peer.next_message(timeout=.35)
        self.assertEqual(initial["payload"]["records"][0]["value"], man)
        with patch.object(self.gateway, "snapshot", wraps=self.gateway.snapshot) as read:
            with self.assertRaises(TimeoutError):
                await peer.next_message(timeout=1.2) # heartbeat alone does not read Program
            read.assert_not_called()
            await asyncio.to_thread(source.publish_program, auto)
            delta = await peer.next_message(timeout=.35)
            self.assertEqual((delta["type"], delta["payload"]["records"][0]["value"]), ("state.delta", auto))
            await asyncio.to_thread(source.publish_program, auto)
            evidence = await peer.next_message(timeout=.35)
            self.assertEqual((evidence["type"], evidence["payload"]["event"]), ("state.event", "SOURCE_FRESHNESS"))
            self.assertNotIn("value", evidence["payload"]["records"][0])
            await asyncio.to_thread(source.publish_program, auto, available=False)
            loss = await peer.next_message(timeout=.35)
            self.assertEqual(loss["payload"]["records"][0]["validity"], "SIGNAL_LOST")
            await asyncio.to_thread(source.publish_program, auto)
            recovery = await peer.next_message(timeout=.35)
            self.assertEqual(recovery["payload"]["records"][0]["validity"], "VALID")
            await asyncio.to_thread(source.publish_program, None)
            unknown = await peer.next_message(timeout=.35)
            self.assertEqual(unknown["payload"]["records"][0]["validity"], "UNKNOWN")
            await asyncio.to_thread(source.publish_program, None)
            evidence = await peer.next_message(timeout=.35)
            self.assertEqual((evidence["type"], evidence["payload"]["event"]), ("state.event", "SOURCE_FRESHNESS"))
            self.assertNotIn("value", evidence["payload"]["records"][0])
            self.assertNotIn("validity", evidence["payload"]["records"][0])
            await peer.reply(encode_message("state.unsubscribe", {"group":"program"}, stream_id=stream))
            read.reset_mock()
            await asyncio.to_thread(source.publish_program, man)
            with self.assertRaises(TimeoutError):
                await peer.next_message(timeout=.2)
            read.assert_not_called()
        await peer.disconnect()
        self.assertFalse(source.watchers)

    async def test_network_profile_event_revision_transition_and_no_unrelated_delivery(self):
        peer = self.peer(token=self.token())
        stream = (await peer.hello())["stream_id"]
        source = self.gateway._sdh
        profile = "network.profile"
        initial = source.values[profile]
        req = encode_message("state.subscribe", {"group":"network_profile","interval_ms":None}, stream_id=stream)
        ack = await peer.reply(req)
        self.assertEqual(ack["payload"]["mode"], "ON_CHANGE")
        self.assertEqual((await peer.next_message())["payload"]["records"][0]["value"], initial)
        with patch.object(self.gateway,"snapshot",wraps=self.gateway.snapshot) as read:
            await asyncio.to_thread(source.publish,"network.interfaces",{"interfaces":[]})
            with self.assertRaises(TimeoutError):
                await peer.next_message(timeout=.2)
            read.assert_not_called()
            transition = {**initial,"active":None,"phase":"TRANSITION","status_revision":"1-2-3-4-6"}
            await asyncio.to_thread(source.publish,profile,transition)
            delta = await peer.next_message(timeout=.35)
            self.assertEqual((delta["type"],delta["payload"]["records"][0]["value"]),("state.delta",transition))
            await asyncio.to_thread(source.publish,profile,transition)
            fresh = await peer.next_message(timeout=.35)
            self.assertEqual((fresh["type"],fresh["payload"]["event"]),("state.event","SOURCE_FRESHNESS"))
            self.assertNotIn("value",fresh["payload"]["records"][0])
            await asyncio.to_thread(source.publish,profile,None)
            loss = await peer.next_message(timeout=.35)
            self.assertEqual(loss["payload"]["records"][0]["validity"],"UNKNOWN")
        await peer.disconnect()

    async def test_group_failure_isolated_and_recovers(self):
        peer = self.peer(token=self.token())
        stream = (await peer.hello())["stream_id"]
        original = self.gateway.snapshot
        calls = 0
        def read(group):
            nonlocal calls
            if group == "computing":
                calls += 1
                if calls <= 2:
                    raise DataUnavailable("test failure")
            return original(group)
        with patch.object(self.gateway, "snapshot", side_effect=read):
            await peer.reply(encode_message("state.subscribe", {"group": "computing", "interval_ms": 1000},
                                            stream_id=stream))
            error = await peer.next_message()
            self.assertEqual(error["payload"]["group"], "computing")
            self.assertEqual(error["payload"]["error"]["code"], "DATA_UNAVAILABLE")
            await peer.reply(encode_message("state.subscribe", {"group": "network", "interval_ms": None},
                                            stream_id=stream))
            other = await peer.next_message()
            self.assertEqual((other["type"], other["payload"]["group"]), ("state.snapshot", "network"))
            for _ in range(8):
                result = await peer.next_message()
                self.assertNotEqual(result["type"], "state.error")  # repeated failure suppressed
                if result["payload"]["group"] == "computing":
                    self.assertEqual(result["type"], "state.snapshot")
                    break
            else:
                self.fail("Computing did not recover")
        await peer.disconnect()

    async def test_shared_read_two_clients_and_late_unsubscribe(self):
        first, second = self.peer(token=self.token()), self.peer(token=self.token())
        streams = [(await peer.hello())["stream_id"] for peer in (first, second)]
        started, release = Event(), Event()
        original = self.gateway.snapshot
        def read(group):
            started.set()
            if not release.wait(3):
                raise DataUnavailable("test reader timeout")
            return original(group)
        with patch.object(self.gateway, "snapshot", side_effect=read) as mock:
            try:
                for peer, stream in zip((first, second), streams):
                    ack = await peer.reply(encode_message("state.subscribe", {"group": "network", "interval_ms": None},
                                                          stream_id=stream))
                    self.assertEqual(ack["type"], "state.subscription")
                self.assertTrue(await asyncio.to_thread(started.wait, 1))
                ack = await first.reply(encode_message("state.unsubscribe", {"group": "network"}, stream_id=streams[0]))
                self.assertFalse(ack["payload"]["active"])
                self.assertEqual(mock.call_count, 1)
            finally:
                release.set()
            other = await second.next_message()
            self.assertEqual(other["type"], "state.snapshot")
            with self.assertRaises(TimeoutError):
                await first.next_message(timeout=.1)
            self.assertEqual(mock.call_count, 1)
        await first.disconnect()
        await second.disconnect()

    async def test_slow_group_wait_expires_without_blocking_healthy_group(self):
        peer = self.peer(token=self.token())
        stream = (await peer.hello())["stream_id"]
        release = Event()
        original = self.gateway.snapshot
        def read(group):
            if group == "computing":
                if not release.wait(3):
                    raise DataUnavailable("test timeout")
            return original(group)
        with patch("app.sessions.state.SAMPLE_WAIT_SECONDS", .2), patch.object(self.gateway, "snapshot", side_effect=read):
            try:
                await peer.reply(encode_message("state.subscribe", {"group": "computing", "interval_ms": 1000},
                                                stream_id=stream))
                err = await peer.next_message()
                self.assertEqual((err["type"], err["payload"]["group"]), ("state.error", "computing"))
                await peer.reply(encode_message("state.subscribe", {"group": "network", "interval_ms": None},
                                                stream_id=stream))
                other = await peer.next_message()
                self.assertEqual((other["type"], other["payload"]["group"]), ("state.snapshot", "network"))
                self.assertIn("computing", self.pool._reads)
            finally:
                release.set()
        await peer.disconnect()

    async def test_resync_all_active_groups_cached_snapshot_and_no_mutation(self):
        peer = self.peer(token=self.token())
        stream = (await peer.hello())["stream_id"]
        groups = ("computing", "storage", "network", "test")
        samples = {group: self.gateway.snapshot(group) for group in groups}
        with patch.object(self.gateway, "snapshot", side_effect=lambda group: samples[group]) as read:
            for group in groups:
                await peer.reply(encode_message("state.subscribe", {
                    "group": group, "interval_ms": None if group in ("test","network") else 60000}, stream_id=stream))
                initial = await peer.next_message()
                self.assertEqual((initial["type"], initial["payload"]), ("state.snapshot", samples[group]))
            await peer.incoming.put({"type": "websocket.receive", "text": encode_message(
                "state.resync", {"request_id": "sync1"}, stream_id=stream)})
            seen = set()
            for _ in groups:
                snapshot = await peer.next_message()
                body = snapshot["payload"]
                group = body["group"]
                self.assertEqual(snapshot["type"], "state.snapshot")
                self.assertEqual(body, {**samples[group], "request_id": "sync1"})
                self.assertNotIn(group, seen)
                self.assertNotIn("request_id", samples[group])
                seen.add(group)
            self.assertEqual(seen, set(groups))
            self.assertEqual(read.call_count, 8)
            self.assertEqual((await peer.next_message(include_heartbeat=True))["type"], "state.heartbeat")
            self.assertEqual(read.call_count, 8)
        await peer.disconnect()

    async def test_resync_adopts_already_pending_group_read(self):
        peer = self.peer(token=self.token())
        stream = (await peer.hello())["stream_id"]
        loop = asyncio.get_running_loop()
        sample = loop.create_future()
        body = self.gateway.snapshot("test")
        # Deliberately keep the mocked read blocked across multiple ASGI turns;
        # the production timeout is covered separately.
        with patch("app.sessions.state.SAMPLE_WAIT_SECONDS", 8), \
                patch.object(self.pool, "_read", return_value=sample) as read:
            await peer.reply(encode_message("state.subscribe", {"group": "test", "interval_ms": None},
                                            stream_id=stream))
            self.assertEqual((await peer.next_message(include_heartbeat=True))["type"], "state.heartbeat")
            self.assertEqual(read.call_count, 1)
            await peer.incoming.put({"type": "websocket.receive", "text": encode_message(
                "state.resync", {"request_id": "pending"}, stream_id=stream)})
            # Send another request to establish that Resync was processed
            # while the original sample was still pending.
            overlap = await peer.reply(encode_message("state.resync", {"request_id": "overlap"}, stream_id=stream))
            self.assertEqual(overlap["payload"]["error"]["code"], "RATE_LIMITED")
            sample.set_result(body)
            snapshot = await peer.next_message()
            self.assertEqual((snapshot["type"], snapshot["payload"]),
                             ("state.snapshot", {**body, "request_id": "pending"}))
            self.assertEqual(read.call_count, 1)
        await peer.disconnect()

    async def test_resync_failure_same_sequence_cannot_recover_and_new_sample_snapshots(self):
        peer = self.peer(token=self.token())
        stream = (await peer.hello())["stream_id"]
        first = self.gateway.snapshot("computing")
        newer = {**first, "sample_sequence": first["sample_sequence"] + 1}
        def req(id):
            return encode_message("state.resync", {"request_id": id}, stream_id=stream)
        sub = encode_message("state.subscribe", {"group": "computing", "interval_ms": 60000}, stream_id=stream)
        with patch.object(self.gateway, "snapshot", side_effect=[first, DataUnavailable("test failure"), first, newer]):
            await peer.reply(sub)
            self.assertEqual((await peer.next_message())["payload"], first)
            for request_id in ("fail", "cached"):
                if request_id == "cached":
                    await asyncio.sleep(1.05)  # Accepted Resync cadence, not a bypass.
                result = await peer.reply(req(request_id))
                self.assertEqual((result["type"], result["payload"]["group"]), ("state.error", "computing"))
                self.assertEqual(result["payload"]["error"]["code"], "DATA_UNAVAILABLE")
                self.assertEqual(result["payload"]["error"]["request_id"], request_id)
            # No additional Resync request needed: the next periodic success
            # after a failed Resync owes a Snapshot, not a Delta.
            await peer.reply(encode_message("state.subscribe", {"group": "computing", "interval_ms": 1000},
                                            stream_id=stream))
            recovered = await peer.next_message(timeout=6)
            self.assertEqual((recovered["type"], recovered["payload"]), ("state.snapshot", newer))
        await peer.disconnect()

    async def test_resync_overlap_heartbeat_unsubscribe_and_late_read(self):
        peer = self.peer(token=self.token())
        stream = (await peer.hello())["stream_id"]
        sub = encode_message("state.subscribe", {"group": "test", "interval_ms": None}, stream_id=stream)
        await peer.reply(sub)
        await peer.next_message()
        original = self.gateway.snapshot
        release = Event()
        started = Event()
        def read(group):
            started.set()
            if not release.wait(5):
                raise DataUnavailable("test timeout")
            return original(group)
        with patch.object(self.gateway, "snapshot", side_effect=read) as mock:
            try:
                await peer.incoming.put({"type": "websocket.receive", "text": encode_message(
                    "state.resync", {"request_id": "r1"}, stream_id=stream)})
                error = await peer.reply(encode_message("state.resync", {"request_id": "r2"}, stream_id=stream))
                self.assertEqual(error["payload"]["error"]["code"], "RATE_LIMITED")
                self.assertEqual(error["payload"]["error"]["request_id"], "r2")
                self.assertEqual((await peer.next_message(include_heartbeat=True))["type"], "state.heartbeat")
                self.assertTrue(started.is_set())
                self.assertEqual(mock.call_count, 1)
                ack = await peer.reply(encode_message("state.unsubscribe", {"group": "test"}, stream_id=stream))
                self.assertFalse(ack["payload"]["active"])
            finally:
                release.set()
            with self.assertRaises(TimeoutError):
                await peer.next_message(timeout=.2)
            error = await peer.reply(encode_message("state.resync", {"request_id": "r3"}, stream_id=stream))
            self.assertEqual(error["payload"]["error"]["code"], "INVALID_REQUEST")
            self.assertEqual(mock.call_count, 1)
        await peer.disconnect()

    async def test_resync_rejects_bad_request_and_wrong_stream(self):
        peer = self.peer(token=self.token())
        stream = (await peer.hello())["stream_id"]
        for payload in ({}, {"request_id": "empty"}):
            result = await peer.reply(encode_message("state.resync", payload, stream_id=stream))
            self.assertEqual(result["payload"]["error"]["code"], "INVALID_REQUEST")
        result = await peer.reply(encode_message("state.resync", {"request_id": "wrong"}, stream_id="old-stream"))
        self.assertEqual(result["payload"]["error"]["code"], "INVALID_MESSAGE")
        self.assertEqual(await peer.closed(), 1008)

    async def test_resync_logout_while_read_pending(self):
        token = self.token()
        peer = self.peer(token=token)
        stream = (await peer.hello())["stream_id"]
        await peer.reply(encode_message("state.subscribe", {"group": "test", "interval_ms": None}, stream_id=stream))
        await peer.next_message()
        release = Event()
        started = Event()
        original = self.gateway.snapshot
        def read(group):
            started.set()
            if not release.wait(5):
                raise DataUnavailable("test timeout")
            return original(group)
        with patch.object(self.gateway, "snapshot", side_effect=read):
            try:
                await peer.incoming.put({"type": "websocket.receive", "text": encode_message(
                    "state.resync", {"request_id": "r1"}, stream_id=stream)})
                self.assertEqual((await peer.next_message(include_heartbeat=True))["type"], "state.heartbeat")
                self.assertTrue(started.is_set())
                request = Request({**peer.scope, "type": "http", "method": "POST", "scheme": "https"})
                self.assertEqual((await self.access.logout(request)).status_code, 200)
                self.assertEqual(await peer.closed(), 1008)
            finally:
                release.set()

    async def test_oversized_request_closes_before_gateway_read(self):
        peer = self.peer(token=self.token())
        await peer.hello()
        with patch.object(self.gateway, "snapshot", wraps=self.gateway.snapshot) as read:
            error = await peer.reply("x" * (MAX_STATE_REQUEST_BYTES + 1))
            self.assertEqual(error["payload"]["error"]["code"], "MESSAGE_TOO_LARGE")
            self.assertEqual(await peer.closed(), 1009)
            read.assert_not_called()

    async def test_flood_only_offending_connection_closes(self):
        offender = self.peer(token=self.token())
        healthy = self.peer(token=self.token())
        stream = (await offender.hello())["stream_id"]
        other = (await healthy.hello())["stream_id"]
        text = encode_message("state.unsubscribe", {"group": "test"}, stream_id=stream)
        for _ in range(MAX_STATE_REQUESTS_PER_SECOND + 1):
            offender.incoming.put_nowait({"type": "websocket.receive", "text": text})
        for _ in range(MAX_STATE_REQUESTS_PER_SECOND):
            self.assertEqual((await offender.next_message())["type"], "state.subscription")
        self.assertEqual((await offender.next_message())["payload"]["error"]["code"], "RATE_LIMITED")
        self.assertEqual(await offender.closed(), 1008)
        self.assertEqual(self.pool.active_count, 1)
        ack = await healthy.reply(encode_message("state.unsubscribe", {"group": "test"}, stream_id=other))
        self.assertEqual(ack["type"], "state.subscription")
        await healthy.disconnect()

    async def test_resync_cadence_rejected_without_disconnect_or_acquisition(self):
        peer = self.peer(token=self.token())
        stream = (await peer.hello())["stream_id"]
        sub = encode_message("state.subscribe", {"group": "test", "interval_ms": None}, stream_id=stream)
        # Exact one-second boundary is tested on the plan with a deterministic clock.
        # Hold the interval for this integration check so executor wakeup cannot mask denial.
        with patch("app.sessions.subscriptions.RESYNC_INTERVAL_SECONDS", 60), \
                patch.object(self.gateway, "snapshot", wraps=self.gateway.snapshot) as read:
            await peer.reply(sub)
            await peer.next_message()
            first = await peer.reply(encode_message("state.resync", {"request_id": "r1"}, stream_id=stream))
            self.assertEqual(first["type"], "state.snapshot")
            rejected = await peer.reply(encode_message("state.resync", {"request_id": "r2"}, stream_id=stream))
            self.assertEqual(rejected["payload"]["error"]["code"], "RATE_LIMITED")
            self.assertEqual(rejected["payload"]["error"]["request_id"], "r2")
            self.assertEqual(read.call_count, 2)
            self.assertEqual((await peer.reply(sub))["type"], "state.subscription")
            self.assertEqual(read.call_count, 2)
        await peer.disconnect()

    async def test_slow_send_timeout_does_not_block_healthy_peer(self):
        slow = self.peer(token=self.token())
        healthy = self.peer(token=self.token())
        stream = (await slow.hello())["stream_id"]
        other = (await healthy.hello())["stream_id"]
        blocked = asyncio.Event()
        async def stall(_text):
            blocked.set()
            await asyncio.Future()
        req = encode_message("state.unsubscribe", {"group": "test"}, stream_id=stream)
        with patch.object(slow.socket, "send_text", side_effect=stall):
            slow.incoming.put_nowait({"type": "websocket.receive", "text": req})
            await asyncio.wait_for(blocked.wait(), 2)
            ack = await healthy.reply(encode_message("state.unsubscribe", {"group": "test"}, stream_id=other))
            self.assertEqual(ack["type"], "state.subscription")
            # Use production 3 s send/close budgets; no sub-second timeout mock.
            close = await slow.event(timeout=8)
            self.assertEqual((close["type"], close["code"]), ("websocket.close", 1011))
            await asyncio.wait_for(slow.task, 4)
            self.assertEqual(self.pool.active_count, 1)
        await healthy.disconnect()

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
            self.access.sessions[token] = Session(Role.INSPECTOR, time.monotonic() - 1)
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
