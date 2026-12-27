"""Typed capture contract validation for the isolated executor.

No camera calls, role/lease interpretation, queue, socket owner or registry.
The default diagnostic worker deliberately rejects capture messages.
"""

import re
import time

import vision_worker_v1_pb2 as wire
import ycl_transport_v1_pb2 as ycl

from libraries.ycl.protocol import (ProtocolError, make_request_header, parse_message,
                                   validate_reply_header, validate_request_header)
from vision.capture_authority import (CHALLENGE_TIMEOUT_NS, PERMIT_MAX_NS, CaptureIdentity,
                                      Checkpoint, identifier, uuid4_id, sch_request_id)

_CAPTURE_FIELDS = {
    "capture_start": wire.CaptureStart,
    "capture_status": wire.CaptureStatusRequest,
    "capture_decision": wire.CaptureDecision,
}
_PHASES = {wire.ADMISSION: Checkpoint.ADMISSION, wire.BEFORE_EXPOSURE: Checkpoint.BEFORE_EXPOSURE}
_ACTIVE_OPERATION = {wire.CAPTURE_PREPARING, wire.CAPTURE_FOCUSING, wire.CAPTURE_ACQUIRING,
                     wire.CAPTURE_SAVING, wire.CAPTURE_PENDING_STORAGE,
                     wire.CAPTURE_UNCERTAIN, wire.CAPTURE_CANCELLED, wire.CAPTURE_COMPLETED}
_ERROR_STATES = {wire.CAPTURE_REJECTED, wire.CAPTURE_BUSY, wire.CAPTURE_CONFLICT,
                 wire.CAPTURE_FAILED_UNSTARTED, wire.CAPTURE_PENDING_STORAGE, wire.CAPTURE_UNCERTAIN}
_VALID_STATES = _ACTIVE_OPERATION | _ERROR_STATES | {
    wire.CAPTURE_ACCEPTED, wire.CAPTURE_WAITING_AUTHORITY, wire.CAPTURE_NOT_FOUND}
_NO_OPERATION = {wire.CAPTURE_ACCEPTED, wire.CAPTURE_REJECTED, wire.CAPTURE_BUSY,
                 wire.CAPTURE_CONFLICT, wire.CAPTURE_NOT_FOUND}


def validate_capture_request(request, generation, now_ns):
    """Reuse generic YCL framing/version/deadline validation, never authorize."""
    if not request.HasField("header"):
        raise ProtocolError("MISSING_HEADER")
    h = request.header
    result = validate_request_header(h, generation, now_ns)
    if result != ycl.OK:
        return result
    kind = request.WhichOneof("payload")
    if kind not in _CAPTURE_FIELDS or not h.HasField("expected_worker_generation"):
        return ycl.INVALID_REQUEST
    p = getattr(request, kind)
    if not uuid4_id(p.request_id):
        return ycl.INVALID_REQUEST
    if kind == "capture_start":
        if not identifier(p.camera_id) or not identifier(p.preset_id) or not identifier(p.authority_scope) or not p.preset_revision:
            return ycl.INVALID_REQUEST
    elif kind == "capture_status":
        if p.HasField("authority_scope") and not identifier(p.authority_scope):
            return ycl.INVALID_REQUEST
    elif kind == "capture_decision":
        if (not identifier(p.authority_scope) or not uuid4_id(p.challenge_id)
                or p.checkpoint not in _PHASES or p.decision not in (wire.PERMIT, wire.DENY)):
            return ycl.INVALID_REQUEST
        if p.decision == wire.PERMIT:
            if (not p.HasField("permit_deadline_monotonic_ns") or
                    not now_ns < p.permit_deadline_monotonic_ns <= min(
                        now_ns + PERMIT_MAX_NS, h.deadline_monotonic_ns)):
                return ycl.INVALID_REQUEST
        elif p.HasField("permit_deadline_monotonic_ns"):
            return ycl.INVALID_REQUEST
    return ycl.OK


def make_capture_request(source_instance_id, generation, payload, timeout_ms=1000):
    """Correlate a typed request to an already observed worker generation."""
    req = wire.VisionRequest()
    req.header.CopyFrom(make_request_header(source_instance_id, timeout_ms,
                                             expected_generation=generation))
    for name, cls in _CAPTURE_FIELDS.items():
        if isinstance(payload, cls):
            getattr(req, name).CopyFrom(payload)
            break
    else:
        raise ValueError("invalid capture payload")
    if validate_capture_request(req, generation, time.monotonic_ns()) != ycl.OK:
        raise ValueError("invalid capture request")
    return req


def identity_for(request):
    """Only call after successful validation of start/decision on this worker."""
    kind = request.WhichOneof("payload")
    if kind not in ("capture_start", "capture_decision"):
        raise ValueError("capture start or decision required")
    p, h = getattr(request, kind), request.header
    return CaptureIdentity(p.request_id, p.authority_scope, h.source_instance_id, h.expected_worker_generation)


def apply_decision(fence, request, generation, now_ns):
    """Apply a validated decision to its existing fence; no creation or dispatch."""
    if (validate_capture_request(request, generation, now_ns) != ycl.OK
            or request.WhichOneof("payload") != "capture_decision"):
        return False
    p = request.capture_decision
    return fence.decide(identity_for(request), p.challenge_id, _PHASES[p.checkpoint],
                        allow=p.decision == wire.PERMIT,
                        permit_deadline_ns=p.permit_deadline_monotonic_ns if p.HasField("permit_deadline_monotonic_ns") else None,
                        request_deadline_ns=request.header.deadline_monotonic_ns)


def validate_capture_status(status, request_id, now_ns):
    state = status.state
    if (not uuid4_id(request_id) or status.request_id != request_id or state not in _VALID_STATES):
        raise ProtocolError("INVALID_CAPTURE_STATUS")
    has_op = status.HasField("operation_id")
    if ((has_op and not uuid4_id(status.operation_id)) or (state in _ACTIVE_OPERATION and not has_op)
            or (state in _NO_OPERATION and has_op)):
        raise ProtocolError("INVALID_CAPTURE_STATUS")
    if status.HasField("error_code") != (state in _ERROR_STATES):
        raise ProtocolError("INVALID_CAPTURE_STATUS")
    if status.HasField("error_code") and not re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", status.error_code):
        raise ProtocolError("INVALID_CAPTURE_STATUS")
    if status.HasField("challenge") != (state == wire.CAPTURE_WAITING_AUTHORITY):
        raise ProtocolError("INVALID_CAPTURE_STATUS")
    if state == wire.CAPTURE_WAITING_AUTHORITY:
        c = status.challenge
        if (not uuid4_id(c.challenge_id) or c.checkpoint not in _PHASES
                or not 0 < c.deadline_monotonic_ns <= now_ns + CHALLENGE_TIMEOUT_NS
                or has_op != (c.checkpoint == wire.BEFORE_EXPOSURE)):
            raise ProtocolError("INVALID_CAPTURE_STATUS")
        # A challenge may expire in transit. It remains an observation, not
        # permission; a producer must never approve an expired challenge.
    if status.HasField("receipt") != (state == wire.CAPTURE_COMPLETED):
        raise ProtocolError("INVALID_CAPTURE_STATUS")
    if state == wire.CAPTURE_COMPLETED:
        r = status.receipt
        ids = (status.operation_id, r.frame_id, r.original_media_id, r.metadata_media_id)
        if (not all(uuid4_id(x) for x in ids) or len(set(ids)) != len(ids)
                or not r.original_metadata_revision or not r.sidecar_metadata_revision
                or not r.committed_realtime_ns):
            raise ProtocolError("INVALID_CAPTURE_STATUS")
    return status


def validate_capture_reply(data, request):
    reply = parse_message(wire.VisionReply, data)
    if not reply.HasField("header"):
        raise ProtocolError("MISSING_HEADER")
    validate_reply_header(reply.header, request.header)
    expected = "capture_status" if reply.header.result == ycl.OK else None
    if reply.WhichOneof("payload") != expected:
        raise ProtocolError("INVALID_PAYLOAD")
    if expected is not None:
        kind = request.WhichOneof("payload")
        if kind not in _CAPTURE_FIELDS:
            raise ProtocolError("INVALID_PAYLOAD")
        validate_capture_status(reply.capture_status, getattr(request, kind).request_id, time.monotonic_ns())
    return reply


def validate_capture_activity(status):
    """Legacy absent activity is unknown; never evidence of confirmed idle."""
    if not status.HasField("capture_activity"):
        if status.HasField("capture_request_id"):
            raise ProtocolError("INVALID_CAPTURE_ACTIVITY")
        return None
    value = status.capture_activity
    if value not in (wire.CAPTURE_ACTIVITY_DISABLED, wire.CAPTURE_ACTIVITY_IDLE,
                     wire.CAPTURE_ACTIVITY_ACTIVE, wire.CAPTURE_ACTIVITY_UNSETTLED):
        raise ProtocolError("INVALID_CAPTURE_ACTIVITY")
    has_id = status.HasField("capture_request_id")
    if (value == wire.CAPTURE_ACTIVITY_ACTIVE and not has_id
            or value in (wire.CAPTURE_ACTIVITY_DISABLED, wire.CAPTURE_ACTIVITY_IDLE) and has_id):
        raise ProtocolError("INVALID_CAPTURE_ACTIVITY")
    # UNSETTLED may have no single known request after startup/recovery.
    # It always blocks conflicting commands regardless of ID presence.
    if status.HasField("capture_request_id") and not (uuid4_id(status.capture_request_id) or
                                                        sch_request_id(status.capture_request_id)):
        raise ProtocolError("INVALID_CAPTURE_ACTIVITY")
    return value
