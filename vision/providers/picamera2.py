"""Native CSI adapter; only this module knows Picamera2 and libcamera details."""

import importlib
import math
from collections.abc import Mapping
from threading import Lock, current_thread
import time

from vision.provider import (CameraBinding, CameraCapabilities, CameraStatus,
                             ControlCapability, DeviceInfo, ProviderError,
                             ProviderState, SensorMode)

PROVIDER_ID = "picamera2"
# Generic semantic keys and units; native names remain adapter metadata.
_CONTROL_MAP = (
    ("autofocus_mode", "AfMode", None),
    ("autofocus_trigger", "AfTrigger", None),
    ("lens_position", "LensPosition", "dioptre"),
    ("auto_exposure", "AeEnable", None),
    ("exposure_time", "ExposureTime", "us"),
    ("analogue_gain", "AnalogueGain", "ratio"),
    ("exposure_compensation", "ExposureValue", "EV"),
    ("auto_white_balance", "AwbEnable", None),
    ("white_balance_mode", "AwbMode", None),
    ("colour_gains", "ColourGains", "ratio"),
    ("frame_duration_limits", "FrameDurationLimits", "us"),
    ("sharpness", "Sharpness", None),
    ("noise_reduction_mode", "NoiseReductionMode", None),
)


def _error_detail(exc):
    return f"{type(exc).__name__}: {exc}"[:512]


def _load_native():
    try:
        return importlib.import_module("picamera2").Picamera2
    except Exception as exc:
        raise ProviderError("DEPENDENCY_UNAVAILABLE", _error_detail(exc)) from exc


def _backend(loader):
    try:
        return loader()
    except ProviderError:
        raise
    except Exception as exc:
        raise ProviderError("DEPENDENCY_UNAVAILABLE", _error_detail(exc)) from exc


def _enumerate(backend):
    try:
        entries = backend.global_camera_info()
    except Exception as exc:
        raise ProviderError("DISCOVERY_FAILED", _error_detail(exc)) from exc
    if not isinstance(entries, (tuple, list)) or len(entries) > 64:
        raise ProviderError("DISCOVERY_INVALID", "unexpected camera inventory")
    found = []
    ids = set()
    for entry in entries:
        try:
            if not isinstance(entry, Mapping):
                raise ValueError("invalid inventory entry")
            device = DeviceInfo(PROVIDER_ID, entry.get("Id"), entry.get("Model"))
            if device.device_id in ids:
                raise ValueError("duplicate physical device ID")
            ids.add(device.device_id)
            found.append(device)
        except (ValueError, TypeError) as exc:
            raise ProviderError("DISCOVERY_INVALID", _error_detail(exc)) from exc
    # Picamera2 constructor uses the position in this ordered list, NOT Num
    # (Num is the internal libcamera index). Never persist either index.
    return tuple(found)


def _positive_int(value):
    return value if type(value) is int and value > 0 else None


def _size(value):
    if isinstance(value, (tuple, list)) and len(value) == 2:
        if all(_positive_int(item) is not None for item in value):
            return tuple(value)
    return None


def _number(value):
    if type(value) in (int, float) and math.isfinite(value) and value > 0:
        return float(value)
    return None


def _scalar(value, depth=0):
    # No native objects or non-finite numbers cross the adapter boundary.
    if value is None or type(value) is bool:
        return value
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float):
        return float(value) if math.isfinite(value) else None
    if isinstance(value, str):
        return value[:256]
    if isinstance(value, (tuple, list)) and len(value) <= 16 and depth < 2:
        return tuple(_scalar(item, depth + 1) for item in value)
    enum_value = getattr(value, "value", None)
    if type(enum_value) in (int, bool, str):
        return _scalar(enum_value, depth + 1)
    return None


def _capabilities(device, camera):
    # Picamera2 sensor_modes may configure stopped sensor modes to enumerate
    # limits. It is queried once exclusively, before any stream is started.
    raw_modes = camera.sensor_modes
    controls = camera.camera_controls
    if not isinstance(raw_modes, (list, tuple)) or len(raw_modes) > 256:
        raise ValueError("unexpected sensor-mode inventory")
    if not isinstance(controls, Mapping):
        raise ValueError("unexpected control inventory")
    modes = []
    for mode in raw_modes:
        if not isinstance(mode, Mapping):
            raise ValueError("invalid sensor-mode entry")
        fmt = mode.get("format")
        exposure = mode.get("exposure_limits")
        limits = None
        if isinstance(exposure, (tuple, list)) and len(exposure) == 2:
            if all(type(item) is int and item >= 0 for item in exposure) and exposure[0] <= exposure[1]:
                limits = tuple(exposure)
        modes.append(SensorMode(str(fmt)[:128] if fmt is not None else None,
                                _size(mode.get("size")), _positive_int(mode.get("bit_depth")),
                                _number(mode.get("fps")), limits))
    caps = []
    for key, name, unit in _CONTROL_MAP:
        if name not in controls:
            continue
        limits = controls[name]
        if not isinstance(limits, (tuple, list)) or len(limits) != 3:
            raise ValueError(f"unexpected control range: {name}")
        caps.append(ControlCapability(key, name, unit, *(_scalar(value) for value in limits)))
    return CameraCapabilities(
        device=device, native_resolution=_size(camera.sensor_resolution),
        sensor_modes=tuple(modes), controls=tuple(caps),
        autofocus_advertised="AfMode" in controls and "AfTrigger" in controls,
        raw_modes_advertised=any(mode.bit_depth is not None for mode in modes))


class Picamera2Provider:
    """One local native handle, owned by one caller thread.

    Native acquire is the cross-process arbiter. The process claim prevents
    duplicate local acquisition attempts and survives uncertain cleanup.
    No timeout is fabricated for synchronous native calls; the future worker
    supervisor owns bounded process-level fault handling.
    """

    _claims = set()
    _claim_lock = Lock()

    def __init__(self, binding: CameraBinding, *, backend_loader=None):
        if binding.provider_id != PROVIDER_ID:
            raise ValueError("binding provider does not match adapter")
        self.binding = binding
        self._loader = _load_native if backend_loader is None else backend_loader
        self._thread = current_thread()
        self._camera = None
        self._claimed = False
        self._caps = None
        self._status = CameraStatus(binding, ProviderState.UNAVAILABLE, False, False, time.time_ns())

    @classmethod
    def discover(cls, *, backend_loader=None):
        return _enumerate(_backend(_load_native if backend_loader is None else backend_loader))

    def status(self):
        # Immutable observation, no direct native call or simulated readiness.
        return self._status

    def _owner_thread(self):
        if current_thread() is not self._thread:
            raise ProviderError("WRONG_THREAD", "native owner thread required")

    def _set_status(self, state, owned, error=None):
        self._status = CameraStatus(self.binding, state, owned, False, time.time_ns(),
                                    error.code if error else None, error.detail if error else None)

    def _claim(self):
        with self._claim_lock:
            if self.binding.device_id in self._claims:
                raise ProviderError("DEVICE_ALREADY_OWNED", "another local owner holds this device ID")
            self._claims.add(self.binding.device_id)
            self._claimed = True

    def _unclaim(self):
        with self._claim_lock:
            if self._claimed:
                self._claims.remove(self.binding.device_id)
                self._claimed = False

    def capabilities(self):
        self._owner_thread()
        if self._status.state != ProviderState.READY or self._caps is None:
            raise ProviderError("NOT_READY", "no current capability snapshot")
        return self._caps

    def initialize(self):
        self._owner_thread()
        if self._status.state == ProviderState.READY:
            return self.capabilities()
        if self._claimed:
            raise ProviderError("OWNERSHIP_UNCERTAIN", "release explicitly or terminate owner process")
        self._set_status(ProviderState.INITIALIZING, False)
        try:
            backend = _backend(self._loader)
            inventory = _enumerate(backend)
            match = next(((pos, device) for pos, device in enumerate(inventory)
                          if device.device_id == self.binding.device_id), None)
            if match is None:
                raise ProviderError("DEVICE_NOT_FOUND", "configured physical device ID not discovered")
            pos, device = match
            self._claim()
        except ProviderError as exc:
            state = (ProviderState.UNAVAILABLE if exc.code in
                     ("DEVICE_NOT_FOUND", "DEPENDENCY_UNAVAILABLE") else ProviderState.ERROR)
            self._set_status(state, False, exc)
            raise
        try:
            self._camera = backend(pos)
        except BaseException as exc:
            # The native constructor may have acquired before it failed.
            # No handle to close: fail closed until process exit.
            error = ProviderError("OPEN_FAILED", _error_detail(exc))
            self._set_status(ProviderState.ERROR, None, error)
            if not isinstance(exc, Exception):
                raise
            raise error from exc
        try:
            if getattr(self._camera.camera, "id", None) != device.device_id:
                raise ProviderError("DEVICE_MISMATCH", "opened native ID differs from binding")
            self._caps = _capabilities(device, self._camera)
        except BaseException as exc:
            failure = exc if isinstance(exc, ProviderError) else ProviderError(
                "CAPABILITY_FAILED", _error_detail(exc))
            try:
                self.release()
            except ProviderError as close_error:
                raise close_error from exc
            self._set_status(ProviderState.ERROR, False, failure)
            if not isinstance(exc, Exception):
                raise
            raise failure from (exc if failure is not exc else None)
        self._set_status(ProviderState.READY, True)
        return self._caps

    def release(self):
        self._owner_thread()
        self._caps = None
        if self._camera is None:
            if self._claimed:
                raise ProviderError("OWNERSHIP_UNCERTAIN", "constructor outcome unknown; terminate owner")
            return
        self._set_status(ProviderState.STOPPING, True)
        try:
            self._camera.close()
        except BaseException as exc:
            error = ProviderError("RELEASE_FAILED", _error_detail(exc))
            self._set_status(ProviderState.ERROR, None, error)
            if not isinstance(exc, Exception):
                raise
            raise error from exc
        self._camera = None
        self._unclaim()
        self._set_status(ProviderState.UNAVAILABLE, False)
