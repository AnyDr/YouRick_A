"""One-shot authority checks without any transport or physical camera."""

from dataclasses import replace
from threading import Barrier, Thread
import unittest
from uuid import uuid4

from vision.capture_authority import (CHALLENGE_TIMEOUT_NS, PERMIT_MAX_NS, CaptureAuthorityFence,
                                      CaptureIdentity, Checkpoint)


def uid():
    return str(uuid4())


class Clock:
    def __init__(self):
        self.now = 10_000_000_000

    def __call__(self):
        return self.now


class FenceTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.identity = CaptureIdentity(uid(), "PREVIEW:session:lease:epoch", uid(), uid())
        self.fence = CaptureAuthorityFence(self.identity, clock=self.clock)

    def permit(self, c, **overrides):
        args = {"identity": self.identity, "challenge_id": c.challenge_id, "checkpoint": c.checkpoint,
                "allow": True, "permit_deadline_ns": self.clock.now + PERMIT_MAX_NS,
                "request_deadline_ns": self.clock.now + CHALLENGE_TIMEOUT_NS}
        args.update(overrides)
        return self.fence.decide(**args)

    def admission(self):
        c = self.fence.issue(Checkpoint.ADMISSION)
        self.assertTrue(self.permit(c))
        self.assertIs(self.fence.consume(c), True)
        return c

    def test_exact_two_ordered_one_shot_permits(self):
        first = self.admission()
        self.assertFalse(self.fence.consume(first))
        second = self.fence.issue(Checkpoint.BEFORE_EXPOSURE)
        self.assertNotEqual(first.challenge_id, second.challenge_id)
        self.assertIs(self.fence.consume(second), None)
        self.assertTrue(self.permit(second))
        self.assertFalse(self.permit(second))
        self.assertTrue(self.fence.consume(second))
        self.assertFalse(self.fence.consume(second))
        self.assertIsNone(self.fence.pending())
        with self.assertRaises(ValueError):
            self.fence.issue(Checkpoint.ADMISSION)

    def test_no_skipping_or_double_challenge(self):
        with self.assertRaises(ValueError):
            self.fence.issue(Checkpoint.BEFORE_EXPOSURE)
        with self.assertRaises(ValueError):
            self.fence.issue("ADMISSION")
        c = self.fence.issue(Checkpoint.ADMISSION)
        self.assertEqual(self.fence.pending(), c)
        with self.assertRaises(ValueError):
            self.fence.issue(Checkpoint.ADMISSION)
        self.assertIs(self.fence.consume(c), None)

    def test_exact_identity_all_fields(self):
        c = self.fence.issue(Checkpoint.ADMISSION)
        for field in ("request_id", "source_instance_id", "worker_generation", "authority_scope"):
            self.assertFalse(self.permit(c, identity=replace(self.identity, **{field: uid()})))
        self.assertTrue(self.permit(c))

    def test_wrong_challenge_and_checkpoint(self):
        c = self.fence.issue(Checkpoint.ADMISSION)
        self.assertFalse(self.permit(c, challenge_id=uid()))
        self.assertFalse(self.permit(c, checkpoint=Checkpoint.BEFORE_EXPOSURE))
        self.assertTrue(self.permit(c))
        self.assertTrue(self.fence.consume(c))

    def test_previous_checkpoint_cannot_authorize_exposure(self):
        a = self.admission()
        b = self.fence.issue(Checkpoint.BEFORE_EXPOSURE)
        self.assertFalse(self.permit(a))
        self.assertIsNone(self.fence.consume(b))
        self.assertTrue(self.permit(b))

    def test_expired_request_and_permit_rejected(self):
        c = self.fence.issue(Checkpoint.ADMISSION)
        for value in (self.clock.now - 1, self.clock.now):
            self.assertFalse(self.permit(c, request_deadline_ns=value))
            self.assertFalse(self.permit(c, permit_deadline_ns=value))
        self.assertTrue(self.permit(c))

    def test_permit_cannot_outlive_maximum_or_request(self):
        c = self.fence.issue(Checkpoint.ADMISSION)
        self.assertFalse(self.permit(c, permit_deadline_ns=self.clock.now + PERMIT_MAX_NS + 1))
        self.assertFalse(self.permit(c, request_deadline_ns=self.clock.now + PERMIT_MAX_NS - 1))
        self.assertTrue(self.permit(c, request_deadline_ns=self.clock.now + PERMIT_MAX_NS))
        self.assertTrue(self.fence.consume(c))

    def test_permit_cannot_outlive_challenge(self):
        c = self.fence.issue(Checkpoint.ADMISSION)
        self.clock.now = c.deadline_ns - 1
        self.assertFalse(self.permit(c))
        self.assertTrue(self.permit(c, permit_deadline_ns=c.deadline_ns))
        self.clock.now = c.deadline_ns
        self.assertFalse(self.fence.consume(c))

    def test_permit_expires_between_ipc_and_owner_consumption(self):
        c = self.fence.issue(Checkpoint.ADMISSION)
        self.assertTrue(self.permit(c))
        self.clock.now += PERMIT_MAX_NS
        self.assertFalse(self.fence.consume(c))
        with self.assertRaises(ValueError):
            self.fence.issue(Checkpoint.BEFORE_EXPOSURE)

    def test_challenge_expiry_without_response(self):
        c = self.fence.issue(Checkpoint.ADMISSION)
        self.clock.now += CHALLENGE_TIMEOUT_NS
        self.assertIsNone(self.fence.pending())
        self.assertFalse(self.permit(c))
        self.assertFalse(self.fence.consume(c))
        with self.assertRaises(ValueError):
            self.fence.issue(Checkpoint.ADMISSION)

    def test_deny_at_admission(self):
        c = self.fence.issue(Checkpoint.ADMISSION)
        self.assertTrue(self.permit(c, allow=False, permit_deadline_ns=None))
        self.assertFalse(self.permit(c))
        self.assertFalse(self.fence.consume(c))
        with self.assertRaises(ValueError):
            self.fence.issue(Checkpoint.BEFORE_EXPOSURE)

    def test_deny_after_autofocus(self):
        self.admission()
        c = self.fence.issue(Checkpoint.BEFORE_EXPOSURE)
        self.assertTrue(self.permit(c, allow=False, permit_deadline_ns=None))
        self.assertFalse(self.fence.consume(c))

    def test_invalid_decision_and_deadline_types(self):
        c = self.fence.issue(Checkpoint.ADMISSION)
        for kwargs in ({"allow": 1}, {"permit_deadline_ns": None},
                       {"allow": False}, {"request_deadline_ns": True},
                       {"permit_deadline_ns": 10.1}):
            self.assertFalse(self.permit(c, **kwargs))
        self.assertIsNone(self.fence.consume(c))

    def test_invalidate_after_grant(self):
        c = self.fence.issue(Checkpoint.ADMISSION)
        self.assertTrue(self.permit(c))
        self.fence.invalidate()
        self.fence.invalidate()
        self.assertFalse(self.fence.consume(c))
        self.assertFalse(self.permit(c))
        self.assertIsNone(self.fence.pending())

    def test_invalidate_before_exposure(self):
        self.admission()
        c = self.fence.issue(Checkpoint.BEFORE_EXPOSURE)
        self.fence.invalidate()
        self.assertFalse(self.permit(c))
        self.assertFalse(self.fence.consume(c))

    def test_two_concurrent_decisions_one_wins(self):
        c = self.fence.issue(Checkpoint.ADMISSION)
        barrier = Barrier(3)
        results = []
        def submit():
            barrier.wait(timeout=2)
            results.append(self.permit(c))
        workers = [Thread(target=submit) for _ in range(2)]
        for t in workers:
            t.start()
        barrier.wait(timeout=2)
        for t in workers:
            t.join(2)
            self.assertFalse(t.is_alive())
        self.assertEqual(sorted(results), [False, True])
        self.assertTrue(self.fence.consume(c))

    def test_no_renewal_even_if_unconsumed(self):
        c = self.fence.issue(Checkpoint.ADMISSION)
        self.assertTrue(self.permit(c))
        self.clock.now += PERMIT_MAX_NS - 1
        self.assertFalse(self.permit(c, permit_deadline_ns=self.clock.now + 1))
        self.clock.now += 1
        self.assertFalse(self.fence.consume(c))

    def test_invalid_identity(self):
        for kwargs in ({"request_id": "invalid"}, {"source_instance_id": uid().upper()},
                       {"worker_generation": ""}, {"authority_scope": "bad scope"},
                       {"authority_scope": "x"*129}):
            with self.assertRaises(ValueError):
                replace(self.identity, **kwargs)
