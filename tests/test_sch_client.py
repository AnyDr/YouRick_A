"""Adapter-local failure behavior, without a native process.

The real cross-UID and wire tests are in accept_sch_ownership.py.
"""
import asyncio
from threading import Event
from time import monotonic_ns
import unittest
from uuid import uuid4

import sch_command_v1_pb2 as wire
from libraries.sch.client import AdapterGrant, AsyncOwnershipClient, OwnershipNoticeCursor, PENDING_LIMIT, SafetyLifecycleClient, SafetyGrant, LogicLifecycleClient, LogicGrant
from libraries.ycl.protocol import ProtocolError
from libraries.ycl.transport import SharedAccess


def uid():
    return str(uuid4())


class OwnershipNoticeTests(unittest.TestCase):
    def setUp(self):
        self.grant = AdapterGrant(uid(), uid(), True, False)
        self.cursor = OwnershipNoticeCursor(self.grant)
        self.now = 10_000_000_000

    def ingest(self, **kw):
        fields = dict(protocol_version=1, sch_generation=self.grant.generation,
                      adapter_instance=self.grant.instance, adapter_active=True,
                      namespace_id="TEST", ownership_revision=3,
                      publication_sequence=10, published_monotonic_ns=self.now-1)
        fields.update(kw)
        return self.cursor.ingest(wire.OwnershipNotice(**fields).SerializeToString(),
                                  now_ns=self.now)

    def test_initial_anchor_duplicate_loss_and_revision(self):
        first = self.ingest()
        self.assertEqual((first.revision, first.sequence, first.gap), (3, 10, False))
        self.assertIsNone(self.ingest(publication_sequence=9))
        self.assertIsNone(self.ingest(published_monotonic_ns=self.now))
        self.assertIs(self.cursor.last, first)
        anchor = self.ingest(publication_sequence=11)
        self.assertEqual((anchor.revision, anchor.gap), (3, False))
        gap = self.ingest(publication_sequence=14, ownership_revision=5)
        self.assertEqual((gap.revision, gap.gap), (5, True))

    def test_identity_freshness_order_and_size(self):
        first = self.ingest()
        for field in (dict(protocol_version=2), dict(sch_generation=uid()),
                      dict(adapter_instance=uid()), dict(adapter_active=False),
                      dict(namespace_id="LIVE")):
            with self.assertRaisesRegex(ProtocolError, "OWNERSHIP_NOTICE_FENCE"):
                self.ingest(**field)
        for field in (dict(ownership_revision=0), dict(publication_sequence=0),
                      dict(published_monotonic_ns=0)):
            with self.assertRaisesRegex(ProtocolError, "INVALID_OWNERSHIP_NOTICE"):
                self.ingest(**field)
        for timestamp in (self.now-3_000_000_000, self.now+1):
            with self.assertRaisesRegex(ProtocolError, "OWNERSHIP_NOTICE_STALE"):
                self.ingest(publication_sequence=11, published_monotonic_ns=timestamp)
        for field in (dict(ownership_revision=2), dict(published_monotonic_ns=self.now-2)):
            with self.assertRaisesRegex(ProtocolError, "INVALID_OWNERSHIP_NOTICE_ORDER"):
                self.ingest(publication_sequence=11, **field)
        for payload in (b"", b"x"*513, b"\x80"):
            with self.assertRaises(ProtocolError):
                self.cursor.ingest(payload, now_ns=self.now)
        self.assertIs(self.cursor.last, first)


class AdapterTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.grant = AdapterGrant(uid(), uid(), True, False)
        self.client = AsyncOwnershipClient('/unused/cmd.sock', self.grant, SharedAccess(1, 2))
        self.generation = uid()
        self.calls = []
        self.sequence = 0

        def exchange(field, payload, _reply, _generation):
            self.calls.append(field)
            if field == 'ownership_event':
                self.sequence = payload.adapter_sequence
            return wire.Reply(ownership=wire.OwnershipSnapshot(
                code='OK', state=wire.FREE, generation=self.generation,
                adapter_sequence=self.sequence, last_event_code='OK' if self.sequence else ''))
        self.exchange = exchange
        self.client._peer.exchange = exchange
        await self.client.snapshot()

    def event(self):
        return wire.OwnershipEvent(action=wire.LOGOUT, observed_monotonic_ns=monotonic_ns(),
                                   session_id=uid(), credential_epoch=uid())

    async def test_live_motion_typed_request_immutable_deadline_and_no_retry(self):
        self.client._peer.namespace = "LIVE"
        args = (uid(), uid(), (uid(), uid()), (uid(), uid()))
        calls = []
        def exchange(field, payload, reply, generation, *, deadline_ns):
            calls.append((field, payload, reply, generation, deadline_ns))
            return wire.Reply(motion_input_receipt=wire.MotionInputReceipt(code="ADMITTED"))
        self.client._peer.exchange = exchange
        issued = monotonic_ns()
        deadline = issued + 100_000_000
        self.assertEqual(await self.client.motion(*args, issued, 1, issued, deadline, (0.25,0.5,-0.5)), "ADMITTED")
        self.assertEqual(len(calls), 1)
        field, value, reply, generation, actual_deadline = calls[0]
        self.assertEqual((field, reply, generation), ("motion_input", "motion_input_receipt", self.grant.generation))
        self.assertEqual((value.context.session_id, value.credential_epoch), args[:2])
        self.assertEqual((value.state_stream_id, value.control_stream_id), args[2])
        self.assertTrue(value.HasField("axes"))
        self.assertEqual(value.axes.sequence,1)
        self.assertEqual((value.axes.drive,value.axes.slide,value.axes.turn),(0.25,0.5,-0.5))
        self.assertEqual((value.issued_monotonic_ns, actual_deadline), (issued, deadline))
        now = monotonic_ns()
        self.assertEqual(await self.client.motion(*args, issued, 2, now, now+100_000_000, None), "ADMITTED")
        self.assertTrue(calls[1][1].HasField("release"))
        self.assertEqual(calls[1][1].release.sequence,2)
        def lost(*a, **kw):
            calls.append(a)
            raise ProtocolError("INJECTED_SEND_LOSS")
        self.client._peer.exchange = lost
        now = monotonic_ns()
        self.assertEqual(await self.client.motion(*args, issued, 3, now, now+100_000_000, (0.25,0.5,-0.5)),
                         "MOTION_UNCONFIRMED")
        self.assertEqual(len(calls), 3)

    async def test_ownership_query_not_serialized_behind_motion(self):
        entered, finish = Event(), Event()
        args = (uid(), uid(), (uid(), uid()), (uid(), uid()))

        def exchange(field, payload, reply, generation, **kw):
            if field == "motion_input":
                entered.set()
                if not finish.wait(2):
                    raise AssertionError("motion test missed release")
                return wire.Reply(motion_input_receipt=wire.MotionInputReceipt(code="ADMITTED"))
            return self.exchange(field, payload, reply, generation)

        self.client._peer.exchange = exchange
        now = monotonic_ns()
        task = asyncio.create_task(self.client.motion(*args, now, 1, now, now+100_000_000, (.5,0,0)))
        try:
            self.assertTrue(await asyncio.to_thread(entered.wait, 1))
            self.assertEqual((await asyncio.wait_for(self.client.snapshot(), .5)).code, "OK")
            self.assertFalse(task.done())
            issued = monotonic_ns()
            self.assertEqual(await self.client.motion(*args, now, 2, issued, issued+100_000_000, (.6,0,0)),
                             "MOTION_BUSY")
        finally:
            finish.set()
            await task

    async def test_motion_speed_single_typed_request_and_no_replay(self):
        self.client._peer.namespace = "LIVE"
        args = (uid(), uid(), (uid(), uid()), (uid(), uid()))
        calls = []
        def exchange(field, payload, reply, generation, *, deadline_ns):
            calls.append((field, payload, reply, generation, deadline_ns))
            return wire.Reply(motion_speed_receipt=wire.MotionSpeedReceipt(code="OK"))
        self.client._peer.exchange = exchange
        deadline = monotonic_ns() + 2_000_000_000
        rid = f"{self.grant.generation}:{deadline}:{uid()}"
        self.assertEqual(await self.client.select_motion_speed(*args, rid, 1, 100), "OK")
        self.assertEqual(len(calls), 1)
        field, value, reply, generation, bounded = calls[0]
        self.assertEqual((field, reply, generation), ("motion_speed_select", "motion_speed_receipt", self.grant.generation))
        self.assertEqual((value.context.session_id, value.credential_epoch), args[:2])
        self.assertEqual((value.state_stream_id, value.control_stream_id), args[2])
        self.assertEqual((value.context.epoch, value.context.lease_id), args[3])
        self.assertEqual((value.expected_revision, value.max_speed_percent), (1, 100))
        self.assertLessEqual(bounded, deadline)
        expired = f"{self.grant.generation}:{monotonic_ns()-1}:{uid()}"
        self.assertEqual(await self.client.select_motion_speed(*args, expired, 1, 100), "MOTION_TIME_FENCE")
        self.assertEqual(len(calls), 1)
        def lost(*a, **kw):
            calls.append(a)
            raise ProtocolError("INJECTED_SEND_LOSS")
        self.client._peer.exchange = lost
        self.assertEqual(await self.client.select_motion_speed(*args, rid, 1, 100), "MOTION_UNCONFIRMED")
        self.assertEqual(len(calls), 2)

    async def test_fault_reset_single_request_and_ambiguous_receipt(self):
        self.client._peer.namespace = "LIVE"
        args = (uid(), uid(), (uid(), uid()), (uid(), uid()))
        calls = []
        def exchange(field, payload, reply, generation, *, deadline_ns):
            calls.append((field, payload, reply, generation, deadline_ns))
            return wire.Reply(motion_fault_reset_receipt=wire.MotionFaultResetReceipt(code="ADMITTED"))
        self.client._peer.exchange = exchange
        deadline = monotonic_ns()+2_000_000_000
        rid=f"{self.grant.generation}:{deadline}:{uid()}"
        self.assertEqual(await self.client.reset_motion_fault(*args,rid),"ADMITTED")
        self.assertEqual(len(calls),1)
        field,value,reply,generation,bounded=calls[0]
        self.assertEqual((field,reply,generation),("motion_fault_reset","motion_fault_reset_receipt",self.grant.generation))
        self.assertEqual((value.context.session_id,value.credential_epoch),args[:2])
        self.assertEqual((value.state_stream_id,value.control_stream_id),args[2])
        self.assertEqual((value.context.epoch,value.context.lease_id),args[3])
        self.assertLessEqual(bounded,deadline)
        self.assertEqual(await self.client.reset_motion_fault(*args,f"{self.grant.generation}:{monotonic_ns()-1}:{uid()}"),"MOTION_TIME_FENCE")
        self.assertEqual(await self.client.reset_motion_fault(*args,f"{uid()}:{deadline}:{uid()}"),"GENERATION_CHANGED")
        self.assertEqual(len(calls),1)
        def lost(*a, **kw):
            calls.append(a)
            raise ProtocolError("INJECTED_SEND_LOSS")
        self.client._peer.exchange=lost
        self.assertEqual(await self.client.reset_motion_fault(*args,rid),"MOTION_UNCONFIRMED")
        self.assertEqual(len(calls),2) # one call only, no automatic retry
        self.assertFalse(self.client._motion_inflight)

    async def test_unconsumed_event_is_not_replayed(self):
        def lost(field, *args):
            if field == 'ownership_event':
                self.calls.append(field)
                raise ProtocolError('INJECTED_SEND_LOSS')
            return self.exchange(field, *args)
        self.client._peer.exchange = lost
        with self.assertRaisesRegex(ProtocolError, 'UNCONFIRMED_ADAPTER_EVENT'):
            await self.client.event(self.event())
        self.assertEqual(self.calls, ['ownership_query', 'ownership_event', 'ownership_query'])
        self.assertTrue(self.client.failed)
        with self.assertRaisesRegex(ProtocolError, 'ADAPTER_RETIRED'):
            await self.client.snapshot()

    async def test_stale_event_never_sent(self):
        event = self.event()
        event.observed_monotonic_ns -= 2_000_000_000
        with self.assertRaisesRegex(ProtocolError, 'STALE_EVENT'):
            await self.client.event(event)
        self.assertTrue(self.client.failed)
        self.assertEqual(self.calls, ['ownership_query'])

    async def test_cancellation_retires_adapter(self):
        entered, release = Event(), Event()
        def blocked(*args):
            entered.set()
            if not release.wait(2):
                raise RuntimeError('test deadline')
            return self.exchange(*args)
        self.client._peer.exchange = blocked
        task = asyncio.create_task(self.client.event(self.event()))
        try:
            self.assertTrue(await asyncio.to_thread(entered.wait, 1))
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            self.assertTrue(self.client.failed)
            with self.assertRaisesRegex(ProtocolError, 'ADAPTER_RETIRED'):
                await self.client.event(self.event())
        finally:
            release.set()

    async def test_bounded_queue_overflow_retires_adapter(self):
        entered, release = Event(), Event()
        def blocked(*args):
            entered.set()
            if not release.wait(2):
                raise RuntimeError('test deadline')
            return self.exchange(*args)
        self.client._peer.exchange = blocked
        tasks = [asyncio.create_task(self.client.event(self.event())) for _ in range(PENDING_LIMIT)]
        try:
            self.assertTrue(await asyncio.to_thread(entered.wait, 1))
            # All tasks were scheduled before the awaited thread completed.
            self.assertEqual(self.client._pending, PENDING_LIMIT)
            with self.assertRaisesRegex(ProtocolError, 'ADAPTER_OVERFLOW'):
                await self.client.event(self.event())
            self.assertTrue(self.client.failed)
        finally:
            release.set()
            results = await asyncio.gather(*tasks, return_exceptions=True)
        self.assertTrue(all(isinstance(result, ProtocolError) for result in results))
        self.assertEqual(self.calls, ['ownership_query', 'ownership_event'])
        self.assertEqual(self.client._pending, 0)

    async def test_sequence_mismatch_on_read_retires(self):
        self.sequence = 1
        with self.assertRaisesRegex(ProtocolError, 'ADAPTER_SEQUENCE_MISMATCH'):
            await self.client.snapshot()
        self.assertTrue(self.client.failed)

    async def test_confirmed_semantic_rejection_consumes_sequence(self):
        def deny(field, *args):
            reply = self.exchange(field, *args)
            if field == 'ownership_event':
                reply.ownership.code = reply.ownership.last_event_code = 'SESSION_FENCE'
            return reply
        self.client._peer.exchange = deny
        r = await self.client.event(self.event())
        self.assertEqual(r.snapshot.code, 'SESSION_FENCE')
        self.assertFalse(r.reconciled)
        self.assertFalse(self.client.failed)
        self.assertEqual((await self.client.snapshot()).adapter_sequence, 1)


class SafetyLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.client = SafetyLifecycleClient('/unused/lifecycle.sock', uid(), SharedAccess(1, 2))
        self.generation, self.instance = uid(), uid()
        self.calls = []
        self.active = False
        self.client._peer.exchange = self.exchange

    def exchange(self, field, payload, reply_field, generation):
        self.calls.append((field, payload.action, payload.expected_instance, generation))
        return wire.Reply(header={"worker_generation": self.generation},
                          safety_status=wire.SafetyStatus(instance=self.instance,
                                                         active=self.active))

    def test_explicit_transition_and_fences(self):
        old = self.client.status()
        self.assertEqual(old, SafetyGrant(self.generation, self.instance, False))
        self.instance = uid()
        self.active = True
        grant = self.client.activate(old)
        self.assertEqual(self.calls[-1], ("safety_lifecycle", wire.ADAPTER_ACTIVATE,
                                         old.instance, old.generation))
        self.assertTrue(grant.active)
        self.active = False
        self.assertEqual(self.client.retire(grant), SafetyGrant(self.generation, self.instance, False))
        self.assertEqual(self.calls[-1], ("safety_lifecycle", wire.ADAPTER_RETIRE,
                                         grant.instance, grant.generation))

    def test_reused_instance_and_invalid_transition_fail(self):
        old = self.client.status()
        self.active = True
        with self.assertRaisesRegex(ProtocolError, "INVALID_SSM_ACTIVATION"):
            self.client.activate(old)
        with self.assertRaises(ValueError):
            self.client.retire(old)

    def test_lost_ack_not_retried(self):
        old = self.client.status()
        def lost(*args):
            self.calls.append(args)
            raise ProtocolError("SEND_TIMEOUT")
        self.client._peer.exchange = lost
        with self.assertRaisesRegex(ProtocolError, "SEND_TIMEOUT"):
            self.client.activate(old)
        self.assertEqual(len(self.calls), 2)


class LogicLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.client = LogicLifecycleClient('/unused/lifecycle.sock', uid(), SharedAccess(1, 2))
        self.generation, self.instance = uid(), uid()
        self.active = self.ready = False
        self.calls = []
        self.client._peer.exchange = self.exchange

    def exchange(self, field, payload, reply_field, generation):
        self.calls.append((field, payload.action, payload.expected_instance, generation))
        return wire.Reply(header={"worker_generation": self.generation},
                          logic_status=wire.LogicStatus(instance=self.instance,
                                                       active=self.active, ready=self.ready))

    def test_real_lifecycle_generation_and_readiness(self):
        self.assertEqual(self.client._peer.namespace, "LIVE")
        prior = self.client.status()
        self.assertEqual(prior, LogicGrant(self.generation, self.instance, False, False))
        self.instance = uid()
        self.active = True
        grant = self.client.activate(prior)
        self.assertEqual(self.calls[-1], ("logic_lifecycle", wire.ADAPTER_ACTIVATE,
                                         prior.instance, prior.generation))
        self.assertFalse(grant.ready)
        self.ready = True
        self.assertTrue(self.client.status(grant.generation).ready)
        self.active = self.ready = False
        self.assertFalse(self.client.retire(grant).active)

    def test_invalid_activation_and_no_retry(self):
        prior = self.client.status()
        self.active = self.ready = True
        with self.assertRaisesRegex(ProtocolError, "INVALID_LOGIC_ACTIVATION"):
            self.client.activate(prior)
        def lost(*args):
            self.calls.append(args)
            raise ProtocolError("SEND_TIMEOUT")
        self.client._peer.exchange = lost
        with self.assertRaisesRegex(ProtocolError, "SEND_TIMEOUT"):
            self.client.activate(prior)
        self.assertEqual(len(self.calls), 3)


class ProgramClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_live_mode_admission_and_no_replay_after_timeout(self):
        grant = AdapterGrant(uid(),uid(),True,False)
        client = AsyncOwnershipClient("/unused",grant,SharedAccess(1,2),namespace="LIVE")
        session,generation,lease,instance = (uid() for _ in range(4))
        calls=[]
        lost=False
        def exchange(field, payload, _reply, _generation):
            calls.append(field)
            if field=="ownership_query":
                return wire.Reply(ownership=wire.OwnershipSnapshot(
                    code="OK",state=wire.HELD,subject_session_id=session,subject_role=wire.INSPECTOR,
                    generation=generation,lease_id=lease,deadline_monotonic_ns=monotonic_ns()+10**9,
                    logical_authority=True))
            self.assertEqual(_generation,grant.generation)
            self.assertEqual(payload.request_id.rsplit(":",1)[0],
                             f"{grant.generation}:{payload.start_by_monotonic_ns}")
            self.assertEqual(payload.registry_revision,7)
            self.assertEqual(payload.context.session_id,session)
            self.assertEqual(payload.context.epoch,generation)
            self.assertEqual(payload.program.expected_logic_instance,instance)
            self.assertEqual(payload.program.expected_revision,1)
            if lost:
                raise TimeoutError
            return wire.Reply(result=wire.Result(code="OK",operation=wire.Operation(
                command_id="program.transition",request_id=payload.request_id,operational_logic=True,
                state=wire.QUEUED,program=payload.program)))
        client._peer.exchange=exchange
        self.assertEqual(await client.select_mode(session,generation,uid(),"AUTO",1,instance),"AUTHORITY_DENIED")
        self.assertNotIn("submit",calls)
        self.assertEqual(await client.select_mode(session,generation,lease,"AUTO",1,instance),"ADMITTED")
        lost=True
        self.assertEqual(await client.select_mode(session,generation,lease,"AUTO",1,instance),"UNCONFIRMED")
        self.assertEqual(calls.count("submit"),2)


class DiagnosticCaptureTests(unittest.IsolatedAsyncioTestCase):
    async def test_one_admission_lost_reply_and_status_only(self):
        grant=AdapterGrant(uid(),uid(),True,False)
        client=AsyncOwnershipClient("/unused",grant,SharedAccess(1,2),namespace="LIVE")
        session,generation,lease=(uid() for _ in range(3))
        deadline=monotonic_ns()+4_000_000_000
        request=f"{grant.generation}:{deadline}:{uid()}"
        calls=[]
        op=wire.Operation(request_id=request,operation_id=uid(),command_id="camera.capture",
            lane=wire.NORMAL,operational_capture=True,start_by_monotonic_ns=deadline,
            capture=wire.Capture(camera_id="CAM01",preset_id="L09_DIAGNOSTIC",preset_revision=1),
            state=wire.QUEUED)
        def exchange(field,payload,reply,g):
            calls.append(field)
            self.assertEqual(g,grant.generation)
            if field=="ownership_query":
                return wire.Reply(ownership=wire.OwnershipSnapshot(
                    code="OK",state=wire.HELD,subject_session_id=session,subject_role=wire.INSPECTOR,
                    generation=generation,lease_id=lease,deadline_monotonic_ns=deadline,
                    logical_authority=True))
            if field=="submit":
                self.assertEqual(payload.request_id,request)
                self.assertEqual(payload.start_by_monotonic_ns,deadline)
                raise TimeoutError("lost admission")
            self.assertEqual(field,"lookup")
            self.assertEqual(payload.request_id,request)
            return wire.Reply(result=wire.Result(code="OK",operation=op))
        client._peer.exchange=exchange
        self.assertEqual((await client.capture(session,generation,lease,request))["state"],"OUTCOME_UNKNOWN")
        self.assertEqual((await client.capture_status(request))["state"],"QUEUED")
        self.assertEqual(calls,["ownership_query","submit","lookup"])

    async def test_unqualified_member_still_reaches_native_authority_with_exact_target(self):
        grant=AdapterGrant(uid(),uid(),True,False)
        client=AsyncOwnershipClient("/unused",grant,SharedAccess(1,2),namespace="LIVE")
        session,generation,lease=(uid() for _ in range(3))
        deadline=monotonic_ns()+4_000_000_000
        request=f"{grant.generation}:{deadline}:{uid()}"
        def exchange(field,payload,reply,g):
            if field=="ownership_query":
                return wire.Reply(ownership=wire.OwnershipSnapshot(
                    code="OK",state=wire.HELD,subject_session_id=session,subject_role=wire.INSPECTOR,
                    generation=generation,lease_id=lease,deadline_monotonic_ns=deadline,
                    logical_authority=True))
            self.assertEqual(field,"submit")
            self.assertEqual((payload.capture.camera_id,payload.capture.preset_id,payload.capture.preset_revision),
                             ("CAM05","L09_DIAGNOSTIC",1))
            self.assertEqual(payload.request_id,request)
            return wire.Reply(result=wire.Result(code="CAPABILITY_UNAVAILABLE"))
        client._peer.exchange=exchange
        receipt=await client.capture(session,generation,lease,request,"CAM05","L09_DIAGNOSTIC",1)
        self.assertEqual((receipt["state"],receipt["error_code"]),("REJECTED","CAPABILITY_UNAVAILABLE"))

    def test_retired_owner_lookup_uses_existing_storage_reader_only(self):
        from types import SimpleNamespace
        from vision.sch_capture import CaptureAdapter
        from vision.capture_authority import capture_scope
        request=f"{uid()}:{monotonic_ns()+4_000_000_000}:{uid()}"
        calls=[]
        operation=uid()
        def lookup(rid,scope):
            calls.append((rid,scope))
            return {"request_id":rid,"state":"CANCELLED","operation_id":operation}
        worker=SimpleNamespace(capture_execution=SimpleNamespace(storage_lookup=lookup))
        adapter=CaptureAdapter.__new__(CaptureAdapter)
        observed=adapter._lookup_storage(worker,SimpleNamespace(request_id=request))
        self.assertEqual((observed.request_id,observed.state,observed.operation_id),(request,"CANCELLED",operation))
        self.assertEqual(calls,[(request,capture_scope(request))])

    def test_completed_requires_exact_durable_receipt_and_no_permit(self):
        from libraries.sch.client import capture_public
        generation=uid(); deadline=monotonic_ns()+4_000_000_000
        request=f"{generation}:{deadline}:{uid()}"
        op=wire.Operation(request_id=request,operation_id=uid(),command_id="camera.capture",
            lane=wire.NORMAL,operational_capture=True,start_by_monotonic_ns=deadline,
            capture=wire.Capture(camera_id="CAM01",preset_id="L09_DIAGNOSTIC",preset_revision=1),
            state=wire.COMPLETED,storage_operation_id=uid())
        result=wire.Result(code="OK",operation=op)
        with self.assertRaises(ProtocolError):capture_public(result,generation,request)
        result.operation.storage_receipt.CopyFrom(wire.StorageReceipt(operation_id=op.storage_operation_id,
            frame_id=uid(),original_media_id=uid(),metadata_media_id=uid(),
            original_metadata_revision=1,sidecar_metadata_revision=1,committed_realtime_ns=1))
        self.assertEqual(capture_public(result,generation,request)["receipt"]["operation_id"],op.storage_operation_id)
        result.capture_exposure_until_monotonic_ns=deadline
        with self.assertRaises(ProtocolError):capture_public(result,generation,request)

class PowerClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_one_power_admission_no_replay_after_lost_reply(self):
        grant=AdapterGrant(uid(),uid(),True,False)
        client=AsyncOwnershipClient("/unused",grant,SharedAccess(1,2),namespace="LIVE")
        session,generation,lease=uid(),uid(),uid()
        request=f"{grant.generation}:{monotonic_ns()+3_000_000_000}:{uid()}"
        calls=[]
        def exchange(field,payload,*_):
            calls.append(field)
            if field=="ownership_query":
                return wire.Reply(ownership=wire.OwnershipSnapshot(
                    code="OK",state=wire.HELD,logical_authority=True,generation=generation,
                    subject_session_id=session,subject_role=wire.INSPECTOR,lease_id=lease,
                    deadline_monotonic_ns=monotonic_ns()+10**9,adapter_sequence=0))
            self.assertEqual(field,"submit")
            self.assertEqual((payload.command_id,payload.registry_revision,payload.power.action),
                             ("system.power",7,wire.REBOOT))
            self.assertEqual(payload.request_id,request)
            raise ProtocolError("INJECTED_LOST_REPLY")
        client._peer.exchange=exchange
        result=await client.power(session,generation,lease,request,"REBOOT")
        self.assertEqual(result["state"],"OUTCOME_UNKNOWN")
        self.assertEqual(calls,["ownership_query","submit"])

class NetworkClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_developer_and_no_automatic_replay(self):
        grant=AdapterGrant(uid(),uid(),True,False)
        client=AsyncOwnershipClient("/unused",grant,SharedAccess(1,2),namespace="LIVE")
        session,generation,lease=uid(),uid(),uid()
        request=f"{grant.generation}:{monotonic_ns()+3_000_000_000}:{uid()}"
        calls=[]
        role=wire.INSPECTOR
        def exchange(field,payload,*_):
            calls.append(field)
            if field=="ownership_query":
                return wire.Reply(ownership=wire.OwnershipSnapshot(
                    code="OK",state=wire.HELD,logical_authority=True,generation=generation,
                    subject_session_id=session,subject_role=role,lease_id=lease,
                    deadline_monotonic_ns=monotonic_ns()+10**9,adapter_sequence=0))
            self.assertEqual((payload.command_id,payload.registry_revision,payload.network.value),
                             ("network.profile",7,"standalone"))
            self.assertEqual(payload.network.action,wire.NetworkMaintenanceRequest.SWITCH)
            raise ProtocolError("INJECTED_LOST_REPLY")
        client._peer.exchange=exchange
        self.assertEqual(await client.network(session,generation,lease,request,False,"standalone","rev"),"NETWORK_AUTHORITY_DENIED")
        self.assertEqual(calls,["ownership_query"])
        role=wire.DEVELOPER
        self.assertEqual(await client.network(session,generation,lease,request,False,"standalone","rev"),"NETWORK_OUTCOME_UNKNOWN")
        self.assertEqual(calls,["ownership_query","ownership_query","submit"])

if __name__ == '__main__':
    unittest.main()
