"""Authenticated State synchronization plus independent logical Control WSS."""
import asyncio
import ipaddress
import os
import secrets
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch, Mock, AsyncMock

from app.protocol import CONTROL_SERVER_TYPES, decode_message, encode_message
from app.sessions.control import ControlConnections, capture_group, capture_catalog
from uuid import uuid4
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

    async def test_link_end_diagnostics_without_cookie(self):
        token = self.token(Role.INSPECTOR)
        peer = self.control(token)
        await self.hello(peer)
        with self.assertLogs("app.sessions.control", level="WARNING") as logs:
            await peer.incoming.put({"type": "websocket.disconnect", "code": 4103})
            await asyncio.wait_for(peer.task, 4)
        line = "\n".join(logs.output)
        self.assertIn("CONTROL_LINK_END reason=peer_disconnect", line)
        self.assertIn("peer_code=4103", line)
        self.assertNotIn(token, line)

    async def test_live_link_events_correlate_without_credentials(self):
        token=self.token(Role.INSPECTOR)
        session=self.access.sessions[token]
        self.controls.events=Mock()
        self.state.synchronized=Mock(return_value=True)
        native=self.access.native
        native.namespace="LIVE"
        generation=str(uuid4())
        native.grant=SimpleNamespace(generation=generation)
        native.event.return_value=SimpleNamespace(code="OK",generation=generation,
            ownership_revision=1,logical_authority=True,link_warning=False,
            protection_active=False,subject_session_id=str(uuid4()))
        native.public=Mock(return_value={})
        peer=self.control(token)
        await self.hello(peer)
        await peer.incoming.put({"type":"websocket.receive","text":encode_message(
            "control.bind",{"state_stream":uuid4().hex},stream_id=peer.stream)})
        await self.message(peer)
        lease=str(uuid4())
        async def heartbeat(sequence, threshold, expected_count):
            with patch("app.sessions.control.HEARTBEAT_DIAGNOSTIC_SLOW_MS",threshold):
                await peer.incoming.put({"type":"websocket.receive","text":encode_message(
                    "control.heartbeat",{"generation":generation,"lease_id":lease,"sequence":sequence},
                    stream_id=peer.stream)})
                await self.message(peer)
                until=time.monotonic()+1
                while self.controls.events.offer.call_count<expected_count and time.monotonic()<until:
                    await asyncio.sleep(.001)
                self.assertEqual(self.controls.events.offer.call_count,expected_count)
        await heartbeat(1,0,2)
        await heartbeat(2,0,2)  # unchanged delay does not create another event
        await heartbeat(3,10_000,3)
        with self.assertLogs("app.sessions.control",level="WARNING") as logs:
            await peer.incoming.put({"type":"websocket.disconnect","code":4101})
            await asyncio.wait_for(peer.task,4)
        bound,slow,normal,end=[call.args for call in self.controls.events.offer.call_args_list]
        self.assertEqual(slow[:2],("CONTROL_HEARTBEAT_DELAY","RESPONSE_ELAPSED"))
        self.assertEqual(normal[:2],("CONTROL_HEARTBEAT_NORMAL","RESPONSE_ELAPSED"))
        self.assertEqual(bound[:3],("CONTROL_LINK_BOUND","PAIR_SYNCHRONIZED",Role.INSPECTOR))
        self.assertEqual(end[:3],("CONTROL_LINK_END","PEER_TIMEOUT",Role.INSPECTOR))
        self.assertEqual(bound[3],end[3])
        self.assertEqual(end[4],"WARNING")
        self.assertIn("diagnostic_id="+end[3]," ".join(logs.output))
        self.assertNotIn(token,str((bound,end)))
        self.assertNotIn(session.session_id,str((bound,end)))
        self.assertNotIn(peer.stream,str((bound,end)))

    async def motion_peer(self, namespace="TEST"):
        from app.sessions.native_ownership import canonical
        token=self.token(Role.INSPECTOR)
        session=self.access.sessions[token]
        self.state.synchronized=Mock(return_value=True)
        native=self.access.native
        native.namespace=namespace
        native.grant=SimpleNamespace(generation=str(uuid4()))
        generation,lease=str(uuid4()),str(uuid4())
        view=SimpleNamespace(code="OK",generation=generation,lease_id=lease,
            ownership_revision=1,logical_authority=True,link_warning=False,
            protection_active=False,subject_session_id=canonical(session.session_id))
        if namespace=="LIVE":
            view.motion_speed=SimpleNamespace(revision=2,selected_percent=25,
                options_percent=[25,50,75,100],wheel_ceiling_rpm=950)
        native.event.return_value=view
        native.public=Mock(return_value={})
        native.motion=AsyncMock(return_value="ADMITTED")
        peer=self.control(token)
        await self.hello(peer)
        async def send(kind,payload):
            await peer.incoming.put({"type":"websocket.receive","text":encode_message(
                kind,payload,stream_id=peer.stream)})
        async def expect(kind):
            while True:
                m=await self.message(peer)
                if m["type"]==kind:
                    return m["payload"]
                self.assertIn(m["type"],("control.liveness","control.update","control.motion.clock","control.motion.receipt"))
        await send("control.bind",{"state_stream":uuid4().hex})
        await expect("control.snapshot")
        lane=self.controls._active[token].motion
        # Deterministic time for the adapter; native is intentionally a fake.
        now=[time.monotonic_ns()]
        lane.clock=lambda:now[0]
        def advance(ns):
            now[0]+=ns
            self.controls._active[token].wake.set()
        return native,view,send,expect,{"generation":generation,"lease_id":lease},advance,lane

    async def test_motion_test_clock_input_and_live_denial(self):
        native,view,send,expect,context,advance,lane=await self.motion_peer()
        rid=str(uuid4())
        await send("control.motion.clock.request",{**context,"request_id":rid})
        clock=await expect("control.motion.clock")
        self.assertEqual(clock["code"],"CLOCK")
        await send("control.motion.input",{**context,"request_id":rid,"anchor":clock["anchor"],
            "kind":"AXES","sequence":1,"drive":1,"slide":0,"turn":0})
        r=await expect("control.motion.receipt")
        self.assertEqual(r,{"request_id":rid,"sequence":1,"code":"ADMITTED"})
        _,pair,ctx,gesture,sequence,issued,deadline,axes=native.motion.await_args.args
        self.assertEqual(ctx,tuple(context.values()))
        self.assertEqual((gesture,sequence,deadline-issued,axes),(issued,1,100_000_000,(1,0,0)))
        self.assertEqual(len(pair),2)
        native.namespace="LIVE"
        await send("control.motion.input",{**context,"request_id":rid,"kind":"RELEASE","sequence":2})
        self.assertEqual((await expect("control.motion.receipt"))["code"],"MOTION_UNAVAILABLE")
        self.assertEqual(native.motion.await_count,1)

    async def test_live_idle_motion_requires_native_profile(self):
        native,view,send,expect,context,advance,lane=await self.motion_peer("LIVE")
        rid=str(uuid4())
        await send("control.motion.clock.request",{**context,"request_id":rid})
        c=await expect("control.motion.clock")
        await send("control.motion.input",{**context,"request_id":rid,"anchor":c["anchor"],
            "kind":"AXES","sequence":1,"drive":.5,"slide":0,"turn":0})
        self.assertEqual((await expect("control.motion.receipt"))["code"],"ADMITTED")
        native.motion.return_value="MOTION_DENIED"
        advance(40_000_000)
        c=await expect("control.motion.clock")
        await send("control.motion.input",{**context,"request_id":rid,"anchor":c["anchor"],
            "kind":"AXES","sequence":2,"drive":.5,"slide":0,"turn":0})
        self.assertEqual((await expect("control.motion.receipt"))["code"],"MOTION_DENIED")
        self.assertIsNone(lane.gesture)

    async def test_fault_reset_is_discrete_bound_request_not_motion_or_retry(self):
        native,view,send,expect,context,advance,lane=await self.motion_peer("LIVE")
        native.reset_motion_fault=AsyncMock(return_value="ADMITTED")
        rid=f"{native.grant.generation}:{time.monotonic_ns()+2_000_000_000}:{uuid4()}"
        await send("control.motion.fault.reset",{**context,"request_id":rid})
        self.assertEqual(await expect("control.motion.fault.receipt"),{"request_id":rid,"code":"ADMITTED"})
        session,pair,ctx,request_id=native.reset_motion_fault.await_args.args
        self.assertEqual(ctx,tuple(context.values()))
        self.assertEqual(len(pair),2)
        self.assertEqual(request_id,rid)
        self.assertIsNone(lane.gesture)
        native.motion.assert_not_awaited()
        old_id=str(uuid4())
        await send("control.motion.clock.request",{**context,"request_id":old_id})
        self.assertEqual((await expect("control.motion.clock"))["code"],"CLOCK")
        second=f"{native.grant.generation}:{time.monotonic_ns()+2_000_000_000}:{uuid4()}"
        await send("control.motion.fault.reset",{**context,"request_id":second})
        self.assertEqual((await expect("control.motion.fault.receipt"))["code"],"MOTION_BUSY")
        native.reset_motion_fault.assert_awaited_once()
        native.motion.assert_not_awaited()

    async def test_delayed_motion_rpc_does_not_block_heartbeat_and_release_dominates(self):
        native,view,send,expect,context,advance,lane=await self.motion_peer()
        started,unblock=asyncio.Event(),asyncio.Event()
        async def delayed(*args):
            if args[-1] is not None:
                started.set()
                await unblock.wait()
            return "ADMITTED"
        native.motion.side_effect=delayed
        rid=str(uuid4())
        await send("control.motion.clock.request",{**context,"request_id":rid})
        c=await expect("control.motion.clock")
        try:
            await send("control.motion.input",{**context,"request_id":rid,"anchor":c["anchor"],
                "kind":"AXES","sequence":1,"drive":.5,"slide":0,"turn":0})
            await asyncio.wait_for(started.wait(),1)
            await send("control.heartbeat",{**context,"sequence":1})
            await expect("control.snapshot") # no native motion ACK yet
            for seq in (2,3):
                advance(40_000_000)
                c=await expect("control.motion.clock")
                await send("control.motion.input",{**context,"request_id":rid,"anchor":c["anchor"],
                    "kind":"AXES","sequence":seq,"drive":seq/4,"slide":0,"turn":0})
            await send("control.motion.input",{**context,"request_id":rid,"kind":"RELEASE","sequence":4})
            # A heartbeat after RELEASE proves the receive loop processed it
            # while the original native admission is still blocked.
            await send("control.heartbeat",{**context,"sequence":2})
            await expect("control.snapshot")
            self.assertIsNone(lane.pending)
            self.assertIsNotNone(lane.release)
            self.assertEqual(native.motion.await_count,1)
        finally:
            unblock.set()
        self.assertEqual(await expect("control.motion.receipt"),
            {"request_id":rid,"sequence":4,"code":"ADMITTED"})
        self.assertEqual(native.motion.await_count,2)
        self.assertEqual(native.motion.await_args.args[-1],None)
        self.assertIsNone(lane.delay())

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

    async def test_bound_standby_idle_push_and_source_loss(self):
        token = self.token(Role.DEVELOPER)
        self.state.synchronized = Mock(return_value=True)
        native = self.access.native
        initial = SimpleNamespace(code="OK", generation="native", ownership_revision=1)
        native.event.return_value = initial
        native.public = Mock(side_effect=lambda v, session, accepted: {"revision":v.ownership_revision})
        peer = self.control(token)
        await self.hello(peer)
        await peer.incoming.put({"type":"websocket.receive","text":encode_message(
            "control.bind", {"state_stream":"state"}, stream_id=peer.stream)})
        self.assertEqual((await self.message(peer))["type"], "control.snapshot")
        # No 2 s inbound timeout for a synchronized non-owner.
        await asyncio.sleep(2.1)
        self.assertFalse(peer.task.done())
        self.assertTrue(peer.outgoing.empty())
        view = SimpleNamespace(ownership_revision=2, state=4, protection_active=False)
        wire = SimpleNamespace(FREE=1, INHIBITED=2, RESERVED=3)
        with patch.dict("sys.modules", {"sch_command_v1_pb2":wire}):
            await self.controls.notice(view, self.access)
            self.assertEqual((await self.message(peer))["type"], "control.update")
            await self.controls.notice(view, self.access)
            self.assertEqual((await self.message(peer))["type"], "control.liveness")
        self.assertEqual(native.event.await_count, 2)  # BIND + SYNCHRONIZE only
        native.available = False
        self.controls.source_lost()
        self.assertEqual(await peer.closed(),4002)

    async def test_vacant_revision_calls_native_synchronize_once(self):
        token = self.token(Role.INSPECTOR)
        self.state.synchronized = Mock(return_value=True)
        native = self.access.native
        initial = SimpleNamespace(code="NO_AUTOMATIC_GRANT", generation="before", ownership_revision=1)
        native.event.side_effect = [SimpleNamespace(code="OK", generation="before", ownership_revision=1), initial]
        native.public = Mock(return_value={})
        peer = self.control(token)
        await self.hello(peer)
        await peer.incoming.put({"type":"websocket.receive","text":encode_message(
            "control.bind", {"state_stream":"state"}, stream_id=peer.stream)})
        await self.message(peer)
        native.event.reset_mock()
        native.event.side_effect = None
        native.event.return_value = SimpleNamespace(code="OK", generation="after", ownership_revision=3,
                                                     state=4, protection_active=False)
        vacant = SimpleNamespace(ownership_revision=2, state=1, protection_active=False, generation="vacant")
        with patch.dict("sys.modules", {"sch_command_v1_pb2":SimpleNamespace(FREE=1,INHIBITED=2,RESERVED=3)}):
            await self.controls.notice(vacant,self.access)
            self.assertEqual((await self.message(peer))["type"],"control.update")
            await self.controls.notice(vacant,self.access)
            self.assertEqual((await self.message(peer))["type"],"control.liveness")
        native.event.assert_awaited_once()
        self.assertEqual(native.event.await_args.args[0],"SYNCHRONIZE")
        self.assertEqual(native.event.await_args.kwargs["ownership_generation"],"vacant")
        await peer.disconnect()

    async def test_group_admission_and_notice_preserve_each_selected_id(self):
        token=self.token(Role.DEVELOPER)
        self.state.synchronized=Mock(return_value=True)
        native=self.access.native
        native.namespace="LIVE"
        generation=str(uuid4())
        native.grant=SimpleNamespace(generation=generation)
        native.capture_revision=0
        native.event.return_value=SimpleNamespace(code="OK",generation=generation,ownership_revision=1)
        native.public=Mock(return_value={})
        async def submit(session, epoch, lease, rid, camera, preset, revision):
            return {"request_id":rid,"namespace":"LIVE","state":"QUEUED" if camera=="CAM01" else "REJECTED",
                    "error_code":None if camera=="CAM01" else "CAPABILITY_UNAVAILABLE"}
        native.capture=AsyncMock(side_effect=submit)
        native.capture_status=AsyncMock()
        peer=self.control(token)
        self.assertEqual((await peer.event())["type"],"websocket.accept")
        hello=await self.message(peer)
        self.assertEqual(hello["payload"]["capture_presets"],capture_catalog())
        profiles=hello["payload"]["capture_presets"]
        self.assertEqual(len(profiles),3)
        self.assertEqual([p["camera_ids"] for p in profiles],[["CAM01"],["CAM01"],["CAM01"]])
        self.assertEqual({p["preset_id"] for p in profiles},{"L05_AUTO","L09_FAST","L09B_QUALITY"})
        peer.stream=hello["stream_id"]
        await peer.incoming.put({"type":"websocket.receive","text":encode_message("control.bind",{"state_stream":"state"},stream_id=peer.stream)})
        await self.message(peer)
        group=str(uuid4())[:-2]+"00"
        targets=[{"request_id":generation+":123456789:"+group[:-2]+f"{i:02}","camera_id":f"CAM{i:02}",
                  "preset_id":"L09_FAST","preset_revision":1} for i in range(1,6)]
        payload={"generation":generation,"lease_id":str(uuid4()),"group_id":group,"targets":targets}
        for invalid in ([targets[0]]*2,targets+[targets[0]],[]):
            with self.assertRaises(ValueError): capture_group({**payload,"targets":invalid})
        with self.assertRaises(ValueError): capture_group({**payload,"group_id":str(uuid4())[:-2]+"00"})
        await peer.incoming.put({"type":"websocket.receive","text":encode_message("control.capture.group",payload,stream_id=peer.stream)})
        receipts=[(await self.message(peer))["payload"] for _ in targets]
        self.assertEqual([r["request_id"] for r in receipts],[t["request_id"] for t in targets])
        self.assertEqual([r["state"] for r in receipts],["QUEUED"]+["REJECTED"]*4)
        self.assertEqual(native.capture.await_count,5)
        native.capture_status.return_value={**receipts[0],"state":"COMPLETED"}
        native.capture_revision=1
        self.controls._active[token].wake.set()
        self.assertEqual((await self.message(peer))["payload"]["state"],"COMPLETED")
        native.capture_status.assert_awaited_once_with(targets[0]["request_id"])
        self.assertEqual(native.capture.await_count,5)
        await peer.disconnect()

    async def test_configuration_selection_is_correlated_and_notice_driven(self):
        token=self.token(Role.INSPECTOR)
        self.state.synchronized=Mock(return_value=True)
        native=self.access.native
        native.namespace="LIVE"
        generation=str(uuid4())
        native.grant=SimpleNamespace(generation=generation)
        native.event.return_value=SimpleNamespace(code="OK",generation=generation,ownership_revision=1)
        native.public=Mock(return_value={})
        rid=generation+":123456789:"+str(uuid4())
        lease=str(uuid4())
        native.configuration=AsyncMock(return_value={"request_id":rid,"state":"QUEUED","reason":""})
        native.configuration_status=AsyncMock(return_value={"request_id":rid,"state":"COMPLETED",
            "reason":"CONFIGURATION_COMMITTED","active":{"preset_id":"L05_AUTO","preset_revision":1,"revision":2}})
        peer=self.control(token)
        await self.hello(peer)
        await peer.incoming.put({"type":"websocket.receive","text":encode_message("control.bind",
            {"state_stream":"state"},stream_id=peer.stream)})
        await self.message(peer)
        await peer.incoming.put({"type":"websocket.receive","text":encode_message("control.configuration.select",
            {"generation":generation,"lease_id":lease,"request_id":rid,"preset_id":"L05_AUTO",
             "preset_revision":1,"expected_revision":1},stream_id=peer.stream)})
        result=await self.message(peer)
        self.assertEqual(result["type"],"control.configuration.receipt")
        self.assertEqual(result["payload"]["state"],"QUEUED")
        native.configuration.assert_awaited_once_with(self.access.sessions[token],generation,lease,rid,"L05_AUTO",1,1)
        native.configuration_status.assert_not_called()
        native.capture_revision=1
        self.controls._active[token].wake.set()
        result=await self.message(peer)
        self.assertEqual(result["payload"]["active"]["revision"],2)
        native.configuration_status.assert_awaited_once_with(rid)
        native.configuration.assert_awaited_once()
        await peer.disconnect()

    async def test_power_dispatch_is_only_correlated_native_command(self):
        token=self.token(Role.INSPECTOR)
        self.state.synchronized=Mock(return_value=True)
        native=self.access.native
        native.namespace="LIVE"
        generation=str(uuid4())
        native.grant=SimpleNamespace(generation=generation)
        native.event.return_value=SimpleNamespace(code="OK",generation=generation,ownership_revision=1)
        native.public=Mock(return_value={})
        rid=generation+":123456789:"+str(uuid4())
        lease=str(uuid4())
        native.power=AsyncMock(return_value={"request_id":rid,"namespace":"LIVE",
            "action":"REBOOT","state":"PREPARING","reason":"WAIT_STORAGE_CONFIRMATION"})
        peer=self.control(token)
        await self.hello(peer)
        await peer.incoming.put({"type":"websocket.receive","text":encode_message("control.bind",
            {"state_stream":"state"},stream_id=peer.stream)})
        await self.message(peer)
        await peer.incoming.put({"type":"websocket.receive","text":encode_message("control.power",
            {"generation":generation,"lease_id":lease,"request_id":rid,"action":"REBOOT"},stream_id=peer.stream)})
        result=await self.message(peer)
        self.assertEqual(result["type"],"control.power.receipt")
        self.assertEqual(result["payload"]["state"],"PREPARING")
        native.power.assert_awaited_once_with(self.access.sessions[token],generation,lease,rid,"REBOOT")
        await peer.disconnect()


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
