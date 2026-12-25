"""D.3.1 typed wire checks; current diagnostic Worker remains deny-all."""

from uuid import uuid4
import time
import unittest

import ycl_transport_v1_pb2 as ycl
import vision_worker_v1_pb2 as wire

from libraries.ycl.protocol import ProtocolError, make_reply_header, make_request_header
from vision.capture_authority import CaptureAuthorityFence, Checkpoint, PERMIT_MAX_NS
from vision.capture_contract import (apply_decision, identity_for, make_capture_request,
                                     validate_capture_activity, validate_capture_reply,
                                     validate_capture_request, validate_capture_status)
from vision.provider import CameraBinding
from vision.worker_protocol import WorkerSnapshot, respond_vision


def uid():
    return str(uuid4())


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.gen, self.source, self.id = uid(), uid(), uid()
        self.payload = wire.CaptureStart(request_id=self.id, camera_id="CAM01",
                                         preset_id="L09_BENCH", preset_revision=1,
                                         authority_scope="PREVIEW:session:lease:epoch")
        self.request = make_capture_request(self.source, self.gen, self.payload)

    def validate(self, req=None):
        return validate_capture_request(req or self.request, self.gen, time.monotonic_ns())

    def decision(self, challenge, **overrides):
        fields = {"request_id": self.id, "authority_scope": self.payload.authority_scope,
                  "challenge_id": challenge.challenge_id, "checkpoint": wire.ADMISSION,
                  "decision": wire.PERMIT,
                  "permit_deadline_monotonic_ns": time.monotonic_ns() + PERMIT_MAX_NS}
        fields.update(overrides)
        return make_capture_request(self.source, self.gen, wire.CaptureDecision(**fields))

    def status(self, state, **kwargs):
        return wire.CaptureStatus(request_id=self.id, state=state, **kwargs)

    def reply(self, status=None, code=ycl.OK):
        r = wire.VisionReply()
        r.header.CopyFrom(make_reply_header(self.request.header, self.gen, code))
        if status is not None:
            r.capture_status.CopyFrom(status)
        return r.SerializeToString()

    def completed(self):
        return self.status(wire.CAPTURE_COMPLETED, operation_id=uid(),
                           receipt=wire.CaptureReceipt(frame_id=uid(), original_media_id=uid(),
                                                       metadata_media_id=uid(), original_metadata_revision=1,
                                                       sidecar_metadata_revision=1, committed_realtime_ns=time.time_ns()))

    def invalid_status(self, s):
        with self.assertRaises(ProtocolError):
            validate_capture_status(s, self.id, time.monotonic_ns())

    def test_start_roundtrip(self):
        req = wire.VisionRequest.FromString(self.request.SerializeToString())
        self.assertEqual(self.validate(req), ycl.OK)
        self.assertEqual(identity_for(req).request_id, self.id)

    def test_status_query_generation_required(self):
        req = make_capture_request(self.source, self.gen, wire.CaptureStatusRequest(request_id=self.id))
        self.assertEqual(self.validate(req), ycl.OK)
        req.header.ClearField("expected_worker_generation")
        self.assertEqual(self.validate(req), ycl.INVALID_REQUEST)

    def test_stale_worker_generation(self):
        self.request.header.expected_worker_generation = uid()
        self.assertEqual(self.validate(), ycl.STALE_GENERATION)

    def test_expired_request(self):
        self.request.header.deadline_monotonic_ns = time.monotonic_ns() - 1
        self.assertEqual(self.validate(), ycl.DEADLINE_EXPIRED)

    def test_malformed_start(self):
        for name, value in (("request_id", "x"), ("camera_id", ""), ("preset_id", "/path"),
                            ("authority_scope", "bad scope"), ("preset_revision", 0)):
            req = wire.VisionRequest()
            req.CopyFrom(self.request)
            setattr(req.capture_start, name, value)
            self.assertEqual(self.validate(req), ycl.INVALID_REQUEST)

    def test_no_capture_dispatch_on_existing_worker(self):
        f = CaptureAuthorityFence(identity_for(self.request))
        c = f.issue(Checkpoint.ADMISSION)
        reqs = (self.request,
                make_capture_request(self.source, self.gen, wire.CaptureStatusRequest(request_id=self.id)),
                self.decision(c))
        snap = WorkerSnapshot(CameraBinding("CAM01", "picamera2", "/fake"),
                              "READY", time.monotonic_ns(), "STORAGE_READY")
        for req in reqs:
            result = validate_capture_reply(respond_vision(req.SerializeToString(), self.gen, snap), req)
            self.assertEqual(result.header.result, ycl.INVALID_REQUEST)
            self.assertIsNone(result.WhichOneof("payload"))
        self.assertIsNone(f.consume(c))

    def test_decision_applies_only_to_exact_fence(self):
        f = CaptureAuthorityFence(identity_for(self.request))
        c = f.issue(Checkpoint.ADMISSION)
        req = self.decision(c)
        self.assertTrue(apply_decision(f, req, self.gen, time.monotonic_ns()))
        self.assertFalse(apply_decision(f, req, self.gen, time.monotonic_ns()))
        self.assertTrue(f.consume(c))

    def test_wrong_scope_and_source(self):
        f = CaptureAuthorityFence(identity_for(self.request))
        c = f.issue(Checkpoint.ADMISSION)
        for field in ("authority_scope", "source_instance_id"):
            req = self.decision(c)
            if field == "authority_scope":
                req.capture_decision.authority_scope = uid()
            else:
                req.header.source_instance_id = uid()
            self.assertFalse(apply_decision(f, req, self.gen, time.monotonic_ns()))
        self.assertIsNone(f.consume(c))

    def test_denial_explicit_without_permit_deadline(self):
        f = CaptureAuthorityFence(identity_for(self.request))
        c = f.issue(Checkpoint.ADMISSION)
        req = make_capture_request(self.source, self.gen, wire.CaptureDecision(
            request_id=self.id, authority_scope=self.payload.authority_scope, challenge_id=c.challenge_id,
            checkpoint=wire.ADMISSION, decision=wire.DENY))
        self.assertTrue(apply_decision(f, req, self.gen, time.monotonic_ns()))
        self.assertFalse(f.consume(c))

    def test_permit_invalid_fields(self):
        f = CaptureAuthorityFence(identity_for(self.request))
        c = f.issue(Checkpoint.ADMISSION)
        for change in (
                lambda p: p.ClearField("permit_deadline_monotonic_ns"),
                lambda p: setattr(p, "permit_deadline_monotonic_ns", time.monotonic_ns() + PERMIT_MAX_NS * 2),
                lambda p: setattr(p, "decision", wire.DENY),
                lambda p: setattr(p, "checkpoint", wire.CHECKPOINT_UNSPECIFIED),
                lambda p: setattr(p, "decision", wire.DECISION_UNSPECIFIED),
                lambda p: setattr(p, "challenge_id", "invalid")):
            req = self.decision(c)
            change(req.capture_decision)
            self.assertEqual(self.validate(req), ycl.INVALID_REQUEST)

    def test_status_accepted_is_not_receipt(self):
        r = validate_capture_reply(self.reply(self.status(wire.CAPTURE_ACCEPTED)), self.request)
        self.assertFalse(r.capture_status.HasField("receipt"))
        self.assertFalse(r.capture_status.HasField("operation_id"))

    def test_completed_requires_durable_receipt_members_and_operation(self):
        s = self.completed()
        self.assertEqual(validate_capture_reply(self.reply(s), self.request).capture_status, s)
        for field in ("operation_id", "receipt"):
            bad = self.completed()
            bad.ClearField(field)
            self.invalid_status(bad)
        bad = self.completed()
        bad.receipt.metadata_media_id = bad.receipt.original_media_id
        self.invalid_status(bad)
        bad = self.completed()
        bad.receipt.original_metadata_revision = 0
        self.invalid_status(bad)

    def test_incomplete_receipt_forbidden(self):
        s = self.completed()
        s.state = wire.CAPTURE_SAVING
        self.invalid_status(s)

    def test_challenge_phase_operation_binding(self):
        challenge = wire.AuthorityChallenge(challenge_id=uid(), checkpoint=wire.ADMISSION,
                                             deadline_monotonic_ns=time.monotonic_ns()+100_000_000)
        s = self.status(wire.CAPTURE_WAITING_AUTHORITY, challenge=challenge)
        validate_capture_status(s, self.id, time.monotonic_ns())
        s.operation_id = uid()
        self.invalid_status(s)
        s.challenge.checkpoint = wire.BEFORE_EXPOSURE
        validate_capture_status(s, self.id, time.monotonic_ns())
        s.ClearField("operation_id")
        self.invalid_status(s)

    def test_expired_challenge_is_observation_not_permission(self):
        s = self.status(wire.CAPTURE_WAITING_AUTHORITY, challenge=wire.AuthorityChallenge(
            challenge_id=uid(), checkpoint=wire.ADMISSION, deadline_monotonic_ns=time.monotonic_ns()-1))
        validate_capture_status(s, self.id, time.monotonic_ns())
        s.challenge.deadline_monotonic_ns = time.monotonic_ns()+2_000_000_000
        self.invalid_status(s)

    def test_uncertain_not_completed(self):
        s = self.status(wire.CAPTURE_UNCERTAIN, operation_id=uid(), error_code="CAPTURE_TIMEOUT")
        validate_capture_status(s, self.id, time.monotonic_ns())
        s.ClearField("error_code")
        self.invalid_status(s)
        s.error_code = "/tmp/private/file"
        self.invalid_status(s)

    def test_wrong_reply_request_id_and_generation(self):
        s = self.status(wire.CAPTURE_ACCEPTED)
        s.request_id = uid()
        with self.assertRaises(ProtocolError):
            validate_capture_reply(self.reply(s), self.request)
        r = wire.VisionReply.FromString(self.reply(self.status(wire.CAPTURE_ACCEPTED)))
        r.header.worker_generation = uid()
        with self.assertRaises(ProtocolError):
            validate_capture_reply(r.SerializeToString(), self.request)

    def test_explicit_activity_legacy_unknown_and_unsettled(self):
        s = wire.WorkerStatus()
        self.assertIsNone(validate_capture_activity(s))
        s.capture_activity = wire.CAPTURE_ACTIVITY_DISABLED
        self.assertEqual(validate_capture_activity(s), wire.CAPTURE_ACTIVITY_DISABLED)
        s.capture_activity = wire.CAPTURE_ACTIVITY_IDLE
        self.assertEqual(validate_capture_activity(s), wire.CAPTURE_ACTIVITY_IDLE)
        s.capture_activity = wire.CAPTURE_ACTIVITY_ACTIVE
        with self.assertRaises(ProtocolError):
            validate_capture_activity(s)
        s.capture_request_id = self.id
        self.assertEqual(validate_capture_activity(s), wire.CAPTURE_ACTIVITY_ACTIVE)
        s.capture_activity = wire.CAPTURE_ACTIVITY_UNSETTLED
        self.assertEqual(validate_capture_activity(s), wire.CAPTURE_ACTIVITY_UNSETTLED)
        s.ClearField("capture_request_id")
        self.assertEqual(validate_capture_activity(s), wire.CAPTURE_ACTIVITY_UNSETTLED)
        s.capture_activity = wire.CAPTURE_ACTIVITY_UNSPECIFIED
        with self.assertRaises(ProtocolError):
            validate_capture_activity(s)
