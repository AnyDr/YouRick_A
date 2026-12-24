"""Typed transport liveness exchange and reusable header validation.

Generate ycl_transport_v1_pb2 with the agreed protoc before importing.
No service/device commands or authentication are implemented here.
"""

import time
from uuid import UUID, uuid4

from google.protobuf.message import DecodeError
import ycl_transport_v1_pb2 as wire

from libraries.ycl.transport import MAX_MESSAGE_BYTES, MAX_TIMEOUT_MS, LocalDealer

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


def _parse(cls, data):
    if type(data) is not bytes or not 0 < len(data) <= MAX_MESSAGE_BYTES:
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


def make_health_request(source_instance_id, timeout_ms, *, expected_generation=None):
    if (not _valid_id(source_instance_id) or type(timeout_ms) is not int
            or not 1 <= timeout_ms <= MAX_TIMEOUT_MS
            or expected_generation is not None and not _valid_id(expected_generation)):
        raise ValueError("invalid health request")
    request = wire.Request()
    h = request.header
    h.protocol_version = VERSION
    h.correlation_id = str(uuid4())
    h.source_instance_id = source_instance_id
    h.deadline_monotonic_ns = time.monotonic_ns() + timeout_ms * 1000000
    if expected_generation is not None:
        h.expected_worker_generation = expected_generation
    request.health.SetInParent()
    return request


def respond_health(data, generation):
    request = _parse(wire.Request, data)
    if not request.HasField("header"):
        raise ProtocolError("MISSING_HEADER")
    h = request.header
    result = validate_request_header(h, generation, time.monotonic_ns())
    if result == wire.OK and request.WhichOneof("payload") != "health":
        result = wire.INVALID_REQUEST
    reply = wire.Reply()
    reply.header.protocol_version = VERSION
    reply.header.correlation_id = h.correlation_id
    reply.header.source_instance_id = h.source_instance_id
    reply.header.worker_generation = generation
    reply.header.result = result
    if result == wire.OK:
        reply.health.SetInParent()
    return reply.SerializeToString()


def validate_health_reply(data, request):
    reply = _parse(wire.Reply, data)
    if not reply.HasField("header"):
        raise ProtocolError("MISSING_HEADER")
    h, sent = reply.header, request.header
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
        if reply.WhichOneof("payload") != "health":
            raise ProtocolError("INVALID_PAYLOAD")
        if (sent.HasField("expected_worker_generation")
                and h.worker_generation != sent.expected_worker_generation):
            raise ProtocolError("STALE_GENERATION")
    elif reply.WhichOneof("payload") is not None:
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
