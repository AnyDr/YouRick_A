"""Web incident outbox tests: no live service, file or CAN access."""
from threading import Event
from time import monotonic, sleep
import unittest
from uuid import uuid4

from app.gateways.logger_events import CAPACITY, WebEvents, link_end_reason, utc_for


class WebEventTests(unittest.TestCase):
    def wait(self, pred):
        deadline = monotonic()+3
        while not pred() and monotonic()<deadline:
            sleep(.01)
        self.assertTrue(pred())

    def test_fixed_reasons_and_clock_step(self):
        self.assertEqual(link_end_reason("peer_disconnect","control",4101),"PEER_TIMEOUT")
        self.assertEqual(link_end_reason("peer_disconnect","state",4101),"STATE_FENCE")
        self.assertEqual(link_end_reason("peer_disconnect","control",1001),"PEER_GOING_AWAY")
        self.assertEqual(link_end_reason("secret","control",None),"OTHER")
        real,mono=1800000000000000000,10000000000
        ref=(real-mono,mono-1)
        self.assertEqual(utc_for(ref,mono,mono,real,mono),real)
        self.assertIsNone(utc_for(ref,mono-2,mono,real,mono))
        self.assertIsNone(utc_for(ref,mono,mono,real+100_000_000,mono))
        self.assertIsNone(utc_for(None,mono,mono,real,mono))

    def test_outage_retains_event_identity_and_queue_is_bounded(self):
        entered,release=Event(),Event()
        calls=[]
        class Fake:
            def send(self,item):
                calls.append(item)
                if len(calls)==1:
                    entered.set()
                    if not release.wait(2):
                        raise RuntimeError("test gate")
                    raise RuntimeError("uncertain acknowledgement")
                return "committed"
        sink=WebEvents(True,factory=lambda _:Fake())
        sink.start()
        self.addCleanup(sink.close)
        diagnostic=str(uuid4())
        sink.offer("CONTROL_LINK_END","PEER_TIMEOUT","INSPECTOR",diagnostic,"WARNING")
        self.assertTrue(entered.wait(2))
        for _ in range(CAPACITY+5):
            sink.offer("CONTROL_LINK_BOUND","PAIR_SYNCHRONIZED","INSPECTOR",diagnostic)
        self.assertEqual(sink.counts["accepted"],CAPACITY+1)
        self.assertEqual(sink.counts["dropped"],5)
        release.set()
        self.wait(lambda:sink.counts["committed"]==CAPACITY+1)
        self.assertIs(calls[0],calls[1])
        self.assertEqual(calls[0].operation_id,diagnostic)
        self.assertEqual(calls[0].reason,"PEER_TIMEOUT")
        self.assertEqual(sink.counts["uncertain_attempts"],1)
        sink.close()
        self.assertEqual(sink.counts["abandoned"],0)

    def test_disabled_no_worker_or_event(self):
        sink=WebEvents(False)
        sink.start()
        self.assertIsNone(sink._worker)
        sink.offer("CONTROL_LINK_END","PEER_TIMEOUT","INSPECTOR",str(uuid4()))
        self.assertEqual(sink.counts["accepted"],0)
        sink.close()
