"""Storage-specific YCL messages. Neither correlation nor scope grants authority."""
import sqlite3
import time

import storage_service_v1_pb2 as wire
import ycl_transport_v1_pb2 as ycl

from libraries.ycl.protocol import (ProtocolError, parse_message, make_request_header,
                                   make_reply_header, validate_request_header, validate_reply_header)
from storage.catalogue import CatalogueError, Conflict, WriterBusy, InsufficientSpace, _identifier, _uuid
from storage.publication import IntegrityError
from storage.reader import MediaReadError
from storage.service import SpoolRef

READ = {"status": wire.StatusRequest, "lookup": wire.LookupRequest}
WRITE = {"admit": wire.AdmitRequest, "commit": wire.CommitRequest,
         "cancel_unused": wire.CancelUnusedRequest}
FIELDS = READ | WRITE


def _ref(p):
    return SpoolRef(p.media_id, p.size, p.sha256, p.extension)


def decode(data, generation, allowed):
    request = parse_message(wire.StorageRequest, data)
    if not request.HasField("header"):
        raise ProtocolError("MISSING_HEADER")
    h = request.header
    result = validate_request_header(h, generation, time.monotonic_ns())
    kind = request.WhichOneof("payload")
    if result == ycl.OK:
        try:
            if kind not in allowed:
                raise ValueError("wrong endpoint")
            if kind != "status":
                if not h.HasField("expected_worker_generation"):
                    raise ValueError("generation required")
                p = getattr(request, kind)
                _identifier(p.request_id)
                _identifier(p.authority_scope)
                if kind in ("commit", "cancel_unused"):
                    _uuid(p.operation_id)
                if kind == "commit":
                    _uuid(p.frame_id)
                    _ref(p.original)
                    _ref(p.metadata)
                if kind == "cancel_unused":
                    _uuid(p.executor_generation)
                    if not p.confirmed_unstarted or not p.reason.strip() or len(p.reason) > 256:
                        raise ValueError("positive proof required")
        except (ValueError, TypeError):
            result = ycl.INVALID_REQUEST
    reply = wire.StorageReply(header=make_reply_header(h, generation, result))
    return request, reply


def respond(data, generation, *, reader=None, status=None, owner=None):
    reading = owner is None
    request, reply = decode(data, generation, READ if reading else WRITE)
    if reply.header.result != ycl.OK:
        return reply.SerializeToString()
    kind = request.WhichOneof("payload")
    p = getattr(request, kind)
    if kind == "status":
        reply.status.CopyFrom(status())
        return reply.SerializeToString()
    try:
        if kind == "lookup":
            result = reader.lookup_operation(p.request_id, p.authority_scope)
        elif kind == "admit":
            result = owner.admit(p.request_id, p.authority_scope, p.camera_id, p.preset_id, p.preset_revision)
        elif kind == "commit":
            result = owner.commit(p.request_id, p.authority_scope, p.operation_id, p.frame_id,
                                  _ref(p.original), _ref(p.metadata))
        else:
            result = owner.cancel_unused(p.request_id, p.authority_scope, p.operation_id,
                                         p.executor_generation, p.reason)
    except (WriterBusy, InsufficientSpace):
        result = {"state": "BUSY"}
    except Conflict:
        result = {"state": "CONFLICT"}
    except MediaReadError as exc:
        result = {"state": "CONFLICT" if exc.code == "SCOPE_MISMATCH" else
                  ("UNAVAILABLE" if reading else "OUTCOME_UNKNOWN")}
    except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
        # Do not infer the operation was never admitted/executed.
        result = {"state": "UNAVAILABLE" if reading else "OUTCOME_UNKNOWN"}
    except (OSError, sqlite3.Error, CatalogueError, IntegrityError):
        result = {"state": "UNAVAILABLE" if reading else "OUTCOME_UNKNOWN"}
    reply.operation.CopyFrom(wire.Operation(request_id=p.request_id, state=wire.OperationState.Value(result["state"]),
                                           created=result.get("created", False)))
    if "operation_id" in result:
        reply.operation.operation_id = result["operation_id"]
    if "receipt" in result:
        reply.operation.receipt.CopyFrom(wire.Receipt(**result["receipt"]))
    return reply.SerializeToString()


def make_request(instance, payload, generation, timeout_ms):
    request = wire.StorageRequest(header=make_request_header(instance, timeout_ms,
                                                            expected_generation=generation))
    for kind, cls in FIELDS.items():
        if isinstance(payload, cls):
            if kind != "status" and generation is None:
                raise ValueError("observed generation required")
            getattr(request, kind).CopyFrom(payload)
            return request
    raise ValueError("unsupported payload")


def validate_reply(data, request):
    reply = parse_message(wire.StorageReply, data)
    if not reply.HasField("header"):
        raise ProtocolError("MISSING_HEADER")
    validate_reply_header(reply.header, request.header)
    kind = request.WhichOneof("payload")
    expected = ("status" if kind == "status" else "operation") if reply.header.result == ycl.OK else None
    if reply.WhichOneof("payload") != expected:
        raise ProtocolError("INVALID_PAYLOAD")
    if expected == "operation":
        op = reply.operation
        try:
            if op.request_id != getattr(request, kind).request_id:
                raise ValueError("request identity")
            known = (wire.RESERVED, wire.UNSETTLED, wire.COMMITTED, wire.CANCELLED, wire.ABANDONED)
            errors = (wire.NOT_FOUND, wire.BUSY, wire.CONFLICT, wire.UNAVAILABLE, wire.OUTCOME_UNKNOWN)
            if op.state not in known + errors or op.HasField("operation_id") != (op.state in known):
                raise ValueError("operation state")
            if op.state in known:
                _uuid(op.operation_id)
            if op.created and (kind != "admit" or op.state != wire.RESERVED):
                raise ValueError("creation state")
            if op.HasField("receipt") != (op.state == wire.COMMITTED):
                raise ValueError("receipt state")
            if op.HasField("receipt"):
                r = op.receipt
                ids = (r.operation_id, r.frame_id, r.original_media_id, r.metadata_media_id)
                if (r.operation_id != op.operation_id or len(set(ids)) != 4
                        or set(r.members) != {r.original_media_id, r.metadata_media_id} or not r.committed_ns):
                    raise ValueError("receipt integrity")
                for identity in ids:
                    _uuid(identity)
                for member, revision in r.members.items():
                    _uuid(member)
                    if not revision:
                        raise ValueError("receipt revision")
        except (ValueError, TypeError) as exc:
            raise ProtocolError("INVALID_OPERATION") from exc
    if expected == "status":
        s = reply.status
        if (s.phase not in (wire.STARTING, wire.RECOVERING, wire.READY, wire.WRITING, wire.STOPPING, wire.FAILED)
                or not 0 < s.phase_since_monotonic_ns <= s.progress_monotonic_ns <= time.monotonic_ns()
                or s.HasField("capacity") != s.HasField("unsettled_count")
                or (s.writer_ready and (s.phase != wire.READY or not s.HasField("capacity")))):
            raise ProtocolError("INVALID_STATUS")
    return reply
