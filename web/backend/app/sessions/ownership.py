"""A04 terminal ownership kernel; logical authority only, no command dispatch.

All methods run synchronously on the existing single Backend event loop.
The owner is a current server session, never a browser-supplied identity.
A05 will provide the independently verified stop/recovery and lease timing
boundaries; A06 will connect synchronized admission and presentation.
"""
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
import logging
from typing import TYPE_CHECKING
from uuid import uuid4

if TYPE_CHECKING:
    from app.sessions.preview import Role, Session

LOG = logging.getLogger(__name__)


class OwnershipState(StrEnum):
    FREE = "FREE"
    HELD = "HELD"
    INHIBITED = "INHIBITED"
    TRANSFER_PENDING = "TRANSFER_PENDING"


@dataclass(frozen=True)
class OwnershipView:
    state: OwnershipState
    generation: str
    lease_id: str | None
    owner_session_id: str | None
    owner_role: "Role | None"
    reason: str


class ControlOwnership:
    """One bounded ownership record, not a safety manager or command gate."""

    def __init__(self, is_current: Callable[["Session"], bool]) -> None:
        self._is_current = is_current
        self._state = OwnershipState.FREE
        self._generation = uuid4().hex
        self._lease_id: str | None = None
        self._owner: "Session | None" = None
        self._requester: "Session | None" = None
        self._reason = "INITIAL"

    def _transition(self, state: OwnershipState, reason: str) -> None:
        self._state = state
        self._generation = uuid4().hex
        self._reason = reason
        LOG.info("Control ownership: %s (%s)", state, reason)

    def _invalidate(self, state: OwnershipState, reason: str, requester: "Session | None" = None) -> None:
        self._owner = None
        self._lease_id = None
        self._requester = requester
        self._transition(state, reason)

    def reconcile(self) -> None:
        """Fence expired/revoked sessions even before a pruning operation."""
        if self._owner is not None and not self._is_current(self._owner):
            self._invalidate(OwnershipState.INHIBITED, "OWNER_SESSION_INVALID")
        elif self._requester is not None and not self._is_current(self._requester):
            self._invalidate(OwnershipState.INHIBITED, "REQUESTER_SESSION_INVALID")

    def snapshot(self) -> OwnershipView:
        self.reconcile()
        owner = self._owner
        return OwnershipView(self._state, self._generation, self._lease_id,
                             owner.session_id if owner else None,
                             owner.role if owner else None, self._reason)

    def admit_initial_inspector(self, session: "Session", *, generation: str) -> bool:
        """Trusted synchronization boundary only; A06 has not wired a caller.

        Initial free slot is distinct from release/expiry/transfer; those states
        cannot be made FREE or granted by this method. No physical readiness
        is implied by logical ownership.
        """
        self.reconcile()
        if (self._state != OwnershipState.FREE or generation != self._generation
                or not self._is_current(session) or not session.is_inspector):
            return False
        self._owner = session
        self._lease_id = uuid4().hex
        self._transition(OwnershipState.HELD, "INITIAL_INSPECTOR")
        return True

    def owns(self, session: "Session", *, generation: str, lease_id: str) -> bool:
        """A logical identity/epoch check, never sufficient for actuation."""
        self.reconcile()
        return (self._state == OwnershipState.HELD and self._owner is session
                and self._generation == generation and self._lease_id == lease_id)

    def release(self, session: "Session", *, generation: str, lease_id: str) -> bool:
        if not self.owns(session, generation=generation, lease_id=lease_id):
            return False
        # Revoke first; no regrant without the future verified safe boundary.
        self._invalidate(OwnershipState.INHIBITED, "OWNER_RELEASED")
        return True

    def begin_takeover(self, session: "Session", *, generation: str) -> bool:
        """Developer request fences former ownership; cannot complete in A04."""
        self.reconcile()
        if (self._state != OwnershipState.HELD or generation != self._generation
                or not self._is_current(session) or not session.is_developer
                or self._owner is session):
            return False
        self._invalidate(OwnershipState.TRANSFER_PENDING, "TAKEOVER_PENDING", session)
        return True

    def session_ended(self, session: "Session") -> None:
        if self._owner is session:
            self._invalidate(OwnershipState.INHIBITED, "OWNER_LOGOUT")
        elif self._requester is session:
            self._invalidate(OwnershipState.INHIBITED, "REQUESTER_LOGOUT")

    def session_elevated(self, old: "Session", new: "Session") -> None:
        """Cookie rotation retains same logical owner but fences old commands."""
        if self._owner is not old:
            return
        if (not self._is_current(new) or self._is_current(old)
                or not old.is_inspector or not new.is_developer
                or old.session_id != new.session_id or old.expires != new.expires):
            self._invalidate(OwnershipState.INHIBITED, "OWNER_ROTATION_INVALID")
            return
        self._owner = new
        self._transition(OwnershipState.HELD, "OWNER_ELEVATED")
