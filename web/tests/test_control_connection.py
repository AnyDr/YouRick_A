"""Authenticated State synchronization plus independent logical Control WSS."""
import asyncio
import ipaddress
import os
import secrets
import time
import unittest
from unittest.mock import patch, Mock, AsyncMock

from app.protocol import CONTROL_SERVER_TYPES, decode_message, encode_message
from app.sessions.control import ControlConnections
from app.sessions.preview import PreviewAccess, Role, Session
from app.sessions.state import StateConnections
from test_state_connection import SocketPeer, HOST, ORIGIN


class ControlConnectionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.state=StateConnections()
        self.controls=ControlConnections(self.state)
        with patch.dict(os.environ,{"YORIK_PREVIEW_ORIGIN":""}):
            self.access=PreviewAccess(native=Mock(available=True, event=AsyncMock()))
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
        self.access.native.event.assert_not_awaited()

    async def test_no_native_grant_rejects_even_injected_cookie(self):
        token = self.token(Role.INSPECTOR)
        self.access.native = None
        peer = self.control(token)
        self.assertEqual(await peer.closed(), 1008)

    async def test_retired_native_adapter_rejects_even_injected_cookie(self):
        token = self.token(Role.INSPECTOR)
        self.access.native.available = False
        peer = self.control(token)
        self.assertEqual(await peer.closed(), 1008)
        self.access.native.event.assert_not_awaited()


class DispatchConfigurationTests(unittest.TestCase):
    def test_old_environment_cannot_enable_direct_capture(self):
        import subprocess
        import sys
        env={key:value for key,value in os.environ.items() if not key.startswith("YORIK_")}
        env.update(YORIK_VISION_SOCKET="/nonexistent/worker.sock",
                   YORIK_MEDIA_ROOT="/nonexistent/storage",
                   YORIK_PREVIEW_ISOLATED_POWER="1", YORIK_PREVIEW_NETWORK_MANAGEMENT="1")
        result=subprocess.run([sys.executable,"-B","-c",
            "from app import main; "
            "assert not main.capture_gateway.enabled; "
            "assert not hasattr(main.control_connections, 'capture')"],
            env=env,capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)
