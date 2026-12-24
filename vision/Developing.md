# Vision — development handover

## 24 December 2026 · V05.C.1

Owner approved universal provider and native Picamera2 adapter. C.1 code
implemented; executor 25/25 provider tests and 74/74 storage regression
tests PASS (Python 3.13.5). No native stack in executor: explicit
DEPENDENCY_UNAVAILABLE observed in discovery CLI. No hardware evidence
yet. Target Pi inventory supplied previously: system Python 3.13.5,
Picamera2 0.3.39, libcamera 0.8.0; dependencies absent in Web venv.
Storage B.1–B.4 accepted in isolated scope; see [Storage handover](../storage/Developing.md).

- [Provider contract](provider.py): immutable logical binding (camera ID,
  provider ID, exact physical device ID), discovery, capabilities,
  initialize, status, release. No native imports, authorization, transport,
  motion, storage, media or camera-model branch in the contract.
  READY means acquired and capability snapshot obtained; capture_ready is
  always false in C.1. Timestamp is wall-clock epoch ns of state observation,
  not a frame timestamp nor continuous physical health.
- [Picamera2 adapter](providers/picamera2.py): lazy native import on system
  Python, discovery without acquire. Use exact Id from fresh ordered native
  inventory, resolve current public list position (not internal Num),
  then verify the opened libcamera camera.id before reading capabilities.
  No fallback by model or enumeration index. If topology changes between
  enumeration and native open, reject mismatch and close without streaming.
  Native acquire arbitrates cross-process ownership; process-local claim by
  physical ID and owner-thread check prevent duplicate local attempts.
  One owner retains handle until explicit release. Repeated initialize when
  READY returns snapshot, without reopening.
- Capability snapshot: native sensor resolution, advertised sensor modes
  (opaque format, resolution, bit depth, advertised max FPS and exposure
  limits where supplied), generic named controls relevant to focus,
  exposure/gain, white balance, sharpness and noise reduction, units where
  known, min/max/default when representable. Raw/AF flags are advertisement,
  not qualified capture/AF success. Missing or unsupported values are None,
  not invented zero; generic interface permits additional adapter controls.
  Picamera2 sensor_modes introspection may reconfigure stopped modes; ranges
  are explicitly probe-only, must be reread for the actual capture
  configuration in C.2. No start, AF command, photograph, preview or file.
- Failure states: dependency/missing binding distinguished from enumeration,
  open, identity, capability or cleanup failure. On an uncertain native
  constructor or close error, retain local claim and report ownership
  unknown; no automatic reopen, explicit release if handle available or
  owner process exit. Native synchronous calls not hard deadline-bounded;
  isolated probe uses shell timeout, future worker supervisor owns recovery.
  Existing PipeWire/WirePlumber descriptors are not proof of acquisition
  conflict; do not stop/modify them without demonstrated conflict and
  approval.
- Reference: [Raspberry Pi Picamera2 manual](https://pip-assets.raspberrypi.com/categories/652-raspberry-pi-camera-module-2/documents/RP-008156-DS-7-picamera2-manual.pdf)
  and [upstream implementation](https://github.com/raspberrypi/picamera2/blob/main/picamera2/picamera2.py)
  for ordered global_camera_info, native acquire/release and sensor_modes
  configure behaviour. Upstream main reviewed, not proof of installed
  0.3.39 build behaviour; verify actual target.

## Target check

From repository root, ordinary Pi user, only the previously approved CSI
CAM01 physically connected:

```sh
/usr/bin/python3 -B -m unittest discover -s tests -p 'test_camera_provider.py' -v
/usr/bin/python3 -B -m unittest discover -s tests -p 'test_storage_*.py' -v
timeout --kill-after=5s 30s /usr/bin/python3 -B -m vision.probe list
```

Review exact physical Id from list (no auto-selection). Then explicitly
bind that verified CAM01 Id for two sequential acquire/capability/release
cycles; replace the placeholder with the exact reported Id:

```sh
timeout --kill-after=5s 30s /usr/bin/python3 -B -m vision.probe owner --device-id '<verified CAM01 Id>' --cycles 2
```

Expected DISCOVERY_OK, OWNER_PROBE_PASS, same physical Id both cycles,
READY owns_device=true, capture_ready=false; UNAVAILABLE owns_device=false
after release. No proof of hardware until owner returns output. On error
record exact diagnostic, stop further opening attempts; do not modify OS,
services or other camera nodes to force it.

Next: target C.1 acceptance, then agree C.2 Camera Manager/real single
capture through Storage Service (explicit configuration, per-frame AF,
metadata and full-resolution working DNG, durable ACK), independent
system-Python worker and existing narrow authorization boundary later in
V05.D. V06 preview, V07 Registry and V08 integrated acceptance not started.
No operational service or System Command Hub policy changes. V09 remains
gated by V08 and separate approval.
