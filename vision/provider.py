"""Model-independent camera identity, capabilities and owner lifecycle (C.1).

No native imports, imaging, authority, motion, storage or transport policy.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


def _text(value, label, limit):
    if (not isinstance(value, str) or not value or len(value) > limit
            or not value.strip() or any(ord(char) < 32 or ord(char) == 127 for char in value)):
        raise ValueError(f"invalid {label}")
    return value


class ProviderState(StrEnum):
    UNAVAILABLE = "UNAVAILABLE"
    INITIALIZING = "INITIALIZING"
    READY = "READY"
    BUSY = "BUSY"
    ERROR = "ERROR"
    STOPPING = "STOPPING"


class ProviderError(RuntimeError):
    def __init__(self, code: str, detail: str):
        self.code = code
        self.detail = detail[:512]
        super().__init__(f"{code}: {self.detail}")


@dataclass(frozen=True)
class CameraBinding:
    camera_id: str
    provider_id: str
    device_id: str

    def __post_init__(self):
        _text(self.camera_id, "logical camera ID", 128)
        _text(self.provider_id, "provider ID", 64)
        _text(self.device_id, "physical device ID", 1024)


@dataclass(frozen=True)
class DeviceInfo:
    provider_id: str
    device_id: str
    model: str | None

    def __post_init__(self):
        _text(self.provider_id, "provider ID", 64)
        _text(self.device_id, "physical device ID", 1024)
        if self.model is not None:
            _text(self.model, "model", 256)


ControlValue = bool | int | float | str | tuple | None


@dataclass(frozen=True)
class ControlCapability:
    key: str
    native_name: str
    unit: str | None
    minimum: ControlValue
    maximum: ControlValue
    default: ControlValue


@dataclass(frozen=True)
class SensorMode:
    format: str | None
    resolution: tuple[int, int] | None
    bit_depth: int | None
    max_fps: float | None
    exposure_limits_us: tuple[int, int] | None


@dataclass(frozen=True)
class CameraCapabilities:
    device: DeviceInfo
    native_resolution: tuple[int, int] | None
    sensor_modes: tuple[SensorMode, ...]
    controls: tuple[ControlCapability, ...]
    autofocus_advertised: bool
    raw_modes_advertised: bool
    # Probe-only ranges are not qualified settings for a configured stream.
    control_scope: str = "PROBE"


@dataclass(frozen=True)
class CameraStatus:
    binding: CameraBinding
    state: ProviderState
    owns_device: bool | None
    capture_ready: bool
    observed_ns: int
    error_code: str | None = None
    detail: str | None = None
    observed_monotonic_ns: int | None = None
    model: str | None = None


class CameraProvider(Protocol):
    """Single owning thread; READY in C.1 means acquired, not capture-ready."""

    @classmethod
    def discover(cls) -> tuple[DeviceInfo, ...]: ...

    def initialize(self) -> CameraCapabilities: ...

    def capabilities(self) -> CameraCapabilities: ...

    def status(self) -> CameraStatus: ...

    def release(self) -> None: ...


@dataclass(frozen=True)
class CaptureProfile:
    """Resolved single-frame intent, independent of the native camera API."""

    preset_id: str
    revision: int
    resolution: tuple[int, int]
    exposure_us: int
    analogue_gain: float
    colour_gains: tuple[float, float] | None  # None selects automatic white balance
    autofocus_timeout_s: float = 10.0
    capture_timeout_s: float = 5.0

    def __post_init__(self):
        import math
        _text(self.preset_id, "preset ID", 128)
        if type(self.revision) is not int or self.revision < 1:
            raise ValueError("invalid preset revision")
        if (not isinstance(self.resolution, tuple) or len(self.resolution) != 2
                or any(type(v) is not int or v <= 0 for v in self.resolution)):
            raise ValueError("invalid resolution")
        if type(self.exposure_us) is not int or self.exposure_us <= 0:
            raise ValueError("invalid exposure")
        if self.colour_gains is not None and (not isinstance(self.colour_gains, tuple)
                                              or len(self.colour_gains) != 2):
            raise ValueError("invalid colour gains")
        for v in (self.analogue_gain, *(self.colour_gains or ()),
                  self.autofocus_timeout_s, self.capture_timeout_s):
            if type(v) not in (int, float) or not math.isfinite(v) or v <= 0:
                raise ValueError("invalid capture parameter")
        if self.autofocus_timeout_s > 30 or self.capture_timeout_s > 30:
            raise ValueError("timeout exceeds single-frame limit")


@dataclass(frozen=True)
class CapturedFrame:
    """One selected exposure, encoded by its adapter; no native handles escape."""

    extension: str
    payload: bytes
    actual: dict
    acquired_ns: int
    encoding_ms: float


class CaptureProvider(CameraProvider, Protocol):
    """Single owning thread; configure and AF precede each selected frame."""

    binding: CameraBinding

    def configure(self, profile: CaptureProfile) -> dict: ...

    def autofocus(self, timeout_s: float) -> None: ...

    def capture(self, timeout_s: float, max_bytes: int) -> CapturedFrame: ...


# Isolated V06.A.1 BENCH settings, not the production video profile.
PREVIEW_SIZE = (640, 360)
PREVIEW_FPS = 10
PREVIEW_MAX_BYTES = 512 * 1024
PREVIEW_WAIT_S = 2.0


class PreviewState(StrEnum):
    STOPPED = "STOPPED"
    STARTING = "STARTING"
    STREAMING = "STREAMING"
    PAUSED = "PAUSED"  # worker observation, never a native stream state
    STOPPING = "STOPPING"
    ERROR = "ERROR"


@dataclass(frozen=True)
class PreviewFrame:
    generation: str
    sequence: int
    resolution: tuple[int, int]
    jpeg: bytes
    acquired_monotonic_ns: int
    published_monotonic_ns: int
    sensor_timestamp_ns: int | None


@dataclass(frozen=True)
class PreviewSnapshot:
    state: PreviewState = PreviewState.STOPPED
    generation: str | None = None
    frame: PreviewFrame | None = None
    frames_published: int = 0
    frames_replaced: int = 0
    error_code: str | None = None
    detail: str | None = None


class PreviewProvider(CameraProvider, Protocol):
    """Owner-only native operations; readers may sample the immutable slot."""

    def start_preview(self) -> None: ...

    def poll_preview(self) -> PreviewFrame: ...

    def stop_preview(self) -> None: ...

    def resume_preview_after_capture(self) -> None: ...

    def preview_snapshot(self) -> PreviewSnapshot: ...
