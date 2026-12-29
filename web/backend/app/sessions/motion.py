"""One-shot continuous operator clock/input adapter, no authority or motion policy.
The Pi clock anchors are conservative issue bounds: a client must sample its
current held input *after* observing the anchor, not restamp a buffered event.
They are consumed once; receiving an input never extends its deadline.
"""
from dataclasses import dataclass
from math import isfinite
from time import monotonic_ns
from uuid import uuid4

from app.sessions.native_ownership import canonical

TTL_NS = 100_000_000
MAX_MOTION_REQUESTS = 32
DENIED = frozenset({"MOTION_DENIED", "MOTION_CONTEXT_FENCE", "MOTION_TIME_FENCE",
                    "MOTION_NOT_CONFIGURED", "MOTION_BUSY", "MOTION_UNAVAILABLE",
                    "MOTION_UNCONFIRMED", "INVALID_MOTION_BEGIN", "INVALID_MOTION_SEQUENCE"})


@dataclass(frozen=True)
class Anchor:
    token: str
    issued: int


class MotionIngress:
    """Per bound Control peer; one anchor/gesture, no FIFO, no retry."""
    def __init__(self, *, clock=monotonic_ns):
        self.clock = clock
        self.live_revision = None
        self.reset()

    def reset(self):
        self.context = None
        self.anchor = None
        self.gesture = 0
        self.sequence = 0
        self.until = 0

    def reconcile(self, view, session, *, live=False):
        if live:
            # Only a native non-telemetry binding with a selected profile
            # advertises a candidate. This is NOT a readiness or arm grant.
            speed = getattr(view, "motion_speed", None)
            revision = (speed.revision if speed is not None and speed.revision > 0
                and speed.selected_translation_mmps > 0
                and speed.selected_translation_mmps in speed.options_mmps
                and getattr(view, "logical_authority", False)
                and getattr(view, "subject_session_id", None) == canonical(session)
                and not getattr(view, "link_warning", True)
                and not getattr(view, "protection_active", True) else None)
            if revision != self.live_revision:
                self.reset()
                self.live_revision = revision
        if self.context is not None and (view is None or
            not getattr(view, "logical_authority", False) or
            (getattr(view, "subject_session_id", None), getattr(view, "generation", None),
             getattr(view, "lease_id", None)) != (canonical(session), *self.context)):
            self.reset()

    def _anchor(self):
        self.anchor = Anchor(uuid4().hex, self.clock())
        return self.anchor.token

    def open(self, payload):
        if set(payload) != {"generation", "lease_id", "request_id"}:
            raise ValueError("Invalid motion clock")
        context = canonical(payload["generation"]), canonical(payload["lease_id"])
        request_id = canonical(payload["request_id"])
        now = self.clock()
        if self.gesture and now < self.until:
            return {"request_id": request_id, "code": "MOTION_BUSY", "anchor": None}
        self.reset()
        self.context = context
        return {"request_id": request_id, "code": "CLOCK", "anchor": self._anchor()}

    async def input(self, payload, submit):
        begin = payload.get("kind") == "BEGIN"
        common = {"kind", "anchor", "generation", "lease_id"}
        if (payload.get("kind") not in ("BEGIN", "AXES") or
                set(payload) != (common if begin else common | {"sequence", "drive", "slide", "turn"}) or
                type(payload["anchor"]) is not str or len(payload["anchor"]) != 32):
            raise ValueError("Invalid motion input")
        context = canonical(payload["generation"]), canonical(payload["lease_id"])
        token = payload["anchor"]

        def deny(code):
            self.reset()
            return {"anchor": token, "code": code, "next_anchor": None}

        anchor = self.anchor
        self.anchor = None  # consume before any await, including denied requests
        if not anchor or anchor.token != token or context != self.context:
            return deny("MOTION_CONTEXT_FENCE")
        now = self.clock()
        deadline = anchor.issued + TTL_NS
        if not anchor.issued <= now < deadline or self.gesture and now >= self.until:
            return deny("MOTION_TIME_FENCE")
        if begin:
            if self.gesture:
                return deny("INVALID_MOTION_BEGIN")
            gesture, seq, axes = anchor.issued, 0, None
        else:
            seq = payload["sequence"]
            axes = tuple(payload[k] for k in ("drive", "slide", "turn"))
            if (not self.gesture or type(seq) is not int or
                    not self.sequence < seq < 2**53):
                return deny("INVALID_MOTION_SEQUENCE")
            if any(type(x) not in (int, float) or not -1 <= x <= 1 or not isfinite(x) for x in axes):
                raise ValueError("Invalid motion axes")
            gesture = self.gesture
        code = await submit(context, gesture, seq, anchor.issued, deadline, axes)
        # A concurrent ownership/source loss invalidates the slot even when
        # the in-flight response was admitted. Never publish a new anchor.
        if self.context != context or self.clock() >= deadline:
            return deny("MOTION_UNCONFIRMED")
        if code != "ADMITTED":
            return deny(code if code in DENIED else "MOTION_UNCONFIRMED")
        if axes == (0, 0, 0):
            self.reset()
            return {"anchor": token, "code": "ADMITTED", "next_anchor": None}
        self.gesture, self.sequence, self.until = gesture, seq, deadline
        return {"anchor": token, "code": "ADMITTED", "next_anchor": self._anchor()}
