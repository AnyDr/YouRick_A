"""Private, read-only latest JPEG exchange; no device/authority operations."""

import time
from uuid import uuid4

import ycl_transport_v1_pb2 as ycl
import vision_worker_v1_pb2 as wire

from libraries.ycl.protocol import (ProtocolError, make_reply_header, make_request_header,
                                    parse_message, validate_reply_header, validate_request_header)
from libraries.ycl.transport import LocalDealer
from vision.capture_authority import uuid4_id
from vision.provider import PREVIEW_MAX_BYTES, PREVIEW_SIZE, PreviewState

PREVIEW_WIRE_BYTES = PREVIEW_MAX_BYTES + 4096
PREVIEW_HWM = 1
PREVIEW_MAX_AGE_NS = 500_000_000  # host publication freshness, not exposure/network latency
_METADATA = ("generation", "sequence", "acquired_monotonic_ns", "published_monotonic_ns",
             "sensor_timestamp_ns", "width", "height")


def _cursor(request):
    if request.HasField("known_generation") != request.HasField("known_sequence"):
        raise ProtocolError("INVALID_CURSOR")
    if request.HasField("known_generation"):
        if not uuid4_id(request.known_generation) or not request.known_sequence:
            raise ProtocolError("INVALID_CURSOR")
        return request.known_generation, request.known_sequence
    return None


def make_preview_request(source, generation, camera_id, timeout_ms=1000, *, known=None, discover=False):
    if not camera_id or (discover and (generation is not None or known is not None)) or (not discover and not uuid4_id(generation)):
        raise ValueError("exact worker generation and camera ID required")
    request = wire.PreviewRequest(camera_id=camera_id, discover=discover)
    request.header.CopyFrom(make_request_header(source, timeout_ms, expected_generation=generation))
    if known is not None:
        request.known_generation, request.known_sequence = known
    _cursor(request)
    return request


def _metadata_valid(generation, sequence, acquired, published, width, height, sensor, now):
    return (uuid4_id(generation) and type(sequence) is int and sequence > 0
            and 0 < acquired <= published <= now and (width, height) == PREVIEW_SIZE
            and (sensor is None or sensor > 0))


def _jpeg_valid(jpeg):
    return (0 < len(jpeg) <= PREVIEW_MAX_BYTES
            and jpeg.startswith(b"\xff\xd8") and jpeg.endswith(b"\xff\xd9"))


def _observation(snapshot, known, now):
    if snapshot.state == PreviewState.ERROR:
        return wire.PreviewObservation(availability=wire.PREVIEW_ERROR,
                                       error_code=snapshot.error_code or "PREVIEW_FAILED")
    if snapshot.state in (PreviewState.PAUSED, PreviewState.STOPPING):
        return wire.PreviewObservation(availability=wire.PREVIEW_PAUSED)
    if snapshot.state == PreviewState.STOPPED:
        return wire.PreviewObservation(availability=wire.PREVIEW_STOPPED)
    frame = snapshot.frame
    if snapshot.state != PreviewState.STREAMING or frame is None:
        return wire.PreviewObservation(availability=wire.PREVIEW_WAITING)
    if (frame.generation != snapshot.generation or frame.sequence != snapshot.frames_published
            or not _metadata_valid(frame.generation, frame.sequence, frame.acquired_monotonic_ns,
                                   frame.published_monotonic_ns, *frame.resolution,
                                   frame.sensor_timestamp_ns, now) or not _jpeg_valid(frame.jpeg)):
        return wire.PreviewObservation(availability=wire.PREVIEW_ERROR, error_code="INVALID_PREVIEW_FRAME")
    if now - frame.published_monotonic_ns > PREVIEW_MAX_AGE_NS:
        return wire.PreviewObservation(availability=wire.PREVIEW_STALE)
    if known is not None and known[0] == frame.generation and known[1] > frame.sequence:
        raise ProtocolError("INVALID_CURSOR")
    unchanged = known == (frame.generation, frame.sequence)
    result = wire.PreviewObservation(availability=wire.PREVIEW_UNCHANGED if unchanged else wire.PREVIEW_FRAME,
                                     generation=frame.generation, sequence=frame.sequence,
                                     acquired_monotonic_ns=frame.acquired_monotonic_ns,
                                     published_monotonic_ns=frame.published_monotonic_ns,
                                     width=frame.resolution[0], height=frame.resolution[1])
    if frame.sensor_timestamp_ns is not None:
        result.sensor_timestamp_ns = frame.sensor_timestamp_ns
    if not unchanged:
        result.jpeg = frame.jpeg
    return result


def respond_preview(data, generation, camera_id, read_snapshot):
    # Requests retain the existing small control parse bound.
    request = parse_message(wire.PreviewRequest, data)
    if not request.HasField("header"):
        raise ProtocolError("MISSING_HEADER")
    result = validate_request_header(request.header, generation, time.monotonic_ns())
    observation = None
    if result == ycl.OK:
        try:
            if request.camera_id != camera_id:
                raise ProtocolError("INVALID_PREVIEW_TARGET")
            known = _cursor(request)
            if request.discover:
                if known is not None or request.header.HasField("expected_worker_generation"):
                    raise ProtocolError("INVALID_DISCOVERY")
            else:
                if not request.header.HasField("expected_worker_generation"):
                    raise ProtocolError("INVALID_PREVIEW_TARGET")
                observation = _observation(read_snapshot(), known, time.monotonic_ns())
        except ProtocolError:
            result = ycl.INVALID_REQUEST
    reply = wire.PreviewReply()
    reply.header.CopyFrom(make_reply_header(request.header, generation, result))
    if result == ycl.OK and observation is not None:
        reply.observation.CopyFrom(observation)
    return reply.SerializeToString()


def validate_preview_reply(data, request):
    reply = parse_message(wire.PreviewReply, data, max_message_bytes=PREVIEW_WIRE_BYTES)
    if not reply.HasField("header"):
        raise ProtocolError("MISSING_HEADER")
    validate_reply_header(reply.header, request.header)
    if reply.HasField("observation") != (reply.header.result == ycl.OK and not request.discover):
        raise ProtocolError("INVALID_PAYLOAD")
    if reply.header.result != ycl.OK or request.discover:
        return reply
    o = reply.observation
    if o.availability in (wire.PREVIEW_FRAME, wire.PREVIEW_UNCHANGED):
        now = time.monotonic_ns()
        sensor = o.sensor_timestamp_ns if o.HasField("sensor_timestamp_ns") else None
        if (not all(o.HasField(k) for k in _METADATA if k != "sensor_timestamp_ns")
                or not _metadata_valid(o.generation, o.sequence, o.acquired_monotonic_ns,
                                       o.published_monotonic_ns, o.width, o.height, sensor, now)
                or o.HasField("error_code")):
            raise ProtocolError("INVALID_PREVIEW_METADATA")
        if now - o.published_monotonic_ns > PREVIEW_MAX_AGE_NS:
            raise ProtocolError("STALE_PREVIEW_FRAME")
        known = _cursor(request)
        if o.availability == wire.PREVIEW_UNCHANGED:
            if o.jpeg or known != (o.generation, o.sequence):
                raise ProtocolError("INVALID_PREVIEW_CURSOR")
        elif not _jpeg_valid(o.jpeg) or (known is not None and known[0] == o.generation
                                         and known[1] >= o.sequence):
            raise ProtocolError("INVALID_PREVIEW_FRAME")
    elif (o.availability not in (wire.PREVIEW_STOPPED, wire.PREVIEW_WAITING, wire.PREVIEW_PAUSED,
                                 wire.PREVIEW_STALE, wire.PREVIEW_ERROR)
          or any(o.HasField(k) for k in _METADATA) or o.jpeg
          or o.HasField("error_code") != (o.availability == wire.PREVIEW_ERROR)
          or o.HasField("error_code") and not 0 < len(o.error_code) <= 128):
        raise ProtocolError("INVALID_PREVIEW_OBSERVATION")
    return reply


class PreviewClient:
    """One outstanding request, explicit generation fence and no automatic retry."""

    def __init__(self, path, *, access=None):
        self.transport = LocalDealer(path, max_message_bytes=PREVIEW_WIRE_BYTES, hwm=PREVIEW_HWM, access=access)
        self.source = str(uuid4())

    def discover(self, *, camera_id="CAM01", timeout_ms=1000):
        request = make_preview_request(self.source, None, camera_id, timeout_ms, discover=True)
        return validate_preview_reply(self.transport.exchange(request.SerializeToString(), timeout_ms), request)

    def latest(self, *, expected_generation, camera_id="CAM01", known=None, timeout_ms=1000):
        request = make_preview_request(self.source, expected_generation, camera_id, timeout_ms, known=known)
        data = self.transport.exchange(request.SerializeToString(), timeout_ms)
        try:
            return validate_preview_reply(data, request)
        except ProtocolError:
            self.transport.close()
            raise

    def close(self):
        self.transport.close()
