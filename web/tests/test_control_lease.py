"""Deterministic A05 deadlines and recovery; no OS or device action."""
import time
import unittest
from expected_logs import expected_logs

from app.sessions.ownership import (
    CONTROL_HEARTBEAT_SECONDS, CONTROL_TIMEOUT_SECONDS, LINK_WARNING_SECONDS,
    TRANSFER_TIMEOUT_SECONDS, CONTROL_RESERVATION_SECONDS, ControlOwnership, OwnershipState,
)
from app.sessions.preview import Role, Session


class ManualClock:
    """One deterministic monotonic domain and cancellable timer driver."""
    def __init__(self):
        self.now = time.monotonic()
        self.pending = {}
        self.serial = 0

    def clock(self):
        return self.now

    def schedule(self, delay, callback):
        self.serial += 1
        key = self.serial
        self.pending[key] = (self.now + delay, callback)
        clock = self

        class Handle:
            def cancel(self):
                clock.pending.pop(key, None)

        return Handle()

    def advance(self, seconds, *, dispatch=True):
        target = self.now + seconds
        if dispatch:
            while self.pending:
                key, (due, callback) = min(self.pending.items(), key=lambda item: item[1][0])
                if due > target:
                    break
                self.now = max(self.now, due)
                del self.pending[key]
                callback()
        self.now = target


class ControlLeaseTests(unittest.TestCase):
    def setUp(self):
        self.time = ManualClock()
        self.inspector = Session(Role.INSPECTOR,self.time.now+600)
        self.developer = Session(Role.DEVELOPER,self.time.now+600)
        self.observer = Session(Role.OBSERVER,self.time.now+600)
        self.sessions = [self.inspector,self.developer,self.observer]
        self.evidence = set()
        self.calls = []
        self.control = ControlOwnership(self.current,clock=self.time.clock,
                                         schedule=self.time.schedule,recovery_ready=self.ready)

    def current(self,session):
        return session.expires > self.time.now and any(s is session for s in self.sessions)

    def ready(self,generation,session):
        self.calls.append((generation,session.session_id))
        return (generation,session.session_id) in self.evidence

    def grant(self):
        self.assertTrue(self.control.admit_initial_inspector(self.inspector,generation=self.control.snapshot().generation))
        return self.control.snapshot()

    def heartbeat(self,view,sequence=1,session=None):
        return self.control.heartbeat(session or self.inspector,generation=view.generation,lease_id=view.lease_id,sequence=sequence)

    def assert_inhibited(self,reason):
        view=self.control.snapshot()
        self.assertEqual(view.state,OwnershipState.INHIBITED)
        self.assertEqual(view.reason,reason)
        self.assertIsNone(view.owner_session_id)
        self.assertIsNone(view.lease_id)
        self.assertIsNone(view.deadline)
        self.assertFalse(view.link_warning)
        self.assertFalse(self.time.pending)
        return view

    def assert_reserved(self,reason):
        view=self.control.snapshot()
        self.assertEqual(view.state,OwnershipState.RESERVED)
        self.assertEqual(view.reason,reason)
        self.assertIsNone(view.owner_session_id)
        self.assertIsNone(view.lease_id)
        self.assertGreater(view.reservation_seconds,0)
        self.assertEqual(len(self.time.pending),1)
        return view

    @expected_logs("app.sessions.ownership", ("WARNING", "Control link warning"))
    def test_deadline_warning_and_active_timer_without_requests(self):
        initial=self.grant()
        self.assertEqual(initial.deadline,self.time.now+CONTROL_TIMEOUT_SECONDS)
        self.assertEqual(len(self.time.pending),1)
        self.time.advance(LINK_WARNING_SECONDS)
        # Inspect internal owner solely to prove the timer fired before snapshot.
        self.assertTrue(self.control._warning)
        self.assertTrue(self.control.snapshot().link_warning)
        self.time.advance(CONTROL_TIMEOUT_SECONDS-LINK_WARNING_SECONDS)
        self.assertIsNone(self.control._owner)
        expired=self.assert_reserved("CONTROL_TIMEOUT")
        self.assertNotEqual(expired.generation,initial.generation)
        self.assertFalse(self.heartbeat(initial))

    @expected_logs("app.sessions.ownership", ("WARNING", "Control link warning"))
    def test_heartbeat_renews_warning_clears_and_stale_timer_is_fenced(self):
        initial=self.grant()
        old_callback=next(iter(self.time.pending.values()))[1]
        self.time.advance(LINK_WARNING_SECONDS)
        self.assertTrue(self.control.snapshot().link_warning)
        self.assertTrue(self.heartbeat(initial,1))
        renewed=self.control.snapshot()
        self.assertFalse(renewed.link_warning)
        self.assertEqual(renewed.deadline,self.time.now+CONTROL_TIMEOUT_SECONDS)
        self.assertEqual(renewed.generation,initial.generation)
        self.assertEqual(renewed.lease_id,initial.lease_id)
        old_callback()
        self.assertEqual(len(self.time.pending),1)
        self.time.advance(CONTROL_HEARTBEAT_SECONDS)
        self.assertTrue(self.heartbeat(renewed,2))
        self.assertEqual(len(self.time.pending),1)
        self.time.advance(CONTROL_HEARTBEAT_SECONDS)
        self.assertFalse(self.control.snapshot().link_warning)
        self.assertTrue(self.control.owns(self.inspector,generation=renewed.generation,lease_id=renewed.lease_id))

    @expected_logs("app.sessions.ownership", ("WARNING", "Control link warning"))
    def test_duplicate_invalid_and_wrong_owner_heartbeats_do_not_renew(self):
        view=self.grant()
        self.time.advance(.5)
        self.assertTrue(self.heartbeat(view,3))
        renewed=self.control.snapshot()
        for seq in (True,0,-1,3,2,2**53,1.5,"4"):
            self.assertFalse(self.heartbeat(view,seq))
        for session in (self.observer,self.developer,Session(Role.INSPECTOR,self.inspector.expires,self.inspector.session_id)):
            self.assertFalse(self.heartbeat(view,4,session))
        self.assertFalse(self.control.heartbeat(self.inspector,generation="old",lease_id=view.lease_id,sequence=4))
        self.assertFalse(self.control.heartbeat(self.inspector,generation=view.generation,lease_id="other",sequence=4))
        self.assertEqual(renewed,self.control.snapshot())
        self.time.advance(2)
        self.assert_reserved("CONTROL_TIMEOUT")

    def test_deadline_is_checked_even_if_timer_cannot_run(self):
        view=self.grant()
        self.time.advance(CONTROL_TIMEOUT_SECONDS,dispatch=False)
        self.assertFalse(self.heartbeat(view))
        self.assert_reserved("CONTROL_TIMEOUT")

    def test_explicit_control_link_loss_is_fenced_and_reserved_reacquire(self):
        view=self.grant()
        self.assertFalse(self.control.control_lost(self.observer,generation=view.generation,lease_id=view.lease_id))
        self.assertTrue(self.control.control_lost(self.inspector,generation=view.generation,lease_id=view.lease_id))
        blocked=self.assert_reserved("CONTROL_LINK_LOST")
        self.assertFalse(self.heartbeat(view,1))
        self.assertFalse(self.control.admit_initial_inspector(self.inspector,generation=blocked.generation))
        self.assertFalse(self.control.request_control(self.inspector,generation=blocked.generation))
        self.evidence.add((blocked.generation,self.inspector.session_id))
        self.assertTrue(self.control.synchronized_control(self.inspector))
        new=self.control.snapshot()
        self.assertNotEqual(new.lease_id,view.lease_id)
        self.assertNotEqual(new.generation,view.generation)
        self.assertFalse(self.control.control_lost(self.inspector,generation=view.generation,lease_id=view.lease_id))
        self.assertFalse(self.heartbeat(view,9))
        self.assertTrue(self.heartbeat(new,1))

    def test_safe_takeover_requires_requester_current_generation_and_confirmation(self):
        view=self.grant()
        self.assertTrue(self.control.begin_takeover(self.developer,generation=view.generation))
        pending=self.control.snapshot()
        self.assertEqual(pending.state,OwnershipState.TRANSFER_PENDING)
        self.assertFalse(self.heartbeat(view))
        self.assertFalse(self.control.complete_takeover(self.developer,generation=pending.generation))
        self.evidence.add((view.generation,self.developer.session_id))
        self.assertFalse(self.control.complete_takeover(self.developer,generation=pending.generation))
        self.evidence.add((pending.generation,self.inspector.session_id))
        self.assertFalse(self.control.complete_takeover(self.inspector,generation=pending.generation))
        self.evidence.add((pending.generation,self.developer.session_id))
        self.assertTrue(self.control.complete_takeover(self.developer,generation=pending.generation))
        new=self.control.snapshot()
        self.assertEqual(new.owner_role,Role.DEVELOPER)
        self.assertNotEqual(new.lease_id,view.lease_id)
        self.assertFalse(self.control.complete_takeover(self.developer,generation=pending.generation))
        self.assertTrue(self.heartbeat(new,1,self.developer))

    def test_pending_transfer_times_out_without_even_late_positive_evidence(self):
        view=self.grant()
        self.assertTrue(self.control.begin_takeover(self.developer,generation=view.generation))
        pending=self.control.snapshot()
        self.evidence.add((pending.generation,self.developer.session_id))
        self.time.advance(TRANSFER_TIMEOUT_SECONDS)
        self.assertIsNone(self.control._requester)
        self.assert_inhibited("TRANSFER_TIMEOUT")
        self.assertFalse(self.control.complete_takeover(self.developer,generation=pending.generation))

    def test_authorization_and_recovery_provider_default_deny(self):
        self.control=ControlOwnership(self.current,clock=self.time.clock,schedule=self.time.schedule)
        view=self.control.snapshot()
        self.assertFalse(self.control.request_control(self.developer,generation=view.generation))
        self.assertFalse(self.control.request_control(self.observer,generation=view.generation))
        held=self.grant()
        self.assertTrue(self.control.release(self.inspector,generation=held.generation,lease_id=held.lease_id))
        blocked=self.assert_inhibited("OWNER_RELEASED")
        self.assertFalse(self.control.request_control(self.inspector,generation=blocked.generation))

    def test_provider_failure_or_evidence_that_expires_while_checked(self):
        view=self.grant()
        self.assertTrue(self.control.begin_takeover(self.developer,generation=view.generation))
        pending=self.control.snapshot()
        def fails(*args):
            raise RuntimeError("test evidence source unavailable")
        self.control._recovery_ready=fails
        with self.assertLogs("app.sessions.ownership",level="ERROR"):
            self.assertFalse(self.control.complete_takeover(self.developer,generation=pending.generation))
        def late(*args):
            self.time.advance(TRANSFER_TIMEOUT_SECONDS,dispatch=False)
            return True
        self.control._recovery_ready=late
        self.assertFalse(self.control.complete_takeover(self.developer,generation=pending.generation))
        self.assert_inhibited("TRANSFER_TIMEOUT")

    @expected_logs("app.sessions.ownership", ("WARNING", "Control link warning"))
    def test_elevation_retains_deadline_and_does_not_refresh_heartbeat(self):
        view=self.grant()
        self.time.advance(.5)
        self.assertTrue(self.heartbeat(view,4))
        renewed=self.control.snapshot()
        self.time.advance(.5)
        new=Session(Role.DEVELOPER,self.inspector.expires,self.inspector.session_id)
        self.sessions.remove(self.inspector)
        self.sessions.append(new)
        self.control.session_elevated(self.inspector,new)
        elevated=self.control.snapshot()
        self.assertEqual(elevated.deadline,renewed.deadline)
        self.assertEqual(elevated.lease_id,renewed.lease_id)
        self.assertNotEqual(elevated.generation,renewed.generation)
        self.assertFalse(self.heartbeat(renewed,5,new))
        self.assertTrue(self.heartbeat(elevated,1,new))
        self.time.advance(2)
        self.assert_reserved("CONTROL_TIMEOUT")

    def test_session_hard_expiry_bounds_lease_and_timer(self):
        self.inspector=Session(Role.INSPECTOR,self.time.now+.75)
        self.sessions.append(self.inspector)
        view=self.grant()
        self.assertEqual(view.deadline,self.inspector.expires)
        self.time.advance(.5)
        self.assertTrue(self.heartbeat(view))
        self.assertEqual(self.control.snapshot().deadline,self.inspector.expires)
        self.time.advance(.25)
        self.assert_inhibited("OWNER_SESSION_INVALID")

    def test_protection_revokes_even_pending_transfer_and_requires_new_evidence(self):
        held=self.grant()
        self.assertTrue(self.control.begin_takeover(self.developer,generation=held.generation))
        pending=self.control.snapshot()
        self.evidence.add((pending.generation,self.developer.session_id))
        self.control.inhibit()
        blocked=self.assert_inhibited("PROTECTION_INHIBIT")
        self.control.inhibit()
        self.assertEqual(blocked,self.control.snapshot())
        self.assertFalse(self.control.complete_takeover(self.developer,generation=pending.generation))
        self.assertFalse(self.control.request_control(self.developer,generation=blocked.generation))
        self.evidence.add((blocked.generation,self.developer.session_id))
        self.assertTrue(blocked.protection_active)
        self.assertFalse(self.control.request_control(self.developer,generation=blocked.generation))
        self.assertFalse(self.control.clear_protection(generation=pending.generation))
        self.assertTrue(self.control.clear_protection(generation=blocked.generation))
        cleared=self.control.snapshot()
        self.assertEqual(cleared.state,OwnershipState.INHIBITED)
        self.assertFalse(cleared.protection_active)
        self.assertFalse(self.control.request_control(self.developer,generation=cleared.generation))
        self.evidence.add((cleared.generation,self.developer.session_id))
        self.assertTrue(self.control.request_control(self.developer,generation=cleared.generation))

    def test_timer_failure_cannot_create_or_renew_lease(self):
        def unavailable(*args):
            raise RuntimeError("test timer unavailable")
        self.control=ControlOwnership(self.current,clock=self.time.clock,schedule=unavailable)
        with self.assertLogs("app.sessions.ownership",level="ERROR"):
            self.assertFalse(self.control.admit_initial_inspector(self.inspector,generation=self.control.snapshot().generation))
        self.assert_inhibited("TIMER_UNAVAILABLE")
        self.control=ControlOwnership(self.current,clock=self.time.clock,schedule=self.time.schedule)
        view=self.grant()
        self.control._schedule=unavailable
        with self.assertLogs("app.sessions.ownership",level="ERROR"):
            self.assertFalse(self.heartbeat(view))
        self.assert_inhibited("TIMER_UNAVAILABLE")

    def test_expired_elevation_cannot_retain_or_refresh_old_lease(self):
        held=self.grant()
        self.time.advance(CONTROL_TIMEOUT_SECONDS,dispatch=False)
        new=Session(Role.DEVELOPER,self.inspector.expires,self.inspector.session_id)
        self.sessions.remove(self.inspector)
        self.sessions.append(new)
        self.control.session_elevated(self.inspector,new)
        self.assert_inhibited("CONTROL_TIMEOUT")
        self.assertFalse(self.heartbeat(held,1,new))

    def test_pending_requester_session_expiry_revokes_intent(self):
        held=self.grant()
        self.developer=Session(Role.DEVELOPER,self.time.now+.5)
        self.sessions.append(self.developer)
        self.assertTrue(self.control.begin_takeover(self.developer,generation=held.generation))
        pending=self.control.snapshot()
        self.evidence.add((pending.generation,self.developer.session_id))
        self.time.advance(.5)
        self.assert_inhibited("REQUESTER_SESSION_INVALID")
        self.assertFalse(self.control.complete_takeover(self.developer,generation=pending.generation))

    def test_reservation_expires_without_extending_or_replaying_lease(self):
        old=self.grant()
        self.assertTrue(self.control.control_lost(self.inspector,generation=old.generation,lease_id=old.lease_id))
        reserved=self.assert_reserved("CONTROL_LINK_LOST")
        self.assertEqual(reserved.reservation_seconds,CONTROL_RESERVATION_SECONDS)
        self.evidence.add((reserved.generation,self.developer.session_id))
        self.assertFalse(self.control.synchronized_control(self.developer))
        self.assertFalse(self.control.request_control(self.developer,generation=reserved.generation))
        self.time.advance(179)
        self.assertEqual(self.control.snapshot().reservation_seconds,1)
        self.assertFalse(self.heartbeat(old))
        self.assertFalse(self.control.control_lost(self.inspector,generation=old.generation,lease_id=old.lease_id))
        self.time.advance(1)
        expired=self.assert_inhibited("RESERVATION_EXPIRED")
        self.evidence.add((expired.generation,self.inspector.session_id))
        self.assertTrue(self.control.synchronized_control(self.inspector))
        self.assertNotEqual(self.control.snapshot().lease_id,old.lease_id)

    def test_developer_release_logout_and_expired_reservation_return_to_inspector(self):
        for end in ("release","logout","timeout"):
            with self.subTest(end=end):
                self.setUp()
                old=self.grant()
                self.assertTrue(self.control.begin_takeover(self.developer,generation=old.generation))
                pending=self.control.snapshot()
                self.evidence.add((pending.generation,self.developer.session_id))
                self.assertTrue(self.control.complete_takeover(self.developer,generation=pending.generation))
                owned=self.control.snapshot()
                if end=="release":
                    self.assertTrue(self.control.release(self.developer,generation=owned.generation,lease_id=owned.lease_id))
                elif end=="logout":
                    self.control.session_ended(self.developer)
                else:
                    self.assertTrue(self.control.control_lost(self.developer,generation=owned.generation,lease_id=owned.lease_id))
                    reserved=self.assert_reserved("CONTROL_LINK_LOST")
                    self.evidence.add((reserved.generation,self.inspector.session_id))
                    self.assertFalse(self.control.synchronized_control(self.inspector))
                    self.time.advance(CONTROL_RESERVATION_SECONDS)
                free=self.control.snapshot()
                self.evidence.add((free.generation,self.inspector.session_id))
                self.assertTrue(self.control.synchronized_control(self.inspector))
                self.assertNotEqual(self.control.snapshot().lease_id,old.lease_id)
                self.assertFalse(self.control.synchronized_control(self.developer))

    def test_protection_cancels_reservation_and_never_automatically_regrants(self):
        old=self.grant()
        self.control.control_lost(self.inspector,generation=old.generation,lease_id=old.lease_id)
        self.control.inhibit()
        blocked=self.assert_inhibited("PROTECTION_INHIBIT")
        self.evidence.add((blocked.generation,self.inspector.session_id))
        self.assertFalse(self.control.synchronized_control(self.inspector))
        self.assertTrue(self.control.clear_protection(generation=blocked.generation))
        self.evidence.add((self.control.snapshot().generation,self.inspector.session_id))
        self.assertFalse(self.control.synchronized_control(self.inspector))

    def test_developer_reservation_can_restore_only_same_session_fresh_lease(self):
        old=self.grant()
        self.control.begin_takeover(self.developer,generation=old.generation)
        pending=self.control.snapshot()
        self.evidence.add((pending.generation,self.developer.session_id))
        self.assertTrue(self.control.complete_takeover(self.developer,generation=pending.generation))
        held=self.control.snapshot()
        self.control.control_lost(self.developer,generation=held.generation,lease_id=held.lease_id)
        reserved=self.assert_reserved("CONTROL_LINK_LOST")
        self.evidence.add((reserved.generation,self.developer.session_id))
        self.assertTrue(self.control.synchronized_control(self.developer))
        self.assertNotEqual(self.control.snapshot().lease_id,held.lease_id)
        self.assertFalse(self.heartbeat(held,session=self.developer))


class LoopTimerTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_event_loop_timer_retires_owner_without_polling(self):
        import asyncio
        # The real scheduler is exercised with a short session hard deadline,
        # not a changed production lease policy or actual device.
        record=Session(Role.INSPECTOR,time.monotonic()+.1)
        control=ControlOwnership(lambda s: s is record and s.expires>time.monotonic())
        self.assertTrue(control.admit_initial_inspector(record,generation=control.snapshot().generation))
        await asyncio.sleep(.2)
        self.assertIsNone(control._owner)
        self.assertEqual(control.snapshot().reason,"OWNER_SESSION_INVALID")
        self.assertIsNone(control._timer)
