"""Authenticated State synchronization plus independent logical Control WSS."""
import asyncio
import ipaddress
import os
import secrets
import time
import unittest
from unittest.mock import patch

from app.gateways.data_gateway import DataGateway
from app.protocol import CONTROL_SERVER_TYPES, decode_message, encode_message
from app.sessions.control import ControlConnections
from app.sessions.preview import PreviewAccess, Role, Session
from app.sessions.state import StateConnections
from test_state_connection import SocketPeer, HOST, ORIGIN


class ControlConnectionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.state=StateConnections()
        self.controls=ControlConnections(self.state,lambda:True)
        with patch.dict(os.environ,{"YORIK_PREVIEW_ORIGIN":""}):
            self.access=PreviewAccess(recovery_ready=self.controls.recovery_ready)
        self.access.origin=ORIGIN
        self.access.host=HOST
        self.access.network=ipaddress.IPv4Network("192.168.10.0/24")
        self.peers=[]

    async def asyncTearDown(self):
        for peer in self.peers:
            if not peer.task.done():
                peer.task.cancel()
                await asyncio.gather(peer.task,return_exceptions=True)

    def token(self,role):
        token=secrets.token_urlsafe(32)
        self.access.sessions[token]=Session(role,time.monotonic()+60)
        return token

    def control(self,token,**kwargs):
        peer=SocketPeer(token=token,**kwargs)
        peer.task=asyncio.create_task(self.controls.serve(peer.socket,self.access))
        self.peers.append(peer)
        return peer

    async def message(self,peer):
        event=await peer.event()
        self.assertEqual(event["type"],"websocket.send")
        return decode_message(event["text"],allowed_types=CONTROL_SERVER_TYPES)

    async def hello(self,peer):
        self.assertEqual((await peer.event())["type"],"websocket.accept")
        hello=await self.message(peer)
        self.assertEqual((hello["type"],hello["seq"]),("control.hello",1))
        peer.stream=hello["stream_id"]

    async def send(self,peer,kind,payload):
        await peer.incoming.put({"type":"websocket.receive","text":encode_message(kind,payload,stream_id=peer.stream)})
        reply=await self.message(peer)
        self.assertEqual(reply["type"],"control.snapshot")
        self.assertEqual(reply["stream_id"],peer.stream)
        return reply["payload"]

    async def bind(self,token,role):
        # Actual State socket emits all allowed baseline groups, not a forged client flag.
        state=SocketPeer(token=token).start(self.state,self.access,lambda:DataGateway())
        self.peers.append(state)
        stream=(await state.hello())["stream_id"]
        for group,interval in (("test",None),("computing",60000),("storage",60000),("network",60000)):
            ack=await state.reply(encode_message("state.subscribe",{"group":group,"interval_ms":interval},stream_id=stream))
            self.assertEqual(ack["type"],"state.subscription")
            sample=await state.next_message()
            self.assertEqual(sample["payload"]["group"],group)
        self.assertTrue(self.state.synchronized(token,stream))
        peer=self.control(token)
        await self.hello(peer)
        return state,peer,await self.send(peer,"control.bind",{"state_stream":stream})

    async def test_capture_receipt_nonblocking_and_original_authority_epoch(self):
        from app.gateways.capture_gateway import CaptureGateway
        from test_capture_gateway import Bridge, uid, until
        from pathlib import Path
        bridge = Bridge()
        path = Path.home().resolve() / "yorik-vision-control-test" / "worker.sock"
        gateway = CaptureGateway(path, media_root=path.parent / "storage", bridge_factory=lambda _: bridge)
        self.addAsyncCleanup(gateway.close)
        blocked = asyncio.Event()
        async def probe(origin):
            return await blocked.wait()
        self.controls.capture = gateway
        self.controls.network_local_idle = lambda: True
        self.controls.network_probe = probe
        token = self.token(Role.INSPECTOR)
        state, peer, held = await self.bind(token, Role.INSPECTOR)
        payload = {"command_id": "camera.capture", "request_id": uid(),
                   "generation": held["generation"], "lease_id": held["lease_id"],
                   "camera_id": "CAM01", "preset_id": "L09_BENCH", "preset_revision": 1}
        async def request(data):
            await peer.incoming.put({"type": "websocket.receive", "text": encode_message(
                "control.request", data, stream_id=peer.stream)})
            reply = await self.message(peer)
            self.assertEqual(reply["type"], "control.receipt")
            return reply["payload"]
        self.assertEqual((await request(payload))["state"], "RECEIVED")
        self.assertTrue((await self.send(peer, "control.heartbeat",
                       {"generation": held["generation"], "lease_id": held["lease_id"], "sequence": 1}))["accepted"])
        self.assertEqual((await request({**payload, "request_id": uid(), "lease_id": uid().replace("-", "")}))
                         ["error_code"], "AUTHORITY_DENIED")
        blocked.set()
        await until(lambda: not gateway._active())
        self.assertEqual((await gateway.query(payload["request_id"])).state, "COMPLETED")
        self.assertEqual(bridge.calls.count("start"), 1)
        await peer.disconnect()
        await state.disconnect()

    async def test_unbound_observer_wrong_origin_and_forged_stream_denied(self):
        observer=self.control(self.token(Role.OBSERVER))
        self.assertEqual(await observer.closed(),1008)
        token=self.token(Role.INSPECTOR)
        wrong=self.control(token,origin="https://other.invalid")
        self.assertEqual(await wrong.closed(),1008)
        peer=self.control(token)
        await self.hello(peer)
        await peer.incoming.put({"type":"websocket.receive","text":encode_message("control.bind",{"state_stream":"fake"},stream_id=peer.stream)})
        self.assertEqual(await peer.closed(),1008)
        self.assertEqual(self.access.ownership.snapshot().state,"FREE")

    async def test_real_state_sync_takeover_release_and_auto_return(self):
        it=self.token(Role.INSPECTOR)
        state,i,held=await self.bind(it,Role.INSPECTOR)
        self.assertTrue(held["owned"])
        self.assertTrue((await self.send(i,"control.heartbeat",{"generation":held["generation"],"lease_id":held["lease_id"],"sequence":1}))["accepted"])
        dt=self.token(Role.DEVELOPER)
        # A real terminal continues heartbeats while another terminal synchronizes.
        done=asyncio.Event()
        async def pulse():
            seq=1
            while not done.is_set():
                seq+=1
                await self.send(i,"control.heartbeat",{"generation":held["generation"],"lease_id":held["lease_id"],"sequence":seq})
                await asyncio.sleep(.2)
        heartbeat=asyncio.create_task(pulse())
        try:
            ds,d,other=await self.bind(dt,Role.DEVELOPER)
        finally:
            done.set()
            await heartbeat
        self.assertFalse(other["owned"])
        self.assertEqual(other["owner_role"],"INSPECTOR")
        self.assertIsNone(other["lease_id"])
        took=await self.send(d,"control.take",{"generation":other["generation"]})
        self.assertTrue(took["owned"])
        self.assertNotEqual(took["generation"],held["generation"])
        stale=await self.send(i,"control.heartbeat",{"generation":held["generation"],"lease_id":held["lease_id"],"sequence":2})
        self.assertFalse(stale["accepted"])
        self.assertFalse(stale["owned"])
        blocked=await self.send(i,"control.take",{"generation":took["generation"]})
        self.assertFalse(blocked["accepted"])
        self.assertFalse(blocked["owned"])
        await d.disconnect()
        reservation=await self.send(i,"control.status",{})
        self.assertEqual(reservation["state"],"RESERVED")
        self.assertEqual(reservation["reserved_role"],"DEVELOPER")
        self.assertGreater(reservation["reservation_seconds"],0)
        self.assertFalse(reservation["owned"])
        # New Control socket binds to the same synchronized State stream/session.
        d=self.control(dt)
        await self.hello(d)
        restored=await self.send(d,"control.bind",{"state_stream":ds.stream})
        self.assertTrue(restored["owned"])
        self.assertNotEqual(restored["lease_id"],took["lease_id"])
        took=restored
        self.assertEqual((await self.send(i,"control.status",{}))["owner_role"],"DEVELOPER")
        released=await self.send(d,"control.release",{"generation":took["generation"],"lease_id":took["lease_id"]})
        self.assertEqual(released["state"],"INHIBITED")
        reacquired=await self.send(i,"control.status",{})
        self.assertTrue(reacquired["owned"])
        await i.disconnect()
        self.assertEqual(self.access.ownership.snapshot().state,"RESERVED")
        reservation=await self.send(d,"control.status",{})
        self.assertEqual(reservation["state"],"RESERVED")
        self.assertEqual(reservation["reserved_role"],"INSPECTOR")
        await d.disconnect()
        await state.disconnect()
        await ds.disconnect()

    async def test_state_loss_revokes_and_same_session_reconnect_gets_fresh_lease(self):
        token=self.token(Role.INSPECTOR)
        state,peer,held=await self.bind(token,Role.INSPECTOR)
        await state.disconnect()
        await peer.incoming.put({"type":"websocket.receive","text":encode_message("control.heartbeat",{"generation":held["generation"],"lease_id":held["lease_id"],"sequence":1},stream_id=peer.stream)})
        self.assertEqual(await peer.closed(),1008)
        self.assertEqual(self.access.ownership.snapshot().state,"RESERVED")
        state,peer,view=await self.bind(token,Role.INSPECTOR)
        self.assertTrue(view["owned"])
        self.assertEqual(view["state"],"HELD")
        self.assertNotEqual(view["lease_id"],held["lease_id"])
        await peer.disconnect()
        await state.disconnect()
