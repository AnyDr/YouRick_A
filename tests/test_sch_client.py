"""Adapter-local failure behavior, without a native process.

The real cross-UID and wire tests are in accept_sch_ownership.py.
"""
import asyncio
from threading import Event
from time import monotonic_ns
import unittest
from uuid import uuid4

import sch_command_v1_pb2 as wire
from libraries.sch.client import AdapterGrant, AsyncOwnershipClient, PENDING_LIMIT, SafetyLifecycleClient, SafetyGrant, LogicLifecycleClient, LogicGrant
from libraries.ycl.protocol import ProtocolError
from libraries.ycl.transport import SharedAccess


def uid():
    return str(uuid4())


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
            self.assertEqual(payload.registry_revision,4)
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


if __name__ == '__main__':
    unittest.main()
