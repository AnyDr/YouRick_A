"""One State socket's subscription plan; no acquisition or transport."""
from app.data_registry import positive_integer
from app.protocol import ErrorCode, ProtocolError, valid_id

SUBSCRIPTION_TYPES = frozenset({"state.subscribe", "state.unsubscribe"})
MAX_INTERVAL_MS = 2**31 - 1  # Same finite timer range as the existing Browser transport.


class SubscriptionPlan:
    def __init__(self, groups: list[dict]) -> None:
        # Metadata from the existing Gateway, not an independent registry.
        self._groups = {group["id"]: group for group in groups}
        self._active: dict[str, int | None] = {}

    def snapshot(self) -> dict[str, int | None]:
        return dict(self._active)

    def change(self, kind: str, payload: dict) -> dict:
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
            if mode == "STATIC":
                if requested is not None:
                    raise ProtocolError(ErrorCode.INVALID_REQUEST)
            elif mode == "PERIODIC":
                if not positive_integer(requested) or requested > MAX_INTERVAL_MS:
                    raise ProtocolError(ErrorCode.INVALID_REQUEST)
                interval = max(requested, group["interval_ms"])
            else:
                raise ProtocolError(ErrorCode.DATA_UNAVAILABLE)
            self._active[group_id] = interval
        else:
            if "interval_ms" in payload:
                raise ProtocolError(ErrorCode.INVALID_REQUEST)
            self._active.pop(group_id, None)

        # ACK describes effective scope/policy, not data receipt or acquisition.
        response = {"group": group_id, "active": active, "mode": mode, "interval_ms": interval}
        if "request_id" in payload:
            response["request_id"] = payload["request_id"]
        return response
