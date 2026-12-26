"""Redacted verified Network Management profile; no OS interface collection."""
import os
from app.sessions.network_management import read_status


def profile_status():
    """Only the verified active/confirmed identities, never management metadata."""
    origin = os.environ.get("YORIK_PREVIEW_ORIGIN")
    if not origin or not (os.environ.get("YORIK_SCH_REQUIRED") == "1"
                           or os.environ.get("YORIK_PREVIEW_NETWORK_MANAGEMENT") == "1"):
        return None
    try:
        state = read_status(origin)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return None
    pending = state["pending"]
    if pending:
        phase = ("PENDING" if pending["phase"] == "awaiting_confirmation"
                 and pending["remaining_seconds"] > 0 else "TRANSITION")
    elif state["recovery"]:
        phase = "RECOVERY"
    else:
        phase = "STABLE"
    return {"active": state["current"], "confirmed": state["confirmed"], "phase": phase}

