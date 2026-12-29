"""Isolated fake native target, no CAN and no synthetic LIVE evidence."""
import unittest
from uuid import uuid4
from unittest.mock import AsyncMock
from types import SimpleNamespace

from app.sessions.motion import MotionIngress, TTL_NS


class MotionIngressTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.now = 1_000_000_000
        self.lane = MotionIngress(clock=lambda: self.now)
        self.context = {"generation": str(uuid4()), "lease_id": str(uuid4())}
        self.submit = AsyncMock(return_value="ADMITTED")

    def clock(self):
        return self.lane.open({**self.context, "request_id": str(uuid4())})

    def begin(self, anchor):
        return {**self.context, "anchor": anchor, "kind": "BEGIN"}

    def axes(self, anchor, sequence=1, drive=0.3, slide=-0.2, turn=0.1):
        return {**self.context, "anchor":anchor, "kind":"AXES", "sequence":sequence,
                "drive":drive,"slide":slide,"turn":turn}

    async def test_bound_clock_and_release(self):
        clock = self.clock()
        self.assertEqual(clock["code"], "CLOCK")
        issued = self.now
        self.now += 20_000_000
        begin = await self.lane.input(self.begin(clock["anchor"]), self.submit)
        self.assertEqual(begin["code"], "ADMITTED")
        self.submit.assert_awaited_once_with(tuple(self.context.values()), issued, 0,
            issued, issued+TTL_NS, None)
        self.assertEqual(self.clock()["code"], "MOTION_BUSY")
        issued2 = self.now
        self.now += 40_000_000
        sample = await self.lane.input(self.axes(begin["next_anchor"]), self.submit)
        self.assertEqual(sample["code"], "ADMITTED")
        self.submit.assert_awaited_with(tuple(self.context.values()), issued, 1, issued2,
            issued2+TTL_NS, (0.3,-0.2,0.1))
        stop = await self.lane.input(self.axes(sample["next_anchor"],2,0,0,0),self.submit)
        self.assertEqual(stop["code"], "ADMITTED")
        self.assertIsNone(stop["next_anchor"])
        self.assertEqual((await self.lane.input(self.axes(sample["next_anchor"],3),self.submit))["code"],
                         "MOTION_CONTEXT_FENCE")
        self.assertEqual(self.submit.await_count,3)

    async def test_deadline_is_original_clock_not_receive(self):
        clock = self.clock()
        self.now += TTL_NS
        denied = await self.lane.input(self.begin(clock["anchor"]),self.submit)
        self.assertEqual(denied["code"],"MOTION_TIME_FENCE")
        self.assertIsNone(denied["next_anchor"])
        self.submit.assert_not_awaited()

    async def test_old_clock_cannot_consume_new_context(self):
        old = self.clock()
        fresh = self.clock()
        self.assertNotEqual(old["anchor"],fresh["anchor"])
        self.assertEqual((await self.lane.input(self.begin(old["anchor"]), self.submit))["code"],
                         "MOTION_CONTEXT_FENCE")
        self.submit.assert_not_awaited()

    async def test_native_denial_and_inflight_loss_do_not_mint_anchor(self):
        clock = self.clock()
        self.submit.return_value = "MOTION_DENIED"
        denied = await self.lane.input(self.begin(clock["anchor"]),self.submit)
        self.assertIsNone(denied["next_anchor"])
        clock = self.clock()
        async def loss(*args):
            self.lane.reset()
            return "ADMITTED"
        r = await self.lane.input(self.begin(clock["anchor"]),loss)
        self.assertEqual(r["code"],"MOTION_UNCONFIRMED")
        self.assertIsNone(r["next_anchor"])

    async def test_late_receipt_and_bad_axis(self):
        clock = self.clock()
        async def late(*args):
            self.now += TTL_NS
            return "ADMITTED"
        r = await self.lane.input(self.begin(clock["anchor"]),late)
        self.assertEqual(r["code"],"MOTION_UNCONFIRMED")
        self.assertIsNone(r["next_anchor"])
        begin = await self.lane.input(self.begin(self.clock()["anchor"]),self.submit)
        with self.assertRaises(ValueError):
            await self.lane.input(self.axes(begin["next_anchor"],drive=True),self.submit)

    async def test_sequence_and_context(self):
        begin = await self.lane.input(self.begin(self.clock()["anchor"]),self.submit)
        sample = await self.lane.input(self.axes(begin["next_anchor"]),self.submit)
        r = await self.lane.input(self.axes(sample["next_anchor"]),self.submit)
        self.assertEqual(r["code"],"INVALID_MOTION_SEQUENCE")
        self.assertIsNone(r["next_anchor"])
        self.assertEqual(self.submit.await_count,2)


    async def test_live_capability_profile_fences_anchor_and_revision(self):
        session=str(uuid4())
        view=SimpleNamespace(**self.context,subject_session_id=session,logical_authority=True,
            link_warning=False,protection_active=False)
        self.lane.reconcile(view,session,live=True)
        self.assertIsNone(self.lane.live_revision)
        view.motion_speed=SimpleNamespace(revision=1,selected_translation_mmps=0,options_mmps=[250,500])
        self.lane.reconcile(view,session,live=True)
        self.assertIsNone(self.lane.live_revision)
        view.motion_speed.selected_translation_mmps=250
        self.lane.reconcile(view,session,live=True)
        self.assertEqual(self.lane.live_revision,1)
        anchor=self.clock()["anchor"]
        view.motion_speed.revision=2
        self.lane.reconcile(view,session,live=True)
        self.assertEqual(self.lane.live_revision,2)
        self.assertEqual((await self.lane.input(self.begin(anchor),self.submit))["code"],"MOTION_CONTEXT_FENCE")
        self.submit.assert_not_awaited()
        view.link_warning=True
        self.lane.reconcile(view,session,live=True)
        self.assertIsNone(self.lane.live_revision)
