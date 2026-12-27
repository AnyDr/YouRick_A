"""Per-capture one-shot checkpoint fence, not a session/lease authority.

The producer must evaluate the real command authority at each challenge.
Same-UID local IPC is a trusted cooperative boundary, not authentication.
No callback, native camera, storage, timer thread or command dispatch here.
"""

from dataclasses import dataclass
from enum import StrEnum
import re
from threading import Lock
import time
from uuid import UUID, uuid4

CHALLENGE_TIMEOUT_NS = 1_000_000_000
PERMIT_MAX_NS = 250_000_000


def uuid4_id(value):
    try:
        if type(value) is not str:
            return False
        parsed = UUID(value)
        return parsed.version == 4 and str(parsed) == value
    except (ValueError, TypeError, AttributeError):
        return False


def identifier(value):
    return type(value) is str and re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", value) is not None


def sch_request_id(value):
    """Same canonical business identity as SCH, never a transport UUID."""
    if not identifier(value):
        return False
    parts = value.split(":")
    if len(parts) != 3:
        return False
    generation, deadline, nonce = parts
    return (uuid4_id(generation) and uuid4_id(nonce)
            and re.fullmatch(r"[1-9][0-9]{0,19}", deadline) is not None
            and int(deadline) <= 2**64-1)


def capture_scope(request_id):
    if not sch_request_id(request_id):
        raise ValueError("invalid SCH capture identity")
    return "LIVE:" + request_id.split(":")[0]


class Checkpoint(StrEnum):
    ADMISSION = "ADMISSION"
    BEFORE_EXPOSURE = "BEFORE_EXPOSURE"


@dataclass(frozen=True)
class CaptureIdentity:
    request_id: str
    authority_scope: str
    source_instance_id: str
    worker_generation: str
    namespace: str = "TEST"

    def __post_init__(self):
        if (not all(uuid4_id(x) for x in (self.source_instance_id, self.worker_generation))
                or not identifier(self.authority_scope)
                or self.namespace not in ("TEST", "LIVE")
                or (self.namespace == "TEST" and not uuid4_id(self.request_id))
                or (self.namespace == "LIVE" and (not sch_request_id(self.request_id)
                    or self.authority_scope != capture_scope(self.request_id)
                    or self.source_instance_id != self.request_id.split(":")[0]))):
            raise ValueError("invalid capture identity")


@dataclass(frozen=True)
class Challenge:
    identity: CaptureIdentity
    challenge_id: str
    checkpoint: Checkpoint
    deadline_ns: int


class CaptureAuthorityFence:
    """One operation, two ordered one-shot decisions, no authority renewal.

    Thread-safe methods do not wait or call device APIs. The owner thread
    will wait boundedly in D.3.2; None means still waiting, False means
    denied/expired/retired, True means a fresh permit was consumed once.
    """

    def __init__(self, identity, *, clock=time.monotonic_ns):
        if not isinstance(identity, CaptureIdentity):
            raise TypeError("capture identity required")
        self.identity = identity
        self._clock = clock
        self._lock = Lock()
        self._challenge = None
        self._decision = None
        self._next = Checkpoint.ADMISSION
        self._closed = False

    def issue(self, checkpoint):
        with self._lock:
            if (self._closed or self._challenge is not None
                    or not isinstance(checkpoint, Checkpoint) or checkpoint is not self._next):
                raise ValueError("unexpected capture authority checkpoint")
            self._challenge = Challenge(self.identity, str(uuid4()), checkpoint,
                                        self._clock() + CHALLENGE_TIMEOUT_NS)
            return self._challenge

    def pending(self):
        with self._lock:
            if self._challenge is None or self._closed or self._clock() >= self._challenge.deadline_ns:
                return None
            return self._challenge

    def decide(self, identity, challenge_id, checkpoint, *, allow, permit_deadline_ns, request_deadline_ns):
        """Accept exactly one trusted decision, not an exposure ACK."""
        with self._lock:
            c, now = self._challenge, self._clock()
            if (self._closed or c is None or self._decision is not None or identity != self.identity
                    or challenge_id != c.challenge_id or checkpoint is not c.checkpoint
                    or type(allow) is not bool or type(request_deadline_ns) is not int
                    or not now < min(c.deadline_ns, request_deadline_ns)):
                return False
            if allow:
                if (type(permit_deadline_ns) is not int or
                        not now < permit_deadline_ns <= min(now + PERMIT_MAX_NS,
                                                            c.deadline_ns, request_deadline_ns)):
                    return False
            elif permit_deadline_ns is not None:
                return False
            self._decision = (allow, permit_deadline_ns)
            return True

    def consume(self, challenge):
        """Called only at the actual owner-thread checkpoint, never by IPC."""
        with self._lock:
            if self._closed or self._challenge is None or challenge != self._challenge:
                return False
            now = self._clock()
            if now < challenge.deadline_ns and self._decision is None:
                return None
            accepted = (now < challenge.deadline_ns and self._decision is not None
                        and self._decision[0] and now < self._decision[1])
            self._challenge = self._decision = None
            if accepted and challenge.checkpoint is Checkpoint.ADMISSION:
                self._next = Checkpoint.BEFORE_EXPOSURE
            else:
                self._closed = True
            return bool(accepted)

    def invalidate(self):
        """On stop/retirement/error: no further checkpoints can be consumed."""
        with self._lock:
            self._closed = True
            self._challenge = self._decision = None
