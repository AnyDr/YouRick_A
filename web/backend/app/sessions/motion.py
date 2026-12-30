"""One bound Control peer: independent credits, one latest AXES, priority RELEASE.
Clock issue is in the Pi monotonic domain. Neither receipt nor queue wait
extends a movement deadline. This adapter does not grant actuation authority.
"""
import logging
from dataclasses import dataclass, field
from math import isfinite
from time import monotonic_ns
from uuid import uuid4

from app.sessions.native_ownership import canonical

LOG = logging.getLogger(__name__)

TTL_NS = 100_000_000
PERIOD_NS = 40_000_000
MAX_MOTION_REQUESTS = 32
MAX_GESTURES = 4096  # bounded replay history for this WSS pair; reconnect on exhaustion
DENIED = frozenset({"MOTION_DENIED", "MOTION_CONTEXT_FENCE", "MOTION_TIME_FENCE",
                    "MOTION_NOT_CONFIGURED", "MOTION_BUSY", "MOTION_UNAVAILABLE",
                    "MOTION_UNCONFIRMED", "INVALID_MOTION_RELEASE", "INVALID_MOTION_SEQUENCE",
                    "INVALID_MOTION_AXES"})


@dataclass
class Gesture:
    request_id: str
    context: tuple
    issued: int
    until: int
    next_clock: int
    confirmed_until: int = 0  # SCH admission only, not physical execution
    credits: dict = field(default_factory=dict)
    sequence: int = 0
    last_issued: int = 0
    dispatched: bool = False
    admitted: bool = False
    # One last dispatch only; no per-sample history or log.
    last_dispatch: tuple | None = None
    last_reply_ns: int = 0


@dataclass(frozen=True)
class Sample:
    gesture: Gesture
    sequence: int
    issued: int
    deadline: int
    axes: tuple | None   # None is scoped RELEASE, never BEGIN
    received: int = 0


class MotionIngress:
    def __init__(self, *, clock=monotonic_ns):
        self.clock = clock
        self.seen = set()
        self.inflight = None
        self.next_dispatch = 0
        self.last_gesture = 0
        self.reset()

    def reset(self):
        # A concurrent ownership/source fence discards every unsent command.
        # The single in-flight RPC retains its immutable native deadline.
        self.context = None
        self.live_revision = None
        self.gesture = None
        self.pending = None
        self.release = None

    def reconcile(self, view, session, *, live=False):
        speed = getattr(view, "motion_speed", None)
        revision = (speed.revision if speed is not None and speed.revision > 0
            and speed.selected_percent in (25,50,75,100)
            and list(speed.options_percent) == [25,50,75,100]
            and speed.wheel_ceiling_rpm == 950 else None) if live else None
        context = ((view.generation, view.lease_id) if
            getattr(view, "logical_authority", False) and
            getattr(view, "subject_session_id", None) == canonical(session) and
            not getattr(view, "link_warning", True) and
            not getattr(view, "protection_active", True) and
            (not live or revision is not None) else None)
        if context != self.context or revision != self.live_revision:
            self.reset()
            self.context, self.live_revision = context, revision

    @staticmethod
    def receipt(request_id, sequence, code):
        return {"request_id": request_id, "sequence": sequence, "code": code}

    @staticmethod
    def clock_reply(request_id, code, anchor=None):
        return {"request_id": request_id, "code": code, "anchor": anchor}

    def _clock(self, g, now):
        g.credits = {k:v for k,v in g.credits.items() if now < v+TTL_NS}
        # 40 ms spacing and 100 ms lifetime bound outstanding credits to 3.
        assert len(g.credits) < 3
        token = uuid4().hex
        g.credits[token] = now
        g.next_clock = now+PERIOD_NS
        return self.clock_reply(g.request_id, "CLOCK", token)

    def open(self, payload):
        if set(payload) != {"generation", "lease_id", "request_id"}:
            raise ValueError("Invalid motion clock")
        context = canonical(payload["generation"]), canonical(payload["lease_id"])
        rid = canonical(payload["request_id"])
        if self.gesture and self.gesture.request_id == rid:
            return None  # duplicate never issues/renews a credit
        if rid in self.seen:
            return self.clock_reply(rid, "MOTION_CONTEXT_FENCE")
        if len(self.seen) >= MAX_GESTURES:
            raise ValueError("Motion gesture history exhausted")
        self.seen.add(rid)
        if context != self.context:
            return self.clock_reply(rid, "MOTION_CONTEXT_FENCE")
        if self.gesture:
            return self.clock_reply(rid, "MOTION_BUSY")
        now = self.clock()
        if now <= self.last_gesture:
            return self.clock_reply(rid, "MOTION_TIME_FENCE")
        self.last_gesture = now
        g = self.gesture = Gesture(rid, context, now, now+TTL_NS, now)
        return self._clock(g, now)

    def _incident(self, g, reason, now):
        if g.last_dispatch is None:
            return
        seq, issued, deadline, received, sent = g.last_dispatch
        pending = self.pending
        LOG.warning("MOTION_WEB_INPUT_END reason=%s gesture=%d sample=%d "
                    "issued_ns=%d deadline_ns=%d received_ns=%d dispatch_ns=%d "
                    "reply_ns=%d observed_ns=%d authorized_until_ns=%d input_until_ns=%d pending_sample=%d "
                    "pending_deadline_ns=%d pending_received_ns=%d",
                    reason, g.issued, seq, issued, deadline, received, sent,
                    g.last_reply_ns, now, g.confirmed_until, g.until, pending.sequence if pending else 0,
                    pending.deadline if pending else 0, pending.received if pending else 0)

    def _retire(self):
        self.gesture = None
        self.pending = None

    def input(self, payload):
        release = payload.get("kind") == "RELEASE"
        common = {"kind", "generation", "lease_id", "request_id", "sequence"}
        if (payload.get("kind") not in ("AXES", "RELEASE") or
                set(payload) != (common if release else common | {"anchor", "drive", "slide", "turn"})):
            raise ValueError("Invalid motion input")
        context = canonical(payload["generation"]), canonical(payload["lease_id"])
        rid = canonical(payload["request_id"])
        seq = payload["sequence"]
        if type(seq) is not int or not 0 < seq < 2**53:
            raise ValueError("Invalid motion sequence")
        if not release:
            token = payload["anchor"]
            axes = tuple(payload[k] for k in ("drive", "slide", "turn"))
            if (type(token) is not str or len(token) != 32 or
                    any(c not in "0123456789abcdef" for c in token) or
                    any(type(x) not in (int,float) or not -1 <= x <= 1 or not isfinite(x) for x in axes) or
                    axes == (0,0,0)):
                raise ValueError("Invalid motion axes")
        g = self.gesture
        if context != self.context or not g or rid != g.request_id:
            return self.receipt(rid, seq, "MOTION_CONTEXT_FENCE")
        if seq <= g.sequence:
            return None  # stale/duplicate sample or RELEASE cannot cancel newer input
        now = self.clock()
        if release:
            self._retire()  # retire first, independent of RPC or credit
            if g.dispatched:
                # The only gesture that has entered native submission. A new
                # gesture cannot dispatch until this dominating zero is taken.
                assert self.release is None
                self.release = Sample(g, seq, now, now+TTL_NS, None)
                return None
            return self.receipt(rid, seq, "RETIRED")  # no native admission attempted
        if now >= g.until:
            self._incident(g, "INPUT_EXPIRED", now)
            self._retire()
            return self.receipt(rid, seq, "MOTION_TIME_FENCE")
        issued = g.credits.pop(token, None)
        if issued is None or now >= issued+TTL_NS or issued < g.last_issued:
            return None  # replay/old credit cannot renew or replace the latest vector
        g.sequence, g.last_issued = seq, issued
        # Only a fresh validated, single-use operator sample renews Web input.
        # Its immutable credit deadline still governs native admission and motion.
        g.until = issued+TTL_NS
        self.pending = Sample(g, seq, issued, issued+TTL_NS, axes, now)
        return None

    def tick(self):
        g = self.gesture
        if not g:
            return None
        now = self.clock()
        if now >= g.until:
            self._incident(g, "INPUT_EXPIRED", now)
            self._retire()
            return ("control.motion.receipt", self.receipt(g.request_id, g.sequence,"MOTION_TIME_FENCE"))
        if now >= g.next_clock:
            return ("control.motion.clock", self._clock(g, now))

    def delay(self):
        """Time to next clock/expiry or dispatch; idle has no periodic wake."""
        g = self.gesture
        due = [min(g.until,g.next_clock)] if g else []
        if self.inflight is None:
            if self.release:
                return 0
            if self.pending:
                due.append(self.next_dispatch)
        return max(0,(min(due)-self.clock())/1e9) if due else None

    def take(self):
        if self.inflight is not None:
            return None
        now = self.clock()
        if self.release:
            self.inflight, self.release = self.release, None
        elif self.pending and now >= self.next_dispatch:
            item, self.pending = self.pending, None
            if now >= item.deadline or now >= item.gesture.until:
                return None
            item.gesture.dispatched = True
            item.gesture.last_dispatch = (item.sequence, item.issued, item.deadline,
                                          item.received, now)
            item.gesture.last_reply_ns = 0
            self.next_dispatch = now+PERIOD_NS
            self.inflight = item
        return self.inflight

    def complete(self, item, code):
        assert self.inflight is item
        self.inflight = None
        now = self.clock()
        g = item.gesture
        if code != "ADMITTED" and code not in DENIED:
            code = "MOTION_UNCONFIRMED"
        expired = now >= item.deadline
        if expired:
            code = "MOTION_UNCONFIRMED"
        if item.axes is None:
            if g.context == self.context:
                return self.receipt(g.request_id,item.sequence,code)
            return None
        if self.gesture is not g:
            return None  # late old receipt, including release while in flight
        g.last_reply_ns = now
        if code != "ADMITTED" or now >= g.until:
            self._incident(g, "REPLY_EXPIRED" if expired else
                           "INPUT_EXPIRED" if code == "ADMITTED" else code, now)
            self._retire()
            return self.receipt(g.request_id,item.sequence,
                code if code!="ADMITTED" else "MOTION_TIME_FENCE")
        g.confirmed_until = item.deadline
        if not g.admitted:
            g.admitted = True
            return self.receipt(g.request_id,item.sequence,"ADMITTED")
        return None
