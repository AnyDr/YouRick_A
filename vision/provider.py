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


class CameraProvider(Protocol):
    """Single owning thread; READY in C.1 means acquired, not capture-ready."""

    @classmethod
    def discover(cls) -> tuple[DeviceInfo, ...]: ...

    def initialize(self) -> CameraCapabilities: ...

    def capabilities(self) -> CameraCapabilities: ...

    def status(self) -> CameraStatus: ...

    def release(self) -> None: ...
