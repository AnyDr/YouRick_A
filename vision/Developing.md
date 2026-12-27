# Vision — development handover

## Current operational checkpoint — 27 December 2026

R04.E installed Registry 10/Command 6 config; current source Command 7. Three operational profiles (L05_AUTO, L09_FAST, L09B_QUALITY), shared Pi-owned persistent revision; owner reported function accepted. Actual CAM01 capture and Viewer quality accepted, Android preview works; Safari remains deferred. No five-camera or per-profile quality/latency claim. Next software Mission/Storage; multi-camera and optical tests hardware-dependent. [Plan](../docs/Build_Development/EngineeringAudit.md).

Earlier checkpoints below are historical evidence; follow the current canonical plan for new work.

## 27 December 2026 · R03.B C6.2 / bounded C7 accepted

Owner-reported `=== C6.2 / C7 ACCEPTANCE PASS ===` at `dc5d2a1`. The fail-fast deployment/acceptance sequence installed Registry 9 and independent supervised CAM01/Storage diagnostic services, checked actual CAM01 preview and independent service stop/restart, Core lifecycle and five-peer SDH projection. Final per-check timing/identity logs were not supplied. No capture admission, physical motion or archive material in this scope. See the [canonical sequence](../docs/Build_Development/05_Vision/DeferredWork.md#c6--configuration-deployment-and-service-identities) for exact evidence limits and outstanding C7 qualification. Next R03.C: qualified actual SCH camera executor/SSM target restrictions and existing independent Storage durable receipt; no direct Web bypass. R04 diagnostic HUD follows.

## 27 December 2026 · R03.A.3 — isolated independent Camera Manager

Source staged for C4/C5 of the [canonical sequence](../docs/Build_Development/05_Vision/DeferredWork.md); operational and target acceptance OPEN. Existing BENCH composition remains explicit until replacement qualifies. No Core, HUD, registry, installed service or physical capture change.

- One CameraManager capture/checkpoint path; optional independent Storage client instead of local Catalogue/Publication. Explicit `--isolated-storage-root ~/yorik-storage-*` on the existing Vision worker, dedicated empty Vision root, CAM01 binding, no implicit capture opt-in, still requires both one-shot authority checkpoints. Separate historical read client on Vision IPC thread; status requires authority_scope in this mode (correlation, not production authentication). Independent camera readiness is not Storage readiness: latest Storage observation timestamp is separate from preview and query timestamps. Storage absence rejects exposure without stopping a healthy preview; native ERROR still fences exposure/preview. No periodic per-terminal Storage polling. Historical read at most two bounded IPC exchanges; actual latency under mixed load remains to measure.
- Sidecar-first durable bounded spool, exact original/metadata Media IDs, SHA-256 and frame identity; Storage remains sole durable owner. Failed/lost reply retains spool; explicit same-intent retry reconciles only the existing reservation, never creates a new exposure. After Vision restart explicit same-ID request can reconcile an exact complete ready pair in a bounded spool scan (max 2048 entries, no archive/startup scan); incomplete/unknown files retained and no new exposure. Already committed receipts recover as history; residual spool after abrupt exit during cleanup requires evidence-aware maintenance, not auto purge. State PENDING_STORAGE is an unsettled owner observation, not proof Storage has not committed. Separate read-only Lookup gives durable historical outcome.
- Existing native AF: explicit completed False -> READY with AF_NOT_CONFIRMED, capture_ready false, cancel only proven unstarted and restore known healthy preview. Timeout/nonboolean result -> ERROR; no blind preview resume/re-exposure. Native synchronous owner calls, bounded rediscovery/missing-device handling, stop escalation, actual stuck-driver and repeated real AF-failure qualification remain open C4/C5/C6/C7. No physical safety authority from this mode.
- Local software verification: 89 Camera (78 prior + 11 integration groups), 118 Storage, 32 Processing, 23 Capture Execution, 18 Authority PASS; real SQLite/files, fake provider and fixture client. Includes lost admission/commit reply, same-ID storage-only recovery after generation change or lost RAM, partial spool/no re-exposure, timeout vs settled AF, history independent of blocked camera. Wire/worker generated-module sources syntax checked; executor does not have protoc/pyzmq/Python Protobuf. No claim of actual native IPC or real CAM01 acceptance. Existing isolated historical evidence remains unchanged.

For the previously agreed combined Pi acceptance (not a separate user run now), generate both typed contracts together from this exact release; run actual isolated IPC tests in each approved runtime. No installation or hardware from these tests:

```bash
GEN="$(mktemp -d)"
protoc -I contracts/ycl/v1 -I contracts/storage/v1 -I contracts/vision/v1 --python_out="$GEN" \\
  contracts/ycl/v1/ycl_transport_v1.proto \\
  contracts/storage/v1/storage_service_v1.proto \\
  contracts/vision/v1/vision_worker_v1.proto
for PY in /usr/bin/python3 "$HOME/.local/venvs/yorik-web/bin/python"; do
  PYTHONPATH="$PWD:$GEN" "$PY" -B tests/accept_storage_service_ipc.py
  for TEST in test_vision_capture_contract.py test_vision_worker.py test_vision_capture_execution_wire.py test_vision_preview.py test_vision_recovery.py; do
    PYTHONPATH="$PWD:$GEN" "$PY" -B -m unittest discover -s tests -p "$TEST" -q
  done
done
```

The new real IPC scenario starts a sacrificial Storage process and fake CAM01 owner, dual authority decisions, exact receipt/independent history, Storage stop with no additional fake exposure, Vision stop without claiming Storage shutdown. It is not a real photo or kill/power-loss qualification. Next C1/C6/C7: freeze actual SDH/status, distinct identities/permissions, verified NVMe volume and producer/supervision contracts, complete outstanding fault/rediscovery and combined acceptance before R03.C. No TD closure or production exposure.


## Historical handover — 26 December 2026 (before R03.A)

The shared Core is accepted for its qualified logical scope at `57401b7`. R03/R04 Vision integration has not started: no real operational camera executor or current iPad video claim. Follow the [consolidated corrective plan](../docs/Build_Development/EngineeringAudit.md): G0/R02.G before R03/R04. CAM01 belongs in System Status Vision modal; MainHUD exclusively CAM05. Real diagnostic photo in segregated storage, full-resolution viewing, no simulated live data or fabricated Mission. Earlier isolated bench evidence remains scope-limited.

## 26 December 2026 · Audit checkpoint

The owner accepted the [critical engineering audit](https://github.com/AnyDr/YouRick_A/blob/a3c42ec2d50b3c9fcd66b2ed9be5b7b86ac83583/docs/Build_Development/05_Vision/Audit.md) and requested the [core-first remediation sequence](https://github.com/AnyDr/YouRick_A/blob/a3c42ec2d50b3c9fcd66b2ed9be5b7b86ac83583/docs/Build_Development/05_Vision/RemediationPlan.md). Future work follows that plan; earlier entries below preserve their isolated verification scope. Next: shared system command/state/mission contract (R01), minimal core and durable Storage boundaries; restricted CAM01 HUD/video/manual photo/real TEST archive and full-resolution tablet viewing follows at R04. V06.B.1 remains open, iPad failure unlocalized, no further camera scaling or MIME change authorized.

## 24 December 2026 · V05.C.1

Owner approved universal provider and native Picamera2 adapter. C.1 code
implemented; executor 25/25 provider tests and 74/74 storage regression
tests PASS (Python 3.13.5). No native stack in executor: explicit
DEPENDENCY_UNAVAILABLE observed in discovery CLI. Owner target discovery
and two-cycle native ownership probe PASS; see results below. Target storage
regression 74/74 PASS (1.735 s); target provider regression 25/25 PASS (0.004 s, owner-reported; local HEAD
output not supplied). Target Pi inventory supplied previously: system Python 3.13.5,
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
  configure behaviour. Upstream main reviewed; actual installed behaviour confirmed within the
  owner-reported discovery/ownership probe scope, not capture.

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
after release. Owner confirmed this outcome below. On error
record exact diagnostic, stop further opening attempts; do not modify OS,
services or other camera nodes to force it.

## Target evidence — 24 December 2026

Owner supplied DISCOVERY_OK (one IMX708) and OWNER_PROBE_PASS for the
prescribed target commands. Logical CAM01 exact native binding:
`/base/axi/pcie@1000120000/rp1/i2c@80000/imx708@1a`.
libcamera 0.8.0+rpt20261104, libpisp 1.8.0, PiSP BCM2712_D0,
CFE /dev/media2 and ISP /dev/media0 (observed, not permanent IDs).
Existing PipeWire/WirePlumber unchanged. Both cycles READY with
owns_device=true, capture_ready=false; release UNAVAILABLE with
owns_device=false. Capability snapshot equal on both cycles; error fields
null. Neither streaming nor capture tested.

| Owner probe | Initialize (ms) | Release (ms) |
|---|---:|---:|
| Cycle 1 | 182.933 | 180.445 |
| Cycle 2 | 43.321 | 180.049 |

Native 4608×2592, 10-bit raw sensor modes advertised:

| Resolution | Advertised format | Advertised max FPS |
|---|---|---:|
| 1536×864 | SRGGB10_CSI2P | 120.13 |
| 2304×1296 | SRGGB10_CSI2P | 56.03 |
| 4608×2592 | SRGGB10_CSI2P | 14.35 |

Mode-specific exposure_limits_us returned null on all modes (no inference).
Probe logs show PiSP negotiated BGGR_PISP_COMP1 RAW output and SBGGR10_1X10
sensor format while enumerating stopped modes. Advertised mode string is not
the effective format of a configured stream; C.2 must verify actual config
and use native DNG encoding/metadata, not assume a Bayer pattern.

| Control (probe snapshot) | Min | Max | Default |
|---|---|---|---|
| AfMode | 0 | 2 | 0 |
| AfTrigger | 0 | 1 | 0 |
| LensPosition (dioptre) | 0 | 15 | 1 |
| AeEnable | false | true | true |
| ExposureTime (us) | 26 | 220416802 | 20000 |
| AnalogueGain | 1.1228070259 | 16 | 1 |
| ExposureValue (EV) | -8 | 8 | 0 |
| AwbEnable | false | true | null |
| AwbMode | 0 | 7 | 0 |
| ColourGains | 0 | 32 | null |
| FrameDurationLimits (us) | 69669 | 220535845 | [33333,33333] |
| Sharpness | 0 | 16 | 1 |
| NoiseReductionMode | 0 | 4 | 0 |

AF/raw advertised true. AnalogueGain and FrameDurationLimits defaults outside
reported probe range: never apply defaults blindly; choose the qualified bench
intent, re-query configured controls, validate and record requested versus
applied settings. Huge advertised max exposure is not an allowed operational
timeout. No claim of actual AF or capture quality.

C.1 accepted; owner approved C.2 after target provider 25/25 PASS (0.004 s).


## V05.C.2 — Single-frame Camera Manager (automated target verification passed)

- `manager.py` is the synchronous, single owning-thread coordinator; zero queued
  captures. `CaptureProvider` extends the model-independent interface with
  resolved profile, configuration, per-frame autofocus and one encoded result.
  Manager has no Picamera2 imports or model branches; a different fake adapter
  returning another raw extension passes the same storage pipeline.
- Persist canonical request, scope, profile, binding and 64 MiB reservation
  before native acquisition. Check caller-provided authority before admission
  and immediately before selected exposure. A confirmed pre-capture failure
  cancels unused admission; uncertainty after native capture dispatch does not.
  Known request cannot start another exposure, even after restart. A committed
  retry re-verifies exact sealed members and returns the original receipt.
- Native adapter selects sensor geometry/depth and checks negotiated raw size,
  sensor and control ranges, not Bayer pattern or probe defaults. Provisional
  L09_BENCH revision 1: native 4608×2592, 50,000 us, gain 1.1228070259,
  manual R/B 2.30/1.35; no physical lighting control. Fixed frame duration
  max(configured minimum, exposure + 10 ms), capped at 200 ms; three buffers,
  640×480 YUV420 auxiliary main stream, no preview/encoder, queue disabled.
  Native 10-bit sensor mode and DNG encoded bit depth are distinct.
- AF job deadline 10 s; selected request deadline 5 s; flush=True fences
  exposure after AF/authority check. Same CompletedRequest supplies metadata
  and native DNG; always attempt native request release. If release fails
  after encoding, preserve original and flag provider ERROR. Native job
  timeout does not imply cancellation; release owner explicitly, no automatic
  next exposure. Native configure, codec, cleanup and filesystem calls are
  synchronous, not hard deadline-bounded. Codec scratch RAM is not capped
  by the bounded encoded output buffer; measure on target.
- One immutable WORKING original + JSON, separate Frame/Media IDs, hashes,
  metadata revision and sealed set; no JPEG or postprocessing. Sidecar
  distinguishes requested, configured controls sent, observed settings,
  metadata availability, boot-relative sensor timestamp and host observation;
  pose/range/lighting unavailable, never invented. COMPLETED means durable
  verified bytes only, not optical quality or a completed inspection point.
  Capture metadata and RAW decode accepted in C.3; optical/field quality still unqualified.
- Same live manager retains one encoded frame in RAM on storage failure and
  blocks another request until explicit identical retry reconciles it.
  Existing partial stages are never overwritten; recovery remains Storage
  Service responsibility. If encoding fails or the process dies before
  durable publication, material may be unavailable; report uncertainty,
  retain reservations and any stages, never re-expose automatically.
  One-shot bench process exits on failure, so volatile data not yet written
  is not guaranteed to survive. No operational worker supervisor/IPC yet.
- `bench_capture.py` is the explicit isolated system-Python runner, not SCH
  or a role authority. It requires a private direct home child named
  yorik-cam01-*; runs existing targeted startup recovery, uses a fixed local
  bench scope, releases camera and attempts clean catalogue shutdown.
  Do not point at the production catalogue. C.3 isolated physical capture scope completed below. No systemd, Web/HUD, motion, lighting, power or network
  changes; no other cameras. V09 remains gated by V08 and separate approval.
- References: [Picamera2 manual](https://pip-assets.raspberrypi.com/categories/652-raspberry-pi-camera-module-2/documents/RP-008156-DS-7-picamera2-manual.pdf)
  (sensor selection, request flush, borrowed buffers, async jobs);
  [native request encoder](https://github.com/raspberrypi/picamera2/blob/main/picamera2/request.py)
  and [native camera API](https://github.com/raspberrypi/picamera2/blob/main/picamera2/picamera2.py).
  Upstream source reviewed; installed 0.3.39 single-frame capture verified in C.3.

Executor system Python 3.13.5: 48/48 camera tests (25 C.1 + 23 C.2) and 74/74 storage regression
PASS; fake native, actual temporary SQLite/filesystem; no physical capture.
Owner-reported target results: camera 48/48 PASS (0.114 s), storage 74/74 PASS (1.651 s). Target C.2 test output did not include local HEAD; C.3 confirmed bf9d5a1 before physical capture. Reproducible regression commands (ordinary user, no actual camera access):

```sh
/usr/bin/python3 -B -m unittest discover -s tests -p 'test_camera_*.py' -q
/usr/bin/python3 -B -m unittest discover -s tests -p 'test_storage_*.py' -q
```



## V05.C.3 — Target CAM01 capture acceptance — 24 December 2026

**PASS within the isolated single-camera scope**, owner-supplied output at
bf9d5a1 (confirmed at C.3.1). Pi 5 system Python 3.13.5, Picamera2 0.3.39,
libcamera 0.8.0+rpt20261104, PiSP BCM2712_D0. Exact CAM01 binding as above.
L09_BENCH revision 1 used for capture settings, but owner confirmed HoneyComb
was OFF for the first photograph. No calibrated illumination/defect target
or optical-quality acceptance. Other cameras, motion and actuation excluded.

### C.3.1 — first frame and durable receipt

DURABLE_CAPTURE, COMPLETED, replay=false; DNG 23,888,608 bytes
(22.78 MiB), JSON 2,236 bytes, common frame id, two distinct media IDs,
revision 1. DNG SHA-256
`6f9ec00fef860ec6d8e58d28db673d3004708f6b0a51b27ac8b438aa27c1b6c1`;
JSON SHA-256
`d5980d68b59a0c17b3958245cb5ae07d1ebe587a173a2fb47c80cf78d08f8e67`.
Native configured RAW BGGR_PISP_COMP1, sensor 4608×2592, 10-bit.
Observed AF Focused (state 2), exposure 49,977 us, analogue gain
1.1228070259, digital 1.0004421, R/B 2.29999995/1.35000002,
frame duration 69,669 us, lens position 1.2486337 dioptres, focus FoM 203,
estimated lux 33.763 (camera estimate), reported CCT 6875 K (not lamp CCT).
Mandatory metadata missing_fields empty; pose/distance/lighting unavailable.
Provider READY/owns=true → UNAVAILABLE/owns=false, zero pending/reserved,
clean shutdown true.

| First capture stage | ms |
|---|---:|
| Admission | 5.459 |
| Prepare | 230.065 |
| AF | 1110.649 |
| Capture including encoding | 589.682 |
| Encoding (included above) | 450.182 |
| Register | 52.736 |
| Publication | 132.990 |
| Verify/commit ACK | 31.604 |
| Wall through ACK | 2169.894 |

### C.3.2 and C.3.3 — integrity and replay

Independent Python SHA-256 / size / SQLite read-only integrity, foreign keys,
frame and media links, sidecar equality PASS. LibRaw open/unpack PASS,
raw and image resolution both 4608×2592, no derivative written. Same request
after process restart: replay=true, original operation/frame/media IDs,
receipt committed_ns and hashes unchanged; provider UNAVAILABLE and
owns=false before and after (no camera initialization logs). SKIPPED_CLEAN
startup recovery 0.022 ms; replay through ACK 27.319 ms (verifies the
requested set, not the entire archive). Zero reservations/pending and clean
shutdown true. Root `/home/yorick/yorik-cam01-JY9LkB` with sibling
.capture.json and .replay.json reports retained outside Git.

### C.3.4 — repeat capture, one owning process

REPEATED_CAPTURE_PASS: five distinct frames, ten independently size/hash
verified files (five DNG, five JSON), zero pending/reserved, owner released,
clean shutdown. Logs show per-capture native reconfiguration, no repeated
device discovery/open. All five capture calls completed the manager's AF
cycle and durable set; no per-frame independent optical/metadata decode in
this repeat run. First call includes cold initialization, subsequent calls
reuse acquired owner with reconfiguration stopped/restarted each time.

| Capture | Wall through ACK ms | Process CPU ms | Prepare ms | AF ms | Capture incl. encode ms | Encode ms | Register ms | Publish ms | ACK ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 2094.21 | 793.01 | 236.29 | 1040.99 | 573.86 | 433.99 | 52.47 | 132.30 | 36.51 |
| 2 | 1813.61 | 584.75 | 34.88 | 1010.73 | 540.44 | 401.12 | 51.59 | 123.23 | 31.01 |
| 3 | 1915.54 | 613.25 | 34.44 | 1083.95 | 568.04 | 425.41 | 52.64 | 122.90 | 31.89 |
| 4 | 1811.24 | 581.92 | 34.85 | 1010.52 | 538.16 | 398.63 | 51.25 | 123.80 | 31.09 |
| 5 | 1881.01 | 582.18 | 36.10 | 1080.23 | 536.24 | 396.87 | 51.40 | 124.20 | 31.12 |

Wall min/median/max 1811.243/1881.013/2094.211 ms; warm owner (2–5)
median 1847.31 ms, preparation 34.44–36.10 ms. Five-call median AF
1040.99 ms and encoding 401.12 ms (included in capture duration);
median register+publish+ACK 206.714 ms. Process CPU time / summed wall
33.16% of one core equivalent for these calls, not system-wide CPU use.
Process peak RSS 23,488→394,080 KiB (384.84 MiB peak), not current working
set or full CMA/ISP/other process memory. Temperature sampled 46.6→49.9 °C,
throttled=0x0 and Web service active both samples; not a concurrent Web
load or sustained thermal qualification. Root
`/home/yorick/yorik-cam01-1WqMm4` and sibling .repeat.jsonl retained.

### Disposition

V05.C isolated single CAM01 acceptance PASS. Six real unique exposures
across the two roots, twelve files independently hash/size verified; one
DNG independently unpacked. Do not extrapolate five sequential shots to
multi-camera/burst performance or claim no memory leak/power-loss safety.
No kill/power-loss or native camera fault injection; C.2 fake tests and
B.3 process-exit tests remain separate evidence. Retain the implementation:
AF dominates measured critical path, encoding next, and storage is not
the dominant cost. Avoid speculative optimization until V08 integrated
preview/inspection measurement. No operational worker service, API,
live preview, field photometric qualification or robot integration yet.
Next V05.D: agree worker IPC and narrow authorization/lease contract, read
media by ID, fence power/network changes before capture, no SCH replacement.

## Owner decision — next subsystem priority, 24 December 2026

After the current CAM01 software slice and V08 integrated acceptance, the
next development priority is **System Command Hub (SCH) and the associated
command/authority layer** defined in chapters 19 and 21. Do not start V09
or extend camera-specific command dispatch into other subsystems first;
V09 still requires separate owner approval. Implement the existing
architecture, not a series of temporary competing command systems.

For V05.D, reuse the existing session/role/Control Lease and agreed
model-independent executor boundary. Any interim bench entry point must
be narrowly scoped, explicitly development-only and replaceable by SCH
without changing Camera Manager, Provider, Storage or media contracts.
Do not implement a general command registry, priority/arbitration,
safety/recovery policy or alternative authority in the camera layer.
Minimize interim code; if a proposed integration requires duplicating
the future SCH's responsibility, pause and agree whether to defer it.
The detailed D.1–D.4 implementation order and transport setup remain
subject to approval; the owner decision is about next development priority.

Owner target dependency audit: both /usr/bin/python3 and the yorik-web
venv report zmq and google.protobuf unavailable; protoc not found on PATH
(no version output). No packages installed, no service config changed.
The intended local ZeroMQ/Protobuf contract remains unchanged; verify
package/runtime compatibility and agree installation before D.1.

## V05.D.1.1 — Local IPC dependency and compatibility verification — 25 December 2026

Owner approved dependency setup and permanent ZeroMQ/Protobuf local transport.
Pi 5 Debian 13.8/aarch64, system Python 3.13.5. APT installed exactly four
new packages, no upgrades/removals: python3-zmq 26.4.0-1,
python3-protobuf, protobuf-compiler and libprotoc32t64 3.21.12-11+deb13u1.
Additional disk use reported 5,328 kB. System runtime reports PyZMQ 26.4.0,
libzmq 4.3.5, Python Protobuf 4.21.12, protoc 3.21.12 (Debian package
version and Python module version differ). Web venv wheel-only dry-run
selected PyZMQ 27.3.0 and Protobuf 7.37.1; installed versions observed in
owner compatibility test, libzmq 4.3.5. Pins added to
[Web requirements](../web/backend/requirements.txt); existing pins unchanged.

Actual local IPC: one generated proto3 Python module (system protoc),
ROUTER on system Python, DEALER on Web venv, private scratch Unix socket,
64 KiB receive bound, 5 s send/receive timeouts, LINGER=0. Both directions
decoded request ID and sequence; optional bool presence checked (absent
request, present true response). SYSTEM_RECEIVE_PASS, WEB_RECEIVE_PASS,
IPC_COMPATIBILITY_PASS. Scratch retained at
`/home/yorick/yorik-ipc-test-3RFAMM`. Web service active at final sample.
No camera access, production socket, service restart or runtime code change.
Owner did not paste pip check or Web regression output: confirm separately
before exposure of new Web behavior. This is a dependency/interoperability
PASS, not transport security, load or production Worker acceptance.

Next: agree D.1.2 minimal YCL transport and typed, versioned schema, then
implement/test. D.1.3 worker integration, D.1.4 transport and restart
acceptance remain separate scope approvals. D.2 read API, D.3 capture
authority/fences and D.4 end-to-end acceptance not yet implemented.

## V05.D.1.2 — minimal permanent YCL transport — 25 Dec 2026

Owner approved D.1.2; implemented in [YCL source handover](../libraries/ycl/Developing.md).
Common typed versioned Protobuf headers and liveness-only messages, private
Unix ROUTER/DEALER, per-peer HWM and bounded frames/timeouts, no automatic
application replay, identity/generation/deadline validation, duplicate bind
fence and no automatic stale socket unlink. No Camera Worker or physical
commands, role policy, Web routes, deployment or SCH replacement.
Executor 13 wire + 6 mocked framing tests PASS on each of two runtime
versions; 3 additional safe transport checks PASS on new runtime; camera
48/48 and storage 74/74 PASS. Native IPC bind blocked by executor EPERM;
full 34 tests on each Pi interpreter and actual cross-runtime target check
pending. Generated code not committed; exact target commands in YCL handover.
Next target D.1.2 verification then D.1.3 agreement; no camera capture.

25 December 2026 target D.1.2 finding: owner reported pip check PASS,
system YCL 32/34 PASS, two clean-rebind/restart errors because libzmq left
the socket pathname. Fixed normal close to remove only its recorded own
socket while still holding endpoint lock, never remove pre-existing
or replaced socket. Four new cleanup regression tests PASS on each
executor runtime; target full 38/38 each and cross-runtime check pending.
Other regressions 48/48 camera and 74/74 storage PASS. See YCL handover.

25 December 2026: owner-reported D.1.2 target retest PASS: system
38/38 (1.046 s), Web 38/38 (1.044 s), WEB_YCL_ROUNDTRIP_PASS and
YCL_CROSS_RUNTIME_PASS. Expected correction 03ed668; local HEAD not
pasted. ERR-002 closed for normal-close/restart generation. Next D.1.3
Camera Worker scope approval; D.1.4 abrupt restart, deployment and full
Web regression remain open.

## V05.D.1.3 — isolated Camera Worker — 25 Dec 2026

Owner approved the read-only worker integration. `vision/worker.py` is
an isolated CLI composition root on system Python. One IPC-owning thread
uses existing LocalRouter; one owner thread constructs Catalogue,
runs existing targeted Recovery, constructs the selected Camera Provider
and CameraManager, and releases/cleans them in order. Native camera
acquisition/discovery is not called, even for status; the manager authority
callback denies every capture and no capture payload exists. Adapter
selection is confined to the CLI composition root; the worker lifecycle
accepts a provider factory.

- Worker states STARTING/READY/ERROR/STOPPING/STOPPED; independent
  storage and camera states, immutable snapshots with host monotonic
  timestamp and camera observation realtime timestamp. Unknown fields
  absent; READY is executor readiness, not camera availability, physical
  readiness or authority. Status is the latest lifecycle observation,
  not a fresh native query or periodic hardware heartbeat.
- Reuse the catalogue writer lock, YCL endpoint lock and existing
  recovery/clean-shutdown implementation. Recovery completes before READY;
  unresolved ADMITTED/SEALED operation or unsettled commit is preserved
  and reports STORAGE_RECONCILIATION_REQUIRED, not READY. No full audit
  or new storage algorithms. No automatic replay.
- Typed [Vision contract](../contracts/vision/v1/vision_worker_v1.proto)
  imports common YCL header/health types; existing HealthClient wire
  envelope is compatible. New VisionClient only requests status.
  Shared YCL header construction/validation factored without a new
  transport. No command, role, lease, arbitration or media API here.
- Isolated private ~/yorik-vision-* root, worker.sock in root, storage
  in private subdirectory; no production catalogue/socket or service.
  SIGINT/SIGTERM request cooperative owner shutdown; keep IPC responsive
  while owner drains, no forced close from another thread. At 10 s report
  shutdown pending and continue waiting (no hardware/I/O hard-deadline
  claim). Faulted owner remains diagnostically visible until local stop.
  Normal exit 0 only for STOPPED and confirmed clean catalogue. Abrupt
  stale endpoint remains fenced and is D.1.4 scope.
- Executor verification: generated both proto schemas with test-only
  protoc 3.21.11; 23/23 worker tests on each runtime (Python 3.13.5
  PyZMQ 27.3.0/Protobuf 7.37.1 and Python 3.12.16 PyZMQ 26.4.0/Protobuf
  4.21.12), both 26/26 available YCL tests (wire/framing/cleanup and three
  safe transport tests), 48/48 camera and 74/74 storage regression PASS.
  Real isolated SQLite and fake/native-lazy provider tests; actual
  executor worker bind refused EPERM before catalogue open, exit 1.
  Actual system/Web worker IPC and remaining 12 YCL native tests per
  runtime require target. No camera exposure, service restart or field
  claim. Target acceptance harness retains two cycle logs outside root.

Target Pi, ordinary user, repository root, no service restart:
```sh
set -e
GEN=$(mktemp -d "$HOME/yorik-vision-gen-XXXXXX")
protoc -I contracts/ycl/v1 -I contracts/vision/v1 --python_out="$GEN" \
  contracts/ycl/v1/ycl_transport_v1.proto contracts/vision/v1/vision_worker_v1.proto
export PYTHONPATH="$PWD:$GEN"
WEBPY="$HOME/.local/venvs/yorik-web/bin/python"
DEVICE='/base/axi/pcie@1000120000/rp1/i2c@80000/imx708@1a'
"$WEBPY" -m pip check
/usr/bin/python3 -B -m unittest discover -s tests -p test_vision_worker.py -q
"$WEBPY" -B -m unittest discover -s tests -p test_vision_worker.py -q
/usr/bin/python3 -B -m unittest discover -s tests -p test_ycl_transport.py -q
"$WEBPY" -B -m unittest discover -s tests -p test_ycl_transport.py -q
/usr/bin/python3 -B -m unittest discover -s tests -p 'test_camera_*.py' -q
/usr/bin/python3 -B -m unittest discover -s tests -p 'test_storage_*.py' -q
/usr/bin/python3 -B tests/accept_vision_worker.py --web-python "$WEBPY" --device-id "$DEVICE"
systemctl is-active yorik-web.service
```

Expect 23 worker tests per runtime, 38 YCL per runtime, 48 camera and 74
storage, VISION_WORKER_TARGET_PASS (two clean shutdowns, STARTUP then
SKIPPED_CLEAN, new generation and stale generation rejected, health
compatible, no camera ownership/acquisition, zero catalogue operations
and media), Web service active at final sample. No Web functional load
or service activation. D.1.4 scope approval after target verification.

### Target acceptance — 25 Dec 2026

Owner verified Pi HEAD 50a7049: pip check PASS, Worker 23/23 in each
runtime (0.061 s each), YCL 38/38 in each (1.044 s each), Camera
48/48 (0.115 s), Storage 74/74 (1.666 s): 244 test executions total.
Reported injected fault messages are expected assertions, not live faults.
VISION_WORKER_TARGET_PASS: two actual processes on system Python, Web
runtime status and compatible liveness PASS. First generation
0041c49a-631b-4b46-8276-a0ee4f15001c STARTUP, second
eac6c385-5ecf-4e03-a12e-f10d0c5c621b SKIPPED_CLEAN; generation fences
PASS, camera_owned=false and capture_ready=false both cycles, two
confirmed clean shutdowns, zero catalogue operations/media. Web service
active at final sample. Fixture/logs retained at
~/yorik-vision-dgv5d72u (cycle logs adjacent). D.1.3 target PASS within
read-only isolated scope; D.1.4 abrupt restart/reconciliation and
resource profiling require scope approval. No native capture, actual
power loss, operational service or full Web functional/load test.

## V05.D.1.4 — explicit stale endpoint recovery and restart acceptance — 25 Dec 2026

Owner approved the isolated restart/recovery scope. Added explicit local
`python -m vision.worker --root <existing private test root> --reconcile-endpoint`.
It validates the existing isolated root without creating storage, does not
accept a device ID, and calls the generic YCL reconciler. Normal worker
startup still refuses a retained endpoint; no implicit removal or restart,
no privileged command, service, camera, motion or SCH policy.

YCL reuses the same endpoint flock for binding and recovery. Recovery
requires the existing valid lock for an existing socket, confirms no
live registration in Linux /proc/net/unix (including ambiguous relative
basenames), checks native Unix connection returns ECONNREFUSED with
250 ms probe timeout and checks the kernel registration again, then
rechecks socket device/inode/ctime and the held lock node. Unknown/active/
changed/non-socket entries are refused; absent path is a no-op, lock file
retained. Cooperative same-UID/same-Linux-namespace contract, not a
defence against a non-cooperating actor racing pathname edits.
No changes to storage or capture algorithms, protobuf or command transport.

- `tests/accept_vision_recovery.py`: isolated actual Worker SIGKILL after
  READY; duplicate owner/live reconciliation refused, established client
  observes bounded transport failure and becomes retired, retained socket
  prevents ordinary bind, explicit reconciliation leaves ACTIVE catalogue
  unchanged, restart uses STARTUP with new generation, Web client confirms
  status and stale-generation rejection; clean exit and zero operations/media.
- Separate synthetic storage fixtures, not a claim of worker crash during
  real capture: a complete published but uncommitted sealed member is
  finalized via existing Recovery; independent file bytes/IDs/receipt,
  reservation and clean subsequent reopen verified. A partial sealed
  staging file remains byte-identical, pending, reserved and without
  receipt; Worker reports STORAGE_RECONCILIATION_REQUIRED, exit 1 and
  ACTIVE marker. No physical exposures or automatic retry.
- Target profiling: process wall-to-first-status and restart, explicit
  reconciliation CLI wall time including process startup, SIGTERM-to-exit,
  3 s idle process CPU (one-core equivalent via /proc ticks), RSS/HWM and
  thread count, 50 sequential warm Web status exchange min/median/max.
  No absolute real-time threshold inferred; status requests have 1 s
  timeout and the established client loss probe has 500 ms timeout.
  Retain three private roots and adjacent per-worker logs.
- Executor: 15/15 stale endpoint policy and 3/3 Vision recovery fixture/CLI
  tests on both previous runtime versions; 26/26 available YCL transport
  and 23/23 Vision Worker tests per runtime (67 each); 48 camera and 74
  storage PASS. Real local SQLite and synthetic fixture bytes checked,
  reserve set to zero solely for fixture tests on small executor tmpfs.
  Actual AF_UNIX creation again denied EPERM on native stale/rebind test;
  4 native reconciliation tests, 12 remaining YCL transport tests per
  runtime and actual process/IPC profiling require Pi. No measured native
  restart/latency/RSS/CPU claim yet.

Target Pi, ordinary user, repository root, no service restart:
```sh
set -e
GEN=$(mktemp -d "$HOME/yorik-vision-gen-XXXXXX")
protoc -I contracts/ycl/v1 -I contracts/vision/v1 --python_out="$GEN" \
  contracts/ycl/v1/ycl_transport_v1.proto contracts/vision/v1/vision_worker_v1.proto
export PYTHONPATH="$PWD:$GEN"
WEBPY="$HOME/.local/venvs/yorik-web/bin/python"
DEVICE='/base/axi/pcie@1000120000/rp1/i2c@80000/imx708@1a'
systemctl is-active yorik-web.service
/usr/bin/python3 -B -m unittest discover -s tests -p 'test_ycl_*.py' -q
"$WEBPY" -B -m unittest discover -s tests -p 'test_ycl_*.py' -q
/usr/bin/python3 -B -m unittest discover -s tests -p 'test_vision_*.py' -q
"$WEBPY" -B -m unittest discover -s tests -p 'test_vision_*.py' -q
/usr/bin/python3 -B -m unittest discover -s tests -p 'test_camera_*.py' -q
/usr/bin/python3 -B -m unittest discover -s tests -p 'test_storage_*.py' -q
/usr/bin/python3 -B tests/accept_vision_recovery.py --web-python "$WEBPY" --device-id "$DEVICE"
systemctl is-active yorik-web.service
```

Expect 57 YCL tests and 26 Vision tests per runtime, 48 camera, 74 storage
(288 test executions), VISION_RECOVERY_TARGET_PASS with raw timing/resource
summary and Web active at both samples. No production service activation,
power-loss or live capture test. D.2 scope approval after target acceptance.

### D.1.4 target acceptance — 25 Dec 2026

Owner supplied target HEAD 985e5a7 and VISION_RECOVERY_TARGET_PASS.
YCL 57/57 in system/Web runtimes (1.065/1.064 s), Vision 26/26
(0.470/0.486 s), camera 48/48 (0.114 s), storage 74/74 (1.662 s):
288 test executions PASS; injected faults expected. Web active at both
samples.

| Measurement | Pi result |
|---|---:|
| Initial process-to-READY | 184.850 ms |
| Restart process-to-READY | 163.206 ms |
| Explicit reconciliation CLI | 151.844 ms |
| Clean shutdown after restart | 163.643 ms |
| Established client loss detection | SEND_TIMEOUT, 500.899 ms |
| Idle CPU (3.001 s sample) | 10 ms / 0.333% of one core |
| Idle RSS / HWM | 34,816 / 34,816 KiB (34 MiB) |
| Worker OS threads | 4 |
| 50 Web status RTT min / median / max | 0.149942 / 0.160145 / 0.276940 ms |

Actual read-only worker SIGKILL, prior client retired, duplicate owner,
live reconciliation and stale bind refused, absent reconcile no-op;
new generation 57951ccb-80fb-4eb4-97a0-5f0fce685bf8 replaced
fb1efe9e-2465-4fdf-bde5-a4270095d304, stale rejected, zero operations/media.
Separate complete sealed synthetic fixture: 163,840 B checked, COMMITTED,
receipt retained across subsequent clean reopen, zero reserved,
RECONCILED_SET=1/VERIFIED=1, CLEAN_SHUTDOWN; ready/stop/reopen
184.189/163.597/163.073 ms. Partial fixture: expected 163,840 B, 1024 B
prefix retained and checked, SEALED, no receipt, 327,680 B reserved,
ACTIVE, CORRUPT=1/INCOMPLETE_SET=1/STAGE_PRESENT=1; fault status/stop
184.163/163.612 ms. Retained roots ~/yorik-vision-nneksma5,
~/yorik-vision-u3404889 and ~/yorik-vision-l8jtw3hy plus adjacent logs.
D.1.4 PASS and V05.D.1 complete within isolated read-only scope.
No physical power loss/camera capture, sustained load, operational service
or full Web functional acceptance; 3 s idle and 50 serial local status
requests are short samples, not performance guarantees. Next V05.D.2
Authorized Media API scope approval.

## V05.D.2.1 — Storage Read Interface — 25 Dec 2026

Owner approved the storage-only Media ID interface. Implemented
[MediaReader](../storage/reader.py); see [Storage handover](../storage/Developing.md)
for contract, tests and Pi commands. Direct short read-only SQLite access
to existing durable records (no new database, writer lock or schema change),
bounded positional reads of pinned verified media; settled seal/receipt,
latest metadata and immutable capture context separate. Recorded SHA and
availability historical; no rehash of all media or implicit audit.
Executor 30/30 new reader per Python 3.13.5/3.12.16, 104/104 storage total
and 48/48 camera PASS; simulated-camera acceptance harness smoke PASS,
actual existing CAM01 C.3 DNG/JSON read via Web venv pending. No new
exposure, Worker, Web endpoints, roles, authorization or UI changed.
Future D.2.2 Media Gateway must authorize the exact record before bytes
and revalidate session during transfer. Observer current Mission only
(approved), no bench access; server current Mission source not yet
implemented, remain deny-by-default rather than trust local HUD state.
D.2.2 scope approval after D.2.1 target acceptance.

25 Dec target follow-up: D.2.1 PASS at 635ed98 (owner-reported 182 test
executions, STORAGE_READ_TARGET_PASS). Existing CAM01 DNG/JSON independently
hashed, capture context matches, logical catalogue and CLEAN_SHUTDOWN
unchanged, Web active before/after. Local single-file elapsed through hash
23.622287/2.909522 ms respectively. No camera, HTTP, authorization, cold-cache
or concurrent-load qualification. Full evidence in [Storage handover](../storage/Developing.md).
Next V05.D.2.2 Media Gateway scope approval.


## V05.D.2.2 — Authorized Media Gateway — 25 Dec 2026

Owner-approved read-only API implemented in the existing Web Backend.
See [Web handover](../web/Developing.md) for wire contract and tests.
No camera acquisition, mutation, command authority, new service, packages,
UI or shared storage configuration change. D.2.3 integrated read acceptance
remains separate. Existing bench files are not implicitly exposed.

### Temporary integration register (owner request)

Keep these stable IDs OPEN until the named replacement and regression tests
are accepted. Do not remove fail-closed checks just to enable a feature.
The register identifies the actual source boundaries, not speculative
parallel services. SCH and Command/Authority layer are next after V08;
before V09 or broader hardware integration. Some entries are earlier
bench-only restrictions, not defects in the durable storage or YCL design.

| ID | Exact location / present temporary behavior | Replacement / closure gate |
|---|---|---|
| VISION-DEBT-01 | `web/backend/app/sessions/permissions.py`: `observer_rest_allowed()` excludes Media API; `media_record_allowed()` denies Observer; `web/backend/app/main.py`: `preview_guard()`; `web/backend/app/gateways/media_gateway.py`: `MediaGateway.deliver()` checks exact session/record. No server-owned current Mission exists. | Authoritative Mission Lifecycle current ID + record scope, including past captures of the same Mission; Observer metadata/authorized display only, no BENCH/other Mission/original downloads. Revalidate at transfer; tests for Mission transition and session revocation. Keep authorization in existing session permission boundary, not SCH duplicate or UI-provided Mission ID. |
| VISION-DEBT-02 | `web/backend/app/main.py`: `media_gateway = MediaGateway(os.environ.get("YORIK_MEDIA_ROOT"))`; `web/backend/app/gateways/media_gateway.py`: `MediaGateway.__init__()`, `_get_reader()`. `main.py`: `capture_gateway = CaptureGateway(..., media_root=...)`; `web/backend/app/gateways/capture_gateway.py`: `CaptureGateway.__init__()` requires the isolated worker socket and same sibling `storage`. Explicit optional private local root, no default/bench auto-discovery. | Shared deployment Storage Service root configuration and readiness/ownership contract; same MediaReader/catalogue, not copied archive or extra service. Remove/migrate interim environment binding if superseded. No production activation until agreed. |
| VISION-DEBT-03 | `web/backend/app/gateways/media_gateway.py`: `MediaGateway.deliver()` returns DATA_UNAVAILABLE/404 for thumbnail/playback (and CACHE as original). No authoritative derivative/recording link yet. | V05.E/V06 and recording design: explicit catalogue association, verified compatible output, same access checks, no on-read processing or filename guesses. Tests for missing/available derivative and playback seek. |
| VISION-DEBT-04 | `vision/bench_capture.py`: `BENCH_SCOPE`, `L09`, `bench_root()`, `run()` injects bench-only lambda scope equality. | Retain only as explicitly isolated diagnostic tool (not production capture authority); operational entry via SCH/approved executor and real profile/mission scope. Verify bench root never serves operational authority. |
| VISION-DEBT-05 | `vision/worker.py`: `CameraWorker.__init__(capture_profile=None)`, `run()` diagnostic deny-all branch and isolated injected-profile branch; `vision/capture_execution.py`: `CaptureExecution.start()/checkpoint()/decide()/run()` and `vision/worker_protocol.py`: `respond_vision()` / `VisionClient.capture()` trusted local handoff. `vision/manager.py`: `_authority()` explicit checkpoints. D.3.3: `web/backend/app/gateways/capture_gateway.py`: `VisionBridge`, `CaptureGateway.submit()`, `_run()`, `query()`, `close()`; `web/backend/app/sessions/control.py`: `ControlConnections.serve()` (`control.request`/`control.receipt`); `web/backend/app/main.py`: composition and `capture_status()`. | D.3 isolated approved narrow executor, then SCH authoritative command/authority integration; no independent lease, arbitration or command registry. Revalidate at both execution checkpoints; historical receipt observation does not replay publication or authorize capture. D.3.3 existing Backend authority implemented, target qualification pending; D.3.4 isolated hardware composition; SCH prioritized after V08. Replace the exact Preview admission/revalidation and worker handoff with SCH rather than retaining parallel authority. Never change deny-all to unconditional allow. |
| VISION-DEBT-06 | `vision/manager.py`: `CameraManager.parameters()` admission parameters use BENCH; `_save()` hardcodes BENCH, mission_id null and pose/distance/lighting UNAVAILABLE. | Capture scope/context from authoritative Mission/telemetry at acquisition, validity/timestamps preserved; BENCH stays explicitly separate. No fake live data or rewriting existing evidence. |
| VISION-DEBT-07 | `web/backend/app/sessions/maintenance.py`: `DeveloperMaintenance.__init__()`, `enabled()`, `authorized()`, `power()` / `_execute()` isolated opt-in `YORIK_PREVIEW_ISOLATED_POWER`; D.3.3 `CaptureGateway.conflict_probe()`/`conflict_current()`, `web/backend/app/sessions/network_management.py`: `NetworkManagement.action()`, `capture_local_idle()`, `capture_probe()`, `capture_network_observation()` and `_switch_handoff_ns`; `main.py` optional composition and power-pending callback. [scoped policy](../deployment/polkit/49-yorik-isolated-power.rules). | Existing owner exception only isolated Pi + single CSI CAM01. Before further hardware integration disable local opt-in, remove installed scoped policy and restart HUD as agreed; replace with full SCH/SSM shutdown coordination, capture/write/lease/recovery fencing. No conflicting power or new network switch during pending/active/unsettled/unknown capture in the explicitly enabled context. Migrate these exact temporary checks to SCH/SSM; remove Preview-specific systemd observation and handoff marker once authoritative transaction state is available. Preserve normal network confirmation/rollback. Not modified by D.2.2. |

Update this register on each affected implementation block. Record exact
commit and acceptance evidence when closing an item; retain IDs. Stable
Camera Provider, Storage Reader, Catalogue, YCL and session lifecycle are
reusable infrastructure, not temporary substitutes.


25 Dec 2026 follow-up: owner target at e7d8a8f PASS, dependency check
clean, 24 media tests separately and 287 full Web (includes same 24),
104 Storage and 48 Camera, 463 executions. Web active before/after.
See [Web handover](../web/Developing.md). No live media route deployment
or real camera/HTTPS transfer tested. D.2.2 software target accepted;
D.2.3 scope approval next. VISION-DEBT-01..07 remain OPEN.


## V05.D.2.3 — Existing HTTPS service integration — 25 Dec 2026

Owner approved using existing port 8000 and one controlled Web restart
instead of another Backend. Explicit bench root configuration only
(VISION-DEBT-02 remains OPEN); no new port, process, service or cert.
[Acceptance client and procedure](../web/Developing.md#25-december-2026--v05d23-existing-service-https-acceptance).
Actual executor isolated synthetic TLS/SQLite fixture with real temporary
test login/elevation/cookie revocation, Range/abort/re-read, complete SHA
and unchanged catalogue PASS; focused Gateway 24/24 rerun PASS.
Actual Pi existing service configuration/restart, C.3 HTTPS transfer and
HUD regression pending. Existing isolated power exception only, no power
or network action, no other cameras or hardware dispatch. D.3 remains
gated on D.2.3 acceptance and separate scope approval.


25 Dec 2026 target follow-up: D.2.3 MEDIA_HTTPS_TARGET_PASS on existing
port 8000, all six stages, actual C.3 DNG/JSON independent hashes and
39-byte Range, role/stale-cookie/repeated abort and re-read checks,
unchanged catalogue/context/CLEAN_SHUTDOWN. DNG elapsed 72.909–74.322 ms
(306.529–312.472 MiB/s local HTTPS), RSS +3120 KiB, service CPU 830 ms
in 0.926 s including auth, same active PID. No camera/physical command,
no Wi-Fi or sustained-load qualification. Detailed evidence in
[Web handover](../web/Developing.md). Manual HUD smoke not explicitly
reported. Authorized media read backend V05.D.2 accepted; D.3 scope
agreement next, all VISION-DEBT-01..07 remain OPEN.

25 Dec owner follow-up: HUD works normally after D.2.3, owner confirmed.
Manual HUD smoke accepted as reported; V05.D.2 complete. D.3 scope
agreement remains open; no new authority or power/network change.


## V05.D.3.1 — Capture Command Contract & Authority Fence — 25 Dec 2026

Owner approved D.3 Capture Control and targeted admission conflict checks
instead of disabling existing Power/Network Management. Existing isolated
CAM01 power exception remains unchanged; do not activate any other
hardware or motors. No production SCH, Command Registry, new role/lease,
priority queue, motion/lighting/recovery policy or configuration changes.
This block implements typed contract and independent checkpoint fence only;
current worker still uses deny-all authority and rejects all capture
payloads. No native camera or command route enabled.

### Contract

[Vision V1 schema](../contracts/vision/v1/vision_worker_v1.proto) extends
existing health/status fields without changing their numbers. All capture
requests require the existing YCL header with explicitly observed Worker
Generation and normal correlation/deadline limits. No bulk bytes, native
camera settings, paths, PINs, cookies or role/lease credentials in wire.
CaptureStart: canonical UUID4 request ID, logical camera, preset ID and
revision, bounded opaque authority scope from the trusted producer.
Scope correlates existing authority context (e.g. Preview session identity,
ownership generation and lease identifiers, not a credential and not
browser input); later SCH can supply its own authoritative scope without
changing transport/camera models. Actual profile resolution/capability
checks stay with Camera Manager/Provider; first qualified bench profile
is existing L09_BENCH, no new preset algorithm in D.3.1.

CaptureStatusRequest is observation/reconciliation only, never automatic
re-exposure. CaptureDecision targets an existing request/scope, source
instance, worker generation, exact single-use challenge ID and checkpoint.
YCL OK for a decision means recorded in that existing fence, not exposure
or operation completion; invalid/duplicate decisions rejected. Application
CaptureStatus is independent of transport result: ACCEPTED is only
bounded owner-slot admission, operation ID appears after durable admission;
COMPLETED requires actual Storage receipt (operation/frame, distinct
original and metadata IDs, committed realtime ns and sealed revisions).
No fictional receipt or relative path. NOT_FOUND after loss is not proof
of unstarted physical action; no blind retry. UNCERTAIN/PENDING_STORAGE
preserve existing Catalogue/Manager reconciliation. Error codes bounded,
no raw exception details. Existing media API obtains bytes by Media ID.

WorkerStatus gains optional capture_activity (DISABLED/IDLE/ACTIVE/
UNSETTLED) and capture_request_id. Absent/legacy/unknown is not confirmed
idle; UNSETTLED may have no single known ID; ACTIVE must have ID. Activity
is distinct from provider capture_ready and executor READY. D.3.2 must
publish activity from actual owner state and validate new observations;
D.3.1 does not change diagnostic Worker producer/client.

### Authority checkpoint

[CaptureAuthorityFence](capture_authority.py) is scoped to one immutable
identity, no registry or independent lease. Two ordered one-shot decisions:
ADMISSION (before preparation) and BEFORE_EXPOSURE (immediately before
calling existing provider.capture after AF). Owner issues a bounded
challenge, trusted Web producer re-evaluates existing exact Session,
current synchronized Control Lease (generation/lease, no link warning)
and conflict conditions, submits PERMIT or DENY on that challenge through
existing YCL, owner consumes only once and before deadline. No roles or
policy evaluated in the fence. Scope/source/worker generation/request and
checkpoint/challenge must match; expiry/denial/retirement fail closed.
Provisionally 1 s challenge timeout and maximum 250 ms one-shot permit
on same Pi monotonic clock, consistent with existing freshness window;
not new lease/heartbeat or qualified physical timing. No renewal from
duplicate messages. Thread-safe short lock, no blocking I/O or timer
thread; bounded wait integration belongs in D.3.2. A Permit received before
revocation may still be consumed within its bounded validity; no claim of
instantaneous cross-process revocation or exact physical shutter timing.
After provider capture begins, retain and settle available acquired data;
loss of authority prevents new exposure, not durability completion.
Trusted same-UID local IPC as in YCL; source instance/scope are correlation
only and not authentication against hostile same-UID processes.

[Wire validation](capture_contract.py) reuses common YCL header/parser;
validates typed requests, replies, operation receipts and activity; no
dispatch or new ResultCode in generic transport.
D.3.2 integrates owner thread, zero queued captures, explicit fenced
operation/reconciliation, existing Manager authority callbacks only.
Current diagnostic `worker_protocol.respond_vision()` still rejects all
capture fields, `CameraWorker.run()` retains deny-all.

### Power/network boundary (owner-approved)
No blanket disabling or change to approved isolated Pi power exception.
At D.3.3 use existing `DeveloperMaintenance.power()` / `_execute()`,
`NetworkManagement.action()` final admission gates and existing pending
state. Only conflicting new power/network operations denied while capture
is admitted/active/writing/unsettled; new capture denied when power pending
or network transaction pending. Recheck after untrusted waits and make
final admission atomic on existing Web event loop, including pending
capture before IPC receipt; after Web restart reconcile fresh Worker
generation/activity before allowing any conflict. Unknown/stale/uncertain
capture status in enabled capture context is not idle. Do not start a
network switch then inhibit its required confirmation/rollback; existing
higher-level recovery unchanged. No general lock/scheduler/authority
registry. D.3.3 exact hooks to be implemented/verified separately and
temporary Preview handoff recorded in VISION-DEBT-05/07. Uncontrolled
external OS actions/power loss not solved by this boundary. No
Power/Network code changed in D.3.1.

### D.3.1 verification
[Pure fence tests](../tests/test_vision_authority.py) 18/18 PASS on both
executor Python 3.13.5 and 3.12.16: ordered checkpoints, exact identity,
expiry boundaries, denial, invalid input, no renewal, concurrent decision,
retirement. Existing camera 48/48 and storage 104/104 PASS on Python 3.13.5.
[Wire tests](../tests/test_vision_capture_contract.py) 18 written; syntax
checks PASS but protoc/protobuf/PyZMQ unavailable in executor (attempted
isolated dependency install, index yielded no versions). No claim of
wire compile/test here. Pi already has agreed system protoc and compatible
Python dependencies verified D.1.1; generate into fresh temporary directory
and execute both runtimes. No packages, deployment/configuration,
physical capture or running service restart in D.3.1.

Target from repo root:
```sh
set -e
GEN="$(mktemp -d /tmp/yorik-d31-proto-XXXXXX)"
protoc -I contracts/ycl/v1 -I contracts/vision/v1 --python_out="$GEN" \
  contracts/ycl/v1/ycl_transport_v1.proto contracts/vision/v1/vision_worker_v1.proto
export PYTHONPATH="$PWD:$GEN"
WEBPY="$HOME/.local/venvs/yorik-web/bin/python"
/usr/bin/python3 -B -m unittest discover -s tests -p 'test_vision_*.py' -q
"$WEBPY" -B -m unittest discover -s tests -p 'test_vision_*.py' -q
/usr/bin/python3 -B -m unittest discover -s tests -p 'test_ycl_*.py' -q
"$WEBPY" -B -m unittest discover -s tests -p 'test_ycl_*.py' -q
/usr/bin/python3 -B -m unittest discover -s tests -p 'test_camera_*.py' -q
/usr/bin/python3 -B -m unittest discover -s tests -p 'test_storage_*.py' -q
systemctl is-active yorik-web.service
```
Expect 62 Vision per runtime (26 existing + 18 fence + 18 wire), 57 YCL
per runtime, 48 camera and 104 storage PASS (390 executions). Existing
worker rejects capture even with new schema.

Owner-reported Pi target at `021246d` (25 Dec 2026): 62 Vision tests
in 0.481/0.487 s and 57 YCL tests in 1.060/1.063 s across system/Web
Python, 48 camera in 0.113 s, 104 storage in 1.844 s; all OK (390 test
executions, not distinct tests). Web service active at final sample.
Worker setup/recovery/release fault messages are deliberate fault-injection
cases, not evidence of live service faults. No physical capture or live
command dispatch qualified. D.3.1 accepted; D.3.2 detailed scope approval
next. All VISION-DEBT-01..07 remain open.
\n

## V05.D.3.2 — Owner-thread Capture Execution — 25 Dec 2026

Owner approved the single-slot executor. [CaptureExecution](capture_execution.py)
is a transport-independent handoff on the existing Camera Worker owner thread;
no new service, socket, authority policy, storage writer, scheduler or queued
capture. `CameraWorker.__init__(capture_profile=None)` preserves the deployed
diagnostic/deny-all default. The opt-in profile is injected by trusted composition
only; existing hardware CLI remains deny-all. Tests use L09_BENCH revision 1
with a fake adapter and real Catalogue/filesystem. The provider identity, profile
and original format are not specialized in the executor.

- `start()` admits one bounded in-memory slot, not a durable or physical ACK.
  `CameraManager._authority()` now accepts explicit ADMISSION and
  BEFORE_EXPOSURE checkpoints via the injected callback; legacy bench callback
  remains unchanged. Existing D.3.1 one-use fence, 1 s challenge and 250 ms maximum
  permit are retained. The final freshness check is at owner consumption before
  selected-frame submission, not a hard-real-time shutter guarantee. Live sensor
  frames required by configure/AF are distinct from selected-frame capture.
- IPC validates typed requests and decisions, reads immutable observations and
  never calls native APIs or SQLite. Owner condition wake on admission/decision,
  50 ms maximum polling interval for the existing stop Event while waiting.
  `CaptureExecution.activity()` is distinct from provider readiness.
- Duplicate current IDs return the observed result; changed intent conflicts.
  Other active requests are BUSY and not queued. The owner uses indexed
  `Catalogue.operation_by_request()` and read-only `settled_receipt()` for
  historical results (no schema change or full scan). Status for older IDs uses
  at most one lookup in the same slot while idle; BUSY/LOOKUP_PENDING is not
  execution admission, BUSY/LOOKUP_BUSY is not an admitted lookup. Only actual
  Catalogue lookup can return NOT_FOUND. Retain one latest intent/observation
  and one historical result, not a parallel registry. On restart only durable
  records survive; IDs rejected before durable admission are not persisted.
  Producer must never silently resend a capture after an uncertain response.
- Completion derives from the existing settled Storage receipt, original and
  JSON sidecar IDs plus sealed revisions, not current file availability or a
  rehash. A historical receipt is not a fresh publication ACK or proof of current
  file availability; MediaReader owns actual media access. A sealed/committed
  but unsettled operation cannot produce COMPLETED.
- Denial or stop before selected-frame submission cancels only confirmed
  unused durable reservations. After submission, client/stop loss does not
  interrupt the synchronous save. Uncertain exposure, failed cancel or pending
  storage blocks new capture. Provider ERROR also blocks new capture. No
  implicit retry of capture or storage publication. Owner reports unsettled
  work; startup reconciliation and clean-marker rules remain unchanged.
  An original which could not reach storage may exist only in
  `vision/manager.py:CameraManager._pending` until owner exit; process loss
  cannot preserve RAM. No explicit pending-storage retry command in D.3.2;
  reconcile retained staged/files via existing Storage recovery, keep power
  blocked while unsettled (D.3.3); recoverability of unsaved RAM-only bytes is
  not claimed. Physical power loss and hostile same-UID actors are out of scope.
- `vision/worker_protocol.py` now exposes typed client capture exchanges and
  validates activity/status with the same YCL headers. No external Web route,
  new endpoint, deployment, hardware activation, Power or Network changes.

### D.3.2 verification

Executor Python 3.13.5 / 3.12.16: new
[owner-slot tests](../tests/test_vision_capture_execution.py) 21/21 each, existing
pure authority 18/18 each; fake adapter, actual SQLite/files, single-owner thread,
duplicate/history/current conflict, denied/expired permits, busy/observable AF
and storage, clean stop, uncertain acquisition, cancellation and publication
faults including COMMITTED but unsettled root-sync fence. Camera 48/48,
Storage 104/104 on 3.13.5. All 230 test executions OK (not distinct tests).
Eight typed-worker and one actual private ROUTER/DEALER fake-provider
[wire tests](../tests/test_vision_capture_execution_wire.py) written and syntax
checked. Executor lacks protoc/Protobuf/PyZMQ; no claim of wire or actual IPC
test execution. No physical CAM01, service restart or live command test.

Target from updated repo root (fresh generated modules, no live service changes):
```sh
set -e
GEN="$(mktemp -d /tmp/yorik-d32-proto-XXXXXX)"
protoc -I contracts/ycl/v1 -I contracts/vision/v1 --python_out="$GEN" \
  contracts/ycl/v1/ycl_transport_v1.proto contracts/vision/v1/vision_worker_v1.proto
export PYTHONPATH="$PWD:$GEN"
WEBPY="$HOME/.local/venvs/yorik-web/bin/python"
/usr/bin/python3 -B -m unittest discover -s tests -p 'test_vision_*.py' -q
"$WEBPY" -B -m unittest discover -s tests -p 'test_vision_*.py' -q
/usr/bin/python3 -B -m unittest discover -s tests -p 'test_ycl_*.py' -q
"$WEBPY" -B -m unittest discover -s tests -p 'test_ycl_*.py' -q
/usr/bin/python3 -B -m unittest discover -s tests -p 'test_camera_*.py' -q
/usr/bin/python3 -B -m unittest discover -s tests -p 'test_storage_*.py' -q
systemctl is-active yorik-web.service
```
Expect 92 Vision per runtime (62 prior + 21 owner-slot + 9 typed/IPC),
57 YCL per runtime, 48 camera and 104 storage (450 executions).
Expected injected fault logs CAPTURE_EXECUTION_FAILED and previous Worker
fault cases.

Owner-reported Pi target at `6e93fad` (25 Dec 2026): 92 Vision tests
in 3.345/3.336 s, 57 YCL in 1.060/1.067 s per system/Web runtime,
48 camera in 0.118 s and 104 storage in 1.844 s; all OK (450 executions,
not distinct tests), Web service active at final sample. This includes
typed Worker and actual private ROUTER/DEALER fake-provider tests in both
runtimes. Reported fault logs are deliberate injection (authority denial,
cancel/disk/AF/capture/root-sync and previous Worker setup/recovery/release
faults). No real CAM01 acquisition, deployed Capture Gateway, physical
power/network command or sustained load qualified. D.3.2 accepted.
D.3.3 subsequently approved and implemented below; all VISION-DEBT-01..07 remain open.

## V05.D.3.3 — Existing Web authority and conflict admission — 25 Dec 2026

Owner-approved narrow BENCH handoff, no additional connection, port, session
authority, registry, queue, process, or camera-model dependency. Backend
0.1.17-dev. Existing `/ws/v1/control` admits only `camera.capture` through
`control.request` with request UUID4, current generation/lease, camera ID,
preset ID/revision. Exact current Inspector/Developer session, synchronized
State and bound Control peer, no link warning/protection and HELD lease.
The trusted scope is derived from existing noncredential identities; browser
cannot supply authority, native controls, file paths or permits.
`control.receipt` RECEIVED is only Web admission, not physical completion.
Authenticated BENCH status GET `/api/v1/development/capture/{request_id}`
returns bounded observations (no scope, challenge or IPC identity); Observer
and anonymous denied. Durable receipt exposes media IDs/revisions and
decimal-string nanoseconds. No automatic retry of capture or permit.

One pending slot is reserved synchronously before any await. The existing
typed VisionClient runs on one dedicated executor thread; max one 300 ms
exchange; status polling 25 ms and 60 s observation budget. The latter is
not a physical cancellation timeout. Initial fresh READY/IDLE observation
(max 500 ms) and exact camera binding; both Worker challenges re-evaluate
current authority and conflict conditions on the Web event loop.
Permit absolute monotonic deadline at most 250 ms, never renewed on the
executor. On loss, retire the transport and hold uncertain admission;
subsequent explicit status lookup may reconcile a known terminal result.
NOT_FOUND/BUSY/CONFLICT cannot resolve a previously ambiguous request.
No new physical request after an ambiguous result. Close retires authority,
waits for at most one bounded in-flight exchange, and closes the client on
the owning thread; it does not stop the Worker or claim a clean storage
shutdown.

Conflict gates run only with explicit `YORIK_VISION_SOCKET`.
New Power/Network switch admission checks fresh Worker idle, then rechecks
existing authority and conflict state synchronously; capture reserves its
slot before IPC admission, rejects power pending and network busy/pending/
recovery/unknown. For the latter, read root's existing same-boot/origin
projection and fixed existing switch/rollback systemd unit observations
(no active/queued/failed unit, stable confirmed profile; projection newer
than observable launch/handoff). Network confirmation and autonomous
rollback are not inhibited by the capture gate. No change to root
transaction, OS dispatcher, power policy, or network algorithm.
This is cooperative isolated Preview coordination, not SCH: out-of-band
root/same-UID actions, abrupt power loss, systemd unit history collection,
wall-clock adjustments and restart ambiguity are not solved. Actual Pi
systemd/projection observation must be checked before activation; fail
closed on missing/invalid evidence. No blanket disabling of Power or
Network Management.

Configuration is deliberately OFF by default. No installed service/env
changed; `YORIK_VISION_SOCKET` must be a canonical private
`~/yorik-vision-*/worker.sock` endpoint with `YORIK_MEDIA_ROOT` pointing
to that directory's `storage` sibling. Native transport still enforces
existing directory/endpoint policy. Do not mix the existing C.3 archive
root with a new Worker. No camera, lighting, motion, Recovery, physical
power/network command, live HUD control, or extra camera in D.3.3.

Verification: Python 3.12.16 executor full Web regression 300 tests
(299 passed, 1 native IPC test skipped: missing generated Protobuf/PyZMQ);
after full run, added real ASGI status authorization/revocation test and
refined fail-closed classification/lookup and network idle condition;
10 capture gateway tests (9 pass, 1 native skip), 12 network management,
4 Control WSS and 11 maintenance tests checked in focused runs, camera
48 and storage 104 PASS. Native fake-provider ROUTER/DEALER test is
written, target Pi required. Full final target Web expected 301 tests
(287 prior + 14 new), existing 92 Vision/57 YCL per runtime, camera
48/storage 104. No physical target evidence yet. D.3.4 hardware
composition and deployment only after D.3.3 target approval.
See [Web handover](../web/Developing.md). VISION-DEBT-02/05/07 exact hooks
updated; all seven IDs remain open. After V08 prioritize SCH before V09.

Owner-reported Pi target at `d829f1f` (25 Dec 2026): pip check clean;
Web 301 tests in 110.596 s; Vision 92 in 3.327/3.340 s and YCL 57 in
1.061/1.064 s per system/Web runtime; camera 48 in 0.114 s, storage
104 in 1.866 s. All OK, no skips (751 executions, not distinct tests).
Native fake-provider IPC acceptance included. The separate read-only
`capture_network_observation("https://192.168.178.88:8000", None)`
returned NETWORK_CAPTURE_IDLE=True on the current Pi. Web active at final
sample. Timeout/authority/storage/control/network/maintenance warnings are
expected test paths, not evidence of physical commands. The network
observation is one idle sample, not qualification of real switching,
recovery, camera capture, sustained load, or a deployed Capture Gateway.
D.3.3 verification complete in isolated software scope; D.3.4 detailed
approval next. VISION-DEBT-01..07 remain open.

## V05.D.3.4 — Isolated physical CAM01 composition — 25 Dec 2026

Owner approved actual single-shot capture through existing State/Control WSS,
Capture Gateway, typed YCL, Camera Worker/Manager/Provider and Storage on
NVMe; explicit test only. Owner reminded that the HUD still reports no
camera. This is a known open integration item, not absence of hardware:
V06/V07 must replace the placeholder using actual Worker discovery, binding,
owner, readiness, activity and validity through existing State/Data Registry.
Worker READY is not camera-ready or a fresh exposure permit; unavailable
provider before opening is not proof of disconnected hardware. No fake READY,
new registry, or parallel diagnostics. No HUD code altered in this block.

`vision/worker.py:main()` adds explicit `--bench-capture`, resolves existing
`L09_BENCH` only at the CLI composition root, never grants authority; the
original CLI remains deny-all by default and reconciliation rejects the flag.
No alternate hardware path, new dependency or service. Existing native
owner and both authority checkpoints remain mandatory.

`web/tests/accept_capture_wss.py` is an interactive Pi self-client using the
existing CA-verified HTTPS and State/Control WSS, real Inspector PIN/session,
synchronized baseline, exclusive lease and ongoing heartbeat. No credential
logging, no new route, no direct capture/permit IPC, no power/network action.
Requires explicit request UUID and new private active empty Worker storage,
matching deployed Web media root and socket, and actual Picamera2 Worker
READY/IDLE. Send exactly one capture; poll bounded status; only after
COMPLETED replay the exact request with same authority. Independently verify
receipt IDs/revisions, hashes, local DNG+JSON, required observed metadata,
1 operation/frame and 2 media, zero reservations/unsettled, HTTPS full file
reads and anonymous/Observer BENCH denial. Capture status polling measures
observed completion including polling overhead; not sensor exposure-only.
Record Web/Worker PID/start identity, CPU ticks, RAM/HWM, temperature and
throttle, provider ownership before/after. One capture is not sustained load,
image quality, tablet Wi-Fi, or format/postprocessing qualification.

Target workflow: compile Protobuf outside repository, run test suites, start
one isolated opt-in Worker under system Python in a new private root; verify
Worker READY/IDLE before setting the existing Web EnvironmentFile's socket,
media root and temporary generated-module PYTHONPATH. Save original config;
only coordinated service restart at idle, existing network observation TRUE;
no modification to approved power/network policies. Use existing HTTPS/WSS
service and isolated terminal; no concurrent HUD control session. After
successful receipt/replay and idle proof, restore original Web config at idle,
reopen normal HUD, then gracefully stop Worker and independently confirm
CLEAN_SHUTDOWN and preserved settled pair. On uncertain/unsettled failure,
stop admission, retain original root and request ID, do not automatically
restart/kill or retry with new ID. No physical commands beyond CAM01 capture.

Executor Python 3.12.16: 14 focused Web capture tests (13 PASS, 1 native
IPC skip); 4 new acceptance-client checks include scripted WSS sequence,
receipt match with real fake-provider catalogue and no replay after uncertain
outcome. Camera 48, storage 104, pure authority 18 and owner execution 21
PASS. Two new Worker CLI tests written and syntax checked; native wire
modules unavailable here, target required. Pi expected 305 Web, 94 Vision
and 57 YCL per runtime, camera 48/storage 104. Physical acceptance pending;
no installed configuration, service restart, or physical acquisition done
by executor. VISION-DEBT-01..07 remain open; SCH prioritized after V08.

### D.3.4 target evidence — 25 Dec 2026

Owner-reported Pi HEAD `08aabed`: 14 focused Web capture tests in 0.943 s,
Vision 94 in 3.406/3.342 s per system/Web runtime, all OK (202 test
executions, no skips). Worker PID 12634, generation
e1127adf-c8aa-4de2-9680-863ebe3d8fa2, new root
`/home/yorick/yorik-vision-d34-6YghrR`, startup READY/IDLE, provider
initial CAMERA_UNAVAILABLE, owns_device=false, capture_ready=false.
Initial direct diagnostic import failed because manual PYTHONPATH omitted
web/tests (not a Worker fault); adding that directory corrected the probe.
Temporary Web env manual paste concatenated PYTHONPATH with
YORIK_PREVIEW_HOST and left isolated-power value empty; ExecStartPre
correctly refused unset host. Restored the saved configuration, replaced
only YORIK_MEDIA_ROOT/YORIK_VISION_SOCKET/PYTHONPATH programmatically and
verified Web active and isolated-power opt-in retained. No code change
needed for these procedure errors.

CAM01_WSS_CAPTURE_PASS: actual CA-verified Pi self-client through existing
State/Control WSS, Inspector lease/heartbeat, typed YCL, independent owner
thread and NVMe. Request 32290ddd-f2a1-452b-8e54-1fd4027c09fa, operation
e363f203-4eb2-4649-94ef-fc1993c5e3de, frame
ead12b20-a6e8-412e-8efd-18fa7016fc15. Durable receipt committed realtime
1798162571373717605 ns. Exact same request returned identical receipt;
1 operation, 1 frame, 2 media, 0 reservation rows, 0 unsettled commits.
Original DNG ID 4ba34394-b072-4df0-8d5d-0d09a8656fc4, 23,888,608 B,
SHA-256 `0f3309901c800c0b138aef6cb1b82cba65fa7216a8c35d55f016ca15c1ff3a0a`;
JSON ID 62d02adf-eb11-4939-9de9-e7970b2f5cde, 2234 B, SHA-256
`53e56b249e403fcfa07b4b1f277ae52d936d96d42d84281fb9ea46494093d7b0`.
Both sealed/current metadata revisions 1, VERIFIED; local hash 23.806/3.024
ms and verified HTTPS full reads 79.397/11.337 ms (DNG 286.939 MiB/s,
Pi self-client). Authorization and exact receipt/context checks PASS.

Measured one shot: Web admission 1.020 ms, through observed completion
5267.820 ms including polling; Worker capture metadata admission 15.466,
prepare 220.412, autofocus 3971.177, capture with encoding 629.196 ms
(encoding subset 446.083 ms). 4608x2592 configured native 10-bit,
exposure observed 49977 us, analogue gain 1.122807, frame duration 69669 us,
estimated lux 9.01688, FocusFoM 2, AF focused=true, metadata missing fields
empty, colour temperature 6875 K (camera estimate). Distance/pose/lighting
telemetry UNAVAILABLE, not measured zeros. Earlier C.3 AF about 1111 ms
and lux 33.763/FoM 203; single different-condition samples do not establish
cause or qualify image quality. AF dominates observed elapsed time
(approximately 75%); feed V05.E adaptive capture/profile work, do not
silently change the validated path or treat AF focused as quality proof.

Web PID 13263/start_ticks 3503304 unchanged, active both samples,
CPU ticks 49->154, RSS/HWM 52288->63760 KiB, threads 1->6.
Worker PID/start_ticks 12634/3477753 unchanged, CPU ticks 36->137, RSS
35088->112864 KiB, peak RSS 378704 KiB, threads 4->12. Worker generation
unchanged; after capture CAMERA_READY, owns_device=true, capture_ready=false,
activity IDLE. Pi 45.0->49.4 C, throttled=0x0 both samples. No separate
sustained load or cold-cache qualification, no actual HUD capture or
tablet/Wi-Fi test, no other cameras, physical power/network/motion/light
command.

Owner-reported D34_CLEAN_SHUTDOWN_PASS: independent read-only check after
shutdown found CLEAN_SHUTDOWN, unchanged expected counts, both files
and receipt verified, worker socket absent. This proves settled catalogue
and endpoint cleanup; explicit VISION_WORKER_CLEAN_STOP log (which also
fences provider release success), final Web active and backup equality
not included in final pasted excerpt; request minimal confirmation rather
than infer. Original fixture and report retained. D.4 proposed: after
separate approval, reuse this settled root with new Worker/Web runtime and
fresh Inspector read-only session; historical receipt/status and both
hashes, no capture request or physical action, no duplicate write.
No additional HUD fake status; V06/V07 actual source remains open.

Owner follow-up, 25 Dec 2026: VISION_WORKER_CLEAN_STOP,
WEB_CONFIG_RESTORED (exact backup comparison) and Web service active
reported. Together with D34_CLEAN_SHUTDOWN_PASS, provider release, settled
storage and rollback to existing Web configuration verified. D.3.4
complete within isolated scope; no new capture, no live HUD integration.
D.4 targeted historical read-only retrieval requires separate approval.

## V05.D.4 — Historical capture retrieval — 25 Dec 2026

Owner approved reuse of the settled D.3.4 fixture only. `web/tests/accept_capture_recovery.py` verifies fresh Worker generation (SKIPPED_CLEAN, IDLE, camera unowned before/after), new existing Web process, fresh Inspector HTTPS session, anonymous/Observer denial, bounded historical GET lookup and exact receipt, local/HTTPS hashes, metadata and unchanged catalogue counts/rows. No WSS control or capture command, no production source change. Executor focused Web 16 tests (15 PASS, one native IPC skip); Pi target and separate clean shutdown/configuration restoration pending. This tests historical retrieval of an already settled operation, not loss of an in-flight capture response. All existing temporary integration debts remain open.

Owner-reported Pi at a961b43: 16 focused Web tests (1.041 s), all OK; CAM01_HISTORICAL_RECOVERY_PASS. New Worker generation 8016eb8f-2ab0-418d-85a5-d4c48095dd1f (PID 13657), new Web PID 13761; historical status BUSY at 61.953 ms, exact COMPLETED receipt at 171.441 ms. DNG 23,888,608 B and sidecar 2234 B matched original SHA-256 locally (22.713/2.545 ms) and via existing HTTPS (76.294/11.392 ms). Catalogue unchanged (1 operation/frame, 2 media, zero reservations/unsettled), Worker SKIPPED_CLEAN/IDLE and camera unowned before/after, RSS 35024 KiB unchanged; Web RSS 52288 to 63040 KiB. No new capture command. Local Pi HTTPS, settled historical result only, not in-flight response loss or HUD/Wi-Fi validation. Final D4_CLEAN_SHUTDOWN_PASS and WEB_CONFIG_RESTORED/service active after rollback not yet explicitly reported; owner requested next stage. D.4 historical retrieval accepted on evidence, operational cleanup confirmation remains open. V05.E detailed scope to be reviewed before production code changes.

## V05.E.1 — Versioned BENCH Capture Profiles — 25 Dec 2026

Owner approved a minimal versioned catalogue, one active profile per Worker, no dynamic HUD switching or adaptive hardware control. `vision/capture_profiles.py` centralizes immutable L09_BENCH@1 (legacy 4608x2592, 50000 us, gain 1.1228070259094238, WB R/B 2.30/1.35) and L09B_BENCH@1 (same settings except WB 2.72/1.10). Both retain AF 10 s/capture 5 s timeout and AF before every exposure. Nominal bench lighting references 4500/6500 K are not measured CCT or production profiles. `vision/bench_capture.py` keeps the legacy L09 import and existing standalone behavior. Worker `--bench-capture` defaults to L09 as before; optional `--bench-profile ID@REVISION` selects once at startup, requires capture opt-in, rejects unknown/missing revisions and reconciliation combinations before root preparation. Neither profile grants authority. Default Worker remains deny-all. No changes to CameraManager, adapter, CaptureExecution, catalogue, wire contracts, Web or hardware dispatch.

Requested/configured/observed data remain separate in the existing capture metadata. Fake-native L09B test verifies intended WB is sent and durably recorded while observed fake metadata remains independent, and identical replay creates no second exposure. Owner-slot test changes active profile across Worker lifecycle: historical status still returns the exact old receipt without opening a camera; conflicting reuse of the old request and an inactive profile are denied; new active-profile request still needs both authority checkpoints and AF. Existing CaptureStart comparison remains against active profile, so use historical status for settled captures after changing profiles, not old-profile CaptureStart. No new retry semantics.

Executor Python 3.12.16 and 3.13.5 each: camera 51, owner execution 22, authority 18, storage 104 PASS (390 executions, not distinct tests). New CLI invalid-selection/reconcile checks and explicit L09B composition test prepared and syntax checked; native IPC suite unavailable here (no Protobuf/PyZMQ/protoc). Target full Vision 96 and YCL 57 per runtime, camera 51/storage 104 expected. Physical L09B, optical quality, production presets and adaptive feedback not qualified; no deployed configuration or hardware action. Existing physical WSS acceptance client remains L09-specific. D.4 final operational cleanup confirmation remains open before another physical test; E.2 scope requires separate approval after E.1 target acceptance.

Owner-reported Pi target at `230fd23` (25 Dec 2026): Vision 96 tests in 3.473/3.471 s and YCL 57 in 1.059/1.062 s per system/Web runtime; Camera 51 in 0.143 s, Storage 104 in 1.814 s. All OK, no skips (461 executions). Includes explicit L09B composition, invalid-profile/revision/opt-in refusal, native IPC and historical lookup regression. Expected injected authority/provider/storage failures and CLI usage errors, not operational failures. Web service `active` at final sample. E.1 software target acceptance PASS. No physical acquisition or optical qualification, deployment change or E.2 implementation; D.4 final clean shutdown/configuration restoration still not independently confirmed by this test.

## V05.E.2.1 — Isolated single-DNG Processing Engine — 25 Dec 2026

Owner approved E.2.1 dependency audit and native classical processing. Pi inventory: LibRaw 0.21.4, libtiff6 4.7.0, NumPy 2.2.4, Pillow 11.1.0, 7.9 GiB RAM (7.0 GiB available at sample), 4 CPU cores; no RawPy, cv2, tifffile or imaging CLI before installation. Owner installed only libraw-bin 0.21.4-2+deb13u1 and imagemagick-7.q16 7.1.1.43+dfsg1-1+deb13u15 after apt simulation showed 0 upgrades/removals/extra packages. Target dcraw_emu usage confirmed AHD/16-bit/WB/gamma/filename options, magick-im7.q16 7.1.1-43 Q16 ARM64 OpenMP confirmed, existing Web service active. No Python venv or native camera changes. Debian package references: https://packages.debian.org/trixie/arm64/libraw-bin/filelist and https://packages.debian.org/trixie/arm64/imagemagick-7.q16/filelist.

`vision/image_processing.py` implements standalone BENCH-only `L12_AHD_CHROMA_USM@1`: hash-pinned existing DNG and capture sidecar, observed (never requested/fallback) WB, validated bounded geometry, LibRaw AHD, 16-bit sRGB gamma 2.4/12.92, no auto brightness/highlight reconstruction, YCbCr Cb/Cr Gaussian sigma 1.2 and Y USM 0x0.8+0.65+0.012, explicit RGB channel combine, RGB16 lossless ZIP TIFF. The executor confirmed that omitting explicit RGB assignment can produce grayscale; native color fixture guards this. No local contrast, burst, AI, adaptive lighting or archive-format decision. TIFF is BENCH derivative, not authoritative original or durable catalogue publication.

Use a new empty canonical mode-0700 output directory separate from source storage. Only private staging copies reach native tools; SHA-256/size of original and sidecar checked and originals rehashed after processing, both source IDs, native package versions, recipe, applied WB, exact arguments, output hash/geometry and timings recorded. Full native TIFF decode/geometry/depth/channel checks; staged result dir promoted only on success, failed staging removed, no overwrite or camera/catalogue/Web interaction. Source/file/geometry budgets 64 MiB DNG/64 KiB sidecar/128 MiB TIFF/16 MP, per native call Linux prlimit 1.5 GiB virtual address space, 128 MiB file limit, 90 CPU seconds, 120 s wall timeout and 2 OpenMP threads; ImageMagick memory/map/disk budgets 384/512/512 MiB. Provisional development bounds, not a measured resource or throughput guarantee. No durable fsync/ACK, scheduler, concurrent processing, media publication or production service integration in E.2.1.

Executor both Python 3.12.16 and 3.13.5: 6 new processing tests PASS each (real native RGB16 filter with fake RAW decode, source integrity, missing observed WB, nonempty output, failure cleanup); camera 51/storage 104 PASS in 3.12. Actual executor Q16 synthetic 4608x2592 full filter + decode checks PASS in 4.994 s, 102278 B compressible gradient TIFF (not representative of Pi/DNG/real-image performance). No dcraw_emu in executor; full native LibRaw DNG decode and Pi resource measurement pending. Reuse exact D.3.4 settled DNG and JSON pair read-only at bench idle; no camera capture or service restart. Compare source hashes and derivative RGB16 dimensions; repeat determinism/1:1 visual comparison and Pi performance before image-quality claims. D.4 final operational cleanup confirmation remains open for later physical tests. E.2.2 catalogue publication scope separately approved after engine target verification.

Owner-reported Pi 5 at `8b42978` (25 Dec 2026): 6 processing tests OK in 0.070 s; real D.3.4 DNG + JSON processed with `BENCH_PROCESSING_COMPLETE`, RGB16 TIFF 4608x2592 (54,832,358 B), original hashes unchanged and Web `active`. Decode/verify 1239.211 ms, filter/verify 10142.314 ms, total 11557.843 ms. E.2.1 functional target acceptance PASS; one real image, no repeat determinism, visual-quality, peak RAM/CPU or sustained-load qualification; no new capture, catalogue publication or service configuration changes. E.2.2 remains subject to scope approval. Source DNG `4ba34394-b072-4df0-8d5d-0d09a8656fc4` SHA-256 `0f3309901c800c0b138aef6cb1b82cba65fa7216a8c35d55f016ca15c1ff3a0a`; sidecar `62d02adf-eb11-4939-9de9-e7970b2f5cde` SHA-256 `53e56b249e403fcfa07b4b1f277ae52d936d96d42d84281fb9ea46494093d7b0`; derivative SHA-256 `07cbe4021ce76d8d960614b687ec388c084efe0c6d89bb3756136a6ad0ca62b7`. Actual observed WB R/B 2.299999952316284/1.350000023841858. Private output `/home/yorick/yorik-processing-e21-i9OqfS/result/`. D.4 final operational cleanup confirmation remains open before later physical tests.

## V05.E.2.2 — Offline BENCH derivative publication — 25 Dec 2026

Owner approved E.2.2: integrate the existing single-DNG recipe with Storage Catalogue, no physical acquisition or service/HTTP/wire/queue changes. New `vision.processing_catalogue` offline CLI explicitly selects an existing private BENCH root and exact DNG/JSON Media IDs. MediaReader requires settled verified records of one capture frame, BENCH schema-1 context and matching original hash/size/IDs; streamed bounded SHA-256 snapshots and sidecar/frame-context equality precede native processing, and managed originals are rehashed after processing. No source mutation. The sole Catalogue writer lock covers processing and publication; unrelated unresolved operations are refused before startup recovery. No database schema change or fake physical frame: new independent WORKING set (TIFF + Processing Report), both files linked to original and sidecar by existing media_sources, contextual source frame/operation IDs and recipe in metadata. No final archive-format policy or new Web capability.

Deterministic request key from exact source identity/hashes and recipe; new UUID4 media identities stored with prepared byte hashes before admission. One private same-filesystem .bench-processing workspace; provisional 2 GiB free above existing reserve before native processing, exact output bytes reserved through existing Catalogue after preparation. Prepared bytes and marker are fsynced before registration; seal, publish, and ACK reuse existing Publication/Recovery. Restart can resume interrupted registration, missing publication or final root fence with same prepared bytes/IDs; full recovered set returns settled receipt after fresh verification; clean restart replay never reprocesses and re-verifies derivative/report. Partial/corrupt staging or missing prepared evidence fails closed and is retained for explicit reconciliation; no automatic deletion/overwrite of ambiguous registered data. Only recognized same-request pre-admission scratch may be discarded, and the workspace is removed after a verified durable result. Incomplete/malformed workspace identity may require explicit cleanup. Successful CLI reports a clean catalogue shutdown; no background scheduling or concurrent writer.

Executor Python 3.12.16 and 3.13.5 each: 18 processing tests (6 E.2.1 + 12 E.2.2), camera 51, storage 104, authority 18, capture execution 22 PASS (426 executions, not distinct tests). New tests: real SQLite, source identity/hash refusal, capacity, engine fault, immutable source links, clean replay, partial registration, missing report publication, both files before ACK, final root fence, corrupt partial stage retention, unrelated writer/operation refusal, corrupt committed derivative refusal, real native ImageMagick filter with synthetic decoded input into Catalogue. No target LibRaw integration, native IPC suite or actual power-loss qualification in executor (no dcraw_emu/Protobuf/PyZMQ/protoc). Target: isolated copy of settled D.3.4 BENCH catalogue under source writer lock, never production root; run by exact two Media IDs twice, compare receipt/IDs/hashes, clean shutdown and unchanged originals; Web active. E.2.2 target acceptance pending; E.3 separate scope approval. D.4 final operational cleanup confirmation remains open before another physical capture.

Owner-reported Pi 5 target at `1166693` (25 Dec 2026): 18 processing tests OK in 0.297 s; isolated D.3.4 BENCH catalogue copy, first `BENCH_DERIVATIVE_COMMITTED` in 12.129 s real (15.577 s user, 0.360 s sys), replay in 0.185 s real (0.139 s user, 0.017 s sys); flags false/true, identical request ID, exact receipt/membership/commit timestamp, Media IDs, sizes and hashes, both files COMMITTED and both clean_shutdown true; Web active. TIFF 54,832,358 B, SHA-256 identical to E.2.1, confirming repeat byte reproducibility for this source/recipe/target; report 2,884 B. E.2.2 functional target acceptance PASS. No new exposure or deployed configuration change; one source only, no visual quality, peak RAM, sustained load or actual power-loss qualification. E.3 remains subject to scope approval. Target copy `/home/yorick/yorik-processing-e22-yVQ3px/storage`, request `bench-processing:0821fba57e7eee2a937d7cb6ee792f300961c64ab78592143b98b431ed812949`, processing operation `3d019c61-cda1-4e69-b945-06003f259ded`, committed_ns 1798231798039381316. TIFF `84495db6-0fbc-48f1-a16b-7b5bbfe0c467` SHA-256 `07cbe4021ce76d8d960614b687ec388c084efe0c6d89bb3756136a6ad0ca62b7`; report `8be9e07c-b388-4600-9081-8a8254dcf38a` SHA-256 `42d593ec6259e08e7b85fb969a70d92e862ec4c3d4297ec27f3f3face176f873`. Original D.3.4 source IDs unchanged; engine source checks are exercised by successful first processing, no separate post-run manual source hash was reported. D.4 final operational cleanup confirmation remains open before another physical capture.

## V05.E.3 — Offline BENCH processing scheduler — 25 Dec 2026

Owner approved an on-demand single-worker persisted queue with start/pause/resume, bounded admission, restart reconciliation and diagnostics; no concurrent Camera Worker, live inspection, service/Web/HUD/IPC or hardware change. Additive Catalogue schema 4 only via explicit existing-root `vision.processing_scheduler init` / migrate_v3; schema 3 remains default for existing/new capture roots, prior v1/v2 migrations unchanged. MediaReader validates exact v3/v4 schema and remains read-only. Same SQLite FULL transactions, sole owner lock and durable media commit; no new DB/dependency/authority system. Queue has persisted PAUSED/RUNNING mode, FIFO sequence, exact source IDs/hashes/recipe request key and immutable params, QUEUED/PROCESSING/COMPLETED/FAILED, attempts, timestamps, bounded error and settled operation FK. One PROCESSING row enforced by unique partial index. Provisional 1024 outstanding records (including FAILED awaiting decision, so retry cannot deadlock at full admission); 4096 total records including completed, backpressure rather than automatic history deletion. No eager archive scan or automatic enqueue. Duplicate exact request returns current record without resetting it. Recipe/source mismatch fails without invoking codec. No queue reservations for output bytes until existing E.2.2 processing admission, same 2 GiB workspace headroom check.

CLI init, enqueue, status, run/resume (optional max-jobs), idle pause, explicit retry a FAILED request. Run executes on sole Catalogue owner; progress events include counts, attempts, elapsed job time and durable receipt. Status sample 20 plus counts/latest failure, currently owner-idle only; during execution progress is emitted to runner stdout, second writer refused. Targeted SIGTERM to runner PID requests pause at next job boundary; does not kill a native invocation. Terminal Ctrl-C can also interrupt a native child and mark job FAILED. No hard realtime shutdown promise; native existing bounds apply. No new job starts after observed stop at boundary. On restart force PAUSED, reconcile storage using existing E.2.2 owner checks; PROCESSING with settled matching receipt is verified/replayed without codec, otherwise requeued with interruption evidence and no execution until explicit run. FAILED stops the current run; explicit retry retains sequence/identity; unsettled storage/workspace has precedence or blocks others pending reconciliation/explicit retry. Partial/corrupt staging retained, no false COMPLETE. Clean shutdown refuses active/unpaused queue or unresolved storage; paused queued jobs survive clean exit. Existing E.2.2 code only extracts shared request-key function, unchanged processing path/recipe. Concurrent capture priority integration requires separating long-running codec from Catalogue owner before live inspection, not qualified here.

Executor Python 3.12.16 and 3.13.5 each: 32 processing (18 existing + 14 scheduler), camera 51, storage 104, authority 18, capture execution 22 PASS (454 executions, not distinct tests). Tests with real SQLite/files, synthetic source/codec fixtures: explicit migration and unchanged sources, strict v4 validation, FIFO/duplicate/restart/pause/max-jobs, both admission bounds, interrupted claim without native execution, durable commit before queue completion, explicit failed retry, retained partial publication blocking other jobs, recipe mismatch, false receipt refusal, writer exclusivity and clean shutdown gate. Existing native synthetic filter tests also PASS; no actual native LibRaw target, actual power-loss, concurrent camera or sustained resource test in executor. Target next: clone verified C.3.4 five-capture root `/home/yorick/yorik-cam01-1WqMm4` under its writer lock; enqueue the five existing exact source pairs, run two jobs and clean pause, reopen/resume three, duplicate enqueue/no extra operation; verify all five committed receipts/source hashes, queue PAUSED, 0 reservations/unsettled and Web active. E.3 target acceptance pending. D.4 final operational cleanup confirmation remains open before another physical capture.

Owner-reported Pi 5 target at `8940e27` (25 Dec 2026): 32 processing tests OK in 0.669 s; isolated C.3.4 five-capture copy `/home/yorick/yorik-processing-e3-XAumWL/storage`. Explicit init PAUSED/clean; first two jobs completed in 21.551 s wall (28.258 user/0.790 sys), clean PAUSED with 3 QUEUED; fresh resume three jobs in 32.109 s wall (42.289 user/1.068 sys), PAUSED with 5 COMPLETED, 0 QUEUED/PROCESSING/FAILED. Third empty run no processing events and identical completed IDs/attempts; all five actual jobs attempt 1, replay false, 5 distinct durable operation receipts and 10 distinct output media IDs, all reported clean_shutdown true; Web active. Job elapsed min/median/max/mean 10618.928/10665.001/10738.035/10670.143 ms, sum 53350.717 ms; summed processing-command wall 53.660 s excluding initialization/enqueue/empty run. E.3 functional target acceptance PASS, V05.E isolated software scope complete; no new capture or deployed configuration. No independent post-run hash/DB count audit or duplicate enqueue on this target command (covered by existing source/receipt fences and executor checks); no sustained-load, peak RAM, image-quality, actual power-loss or concurrent capture qualification. V06 separate scope approval; D.4 final operational cleanup confirmation remains open before another physical capture.

## V06.A.1 — Isolated current-frame Live Preview — 25 Dec 2026

Owner approved the staged V06 plan: A.1 one-provider preview; A.2 photo priority and recovery; A.3 Worker/Web transport; A.4 authorized video; B.1 existing MainHUD; B.2 Detailed Inspection and settled media; B.3 integration acceptance. No code change to processing or deployed services. Processing performance remains an open optimization concern: five measured E.3 jobs averaged 10.670 s/frame; 680 frames extrapolate to about 2 h 2 min versus owner-estimated 1 h inspection. To finish 680 frames within an hour at serial throughput requires about 5.29 s/frame; this is a derived planning figure, not a requirement or measured concurrent throughput. Keep originals and existing recipe unchanged.

A.1 adds a fixed provisional BENCH 640x360 BGR888 → JPEG, requested 10 FPS, 3 native buffers, queue=False, no application raw/lores/display/encoder stream; native AE/AWB and continuous AF, fixed 100 ms frame duration. Check negotiated configuration and configured control ranges. Same Picamera2 handle/owner thread, explicit initialize/start/poll/stop/release, no background reader or second native owner. Immutable generation/sequence-tagged latest-frame slot, lock protects snapshot exchange only, max 512 KiB retained JPEG, 2 s native request wait (not a cancellation or whole-call deadline). Native codec temporary memory and reader references are outside the slot bound; no history, queue or transport. Separate host monotonic acquisition/publication samples and optional observed native sensor timestamp; no end-to-end delay claim. Replacement count counts previous slot replacements, not network drops. Native request released before publication. Timeout, invalid JPEG, codec/request release, start/stop errors clear slot and fail closed until explicit owner release; clear on stop/release, new generation on restart. Preview never grants still capture readiness. Explicit stop before still configure; reverse transition requires owner release in A.1; no automatic photo interruption/resume until A.2. Existing still profile/AF/DNG/authority path unchanged except shared bounded output writer and preview guard. Native sources checked for Picamera2 v0.3.39: https://github.com/raspberrypi/picamera2/blob/v0.3.39/picamera2/picamera2.py and https://github.com/raspberrypi/picamera2/blob/v0.3.39/picamera2/request.py.

Executor Python 3.12.16 and 3.13.5: Camera 60 (51 prior + 9 preview), Storage 104, Processing 32, Authority 18, Capture Execution 22 PASS each (472 executions). Fake native backend exercises exclusivity, latest slot/restart, explicit stop then still capture, failure paths and owner thread; Pillow independently decodes a real synthetic JPEG. No native Picamera2/CSI target tests in executor. No changes to Worker, IPC, storage, Web/HUD, authority, deployment or new dependencies. Explicit local system-Python `vision.preview_probe --device-id <exact CAM01 ID> --frames 100 --cycles 2` after confirming D.4 final clean shutdown and exact Web configuration restoration, no active camera Worker. Probe measures 2 x 100 frames, observed FPS, max poll interval/size, observed increasing sensor timestamps if available, independently decodes first/last JPEG per cycle, verifies no stale slot and one owner retained across stop/restart and released at finish. Acceptance: BENCH_PREVIEW_PASS, 100 frames each, 99 slot replacements each, distinct generation, first/last decoded, slot cleared, owner released; compare measured FPS with requested 10, review resource/latency observations rather than assume target qualification. No archive writes or network video. Pi target acceptance pending; A.2 separate approval.

Owner-reported Pi 5 at `bd2fb9d` (25 Dec 2026): 60 Camera tests OK (0.205 s), Web service active and no matching active Vision Worker before test; discovery exact CAM01 IMX708 `/base/axi/pcie@1000120000/rp1/i2c@80000/imx708@1a`. `BENCH_PREVIEW_PASS`, two distinct generations, 100 frames/99 slot replacements/100 observed sensor timestamps each, first/last JPEG decoded, slot cleared each, owner released; 640x360 requested 10 FPS. Cycle 1: 10.516 s/9.509 FPS, max poll 620.615 ms, max JPEG 29099 B, start/stop 122.849/3.358 ms; cycle 2: 9.982 s/10.018 FPS, max poll 101.522 ms, max JPEG 28624 B, start/stop 51.885/3.121 ms. Combined acquisition 20.498 s (~9.76 FPS); first-cycle max poll includes startup-period acquisition, exact cause not measured. Bash time 21.269 s real, 0.963 s user, 0.176 s sys. GNU time absent, peak RAM not measured. A.1 functional local native target acceptance PASS. No still capture, storage, network/HUD, end-to-end video latency, prolonged load or image-quality qualification. Exact D.4 final clean shutdown/configuration restoration not independently confirmed by this report; no active matching Worker before probe is not proof of rollback. Web active before test only. A.2 separate approval.

## V06.A.2 — Capture Priority — 25 Dec 2026

Owner approved same-owner capture priority. Opt-in CameraManager(preview_priority=True), default false keeps existing Worker/standalone capture unchanged. Only a new authorized, admitted operation pauses a streaming Preview; refusal/capacity/conflict and settled replay do not touch the live slot. Stop clears the slot before native work. Existing profile, AF, BEFORE_EXPOSURE authority, original DNG/sidecar, reservation and durable ACK are unchanged. After successful save, explicit provider resume stops the still stream, clears configured/focused and capture-ready, starts a new Preview generation with the same native owner. Confirmed unused cancellation may restore only if provider READY/owns_device true; failed cancellation, uncertain capture or pending storage leave preview stopped. Explicit same-request storage retry never re-exposes and does not implicitly restore; a later explicit preview recovery is outside this failure path. Native start/stop error or uncertain request release prevents automatic restart. Restoration failure after durable ACK reports independent preview_recovery FAILED/BLOCKED and logs bounded diagnostic; still remains COMPLETED and replay returns exact receipt. No new state on existing wire; manager opt-in used only by local probe. No Worker/IPC/Web/HUD/deployment/storage schema/Authority/processing change.

Executor Python 3.12.16 and 3.13.5: 77 Camera (60 prior + 17 priority/probe), 104 Storage, 32 Processing, 18 Authority, 22 Capture Execution PASS each (506 executions). Actual SQLite/filesystem and fake native lifecycle; tests verify one owner, new generations, commit before resume, repeat/replay/conflict/capacity/authority, safe cancellation, stop/AF/capture/storage faults, failed cancellation, failed still-stop/preview-start after durable ACK, encoded still preserved on native request-release failure, unchanged default manager, full fake probe and nonempty-root refusal. Executor's <30 GiB filesystem required test-only zero-reserve Catalogue injection for fake probe; real probe preserves existing default reserve. No physical native mode switch yet.

Target: confirm D.4 final clean shutdown and exact Web configuration restoration (still open), no active camera Worker. Fresh dedicated private ~/yorik-cam01-* root, system Python `vision.capture_priority_probe --root <new root> --device-id <exact CAM01 ID> --frames 10`; fixed L09 only, one actual capture. Decode first/last JPEG each phase, verify fresh generations, paused empty slot in FOCUSING/ACQUIRING/SAVING, full negotiated still geometry in committed sidecar, exact settled receipt, both file hashes/sizes, replay leaves preview slot/receipt unchanged, owner released, clean storage shutdown with zero reservations/unsettled/pending. Independently check DNG native geometry using installed LibRaw tooling. Probe measures capture wall incl. restoration, pause/restore/AF/ACK timings, host inter-frame publication gap (includes probe work, not network latency), pre/post FPS. No new package, actual fault injection, power-loss, visual quality, sustained load, concurrent processing, network/HUD qualification. A.2 target pending; A.3 separate approval.

Owner-reported Pi 5 at `20d8c63` (25 Dec 2026): 77 Camera tests OK (0.285 s), expected injected preview restore warnings; Web active before/after, no matching active Worker before probe. Native A.2 `BENCH_CAPTURE_PRIORITY_FAILED`: initial 10 JPEG frames decoded (6.6 FPS including startup), native stream negotiated from 640x360 preview to 4608x2592 raw sensor mode, then AF_FAILED (autofocus returned non-success, not reported timeout). PREVIEW_RESTORE_FAILED/BLOCKED as designed; manager FAILED_UNSTARTED, no capture dispatched/receipt, owner released, clean shutdown true, zero reserved bytes/unsettled commits/pending media. Wall 10.796 s, 0.454 s user/0.311 s sys. Isolated root `/home/yorick/yorik-cam01-priority-4Z7Xhw`, request `preview-priority:8542b1cc-cbb6-4102-802c-e4db432f5b0d`. Functional target acceptance not achieved; fault containment observed. Exact cause unconfirmed. Picamera2 v0.3.39 source autofocus_cycle explicitly requests Auto + Start then observes Scanning and Focused/Failed/Idle; stop drains completed requests. Do not remove AF/authority fence, change profile or retry exposure to mask fault. Next isolate plain still AF vs preview→stop→still AF on unchanged well-lit textured target, each fresh owner with explicit release and no DNG/storage; compare repeated outcomes before considering narrow transition fix. D.4 final rollback evidence remains open.

Owner-reported follow-up on Pi 5 (25 Dec 2026), unchanged `20d8c63` code: isolated AF comparison DIRECT_STILL 1.110/1.017 s, PREVIEW_TO_STILL 1.080/1.086 s, all four PASS and RELEASED; transition fault not reproduced, prior optical/scene-related cause plausible but unconfirmed. Full A.2 retest `BENCH_CAPTURE_PRIORITY_PASS`: same owner, 10 decoded JPEGs before/after, distinct generations b0969196-cbdd-4b0e-9f4d-c4a59a57cab0 / 7b61be61-6a46-4c94-a3ad-dbccf7eb315f; observed 6.6/9.679 FPS (10-frame samples include startup). Capture wall 1984.022 ms including resume, host inter-frame publication gap 2128.819 ms (probe workload, not network latency); admission 10.070, preview pause 2.901, prepare 27.791, autofocus 1080.141, capture+encoding 577.920 (encoding 438.474), registration 47.905, publication 133.013, ACK 31.581, preview resume 55.789 ms. Stages PREPARING/FOCUSING/ACQUIRING/SAVING, settled receipt, both hashes/sizes verified, replay unchanged, owner released, clean shutdown true, zero reserved/unsettled/pending, Web active; Bash time 5.152 s real/0.879 user/0.261 sys. BENCH root `/home/yorick/yorik-cam01-priority-w7o924`, operation 6bd6bb3c-9944-4e40-931d-cee0a9791e10, frame 0191df75-bc2f-4f7f-a7b8-75ee398195aa, original 9cac803e-a326-4510-b87e-dd48851050d2 (23,888,608 B, SHA-256 1948333fd272525dd57f279aba08f1ac537b0bdbe762dd3cc4a94dd7c3efde34), sidecar ee4082aa-ae56-42bb-a53a-96fb3af7146e (2280 B, SHA-256 0c0b65791c16f63c8c7a347adb5ed2dc02295d7d3d3f3165d4835af971ef0b7c). Sidecar native AF focused=true, sensor timestamp 6685875957000, 49,977 us, gain 1.122807, observed WB 2.30/1.35, lux estimate 276.465, focus FoM 1698, configured 10-bit sensor. Independent `raw-identify -v`: IMX708 one RAW image, DNG 1.4.0.0, full/image/output 4608x2592, BGGR, shutter 1/20 s, RawDataUniqueID equals sidecar sensor timestamp, WB 2.2999/1/1.35. DNG EXIF timestamp epoch and ISO/lens fields zero/unavailable; authoritative capture time and actual settings remain sidecar, do not interpret zero as measurement. A.2 functional isolated native acceptance PASS; prior failure retained as evidence of correct fail-closed behavior, no code/profile change. No optical quality, sustained repetition, actual power loss, deployed Worker/network/HUD or peak RAM qualification. D.4 final operational rollback evidence remains open. A.3 separately approved scope required.

## V06.A.3.1 — Worker Preview integration — 25 Dec 2026

Owner approved A.3.1 Worker Integration. Explicit --bench-preview independent of --bench-capture; default Worker remains no camera acquisition, no preview endpoint. Existing owner initializes preview only after storage recovery; CaptureExecution idle callback polls at most one native preview request between admitted capture/lookup jobs, no condition lock over native I/O, no second camera owner, no pending frame queue. One already in-flight preview poll can delay a new capture admission's execution until it returns (existing 2 s native wait, not whole-call deadline). Existing CameraManager priority enabled only with preview; stop signal suppresses post-commit restore; existing authority and durable receipt unchanged. Read-only immutable provider slot is sampled by IPC under existing lifecycle lock; camera ERROR/blocked capture/shutdown expose no JPEG. No additional producer thread. Existing IPC thread services control first, then at most one nonblocking preview exchange; no shared command/video queue, though bounded serialization shares scheduling. Separate owner-private preview.sock and endpoint lock; explicit offline --reconcile-preview-endpoint, no implicit unlink/rebind. A fatal bulk endpoint fault retires only that endpoint, logs error and requires explicit restart; command service remains available. YCL default 64 KiB/HWM4 unchanged, explicit per-endpoint bounds up to 1 MiB; preview bound 512 KiB JPEG + 4096 B transport envelope, HWM1 per peer, not global memory guarantee. Add distinct PreviewRequest/Reply messages to existing vision_worker_v1.proto; command messages unchanged. Exact camera/worker generation required, optional paired preview generation/sequence cursor, current frame only, UNCHANGED/no JPEG for exact cursor, stale cutoff 500 ms host-publication age checked on both ends, WAITING/PAUSED/STOPPED/ERROR/STALE carry no old bytes. In-flight replies sampled before invalidation cannot be retracted; future bridge must obey freshness/availability. No HTTP, Web Backend, HUD, deployed service, storage schema, processing or new dependency changes.

Executor Python 3.12.16 and 3.13.5: 78 Camera, 104 Storage, 32 Processing, 18 Authority, 23 Capture Execution PASS each (510 executions); two added local tests verify stop suppression after durable ACK and admitted capture priority after one gated idle poll. All changed Python sources syntax checked. New tests/test_vision_preview.py (8 typed/actual IPC scenarios including >64 KiB frame/unchanged cursor, stale/paused/no bytes, generation/target/cursor rejection, fake native full two-channel authorized capture, control size and slow-reader isolation); NOT run in executor, no pyzmq/Protobuf/protoc available. Existing IPC regressions also pending Pi. No claim of wire or native Worker acceptance yet.

Target: regenerate both existing proto modules using system protoc into new private GEN, PYTHONPATH repository + GEN, run test_vision_*.py and test_ycl_*.py under system Python and existing Web venv, camera/storage tests under system Python. Confirm D.4 final clean shutdown and exact Web rollback evidence (still open) and no active Worker before native. In fresh private ~/yorik-vision-* root run system Python vision.worker --bench-preview --bench-capture --device-id exact CAM01; tests/accept_vision_preview.py --root root --bench-capture in system Python uses explicit local BENCH only and drives one authorized typed capture with two fences, 10 decoded frames before/after, gap/current sequence after slow reader, wrong worker generation rejected, control alive, PAUSED with no bytes before exposure, new generation and exact replay receipt. Targeted SIGTERM exact Worker PID, wait for VISION_WORKER_CLEAN_STOP, both sockets absent, Web active; no service reconfiguration. A.3.1 target pending, A.3.2 separate approval.

Owner-reported Pi 5 at `40f7494` (25 Dec 2026): generated typed contracts; Vision 137 tests OK in 4.401/4.343 s and YCL 57 in 1.065/1.066 s (system/Web runtime), Camera 78 in 0.278 s (system); 466 executions, no skips. Expected injected capture/preview/provider/storage/refusal logs, not operational failures. Native `BENCH_WORKER_PREVIEW_PASS`, fresh private root `/home/yorick/yorik-vision-preview-cEjeJ2`, Worker generation c57c0780-05e6-4d39-99e8-a835779239d6, 10 decoded preview samples before/after, generation 224cbfac-e9ea-4ba8-a736-351917386c18 → 6a1783a2-ff7e-4bb1-92f5-ed303f0b7cd2, last sequence 10 each, 6.665/9.619 FPS short initial/post-capture samples (includes startup). Intentional slow reader advanced four sequences, generation fence true, PAUSED/no frame at exposure authority fence, exact durable receipt replay unchanged. Capture operation 784959ca-0924-422f-bd3e-b9a203300dc0, frame 93cd9acb-f987-4e5c-8791-713869c2114d, DNG 157a7570-cea4-478e-83e4-d1107efa998a, sidecar c779ed40-a5aa-4efc-a49b-46b15bf1953f. Native logs show same camera owner, 640x360 → 4608x2592 → 640x360, DNG encoding 423.050 ms, camera stopped/closed successfully; VISION_WORKER_CLEAN_STOP (provider release, clean Catalogue shutdown and normal IPC cleanup path), Web active. No separate post-exit socket existence/DB/hash check reported for this fixture; existing receipt fence and A.2 independent DNG checks not repeated. A.3.1 functional local native and software acceptance PASS; no Web Backend bridge, authorized network video, HUD, long sustained load, native faults, actual power loss or end-to-end video qualification. Exact D.4 final operational rollback evidence remains open; no deployed Web changes here. A.3.2 separate approval.

## V06.A.3.2 — private Web Preview Gateway — 25 Dec 2026

Owner approved; implemented in [Web source handover](../web/Developing.md): explicit opt-in, independent bounded read-only IPC owner and current frame freshness, reconnect/generation fence, no browser route. Existing Worker, capture and deployed services unchanged. Local focused regression evidence and target procedure in Web handover. Pi acceptance pending; A.4 separate approval.

Owner-reported Pi 5 at `b8cff26` (26 Dec 2026): corrected-path full Web regression 316/316 OK (113.286 s), Web active. Expected injected errors and denials incl. preview cleanup fault/cursor mismatch. Native `BENCH_WEB_PREVIEW_GATEWAY_PASS` in fresh `/home/yorick/yorik-vision-gateway-uc6rkd`, two sequential preview-only Workers, 10 distinct frames per cycle and first/last JPEG decoded, different Worker and preview generations, slow-reader sequence advance 6 each, control status OK with capture disabled, both clean stops/socket absence, gateway closed, Web active. Loss observed 301.113/210.784 ms after child exit; not end-to-end outage latency. Both short sample rates 4.991 FPS include startup/discovery/reconnect and therefore do not measure steady-state throughput. Existing control poll while preview enabled is 10 ms and Web polling nominal 100 ms; no bottleneck established. Measure warm steady-state frames separately in A.4 acceptance before optimization. SEND_TIMEOUT while Worker absent is expected. A.3.2 functional isolated target acceptance PASS; actual authorized HTTPS stream, simultaneous capture through Web, sustained load, tablet and production video remain unqualified. D.4 final operational rollback evidence remains open. A.4 implementation requires separate scope approval.

## V06.A.4 — authorized diagnostic MJPEG — 26 Dec 2026

Owner approved; implemented fixed CAM01 read-only HTTPS MJPEG through [Web handover](../web/Developing.md). Bounded per-session stream, source age/generation fences, no Observer BENCH access or lease requirement, no HUD/Worker/deployment changes. Local software/TLS fake-source checks passed; native isolated HTTPS acceptance pending and B.1 separate approval. See Web handover for test scope and limitations.

Owner-reported Pi 5 at `74f387b` (26 Dec 2026): full Web regression 328/328 OK in 114.609 s, expected injected transport/authority/cleanup warnings, Web active. Native `BENCH_HTTPS_PREVIEW_PASS`, fresh `/home/yorick/yorik-vision-video-S1ZFLl`, existing Web unchanged. Inspector/Developer concurrent 50 warm frames each, same Worker 1c328833-6703-4249-806e-20753a69a028 / preview c8c0ecfd-be43-4080-b50b-59ac56f27a05 generations, 10.005/10.003 FPS, JPEG 2.399/2.398 Mbit/s, zero sequence skips. Publication-to-receive min/median/max 70.276/83.487/99.075 and 68.758/83.263/98.858 ms; acquisition-to-receive 72.832/86.047/101.687 and 71.313/85.823/101.470 ms, same-host monotonic samples only (not display/network latency). Slow reader next sequence advance 1, age 388.846/388.641 ms: previously handed-off TCP/HTTP bytes can buffer despite no application queue. 31 Control heartbeats, RTT min/median/max 0.979/1.116/3.596 ms, no lease failure. Web RSS 61888→63152 KiB, peak 63152, CPU 1.87% of one core; Worker 79952→80336 KiB, peak 80336, 4.34% of one core over measured interval. Logout stream end 17.449 ms/zero buffered parts, Worker stop stream end 0.099 ms/zero buffered parts measured after stop; clean Worker/Web shutdown and unchanged existing service as required by harness. A.4 functional isolated native HTTPS acceptance PASS. Not Wi-Fi/tablet/render latency, sustained multi-camera load, simultaneous actual capture via Web, or production transport qualification. D.4 final operational rollback evidence remains open. Owner clarified five cameras and up to five terminals and asked about Observer; existing role limits already 1 Inspector, 1 Developer, 3 Observers. Two streams and Observer denial are strictly current single-CAM01 BENCH limits, not the target architecture. Whether to permit read-only BENCH live video for Observer before Mission scoping is a separate permission decision; no code or policy change in this evidence update.

## V06.B.1 — current CAM01 MainHUD — 26 Dec 2026

Owner approved five independent viewers incl. three read-only BENCH Observers, current CAM01 only before scaling and final audit. [Web handover](../web/Developing.md) records bounded video/status and local five-slot selector integration, executor regression, target build and isolated acceptance. Other cameras unavailable; no camera/command/mission/recording expansion or claim of B.2/B.3 completion. Target pending.

Owner-reported Pi 5 at `12068d8` (26 Dec 2026): frontend production build PASS, Python Web 330/330 OK; Node 180/184 (four Backend subprocess startup failures from wrong Python interpreter, rerun with Web venv). Isolated five-viewer native `BENCH_HTTPS_PREVIEW_PASS`: 250 warm frames, 10.013–10.026 FPS per viewer, zero skips, one shared source, aggregate JPEG 12.156 Mbit/s, acquisition-to-receive viewer medians 77.703–78.474 ms (same host), Control RTT median/max 1.092/8.210 ms. Existing Web unchanged. Interactive HUD preflight stopped on existing Vision/Media configuration, before any Worker or override creation; D.4 rollback still unconfirmed. B.1 HUD/Wi-Fi and Node rerun pending; no five-camera qualification. See [Web handover](../web/Developing.md) for measurements and limitations.


### R02.D.3.A — BENCH Web path retired

Direct WSS capture submission and its local Web Power/Network conflict probes are removed; runtime CaptureGateway is unconditionally disabled. The audited BENCH gateway and receipt helpers remain isolated regression material until R03/R04 decides reuse or deletion. D.3.4/D.4 deployed direct Web acceptance CLIs are retired; do not use their old instructions. Storage, camera providers and Worker unchanged. VISION-DEBT-05/07 and related findings remain open pending authoritative SCH/SSM/Storage integration and target verification.

### R03.C.3 — coordinated diagnostic capture source and target gate (27 December 2026)

Bind the existing CAM01 owner-thread CameraManager and CaptureExecution to supervised SCH camera grant, using advisory work notice and two one-use correlated permits at ADMISSION and BEFORE_EXPOSURE. Use L09_DIAGNOSTIC@1 (same settings as tested L09_BENCH@1), canonical request identity, actual independent Storage writer/spool, LIVE authority and TEST material purpose with no mission. Preview remains one owner, restored by existing manager, and independent of Storage; loss of SCH generation retires the Vision authority with its supervised worker. Direct private legacy capture mutations are unavailable in LIVE composition, isolated BENCH unchanged. Exact uncertain-result reconciliation consults existing Storage reader without new exposure; no automatic replay. The 12 existing/added Camera–Storage integration cases passed locally, including an actual diagnostic file pair with fake camera and same-ID replay. No real camera qualification yet. R03.C target gate at deployment/sch/accept_diagnostic_capture.py; R04 HUD and remaining camera slots not changed.

### R03.C — actual target acceptance (27 December 2026)

Actual CAM01 L09_DIAGNOSTIC@1 shot and restored STREAMING preview verified on Pi 5; AF-focused evidence and original hash verified. R03.C real diagnostic slice PASS; first confirmed-unstarted attempt was followed by explicit new request after owner added light. Next R04.A authorized selected preview; real tablet rendering/quality remains open. [Central evidence](../docs/ENGINEERING_HISTORY.md#r03c--real-diagnostic-cam01-acceptance-27-december-2026).


### R04 — combined diagnostic Vision HUD source gate (27 December 2026)

Existing preview read endpoint now supports header-only worker generation discovery; Web receives no Vision control/spool capability. Actual camera provider stays the owner. Native diagnostic photo JPEG reuses observed WB and existing LibRaw processing in Storage. Actual selected CAM01 preview, browser render and quality pending.


### R04 follow-up — owner clarification (27 December 2026)

Actual R03.C durable evidence retained; owner confirms quality of actual UI photo and Android live preview. iPad-specific symptom remains unqualified; owner investigates, no preview modifications in this block. Diagnostic group must support all five targets including CAM05, independent of Mission panorama; individual shots only, report per-target and group terminal request-to-durable-confirmation latency without exposure replay. Separate confirmed hardware details and selected versioned preset; only L09_DIAGNOSTIC@1 currently has real operational evidence, BENCH variants not automatically promoted. Current single CAM01 authority remains unchanged until targeted SCH/worker contract and approval/acceptance. Archive/indicators/latency staged first; group and preset realization remain OPEN.


### R04 follow-up B — diagnostic group source integration (27 December 2026)

The current CAM01 operational recipe and Vision worker remain unchanged. Authenticated Control WSS exposes read-only L09_DIAGNOSTIC@1 metadata from the existing profile definition, not the BENCH variants. The terminal stages one bounded group of up to five selected cameras with correlated immutable native Request IDs; existing SCH individually authorizes each exact camera/profile tuple. Current native capability accepts CAM01 only; other slots remain unqualified and must report native rejection. No changes to camera provider, preview, Storage writer, actual native capabilities or Mission. All-five physical capture and independently qualified per-camera presets require later hardware integration. B is source-only; see [Web checkpoint](../web/Developing.md), Pi acceptance pending.

### R04.E.1 — permanent recipe catalogue and Configuration Manager persistence (27 December 2026)

Owner approved a robot-wide retained selection, not a terminal preference. Owner also requested the three permanent recipes be named by purpose. The R04.D display contained two equal parameter tuples (L09_BENCH and L09_DIAGNOSTIC); the third distinct, measured reference is L05 automatic WB from the [CAM01 bench report](../docs/Build_Development/05_Vision/CAM01_Bench_Test_Report.md). New stable operational identities: `L05_AUTO@1` (Auto, AWB), `L09_FAST@1` (Fast, neutral 4500 K single frame, default upon explicit provisioning), and `L09B_QUALITY@1` (Quality, cold 6500 K RAW processing reference). All retain 4608×2592, 50,000 µs, gain 1.1228070259094238, AF before each exposure; manual WB 2.30/1.35 and 2.72/1.10. Auto uses the actual AwbEnable control without sending ColourGains, not simulated gains or automatic exposure. Historical BENCH and R03.C identities/receipts are unchanged. Fast/Quality designate purpose, not demonstrated latency/defect-detection differences; differentiated processing/burst and field qualification are not part of this source foundation.

§19.K conformance: `libraries/configuration.py` is a logical single-owner persistence module, no RPC/service or second arbiter; first registered parameter `vision.capture.preset` in `vision/configuration.py`, operational domain, Vision owner, Inspector/Developer, IDLE_ONLY. Explicit provisioning (not boot fallback), restore after domain confirmation, bounded JSON snapshot with active and previous revisions, owner-only 0700 directory/0600 file, strict IDs/schema/value, expected-revision CAS, request/source/role and commit timestamp, positive local applicability callback, same-value no-op, correlated latest replay, atomic local replace plus file/directory fsync. No secret, Web write or physical action; failed confirmation leaves prior revision; unconfirmed persistence blocks the store until reconciliation. No cross-device atomicity claim. This first source-only block changes no LIVE admission, registry revision, deployed state or UI. Executor Python 3.12.16: configuration 9, camera 92, Storage Catalogue 20, capture execution 23, Vision authority 18, Storage service 7 (169 distinct executions), all passed. Fake camera and temporary files only; real AWB application and optical quality not verified. No purchases or inferred hours.

R04.E.2 — coordinated source integration (27 December 2026). Command Registry 6 adds `vision.preset.select` on the existing SCH command ledger and Vision capability; the owner applies and durably confirms the expected revision in IDLE, without replay or exposure. Data Registry 10 adds `vision.configuration.capture_preset` as ON_CHANGE readback (1 s owner acquisition, 3 s freshness). The private state on the configured NVMe is explicitly provisioned once with L09_FAST@1. Web has no file write or local preference authority. Live Storage accepts the three new immutable operational recipes; historical exact lookups remain supported. The existing camera group, hardware binding, preview transport, archive and power behavior are unchanged. One coordinated target release is prepared; actual native protobuf/YCL build, target installation, a capture with each preset, cross-terminal readback and persistence across reboot remain open. No optical quality or speed improvement is inferred from the recipe names.

R04.E target installation evidence (27 December 2026): `SCH_CONFIGURATION_ISOLATED_WIRE_PASS`, `SCH_CAPTURE_ISOLATED_WIRE_FENCES_PASS`, `R04E_RELEASE_READY`; Registry 10 / Command 6, L09_FAST@1 / configuration revision 1. Isolated checks used synthetic readback/receipt; installation requested no exposure or power action. Owner reports functional operation; individual per-recipe physical measurements and explicit cross-terminal/reboot evidence were not separately supplied. Remaining owner-requested work is Web presentation only; no provider, configuration schema or archive change.
