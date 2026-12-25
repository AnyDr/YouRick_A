"""Typed transport liveness exchange and reusable header validation.

Generate ycl_transport_v1_pb2 with the agreed protoc before importing.
No service/device commands or authentication are implemented here.
"""

import time
from uuid import UUID, uuid4

from google.protobuf.message import DecodeError
import ycl_transport_v1_pb2 as wire

from libraries.ycl.transport import MAX_MESSAGE_BYTES, MAX_ENDPOINT_MESSAGE_BYTES, MAX_TIMEOUT_MS, LocalDealer

VERSION = 1


class ProtocolError(RuntimeError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def _valid_id(value):
    try:
        parsed = UUID(value)
        return parsed.version == 4 and str(parsed) == value
    except (ValueError, TypeError, AttributeError):
        return False


def parse_message(cls, data, *, max_message_bytes=MAX_MESSAGE_BYTES):
    if (type(max_message_bytes) is not int or not 1 <= max_message_bytes <= MAX_ENDPOINT_MESSAGE_BYTES
            or type(data) is not bytes or not 0 < len(data) <= max_message_bytes):
        raise ProtocolError("INVALID_SIZE")
    try:
        return cls.FromString(data)
    except DecodeError as exc:
        raise ProtocolError("MALFORMED") from exc


def _request_identity(header):
    return _valid_id(header.correlation_id) and _valid_id(header.source_instance_id)


def validate_request_header(header, generation, now_ns):
    """ResultCode for a correlatable request, before any application action."""
    if not _request_identity(header):
        raise ProtocolError("INVALID_IDENTITY")
    if not _valid_id(generation):
        raise ValueError("invalid local worker generation")
    if header.protocol_version != VERSION:
        return wire.UNSUPPORTED_VERSION
    if header.deadline_monotonic_ns <= now_ns:
        return wire.DEADLINE_EXPIRED
    if header.deadline_monotonic_ns > now_ns + MAX_TIMEOUT_MS * 1000000:
        return wire.INVALID_REQUEST
    if header.HasField("expected_worker_generation"):
        if not _valid_id(header.expected_worker_generation):
            return wire.INVALID_REQUEST
        if header.expected_worker_generation != generation:
            return wire.STALE_GENERATION
    return wire.OK


def make_request_header(source_instance_id, timeout_ms, *, expected_generation=None):
    if (not _valid_id(source_instance_id) or type(timeout_ms) is not int
            or not 1 <= timeout_ms <= MAX_TIMEOUT_MS
            or expected_generation is not None and not _valid_id(expected_generation)):
        raise ValueError("invalid request header")
    h = wire.RequestHeader()
    h.protocol_version = VERSION
    h.correlation_id = str(uuid4())
    h.source_instance_id = source_instance_id
    h.deadline_monotonic_ns = time.monotonic_ns() + timeout_ms * 1000000
    if expected_generation is not None:
        h.expected_worker_generation = expected_generation
    return h


def make_health_request(source_instance_id, timeout_ms, *, expected_generation=None):
    request = wire.Request()
    request.header.CopyFrom(make_request_header(source_instance_id, timeout_ms,
                                               expected_generation=expected_generation))
    request.health.SetInParent()
    return request


def make_reply_header(request_header, generation, result):
    return wire.ReplyHeader(protocol_version=VERSION,
                            correlation_id=request_header.correlation_id,
                            source_instance_id=request_header.source_instance_id,
                            worker_generation=generation, result=result)


def respond_health(data, generation):
    request = parse_message(wire.Request, data)
    if not request.HasField("header"):
        raise ProtocolError("MISSING_HEADER")
    h = request.header
    result = validate_request_header(h, generation, time.monotonic_ns())
    if result == wire.OK and request.WhichOneof("payload") != "health":
        result = wire.INVALID_REQUEST
    reply = wire.Reply()
    reply.header.CopyFrom(make_reply_header(h, generation, result))
    if result == wire.OK:
        reply.health.SetInParent()
    return reply.SerializeToString()


def validate_reply_header(h, sent):
    if h.protocol_version != VERSION:
        raise ProtocolError("UNSUPPORTED_VERSION")
    if (h.correlation_id != sent.correlation_id
            or h.source_instance_id != sent.source_instance_id
            or not _valid_id(h.worker_generation)):
        raise ProtocolError("CORRELATION_MISMATCH")
    if time.monotonic_ns() >= sent.deadline_monotonic_ns:
        raise ProtocolError("DEADLINE_EXPIRED")
    if h.result not in (wire.OK, wire.UNSUPPORTED_VERSION, wire.INVALID_REQUEST,
                        wire.DEADLINE_EXPIRED, wire.STALE_GENERATION):
        raise ProtocolError("UNKNOWN_RESULT")
    if h.result == wire.OK:
        if (sent.HasField("expected_worker_generation")
                and h.worker_generation != sent.expected_worker_generation):
            raise ProtocolError("STALE_GENERATION")


def validate_health_reply(data, request):
    reply = parse_message(wire.Reply, data)
    if not reply.HasField("header"):
        raise ProtocolError("MISSING_HEADER")
    validate_reply_header(reply.header, request.header)
    expected = "health" if reply.header.result == wire.OK else None
    if reply.WhichOneof("payload") != expected:
        raise ProtocolError("INVALID_PAYLOAD")
    return reply


class HealthClient:
    """Explicit test/liveness client, no auto replay or command semantics."""

    def __init__(self, path):
        self.transport = LocalDealer(path)
        self.source_instance_id = str(uuid4())

    def probe(self, timeout_ms=1000, *, expected_generation=None):
        request = make_health_request(self.source_instance_id, timeout_ms,
                                      expected_generation=expected_generation)
        data = self.transport.exchange(request.SerializeToString(), timeout_ms)
        try:
            return validate_health_reply(data, request)
        except ProtocolError:
            self.transport.close()
            raise

    def close(self):
        self.transport.close()
