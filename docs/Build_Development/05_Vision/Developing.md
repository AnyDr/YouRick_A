# SubS05 · Vision and data

## Current operational checkpoint — 27 December 2026

R03.A/B C6.2/C7 and R03.C real CAM01 durable DNG/JSON accepted. R04 diagnostic Photo/Viewer, TEST archive, selected-camera diagnostics, Registry 10 global preset configuration installed; owner accepted function and final Vision layout. Only CAM01 physical capture qualified. Android preview works; Safari investigation remains deferred, no transport workaround. Keep source/receipt unchanged. Remaining multi-camera, individual optical quality/time qualification, Mission/processing/export follow [canonical audit](../EngineeringAudit.md). Prior temporary C1–C7 proposal has been consolidated; do not repeat accepted work.

Earlier checkpoints below are historical evidence; follow the current canonical plan for new work.

## Current handover — 26 December 2026 (paused)

Operational Core acceptance at `57401b7`; see [consolidated corrective plan](../EngineeringAudit.md). G0/R02.G before R03.A Storage authority + R03.B CAM01 Manager, then real SCH capture executor and Vision HUD, then durable diagnostic photo and full-resolution MediaViewer. No changes to camera/Storage source in Registry 7 correction. MainHUD only CAM05; CAM01 in System Status Vision diagnostics. No fabricated Mission or five-camera acceptance; iPad preview defect and old D.4 final cleanup evidence remain open.

## Current checkpoint — 26 December 2026

**Critical audit accepted; V06.B.1 remains open.** See [Audit](https://github.com/AnyDr/YouRick_A/blob/a3c42ec2d50b3c9fcd66b2ed9be5b7b86ac83583/docs/Build_Development/05_Vision/Audit.md) (47 findings, baseline 723d682) and [Remediation Plan](https://github.com/AnyDr/YouRick_A/blob/a3c42ec2d50b3c9fcd66b2ed9be5b7b86ac83583/docs/Build_Development/05_Vision/RemediationPlan.md) for the governing future sequence. Freeze additional camera integration and unapproved browser transport changes. Next engineering work: system-level command/state/mission ownership and core design (R01; [M1](../04_Core_Integration/Developing.md), [Robot Logic](../08_Robot_Logic/Developing.md)), then minimal common core and shared durable Storage boundary. The first restricted camera milestone is actual CAM01 video on tablet, authorized manual photo via HUD, durable TEST archive and full-native-resolution viewing (R04); no production Mission or five-camera acceptance. All subsequent implementation requires separate approval. iPad defect and earlier D.4 final rollback remain unconfirmed; previous isolated PASS evidence below is historical and scope-limited.

## Current checkpoint — 24 December 2026

**CAM-01 bench complete; V04.G — ACCEPT for continued development (owner decision).** Camera Module 3 Standard / IMX708 remains the inspection-camera technology. One native CSI channel on Pi 5 only; no claim of production inspection quality or qualification of other camera nodes. No operational media service, network/auth/control changes or motion integration.

All test conditions, L01–L14 data, methodology, evidence references, full-resolution original/derivative comparison archive, measured capture timing, limitations and provisional calculations are consolidated in [CAM-01 bench test report](CAM01_Bench_Test_Report.md). Older engineering history entries referring here are still traceable via that report.

- V01/V02: isolated Pi 5 and camera stack audited, first IMX708 detected.
- V03: single-photo, lighting, exposure, WB, ISP processing, RAW development and burst tests completed. Representative inspection photos reviewed; no physical composite sample available. Camera accepted by owner; actual defect detection and photometric qualification remain open.
- Distance-aware Adaptive Lighting & Capture architecture approved by owner: front LiDAR look-ahead geometry, planned local range sensors at the camera row, per-sector feed-forward and camera feedback, under existing MAN/AUTO ownership. See [§08.6.1](../../en/08_Inspection_Lighting.md) and §§05/09/21. No implementation; LED flux, preset bounds, sensor models/placement and AF burst policy remain to be agreed/tested. Key bench figures embedded in the report.
- 25 December 2026: owner approved procurement of four Waveshare TOF Laser Range Sensors (SKU 18301) for qualification, one candidate per inspection-camera sector. Connect directly to Pi 5 via one shared 3.3 V UART in addressed query mode; no additional MCU. Power from the EKM002 dedicated compute converter's 5.1 V output through a protected branch. Typical estimate 4 × 58 mA = 232 mA (~1.18 W at 5.1 V); verify actual peak current, wiring, 5 A converter headroom including Pi and USB loads, and sensor 5.2 V maximum including ripple before energizing. Exact UART allocation, IDs, physical geometry, mutual optical interference, composite range/validity and qualification remain open. No purchase confirmed or hardware tests performed. [Sensor](https://www.waveshare.com/TOF-Laser-Range-Sensor.htm) · [EKM002](https://docs.electrokit.com/en/modules/EKM002/).
- Owner-retained isolated Pi Restart/Shutdown exception applies only to the single CSI-camera bench. Reassess/disable before integrating other robot hardware.
- V05.A approved on 24 December 2026. [Contracts and V05.B plan](ImplementationPlan.md#5-v05a-decisions--24-december-2026). B.1 catalogue and admission implemented; executor and owner-reported Pi tests 20/20 PASS (Pi: 0.120 s). See [Storage handover](../../../storage/Developing.md). B.2 publication implemented after scope approval; executor and owner-reported Pi tests 49/49 PASS (20 catalogue + 29 publication/migration; Pi: 0.250 s). B.3 implemented after owner approval of clean/dirty startup policy; executor and owner-reported Pi tests 74/74 PASS (49 regression + 25 recovery/migration; Pi: 1.697 s; includes 12 abrupt process-exit subcases). B.4 target NVME_TEST_PASS: 30 normal operations and one recovery, 261 verified files, zero pending/reserved; median active storage 185.742/698.928/1385.537 ms for 1/4/8. Clean startup zero records/bytes. Retain algorithm until camera integration; full results/limits in Storage handover. C.1 provider/interface and Picamera2 adapter implemented after owner approval; executor 25/25 provider and 74/74 storage regression tests PASS; Pi discovery and two-cycle owner probe PASS, identical capabilities, native 4608×2592; target storage 74/74 PASS (1.735 s), target provider regression 25/25 PASS (0.004 s). See [Vision source handover](../../../vision/Developing.md). C.2 owner-approved and implemented: one system-Python bench capture manager with model-independent provider, immutable working original/JSON, durable ACK and persistent request deduplication. Executor and owner-reported target 48/48 camera and 74/74 storage tests PASS (Pi: 0.114 s / 1.651 s); C.3 target physical acceptance PASS: first DNG/JSON 2169.894 ms through ACK, independent LibRaw 4608×2592 decode/hash and SQLite checks, same-request replay 27.319 ms without camera acquisition, five repeated captures with one owner (median 1881.013 ms, warm median 1847.31 ms), ten verified repeat files, zero pending/reserved, clean shutdown. Peak process RSS 394,080 KiB, 46.6→49.9 °C, no throttling, Web active at samples. Full evidence/limits in [Vision source handover](../../../vision/Developing.md). V05.C complete in isolated scope; next V05.D approval. No automatic archive scan; explicit power lifecycle and diagnostic UI integration deferred. No physical capture in executor or service changes; physical evidence from owner. V09 remains gated by V08 and separate permission.
- Pending optical field tests: actual composite, calibrated illumination and detail target, lighting geometry, banding, adaptive control, stop-to-resume critical path including safe original storage, concurrent resource/thermal behavior. No production thresholds assumed.

[§03](../../en/03_Storage.md) · [§05](../../en/05_Inspection_Cameras.md) · [§06](../../en/06_Course_and_Zoom_Camera.md) · [§08](../../en/08_Inspection_Lighting.md) · [§19](../../en/19_Software_Architecture.md) · [Video & Media](../01_Operator_HUD/VideoMedia.md)

Owner inventory at Pi 526e2e8 vs main f873e13 (documentation/resources only). No tracked edits reported, untracked deployment/network/__pycache__/. yorik-web active as yorick, 30 s stop timeout, isolated power opt-in true. System Python 3.13.5 imports Picamera2 0.3.39 and libcamera 0.8.0, Web venv lacks both. SQLite available in both. NVMe ext4 rw,noatime, 869 GiB available, RAM 6.8 GiB available, 46.6 °C, throttled=0x0. PipeWire/WirePlumber hold descriptors. No proven acquisition conflict, leave unchanged and verify exclusive capture at C. Developer-selectable adaptive CCT approved per §08, unimplemented.

## Next system development priority — owner decision

After current CAM01 integrated acceptance (V08), prioritize **System Command
Hub (SCH) and its command/authority layer** per chapters 19 and 21, before
additional camera-provider/robot subsystem integration. V09 remains separately
gated. Keep interim V05.D capture control development-only and narrow:
reuse current authorization, expose the existing executor contract and do
not invent a replacement SCH, command registry or arbitration layer.
If avoiding duplication requires deferral, agree that before implementation.

D.1 dependency audit (owner output): system Python and Web venv both lack
zmq and google.protobuf; protoc not on PATH. No installation or service
change performed; agree exact setup before implementation.

- 25 December 2026: D.1.1 dependency compatibility PASS (owner output).
  System PyZMQ 26.4.0 / Protobuf runtime 4.21.12 / protoc 3.21.12;
  Web PyZMQ 27.3.0 / Protobuf 7.37.1, both libzmq 4.3.5.
  Actual system ROUTER ↔ Web DEALER local IPC, same generated schema,
  typed roundtrip and optional-field presence PASS. Four new APT packages,
  no upgrades/removals; Web requirements pinned. Web service active,
  no hardware access or service changes; pip check/Web regression output
  not supplied. Next D.1.2 concrete scope approval; see Vision handover.

- 25 December 2026: D.1.2 approved/implemented minimal permanent YCL
  Protobuf liveness/headers and bounded local transport, no hardware or
  command policy. Executor schema/wire and framing tests PASS on both
  runtime versions; actual Unix socket creation prohibited by executor
  (EPERM), Pi full 34-test suites and cross-runtime check pending.
  Camera 48/48, storage 74/74 regression PASS. See
  [YCL source handover](../../../libraries/ycl/Developing.md).

- D.1.2 target initial system tests 32/34, pip check PASS; two clean
  rebind/restart errors from native socket pathname retained after close.
  Normal owner cleanup corrected without removing pre-existing socket
  protection; target 38/38 per runtime and cross-runtime retest pending.

- 25 December 2026: D.1.2 owner-reported target retest PASS after
  correction: system 38/38 (1.046 s), Web 38/38 (1.044 s),
  WEB_YCL_ROUNDTRIP_PASS and YCL_CROSS_RUNTIME_PASS. ERR-002 closed
  for normal rebind; local HEAD not pasted (expected 03ed668).
  D.1.3 Camera Worker scope approval next; abrupt endpoint recovery,
  service integration and full Web regression still open.

- 25 December 2026: D.1.3 owner-approved isolated Camera Worker
  implemented: independent IPC and Camera/Storage owner threads,
  typed read-only status, original health compatibility, existing
  storage recovery and clean shutdown. No acquisition and default-deny
  capture authority; unresolved commits preserved and reported as error.
  Executor 23/23 new tests and available 26/26 YCL tests per runtime,
  camera 48/48 and storage 74/74 PASS; actual Unix bind refused EPERM
  before catalogue open. Pi two-cycle worker acceptance and full target
  regression pending. See [Vision handover](../../../vision/Developing.md).
  Next D.1.4 scope approval after target evidence.

- 25 December 2026: D.1.3 owner-reported target at 50a7049 PASS:
  Worker 23/23 each (0.061 s), YCL 38/38 each (1.044 s), Camera 48/48
  (0.115 s), Storage 74/74 (1.666 s), pip check PASS; 244 executions.
  VISION_WORKER_TARGET_PASS, two actual clean startup/shutdown cycles
  STARTUP then SKIPPED_CLEAN, new generations and stale rejection,
  camera unowned/capture not ready, zero catalogue operations/media,
  Web active at final sample. Fixture retained; full evidence in
  [Vision handover](../../../vision/Developing.md). D.1.4 scope approval
  next; no camera/operational service/power-loss or Web-load claim.

- 25 December 2026: D.1.4 owner-approved explicit Linux stale endpoint
  reconciliation implemented using existing YCL lock, kernel registration
  and native refusal probe, identity recheck; normal startup still fences
  stale node. Isolated CLI does not open storage or camera. Target harness
  tests actual isolated SIGKILL, stale/duplicate/live fences and restart,
  separate sealed/partial synthetic fixtures, idle CPU/RSS and Web RTT.
  Executor 67/67 available YCL/Vision tests per runtime, camera 48/48,
  storage 74/74 PASS; actual native endpoint test EPERM. Target 288
  test executions and VISION_RECOVERY_TARGET_PASS pending, no physical
  capture or power loss. [Vision handover](../../../vision/Developing.md).

- 25 December 2026: D.1.4 owner target at 985e5a7 PASS, all 288
  test executions and VISION_RECOVERY_TARGET_PASS. Actual SIGKILL and
  explicit IPC recovery, old generation rejection/client retirement,
  duplicate/live/stale fences PASS. Initial/restart/reconcile/clean stop
  184.850/163.206/151.844/163.643 ms, idle RSS 34 MiB, 0.333% of one
  core (3 s), 50 Web status median 0.160145 ms. Sealed synthetic 163,840 B
  recovered and receipt persisted; incomplete 1024 B prefix retained,
  no receipt, ACTIVE/reservation preserved. Web active at both samples.
  Full evidence/limits in [Vision handover](../../../vision/Developing.md).
  V05.D.1 complete; D.2 scope approval next.

- 25 December 2026: D.2.1 owner-approved Storage Read Interface
  implemented in existing storage package, short read-only SQLite WAL
  snapshots by Media ID, committed/settled receipt and latest metadata,
  historical availability/expected SHA, safe bounded file reads without
  writer lock or mutation. Executor 30/30 reader on both available Python
  versions, 104/104 storage total and 48/48 camera PASS; synthetic
  acceptance harness smoke PASS. Actual pre-existing CAM01 bench DNG/JSON
  read via target Web venv pending; no routes/roles/camera/service changes.
  [Storage handover](../../../storage/Developing.md). D.2.2 scope approval
  after target evidence.

- 25 December 2026: D.2.1 target at 635ed98 PASS (182 test executions,
  STORAGE_READ_TARGET_PASS). Existing CAM01 DNG 23,888,608 B and JSON
  2236 B independently verified, 23.622287/2.909522 ms local read through
  hash, context and logical catalogue unchanged, CLEAN_SHUTDOWN retained,
  Web active at both samples. No new media/camera access, HTTP or
  authorization qualification. [Storage handover](../../../storage/Developing.md).
  D.2.2 scope approval next.

- 25 December 2026: D.2.2 owner-approved Media Gateway implemented in
  existing Web Backend, authenticated fixed Media ID API, single Range,
  bounded reads, exact session revocation fence, no extra archive or
  authority. Observer deny until authoritative current Mission; no
  thumbnail/playback association yet. Executor available Web 156/156 PASS (24 new), 104
  storage and 48 camera PASS, target Web regression pending. No service
  activation or camera access. [Web handover](../../../web/Developing.md).
  Owner requested exact temporary-integration register: [VISION-DEBT-01..07](../../../vision/Developing.md#temporary-integration-register-owner-request).
  Next D.2.3 isolated real CAM01 HTTPS acceptance after target tests and
  scope approval.

- 25 December 2026: D.2.2 target e7d8a8f PASS (pip check clean,
  24 media tests standalone, 287 Web including same 24, 104 Storage,
  48 Camera; 463 executions; Web active at both samples). Expected
  fault-injection logs, not live OS operations. No actual media route
  deployment, camera or real HTTPS file transfer tested.
  [Web handover](../../../web/Developing.md). D.2.3 scope approval next;
  temporary integration register remains open.

- 25 December 2026: owner approved D.2.3 on existing 8000 HTTPS service
  (no additional Backend/port/certificate). Test client added for known
  C.3 DNG/JSON, real authorization, range, abort/re-read and unchanged
  catalogue; executor synthetic TLS acceptance core PASS, 24 Gateway
  tests PASS. Target one controlled Web restart and explicit existing
  EnvironmentFile bench root, actual HTTPS/HUD verification pending.
  [Web handover](../../../web/Developing.md). VISION-DEBT-02 stays open.

- 25 December 2026: D.2.3 owner-reported actual existing port 8000
  MEDIA_HTTPS_TARGET_PASS, all six stages. CAM01 C.3 DNG/JSON hashes,
  exact Range, role/old cookie and post-abort full read verified;
  unchanged catalogue/context/CLEAN_SHUTDOWN. DNG 72.909–74.322 ms
  local through hash, same active PID, RSS +3120 KiB, 830 ms CPU in
  0.926 s including auth. No physical capture or Wi-Fi qualification;
  manual HUD smoke not explicitly reported. [Web handover](../../../web/Developing.md).
  V05.D.2 backend accepted; D.3 scope approval next.

- 25 December 2026: owner confirmed normal HUD operation after D.2.3;
  manual UI smoke accepted as reported. V05.D.2 complete, D.3 scope
  agreement remains open. No code change.

- 25 December 2026: D.3.1 owner approved fixed Capture contract and
  targeted conflict gates (no blanket power/network disable). Vision
  proto additive typed start/status/decision, bounded single-use two
  checkpoint fence, durable receipt semantics and explicit activity;
  current Worker still deny-all, no command dispatch or power/network
  changes. Executor pure 18/18 per Python version, 48 camera/104 storage
  PASS; 18 wire checks written but protoc/protobuf/PyZMQ unavailable in
  executor, target compile and both runtime tests pending. [Vision handover](../../../vision/Developing.md).

- 25 December 2026: owner-reported D.3.1 target at `021246d` PASS:
  Vision 62 and YCL 57 per runtime, camera 48, storage 104 (390 test
  executions); Web service active. Deliberate fault-injection logs;
  no physical capture/command dispatch qualified. D.3.1 complete;
  D.3.2 detailed scope approval next. [Vision handover](../../../vision/Developing.md).

- 25 December 2026: D.3.2 owner-approved single-slot Camera Worker
  execution implemented on existing owner thread; default hardware CLI
  remains deny-all, injected profile with fake provider only in tests.
  Explicit authority checkpoints, typed activity, settled receipt and
  bounded historical lookup; no new writer/queue/transport or schema change.
  Executor 21 new and 18 existing pure Vision tests per runtime, camera
  48 and storage 104 PASS; 9 typed/IPC tests written and syntax checked,
  Pi dependencies/target verification pending. No physical capture or Web,
  Power/Network changes. [Vision handover](../../../vision/Developing.md).

- 25 December 2026: owner-reported D.3.2 target at `6e93fad` PASS:
  Vision 92 and YCL 57 per runtime, camera 48, storage 104 (450 executions);
  includes actual private IPC with fake provider in both runtimes. Web active.
  Deliberate fault-injection logs; no physical CAM01, live Web capture command
  or power/network action qualification. D.3.2 complete; D.3.3 subsequently approved and implemented below. [Vision handover](../../../vision/Developing.md).

- 25 December 2026: D.3.3 implemented after approval: existing Control WSS,
  lease/session and YCL handoff, two fresh authority checkpoints, BENCH
  GET status and targeted existing Power/Network admission gates. No new
  registry/transport or service, default disabled. Web regression 300
  (299 pass, one native IPC skip), final focused checks and 48 camera/104
  storage PASS. Pi final 301 Web and native fake-provider IPC, read-only
  network observation pending; no deployment/physical acquisition.
  Exact VISION-DEBT-02/05/07 hooks updated in [Vision handover](../../../vision/Developing.md).
  D.3.4 requires separate approval after target acceptance.

- 25 December 2026: owner-reported D.3.3 Pi target at `d829f1f` PASS:
  pip check clean; Web 301 (110.596 s), Vision 92 (3.327/3.340 s),
  YCL 57 (1.061/1.064 s) per system/Web runtime, camera 48 (0.114 s),
  storage 104 (1.866 s), all OK (751 test executions, no skips).
  Actual private IPC fake-provider path passed; read-only existing root
  network observation NETWORK_CAPTURE_IDLE=True, Web active at sample.
  Expected injected fault logs; no real CAM01 acquisition, deployed
  Capture Gateway or physical power/network action qualified. D.3.3
  software/isolated target verification complete. D.3.4 scope approval
  next. [Vision handover](../../../vision/Developing.md).

- 25 December 2026: D.3.4 owner-approved explicit isolated L09 BENCH CLI
  opt-in and actual HTTPS/WSS acceptance client implemented. Default worker
  remains deny-all; existing authority and one owner preserved. Executor
  14 focused Web (13 PASS/1 native skip), camera 48, storage 104, authority
  18, owner execution 21 PASS; two CLI tests written, target required.
  Physical capture, configured service and clean shutdown verification
  pending. Owner reminder: existing HUD camera placeholder remains open
  until actual V06/V07 status/preview integration, not forced READY. See
  [Vision handover](../../../vision/Developing.md).

- 25 December 2026: owner-reported D.3.4 at 08aabed: 202 test executions
  PASS and actual CAM01_WSS_CAPTURE_PASS, one physical DNG+JSON, full
  observed completion 5267.820 ms, AF 3971.177 ms at estimated 9.017 lux,
  FocusFoM 2 (quality not qualified). Exact replay same receipt, hashes
  locally and HTTPS, one operation/frame, two media, zero reservations/
  unsettled. D34_CLEAN_SHUTDOWN_PASS clean marker, verified files and
  endpoint absent. Final Web active/backup equality and actual Worker
  clean-stop marker not separately in pasted excerpt. Configuration paste
  failure resolved without source code change. See [Vision handover](../../../vision/Developing.md).
  D.4 targeted historical read-only retrieval across new runtime/session
  proposed, no new exposure. HUD remains open V06/V07.

Owner follow-up, 25 Dec 2026: VISION_WORKER_CLEAN_STOP,
WEB_CONFIG_RESTORED (exact backup comparison) and Web service active
reported. Together with D34_CLEAN_SHUTDOWN_PASS, provider release, settled
storage and rollback to existing Web configuration verified. D.3.4
complete within isolated scope; no new capture, no live HUD integration.
D.4 targeted historical read-only retrieval requires separate approval.

## V05.D.4 — Historical capture retrieval — 25 Dec 2026

Owner approved reuse of the settled D.3.4 fixture only. `web/tests/accept_capture_recovery.py` verifies fresh Worker generation (SKIPPED_CLEAN, IDLE, camera unowned before/after), new existing Web process, fresh Inspector HTTPS session, anonymous/Observer denial, bounded historical GET lookup and exact receipt, local/HTTPS hashes, metadata and unchanged catalogue counts/rows. No WSS control or capture command, no production source change. Executor focused Web 16 tests (15 PASS, one native IPC skip); Pi target and separate clean shutdown/configuration restoration pending. This tests historical retrieval of an already settled operation, not loss of an in-flight capture response. All existing temporary integration debts remain open.

Owner-reported Pi at a961b43: 16 focused Web tests (1.041 s), all OK; CAM01_HISTORICAL_RECOVERY_PASS. New Worker generation 8016eb8f-2ab0-418d-85a5-d4c48095dd1f (PID 13657), new Web PID 13761; historical status BUSY at 61.953 ms, exact COMPLETED receipt at 171.441 ms. DNG 23,888,608 B and sidecar 2234 B matched original SHA-256 locally (22.713/2.545 ms) and via existing HTTPS (76.294/11.392 ms). Catalogue unchanged (1 operation/frame, 2 media, zero reservations/unsettled), Worker SKIPPED_CLEAN/IDLE and camera unowned before/after, RSS 35024 KiB unchanged; Web RSS 52288 to 63040 KiB. No new capture command. Local Pi HTTPS, settled historical result only, not in-flight response loss or HUD/Wi-Fi validation. Final D4_CLEAN_SHUTDOWN_PASS and WEB_CONFIG_RESTORED/service active after rollback not yet explicitly reported; owner requested next stage. D.4 historical retrieval accepted on evidence, operational cleanup confirmation remains open. V05.E detailed scope to be reviewed before production code changes.

## V05.E.1 — Capture Profiles — 25 Dec 2026

Owner approved versioned isolated BENCH catalogue and one active profile per Worker. L09_BENCH@1 unchanged; L09B_BENCH@1 adds bench-derived WB R/B 2.72/1.10 with otherwise identical settings. Explicit `--bench-capture --bench-profile L09B_BENCH@1`; legacy opt-in selects L09; no opt-in remains deny-all. Unknown revisions or selection without opt-in rejected before storage preparation. Existing manager, provider, authority, durable receipt, wire and Web unchanged. Historical status stays independent of selected profile; conflicting/inactive CaptureStart cannot re-expose. Executor both Python versions camera 51/owner execution 22/authority 18/storage 104 PASS (390 executions); native target CLI/wire tests pending. No physical L09B qualification, production profile or adaptive lighting; E.2 separate approval. See [Vision handover](../../../vision/Developing.md).

Owner-reported Pi target at `230fd23` (25 Dec 2026): Vision 96 tests in 3.473/3.471 s and YCL 57 in 1.059/1.062 s per system/Web runtime; Camera 51 in 0.143 s, Storage 104 in 1.814 s. All OK, no skips (461 executions). Includes explicit L09B composition, invalid-profile/revision/opt-in refusal, native IPC and historical lookup regression. Expected injected authority/provider/storage failures and CLI usage errors, not operational failures. Web service `active` at final sample. E.1 software target acceptance PASS. No physical acquisition or optical qualification, deployment change or E.2 implementation; D.4 final clean shutdown/configuration restoration still not independently confirmed by this test.

## V05.E.2.1 — Processing Engine — 25 Dec 2026

Owner confirmed Pi install of only libraw-bin and imagemagick-7.q16; native CLI available, Web active. Implemented isolated hash-pinned BENCH DNG/sidecar → L12_AHD_CHROMA_USM@1 → RGB16 lossless TIFF + provenance; source hashes rechecked, explicit observed WB, geometry and native tool limits. No catalogue/write authority, camera, Web or background queue changes. Executor 6 processing tests PASS in each Python runtime, camera 51/storage 104 PASS; native synthetic 4608x2592 ImageMagick path verified (4.994 s, not Pi/DNG timing). LibRaw full target DNG processing and visual/quality/resource verification pending. See [Vision handover](../../../vision/Developing.md).

Owner-reported Pi 5 at `8b42978` (25 Dec 2026): 6 processing tests OK in 0.070 s; real D.3.4 DNG + JSON processed with `BENCH_PROCESSING_COMPLETE`, RGB16 TIFF 4608x2592 (54,832,358 B), original hashes unchanged and Web `active`. Decode/verify 1239.211 ms, filter/verify 10142.314 ms, total 11557.843 ms. E.2.1 functional target acceptance PASS; one real image, no repeat determinism, visual-quality, peak RAM/CPU or sustained-load qualification; no new capture, catalogue publication or service configuration changes. E.2.2 remains subject to scope approval. [Vision handover](../../../vision/Developing.md).

## V05.E.2.2 — Catalogue integration — 25 Dec 2026

Owner approved isolated E.2.2 catalogue integration. Offline `vision.processing_catalogue` resolves a committed BENCH DNG/JSON pair via MediaReader, rehashes source, invokes existing engine, durably publishes separate WORKING TIFF/report set with cross-operation source links and versioned provenance, persistent deduplication and exact prepared bytes for restart; same receipt on replay. Existing Catalogue/Publication/Recovery and schema unchanged, partial/corrupt stage retained and no false ACK. One writer, one private workspace, provisional 2 GiB headroom above reserve, no camera/service/Web/scheduler change. Executor 18 processing, 51 camera, 104 storage, 18 authority, 22 execution PASS per Python runtime (426 executions); native synthetic filter-to-Catalogue PASS, actual Pi LibRaw integration pending. Target isolated copy/read-only source, first publication plus replay and clean shutdown. [Vision handover](../../../vision/Developing.md).

Owner-reported Pi 5 target at `1166693` (25 Dec 2026): 18 processing tests OK in 0.297 s; isolated D.3.4 BENCH catalogue copy, first `BENCH_DERIVATIVE_COMMITTED` in 12.129 s real (15.577 s user, 0.360 s sys), replay in 0.185 s real (0.139 s user, 0.017 s sys); flags false/true, identical request ID, exact receipt/membership/commit timestamp, Media IDs, sizes and hashes, both files COMMITTED and both clean_shutdown true; Web active. TIFF 54,832,358 B, SHA-256 identical to E.2.1, confirming repeat byte reproducibility for this source/recipe/target; report 2,884 B. E.2.2 functional target acceptance PASS. No new exposure or deployed configuration change; one source only, no visual quality, peak RAM, sustained load or actual power-loss qualification. E.3 remains subject to scope approval. [Vision handover](../../../vision/Developing.md).

## V05.E.3 — Offline scheduler — 25 Dec 2026

Owner approved on-demand offline BENCH Scheduler: existing Catalogue additive schema 4 via explicit init (schema 3 remains default), 1024 outstanding including FAILED, 4096 record history bound, single active job, exact request/source/recipe dedup, persistent FIFO/PAUSED mode and durable receipt-only completion. Explicit run/pause at boundary/resume/retry; restart reconciles committed output without codec or requeues interrupted work paused, retained storage evidence blocks unrelated jobs. Existing owner lock/Publication/Recovery, no dependencies/capture/Web/HUD/IPC/deployment changes. Executor 32 processing, 51 camera, 104 storage, 18 authority, 22 execution PASS per Python runtime (454 executions). Target five historical C.3.4 BENCH captures on isolated copy: 2+3 jobs across clean pause/reopen, duplicate admission, hashes/receipts and Web active; pending. Live capture priority integration remains separate. [Vision handover](../../../vision/Developing.md).

Owner-reported Pi 5 target at `8940e27` (25 Dec 2026): 32 processing tests OK in 0.669 s; isolated C.3.4 five-capture copy `/home/yorick/yorik-processing-e3-XAumWL/storage`. Explicit init PAUSED/clean; first two jobs completed in 21.551 s wall (28.258 user/0.790 sys), clean PAUSED with 3 QUEUED; fresh resume three jobs in 32.109 s wall (42.289 user/1.068 sys), PAUSED with 5 COMPLETED, 0 QUEUED/PROCESSING/FAILED. Third empty run no processing events and identical completed IDs/attempts; all five actual jobs attempt 1, replay false, 5 distinct durable operation receipts and 10 distinct output media IDs, all reported clean_shutdown true; Web active. Job elapsed min/median/max/mean 10618.928/10665.001/10738.035/10670.143 ms, sum 53350.717 ms; summed processing-command wall 53.660 s excluding initialization/enqueue/empty run. E.3 functional target acceptance PASS, V05.E isolated software scope complete; no new capture or deployed configuration. No independent post-run hash/DB count audit or duplicate enqueue on this target command (covered by existing source/receipt fences and executor checks); no sustained-load, peak RAM, image-quality, actual power-loss or concurrent capture qualification. V06 separate scope approval; D.4 final operational cleanup confirmation remains open before another physical capture. [Vision handover](../../../vision/Developing.md).

## V06.A.1 — Current-frame Live Preview — 25 Dec 2026

Owner approved staged V06. Fixed isolated BENCH profile 640x360 JPEG, requested 10 FPS, 3 native buffers, queue=False, no raw stream; one existing Picamera2 owner, bounded 512 KiB latest-frame slot, generation/sequence, explicit lifecycle, failure invalidation and no capture-ready grant. Stop before still configure; no implicit still/preview switching, Worker/IPC/Web/HUD/deployment or storage changes. Executor 60 Camera, 104 Storage, 32 Processing, 18 Authority, 22 Capture Execution PASS per Python runtime. Native Pi probe 2 x 100 frames pending D.4 operational cleanup confirmation, no live Worker; A.2 separate approval. See [Vision handover](../../../vision/Developing.md). E.3 throughput concern remains open: extrapolated ~122 min per 680 frames vs owner-estimated 60 min inspection; serial 5.29 s/frame would match 60 min, not a qualified target. No processing change.

Owner-reported Pi 5 at `bd2fb9d` (25 Dec 2026): 60 Camera tests OK (0.205 s), Web service active and no matching active Vision Worker before test; discovery exact CAM01 IMX708 `/base/axi/pcie@1000120000/rp1/i2c@80000/imx708@1a`. `BENCH_PREVIEW_PASS`, two distinct generations, 100 frames/99 slot replacements/100 observed sensor timestamps each, first/last JPEG decoded, slot cleared each, owner released; 640x360 requested 10 FPS. Cycle 1: 10.516 s/9.509 FPS, max poll 620.615 ms, max JPEG 29099 B, start/stop 122.849/3.358 ms; cycle 2: 9.982 s/10.018 FPS, max poll 101.522 ms, max JPEG 28624 B, start/stop 51.885/3.121 ms. Combined acquisition 20.498 s (~9.76 FPS); first-cycle max poll includes startup-period acquisition, exact cause not measured. Bash time 21.269 s real, 0.963 s user, 0.176 s sys. GNU time absent, peak RAM not measured. A.1 functional local native target acceptance PASS. No still capture, storage, network/HUD, end-to-end video latency, prolonged load or image-quality qualification. Exact D.4 final clean shutdown/configuration restoration not independently confirmed by this report; no active matching Worker before probe is not proof of rollback. Web active before test only. A.2 separate approval.

## V06.A.2 — Capture Priority — 25 Dec 2026

Owner approved same-owner capture priority. Opt-in CameraManager(preview_priority=True), default false keeps existing Worker/standalone capture unchanged. Only a new authorized, admitted operation pauses a streaming Preview; refusal/capacity/conflict and settled replay do not touch the live slot. Stop clears the slot before native work. Existing profile, AF, BEFORE_EXPOSURE authority, original DNG/sidecar, reservation and durable ACK are unchanged. After successful save, explicit provider resume stops the still stream, clears configured/focused and capture-ready, starts a new Preview generation with the same native owner. Confirmed unused cancellation may restore only if provider READY/owns_device true; failed cancellation, uncertain capture or pending storage leave preview stopped. Explicit same-request storage retry never re-exposes and does not implicitly restore; a later explicit preview recovery is outside this failure path. Native start/stop error or uncertain request release prevents automatic restart. Restoration failure after durable ACK reports independent preview_recovery FAILED/BLOCKED and logs bounded diagnostic; still remains COMPLETED and replay returns exact receipt. No new state on existing wire; manager opt-in used only by local probe. No Worker/IPC/Web/HUD/deployment/storage schema/Authority/processing change.

Executor Python 3.12.16 and 3.13.5: 77 Camera (60 prior + 17 priority/probe), 104 Storage, 32 Processing, 18 Authority, 22 Capture Execution PASS each (506 executions). Actual SQLite/filesystem and fake native lifecycle; tests verify one owner, new generations, commit before resume, repeat/replay/conflict/capacity/authority, safe cancellation, stop/AF/capture/storage faults, failed cancellation, failed still-stop/preview-start after durable ACK, encoded still preserved on native request-release failure, unchanged default manager, full fake probe and nonempty-root refusal. Executor's <30 GiB filesystem required test-only zero-reserve Catalogue injection for fake probe; real probe preserves existing default reserve. No physical native mode switch yet.

Target: confirm D.4 final clean shutdown and exact Web configuration restoration (still open), no active camera Worker. Fresh dedicated private ~/yorik-cam01-* root, system Python `vision.capture_priority_probe --root <new root> --device-id <exact CAM01 ID> --frames 10`; fixed L09 only, one actual capture. Decode first/last JPEG each phase, verify fresh generations, paused empty slot in FOCUSING/ACQUIRING/SAVING, full negotiated still geometry in committed sidecar, exact settled receipt, both file hashes/sizes, replay leaves preview slot/receipt unchanged, owner released, clean storage shutdown with zero reservations/unsettled/pending. Independently check DNG native geometry using installed LibRaw tooling. Probe measures capture wall incl. restoration, pause/restore/AF/ACK timings, host inter-frame publication gap (includes probe work, not network latency), pre/post FPS. No new package, actual fault injection, power-loss, visual quality, sustained load, concurrent processing, network/HUD qualification. A.2 target pending; A.3 separate approval. See [Vision handover](../../../vision/Developing.md).

Owner-reported Pi 5 at `20d8c63` (25 Dec 2026): 77 Camera tests OK (0.285 s), expected injected preview restore warnings; Web active before/after, no matching active Worker before probe. Native A.2 `BENCH_CAPTURE_PRIORITY_FAILED`: initial 10 JPEG frames decoded (6.6 FPS including startup), native stream negotiated from 640x360 preview to 4608x2592 raw sensor mode, then AF_FAILED (autofocus returned non-success, not reported timeout). PREVIEW_RESTORE_FAILED/BLOCKED as designed; manager FAILED_UNSTARTED, no capture dispatched/receipt, owner released, clean shutdown true, zero reserved bytes/unsettled commits/pending media. Wall 10.796 s, 0.454 s user/0.311 s sys. Isolated root `/home/yorick/yorik-cam01-priority-4Z7Xhw`, request `preview-priority:8542b1cc-cbb6-4102-802c-e4db432f5b0d`. Functional target acceptance not achieved; fault containment observed. Exact cause unconfirmed. Picamera2 v0.3.39 source autofocus_cycle explicitly requests Auto + Start then observes Scanning and Focused/Failed/Idle; stop drains completed requests. Do not remove AF/authority fence, change profile or retry exposure to mask fault. Next isolate plain still AF vs preview→stop→still AF on unchanged well-lit textured target, each fresh owner with explicit release and no DNG/storage; compare repeated outcomes before considering narrow transition fix. D.4 final rollback evidence remains open.

Owner-reported follow-up on Pi 5 (25 Dec 2026), unchanged `20d8c63` code: isolated AF comparison DIRECT_STILL 1.110/1.017 s, PREVIEW_TO_STILL 1.080/1.086 s, all four PASS and RELEASED; transition fault not reproduced, prior optical/scene-related cause plausible but unconfirmed. Full A.2 retest `BENCH_CAPTURE_PRIORITY_PASS`: same owner, 10 decoded JPEGs before/after, distinct generations b0969196-cbdd-4b0e-9f4d-c4a59a57cab0 / 7b61be61-6a46-4c94-a3ad-dbccf7eb315f; observed 6.6/9.679 FPS (10-frame samples include startup). Capture wall 1984.022 ms including resume, host inter-frame publication gap 2128.819 ms (probe workload, not network latency); admission 10.070, preview pause 2.901, prepare 27.791, autofocus 1080.141, capture+encoding 577.920 (encoding 438.474), registration 47.905, publication 133.013, ACK 31.581, preview resume 55.789 ms. Stages PREPARING/FOCUSING/ACQUIRING/SAVING, settled receipt, both hashes/sizes verified, replay unchanged, owner released, clean shutdown true, zero reserved/unsettled/pending, Web active; Bash time 5.152 s real/0.879 user/0.261 sys. BENCH root `/home/yorick/yorik-cam01-priority-w7o924`, operation 6bd6bb3c-9944-4e40-931d-cee0a9791e10, frame 0191df75-bc2f-4f7f-a7b8-75ee398195aa, original 9cac803e-a326-4510-b87e-dd48851050d2 (23,888,608 B, SHA-256 1948333fd272525dd57f279aba08f1ac537b0bdbe762dd3cc4a94dd7c3efde34), sidecar ee4082aa-ae56-42bb-a53a-96fb3af7146e (2280 B, SHA-256 0c0b65791c16f63c8c7a347adb5ed2dc02295d7d3d3f3165d4835af971ef0b7c). Sidecar native AF focused=true, sensor timestamp 6685875957000, 49,977 us, gain 1.122807, observed WB 2.30/1.35, lux estimate 276.465, focus FoM 1698, configured 10-bit sensor. Independent `raw-identify -v`: IMX708 one RAW image, DNG 1.4.0.0, full/image/output 4608x2592, BGGR, shutter 1/20 s, RawDataUniqueID equals sidecar sensor timestamp, WB 2.2999/1/1.35. DNG EXIF timestamp epoch and ISO/lens fields zero/unavailable; authoritative capture time and actual settings remain sidecar, do not interpret zero as measurement. A.2 functional isolated native acceptance PASS; prior failure retained as evidence of correct fail-closed behavior, no code/profile change. No optical quality, sustained repetition, actual power loss, deployed Worker/network/HUD or peak RAM qualification. D.4 final operational rollback evidence remains open. A.3 separately approved scope required.

## V06.A.3.1 — Worker Preview integration — 25 Dec 2026

Owner approved A.3.1 Worker Integration. Explicit --bench-preview independent of --bench-capture; default Worker remains no camera acquisition, no preview endpoint. Existing owner initializes preview only after storage recovery; CaptureExecution idle callback polls at most one native preview request between admitted capture/lookup jobs, no condition lock over native I/O, no second camera owner, no pending frame queue. One already in-flight preview poll can delay a new capture admission's execution until it returns (existing 2 s native wait, not whole-call deadline). Existing CameraManager priority enabled only with preview; stop signal suppresses post-commit restore; existing authority and durable receipt unchanged. Read-only immutable provider slot is sampled by IPC under existing lifecycle lock; camera ERROR/blocked capture/shutdown expose no JPEG. No additional producer thread. Existing IPC thread services control first, then at most one nonblocking preview exchange; no shared command/video queue, though bounded serialization shares scheduling. Separate owner-private preview.sock and endpoint lock; explicit offline --reconcile-preview-endpoint, no implicit unlink/rebind. A fatal bulk endpoint fault retires only that endpoint, logs error and requires explicit restart; command service remains available. YCL default 64 KiB/HWM4 unchanged, explicit per-endpoint bounds up to 1 MiB; preview bound 512 KiB JPEG + 4096 B transport envelope, HWM1 per peer, not global memory guarantee. Add distinct PreviewRequest/Reply messages to existing vision_worker_v1.proto; command messages unchanged. Exact camera/worker generation required, optional paired preview generation/sequence cursor, current frame only, UNCHANGED/no JPEG for exact cursor, stale cutoff 500 ms host-publication age checked on both ends, WAITING/PAUSED/STOPPED/ERROR/STALE carry no old bytes. In-flight replies sampled before invalidation cannot be retracted; future bridge must obey freshness/availability. No HTTP, Web Backend, HUD, deployed service, storage schema, processing or new dependency changes.

Executor Python 3.12.16 and 3.13.5: 78 Camera, 104 Storage, 32 Processing, 18 Authority, 23 Capture Execution PASS each (510 executions); two added local tests verify stop suppression after durable ACK and admitted capture priority after one gated idle poll. All changed Python sources syntax checked. New tests/test_vision_preview.py (8 typed/actual IPC scenarios including >64 KiB frame/unchanged cursor, stale/paused/no bytes, generation/target/cursor rejection, fake native full two-channel authorized capture, control size and slow-reader isolation); NOT run in executor, no pyzmq/Protobuf/protoc available. Existing IPC regressions also pending Pi. No claim of wire or native Worker acceptance yet.

Target: regenerate both existing proto modules using system protoc into new private GEN, PYTHONPATH repository + GEN, run test_vision_*.py and test_ycl_*.py under system Python and existing Web venv, camera/storage tests under system Python. Confirm D.4 final clean shutdown and exact Web rollback evidence (still open) and no active Worker before native. In fresh private ~/yorik-vision-* root run system Python vision.worker --bench-preview --bench-capture --device-id exact CAM01; tests/accept_vision_preview.py --root root --bench-capture in system Python uses explicit local BENCH only and drives one authorized typed capture with two fences, 10 decoded frames before/after, gap/current sequence after slow reader, wrong worker generation rejected, control alive, PAUSED with no bytes before exposure, new generation and exact replay receipt. Targeted SIGTERM exact Worker PID, wait for VISION_WORKER_CLEAN_STOP, both sockets absent, Web active; no service reconfiguration. A.3.1 target pending, A.3.2 separate approval. See [Vision handover](../../../vision/Developing.md).

Owner-reported Pi 5 at `40f7494` (25 Dec 2026): generated typed contracts; Vision 137 tests OK in 4.401/4.343 s and YCL 57 in 1.065/1.066 s (system/Web runtime), Camera 78 in 0.278 s (system); 466 executions, no skips. Expected injected capture/preview/provider/storage/refusal logs, not operational failures. Native `BENCH_WORKER_PREVIEW_PASS`, fresh private root `/home/yorick/yorik-vision-preview-cEjeJ2`, Worker generation c57c0780-05e6-4d39-99e8-a835779239d6, 10 decoded preview samples before/after, generation 224cbfac-e9ea-4ba8-a736-351917386c18 → 6a1783a2-ff7e-4bb1-92f5-ed303f0b7cd2, last sequence 10 each, 6.665/9.619 FPS short initial/post-capture samples (includes startup). Intentional slow reader advanced four sequences, generation fence true, PAUSED/no frame at exposure authority fence, exact durable receipt replay unchanged. Capture operation 784959ca-0924-422f-bd3e-b9a203300dc0, frame 93cd9acb-f987-4e5c-8791-713869c2114d, DNG 157a7570-cea4-478e-83e4-d1107efa998a, sidecar c779ed40-a5aa-4efc-a49b-46b15bf1953f. Native logs show same camera owner, 640x360 → 4608x2592 → 640x360, DNG encoding 423.050 ms, camera stopped/closed successfully; VISION_WORKER_CLEAN_STOP (provider release, clean Catalogue shutdown and normal IPC cleanup path), Web active. No separate post-exit socket existence/DB/hash check reported for this fixture; existing receipt fence and A.2 independent DNG checks not repeated. A.3.1 functional local native and software acceptance PASS; no Web Backend bridge, authorized network video, HUD, long sustained load, native faults, actual power loss or end-to-end video qualification. Exact D.4 final operational rollback evidence remains open; no deployed Web changes here. A.3.2 separate approval.

## V06.A.3.2 — private Web Preview Gateway — 25 Dec 2026

Owner approved; implemented in [Web source handover](../../../web/Developing.md): explicit opt-in, independent bounded read-only IPC owner and current frame freshness, reconnect/generation fence, no browser route. Existing Worker, capture and deployed services unchanged. Local focused regression evidence and target procedure in Web handover. Pi acceptance pending; A.4 separate approval.

Owner-reported Pi 5 at `b8cff26` (26 Dec 2026): corrected-path full Web regression 316/316 OK (113.286 s), Web active. Expected injected errors and denials incl. preview cleanup fault/cursor mismatch. Native `BENCH_WEB_PREVIEW_GATEWAY_PASS` in fresh `/home/yorick/yorik-vision-gateway-uc6rkd`, two sequential preview-only Workers, 10 distinct frames per cycle and first/last JPEG decoded, different Worker and preview generations, slow-reader sequence advance 6 each, control status OK with capture disabled, both clean stops/socket absence, gateway closed, Web active. Loss observed 301.113/210.784 ms after child exit; not end-to-end outage latency. Both short sample rates 4.991 FPS include startup/discovery/reconnect and therefore do not measure steady-state throughput. Existing control poll while preview enabled is 10 ms and Web polling nominal 100 ms; no bottleneck established. Measure warm steady-state frames separately in A.4 acceptance before optimization. SEND_TIMEOUT while Worker absent is expected. A.3.2 functional isolated target acceptance PASS; actual authorized HTTPS stream, simultaneous capture through Web, sustained load, tablet and production video remain unqualified. D.4 final operational rollback evidence remains open. A.4 implementation requires separate scope approval.

## V06.A.4 — authorized diagnostic MJPEG — 26 Dec 2026

Owner approved; implemented fixed CAM01 read-only HTTPS MJPEG through [Web handover](../../../web/Developing.md). Bounded per-session stream, source age/generation fences, no Observer BENCH access or lease requirement, no HUD/Worker/deployment changes. Local software/TLS fake-source checks passed; native isolated HTTPS acceptance pending and B.1 separate approval. See Web handover for test scope and limitations.

Owner-reported Pi 5 at `74f387b` (26 Dec 2026): full Web regression 328/328 OK in 114.609 s, expected injected transport/authority/cleanup warnings, Web active. Native `BENCH_HTTPS_PREVIEW_PASS`, fresh `/home/yorick/yorik-vision-video-S1ZFLl`, existing Web unchanged. Inspector/Developer concurrent 50 warm frames each, same Worker 1c328833-6703-4249-806e-20753a69a028 / preview c8c0ecfd-be43-4080-b50b-59ac56f27a05 generations, 10.005/10.003 FPS, JPEG 2.399/2.398 Mbit/s, zero sequence skips. Publication-to-receive min/median/max 70.276/83.487/99.075 and 68.758/83.263/98.858 ms; acquisition-to-receive 72.832/86.047/101.687 and 71.313/85.823/101.470 ms, same-host monotonic samples only (not display/network latency). Slow reader next sequence advance 1, age 388.846/388.641 ms: previously handed-off TCP/HTTP bytes can buffer despite no application queue. 31 Control heartbeats, RTT min/median/max 0.979/1.116/3.596 ms, no lease failure. Web RSS 61888→63152 KiB, peak 63152, CPU 1.87% of one core; Worker 79952→80336 KiB, peak 80336, 4.34% of one core over measured interval. Logout stream end 17.449 ms/zero buffered parts, Worker stop stream end 0.099 ms/zero buffered parts measured after stop; clean Worker/Web shutdown and unchanged existing service as required by harness. A.4 functional isolated native HTTPS acceptance PASS. Not Wi-Fi/tablet/render latency, sustained multi-camera load, simultaneous actual capture via Web, or production transport qualification. D.4 final operational rollback evidence remains open. Owner clarified five cameras and up to five terminals and asked about Observer; existing role limits already 1 Inspector, 1 Developer, 3 Observers. Two streams and Observer denial are strictly current single-CAM01 BENCH limits, not the target architecture. Whether to permit read-only BENCH live video for Observer before Mission scoping is a separate permission decision; no code or policy change in this evidence update.

## V06.B.1 — current CAM01 MainHUD — 26 Dec 2026

Owner approved five independent viewers incl. three read-only BENCH Observers, current CAM01 only before scaling and final audit. [Web handover](../../../web/Developing.md) records bounded video/status and local five-slot selector integration, executor regression, target build and isolated acceptance. Other cameras unavailable; no camera/command/mission/recording expansion or claim of B.2/B.3 completion. Target pending.

Owner-reported Pi 5 at `12068d8` (26 Dec 2026): frontend production build PASS, Python Web 330/330 OK; Node 180/184 (four Backend subprocess startup failures from wrong Python interpreter, rerun with Web venv). Isolated five-viewer native `BENCH_HTTPS_PREVIEW_PASS`: 250 warm frames, 10.013–10.026 FPS per viewer, zero skips, one shared source, aggregate JPEG 12.156 Mbit/s, acquisition-to-receive viewer medians 77.703–78.474 ms (same host), Control RTT median/max 1.092/8.210 ms. Existing Web unchanged. Interactive HUD preflight stopped on existing Vision/Media configuration, before any Worker or override creation; D.4 rollback still unconfirmed. B.1 HUD/Wi-Fi and Node rerun pending; no five-camera qualification. See [Web handover](../../../web/Developing.md) for measurements and limitations.
