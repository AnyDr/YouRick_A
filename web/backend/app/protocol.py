"""Browser JSON envelope only; no session, transport, or domain authority."""
from enum import StrEnum
import json
from pathlib import Path
import re
from uuid import UUID

from app.data_registry import json_value, positive_integer, reject_constant, unique_object

PROTOCOL_VERSION = "1.0"
PROTOCOL_MAJOR = PROTOCOL_VERSION.split(".", 1)[0]
REST_TYPES = frozenset({"rest.info", "rest.registry"})
STATE_CLIENT_TYPES = frozenset({"state.subscribe", "state.unsubscribe", "state.resync"})
STATE_SERVER_TYPES = frozenset({"state.hello", "state.subscription", "state.snapshot", "state.delta",
                                "state.event", "state.heartbeat", "state.error"})
CONTROL_CLIENT_TYPES = frozenset({"control.bind", "control.heartbeat", "control.take", "control.release", "control.request", "control.capture.group", "control.capture.status", "control.configuration.select", "control.configuration.status", "control.power", "control.motion.clock.request", "control.motion.input", "control.motion.speed.select", "control.motion.fault.reset"})
CONTROL_SERVER_TYPES = frozenset({"control.hello", "control.snapshot", "control.update", "control.liveness", "control.receipt", "control.configuration.receipt", "control.power.receipt", "control.motion.clock", "control.motion.receipt", "control.motion.speed.receipt", "control.motion.fault.receipt"})
MESSAGE_TYPES = REST_TYPES | STATE_CLIENT_TYPES | STATE_SERVER_TYPES | CONTROL_CLIENT_TYPES | CONTROL_SERVER_TYPES
MAX_MESSAGE_BYTES = 512 * 1024
MAX_DELTA_BYTES = 64 * 1024
MAX_STATE_REQUEST_BYTES = 4 * 1024
VERSION_PATTERN = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
BOOT_ID_PATH = Path("/proc/sys/kernel/random/boot_id")


class ErrorCode(StrEnum):
    INVALID_MESSAGE = "INVALID_MESSAGE"
    UNSUPPORTED_VERSION = "UNSUPPORTED_VERSION"
    UNSUPPORTED_TYPE = "UNSUPPORTED_TYPE"
    MESSAGE_TOO_LARGE = "MESSAGE_TOO_LARGE"
    INVALID_REQUEST = "INVALID_REQUEST"
    AUTH_REQUIRED = "AUTH_REQUIRED"
    FORBIDDEN = "FORBIDDEN"
    DATA_UNAVAILABLE = "DATA_UNAVAILABLE"
    UNKNOWN_DATA_GROUP = "UNKNOWN_DATA_GROUP"
    RATE_LIMITED = "RATE_LIMITED"


_ERROR_MESSAGES = {
    ErrorCode.INVALID_MESSAGE: "Invalid message",
    ErrorCode.UNSUPPORTED_VERSION: "Unsupported protocol version",
    ErrorCode.UNSUPPORTED_TYPE: "Unsupported message type",
    ErrorCode.MESSAGE_TOO_LARGE: "Message exceeds size limit",
    ErrorCode.INVALID_REQUEST: "Invalid request",
    ErrorCode.AUTH_REQUIRED: "Authentication required",
    ErrorCode.FORBIDDEN: "Access forbidden",
    ErrorCode.DATA_UNAVAILABLE: "Data unavailable",
    ErrorCode.UNKNOWN_DATA_GROUP: "Unknown data group",
    ErrorCode.RATE_LIMITED: "Rate limit exceeded",
}


class ProtocolError(ValueError):
    def __init__(self, code: ErrorCode):
        self.code = code
        super().__init__(_ERROR_MESSAGES[code])


def valid_id(value: object) -> bool:
    # Opaque identifiers, not credentials. The caller still checks ownership/context.
    return (type(value) is str and 0 < len(value) <= 128
            and all(33 <= ord(char) <= 126 for char in value))


def error_body(code: ErrorCode, request_id: str | None = None) -> dict:
    """Stable REST error body; also usable as the state.error payload."""
    if not isinstance(code, ErrorCode):
        raise ValueError("Unknown error code")
    error = {"code": code.value, "message": _ERROR_MESSAGES[code]}
    if request_id is not None:
        if not valid_id(request_id):
            raise ProtocolError(ErrorCode.INVALID_MESSAGE)
        error["request_id"] = request_id
    return {"error": error}


def read_boot_id(path: Path = BOOT_ID_PATH) -> str | None:
    """Actual Linux boot identity, or explicit unknown; never substitute a UUID."""
    try:
        return str(UUID(path.read_text(encoding="ascii").strip()))
    except (OSError, ValueError):
        return None


def _limit(kind: str) -> int:
    if kind in STATE_CLIENT_TYPES or kind in CONTROL_CLIENT_TYPES or kind in CONTROL_SERVER_TYPES:
        return MAX_STATE_REQUEST_BYTES
    return MAX_DELTA_BYTES if kind == "state.delta" else MAX_MESSAGE_BYTES


def _validate(raw: object, allowed_types: frozenset[str]) -> dict:
    if type(raw) is not dict:
        raise ProtocolError(ErrorCode.INVALID_MESSAGE)
    version = raw.get("version")
    match = VERSION_PATTERN.fullmatch(version) if type(version) is str else None
    if match is None or match[1] != PROTOCOL_MAJOR:
        raise ProtocolError(ErrorCode.UNSUPPORTED_VERSION)
    # Same-major additive fields can be ignored; unknown types fail closed.
    kind = raw.get("type")
    if type(kind) is not str or kind not in MESSAGE_TYPES or kind not in allowed_types:
        raise ProtocolError(ErrorCode.UNSUPPORTED_TYPE)
    if type(raw.get("payload")) is not dict:
        raise ProtocolError(ErrorCode.INVALID_MESSAGE)
    if kind in STATE_SERVER_TYPES or kind in CONTROL_SERVER_TYPES:
        if not valid_id(raw.get("stream_id")) or not positive_integer(raw.get("seq")):
            raise ProtocolError(ErrorCode.INVALID_MESSAGE)
    elif kind in STATE_CLIENT_TYPES or kind in CONTROL_CLIENT_TYPES:
        if not valid_id(raw.get("stream_id")) or "seq" in raw:
            raise ProtocolError(ErrorCode.INVALID_MESSAGE)
    elif "stream_id" in raw or "seq" in raw:
        raise ProtocolError(ErrorCode.INVALID_MESSAGE)
    try:
        if not json_value(raw):
            raise ProtocolError(ErrorCode.INVALID_MESSAGE)
    except RecursionError as exc:
        raise ProtocolError(ErrorCode.INVALID_MESSAGE) from exc
    return raw


def _serialize(raw: dict) -> tuple[str, int]:
    try:
        text = json.dumps(raw, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        return text, len(text.encode("utf-8"))  # Reject unpaired Unicode surrogates.
    except (RecursionError, UnicodeError, TypeError, ValueError) as exc:
        raise ProtocolError(ErrorCode.INVALID_MESSAGE) from exc


def encode_message(kind: str, payload: dict, *, stream_id: str | None = None,
                   seq: int | None = None) -> str:
    """Emit protocol 1.0. Assign stream sequence in the caller at dispatch only."""
    raw = {"version": PROTOCOL_VERSION, "type": kind, "payload": payload}
    if stream_id is not None:
        raw["stream_id"] = stream_id
    if seq is not None:
        raw["seq"] = seq
    _validate(raw, MESSAGE_TYPES)
    text, size = _serialize(raw)
    if size > _limit(kind):
        raise ProtocolError(ErrorCode.MESSAGE_TOO_LARGE)
    return text


def decode_message(text: str, *, allowed_types: frozenset[str]) -> dict:
    """Validate text framing/envelope; caller must validate typed payload and context."""
    if type(text) is not str:
        raise ProtocolError(ErrorCode.INVALID_MESSAGE)
    # Apply the tightest applicable direction cap before parsing JSON.
    limit = max((_limit(kind) for kind in allowed_types), default=MAX_MESSAGE_BYTES)
    if len(text) > limit:
        raise ProtocolError(ErrorCode.MESSAGE_TOO_LARGE)
    try:
        size = len(text.encode("utf-8"))
    except UnicodeError as exc:
        raise ProtocolError(ErrorCode.INVALID_MESSAGE) from exc
    if size > limit:
        raise ProtocolError(ErrorCode.MESSAGE_TOO_LARGE)
    try:
        raw = json.loads(text, object_pairs_hook=unique_object, parse_constant=reject_constant)
    except (ValueError, RecursionError) as exc:
        raise ProtocolError(ErrorCode.INVALID_MESSAGE) from exc
    raw = _validate(raw, allowed_types)
    if size > _limit(raw["type"]):
        raise ProtocolError(ErrorCode.MESSAGE_TOO_LARGE)
    _serialize(raw)  # Escaped surrogates can pass the raw UTF-8 check.
    return raw
