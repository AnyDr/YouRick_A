"""One State socket's subscription and publication plan; no device I/O."""
from dataclasses import dataclass
from math import floor
from app.data_registry import positive_integer
from app.protocol import ErrorCode, ProtocolError, valid_id

SUBSCRIPTION_TYPES = frozenset({"state.subscribe", "state.unsubscribe"})
RESYNC_INTERVAL_SECONDS = 1.0
MAX_INTERVAL_MS = 2**31 - 1  # Same finite timer range as the existing Browser transport.


@dataclass
class ActiveSubscription:
    interval_ms: int | None
    due_at: float | None
    sample_sequence: int = 0
    error: ErrorCode | None = None
    snapshot_required: bool = False
    resync_request_id: str | None = None
    semantic: list[dict] | None = None
    receipts: dict[str, tuple] | None = None

    def attempted(self, now: float) -> None:
        if self.interval_ms is None:
            self.due_at = None
        else:
            period = self.interval_ms / 1000
            # Keep the cadence anchored to the scheduled deadline, skipping
            # missed ticks rather than drifting or generating catch-up jobs.
            due = self.due_at if self.due_at is not None else now
            if due > now:  # an in-flight read preceded a rate change
                return
            self.due_at = due + period * (floor((now - due) / period) + 1)
            if self.due_at <= now:  # floating-point equality at a boundary
                self.due_at += period


class SubscriptionPlan:
    def __init__(self, groups: list[dict]) -> None:
        # Metadata from the existing Gateway, not an independent registry.
        self._groups = {group["id"]: group for group in groups}
        self._active: dict[str, ActiveSubscription] = {}
        self._last_resync: float | None = None

    def snapshot(self) -> dict[str, int | None]:
        return {group: entry.interval_ms for group, entry in self._active.items()}

    def next_due(self, exclude=()) -> tuple[str, ActiveSubscription] | None:
        return min(((group, entry) for group, entry in self._active.items() if entry.due_at is not None and group not in exclude),
                   key=lambda item: item[1].due_at, default=None)

    def changed(self, group: str, now: float) -> None:
        entry = self._active.get(group)
        if entry is not None and self._groups[group]["mode"] == "ON_CHANGE":
            entry.due_at = now

    def is_current(self, group: str, entry: ActiveSubscription) -> bool:
        return self._active.get(group) is entry

    def resync(self, payload: dict, *, now: float) -> None:
        request_id = payload.get("request_id")
        if not valid_id(request_id) or not self._active or "group" in payload or "interval_ms" in payload:
            raise ProtocolError(ErrorCode.INVALID_REQUEST)
        if (any(entry.resync_request_id is not None for entry in self._active.values())
                or (self._last_resync is not None and now - self._last_resync < RESYNC_INTERVAL_SECONDS)):
            raise ProtocolError(ErrorCode.RATE_LIMITED)
        self._last_resync = now
        # One bounded request across the existing entries. Preserve cursors
        # and failure latches: Resync is not a new acquisition generation.
        for entry in self._active.values():
            entry.snapshot_required = True
            entry.resync_request_id = request_id
            entry.due_at = now

    def change(self, kind: str, payload: dict, *, now: float = 0.0) -> dict:
        if kind not in SUBSCRIPTION_TYPES:
            raise ProtocolError(ErrorCode.UNSUPPORTED_TYPE)
        if "request_id" in payload and not valid_id(payload["request_id"]):
            raise ProtocolError(ErrorCode.INVALID_REQUEST)
        group_id = payload.get("group")
        if not valid_id(group_id):
            raise ProtocolError(ErrorCode.INVALID_REQUEST)
        group = self._groups.get(group_id)
        if group is None:
            raise ProtocolError(ErrorCode.UNKNOWN_DATA_GROUP)

        active = kind == "state.subscribe"
        interval = None
        mode = group["mode"]
        if active:
            if "interval_ms" not in payload:
                raise ProtocolError(ErrorCode.INVALID_REQUEST)
            requested = payload["interval_ms"]
            if mode in ("STATIC", "ON_CHANGE"):
                if requested is not None:
                    raise ProtocolError(ErrorCode.INVALID_REQUEST)
            elif mode == "PERIODIC":
                if not positive_integer(requested) or requested > MAX_INTERVAL_MS:
                    raise ProtocolError(ErrorCode.INVALID_REQUEST)
                interval = max(requested, group["interval_ms"])
            else:
                raise ProtocolError(ErrorCode.DATA_UNAVAILABLE)
            previous = self._active.get(group_id)
            if previous is None:
                self._active[group_id] = ActiveSubscription(interval, now)
            elif previous.interval_ms != interval:
                previous.interval_ms = interval
                if previous.sample_sequence and previous.resync_request_id is None:
                    previous.due_at = None if interval is None else now + interval / 1000
        else:
            if "interval_ms" in payload:
                raise ProtocolError(ErrorCode.INVALID_REQUEST)
            self._active.pop(group_id, None)

        # ACK describes effective scope/policy, not data receipt or acquisition.
        response = {"group": group_id, "active": active, "mode": mode, "interval_ms": interval}
        if "request_id" in payload:
            response["request_id"] = payload["request_id"]
        return response
