"""Adapter-local failure behavior, without a native process.

The real cross-UID and wire tests are in accept_sch_ownership.py.
"""
import asyncio
from threading import Event
from time import monotonic_ns
import unittest
from uuid import uuid4

import sch_command_v1_pb2 as wire
from libraries.sch.client import AdapterGrant, AsyncOwnershipClient, PENDING_LIMIT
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


if __name__ == '__main__':
    unittest.main()
