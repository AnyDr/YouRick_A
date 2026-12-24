"""Terminal ownership, lease and reservation timing; no command or device dispatch.

All methods and the single deadline timer run on the Backend event loop.
Recovery authorization is an internal, fail-closed boundary; only future
trusted SCH/Preview integration may supply evidence. A06 wires the callers.
"""
import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
import logging
import math
import time
from typing import TYPE_CHECKING, Protocol
from uuid import uuid4

if TYPE_CHECKING:
    from app.sessions.preview import Role, Session

LOG = logging.getLogger(__name__)

# Provisional software/bench values, not verified safety timing.
CONTROL_HEARTBEAT_SECONDS = 0.5
LINK_WARNING_SECONDS = 1.0
CONTROL_TIMEOUT_SECONDS = 2.0
CONTROL_RESERVATION_SECONDS = 180.0
TRANSFER_TIMEOUT_SECONDS = 2.0  # Bound pending intent, not physical stopping time.


class DeadlineHandle(Protocol):
    def cancel(self) -> None: ...


Schedule = Callable[[float, Callable[[], None]], DeadlineHandle]
RecoveryCheck = Callable[[str, "Session"], bool]


def _schedule(delay: float, callback: Callable[[], None]) -> DeadlineHandle:
    return asyncio.get_running_loop().call_later(delay, callback)


class OwnershipState(StrEnum):
    FREE = "FREE"
    HELD = "HELD"
    INHIBITED = "INHIBITED"
    TRANSFER_PENDING = "TRANSFER_PENDING"
    RESERVED = "RESERVED"


@dataclass(frozen=True)
class OwnershipView:
    state: OwnershipState
    generation: str
    lease_id: str | None
    owner_session_id: str | None
    owner_role: "Role | None"
    reason: str
    # Server monotonic time only; do not compare against browser wall time.
    deadline: float | None
    link_warning: bool
    protection_active: bool
    reserved_role: "Role | None"
    reserved_session_id: str | None
    reservation_seconds: int | None


class ControlOwnership:
    """One bounded ownership record, not a safety manager or command gate."""

    def __init__(self, is_current: Callable[["Session"], bool], *,
                 clock: Callable[[], float] = time.monotonic,
                 schedule: Schedule = _schedule,
                 recovery_ready: RecoveryCheck | None = None) -> None:
        self._is_current = is_current
        self._clock = clock
        self._schedule = schedule
        # Default deny until a trusted recovery provider is installed.
        self._recovery_ready = recovery_ready
        self._state = OwnershipState.FREE
        self._generation = uuid4().hex
        self._lease_id: str | None = None
        self._owner: "Session | None" = None
        self._requester: "Session | None" = None
        self._reserved: "Session | None" = None
        self._reason = "INITIAL"
        self._activity_at: float | None = None
        self._deadline: float | None = None
        self._warning = False
        self._protection_active = False
        self._heartbeat_seq = 0
        self._timer: DeadlineHandle | None = None
        self._timer_tag: object | None = None

    def _transition(self, state: OwnershipState, reason: str) -> None:
        self._state = state
        self._generation = uuid4().hex
        self._reason = reason
        LOG.info("Control ownership: %s (%s)", state, reason)

    def _cancel_timer(self) -> None:
        self._timer_tag = None
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _invalidate(self, state: OwnershipState, reason: str) -> None:
        self._cancel_timer()
        self._owner = None
        self._lease_id = None
        self._requester = None
        self._reserved = None
        self._activity_at = None
        self._deadline = None
        self._warning = False
        self._heartbeat_seq = 0
        self._transition(state, reason)

    def _arm(self) -> bool:
        self._cancel_timer()
        if self._deadline is None:
            return True
        due = self._deadline
        if self._state == OwnershipState.HELD and not self._warning:
            assert self._activity_at is not None
            due = min(due, self._activity_at + LINK_WARNING_SECONDS)
        tag = object()
        self._timer_tag = tag

        def wake() -> None:
            if self._timer_tag is not tag:
                return
            self._timer = None
            self._timer_tag = None
            self.reconcile()
            if self._deadline is not None:
                self._arm()

        try:
            self._timer = self._schedule(max(0.0, due - self._clock()), wake)
        except Exception:
            # No working expiry mechanism means no lease, even for Preview.
            LOG.exception("Control deadline scheduling failed")
            self._invalidate(OwnershipState.INHIBITED, "TIMER_UNAVAILABLE")
            return False
        return True

    def reconcile(self) -> None:
        """Fail closed on every check, even if the event-loop timer is late."""
        now = self._clock()
        if self._owner is not None:
            if not self._is_current(self._owner):
                self._invalidate(OwnershipState.INHIBITED, "OWNER_SESSION_INVALID")
            elif self._deadline is None or now >= self._deadline:
                self._reserve_owner("CONTROL_TIMEOUT")
            elif not self._warning and self._activity_at is not None and now >= self._activity_at + LINK_WARNING_SECONDS:
                self._warning = True
                LOG.warning("Control link warning")
        elif self._reserved is not None:
            if not self._is_current(self._reserved) or self._deadline is None or now >= self._deadline:
                self._invalidate(OwnershipState.INHIBITED, "RESERVATION_EXPIRED")
        elif self._requester is not None:
            if not self._is_current(self._requester):
                self._invalidate(OwnershipState.INHIBITED, "REQUESTER_SESSION_INVALID")
            elif self._deadline is None or now >= self._deadline:
                self._invalidate(OwnershipState.INHIBITED, "TRANSFER_TIMEOUT")

    def _reserve_owner(self, reason: str) -> None:
        owner = self._owner
        # The short lease is destroyed; only priority survives. Repeated loss
        # notifications cannot extend this deadline. Hard session expiry bounds it.
        start = self._activity_at if reason == "CONTROL_TIMEOUT" and self._activity_at is not None else self._clock()
        deadline = min(owner.expires, start + CONTROL_RESERVATION_SECONDS) if owner else None
        self._invalidate(OwnershipState.RESERVED, reason)
        self._reserved, self._deadline = owner, deadline
        if not owner or not self._is_current(owner):
            self._invalidate(OwnershipState.INHIBITED, "OWNER_SESSION_INVALID")
        elif deadline is not None and deadline <= self._clock():
            self._invalidate(OwnershipState.INHIBITED, "RESERVATION_EXPIRED")
        else:
            self._arm()

    def snapshot(self) -> OwnershipView:
        self.reconcile()
        owner = self._owner
        return OwnershipView(self._state, self._generation, self._lease_id,
                             owner.session_id if owner else None,
                             owner.role if owner else None, self._reason,
                             self._deadline, self._warning, self._protection_active,
                             self._reserved.role if self._reserved else None,
                             self._reserved.session_id if self._reserved else None,
                             max(0, math.ceil(self._deadline - self._clock()))
                             if self._reserved and self._deadline is not None else None)

    def _grant(self, session: "Session", reason: str) -> bool:
        self._requester = None
        self._reserved = None
        self._owner = session
        self._lease_id = uuid4().hex
        self._heartbeat_seq = 0
        self._warning = False
        self._activity_at = self._clock()
        self._deadline = min(session.expires, self._activity_at + CONTROL_TIMEOUT_SECONDS)
        self._transition(OwnershipState.HELD, reason)
        self.reconcile()
        return self._owner is session and self._arm()

    def admit_initial_inspector(self, session: "Session", *, generation: str) -> bool:
        """Legacy trusted initial admission boundary; runtime uses synchronized_control."""
        self.reconcile()
        if (self._state != OwnershipState.FREE or generation != self._generation
                or not self._is_current(session) or not session.is_inspector):
            return False
        return self._grant(session, "INITIAL_INSPECTOR")

    def owns(self, session: "Session", *, generation: str, lease_id: str) -> bool:
        """Logical identity/epoch/expiry check, never sufficient for actuation."""
        self.reconcile()
        return (self._state == OwnershipState.HELD and self._owner is session
                and self._generation == generation and self._lease_id == lease_id)

    def heartbeat(self, session: "Session", *, generation: str, lease_id: str, sequence: int) -> bool:
        """Trusted Control channel only; State/HTTPS polling is not a heartbeat."""
        if (type(sequence) is not int or not 1 <= sequence <= 2**53 - 1
                or not self.owns(session, generation=generation, lease_id=lease_id)
                or sequence <= self._heartbeat_seq):
            return False
        now = self._clock()
        # The check and renew are synchronous, on Pi monotonic time. No
        # acceptance at the boundary, even when the scheduled callback is late.
        if self._deadline is None or now >= self._deadline or not self._is_current(session):
            self.reconcile()
            return False
        self._heartbeat_seq = sequence
        self._activity_at = now
        self._deadline = min(session.expires, now + CONTROL_TIMEOUT_SECONDS)
        if self._warning:
            LOG.info("Control link recovered before lease expiry")
        self._warning = False
        return self._arm()

    def release(self, session: "Session", *, generation: str, lease_id: str) -> bool:
        if not self.owns(session, generation=generation, lease_id=lease_id):
            return False
        self._invalidate(OwnershipState.INHIBITED, "OWNER_RELEASED")
        return True

    def control_lost(self, session: "Session", *, generation: str, lease_id: str) -> bool:
        """Trusted loss of bound Control/State; no Observer authority."""
        if not self.owns(session, generation=generation, lease_id=lease_id):
            return False
        self._reserve_owner("CONTROL_LINK_LOST")
        return True

    def inhibit(self) -> None:
        """Trusted protection notification; independent of normal ownership."""
        if not self._protection_active:
            self._protection_active = True
            self._invalidate(OwnershipState.INHIBITED, "PROTECTION_INHIBIT")

    def clear_protection(self, *, generation: str) -> bool:
        """Trusted protection owner only; clearing never grants or restores control."""
        if (not self._protection_active or self._state != OwnershipState.INHIBITED
                or generation != self._generation):
            return False
        self._protection_active = False
        self._transition(OwnershipState.INHIBITED, "PROTECTION_CLEARED")
        return True

    def begin_takeover(self, session: "Session", *, generation: str) -> bool:
        """Developer request fences former ownership before stop confirmation."""
        self.reconcile()
        if (self._state != OwnershipState.HELD or generation != self._generation
                or not self._is_current(session) or not session.is_developer
                or self._owner is session):
            return False
        self._invalidate(OwnershipState.TRANSFER_PENDING, "TAKEOVER_PENDING")
        self._requester = session
        self._deadline = min(session.expires, self._clock() + TRANSFER_TIMEOUT_SECONDS)
        self.reconcile()
        return self._requester is session and self._arm()

    def _confirmed_ready(self, session: "Session", generation: str) -> bool:
        # Only a trusted, non-blocking, current-context provider can approve.
        # No client flag or fallback; provider errors leave the system inhibited.
        try:
            return self._recovery_ready is not None and self._recovery_ready(generation, session) is True
        except Exception:
            LOG.exception("Control recovery evidence unavailable")
            return False

    def complete_takeover(self, session: "Session", *, generation: str) -> bool:
        self.reconcile()
        if (self._state != OwnershipState.TRANSFER_PENDING or generation != self._generation
                or self._requester is not session or not self._is_current(session)
                or not session.is_developer or not self._confirmed_ready(session, generation)):
            return False
        self.reconcile()
        if self._state != OwnershipState.TRANSFER_PENDING or self._generation != generation or self._requester is not session:
            return False
        return self._grant(session, "TAKEOVER_CONFIRMED")

    def request_control(self, session: "Session", *, generation: str) -> bool:
        """Explicit re-acquisition, or Developer request for initially free slot.

        Explicit Developer take path; synchronized_control owns normal automatic handback. Caller must
        establish synchronization and current safe/readiness evidence.
        """
        self.reconcile()
        state = self._state
        if (self._protection_active or state not in (OwnershipState.FREE, OwnershipState.INHIBITED)
                or generation != self._generation or not self._is_current(session)
                or not (session.is_inspector or session.is_developer)
                or not self._confirmed_ready(session, generation)):
            return False
        self.reconcile()
        if self._protection_active or self._state != state or self._generation != generation or not self._is_current(session):
            return False
        return self._grant(session, "EXPLICIT_CONTROL")

    def synchronized_control(self, session: "Session") -> bool:
        """Trusted fresh bound Control request; never replay an old command.

        Only the reserved identity (including rotated credential) or a ready
        Inspector after normal vacancy may acquire automatically. Protection,
        timer and failed-transfer faults are not cleared by reconnect.
        """
        self.reconcile()
        state, generation = self._state, self._generation
        auto_vacancy = state == OwnershipState.FREE or (
            state == OwnershipState.INHIBITED and self._reason in {
                "OWNER_RELEASED", "OWNER_LOGOUT", "OWNER_SESSION_INVALID", "RESERVATION_EXPIRED"
            })
        reserved = state == OwnershipState.RESERVED and self._reserved is session
        if (self._protection_active or not self._is_current(session)
                or not (reserved or (auto_vacancy and session.is_inspector))
                or not self._confirmed_ready(session, generation)):
            return False
        self.reconcile()
        if self._state != state or self._generation != generation or not self._is_current(session):
            return False
        return self._grant(session, "RESERVATION_RESTORED" if reserved else "INSPECTOR_ASSIGNED")

    def session_ended(self, session: "Session") -> None:
        if self._owner is session or self._reserved is session:
            self._invalidate(OwnershipState.INHIBITED, "OWNER_LOGOUT")
        elif self._requester is session:
            self._invalidate(OwnershipState.INHIBITED, "REQUESTER_LOGOUT")

    def session_elevated(self, old: "Session", new: "Session") -> None:
        """Keep ownership/deadline, rotate generation and reset heartbeat sequence."""
        if self._reserved is old:
            if (self._deadline is not None and self._clock() < self._deadline
                    and self._is_current(new) and not self._is_current(old)
                    and old.is_inspector and new.is_developer
                    and old.session_id == new.session_id and old.expires == new.expires):
                self._reserved = new
                self._transition(OwnershipState.RESERVED, "RESERVATION_ELEVATED")
                self._arm()
            else:
                self._invalidate(OwnershipState.INHIBITED, "RESERVATION_EXPIRED")
            return
        if self._owner is not old:
            return
        if self._deadline is None or self._clock() >= self._deadline:
            self._invalidate(OwnershipState.INHIBITED, "CONTROL_TIMEOUT")
            return
        if (not self._is_current(new) or self._is_current(old)
                or not old.is_inspector or not new.is_developer
                or old.session_id != new.session_id or old.expires != new.expires):
            self._invalidate(OwnershipState.INHIBITED, "OWNER_ROTATION_INVALID")
            return
        self._owner = new
        self._heartbeat_seq = 0
        self._transition(OwnershipState.HELD, "OWNER_ELEVATED")
        # No new deadline on credential rotation.
        self.reconcile()
        if self._owner is new:
            self._arm()
