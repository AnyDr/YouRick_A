"""Native CSI adapter; only this module knows Picamera2 and libcamera details."""

import importlib
import io
import math
from collections.abc import Mapping
from threading import Lock, current_thread
import time
from uuid import uuid4

from vision.provider import (CameraBinding, CameraCapabilities, CameraStatus,
                             CapturedFrame, ControlCapability, DeviceInfo, ProviderError,
                             ProviderState, SensorMode, PreviewFrame, PreviewSnapshot, PreviewState,
                             PREVIEW_SIZE, PREVIEW_FPS, PREVIEW_MAX_BYTES, PREVIEW_WAIT_S)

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


class _BoundedOutput(io.BytesIO):
    """Bound the returned encoded bytes; native codec scratch is separate."""

    def __init__(self, limit, *, description="encoded original exceeds reservation"):
        super().__init__()
        self.limit = limit
        self.description = description

    def write(self, data):
        if self.tell() + len(data) > self.limit:
            raise ValueError(self.description)
        return super().write(data)

    def truncate(self, size=None):
        if (self.tell() if size is None else size) > self.limit:
            raise ValueError(self.description)
        return super().truncate(size)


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
        self._stream_started = False
        self._configured = None
        self._focused = False
        self._preview_lock = Lock()
        self._preview = PreviewSnapshot()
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

    def _set_status(self, state, owned, error=None, *, capture_ready=False):
        self._status = CameraStatus(self.binding, state, owned, capture_ready, time.time_ns(),
                                    error.code if error else None, error.detail if error else None,
                                    time.monotonic_ns(), self._caps.device.model if self._caps else None)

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
        self._set_preview(PreviewSnapshot(PreviewState.STOPPING if self._camera is not None
                                          else PreviewState.STOPPED))
        self._caps = None
        self._configured = None
        self._focused = False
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
            self._set_preview(PreviewSnapshot(PreviewState.ERROR, error_code=error.code, detail=error.detail))
            if not isinstance(exc, Exception):
                raise
            raise error from exc
        self._camera = None
        self._stream_started = False
        self._unclaim()
        self._set_status(ProviderState.UNAVAILABLE, False)
        self._set_preview(PreviewSnapshot())

    def _capture_error(self, code, exc):
        error = ProviderError(code, _error_detail(exc))
        self._focused = False
        self._set_status(ProviderState.ERROR, True, error)
        return error

    def configure(self, profile):
        self._owner_thread()
        if self.preview_snapshot().state in (PreviewState.STARTING, PreviewState.STREAMING):
            raise ProviderError("PREVIEW_ACTIVE", "stop preview explicitly before still configuration")
        caps = self.capabilities()
        self._focused = False
        self._configured = None
        self._set_status(ProviderState.BUSY, True)
        try:
            if self._stream_started:
                self._camera.stop()
                self._stream_started = False
            modes = [m for m in caps.sensor_modes if m.resolution == profile.resolution
                     and m.bit_depth is not None]
            if not modes or not caps.autofocus_advertised:
                raise ValueError("requested raw resolution or autofocus unsupported")
            depth = max(m.bit_depth for m in modes)
            # Select by sensor geometry/depth, not a hardcoded Bayer string.
            config = self._camera.create_still_configuration(
                main={"size": (640, 480), "format": "YUV420"},
                raw={"size": profile.resolution},
                sensor={"output_size": profile.resolution, "bit_depth": depth},
                buffer_count=3, queue=False, display=None)
            self._camera.configure(config)
            actual = self._camera.camera_configuration()
            raw = actual.get("raw")
            sensor = actual.get("sensor")
            if (not raw or _size(raw.get("size")) != profile.resolution
                    or not raw.get("format") or not sensor
                    or _size(sensor.get("output_size")) != profile.resolution
                    or sensor.get("bit_depth") != depth):
                raise ValueError("negotiated raw/sensor configuration differs from intent")
            limits = self._camera.camera_controls
            commanded = {"AeEnable": False, "AwbEnable": profile.colour_gains is None,
                         "ExposureTime": profile.exposure_us,
                         "AnalogueGain": profile.analogue_gain}
            if profile.colour_gains is not None:
                commanded["ColourGains"] = profile.colour_gains
            # Avoid blindly applying invalid probe defaults / long frame times.
            lo, hi, _ = limits["FrameDurationLimits"]
            duration = max(lo, profile.exposure_us + 10000)
            if duration > min(hi, 200000):
                raise ValueError("frame duration outside isolated bench budget")
            commanded["FrameDurationLimits"] = (duration, duration)
            for name, value in commanded.items():
                lo, hi, _ = limits[name]
                values = value if isinstance(value, tuple) else (value,)
                lower = lo if isinstance(lo, (tuple, list)) else (lo,) * len(values)
                upper = hi if isinstance(hi, (tuple, list)) else (hi,) * len(values)
                if (len(lower) != len(values) or len(upper) != len(values)
                        or not all(a <= v <= b for a, v, b in zip(lower, values, upper))):
                    raise ValueError(f"{name} outside configured control range")
            self._camera.set_controls(commanded)
            self._camera.start()
            self._stream_started = True
            self._configured = {"resolution": list(profile.resolution), "sensor_bit_depth": depth,
                                "native_raw_format": str(raw["format"]),
                                "controls_sent": {k: _scalar(v) for k, v in commanded.items()}}
            self._set_status(ProviderState.READY, True)
            return self._configured
        except Exception as exc:
            raise self._capture_error("CONFIGURE_FAILED", exc) from exc

    def autofocus(self, timeout_s):
        self._owner_thread()
        if self._status.state != ProviderState.READY or self._configured is None:
            raise ProviderError("NOT_CONFIGURED", "configure before autofocus")
        self._focused = False
        self._set_status(ProviderState.BUSY, True)
        try:
            job = self._camera.autofocus_cycle(wait=False)
            focused = self._camera.wait(job, timeout=timeout_s)
            if focused is not True and focused is not False:
                raise ValueError("autofocus outcome not confirmed")
        except Exception as exc:
            # Timed-out native jobs may still be pending; no further capture
            # or reconfiguration until explicit owner release.
            raise self._capture_error("AF_FAILED", exc) from exc
        if focused is False:
            # Native wait completed with an explicit negative result, not a
            # live job that might still own the ISP. No exposure is permitted.
            error = ProviderError("AF_NOT_CONFIRMED", "autofocus settled without confirmed focus")
            self._set_status(ProviderState.READY, True, error)
            raise error
        self._focused = True
        self._set_status(ProviderState.READY, True, capture_ready=True)

    def capture(self, timeout_s, max_bytes):
        self._owner_thread()
        if not self._focused or not self._status.capture_ready:
            raise ProviderError("NOT_CAPTURE_READY", "successful fresh autofocus required")
        self._focused = False
        self._set_status(ProviderState.BUSY, True)
        request = None
        frame = None
        try:
            # flush=True fences exposure start after the AF/authority check,
            # even with queue=False. A timeout is not a cancellation.
            job = self._camera.capture_request(wait=False, flush=True)
            request = self._camera.wait(job, timeout=timeout_s)
            acquired_ns = time.time_ns()
            native = request.get_metadata()
            metadata = {key: _scalar(native.get(name)) for key, name in (
                ("sensor_timestamp_ns", "SensorTimestamp"), ("exposure_us", "ExposureTime"),
                ("analogue_gain", "AnalogueGain"), ("digital_gain", "DigitalGain"),
                ("colour_gains", "ColourGains"), ("colour_temperature_k", "ColourTemperature"),
                ("lens_position_dioptre", "LensPosition"), ("native_af_state", "AfState"),
                ("focus_fom", "FocusFoM"), ("frame_duration_us", "FrameDuration"),
                ("estimated_lux", "Lux"))}
            metadata["af_focused"] = (metadata["native_af_state"] == 2
                                      if metadata["native_af_state"] is not None else None)
            metadata["sensor_clock"] = "LIBCAMERA_BOOT_RELATIVE_NS"
            metadata["validity"] = {key: ("OBSERVED" if value is not None else "UNAVAILABLE")
                                    for key, value in metadata.items() if key != "sensor_clock"}
            start = time.perf_counter_ns()
            with _BoundedOutput(max_bytes) as output:
                request.save_dng(output)
                if not 0 < output.getbuffer().nbytes <= max_bytes:
                    raise ValueError("encoded original empty or above reservation")
                payload = output.getvalue()
            if payload[:4] not in (b"II*\x00", b"MM\x00*"):
                raise ValueError("native encoder did not return TIFF/DNG header")
            frame = CapturedFrame("dng", payload, metadata, acquired_ns,
                                  (time.perf_counter_ns() - start) / 1e6)
        except Exception as exc:
            raise self._capture_error("CAPTURE_UNCERTAIN", exc) from exc
        finally:
            if request is not None:
                try:
                    request.release()
                except Exception as exc:
                    error = self._capture_error("REQUEST_RELEASE_FAILED", exc)
                    if frame is None:
                        raise error from exc
                    # Keep an already encoded original even if cleanup failed.
        if self._status.state != ProviderState.ERROR:
            self._set_status(ProviderState.READY, True)
        return frame

    def preview_snapshot(self):
        with self._preview_lock:
            return self._preview

    def _set_preview(self, snapshot):
        with self._preview_lock:
            self._preview = snapshot

    def _preview_error(self, code, exc):
        prior = self.preview_snapshot()
        error = self._capture_error(code, exc)
        self._set_preview(PreviewSnapshot(PreviewState.ERROR, prior.generation,
                                          frames_published=prior.frames_published,
                                          frames_replaced=prior.frames_replaced,
                                          error_code=error.code, detail=error.detail))
        return error

    def start_preview(self):
        self._owner_thread()
        self.capabilities()
        if self._stream_started or self._configured is not None:
            raise ProviderError("STREAM_ACTIVE", "release still stream or stop preview first")
        generation = str(uuid4())
        self._set_preview(PreviewSnapshot(PreviewState.STARTING, generation))
        self._set_status(ProviderState.BUSY, True)
        try:
            duration = 1_000_000 // PREVIEW_FPS
            controls = {"AeEnable": True, "AwbEnable": True, "AfMode": 2,
                        "FrameDurationLimits": (duration, duration)}
            config = self._camera.create_video_configuration(
                main={"size": PREVIEW_SIZE, "format": "BGR888"}, raw=None,
                buffer_count=3, queue=False, display=None, encode=None,
                controls=controls)
            self._camera.configure(config)
            actual = self._camera.camera_configuration()
            main = actual.get("main") or {}
            if (_size(main.get("size")) != PREVIEW_SIZE or main.get("format") != "BGR888"
                    or actual.get("raw") is not None or actual.get("lores") is not None
                    or actual.get("queue") is not False or actual.get("buffer_count") != 3):
                raise ValueError("negotiated preview configuration differs from intent")
            limits = self._camera.camera_controls
            for name, value in controls.items():
                lo, hi, _ = limits[name]
                values = value if isinstance(value, tuple) else (value,)
                if not all(lo <= v <= hi for v in values):
                    raise ValueError(f"{name} outside configured control range")
            self._camera.set_controls(controls)
            self._camera.start()
            self._stream_started = True
        except BaseException as exc:
            error = self._preview_error("PREVIEW_START_FAILED", exc)
            if not isinstance(exc, Exception):
                raise
            raise error from exc
        self._set_status(ProviderState.READY, True)
        self._set_preview(PreviewSnapshot(PreviewState.STREAMING, generation))

    def poll_preview(self):
        self._owner_thread()
        prior = self.preview_snapshot()
        if prior.state != PreviewState.STREAMING or self._status.state != ProviderState.READY:
            raise ProviderError("PREVIEW_NOT_ACTIVE", "start preview explicitly")
        self._set_status(ProviderState.BUSY, True)
        code = "PREVIEW_FRAME_FAILED"
        try:
            # queue=False: await current/new request, not a cached backlog.
            job = self._camera.capture_request(wait=False, flush=False)
            request = self._camera.wait(job, timeout=PREVIEW_WAIT_S)
            try:
                acquired = time.monotonic_ns()
                sensor_ns = _positive_int(request.get_metadata().get("SensorTimestamp"))
                with _BoundedOutput(PREVIEW_MAX_BYTES, description="preview JPEG exceeds limit") as output:
                    request.save("main", output, format="jpeg")
                    payload = output.getvalue()
                if not payload.startswith(b"\xff\xd8") or not payload.endswith(b"\xff\xd9"):
                    raise ValueError("native encoder did not return JPEG")
            finally:
                try:
                    request.release()
                except BaseException:
                    code = "PREVIEW_REQUEST_RELEASE_FAILED"
                    raise
        except BaseException as exc:
            error = self._preview_error(code, exc)
            if not isinstance(exc, Exception):
                raise
            raise error from exc
        frame = PreviewFrame(prior.generation, prior.frames_published + 1, PREVIEW_SIZE,
                             payload, acquired, time.monotonic_ns(), sensor_ns)
        self._set_preview(PreviewSnapshot(PreviewState.STREAMING, prior.generation, frame,
                                          frame.sequence, prior.frames_replaced + int(prior.frame is not None)))
        self._set_status(ProviderState.READY, True)
        return frame

    def stop_preview(self):
        self._owner_thread()
        prior = self.preview_snapshot()
        if prior.state == PreviewState.STOPPED:
            return
        if prior.state != PreviewState.STREAMING or self._status.state != ProviderState.READY:
            raise ProviderError("PREVIEW_STOP_UNSAFE", "release owner explicitly")
        # Invalidate the slot before potentially blocking native stop.
        self._set_preview(PreviewSnapshot(PreviewState.STOPPING, prior.generation,
                                          frames_published=prior.frames_published,
                                          frames_replaced=prior.frames_replaced))
        self._set_status(ProviderState.STOPPING, True)
        try:
            self._camera.stop()
            self._stream_started = False
        except BaseException as exc:
            error = self._preview_error("PREVIEW_STOP_FAILED", exc)
            if not isinstance(exc, Exception):
                raise
            raise error from exc
        self._set_status(ProviderState.READY, True)
        self._set_preview(PreviewSnapshot())

    def resume_preview_after_capture(self):
        """Explicit same-owner transition after a safely settled capture/cancel."""
        self._owner_thread()
        if (self._status.state != ProviderState.READY or self._status.owns_device is not True
                or self.preview_snapshot().state != PreviewState.STOPPED):
            raise ProviderError("PREVIEW_RESUME_UNSAFE", "settled ready owner and empty slot required")
        self._focused = False
        self._set_status(ProviderState.BUSY, True)
        try:
            if self._stream_started:
                if self._configured is None:
                    raise ValueError("unexpected stream without still configuration")
                self._camera.stop()
                self._stream_started = False
            self._configured = None
        except BaseException as exc:
            error = self._preview_error("PREVIEW_RESUME_STOP_FAILED", exc)
            if not isinstance(exc, Exception):
                raise
            raise error from exc
        self._set_status(ProviderState.READY, True)
        self.start_preview()
