"""Fake clock and native lane; no CAN or synthetic LIVE evidence."""
import unittest
from uuid import uuid4
from types import SimpleNamespace

from app.sessions.motion import MotionIngress, TTL_NS, PERIOD_NS


class MotionIngressTests(unittest.TestCase):
    def setUp(self):
        self.now = 1_000_000_000
        self.lane = MotionIngress(clock=lambda: self.now)
        self.context = {"generation": str(uuid4()), "lease_id": str(uuid4())}
        self.session = str(uuid4())
        self.view = SimpleNamespace(**self.context,subject_session_id=self.session,
            logical_authority=True,link_warning=False,protection_active=False)
        self.lane.reconcile(self.view,self.session)

    def advance(self, ns):
        self.now += ns

    def open(self, rid=None):
        return self.lane.open({**self.context, "request_id":rid or str(uuid4())})

    def axes(self, clock, sequence=1, drive=0.3, slide=-0.2, turn=0.1):
        return {**self.context, "request_id":clock["request_id"], "anchor":clock["anchor"],
                "kind":"AXES", "sequence":sequence, "drive":drive,"slide":slide,"turn":turn}

    def release(self, clock, sequence):
        return self.lane.input({**self.context,"request_id":clock["request_id"],
            "kind":"RELEASE","sequence":sequence})

    def next_clock(self):
        self.advance(PERIOD_NS)
        kind, clock = self.lane.tick()
        self.assertEqual(kind,"control.motion.clock")
        return clock

    def test_idle_and_duplicate_open_no_credit_stream(self):
        self.assertIsNone(self.lane.delay())
        self.assertIsNone(self.lane.tick())
        a=self.open()
        self.assertEqual(a["code"],"CLOCK")
        self.assertIsNone(self.open(a["request_id"]))
        self.assertEqual(self.open()["code"],"MOTION_BUSY")
        self.assertEqual(self.release(a,1)["code"],"RETIRED")
        self.assertIsNone(self.lane.delay())
        self.assertEqual(self.open(a["request_id"])["code"],"MOTION_CONTEXT_FENCE")

    def test_latest_value_while_rpc_pending_and_original_deadlines(self):
        first=self.open()
        issued=self.now
        self.assertIsNone(self.lane.input(self.axes(first)))
        active=self.lane.take()
        self.assertEqual((active.sequence,active.issued,active.deadline),
            (1,issued,issued+TTL_NS))
        second=self.next_clock()
        self.lane.input(self.axes(second,2))
        third=self.next_clock()
        self.lane.input(self.axes(third,3,drive=0.8))
        self.assertIsNone(self.lane.take())
        self.assertEqual(self.lane.complete(active,"ADMITTED"),{
            "request_id":first["request_id"],"sequence":1,"code":"ADMITTED"})
        latest=self.lane.take()
        self.assertEqual((latest.sequence,latest.issued,latest.deadline,latest.axes),
            (3,issued+2*PERIOD_NS,issued+2*PERIOD_NS+TTL_NS,(.8,-.2,.1)))
        self.assertIsNone(self.lane.complete(latest,"ADMITTED")) # no per-sample receipt
        self.assertIsNone(self.lane.take())
        self.assertEqual(self.lane.gesture.until,latest.deadline)

    def test_fresh_input_survives_previous_confirmation_deadline(self):
        a=self.open()
        self.lane.input(self.axes(a))
        self.lane.complete(self.lane.take(),"ADMITTED")
        old=self.lane.gesture.confirmed_until
        self.next_clock()
        b=self.next_clock()
        self.advance(11_000_000)
        self.lane.input(self.axes(b,2))
        pending=self.lane.take()
        self.assertEqual(pending.deadline,old+2*PERIOD_NS)
        self.assertEqual(self.lane.gesture.confirmed_until,old)
        self.advance(11_000_000) # old ACK deadline passed, new sample still fresh
        self.assertIsNotNone(self.lane.gesture)
        self.assertIsNone(self.lane.tick())
        self.assertIsNone(self.lane.complete(pending,"ADMITTED"))
        self.assertEqual(self.lane.gesture.confirmed_until,pending.deadline)
        self.advance(pending.deadline-self.now)
        self.assertEqual(self.lane.tick()[1]["code"],"MOTION_TIME_FENCE")
        self.assertEqual(self.lane.input(self.axes(b,3))["code"],"MOTION_CONTEXT_FENCE")

    def test_fresh_input_never_overrides_native_denial(self):
        a=self.open()
        self.lane.input(self.axes(a))
        self.lane.complete(self.lane.take(),"ADMITTED")
        b=self.next_clock()
        self.lane.input(self.axes(b,2))
        pending=self.lane.take()
        self.assertEqual(self.lane.complete(pending,"MOTION_UNCONFIRMED")["code"],"MOTION_UNCONFIRMED")
        self.assertIsNone(self.lane.gesture)
        self.assertIsNone(self.lane.take())

    def test_expired_rpc_reply_cannot_replay_fresh_pending_axes(self):
        a=self.open()
        self.lane.input(self.axes(a))
        item=self.lane.take()
        b=self.next_clock()
        self.lane.input(self.axes(b,2))
        self.advance(TTL_NS-PERIOD_NS)
        self.assertEqual(self.lane.complete(item,"ADMITTED")["code"],"MOTION_UNCONFIRMED")
        self.assertIsNone(self.lane.take())
        self.assertIsNone(self.lane.gesture)

    def test_release_dominates_inflight_and_new_gesture_not_aborted_by_old_receipt(self):
        a=self.open()
        self.lane.input(self.axes(a))
        active=self.lane.take()
        b=self.next_clock()
        self.lane.input(self.axes(b,2))
        self.assertIsNone(self.release(a,3))
        self.assertIsNone(self.lane.pending)
        self.advance(1)
        fresh=self.open()
        self.lane.input(self.axes(fresh))
        self.assertIsNone(self.lane.complete(active,"ADMITTED"))
        stop=self.lane.take()
        self.assertIsNone(stop.axes)
        self.assertEqual(stop.gesture.request_id,a["request_id"])
        self.assertEqual(self.release(a,4)["code"],"MOTION_CONTEXT_FENCE")
        self.assertEqual(self.lane.complete(stop,"ADMITTED")["request_id"],a["request_id"])
        new=self.lane.take()
        self.assertEqual(new.gesture.request_id,fresh["request_id"])
        self.assertEqual(self.lane.complete(new,"ADMITTED")["code"],"ADMITTED")

    def test_reorder_replay_and_stale_release_never_replace_latest(self):
        a=self.open()
        b=self.next_clock()
        self.lane.input(self.axes(b,2))
        self.assertIsNone(self.lane.input(self.axes(a,3))) # older issue
        self.assertIsNone(self.lane.input(self.axes(b,4))) # consumed token
        self.assertIsNone(self.release(a,1))
        self.assertEqual(self.lane.take().sequence,2)

    def test_expiry_stops_clock_even_without_first_sample(self):
        a=self.open()
        self.next_clock()
        self.next_clock()
        self.assertEqual(len(self.lane.gesture.credits),3)
        self.advance(TTL_NS-2*PERIOD_NS)
        kind,r=self.lane.tick()
        self.assertEqual((kind,r["code"]),("control.motion.receipt","MOTION_TIME_FENCE"))
        self.assertIsNone(self.lane.delay())
        self.assertEqual(self.lane.input(self.axes(a))["code"],"MOTION_CONTEXT_FENCE")

    def test_expired_inflight_and_unsent_vector_are_not_replayed(self):
        a=self.open()
        self.lane.input(self.axes(a))
        item=self.lane.take()
        b=self.next_clock()
        self.lane.input(self.axes(b,2))
        self.advance(TTL_NS)
        self.assertEqual(self.lane.tick()[1]["code"],"MOTION_TIME_FENCE")
        self.assertIsNone(self.lane.complete(item,"ADMITTED"))
        self.assertIsNone(self.lane.take())
        self.assertIsNone(self.lane.delay())

    def test_native_terminal_denial_and_recovery(self):
        a=self.open()
        self.lane.input(self.axes(a))
        item=self.lane.take()
        self.assertEqual(self.lane.complete(item,"MOTION_DENIED")["code"],"MOTION_DENIED")
        self.assertIsNone(self.lane.tick())
        self.assertEqual(self.open(a["request_id"])["code"],"MOTION_CONTEXT_FENCE")
        self.advance(1)
        self.assertEqual(self.open()["code"],"CLOCK")

    def test_fence_discards_pending_inflight_reply_and_no_replay(self):
        a=self.open()
        self.lane.input(self.axes(a))
        item=self.lane.take()
        self.view.link_warning=True
        self.lane.reconcile(self.view,self.session)
        self.assertIsNone(self.lane.complete(item,"ADMITTED"))
        self.assertIsNone(self.lane.take())
        self.assertEqual(self.open()["code"],"MOTION_CONTEXT_FENCE")
        self.view.link_warning=False
        self.lane.reconcile(self.view,self.session)
        self.assertEqual(self.lane.input(self.axes(a))["code"],"MOTION_CONTEXT_FENCE")

    def test_live_capability_profile_fences_revision(self):
        self.lane.reconcile(self.view,self.session,live=True)
        self.assertIsNone(self.lane.live_revision)
        self.view.motion_speed=SimpleNamespace(revision=1,selected_percent=25,
            options_percent=[25,50,75,100],wheel_ceiling_rpm=950)
        self.lane.reconcile(self.view,self.session,live=True)
        self.assertEqual(self.lane.live_revision,1)
        a=self.open()
        self.view.motion_speed.revision=2
        self.lane.reconcile(self.view,self.session,live=True)
        self.assertEqual(self.lane.live_revision,2)
        self.assertEqual(self.lane.input(self.axes(a))["code"],"MOTION_CONTEXT_FENCE")

    def test_legacy_begin_zero_axes_bad_sequence_and_invalid_axis_denied(self):
        a=self.open()
        for change in ({"drive":True},{"drive":0,"slide":0,"turn":0},{"sequence":0},
                       {"sequence":2**53},{"kind":"BEGIN"}):
            with self.assertRaises(ValueError):
                self.lane.input({**self.axes(a),**change})
        self.assertIsNone(self.lane.take())

    def test_30_neutral_reengage_cycles(self):
        for i in range(30):
            a=self.open()
            self.lane.input(self.axes(a))
            item=self.lane.take()
            self.assertEqual(self.lane.complete(item,"ADMITTED")["code"],"ADMITTED")
            self.assertIsNone(self.release(a,2))
            stop=self.lane.take()
            self.assertIsNone(stop.axes)
            self.lane.complete(stop,"ADMITTED")
            self.assertIsNone(self.lane.delay())
            self.advance(PERIOD_NS)


    def test_deadline_incident_has_original_clock_and_no_repeat(self):
        a=self.open()
        issued=self.now
        self.advance(10_000_000)
        self.lane.input(self.axes(a))
        self.advance(5_000_000)
        item=self.lane.take()
        self.advance(5_000_000)
        self.lane.complete(item,"ADMITTED")
        self.advance(80_000_000)
        with self.assertLogs("app.sessions.motion",level="WARNING") as logs:
            self.assertEqual(self.lane.tick()[1]["code"],"MOTION_TIME_FENCE")
            self.assertIsNone(self.lane.tick())
        self.assertEqual(len(logs.output),1)
        for part in ("reason=INPUT_EXPIRED",f"gesture={issued}","sample=1",
                     f"deadline_ns={issued+TTL_NS}",f"received_ns={issued+10_000_000}",
                     f"dispatch_ns={issued+15_000_000}",f"reply_ns={issued+20_000_000}"):
            self.assertIn(part,logs.output[0])

    def test_release_and_unused_credit_have_no_incident(self):
        with self.assertNoLogs("app.sessions.motion",level="WARNING"):
            a=self.open()
            self.advance(TTL_NS)
            self.lane.tick()
            self.advance(1)
            a=self.open()
            self.lane.input(self.axes(a))
            self.lane.complete(self.lane.take(),"ADMITTED")
            self.release(a,2)
            self.lane.complete(self.lane.take(),"ADMITTED")
