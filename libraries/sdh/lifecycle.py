"""Narrow supervisor-side SDH lifecycle client; not a Producer or Web API.

A lost ACK requires explicit status reconciliation. This client never retries,
launches, kills, detects a process exit, or accepts an untrusted source of that
fact. The trusted external supervisor performs those steps.
"""
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import sdh_state_v1_pb2 as wire
import ycl_transport_v1_pb2 as transport_wire
from libraries.ycl.protocol import ProtocolError, _valid_id, make_request_header, parse_message, validate_reply_header
from libraries.ycl.transport import LocalDealer, SharedAccess


@dataclass(frozen=True)
class LifecycleState:
    sdh_generation: str
    principal: str
    epochs: tuple[tuple[str, str], ...]
    active: bool


class LifecycleClient:
    def __init__(self, root, revision, access):
        if not isinstance(access, SharedAccess):
            raise ValueError("explicit supervisor access required")
        self.path = Path(root) / "admin/lifecycle.sock"
        self.revision = revision
        self.access = access
        self.instance = str(uuid4())

    def _exchange(self, principal, action, previous=None):
        request = wire.Request()
        request.header.CopyFrom(make_request_header(self.instance, 1000,
            expected_generation=None if previous is None else previous.sdh_generation))
        request.lifecycle.registry_revision = self.revision
        request.lifecycle.principal = principal
        request.lifecycle.action = action
        if previous is not None:
            if previous.principal != principal:
                raise ValueError("lifecycle principal mismatch")
            for producer, generation in previous.epochs:
                request.lifecycle.expected.add(producer=producer, generation=generation)
        with LocalDealer(self.path, access=self.access) as dealer:
            reply = parse_message(wire.Reply, dealer.exchange(request.SerializeToString(), 1000))
        if not reply.HasField("header"):
            raise ProtocolError("MISSING_HEADER")
        validate_reply_header(reply.header, request.header)
        if reply.header.result != transport_wire.OK:
            raise ProtocolError("LIFECYCLE_REJECTED:" + (reply.error_code or transport_wire.ResultCode.Name(reply.header.result)))
        if (not reply.HasField("lifecycle") or reply.error_code or reply.lifecycle.principal != principal
                or not 1 <= len(reply.lifecycle.groups) <= 40):
            raise ProtocolError("INVALID_LIFECYCLE_STATUS")
        groups = reply.lifecycle.groups
        epochs = tuple((group.epoch.producer, group.epoch.generation) for group in groups)
        if (any(not producer or not _valid_id(gen) for producer, gen in epochs)
                or len({producer for producer, _ in epochs}) != len(epochs)
                or len({gen for _, gen in epochs}) != len(epochs)
                or len({group.active for group in groups}) != 1):
            raise ProtocolError("INVALID_LIFECYCLE_STATUS")
        active = groups[0].active
        if previous is not None:
            prior = dict(previous.epochs)
            if (set(prior) != {producer for producer, _ in epochs}
                    or (action == wire.LIFECYCLE_ACTIVATE and
                        (not active or set(prior.values()) & {gen for _, gen in epochs}))
                    or (action == wire.LIFECYCLE_LOST and (active or dict(epochs) != prior))):
                raise ProtocolError("INVALID_LIFECYCLE_TRANSITION")
        return LifecycleState(reply.header.worker_generation, principal, epochs, active)

    def status(self, principal):
        return self._exchange(principal, wire.LIFECYCLE_STATUS)

    def activate(self, previous):
        if previous.active:
            raise ValueError("supervisor must retire prior process first")
        return self._exchange(previous.principal, wire.LIFECYCLE_ACTIVATE, previous)

    def lost(self, previous):
        # Caller must have confirmed termination (or established connection loss).
        return self._exchange(previous.principal, wire.LIFECYCLE_LOST, previous)
