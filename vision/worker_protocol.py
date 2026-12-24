"""Typed read-only Vision status over the existing local YCL transport."""

from dataclasses import dataclass
import time
from uuid import uuid4

import ycl_transport_v1_pb2 as ycl
import vision_worker_v1_pb2 as wire

from libraries.ycl.protocol import (ProtocolError, make_reply_header, make_request_header,
                                    parse_message, validate_reply_header, validate_request_header)
from libraries.ycl.transport import LocalDealer
from vision.provider import CameraBinding, CameraStatus


@dataclass(frozen=True)
class WorkerSnapshot:
    binding: CameraBinding
    state: str
    observed_ns: int
    storage_state: str
    camera: CameraStatus | None = None
    recovery_mode: str | None = None
    clean_shutdown: bool | None = None
    error_code: str | None = None


def _status(snapshot):
    status = wire.WorkerStatus(
        camera_id=snapshot.binding.camera_id, provider_id=snapshot.binding.provider_id,
        state=wire.WorkerState.Value(snapshot.state),
        storage_state=wire.StorageState.Value(snapshot.storage_state),
        observed_monotonic_ns=snapshot.observed_ns)
    if snapshot.camera is not None:
        camera = snapshot.camera
        status.camera_state = wire.CameraState.Value("CAMERA_" + camera.state.value)
        status.camera_observed_realtime_ns = camera.observed_ns
        if camera.owns_device is not None:
            status.owns_device = camera.owns_device
        status.capture_ready = camera.capture_ready
    for field in ("recovery_mode", "clean_shutdown", "error_code"):
        value = getattr(snapshot, field)
        if value is not None:
            setattr(status, field, value)
    return status


def respond_vision(data, generation, snapshot):
    request = parse_message(wire.VisionRequest, data)
    if not request.HasField("header"):
        raise ProtocolError("MISSING_HEADER")
    result = validate_request_header(request.header, generation, time.monotonic_ns())
    payload = request.WhichOneof("payload")
    if result == ycl.OK and payload not in ("health", "status"):
        result = ycl.INVALID_REQUEST
    reply = wire.VisionReply()
    reply.header.CopyFrom(make_reply_header(request.header, generation, result))
    if result == ycl.OK:
        if payload == "health":
            reply.health.SetInParent()
        else:
            reply.status.CopyFrom(_status(snapshot))
    return reply.SerializeToString()


def make_status_request(source_instance_id, timeout_ms, *, expected_generation=None):
    request = wire.VisionRequest()
    request.header.CopyFrom(make_request_header(source_instance_id, timeout_ms,
                                               expected_generation=expected_generation))
    request.status.SetInParent()
    return request


def validate_status_reply(data, request):
    reply = parse_message(wire.VisionReply, data)
    if not reply.HasField("header"):
        raise ProtocolError("MISSING_HEADER")
    validate_reply_header(reply.header, request.header)
    expected = "status" if reply.header.result == ycl.OK else None
    if reply.WhichOneof("payload") != expected:
        raise ProtocolError("INVALID_PAYLOAD")
    if expected is not None:
        s = reply.status
        if (s.state not in (wire.STARTING, wire.READY, wire.ERROR, wire.STOPPING, wire.STOPPED)
                or s.storage_state not in (wire.NOT_OPEN, wire.RECOVERING, wire.STORAGE_READY,
                                           wire.STORAGE_ERROR, wire.CLOSED)
                or s.camera_state not in (wire.CAMERA_UNSPECIFIED, wire.CAMERA_UNAVAILABLE,
                                          wire.CAMERA_INITIALIZING, wire.CAMERA_READY,
                                          wire.CAMERA_BUSY, wire.CAMERA_ERROR, wire.CAMERA_STOPPING)
                or not s.camera_id or not s.provider_id
                or not 0 < s.observed_monotonic_ns <= time.monotonic_ns()
                or (s.state == wire.READY and s.storage_state != wire.STORAGE_READY)
                or (s.state == wire.ERROR and not s.error_code)
                or (s.camera_state == wire.CAMERA_UNSPECIFIED and
                    any(s.HasField(field) for field in
                        ("owns_device", "capture_ready", "camera_observed_realtime_ns")))
                or (s.camera_state != wire.CAMERA_UNSPECIFIED and
                    (not s.HasField("capture_ready") or not s.camera_observed_realtime_ns))
                or (s.capture_ready and
                    (not s.owns_device or s.camera_state != wire.CAMERA_READY))):
            raise ProtocolError("INVALID_STATUS")
    return reply


class VisionClient:
    """One outstanding diagnostic exchange, no capture or automatic retry."""

    def __init__(self, path):
        self.transport = LocalDealer(path)
        self.source_instance_id = str(uuid4())

    def status(self, timeout_ms=1000, *, expected_generation=None):
        request = make_status_request(self.source_instance_id, timeout_ms,
                                      expected_generation=expected_generation)
        data = self.transport.exchange(request.SerializeToString(), timeout_ms)
        try:
            return validate_status_reply(data, request)
        except ProtocolError:
            self.transport.close()
            raise

    def close(self):
        self.transport.close()
