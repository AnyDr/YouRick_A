"""Isolated local SDH snapshot consumer; not installed in the Web backend.

A snapshot's ages are as of publication (local CLOCK_MONOTONIC), not renewed
measurements. Full state is recovered by explicit read-only requests on gaps,
generation change or expiry. No write path, implicit command or hardware access.
"""
from pathlib import Path
import time
from uuid import uuid4

import sdh_state_v1_pb2 as wire
import ycl_transport_v1_pb2 as ycl_wire
from libraries.ycl.protocol import (
    ProtocolError, _valid_id, make_request_header, parse_message, validate_reply_header,
)
from libraries.ycl.transport import HWM, LocalDealer, LocalSubscriber

MAX_PUBLICATION_AGE_NS = 2_500_000_000  # provisional local 1 s announcement + margin


class SnapshotClient:
    def __init__(self, root, revision, ids, *, source=wire.LIVE, access=None):
        self.root = Path(root) / "read" if access is not None else Path(root)
        self.access = access
        self.revision = revision
        self.ids = frozenset(ids)
        self.source = source
        self.instance = str(uuid4())
        self._snapshot = None
        self._fence = None
        self._closed = False
        self.resyncs = 0
        # Subscribe before the first full request; queued publications remain fenced.
        self.subscriber = LocalSubscriber(self.root / "state.sock", access=access)

    def close(self):
        self._snapshot = None
        self.subscriber.close()
        self._closed = True

    def _check(self):
        if self._closed:
            raise ProtocolError("CLOSED")
        self.subscriber._check()  # same owner-thread contract as YCL

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def _validate(self, state):
        ids = [record.id for record in state.records]
        if (state.schema_version != 1 or state.registry_revision != self.revision
                or state.store_mode != self.source or not _valid_id(state.generation)
                or len(ids) != len(self.ids) or set(ids) != self.ids):
            raise ProtocolError("INVALID_SNAPSHOT")
        if (not state.publication_monotonic_ns or
                not 0 <= time.monotonic_ns() - state.publication_monotonic_ns < MAX_PUBLICATION_AGE_NS):
            raise ProtocolError("SNAPSHOT_EXPIRED")
        for record in state.records:
            if record.validity not in (wire.VALID, wire.STALE, wire.SIGNAL_LOST, wire.UNKNOWN,
                                       wire.INVALID, wire.UNAVAILABLE, wire.UNINITIALIZED):
                raise ProtocolError("INVALID_SNAPSHOT_RECORD")
            observed = record.HasField("producer_sequence")
            received = record.HasField("received_utc_ns")
            value = record.HasField("value")
            if value and record.value.WhichOneof("kind") in (None, "null_value"):
                raise ProtocolError("INVALID_SNAPSHOT_RECORD")
            if record.validity == wire.UNINITIALIZED:
                if (record.source or record.provenance or record.producer
                        or record.producer_generation or value or observed or received
                        or record.HasField("measurement_utc_ns") or record.HasField("age_ms")
                        or record.HasField("received_age_ms")):
                    raise ProtocolError("INVALID_SNAPSHOT_RECORD")
                continue
            if (record.source != self.source or not record.producer
                    or not _valid_id(record.producer_generation)
                    or observed and not record.producer_sequence
                    or record.provenance not in (wire.PROVENANCE_UNSPECIFIED, wire.MEASURED,
                                                 wire.CALCULATED, wire.REPORTED,
                                                 wire.CONFIRMED_APPLIED, wire.FIXTURE)):
                raise ProtocolError("INVALID_SNAPSHOT_RECORD")
            if (record.validity in (wire.VALID, wire.STALE) and not value
                    or record.validity in (wire.INVALID, wire.UNKNOWN, wire.UNAVAILABLE) and value
                    or not observed and record.validity != wire.SIGNAL_LOST):
                raise ProtocolError("INVALID_SNAPSHOT_RECORD")
            if self.source == wire.LIVE:
                if (record.provenance == wire.FIXTURE or value and not record.provenance
                        or received != observed or record.HasField("received_age_ms") != received
                        or record.HasField("age_ms") and not received):
                    raise ProtocolError("INVALID_SNAPSHOT_RECORD")
            elif (record.provenance != wire.FIXTURE or received
                  or record.HasField("measurement_utc_ns") or record.HasField("age_ms")
                  or record.HasField("received_age_ms")
                  or record.validity in (wire.STALE, wire.SIGNAL_LOST)):
                raise ProtocolError("INVALID_SNAPSHOT_RECORD")
        return state

    def _copy(self):
        # The consumer cannot mutate the client's accepted version fence.
        return wire.Snapshot.FromString(self._snapshot.SerializeToString())

    def _accept(self, state):
        fence = self._fence
        if fence is not None and state.generation == fence[0] and state.version < fence[1]:
            raise ProtocolError("SNAPSHOT_VERSION_REGRESSION")
        self._snapshot = state
        self._fence = (state.generation, state.version)

    def sync(self, timeout_ms=1000):
        self._check()
        self._snapshot = None  # failed resync must not expose stale state
        request = wire.Request()
        request.header.CopyFrom(make_request_header(self.instance, timeout_ms))
        request.snapshot.registry_revision = self.revision
        # A fresh DEALER for each explicit snapshot request. No uncertain retry.
        with LocalDealer(self.root / "snapshot.sock", access=self.access) as dealer:
            reply = parse_message(wire.Reply, dealer.exchange(request.SerializeToString(), timeout_ms))
        if not reply.HasField("header"):
            raise ProtocolError("MISSING_HEADER")
        validate_reply_header(reply.header, request.header)
        if (reply.header.result != ycl_wire.OK or not reply.HasField("snapshot")
                or reply.snapshot.generation != reply.header.worker_generation):
            raise ProtocolError("SNAPSHOT_REQUEST_FAILED")
        self._accept(self._validate(reply.snapshot))
        self.resyncs += 1
        return self._copy()

    def current(self):
        self._check()
        if self._snapshot is None:
            raise ProtocolError("SNAPSHOT_REQUIRED")
        try:
            self._validate(self._snapshot)
        except ProtocolError:
            self._snapshot = None
            raise
        return self._copy()

    def poll(self, timeout_ms=200):
        self._check()
        if self._snapshot is None:
            return self.sync()
        try:
            data = self.subscriber.receive(timeout_ms)
            if data is not None:
                # A bounded latest-state drain, not an unbounded queue walk.
                for _ in range(HWM - 1):
                    newer = self.subscriber.receive(0)
                    if newer is None:
                        break
                    data = newer
                update = self._validate(parse_message(wire.Snapshot, data))
                old = self._snapshot
                if update.generation != old.generation or update.version > old.version + 1:
                    self._snapshot = None
                elif (update.version >= old.version
                        and update.publication_monotonic_ns >= old.publication_monotonic_ns):
                    self._accept(update)
            if self._snapshot is not None:
                return self.current()
        except ProtocolError:
            self._snapshot = None
        except Exception:
            self._snapshot = None
            raise
        return self.sync()
