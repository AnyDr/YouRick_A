"""D.3.2 owner-slot checks: fake provider, real SQLite/files, no IPC dependencies."""

from dataclasses import replace
import json
from pathlib import Path
import tempfile
from threading import Event, Thread, current_thread
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from storage.catalogue import Catalogue
from storage.publication import Publication
from storage.recovery import Recovery
from vision.bench_capture import L09
from vision.capture_profiles import L09B
from vision.capture_authority import CaptureIdentity, Checkpoint
from vision.capture_execution import CaptureExecution, Intent
from vision.manager import CameraManager
from vision.provider import CameraBinding, CameraStatus, CapturedFrame, ProviderError, ProviderState

BINDING = CameraBinding("CAM01", "fake", "opaque-device")


def uid():
    return str(uuid4())


def wait_until(get, predicate, timeout=3):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = get()
        if predicate(value):
            return value
        time.sleep(.002)
    raise AssertionError(f"condition not met: {get()!r}")


class FakeProvider:
    def __init__(self, binding):
        self.binding = binding
        self.owner = current_thread()
        self.state = ProviderState.UNAVAILABLE
        self.events = []
        self.fail = None
        self.gate = None
        self.entered, self.unblock = Event(), Event()

    def _event(self, name):
        assert current_thread() is self.owner
        self.events.append(name)
        if self.gate == name:
            self.entered.set()
            if not self.unblock.wait(4):
                raise RuntimeError("test gate timeout")
        if self.fail == name:
            self.state = ProviderState.ERROR
            raise ProviderError("FAKE_FAILURE", name)

    def status(self):
        assert current_thread() is self.owner
        return CameraStatus(self.binding, self.state, self.state != ProviderState.UNAVAILABLE,
                            False, time.time_ns())

    def initialize(self):
        self._event("initialize")
        self.state = ProviderState.READY

    def configure(self, profile):
        self._event("configure")
        return {"resolution": list(profile.resolution)}

    def autofocus(self, timeout):
        self._event("autofocus")

    def capture(self, timeout, max_bytes):
        self._event("capture")
        return CapturedFrame("dng", b"fake raw bytes", {"af_focused": True}, time.time_ns(), 0.1)

    def release(self):
        self._event("release")
        self.state = ProviderState.UNAVAILABLE


class Harness:
    """Owner constructed in its own thread; catalogue/driver never escape to IPC."""
    def __init__(self, root, profile=L09, *, idle=None):
        self.root = root
        self.idle = idle
        self.stop = Event()
        self.executor = CaptureExecution(BINDING, profile, self.stop)
        self.generation, self.source = uid(), uid()
        self.provider = None
        self.clean = None
        self.error = None
        self.thread = Thread(target=self._run)
        self.thread.start()
        wait_until(self.executor.activity, lambda s: s == ("IDLE", None))

    def _run(self):
        try:
            with Catalogue(self.root, reserve_bytes=0) as cat:
                with Recovery(cat) as recovery:
                    while not recovery.done:
                        recovery.step()
                self.provider = FakeProvider(BINDING)
                manager = CameraManager(self.provider, cat, checkpoint_check=self.executor.checkpoint,
                                        progress=self.executor.progress)
                self.executor.run(manager, lambda _: None, idle=self.idle)
                self.provider.release()
                self.clean = cat.clean_shutdown()
        except BaseException as exc:
            self.error = exc

    def close(self):
        self.stop.set()
        self.thread.join(5)
        assert not self.thread.is_alive(), "owner did not stop"
        if self.error is not None:
            raise self.error

    def intent(self, rid=None, scope="BENCH_TEST"):
        return Intent(CaptureIdentity(rid or uid(), scope, self.source, self.generation),
                      BINDING.camera_id, self.executor.profile.preset_id, self.executor.profile.revision)

    def wait(self, intent, state, checkpoint=None):
        return wait_until(lambda: self.executor.status(intent.request_id),
                          lambda obs: obs.state == state and (checkpoint is None or
                              (obs.challenge is not None and obs.challenge.checkpoint == checkpoint)))

    def decision(self, obs, allow=True, identity=None):
        c = obs.challenge
        now = time.monotonic_ns()
        return self.executor.decide(lambda fence: fence.decide(
            identity or c.identity, c.challenge_id, c.checkpoint, allow=allow,
            permit_deadline_ns=min(now + 200_000_000, c.deadline_ns) if allow else None,
            request_deadline_ns=now + 1_000_000_000))

    def admit(self, intent):
        assert self.executor.start(intent).state == "ACCEPTED"
        c = self.wait(intent, "WAITING_AUTHORITY", Checkpoint.ADMISSION)
        assert self.decision(c) is not None

    def expose(self, intent):
        c = self.wait(intent, "WAITING_AUTHORITY", Checkpoint.BEFORE_EXPOSURE)
        assert self.decision(c) is not None

    def complete(self, intent):
        self.admit(intent)
        self.expose(intent)
        return self.wait(intent, "COMPLETED")


class IdlePriorityTests(unittest.TestCase):
    def test_one_idle_poll_then_admitted_capture(self):
        entered, unblock = Event(), Event()
        calls = []
        def idle():
            calls.append("poll")
            entered.set()
            if not unblock.wait(3):
                raise RuntimeError("idle gate expired")
            time.sleep(.005)
            return True
        with tempfile.TemporaryDirectory() as root:
            harness = Harness(Path(root), idle=idle)
            try:
                self.assertTrue(entered.wait(2))
                intent = harness.intent()
                self.assertEqual(harness.executor.start(intent).state, "ACCEPTED")
                self.assertEqual(len(calls), 1)
                unblock.set()
                admission = harness.wait(intent, "WAITING_AUTHORITY", Checkpoint.ADMISSION)
                self.assertEqual(len(calls), 1)
                self.assertIsNotNone(harness.decision(admission))
                exposure = harness.wait(intent, "WAITING_AUTHORITY", Checkpoint.BEFORE_EXPOSURE)
                self.assertEqual(len(calls), 1)
                self.assertIsNotNone(harness.decision(exposure))
                harness.wait(intent, "COMPLETED")
                wait_until(lambda: len(calls), lambda n: n > 1)
                self.assertEqual(harness.provider.events.count("capture"), 1)
            finally:
                unblock.set()
                harness.close()


class ExecutionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.h = self.make_harness()

    def make_harness(self, profile=L09):
        h = Harness(self.root, profile)
        self.addCleanup(h.close)
        return h

    def test_receipt_and_exactly_one_capture(self):
        i = self.h.intent()
        r = self.h.complete(i)
        self.assertEqual(self.h.executor.start(i), r)
        self.assertEqual(self.h.provider.events.count("capture"), 1)
        self.assertEqual(self.h.executor.activity(), ("IDLE", None))
        self.assertEqual(r.receipt.original_metadata_revision, 1)
        self.assertEqual(r.receipt.sidecar_metadata_revision, 1)
        data = json.loads(next(self.root.glob("working/*.json")).read_text())
        self.assertEqual(data["original_media_id"], r.receipt.original_media_id)
        self.assertEqual(data["frame_id"], r.receipt.frame_id)
        self.h.close()
        self.assertTrue(self.h.clean)
        with Catalogue(self.root, reserve_bytes=0) as cat:
            self.assertEqual(cat.operation_by_request(i.request_id)["id"], r.operation_id)
            self.assertEqual(cat.settled_receipt(r.operation_id)["committed_ns"], r.receipt.committed_realtime_ns)
            self.assertEqual(cat.capacity()["reserved_bytes"], 0)

    def test_restart_historical_status_and_start_no_camera(self):
        i = self.h.intent()
        r = self.h.complete(i)
        self.h.close()
        second = self.make_harness()
        new_i = second.intent(i.request_id)
        self.assertEqual(second.wait(new_i, "COMPLETED"), r)
        self.assertEqual(second.executor.start(new_i).state, "ACCEPTED")
        self.assertEqual(second.wait(new_i, "COMPLETED"), r)
        self.assertEqual(second.provider.events, [])

    def test_historical_conflict_scope_or_profile(self):
        i = self.h.intent()
        self.h.complete(i)
        self.h.close()
        second = self.make_harness()
        new_i = second.intent(i.request_id, "OTHER_SCOPE")
        second.executor.start(new_i)
        second.wait(new_i, "CONFLICT")
        self.assertEqual(second.provider.events, [])
        self.assertEqual(second.executor.start(replace(new_i, revision=2)).state, "CONFLICT")

    def test_changed_active_profile_preserves_historical_lookup(self):
        old = self.h.intent()
        receipt = self.h.complete(old)
        self.h.close()
        second = self.make_harness(L09B)
        current = second.intent(old.request_id)
        self.assertEqual(second.wait(current, "COMPLETED"), receipt)
        self.assertEqual(second.provider.events, [])
        # Changing a settled request's profile is not a new exposure.
        second.executor.start(current)
        second.wait(current, "CONFLICT")
        self.assertEqual(second.provider.events, [])
        # A registered but inactive profile is not authorisation to expose.
        inactive = replace(second.intent(), preset_id=L09.preset_id)
        second.executor.start(inactive)
        self.assertEqual(second.wait(inactive, "REJECTED").error_code, "UNSUPPORTED_CAPTURE_PROFILE")
        self.assertEqual(second.provider.events, [])
        new = second.intent()
        second.complete(new)
        self.assertEqual(second.provider.events.count("capture"), 1)
        self.assertEqual(second.provider.events.count("autofocus"), 1)

    def test_historical_unknown_status_only(self):
        i = self.h.intent()
        self.assertEqual(self.h.executor.status(i.request_id).state, "BUSY")
        self.h.wait(i, "NOT_FOUND")
        self.assertEqual(self.h.provider.events, [])
        self.h.complete(i)  # invalidate cached historical NOT_FOUND on explicit new start

    def test_duplicate_and_conflict_while_admitted(self):
        i = self.h.intent()
        self.h.executor.start(i)
        c = self.h.wait(i, "WAITING_AUTHORITY", Checkpoint.ADMISSION)
        self.assertEqual(self.h.executor.start(i), c)
        other = replace(i, identity=replace(i.identity, source_instance_id=uid()))
        self.assertEqual(self.h.executor.start(other).state, "CONFLICT")
        self.assertEqual(self.h.executor.start(self.h.intent()).state, "BUSY")
        self.assertEqual(self.h.executor.status(uid()).state, "BUSY")
        self.assertIsNone(self.h.decision(c, identity=other.identity))
        self.assertIsNotNone(self.h.decision(c))
        self.assertIsNone(self.h.decision(c))
        self.h.expose(i)
        self.h.wait(i, "COMPLETED")
        self.assertEqual(self.h.provider.events.count("capture"), 1)

    def test_denial_before_admission(self):
        i = self.h.intent()
        self.h.executor.start(i)
        c = self.h.wait(i, "WAITING_AUTHORITY", Checkpoint.ADMISSION)
        self.h.decision(c, False)
        self.h.wait(i, "REJECTED")
        self.assertEqual(self.h.provider.events, [])
        self.h.close()
        with Catalogue(self.root, reserve_bytes=0) as cat:
            self.assertIsNone(cat.operation_by_request(i.request_id))

    def test_denial_after_af_cancels_only_unused(self):
        i = self.h.intent()
        self.h.admit(i)
        c = self.h.wait(i, "WAITING_AUTHORITY", Checkpoint.BEFORE_EXPOSURE)
        self.assertIsNotNone(c.operation_id)
        self.h.decision(c, False)
        r = self.h.wait(i, "CANCELLED")
        self.assertEqual(r.operation_id, c.operation_id)
        self.assertNotIn("capture", self.h.provider.events)
        self.assertEqual(self.h.executor.start(i), r)
        self.h.close()
        with Catalogue(self.root, reserve_bytes=0) as cat:
            self.assertEqual(cat.operation_by_request(i.request_id)["state"], "CANCELLED")
            self.assertEqual(cat.capacity()["reserved_bytes"], 0)

    def test_challenge_timeout_no_exposure(self):
        i = self.h.intent()
        self.h.admit(i)
        c = self.h.wait(i, "WAITING_AUTHORITY", Checkpoint.BEFORE_EXPOSURE)
        self.h.wait(i, "CANCELLED")
        self.assertIsNone(self.h.decision(c))
        self.assertNotIn("capture", self.h.provider.events)

    def test_stop_before_exposure(self):
        i = self.h.intent()
        self.h.admit(i)
        c = self.h.wait(i, "WAITING_AUTHORITY", Checkpoint.BEFORE_EXPOSURE)
        self.h.stop.set()
        self.assertIsNone(self.h.decision(c))
        self.h.close()
        self.assertTrue(self.h.clean)
        self.assertEqual(self.h.executor.status(i.request_id).state, "CANCELLED")
        self.assertNotIn("capture", self.h.provider.events)

    def test_stop_after_submission_finishes_storage(self):
        i = self.h.intent()
        self.h.provider.gate = "capture"
        self.h.admit(i)
        self.h.expose(i)
        try:
            self.assertTrue(self.h.provider.entered.wait(2))
            self.h.stop.set()
            self.assertEqual(self.h.executor.status(i.request_id).state, "ACQUIRING")
            self.assertIsNone(self.h.clean)
        finally:
            self.h.provider.unblock.set()
        self.h.close()
        self.assertTrue(self.h.clean)
        self.assertEqual(self.h.executor.status(i.request_id).state, "COMPLETED")

    def test_blocked_af_status_and_busy_not_queued(self):
        i = self.h.intent()
        other = self.h.intent()
        self.h.provider.gate = "autofocus"
        self.h.admit(i)
        try:
            self.assertTrue(self.h.provider.entered.wait(2))
            begin = time.monotonic()
            for _ in range(50):
                self.assertEqual(self.h.executor.status(i.request_id).state, "FOCUSING")
                self.assertEqual(self.h.executor.activity(), ("ACTIVE", i.request_id))
                self.assertEqual(self.h.executor.start(other).state, "BUSY")
            self.assertLess(time.monotonic() - begin, .5)
        finally:
            self.h.provider.unblock.set()
        self.h.expose(i)
        self.h.wait(i, "COMPLETED")
        self.h.wait(other, "NOT_FOUND")
        self.assertEqual(self.h.provider.events.count("capture"), 1)

    def test_blocked_storage_not_complete_and_no_new_capture(self):
        i = self.h.intent()
        entered, unblock = Event(), Event()
        publish = Publication.publish
        def gated(pub, *a, **kw):
            entered.set()
            if not unblock.wait(4):
                raise RuntimeError("test gate timeout")
            return publish(pub, *a, **kw)
        with patch.object(Publication, "publish", gated):
            self.h.admit(i)
            self.h.expose(i)
            try:
                self.assertTrue(entered.wait(2))
                obs = self.h.executor.status(i.request_id)
                self.assertEqual(obs.state, "SAVING")
                self.assertIsNone(obs.receipt)
                self.assertEqual(self.h.executor.start(self.h.intent()).state, "BUSY")
            finally:
                unblock.set()
            self.h.wait(i, "COMPLETED")

    def test_failed_storage_retains_unsettled_blocks_start(self):
        i = self.h.intent()
        with patch.object(Publication, "publish", side_effect=OSError("disk error")):
            self.h.admit(i)
            self.h.expose(i)
            obs = self.h.wait(i, "PENDING_STORAGE")
        self.assertIsNone(obs.receipt)
        self.assertEqual(self.h.executor.activity(), ("UNSETTLED", i.request_id))
        self.assertEqual(self.h.executor.start(i), obs)
        self.assertEqual(self.h.executor.start(self.h.intent()).state, "REJECTED")
        self.assertEqual(self.h.provider.events.count("capture"), 1)
        self.h.close()
        self.assertFalse(self.h.clean)
        with Catalogue(self.root, reserve_bytes=0) as cat:
            self.assertIsNone(cat.settled_receipt(obs.operation_id))
            self.assertEqual(cat.operation(obs.operation_id)["state"], "SEALED")

    def test_uncertain_capture_not_retried(self):
        i = self.h.intent()
        self.h.provider.fail = "capture"
        self.h.admit(i)
        self.h.expose(i)
        obs = self.h.wait(i, "UNCERTAIN")
        self.assertEqual(self.h.executor.start(i), obs)
        self.assertEqual(self.h.executor.start(self.h.intent()).state, "REJECTED")
        self.h.close()
        self.assertFalse(self.h.clean)
        self.assertEqual(self.h.provider.events.count("capture"), 1)

    def test_failed_cancellation_is_unsettled(self):
        i = self.h.intent()
        with patch.object(Catalogue, "cancel_unused", side_effect=OSError("cancel error")):
            self.h.admit(i)
            c = self.h.wait(i, "WAITING_AUTHORITY", Checkpoint.BEFORE_EXPOSURE)
            self.h.decision(c, False)
            self.h.wait(i, "UNCERTAIN")
        self.assertEqual(self.h.executor.activity(), ("UNSETTLED", i.request_id))
        self.assertNotIn("capture", self.h.provider.events)
        self.h.close()
        self.assertFalse(self.h.clean)

    def test_provider_error_before_capture_cancels_and_blocks(self):
        i = self.h.intent()
        self.h.provider.fail = "autofocus"
        self.h.admit(i)
        self.h.wait(i, "CANCELLED")
        self.assertEqual(self.h.executor.activity(), ("UNSETTLED", i.request_id))
        self.assertNotIn("capture", self.h.provider.events)
        self.h.close()
        self.assertTrue(self.h.clean)

    def test_unsupported_profile_no_camera(self):
        i = replace(self.h.intent(), revision=99)
        self.h.executor.start(i)
        self.h.wait(i, "REJECTED")
        self.assertEqual(self.h.provider.events, [])

    def test_unsettled_root_sync_never_returns_receipt(self):
        i = self.h.intent()
        with patch.object(Catalogue, "_confirm_root_sync", side_effect=OSError("sync fence failed")):
            self.h.admit(i)
            self.h.expose(i)
            obs = self.h.wait(i, "PENDING_STORAGE")
        self.assertIsNone(obs.receipt)
        self.assertEqual(self.h.executor.activity(), ("UNSETTLED", i.request_id))
        self.h.close()
        self.assertFalse(self.h.clean)
        with Catalogue(self.root, reserve_bytes=0) as cat:
            self.assertEqual(cat.operation(obs.operation_id)["state"], "COMMITTED")
            self.assertIsNone(cat.settled_receipt(obs.operation_id))

    def test_stop_at_initial_challenge_no_reservation(self):
        i = self.h.intent()
        self.h.executor.start(i)
        self.h.wait(i, "WAITING_AUTHORITY", Checkpoint.ADMISSION)
        self.h.close()
        self.assertTrue(self.h.clean)
        self.assertNotIn("initialize", self.h.provider.events)
        with Catalogue(self.root, reserve_bytes=0) as cat:
            self.assertIsNone(cat.operation_by_request(i.request_id))

    def test_historical_old_capture_while_newer_completed(self):
        first = self.h.intent()
        receipt = self.h.complete(first)
        self.h.complete(self.h.intent())
        self.assertEqual(self.h.wait(first, "COMPLETED"), receipt)
        self.assertEqual(self.h.provider.events.count("capture"), 2)

    def test_new_unique_request_after_completion(self):
        first = self.h.complete(self.h.intent())
        second = self.h.complete(self.h.intent())
        self.assertNotEqual(first.operation_id, second.operation_id)
        self.assertEqual(self.h.provider.events.count("capture"), 2)


if __name__ == "__main__":
    unittest.main()
