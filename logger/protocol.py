"""Typed S01.C.1 logger messages over existing YCL; no command or role authority."""
from dataclasses import asdict
import re
import sqlite3
import time

import logger_event_v1_pb2 as wire
import ycl_transport_v1_pb2 as ycl

from libraries.ycl.protocol import (ProtocolError, parse_message, make_request_header,
                                   make_reply_header, validate_request_header, validate_reply_header)
from logger.store import (Event, StoreError, Conflict, Capacity, uuid_text, positive,
                          MAX_PAGE_RECORDS)

PAYLOADS = {"status": wire.StatusRequest, "append": wire.AppendRequest,
            "lookup": wire.LookupRequest, "page": wire.PageRequest}
ROUTES = {"read": frozenset(("status", "lookup", "page")),
          "normal": frozenset(("append",)), "critical": frozenset(("append",))}
ENUMS = {"namespace": wire.Namespace, "source": wire.Source, "severity": wire.Severity,
         "phase": wire.Phase, "role": wire.Role}
OPTIONAL = ("observed_utc_ns", "reason_code", "request_id", "operation_id", "condition_id")


def event_to_wire(event):
    fields = {k: v for k, v in asdict(event).items() if v is not None}
    for key, enum in ENUMS.items():
        fields[key] = enum.Value(fields[key])
    return wire.Event(**fields)


def event_from_wire(p):
    clean = wire.Event()
    clean.CopyFrom(p)
    clean.DiscardUnknownFields()
    if clean.SerializeToString(deterministic=True) != p.SerializeToString(deterministic=True):
        raise ValueError("unknown event fields")
    fields = {k: getattr(p, k) for k in ("event_id", "producer_instance", "boot_id",
                                        "observed_monotonic_ns", "code")}
    fields.update({k: enum.Name(getattr(p, k)) for k, enum in ENUMS.items()})
    fields.update({k: getattr(p, k) for k in OPTIONAL if p.HasField(k)})
    e = Event(**fields)
    e.body()
    return e


def _receipt(record):
    return wire.Receipt(**asdict(record))


def _record(record):
    return wire.Record(receipt=_receipt(record.receipt), event=event_to_wire(record.event))


def _assert_receipt(receipt, event):
    import hashlib
    uuid_text(receipt.event_id)
    positive(receipt.sequence)
    if (receipt.event_id != event.event_id or not re.fullmatch(r"[a-f0-9]{64}", receipt.sha256)
            or receipt.sha256 != hashlib.sha256(event.body()).hexdigest()):
        raise ValueError("receipt mismatch")


def _assert_record(record):
    if not record.HasField("receipt") or not record.HasField("event"):
        raise ValueError("record incomplete")
    e = event_from_wire(record.event)
    _assert_receipt(record.receipt, e)
    return e


def respond(data, generation, route, store, *, producer=None):
    # The caller binds producer to the OS-specific capability, not a request field.
    if store.namespace == "LIVE" and route != "read" and producer not in ("SCH", "SSM", "ROBOT_LOGIC"):
        raise ValueError("LIVE writer capability required")
    req = parse_message(wire.LoggerRequest, data)
    if not req.HasField("header"):
        raise ProtocolError("MISSING_HEADER")
    h = req.header
    result = validate_request_header(h, generation, time.monotonic_ns())
    kind = req.WhichOneof("payload")
    event = None
    if result == ycl.OK:
        try:
            if kind not in ROUTES[route] and not (producer and kind == "status"):
                raise ValueError("wrong endpoint")
            if kind != "status" and not h.HasField("expected_worker_generation"):
                raise ValueError("generation required")
            if kind == "append":
                if not req.append.HasField("event"):
                    raise ValueError("event required")
                event = event_from_wire(req.append.event)
                if (event.namespace != store.namespace
                        or (producer is not None and event.source != producer)
                        or event.producer_instance != h.source_instance_id
                        or event.critical != (route == "critical")):
                    raise ValueError("namespace, producer identity or priority mismatch")
            elif kind == "lookup":
                uuid_text(req.lookup.event_id)
            elif kind == "page":
                positive(req.page.limit, MAX_PAGE_RECORDS)
                if req.page.HasField("before_sequence"):
                    positive(req.page.before_sequence)
        except (ValueError, TypeError):
            result = ycl.INVALID_REQUEST
    reply = wire.LoggerReply(header=make_reply_header(h, generation, result))
    if result != ycl.OK:
        return reply.SerializeToString()
    if kind == "status":
        reply.status.CopyFrom(wire.Status(**store.status()))
    elif kind == "append":
        try:
            receipt, created = store.append(event)
            reply.append.CopyFrom(wire.AppendResult(state=wire.COMMITTED,
                                                    receipt=_receipt(receipt), created=created))
        except Conflict:
            reply.append.state = wire.CONFLICT
        except Capacity:
            reply.append.state = wire.CAPACITY
        except (sqlite3.Error, OSError, StoreError, ValueError):
            reply.append.state = wire.OUTCOME_UNKNOWN
    elif kind == "lookup":
        try:
            record = store.lookup(req.lookup.event_id)
            if record is None:
                reply.lookup.state = wire.NOT_FOUND
            else:
                reply.lookup.CopyFrom(wire.LookupResult(state=wire.FOUND, record=_record(record)))
        except (sqlite3.Error, OSError, StoreError, ValueError):
            reply.lookup.state = wire.UNAVAILABLE
    else:
        try:
            before = req.page.before_sequence if req.page.HasField("before_sequence") else None
            records, next_before = store.page(req.page.limit, before)
            reply.page.CopyFrom(wire.PageResult(available=True, records=[_record(r) for r in records]))
            if next_before is not None:
                reply.page.next_before_sequence = next_before
        except (sqlite3.Error, OSError, StoreError, ValueError):
            reply.page.CopyFrom(wire.PageResult(available=False))
    return reply.SerializeToString()


def make_request(instance, payload, generation, timeout_ms):
    req = wire.LoggerRequest(header=make_request_header(instance, timeout_ms,
                                                          expected_generation=generation))
    for kind, cls in PAYLOADS.items():
        if isinstance(payload, cls):
            if kind != "status" and generation is None:
                raise ValueError("observed generation required")
            getattr(req, kind).CopyFrom(payload)
            return req
    raise ValueError("unsupported payload")


def validate_reply(data, request):
    reply = parse_message(wire.LoggerReply, data)
    if not reply.HasField("header"):
        raise ProtocolError("MISSING_HEADER")
    validate_reply_header(reply.header, request.header)
    kind = request.WhichOneof("payload")
    expected = kind if reply.header.result == ycl.OK else None
    if reply.WhichOneof("payload") != expected:
        raise ProtocolError("INVALID_PAYLOAD")
    try:
        if expected == "append":
            a = reply.append
            if a.state not in (wire.COMMITTED, wire.CONFLICT, wire.CAPACITY, wire.OUTCOME_UNKNOWN):
                raise ValueError("invalid append state")
            if a.HasField("receipt") != (a.state == wire.COMMITTED) or (a.created and a.state != wire.COMMITTED):
                raise ValueError("invalid receipt presence")
            if a.state == wire.COMMITTED:
                _assert_receipt(a.receipt, event_from_wire(request.append.event))
        elif expected == "lookup":
            l = reply.lookup
            if (l.state not in (wire.FOUND, wire.NOT_FOUND, wire.UNAVAILABLE)
                    or l.HasField("record") != (l.state == wire.FOUND)):
                raise ValueError("invalid lookup state")
            if l.state == wire.FOUND and _assert_record(l.record).event_id != request.lookup.event_id:
                raise ValueError("lookup identity mismatch")
        elif expected == "page":
            p = reply.page
            maximum = positive(request.page.limit, MAX_PAGE_RECORDS)
            if len(p.records) > maximum or (not p.available and (p.records or p.HasField("next_before_sequence"))):
                raise ValueError("invalid page bound")
            previous = request.page.before_sequence if request.page.HasField("before_sequence") else None
            for record in p.records:
                _assert_record(record)
                if previous is not None and record.receipt.sequence >= previous:
                    raise ValueError("invalid page order")
                previous = record.receipt.sequence
            if p.HasField("next_before_sequence") and (len(p.records) != maximum or p.next_before_sequence != previous):
                raise ValueError("invalid page cursor")
        elif expected == "status":
            s = reply.status
            from logger.store import MAX_CLASS_ROWS, LIVE_NORMAL, LIVE_CRITICAL, PAGE_BYTES, _max_pages
            if (s.normal_limit, s.critical_limit) != (LIVE_NORMAL, LIVE_CRITICAL):
                positive(s.normal_limit, MAX_CLASS_ROWS)
                positive(s.critical_limit, MAX_CLASS_ROWS)
            if (s.normal_count > s.normal_limit or s.critical_count > s.critical_limit
                    or s.max_db_bytes != _max_pages(s.normal_limit, s.critical_limit) * PAGE_BYTES):
                raise ValueError("invalid status bounds")
    except (ValueError, TypeError) as exc:
        raise ProtocolError("INVALID_LOGGER_REPLY") from exc
    return reply
