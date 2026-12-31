# SubS01 · Propulsion

**Progress — 28 December 2026:** H01.1–H01.3 protected bench qualification is sufficient for H01.4 source development, not operational acceptance. The owner connected the HAT–DJI CAN link and all four ESC/motor connections. The following evidence is owner-reported target output in the development session; no full field qualification is claimed.

- CAN0 = SPI0.0, MCP2518FD, 40 MHz; CAN1 reserve. Classic CAN 1 Mbit/s, sample point 0.750. DJI 0x202 RX, 0x201 TX, firmware v1.3.32.0. TX queue 128 was temporary during tests (baseline 10; ENOBUFS at 10); production queue and fault policy pending. CAN HAT powered from Pi 40-pin; external supply deferred.
- 3,329 valid protocol packets in normal capture; structured telemetry 299/6 s and 1000/20 s (~50 Hz). DJI battery is a distinct source for the DJI HUD battery. IMU reacts to tilt; native velocity/position may drift or become implausible when tilted, and are diagnostic rather than authoritative odometry.
- Wheel mapping command/ESC order FR, FL, RL, RR; physical forward signs +, -, -, +. 32768 counts/rev. Six-stage individually/all forward/reverse single-turn test PASS, maximum absolute target angle error 0.659 degrees. Nominal wheel diameter 100 mm owner-reported; loaded effective diameter and geometry not calibrated.
- Speed repeatability (four motors, forward/reverse, START/SUSTAIN, five repetitions): 12 RPM 0/80, 13/14/15 RPM each 80/80. Owner-approved preliminary working minimum 15 RPM and absolute command ceiling 950 RPM; 1000 RPM is manufacturer limit. High-speed ramp raw ESC reached 1074 RPM RL and triggered abort; simultaneous partial-window encoder means ~871–879 RPM. No qualified steady upper limit; no further bench speed experiments requested. Raw ESC and derived encoder speeds remain separate, with validity.
- At FL 15 RPM, no new speed commands with heartbeat active: continued rotation for 2 s. Suppressed all TX: verified zero TX with RX continuing; observed braking starts ~300–400 ms, settles ~600–700 ms (unloaded, sampled); heartbeat-only restoration produced no sustained movement during 4 s. Qualitative holding: disabled/lost heartbeat free to turn; enabled zero and restored heartbeat resist. No independently measured holding torque, slope retention or loaded stop envelope. Physical stop confirmed by owner for tests; recovery never authorizes replay.

**Development boundary:** protected, restrained bench for physical qualification; no normal operation authorization, no power/SSM/lease protection changes. Existing baseline power architecture remains; isolation and external HAT power qualification separate.

**Approved sequence:** H01.1 CAN hardware/SocketCAN; H01.2 genuine DJI telemetry; H01.3 command/loss qualification on protected bench; H01.4 Motion Service; H01.5 SCH/SSM integration; H01.6 SDH/Logger; H01.7 HUD; H01.8 manual-motion acceptance. Current wheel profile DJI Mecanum; no AUTO, Mission or Navigation expansion. H01.4 must implement both longitudinal Drive and lateral Slide (body vx/vy) plus yaw/Turn, combined-vector limiting, one shared profile and verified sign mapping; use exactly one inverse-kinematics path and derive custom odometry from encoders. Slide initially limited to 50% of operator Max Speed per §21; no independent axis clipping that distorts an allowed combined vector.

**H01.4.1 — native transport source hardening:** owner approved vendoring the pinned MIT library and documenting local changes. See [library README](../../../libraries/robomaster_can_controller/README.md). Local GCC 14.2 C++17 x86_64 compile/link and hardware-free regression tests PASS; no Pi build or actual bus test of modified code, no operational service installed. Source-only scope: descriptor, timeout, thread lifecycle, TX errors and queue overflow. Owner/transport boundary: future Motion Service owns the instance; no Web/SCH/SDH contract changes, no physical command admission. StopTransport is communication shutdown, not verified standstill. Remaining driver defects and acceptance gates are in the library README.

**H01.4.2 — RX protocol and diagnostics:** bounded stream framing, CRC8/CRC16 and resynchronization, 10-bit length, stale partial expiry, raw observed replies and host monotonic packet completion timestamp. Telemetry and observed replies route through a bounded RX queue; other diagnostic packets are counted without filling the application queue. RX overflow/callback failure stops transport. Diagnostics do not assert motion success, fresh required fields or controller readiness. Local GCC 14.2 x86_64 C++17 transport and stream regression PASS (including an actual packet from owner capture); stream regression ASan/UBSan PASS, no Pi/CAN execution. No external API or authority changes.

**Optional DJI power control — owner request, open:** investigate CAN-specific power-off and controller reboot separately from AUX shutdown. DJI [S1 manual](https://dl.djicdn.com/downloads/robomaster-s1/20200324/RoboMaster_S1_User_Manual_v1.8_EN.pdf) documents battery power button. Official SDK [quit](https://robomaster-dev.readthedocs.io/zh-cn/release_en/text_sdk/protocol_api.html) and [Robot.close/reset](https://github.com/dji-sdk/RoboMaster-SDK/blob/master/src/robomaster/robot.py#L1335-L1361) exit SDK mode / reset configuration, not verified controller reboot or battery power removal. No supported direct CAN command established. STOP/Disable and loss of heartbeat do not establish DJI power-off. Do not send speculative opcodes; existing power scope unchanged until separately qualified.

**H01.4.3 — TX policy / fallback deadline (29 December 2026):** STOP/Disable retained priority slots, latest-value drive slot and ten-entry ordinary FIFO, typed local enable gate after successful send, protective submission invalidates old drive and pending ordinary commands. Send and admission serialized under one owner lock; one packet may already be in flight, no atomic physical stop. Provisional 100 ms transport TTL (five nominal 20 ms command cycles) for pending drive/Enable and the last sent nonzero command; fresh enqueue alone cannot renew a previously sent command. Expiry/overflow faults inhibit further heartbeat; new object required for recovery. Zero or successful protective send clears active nonzero deadline, not proof of actual standstill. This lower-layer fallback is distinct from the SCH lease and future Motion Service watchdog. Admission bool and successful CAN send do not establish controller ACK or physical execution. Local x86_64 GCC 14.2 C++17 transport, stream and virtual-clock TX tests PASS; TX ASan/UBSan PASS (leak detection disabled); no Pi/CAN verification or operational admission. See [library README](../../../libraries/robomaster_can_controller/README.md).

**H01.4.4 — isolated DJI Adapter and Mecanum core (29 December 2026):** source at [core/motion](../../../core/motion). Future Motion Service is the sole lifecycle/command owner of one DJI instance, fixed CAN0, with mutex-protected snapshots from RX callbacks. No executable, IPC, registry, permission grant, installed unit, synthetic LIVE or production publisher. Ready requires running transport and coherent fresh ESC/battery data; IMU/attitude independently valid, native velocity/position retained as diagnostic. ESC freshness uses new per-wheel sequence stamps and monotonic host receipt, not packet callback frequency; provisional 5–25 ms interval and plausible 1000 RPM unwrap bound, 100 ms ESC/IMU/attitude age, 3 s battery age. Baseline, duplicate or invalid samples cannot establish velocity; raw ESC RPM remains separate from computed forward-normalized interval RPM. Standstill evidence requires a continuous 250 ms window with at most 64 total absolute counts per wheel; after STOP admission the whole window must start after request. Evidence means encoder stationarity, not a physical brake/holding guarantee or confirmed STOP ACK. Enable is explicit after fresh post-STOP stationarity; raw commands must be 0 or 15–950 RPM and have a source deadline at admission within 100 ms. Invalid/stale commands close the local enable gate and request STOP; transport fallback is separate, and the source deadline is not propagated to the TX scheduler yet. No independent service watchdog or controller ACK correlation yet; retain last raw reply with type, sequence and receipt, not interpreted success. Close suppresses transport, not proof of stop. No auto restart/replay.
 
One inverse/forward Mecanum model uses +x forward/+y left/+yaw CCW, FR/FL/RL/RR and verified forward signs +,-,-,+. Pure left Slide raw signs +,+,-,- and CCW Turn +,+,+,+ are mathematical X-roller expectations only, not hardware-qualified. Translation vector scales together with Slide 50% cap; yaw and peak wheel bounds applied, wheel ratios retained on saturation before integer quantization; sub-15 RPM nonzero wheel components are flagged rather than independently boosted. A future service must explicitly handle this low-speed feasibility condition before admission (including components quantized to zero). Nominal 100 mm wheel diameter; wheelbase and track are mandatory input and not guessed. Loaded effective diameter, directional slip and odometry integration remain open. Local GCC 14.2 C++17 x86_64 source compile/link, Mecanum axes/round-trip/limits and feedback wrap/stale/partial/implausible/standstill tests, offline adapter admission and all three existing vendor regressions PASS. Full local source ASan/UBSan motion tests PASS (leak detection disabled). CMake and Pi/actual CAN acceptance not run. Thresholds are provisional, not verified field limits.

**H01.4.5 — internal Motion Service / source deadlines / encoder odometry (29 December 2026):** owner supplied measured centre-to-centre wheelbase 200 mm and track 200 mm; original Mecanum profile uses these and nominal 100 mm diameter, shared by control and feedback odometry. Corrected stale §10 ESC order in both languages to the previously bench-verified FR, FL, RL, RR, forward signs +,-,-,+, no additional gear conversion for the observed wheel-turn count. Effective loaded geometry, slip and reference accuracy remain unqualified.

Single owner C++17 service state machine (no installed daemon or public IPC): Offline → WaitingFeedback → Stopping → Idle → Enabling → Armed. First genuine feedback precedes startup STOP so boot subscription messages are not flushed. Explicit arm only after fresh post-STOP encoder stationarity and permission; local Enable dispatch is observed separately from admission (not physical ACK). A nonzero request requires strictly increasing source sequence, present permission, finite bounded body target, feasible minimum wheel RPM, and original monotonic deadline within 100 ms. No pending motion replay; rejected sub-minimum vector/zero or permission loss requests STOP and clears target. No automatic rearm. Source deadline passed to vendor scheduler, min of source and local TTL, checked under sender lock; last sent nonzero retains its original deadline. One packet may already be in flight, not an atomic physical stop. Nominal 20 ms owner tick and immediate permission-loss trigger required; 5 s startup, 2 s STOP observation and 100 ms arm/command window provisional. Transport loss, stale required feedback, admission fault, watchdog expiry or failed STOP observation latch fault; best-effort protective STOP, transport closure if rejected. No rearm after fault; new instance and new authorization required. Normal coordinated shutdown still needs stop evidence and verified protective dispatch; immediate close only best effort, not a brake guarantee.

Encoder odometry integrates each accepted coherent 5–25 ms interval at acquisition, using signed unwrap and the shared Mecanum forward model with SE(2) constant-twist integration in a local start frame (x/y m, yaw rad). No use of native DJI velocity/position. Gap, invalid ESC or ambiguity invalidates pose continuity; last estimate retained but not published as valid, instantaneous RPM may recover separately. No automatic pose bridging/re-reference or pose integration from stale polled values. Initial origin is local boot baseline only. No fused localization, actual surface displacement or loaded odometry accuracy claimed.

Conformance: future Motion Service owns the one CAN0 instance; input comes only from future authorized SCH/SSM binding; current permission argument is a private internal contract, not actual authority. State/outcome local snapshots only, later INITIAL + ON_CHANGE with independent freshness; acquisition at source cadence, tick for watchdog only. No Registry, SCH/SSM policy, SDH/Logger, Power, network, systemd or HUD changes. No autonomous logic. Local GCC 14.2 C++17 x86_64 compile/link of all native sources and five regression executables PASS: three vendor tests, Motion core (including encoder forward/lateral/yaw), service synthetic port (startup, dispatch gate, replay, permission loss, expiry, low-speed rejection, timeout, stale feedback). No CMake, Pi/actual CAN or physical acceptance; no service activation. Provisional timers, no loaded acceleration/deceleration or field-speed qualification, source ID/permission/IPC, reset/re-reference, real command response semantics and operational shutdown remain pending.

**H01.4.6 — short protected-bench harness (29 December 2026):** owner explicitly requested a short test, no repeat speed calibration. Dedicated manual [bench_smoke.cpp](../../../core/motion/tests/bench_smoke.cpp), excluded from normal build and automated CTest, uses actual MotionService/DjiAdapter only, no alternate motor-control path. One attended GO after all four wheels raised, chassis secured, no other CAN0 controller, hands clear. Fixed commands 20 wheel RPM, 30 RPM harness ceiling: Drive forward, Slide left, Turn CCW each 0.8 s, fresh explicit arm between stages and encoder-observed STOP after each. Axis test checks signed body-frame encoder-derived displacement, bounded cross-axis displacement and continuity, not actual loaded chassis translation. Final 0.4 s Drive then no new command while owner tick continues, verify latched Deadline fault or transport expiry with counter evidence, report fresh encoder STOP observation or explicitly unconfirmed if RX lost. Owner visual confirmation of wheel directions and physical final stop required even on software PASS; no automatic recovery or replay. First failed stage aborts. CAN0 classic 1 Mbit/s / sample point .750 / temporary TX queue 128 as in previous bench, exclusive command ownership; no permanent networking, service installation, HUD, Registry or authority changes. Local GCC 14.2 C++17 compile/link PASS, NO input rejects without CAN start, GO with unavailable CAN fails closed (exit 2); physical run and CMake/ARM64 pending.

**H01.4.6 protected-bench acceptance — owner target evidence, 29 December 2026:** source `de1a634`, target manual harness reports IDLE with real ESC/battery/odometry ready and initial STOP observed. DRIVE x=0.0860885 m, y=-0.00133653 m, yaw=-0.0157233 rad; SLIDE LEFT x=-0.0000191613 m, y=0.0884662 m, yaw=-0.00408662 rad; TURN CCW x=-0.000292632 m, y=0.000413744 m, yaw=0.433062 rad. All three report STOP=OBSERVED PASS. Command expiry latched TRANSPORT fault, tx_expired=1, ready/ESC/odom invalid, POST EXPIRY STOP=UNCONFIRMED because RX ended; owner explicitly confirmed all wheel directions and physical stopping after watchdog. BENCH SOFTWARE RESULT PASS. Acceptance limited to the raised-wheel 20 RPM short test; encoder-derived displacement is not actual chassis travel. No loaded stopping distance, high-speed/slope holding, E-STOP input, end-to-end authorization or production safety qualification. H01.4 source/short bench scope accepted; no repeat of prior standalone speed/encoder tests.

**H01.5.1 — SCH continuous motion admission source candidate:** [MotionLane](../../../core/sch/motion_lane.hpp) is a one-owner, bounded single latest-value slot separate from the existing discrete ledger, using current native Ownership Authority/context (Inspector/Developer only), SCH generation, explicit monotonic gesture identity and original source issue/deadline. Fresh authenticated Begin attempts are consumed even on readiness rejection; no retry-to-arm on recovery. Setpoint has independent sequence/issue, expires within provisional 100 ms of source issue, capped by current lease and scoped SSM evidence deadlines. Inputs normalized Drive/Slide/Turn, limits from trusted policy only; convert to SI using shared MotionLimits and 50% Slide fraction, final wheel constraints owned by Motion. No repeated dispatch after take; no queue/ledger growth. Retain stop-required state on active gesture zero, expiry, context loss, mode/target/policy loss or protection; discard slot. Confirm requires trusted post-STOP observation from same Motion instance with fresh evidence after revoke; new instance reconciliation not implemented. Existing protective Core remains the P0/P1 owner, including protection when no gesture. Scoped MotionConditions are internal future evidence inputs; current deny-only SSM supplies no motion deadline and cannot authorize motion. No physical permit, no registered command or actual IPC until coordinated integration. Local strict C++17 x86_64 test with real Ownership and synthetic condition snapshots PASS (denials, latest-only, expired, replay, loss, release/zero, post-STOP evidence); CMake and Pi SCH integration not run. No executable, deployed behavior or authority changes.

**H01.5.2 — private Motion executor and YCL source contract (29 December 2026):** [wire schema](../../../contracts/motion/v1/motion_command_v1.proto), [executor](../../../core/motion/motion_executor.hpp) and [YCL endpoint/client](../../../core/motion/ipc/motion_ipc.hpp). Separate existing ROUTER/DEALER local capability: supervisor-supplied nonroot Motion owner, dedicated SCH group, pinned fresh SCH and Motion UUIDs and expected target generation for every call; identity payload is correlation, not credential. No Web role/context claims accepted on executor channel; SCH remains sole authority. Typed Arm, Setpoint, Stop, Status; independent monotonic control, gesture and Motion dispatch sequences, reject replay and denied gesture reuse, retained source deadline, typed admission result and actual phase/fault, local enable send distinct from ACK. Trusted repeated STOP is protective, cannot reopen motion; may conservatively interrupt a newer gesture. No automatic reconnect/retry or physical permission in the contract.
 
Arm and drive original absolute source deadline <=100 ms enforced through MotionService, DJI adapter, Handler and TX scheduler (Enable now passes an optional deadline too); local source expiry remains a latched fault. YCL delivery envelope is independent, provisional 20 ms RPC bound, not an actuation deadline or renewal. Same-boot clock conversion samples steady and Linux monotonic conservatively instead of assuming numerical epochs; evidence timestamps describe actual ESC sample, stationary window and STOP request, never status receipt. Status query cannot renew motion. Endpoint bounded receive 5 ms (watchdog/command loop, not GUI polling); IPC exception revokes locally and propagates, future owner must close transport and reconcile. Reply admission is not execution or physical acknowledgement. No per-setpoint durability, no synthetic LIVE. Source client calls may block within bounded RPC budget and must execute outside SCH owning loop; no direct call from Web.
 
Local strict C++17 GCC 14.2 x86_64 build and all five existing vendor/Motion test executables PASS; executor sequence, old gesture, deadline on Enable and drive, STOP and latched expiry test cases PASS; scheduler expired Enable negative case PASS; manual smoke harness links, NO abort path PASS without CAN. Optional `YORIK_MOTION_WITH_YCL=ON` CMake target and generated-message test source added, but local environment lacks CMake, protoc and Protobuf/ZeroMQ development headers: actual generated wire compilation, message test, shared capability exchange and Pi/CAN not verified. No executable, supervisor lifecycle, registered command, actual SCH dispatch or installed service added; existing deny-only SSM and all operational paths unchanged. Scope is source candidate, not operational binding.

**H01.5.3 — asynchronous SCH dispatch bridge source candidate (29 December 2026):** [MotionBridge](../../../core/sch/motion_bridge.hpp) consumes explicit one-shot arm and latest setpoint from the MotionLane, with retained independent STOP, generation/gesture/dispatch fencing, source expiration and post-STOP measurement checks. Single RPC worker owns port creation/exchange/destruction; owner-side mailbox mutex never spans RPC. Arm admission is distinct from observed ARMED and enabled state; no drive before both. STOP flushes pending motion and has priority over the next exchange; one already in-flight call cannot be cancelled, and its reply cannot reopen the gesture. No replay, renewal on status, automatic reconnection or clearing a transport fault. STOP remains unresolved until same-instance, fresh IDLE/disabled observation after the fence; 2 s provisional observation bound, not a physical stopping guarantee. Source deadlines independently remain enforced by executor/transport. Explicit idle status refresh and bounded handshake/stop queries, no UI polling. [YCL port factory](../../../core/motion/ipc/sch_motion_port.hpp) maps the typed private wire; no SCH Service/supervisor binding yet. Local strict GCC C++17 lane test and threaded fake-port test PASS (10 consecutive bridge runs): latest replacement, ordered arm, STOP during in-flight exchange, no reopening on stale stop, expiry and transport failure. Generated wire/port/CMake and Pi not built in local environment; no actual IPC/CAN qualification. No production service/permission/Registry changes; current SSM deny-only behavior retained.

**H01.5.4 — SCH owner source integration (29 December 2026):** [MotionOwner](../../../core/sch/motion_owner.hpp) coordinates the existing lane and bridge inside the single SCH owner, not a second authority. Explicit optional [Service binding](../../../core/sch/service.hpp) accepts supervisor-pinned SCH/target boot instances and a worker factory before construction; no implicit process restart or identity rotation. Absent binding leaves all deployed launchers/capabilities and behavior unchanged. Owner step advances from native Ownership, current Robot Logic manual-idle evidence, protection/power/adapter/SSM state; current SSM provides **zero scoped Motion evidence deadline**, so no physical admission. The future authorized continuous ingress, scoped limits and maintenance evidence are still absent. Ownership loss/expiry and scope/mode loss revoke the gesture; protection independently posts STOP, including when no gesture. Logical ownership transfer is not blocked; it cannot inherit a prior gesture. Internal idle measurement refresh at 50 ms only while idle, single status slot, for existing 100 ms evidence-age bound; no new UI subscription. Motion handshake and stop polling remain bounded by the bridge. Where an explicit Motion binding exists, Power/Network maintenance admission requires current same-instance measured standstill, and power execution rechecks it after admission. Unresolved stopping, faults, stale or absent evidence cannot become a positive settled result. An absent binding retains existing isolated power/network behavior; intentional source candidate only. No new Registry entries, privileges, systemd unit or startup CAN access.
 
Optional Motion field on existing SCH Diagnostics carries phase, target instance, local enable/ready/fault flags, raw ESC/STOP/stationary observation timestamps, freshness, unresolved STOP and settled state; absent if Motion is not bound. No invented measurements or SDH LIVE publisher. DJI battery percent and odometry payload/HUD integration still pending; battery sources remain independent. Owner shutdown posts protective STOP and joins the bounded worker; shutdown is not standstill proof.
 
Local strict C++17 x86_64 MotionOwner tests PASS (10 consecutive final runs, deny-only fence, synthetic positive dispatch, ownership/SSM loss, unresolved and stale measurements, replay rejection, idle protection). Previous lane and bridge tests PASS. Optional [real YCL TEST fixture](../../../core/motion/tests/bridge_wire_tests.cpp) exercises owner/bridge/port/endpoint/executor with fake MotionPort, same nonroot principal/group, no CAN. It is not a separate-UID negative privilege test. Generated-message CMake toolchain absent locally; actual Service and YCL fixture not built/run. Do not mark runtime admission or hardware qualification PASS.
 
**H01.5.5 — native telemetry-only runtime and SDH producer source (29 December 2026):** [runtime](../../../core/motion/ipc/service.cpp) is an explicitly built nonroot executable (`YORIK_MOTION_WITH_YCL=ON`, `YORIK_MOTION_WITH_SDH=ON`); no installed launcher or automatic activation. It accepts a supervisor-pinned SCH/target pair, dedicated command capability and distinct SDH writer capability with the exact two producer epochs. The endpoint mode is immutable: Status/STOP only; Arm/Setpoint returns DENIED before executor admission. Initial subscriptions and STOP continue to use existing Motion Service/driver; startup marker does not imply readiness or standstill. Source close stops/joins owners; no physical stop claim from shutdown. No new operating permission or CAN run in this stage.
 
[Telemetry projection and bounded pump](../../../core/motion/telemetry.hpp) / [SDH wire port](../../../core/motion/ipc/sdh_motion_port.cpp) reuse existing Registry 10 definitions. `motion.propulsion.battery`: `power.battery.dji.soc` (%), 1000 ms, REPORTED from native DJI percent (0 is valid; invalid/stale/missing report is unavailable), independent of the two YBMS batteries and future tablet OS battery. `motion.propulsion.velocity`: `motion.velocity.x.measured`, `motion.velocity.y.measured` (m/s) and `motion.yaw_rate.measured` (deg/s), coherent atomic 100 ms group, CALCULATED from validated normalized encoder increments and measured Mecanum geometry, not noisy ESC instantaneous speeds or commanded values. Body axes +x forward, +y left, +yaw CCW; internal kinematic units remain rad/s. Nominal wheel geometry and slip limit actual chassis accuracy; no loaded odometry or blade-station claim. Original local monotonic source observation timestamp is preserved through clock conversion; no wall-time invention or refreshing old data. 100 ms ESC and 3 s DJI battery source ages enforced before sending; missing/stale values have no value or timestamp. First tick publishes both groups, then Registry cadence. One latest snapshot held by separate SDH publisher worker, 50 ms bounded ACK budget, no RPC in Motion loop, no automatic retry/reconnect on failure. Current SSM and its deny-only evidence unchanged.
 
[SDH launcher source](../../../core/sdh/main.cpp) accepts an explicit additional Motion writer group, with two inactive generations owned by existing Lifecycle mechanism; original arguments and deployment behavior unchanged. No Registry revision/ID change. Web DataGateway still does not assign these four IDs; no HUD claim until authorized LIVE binding and consumer qualification. No battery voltage/current/temperature conversions added. Native GCC C++17 projection/pump test PASS (10 consecutive final runs, plus full native rebuild and kinematics/feedback/adapter/executor/service regressions PASS). Rebuilt old local vendor archive from matching sources after stale object linkage failed; no repository binary. Generated CMake/Protobuf/YCL runtime, typed DENIED-mode wire test and SDH exchange not built/run locally (missing tools/dev headers). No physical work or deployment performed.
 
**H01.5.6 — opt-in paired lifecycle source (29 December 2026):** [finite Motion hooks](../../../deployment/core/motion_runtime.py), [SDH](../../../deployment/core/core_runtime.py), [SCH](../../../deployment/sch/runtime.py) and [optional unit/profile templates](../../../deployment/motion/). Root-only lifecycle lock serializes SDH epoch activation/retirement and the paired SCH/Motion UUID allocation. Prior Motion and SCH UIDs must both be absent before preparing a replacement. Unknown active epoch fails closed; matching prior epoch is retired once using existing lifecycle semantics, lost ACK reconciled by STATUS only. Root-owned grants are separate from producer-writable sockets; Motion primary writer group and SCH-only command group have distinct directories, with no static supplementary membership. SDH opt-in registers both groups inactive; Motion startup accepts only the existing immutable telemetry-only mode; initial current receipts (VALID or UNAVAILABLE, not actuation evidence) and socket metadata gate SCH reservation. SCH consumes a single pinned pair, builds the private client only when explicitly selected, and confirms the same boot generation at readiness. Launch tickets removed after readiness; no automatic reconnect, pair replay or restart in the optional profile. Reverse dependency order stops SCH before Motion and Motion before SDH on coordinated stop; Motion retirement requires UID absence, does not certify physical stop, and leaves uncertain grants for explicit reconciliation. Restart requires an explicit coordinated cycle; no new pair while old SCH is present. If root crashes between activation and durable pair creation, an unknown active grant remains denied pending explicit reconciliation. No default service, installer, CAN interface or registry change. Optional files are source templates, **not installed or enabled**. Default SSM remains deny-only; no motion command ingress.
 
Local Python compile and 33 mocked lifecycle/unit regression tests PASS (9 Motion, 11 SDH/Core, 9 SCH, 4 Logic); no actual systemd, separate-UID exchange, generated wire/CMake, or target test. Native SCH option `YORIK_SCH_WITH_MOTION_IPC=ON` requires YCL; explicit launcher mode `--operational-camera-power-motion`. Motion binary must use both existing YCL and SDH build options. The optional profile must not be deployed piecemeal. Need qualified staged install/rollback with root-owned hook, matching binaries, generated contracts, identities and both drop-ins; existing installers deliberately not changed.
 
**H01.5.7a — isolated build qualification and release staging source (29 December 2026):** [build wrapper](../../../deployment/motion/build.sh) compiles explicit native Motion telemetry runtime, SCH private Motion binding, SDH optional writer and generated wire plus native regression executables; runs native and Python source tests, writes HEAD and bounded fixed-artifact SHA-256 receipt, no CAN or installed changes. Corrected the H01.5.4 same-principal bridge fixture: its former `/tmp` topology violated YCL's root-owned, non-writable ancestor requirement. Standalone CTest skips it without a provisioned leaf; the explicit qualification orchestrator provisions the correct sacrificial `/run` topology. No transport-permission relaxation.
 
[Separate-principal qualification](../../../tests/accept_motion_capabilities.py) runs real native Motion endpoint with a fake MotionPort, no DjiAdapter or CAN, numeric nonroot UID/GID identities unused on target, no account creation. Root-only supervisor creates disposable directories, runs the native same-principal bridge test, then checks SCH Status/STOP, immutable ARM/Setpoint denial and zero fake-port actuation counters, stale SCH/target IDs, Web/unauthorized SCH socket denial; real isolated SDH native executable starts with optional two Motion epochs inactive, confirms activate/retire/status and cross-capability refusal. No SDH samples or synthetic LIVE telemetry published. No actual installed lifecycle process, current CAN device or source age verification claimed from this fixture.
 
[Read-only inventory and root-private staging](../../../deployment/motion/stage.py) use current existing operational logical-IDLE/deny-only/network gates, actual installed SHA-256, active owner identities, current unit/drop-in hashes, and fixed candidate artifacts; refuse preexisting Motion identity/path or other maintenance. Owner-approved inventory digest required for staging. Exact candidate binaries/generated contracts frozen in root-private scratch before qualification, generated Python independently regenerated and compared, explicit qualification must succeed during staging, then inventory compared again. Previous and candidate archives plus manifest atomically published to `/var/lib/yorik-motion-release` phase STAGED; no installed files replaced, no units/accounts changed. This is rollback material only, not an installed exchange or executed rollback. Current SSM and Web Registry projection unchanged.
 
**Target procedure (not executed yet):** as normal user, clean main, empty external build directory: `bash deployment/motion/build.sh "$WORK"`. Then read-only installed inventory: `sudo /usr/bin/python3 -I -B deployment/motion/stage.py inventory "$WORK"`. Review actual results before explicit `stage "$WORK" --approved-inventory SHA256` using the returned inventory digest. Stage invokes the root-orchestrated isolated test itself; no second physical test. Root-side preparation and later release must use a consistent verified checkout and build. Local Python syntax and shell syntax PASS; 41 local tests PASS (8 staging including archive/no-exchange test and 33 prior lifecycle/regression). Generated C++/Protobuf, actual separate-UID exchange and target stage not run (local tools/dev headers and root provisioning unavailable).
 
**H01.5.7b — coordinated cutover/rollback source (29 December 2026):** [cutover](../../../deployment/motion/cutover.py) consumes the exact root-private staged archive and approval, refuses drift in installed artifacts/units and unrelated maintenance, verifies the existing logical-IDLE/deny-only and camera/Storage baseline, and checks the already configured CAN0 profile read-only (classic 1 Mbit/s, sample point 0.750, queue 128, normal/error-active). Persistent systemd maintenance gates precede service shutdown and any exchange. Stop SCH before Motion and Motion before SDH; verify inactive units and absent service UIDs. Exchange only recognized archive bytes; provision optional identities and runtime directories, reload and start the coordinated profile. Verify fresh SDH/SCH generations, actual paired Motion receipts, native process modes and capability separation, coherent camera/Storage availability, preserved Logger/network services and exact installed bytes. Motion receipt inspection distinguishes VALID/UNAVAILABLE and does not establish physical standstill or grant actuation. No Registry projection or operational ingress changes.

Explicit rollback restores the exact archived baseline, removes only matching new profile files, proves affected owners absent before exchange, and verifies restarted baseline; created accounts/runtime directories remain inert and require reconciliation before a future install. No automatic rollback or restart after failed qualification. Root-private manifest records phase; persistent fence retains partial exchange across reboot, with a boot-local start permit only after complete exchange. Ordinary failure revokes permit and attempts to restore all gates; abrupt interruption during the permitted start can retain the permit until reboot or explicit rollback (complete telemetry-only profile, not a physical enable). No actual installed file, service, network or CAN change executed here.

**Target sequence (pending):** build and stage from the same clean HEAD using the H01.5.7a commands above. Review staging evidence and digest. `sudo /usr/bin/python3 -I -B deployment/motion/cutover.py status` reads staged phase. With owner-approved secured bench and reviewed inventory, `sudo /usr/bin/python3 -I -B deployment/motion/cutover.py apply --approved-inventory SHA256 --bench-secured`; explicit restoration uses `rollback` with the same arguments. No automatic CAN configuration. Local Python/shell syntax and 55 Python tests PASS (including actual temporary archive schema/tamper, exact exchange/restore, mocked failure paths and existing lifecycle regressions); systemd condition truth table verified locally, not actual installed service start.

**H01.5.8 target qualification checkpoint (29 December 2026):** Raspberry Pi source build and all build-wrapper checks completed at `e6cf215` (including generated native Motion/SCH/SDH and wire tests); installed inventory returned all 11 services active, coherent owner identities and approved hashes. Seven source/template SHA-256 values independently matched the pinned repository. Separate-principal qualification stopped before first native fixture execution with EACCES; target `statvfs` confirmed `/run` NOEXEC, `/var/lib` and `/tmp` EXEC. No staged bundle or installed exchange. Corrected the [isolated harness](../../../tests/accept_motion_capabilities.py): keep root-owned IPC ancestors and sacrificial UID/GID endpoint leaves in `/run`, copy fixture executable/module files into a separately cleaned root-owned temporary directory under executable `/var/lib`; verify trusted ancestors and executable filesystem, publish nonroot read/execute only after copying. No mount, installed policy, source runtime or CAN changes. Python syntax and existing 55 local Python tests PASS, actual separate-principal rerun pending. Rebuild under the new pinned HEAD to retain build receipt provenance.

**Qualification follow-up:** target build/inventory PASS again at `8fbbcd2`; the native fixture reached its separate-principal Status probe, confirming the prior execute-permission blocker was passed. Python child exited nonzero; its captured stderr was not printed. Source review found `make_request_header` incorrectly called with a positional target despite keyword-only `expected_generation`; corrected the call and report failing probe stderr before raising. Actual child traceback was not captured, so this is a confirmed source defect rather than proof of the only target fault. Python syntax and 55 local Python tests PASS. No staged bundle, installed exchange or CAN.

**H01.5.8 target acceptance (29 December 2026):** separate-principal native YCL/SDH qualification PASS (no CAN/no actuation), source checks including 12 Python tests PASS, release staged at `b14f5b8` with approval digest `26918d5e61012c53b20c5cf8593d73f0bd9b3eeb000a1adfcc2c7cdf2afd0d3a`. Initial cutover refused CAN0 down; after manual configuration (classical CAN, 1 Mbit/s, sample point 0.750, txqlen 128), cutover reached APPLIED. DJI supply was off; observed zero RX, ERROR-PASSIVE and TX queue failure, all four telemetry IDs UNAVAILABLE. With DJI powered, CAN returned ERROR-ACTIVE with RX/TX and no new packet errors; DJI reported low power warning. Following coordinated restart, all four existing telemetry IDs reported VALID with new Motion, SCH and SDH generations; velocity producer sequences 63 and battery 7. These are validity/identity receipts, not physical accuracy or actuation qualification. No automatic fault rearm or restart; persistent CAN boot configuration, powered-off readiness/recovery and actual installed rollback remain open.

**H01.5.9 Web projection source:** existing SDH consumer and shared WSS delivery groups now assign DJI SOC (1 Hz) and measured body velocity X/Y/yaw rate (10 Hz); remove these four IDs from TEST fixtures and presentation. Existing Registry IDs and Observer privileges unchanged. DJI SOC remains distinct from both YORIK batteries and tablet. Display only current valid LIVE provenance; unavailable/stale values are not zero. Source-only, not installed. No motion command admission added.

**H01.5.10 Web-only release source:** [wrapper](../../../deployment/motion/release_web.sh) performs full isolated Web regression, generated contract bindings and frontend build as the normal user. [Installer](../../../deployment/motion/web_release.py) requires APPLIED native Motion archive, exact accepted old gateway and tray dist, no active maintenance, existing deny-only/IDLE readiness and unchanged native owners. Locks existing Network and Motion release transactions; copies the installed backend unchanged except the approved gateway, stages built HUD, and atomically exchanges the complete Web directory after the retired Web grant is confirmed. Retains the alternate complete tree and phase journal under root-owned `/usr/local/libexec/yorik-sch/.motion-web-release`. Only Web stops/starts; sessions must reauthenticate. Exact rollback before native Motion or older Logger tray/UTC rollback: `sudo /usr/bin/python3 -I -B deployment/motion/web_release.py rollback`. No automatic rollback or hardware commands. Five local installer tests PASS, including actual temporary directory exchange/restore, drift/retirement refusal and successful mocked service sequence. No target build/exchange yet.

**Target regression checkpoint:** at `0d186e9`, 348 backend tests ran, one failed before Web exchange. Reproduced missing `capture_revision` in the legacy Ownership notice fixture; test-only correction, all eight native session/visibility tests PASS locally. Full target rerun pending; no installation changes.

**Frontend follow-up:** target reported obsolete CoursePlaceholder assertion; corrected it and the locally discovered stale Power fields in the Control contract fixture. Local full frontend regression 234/234 PASS, no skips; generated native wire branch still target-only. No runtime edits or installed exchange.

**Web owner acceptance:** owner reports successful installation and visible DJI battery charge in actual HUD after the `88aacf7` source corrections. Prior native receipts showed all four VALID. Exact Web release receipt, numeric SOC agreement, displayed velocity/yaw values, stale/recovery presentation, identity inventory and installed rollback were not separately supplied. Do not mark those checks PASS or infer motion authorization.

**H01.5.11a native continuous MAN ingress (source only):** approved existing Control WSS → trusted Web adapter → native SCH CMD → MotionOwner/MotionLane design. Added the typed SCH request/receipt (no Registry/FIFO, endpoint or service additions). BEGIN uses its trusted Pi monotonic issue timestamp as boot-global gesture sequence; each full three-axis sample carries a strictly increasing per-gesture sequence, immutable header deadline and conservative issue-time lower bound. SCH checks current adapter/generation, credential, bound stream pair, lease/ownership context and time fence. All-zero ends the gesture; nonzero samples cannot reopen it. The existing scoped-evidence deadline stays zero; no SSM, Motion runtime, CAN or installed files changed. Local C++17 strict build and fake-port real Ownership ingress/lane/bridge tests PASS; owner test repeated five times. Added actual native isolated ownership wire negative checks (unbound Motion, missing axis and foreign adapter); generated protobuf/native IPC checks not run locally (toolchain unavailable). Receipt is admission only, not physical readiness or stop.

**H01.5.11b Web MAN ingress (source only):** connected the existing Driver/Turn and Slide pads to a single complete normalized vector on the existing Control WSS, with independent axis release, neutral touch, all-zero termination and explicit gesture cancellation on context/lifecycle loss. PTZ stays local. Only explicitly advertised TEST sessions can use this path; LIVE rejects motion requests and retains the installed telemetry-only endpoint. The per-peer one-shot Pi monotonic anchor fixes the original 100 ms deadline; samples are taken from current held intent after anchor receipt, never refreshed on eventual arrival. One outstanding request, no FIFO/retry/replay; the trusted native adapter rejects busy/expired requests rather than accumulating them. A receipt means admission, not physical readiness or stop. The provisional 40 ms browser cadence and actual latency/busy behavior require target qualification; ownership heartbeat and existing liveness remain independent. Local Web regression: 237/237 Node tests and 71 targeted Python tests PASS (includes actual loopback Web transport and isolated fake native motion, not actual generated native positive Motion exchange). Native protobuf build, full target backend regression, frontend TypeScript/Vite build and physical acceptance not run here. No SSM, Motion runtime, CAN or installed files changed.

**H01.5.11b generated-wire qualification harness (source):** separate opt-in `sch_motion_ingress_probe` executable compiles the actual Service CMD/Ownership/Motion routing with a compile-time-only synthetic policy and in-memory fake MotionBridge port, independent of production `yorik_sch` (shared generated wire/support, no physical Motion IPC link). The probe refuses non-disposable socket paths, uses temporary distinct Linux identities and the existing supervised adapter lifecycle. The actual Web ASGI handlers, NativeOwnership and generated Python client are exercised with normalized combined axes, independent release, final zero, stale clock, silent expiry, State loss and fresh-pair recovery; actual captured fake-port vectors and arm/stop counts must agree. Retired stream pair is independently rejected at native ingress. Prints individual receipt latencies; these measure ASGI/native IPC, not Wi-Fi/browser latency. Synthetic stop evidence is not physical proof. No SSM, CAN, installed service or activation changes. Local strict C++17 owner/bridge/ingress regression PASS, 16 targeted Python and 22 browser ControlChannel tests PASS, Python/shell syntax PASS. Generated fixture build/actual exchange not run locally (protobuf/CMake toolchain unavailable). Production build regression after support-target split and target qualification pending.

**Target build follow-up (29 December 2026):** the isolated probe compilation selected SDH's same-named `service.hpp` via its private include paths, then failed on the unrelated `sdh_state_v1.pb.h`. Corrected the probe to explicitly include the SCH header; no SDH dependency or runtime change. Target build/exchange not yet repeated.

**H01.5.11b target generated-wire acceptance (29 December 2026):** owner reports `MOTION_MAN_GENERATED_IPC_PASS (fake port; no CAN)` at the post-header-fix source checkpoint `066307d`. Actual isolated Web ASGI/native SCH/fake bridge path: 3 arms, 4 STOPs, exactly the four expected fake-port vectors (0.125, -0.0625, 0.1625), (0, -0.0625, 0), (0, 0, -0.325), (-0.125, 0, 0), with release, original deadline/expiry, State loss, recovered lease and native retired-pair denial PASS. Twelve ASGI/native receipt samples: min 0.369 ms, mean 1.683 ms, max 3.736 ms; this is isolated IPC latency, not complete browser/Wi-Fi/CAN latency. Native clean shutdown observed. No hardware commands, installed exchange or production build qualification implied. H01.5.11b isolated native acceptance complete; proceed to stabilization.

**H01-F02 source diagnosis (not a new target test):** previous snapshot confirms CAN BUS-OFF with `restart-ms 0`. Independently, the driver is deliberately one-shot: `Handler::stop` retains `flag_stop_`, `Handler::init` refuses reuse, `DjiAdapter::start` is one-shot, and `MotionService::tick` returns permanently in Fault. The installed telemetry-only unit has `Restart=no` and paired owner/SDH lifecycle; simply reconnecting DJI, restarting CAN alone, or setting systemd auto-restart does not address both layers. These are confirmed implementation barriers, not proof of the complete physical root cause. Proposed correction for approval: bounded bus recovery/configuration owned by the existing privileged lifecycle, replace the retired adapter and all feedback/transport state inside the telemetry-only process, keep its existing SDH producer/endpoint identity and sequence continuity, publish UNAVAILABLE until new samples, and preserve the separate actuation fault/rearm fence. No periodic system-wide restart, no automatic Enable or replay, no extra privileges for the Motion user. Qualify boot with DJI absent, battery removal/return, repeated swap and native receipt validity without restarting Pi/HUD/SCH, with motor enable excluded. Determine actual bus recovery policy/limits before implementation. H01-F04 remains independent and open; retain prior incident evidence.

### Owner-reported installed defects — 29 December 2026 (OPEN, deferred stabilization)

Initial DJI SOC presentation previously accepted, but continuous availability and full Power panel were not accepted. Owner explicitly prefers completing isolated MAN ingress first, then one coherent correction/acceptance block. Keep all four issues open; no production actuation qualification while link/recovery behavior is unresolved.

| ID | Owner observation / known scope | Deferred correction and acceptance |
|---|---|---|
| H01-F01 | DJI SOC percentage is the only visible battery measurement; expected Power-tab information is missing. Current Data Registry contains only `power.battery.dji.soc` for DJI; YBMS A/B fields are separate and do not imply actual YBMS hardware is available. Earlier bench telemetry exposed additional battery fields, but their semantics/scaling and installed publication are not established. | Compare approved Power panel requirements with actual supported sources, qualify field units/validity and wire only real measurements through existing SDH/Registry/WSS; no invented YBMS/tablet or DJI values and no unnecessary polling. |
| H01-F02 | After replacing the DJI battery while Pi and HUD remained running, DJI data stayed UNAVAILABLE and the controller LED flashed red (owner interprets as lost brain link). Prior recovery needed coordinated restart; exact failure point now unverified. | Diagnose CAN state, driver/heartbeat, Motion owner lifecycle, SDH epoch/validity and WSS presentation in that order. Accept battery replacement with Pi/HUD uninterrupted, fresh real DJI telemetry recovered, no stale SOC and no automatic restoration of prior motion/arming. |
| H01-F03 | Main HUD speed shows an oversized unavailable label, displacing lower layout. | Preserve reserved geometry with a compact unavailable/stale indication; verify numeric, unavailable and recovered states at supported viewport sizes. Do not display zero as a substitute. |
| H01-F04 | Recurrent HUD disconnect during idle without operator actions; VS Code terminal remained stable/reachable. Whole-link loss is not established; neither Web backend nor other exact cause is confirmed. | Correlate Web/WSS/session/ownership and SDH/native service logs/identity at the same event; diagnose the fault before changing reconnect policy. Verify idle stability, reconnect, fresh initial state and no resumed gesture; retain lease watchdogs and independent liveness. |

**Sequence:** finish H01.5.11b (isolated Web adapter / Control WSS and native fake target, no installed actuation). Then perform the above combined stabilization block and targeted regression before live HUD MAN acceptance. UI presentation completeness and new telemetry field scope require actual supported-source review; no unrelated redesign. Loss/recovery defects are gates for integrated physical MAN, not reasons to halt isolated source development. No corrective code or installed configuration change has been performed for these reports.

**H01-F02/F04 incident snapshot (29 December 2026, 14:59:48 CET):** before any restart or configuration change, owner captured system/service/socket state and 60-minute journals under `~/yorik-diagnostics/20261229T135943Z/`. Web active, same PID, zero service restarts, 15 tasks, 6.4 GiB available RAM, 2% disk used, load 0.20; listener backlog empty and no established HTTPS clients in the snapshot. Last logged client session HTTP 200 at 14:48:34; local HTTPS info probe at 14:59:49 returned HTTP 200 (TCP 0.12 ms, TLS 8.91 ms, first byte 10.69 ms). Loopback connection refusal is expected for the configured non-loopback listener. No evidence of a complete Web process hang or exhaustion at sampling time; earlier/transient backend, WSS, client or network cause remains unresolved. CAN0 was BUS-OFF (TX error counter 256, RX 0, restart-ms 0, one bus-off event), independently confirming a current CAN failure, not its root cause or a causal link to HUD loss. Packet capture unavailable: tcpdump not installed; no installation performed. Owner then observed spontaneous recovery of the HUD using the existing authenticated session (no new login or deliberate service restart). No packet trace or exact recovery event timestamp; do not mark H01-F02/F04 closed or infer any recovery of DJI/actuation. Preserve original journals for deferred stabilization.

[§01](../../en/01_Chassis.md) · [§04](../../en/04_Communication_Buses.md) · [§10](../../en/10_IMU_and_Odometry.md) · [§16](../../en/16_Safety_and_Diagnostics.md) · [§19](../../en/19_Software_Architecture.md) · [§21](../../en/21_Robot_Logic.md)

### DJI feedback completion — owner-approved scope (29 December 2026)

Complete feedback before further MAN/AUTO development. Reuse the native Motion owner, SDH Registry and current WebSocket; no parallel pollers or CAN owners. Keep current telemetry-only permissions and SSM unchanged. Sequence: supported battery fields and wheel/encoder feedback; bounded telemetry recovery following power loss with fresh observations and no restored actuation; IMU/attitude per Navigation specification (separate source, no fused pose substitution); transport/health diagnostics; HUD bindings; regression and short physical acceptance. Target HUD cadence: battery and diagnostics 1 Hz (state changes where supported), wheel/velocity and IMU 10 Hz, independent of existing native feedback rate. Do not invent unsupported motor current/temperature, absolute heading or unsensed values.

Operator-facing wheel card: wheel identity, current encoder-derived RPM/direction and communication/status; requested RPM and error only where meaningful; raw ESC RPM, encoder samples and counters belong to detailed diagnostics, not the primary card. Keep full precision in the owner and data transport; display precision only must suppress signed zero. Power: four separate batteries above combined YBMS/YPS diagnostics, valid SOC colors green >=40%, orange >=20% and <40%, red <20%; gray without valid LIVE data. Overview cards are navigable and reflect existing observed sources, never infer authority or readiness from telemetry presence.

First presentation slice (source): compact actual-speed readout with unsigned rounded zero and fixed status row; DJI charge tone from validated LIVE SOC, gray for unavailable/TEST; reorganized Power panels; Overview uses current motion feedback, DJI SOC, camera availability and link observation. Existing Computing/Storage retained. All unsupported sources remain explicitly unavailable. No Registry, CAN, driver, command or permission changes in this slice. Target frontend build/layout and hardware acceptance pending; H01-F01–F04 remain open until their respective criteria pass.

**Native feedback projection (29 December 2026, source):** the existing Motion
owner converts the same DJI battery observation to percent, V (mV/1000),
signed A (mA/1000), °C (tenths/10) and signed W (V×A); no assumption of
positive discharge or energy integration. Vendor signed battery temperature
decode corrected and tested. Keep prior conservative battery validity gate
(packet has data, SOC 0–100, ADC >0), host-monotonic receipt time and 3 s
source freshness. Wheel feedback uses existing coherent encoder interval
and the matching raw ESC snapshot (FR, FL, RL, RR); duplicate stamps cannot
replace that snapshot or refresh its age. Encoder position estimation is
published internally only while odometry continuity holds. Independent DJI
IMU and attitude observations use their acquisition receipt and existing
100 ms freshness, acceleration converted using 9.80665 m/s² per g and gyro
using 180/π deg/s per rad/s; attitude already degrees. Units/frame/sign
follow decoder documentation and bench plausibility, require target
acceptance, and do not imply a fused or absolute pose. Raw ESC state meanings
beyond observed zero are not inferred. No per-motor current/temperature.

Acceptance at source: native telemetry projection/pump, kinematics/feedback,
offline adapter, fake MotionService/executor and vendor transport tests PASS
(GCC 14.2 x86_64, no real CAN); negative/zero battery values, truncated
decoder, stale/future/NaN, duplicate ESC stamps, odometry discontinuity,
unchanged expiry/admission tests. The SDH port extracts the original SOC
from the typed battery snapshot; Registry 10 and existing two group grants,
producer cadence, permissions, and installed release remain unchanged.
New data are not yet sent over SDH or displayed. Full generated-IPC build
not run (protoc unavailable). Next: coordinated complete Registry change,
publisher grants/validated publication, Web projections and deployment
qualification in one versioned migration, rather than a separate registry
migration for each sensor. Recovery and physical acceptance remain open.

**SDH publication preparation (source):** one typed assembler uses the existing
SDH Value model for 24 fields: five DJI battery fields; three body velocity
fields, four normalized wheel RPM fields, coherent raw ESC diagnostics
(FR/FL/RL/RR) and local encoder pose; six DJI IMU axes and three DJI attitude
axes; one local Motion observation with phase, fault, feedback flags and
transport counters. Raw device stamps are not SDH measurement timestamps.
Signed power and encoder-derived values are CALCULATED, DJI values REPORTED;
each source retains its own original receipt time. The owner observation has
its own time and remains available when the transport is offline; its flags
describe that observation, not current actuation authority. Counters outside
the SDH safe-integer range are omitted rather than truncated. Absent source
measurements have no value, provenance or measurement time.

The Registry 10 port uses the same assembler for its four existing IDs only,
without constructing extended payloads. The additional IDs are candidate
contract names, not active Registry entries or grants. No new polling,
authority or timing changes. Native tests verify typed fields, signs, wheel
mapping, independent stamps, source absence, offline owner diagnostics and
safe integer bounds. GCC direct test PASS; generated protobuf IPC build and
installed qualification not run. Next activate the extended groups together
with the Registry revision and all affected consumers in the coordinated
installed upgrade (not the initial Motion installation script).

**Registry 11 coordinated source integration (29 December 2026):** all 50
pre-existing definitions are unchanged; 20 IDs added, 70 total, 24 owned by
Motion. The native contract and SDH launcher bind the following atomic sets
with four independent producer epochs/sequences, activated and retired
together under the existing Motion principal:

| Producer suffix | Web delivery group | IDs | Period / Registry freshness |
| --- | --- | ---: | --- |
| battery | dji_battery | 5 | 1000 / 3000 ms |
| velocity | motion_velocity | 9 | 100 / 300 ms |
| imu | motion_imu | 9 | 100 / 300 ms |
| diagnostics | motion_diagnostics | 1 | 1000 / 3000 ms |

The native publisher uses the full typed assembler (no Registry 10 fallback),
checks units/type/group membership/cadence at startup, and uses the existing
bounded SDH wire and latest-observation publisher thread, earliest-due group
first, no catch-up queue. Acquisition cadence and source freshness unchanged.
Motion startup receipts must cover all 24 IDs in the current four epochs;
UNAVAILABLE is a valid publication receipt, not permission to move. Web uses
these same four LIVE groups, 50 LIVE assignments overall; the other 20 IDs and
the isolated TEST fixture stay unchanged. Observer scope and all actuation
permissions unchanged. No new polling or hardware access.

Local source evidence: GCC native Motion telemetry PASS, SDH core 9/9
(including the 24-field group contract), System Monitor core 7/7, 54 focused
Python registry/lifecycle/staging tests, 25 targeted Python runtime/Web tests
PASS after correcting stale cardinality and the test request burst (existing
20 requests/s limit retained); complete frontend regression 240/240,
including actual loopback WSS initial subscriptions, delta and reconnect.
Full Web backend discovery attempted: 345 tests, no assertion failures,
7 environment/import or missing checkout asset errors and 4 skips; not a
qualified full backend run. Generated Protobuf/CMake build, separate-principal
wire qualification, actual CAN cadence and installed upgrade not yet tested.

**Deployment hold:** do not use the historical initial Motion installer with
Registry 11 (explicit guard added), or apply only the new Web gateway. Installed
system remains on Registry 10. Prepare a single versioned upgrade with verified
installed inventory, all generated-Registry native consumers rebuilt (SDH,
Motion, System Monitor, SSM, Robot Logic, SCH as required by its links), all
installed Registry copies, Python runtime and Web assets, maintenance fence,
old grants retired by the old runtime, fresh generations, atomic rollback and
unchanged authority. Never carry the old two-epoch pair into the four-epoch
runtime. Next: connect the new LIVE values to existing HUD panels, complete
bounded DJI power-loss recovery without rearm, then prepare and qualify the
coordinated upgrade. No Raspberry Pi service, file or CAN change made here.

**Registry 11 HUD bindings (29 December 2026, source):** all 24 DJI IDs
have consumers in existing Power, Motion, Navigation or Overview panels.
Encoder RPM is normalized to physical wheel direction; raw ESC RPM,
angle counts, stamp and state remain diagnostic detail, not health
interpretation. Battery current and calculated power keep their signs.
DJI local attitude/IMU and relative encoder pose do not replace fused
Navigation or blade station. Unknown or invalid values never become
valid zero, and valid display zero does not establish physical stop.
Observed diagnostic phase/fault, freshness and encoder stop evidence
are separate from authority/readiness. Existing TEST fixtures and access
policies retained; shared WSS only. Frontend regression 246/246 PASS
(6 new contract/presentation tests); target frontend build, tablet layout
and real source acceptance pending. No installed changes. Next: bounded
DJI power-loss recovery (H01-F02), then coordinated Registry 11 upgrade
and short system acceptance; H01-F04 HUD disconnect remains open.

### H01-F02 — telemetry reconnect source (29 December 2026)

Observed battery-swap failure had two independent barriers: Handler cannot
restart after TX failure, MotionService previously never left FAULT, and the
captured CAN0 BUS-OFF state had restart-ms=0. The fault cause at electrical
level is not established. Source now uses immutable TelemetryOnly MotionMode
in the existing native process (default Latched mode for bench/actuation
unchanged). All ARM and setpoint requests denied at both the endpoint and
service/production port; no gesture/deadline/target or old queue restored.

On transport/feedback loss (or failed startup/STOP evidence) the owner
invalidates published measurements, retires the single-use driver and uses
2 s provisional retry spacing. A one-shot teardown worker joins transport
threads and destroys the old socket before another connection is allowed;
the existing RPC loop does not wait on RX timeout during ordinary recovery.
No owner/service/SDH generation or publisher sequence is exchanged for CAN
recovery. New driver startup waits passively for a CRC-validated DJI packet
(including diagnostic broadcasts previously observed at boot), then uses
the existing heartbeat and subscription configuration. The existing 5 s
feedback and 2 s STOP-evidence limits bound each attempt. A fresh coherent
ESC/battery observation and fresh encoder STOP evidence return the owner to
IDLE (not armable); otherwise retry. Shutdown terminates recovery. Relative
encoder pose stays UNAVAILABLE after an unobserved interval if an origin
had previously been established; no invented origin or continuation. The
other groups recover on independently valid new measurements. Diagnostics
retain latest retired counters while offline, then new connection counters;
journal records lost/retry/recovered transitions without a per-tick log.

**Kernel prerequisite for coordinated upgrade:** Linux SocketCAN automatic
BUS-OFF restart is configured by a nonzero restart-ms
([kernel documentation](https://docs.kernel.org/networking/can.html)).
Use a provisional 1000 ms interval *only for this telemetry-only release*.
The root-owned, fenced upgrade must capture and verify the existing CAN0
configuration, change this setting with no active CAN owner and restore
it on rollback. Do not grant CAP_NET_ADMIN to Motion, add a second CAN
owner, or silently change the existing bit rate, sample point, queue
or CAN1. Disable/requalify automatic kernel restart before introducing
actuation (no stale kernel TX should be assumed safe). The current
installed settings remain untouched; source recovery alone cannot recover
a BUS-OFF interface with automatic restart disabled. Implementation of
the root configuration/rollback belongs to the coordinated upgrade,
not the historical Registry 10 installer.

Local GCC 14 C++17: Motion core/feedback, service/executor including fake
transport startup failures, 2 s retry gate, loss, fresh STOP, immutable
no-actuation and shutdown, telemetry projection, vendor transport, stream
decoder and TX scheduler suites PASS. Added a post-gap origin fence test.
Actual passive peer startup, teardown/RPC timing and physical CAN rejoin
unverified; CMake/generated-wire/ARM64 build and real restart policy
qualification pending. Acceptance: on restrained chassis with telemetry-only
runtime and active HUD, remove DJI battery, confirm invalid fields (not old
SOC), restore battery, observe new samples (SOC/voltage, encoder RPM,
IMU/attitude), fresh STOP evidence, unchanged Pi/Web/Motion process and SDH
epochs, no Enable/nonzero TX. Encoder pose remains unavailable after origin
loss by design. Check SCH status RPC remains responsive; no claim that a
reported stop or idle phase is permission. Repeat after actual BUS-OFF
only if it occurs; do not deliberately induce electrical faults. H01-F02
remains open until target acceptance. Next: coordinated Registry 11
upgrade with CAN0 restart policy, source/build/inventory/rollback and
short target acceptance. H01-F04 unrelated transient HUD loss still open.

**Registry 11 pre-cutover build/inventory (29 December 2026):**
[build_registry11.sh](../../../deployment/motion/build_registry11.sh) builds the
six native Registry consumers (including the existing Motion/SCH/SDH
qualification targets), the complete tracked Web application and frontend
assets, and all required generated Protobuf bindings, as the normal user.
It retains a separate content-hash receipt for the coordinated candidate.
The historical installer remains Registry 10-only; the old Web-only
installer must not be used for this transition.

[registry11_inventory.py](../../../deployment/motion/registry11_inventory.py)
checks the exact pinned Registry 10 and 11 blobs and the additive 50 -> 70 ID
contract, verifies the candidate receipt, and observes both installed Registry
copies, native binaries, launchers, Web trees, installed bindings, unit/drop-in
hashes, current paired generations and telemetry-only process credentials,
and current CAN0 netlink configuration. No authority, account, installed
artifact, service or CAN setting is changed. The inventory, not the historical
install receipts, is the input for the next root-private stage and rollback
design; the CAN0 restart policy remains unchanged until fenced cutover.
Offline validation: 8/8 inventory tests, pinned transition verified against
the actual historical Git blob, shell syntax PASS. Full candidate build and
installed inspection are pending on the Pi; this step does not authorize an
upgrade or certify target readiness.

**Target build / inventory correction:** owner reported successful full
Registry 11 source checks and frontend build on Pi at `0987ced`. Inventory
stopped at a nonexistent installed standalone Command Registry JSON. SCH
compiles the source Command Registry into its generated header; the existing
deployment does not install that JSON. Remove the invalid path assumption,
retain native SCH and generated-binding hashes, and allow the unchanged
initial build receipt only when the checkout differs by this inventory/test/
documentation correction. Do not edit the existing receipt or rebuild the
candidate merely for this correction. No installed exchange or CAN change.

**Target inventory and root-private stage preparation (29 December 2026):**
owner reported REGISTRY11_INVENTORY_READY after the inspection correction.
CAN0 netlink evidence: administratively UP, NO-CARRIER, BUS-OFF, TX error
counter 256, RX 0, classic CAN MTU 16, 1 Mbit/s, sample point 0.750,
40 MHz controller clock, TX queue 128, restart_ms 0. This confirms the
existing BUS-OFF/restart-policy defect; no recovery claim yet.
[registry11_stage.py](../../../deployment/motion/registry11_stage.py) binds
the owner's saved inventory by digest, excluding only changing telemetry
receipts and CAN error/carrier state, while retaining actual configuration,
owners, generations, unit files and artifact hashes. It freezes and verifies
the isolated SDH/Motion qualification files before the separate-principal
no-CAN test, compares preserved installed bindings with the candidate, and
archives the exact previous/candidate native/runtime/Registry and Web trees
under /var/lib/yorik-registry11-release with a durable STAGED manifest.
No CAN, service, authority or installed artifact change in this step.
Existing Registry 10 release archive remains intact. Local stage 9/9,
inventory 12/12 and historical stage 9/9 offline tests PASS; real target
staging/qualification and actual cutover/rollback remain pending.

**Target staging correction:** the first staging attempt stopped before
qualification/archive publication on the installed SCH Python binding hash.
Source comparison (accepted Registry 10 Motion release at b14f5b8 versus
current source) confirms the additive MAN ingress schema: MotionInput and
MotionInputReceipt, request field 25 and reply field 17. The source SCH Python
client also changed. Both are required exchange dependencies for the already
tested SCH/Web candidate, not preserved artifacts. Include their exact installed
bytes and replacement hashes in the fresh inventory and rollback archive.
Keep the original build receipt immutable: the new binding was already in
its generated binding hashes, and the client is pinned to the original tested
checkout blob. Independently regenerate the SCH binding before qualification;
all other installed generated bindings still require exact equality.
No target exchange was attempted. Offline inventory 14/14 and stage 9/9 PASS.

**Registry 11 target staging accepted (29 December 2026):** owner reported
MOTION_SEPARATE_PRINCIPAL_QUALIFICATION_PASS, MOTION_TEST_NO_ACTUATION PASS
and REGISTRY11_RELEASE_STAGED. The approved root-owned bundle exists; no
installed service, file or CAN change was made during qualification.

**Coordinated cutover:** [registry11_cutover.py](../../../deployment/motion/registry11_cutover.py)
requires explicit bench restraint and the inventory approval. It verifies
the staged artifacts, installed owners and preserved dependencies; fences
affected units across reboot, stops them and retires the old two-epoch
Motion pair before exchanging the full archived release. The four-epoch
pair is allocated fresh, never replayed. Only CAN0 restart-ms changes
from 0 to 1000, with all managed owners stopped; this is a runtime
telemetry-only policy, not persistent boot configuration. Rollback restores
the exact previous files, Web trees and restart-ms 0 under the same fence.
No automatic rollback, motion authority, or actuation is introduced.
Coherent fresh owner generations and 24 telemetry receipts are required
before completion (VALID or UNAVAILABLE; receipt is not hardware readiness).
Old release verification still expects four receipts. Local cutover 14/14
and historical cutover 12/12 offline tests PASS. Target apply, rollback,
live telemetry and battery replacement acceptance remain pending.

**Registry 11 target observations (29 December 2026):** applied telemetry,
23/24 valid at last inspection (encoder pose unavailable after continuity
loss); operator confirmed all telemetry returned after manual CAN setup,
three battery hot swaps and Power dialog availability. Actual OS shutdown
and restart are not yet qualified. CAN0 was DOWN after boot, so the former
runtime-only configuration did not persist. HUD lost Control Link at idle;
the retained SCH reservation warnings identify the consequence, not the
initiating transport failure.

**Approved follow-up (source candidate, not installed):** root one-shot CAN0
provisioning with verified SPI identity, 1 Mbit/s, 0.750 sample point, SJW 5,
128-frame queue and restart-ms 1000. Never reset an already-UP interface or
touch CAN1. The Motion unit orders after the new optional provisioning unit;
absence of the DJI peer does not prevent OS services starting. Separate
release qualification/installation is required; the Registry 11 archive
must remain intact.

The telemetry-only SCH launch explicitly denies Motion admission and permits
Pi-only Power when no active/enabled Motion or unresolved gesture is observed,
without representing missing encoder feedback as standstill. Network and
actuation-capable maintenance keep the original fresh-stop fence. Power
sliders stay visible but disabled while blocked.

HUD changes: Overview coverage/health colour labels, fixed configured DJI
Mecanum profile (100 mm, not detected automatically), top-view rover,
visual deadband below 1 wheel RPM, one decimal IMU, local roll/pitch horizon.
Raw telemetry and validity are not filtered. Verify orientation direction and
responsive layout on the target terminal. Web State/Control emit bounded
link-end diagnostics (peer close code, receive/send and heartbeat ages,
state/control loss origin, IPC failure); browser failure codes 4101–4104
distinguish timeout, protocol, transport and authority. Ownership policy,
heartbeats, reconnect timings and command admission remain unchanged.
No root cause of the intermittent dropout is claimed. Source qualification:
4 mock CAN boot tests and 78 JS tests passed; the live loopback JS test needs
the target Web Python environment. Native SCH/ASGI and target acceptance
remain pending.

**Follow-up release staging:** target reported the complete Registry 11 source
checks and Web build successful for source HEAD `312b31a`. The separate
[followup_release.py](../../../deployment/motion/followup_release.py) verifies
that receipt and the APPLIED Registry 11 archive, repeats the separate-principal
no-CAN qualification, and freezes just the SCH executable, Web application
and dist trees, and three new CAN boot files under
`/var/lib/yorik-motion-followup-release`. Existing Registry 11 rollback bytes
remain unchanged. The shared release locks and persistent maintenance fence
serialize both releases. Both apply and rollback retain Registry 11, four
Motion producer epochs and the already qualified runtime CAN configuration;
the follow-up does not reset a live CAN link. Rollback removes the new boot
files and restores the former SCH/Web bytes. A new stage approval and bench
attestation are required before applying. Six follow-up transaction/scope
tests, 14 existing Registry 11 cutover tests and nine staging tests passed
offline; target staging and actual installation remain pending.

### IDLE operator motion — owner decision, 29 December 2026

IDLE means no inspection program is running, not measured standstill. The authorized operator may position the robot and exercise available subsystems in IDLE without pressing START, independently of the selected future program type. MAN and AUTO are inspection programs launched explicitly by START. MAN will share the operator movement path and manual/distance-triggered capture; AUTO will own movement internally and retain protective interruption. All subsystem commissioning starts in IDLE. No additional operating mode or alternate control path is introduced.

The owner retained the approved software command ceiling of 950 wheel RPM (nominal 4.9742 m/s straight-line peripheral speed for the 100 mm original wheel; stable loaded maximum is not measured). 15 RPM remains the measured working threshold with margin, not a minimum operator speed cap. The HUD Max Speed picker will select stepped longitudinal limits, bounded by the hardware profile and scoped SCH/SSM limits. Do not equate the selected cap with measured speed. The independent turn limit, acceleration/braking, combined wheel ceiling and 50% slide fraction remain separate.

**First source slice:** implement the approved HUD-02 independent dead zones (Drive 10%, Turn 15%, Slide 12.5%), signed Expo (40/60/50%), unit-disc normalization, automotive reversal and held-turn interlock in the existing GesturePad input path. No HUD time smoothing. An admitted intentional neutral discards all buffered axes and permits only a new pointer movement to request a new gesture; native standstill admission still applies. Loss/denial still requires a new touch. Mecanum quantization now sends zero for each sub-working wheel component instead of rejecting an entire combined target; never boost a small component to 15 RPM. This creates a bounded kinematic deadband/distortion near cancellation, to be verified on the secured stand. A nonzero body intent whose quantized vector is all zero sends zero with the original deadline and retains only the current gesture; explicit neutral still terminates it. The adapter independently rejects nonzero wheel values below 15 or above 950. No changes to the immutable telemetry-only runtime, authority, CAN, systemd, wire or release artifacts in this slice.

Local no-CAN checks: rebuilt Motion native sources with the tracked vendor sources; motion and service tests PASS, including a 74,088-vector combined-axis sweep across eight caps, full 950 RPM forward/reverse, low-speed zero/continuation, explicit neutral, deadline and permission-loss regression. Node profile and Control Channel tests: 26 PASS. Full generated native build, frontend build and stand acceleration/stop/combined axis behavior remain unverified.

**Next gate:** operational SCH currently has no scoped SSM Motion evidence, and Web/endpoint/supervisor remain TEST/telemetry-only. Implement a real fresh scope in the existing SSM observation contract, independent direct Motion readiness and ownership/IDLE/expiry/stop checks; qualify explicit control-capable paired runtime and rollback while retaining the current offline/passive telemetry recovery without auto rearm. Define authoritative user Max Speed request/readback, independently calibrated yaw/ramps, and apply through existing native gesture limits. Do not present local TEST speed drafts as applied. Complete target no-CAN positive/negative qualification and secured-stand acceptance before allowing routine use. Link dropout diagnosis follows this motion block; the known intermittent link loss remains an open fault, not a reason to lengthen the watchdog or bypass stop fences.

**Second source slice — scoped SSM observation:** SSM now reads the existing
LIVE/REPORTED `motion.propulsion.status` (producer
`motion.propulsion.diagnostics`, 1 Hz, 3 s freshness). A healthy
IDLE/ENABLING/ARMED status requires running, feedback, fresh ESC and battery,
valid encoder and no fault. Its absolute monotonic deadline is bounded by the
older of measurement and reception, the original SDH publication and the
3 s freshness limit; it is not renewed by rereading. Missing/invalid/stale
evidence, wrong producer and loss revoke the scope. The existing private
SafetyRestriction contract adds field 7; SCH accepts it only through the
existing SSM identity/sequence/heartbeat fence. Global deny, capture/storage
scope and their coverage remain unchanged. Production SCH selects fresh
Logic `program_idle` independently of MAN/AUTO selection; direct Motion
readiness, measured standstill, ownership, 100 ms gesture deadline and
protective fences remain mandatory. Telemetry-only launch independently
denies, and operational limits remain zero pending the speed contract. No CAN
or installed changes. Native generated IPC and paired SSM/SCH release
qualification remain pending; regenerate bindings together, not a Web bypass.

Local no-CAN verification: SSM scope and observation coverage tests, all 15
SCH core scenarios and the motion lane, bridge and owner suites PASS.
Generated protobuf/service integration, separate-principal admission and
revocation, target release and hardware behavior are not tested here.
Next: authoritative speed profile/readback and native limits, including
program-start/ownership transitions and subsequent control-capable launch.

**Third source slice — authoritative Max Speed selection:** SCH owns one
boot-local selected longitudinal limit. The previous five TEST choices
(0.25–1.25 m/s) extend in 0.25 m/s increments through 4.75 m/s and a final
4.974 m/s choice (floor of nominal 950 RPM × π × 0.100 m / 60, in mm/s);
950 RPM remains the independent wheel command ceiling. Selection is initially
unset (not zero measured speed or an implicit default); the 15 RPM working
threshold does not restrict UI selection. The native `MotionSpeedSelect`
uses the authenticated Web capability, exact lease/credential/bound pair,
expected selection revision and immutable RPC deadline. Only a genuinely
settled, fresh, unprotected IDLE control-capable binding admits change;
pending normal operations and Network maintenance deny it. A repeated
unchanged selection does not advance its revision. Stale revision rejects,
not retries. The existing OwnershipSnapshot/semantic revision and notice
provide initial and on-change profile readback (catalogue, selected mm/s,
revision, wheel ceiling) without a new socket or poll. The profile is not
measured speed or a hardware permit. The old telemetry-only launch and
historic TEST probe do not offer the new capability. No persistence across
SCH restart, and no movement solely from selecting speed.

Native gesture limits derive from the selected longitudinal limit, independent
qualified yaw limit and 950 RPM wheel ceiling. The yaw parameter is deliberately
unset until qualified; all operational limits therefore remain zero in this
slice. No changes to the existing isolated TEST motion policy. SCH core
(16 scenarios, including selection range/CAS/authority/settled/no default) and
Ownership (10 groups, including ON_CHANGE revision) PASS locally, no CAN.
Generated IPC/service build, Web adapter and HUD readback/selection, turn/ramp
limits, Program START/Network transition fencing, paired runtime and target
acceptance remain pending. Do not deploy the partial wire change.

29 December 2026 — Max Speed operator path (source slice).
Existing Control WebSocket and Web SCH adapter now carry a one-shot, bounded,
revision-fenced speed selection; ownership readback carries the native catalogue
and confirmed value. HUD removes the local speed draft, retains the separate
TEST Start Offset and inhibits gestures during selection. No selection is
inferred from a receipt, no replay after loss. Target speed catalogue remains
native and ends at 4974 mm/s (950 RPM theoretical straight-line ceiling with
100 mm wheels); no operational yaw qualification or live actuation change.
53 targeted JavaScript checks PASS, Python syntax PASS; new Python adapter
test awaits generated bindings/dependencies. Full coupled build, target
qualification and activation remain pending. Do not deploy this partial slice.

29 December 2026 — initial command dynamics (source slice).
The single Motion Service now shapes the already-limited continuous Mecanum
wheel vector at 300 RPM/s in both directions, with a common interpolation
factor and a maximum 100 ms elapsed step. This is a conservative command
profile relative to the prior unloaded ~333 RPM/s ramp attempt, not a measured
acceleration capability or loaded stopping-distance estimate. Nominal
0–950 RPM continuous ramp time is 3.17 s. Integer quantization and the
existing 15 RPM deadband are applied after shaping; actual integer command
steps can exceed the continuous per-tick increment at the deadband boundary.
No lower-speed boost, wheel ceiling change or repeated setpoint on tick.
Limits are immutable during each gesture; changes require STOP and fresh
standstill. Neutral, revocation, expiry, faults and teardown bypass the normal
slew; all previous deadlines and recovery fences remain active.

Initial pure-turn commissioning candidate is 30 deg/s (0.5236 rad/s,
equivalent to 20 RPM at nominal 200 x 200 mm geometry and 100 mm wheels;
the earlier raised-wheel direction/turn test exercised this magnitude).
This is independent of Max Speed and is not established under load.
The SCH live yaw enable remains zero until paired runtime qualification.
Source-only C++17 motion core, fake-port service/executor and telemetry
regression checks PASS (no CAN; no hardware acceptance). Generated IPC
build, coupled runtime and actual loaded response remain pending.

29 December 2026 — native IDLE ingress and transition exclusion (source slice).
Current native ownership and selected speed profile unlock the existing
one-shot LIVE Web/SCH motion transport; no Web readiness or hardware permit
is invented. The IDLE joystick does not depend on MAN/AUTO selection.
Native policy additionally inhibits IDLE gestures during pending/uncertain
START or RESUME and Network Maintenance. START/RESUME in a control-capable
binding require fresh Motion standstill at admission and pre-execution;
ordinary mode selection is unaffected. Existing power/ownership stop fences
and independent SSM, source deadline, replay and protection checks remain.
Telemetry-only runtime, zero unqualified live yaw, and existing isolated
TEST contract remain unchanged. SCH Core 17 scenarios PASS, 54 targeted JS
and 19 Web Python tests PASS (no CAN); Python syntax PASS. Native generated
IPC build/adapter test, explicit paired control-capable launch, SSM/Logic
integration on target, rollback and protected-stand acceptance remain pending.
Do not install this partial source slice.

29 December 2026 — paired launch configuration (source slice).
The existing root lifecycle is the sole mode owner. At pair preparation it
accepts exactly YORIK_MOTION_CONTROL=0 (default) or 1. The selected mode is
pinned with the fresh SCH/Motion identities and SDH producer grant, passed
through the existing root-owned one-shot launch and SCH tickets. Neither Web,
Logic nor an environment change in either child can select the other mode.
The old telemetry ticket layout and launcher flags remain the default.
Control-capable native launch selects the Latched Motion Service and Control
IPC endpoint; the matching SCH binding selects the initial 30 deg/s yaw
profile. Independent endpoint and SCH policy fences remain; a mismatched
pair cannot authorize actual actuation. No wire schema, new mode of operation,
systemd unit, CAN provisioning or installed service change in this slice.
Readiness receipts report the paired mode, not physical readiness or arming.

15 Motion lifecycle, 10 SCH lifecycle and 27 existing release/rollback
source tests PASS (no CAN); Python syntax PASS. Generated C++ IPC build and
separate-principal tests for the control-capable launch remain unverified.
The active transport fault latch presently prevents telemetry-side recovery
after DJI power loss in Latched mode. Preserve the verified hot-swap behavior
by qualifying telemetry recovery without rearming, replaying a command or
clearing the actuation fault automatically. Do not activate control yet.
Switching back to telemetry-only must retire both owners and create a fresh
telemetry pair under the new supervisor before legacy rollback tooling is
used; legacy cutovers intentionally recognize only the old telemetry ticket.
Next: recovery behavior, coordinated release/rollback and protected-stand
acceptance, including independent SSM/Logic authorization and physical stop.

29 December 2026 — telemetry recovery with actuation fault retained.
The control-capable service now stays present on a failed cold start and
after transport loss; CAN acquisition is passive until a CRC-valid peer
packet, including on initial control startup. The existing transport owner
retires its single-use handler asynchronously, waits for full retirement
before replacement, and retries with the existing 2 s backoff/5 s feedback
deadline. If a protective STOP was admitted on the original still-running
handler, preserve that transport instead of cancelling its queued STOP;
monitor fresh feedback with a bounded 2 s stale-feedback grace. A healthy
handler need not be replaced just because a command fault was latched.
A replacement handler starts clean, requests STOP only after ready feedback,
publishes fresh measurements and retains the original fault reason. No
automatic arm, gesture replay, fault clearance, reset of a previously
established pose origin or physical standstill assertion follows recovery. The existing phase remains FAULT
throughout, so both SCH and Motion independently deny actuation, including
a new gesture, until explicit coordinated owner reconciliation/restart.
The telemetry-only behavior remains unchanged. This source slice does not
introduce a fourth Robot Logic mode or change service deployment.
Source-only C++17 core, fake-port service/executor and telemetry suites PASS
against current driver sources (no CAN; checks include restoration of a fresh
battery sample while faulted, cold start, repeat peer loss, stale-running
transport, retry timing, shutdown and rejected old/new gestures). Target
generated IPC build, real hot-swap in control-capable mode, and coordinated
control release/rollback remain pending. A faulted pair must not be used to
drive; even after DJI power is restored, explicit owner reconciliation is
required.

29 December 2026 — coordinated IDLE control release candidate.
Use the existing Registry 11 build and source checks, then
deployment/motion/idle_release.py stage with an explicit build directory.
The root-private archive freezes the measured telemetry follow-up baseline,
seven fixed exchange artifacts (Motion/SCH/SSM binaries, Motion/SCH
supervisors, additive SCH generated binding and client), both Web trees and
the exact rollback versions. Existing registry, other generated bindings,
CAN boot files, CAN timing and unrelated services are retained. The existing
maintenance lock/fence, process absence and retired-pair checks protect the
exchange. Only an explicit approved, bench-secured apply publishes the
85-yorik-idle-control.conf drop-in and starts fresh paired identities. Verify
the root ticket mode and both real native argv modes; telemetry receipts
are not actuation qualification. Rollback uses the same fence, validates a
retired CONTROL pair only in this explicitly scoped release, clears the
retired ephemera, removes the drop-in and restores the previous binaries
and Web trees. No automatic rollback or restart on uncertain failure.

Source transaction tests and historical release regressions PASS
(9 new, 41 historical, no CAN/systemd); Python syntax PASS. Target build,
regenerated bindings and separate-principal no-CAN qualification, approval
and physically restrained HUD acceptance still pending. Before apply, DJI
must be powered, all wheels securely raised; rollback likewise requires
physical restraint and independently observed standstill. A recovered
actuation fault still requires explicit coordinated reconciliation, never
a replay. No new firmware, program mode or CAN configuration is introduced.
The existing HUD presentation source assertion was updated for the approved
selectMotionSpeed binding (26/26 presentation tests PASS). A broader local
JS run before that correction reported 247/255 PASS, one obsolete assertion
and seven integration tests requiring the target Web Python/protobuf
environment; no complete frontend/backend regression claim here.

IDLE target build at 6944337 stopped in SCH service: motion_policy() was
declared const but invokes NetworkMaintenance::fenced(), which may retire
a settled root revision marker. Correct the private policy method's
constness (all callers are owner-thread non-const methods); retain the
existing network blocker and reconciliation behavior. Include these two
files in the exact release scope; a fresh build receipt at the corrected
HEAD is required. No runtime exchange occurred. Target rebuild pending.

IDLE rebuild reached the historical Registry 11 inventory tests. Their
positive and binding-mismatch cases used the live SCH client instead of
the original release fixture. The original pinned blob remains correct
for the Registry 10 -> 11 migration; IDLE has its own current-HEAD
receipt and exchange scope. Isolate historical client tests with a
temporary pinned fixture and explicitly test client mismatch rejection.
Do not change the production migration pin. Target rebuild pending.

### IDLE target follow-up — Power independence and transport diagnosis

Owner reports the IDLE release APPLIED at `32cb523`: initial wheel twitch,
subsequent active resistance/no drive, speed selection and Power rejected.
Logs show transport fault at 23:01:43 and telemetry-only recovery with
actuation fault retained at 23:01:45. Later capture was after DJI power
removal; ENOBUFS/BUS-OFF/RX drops cannot establish the initial cause.

Supersede the prior Motion precondition for OS Power only: admit authorized
Power using the existing non-Motion readiness checks; preserve the boot-local
Power fence, immediately revoke propulsion, and give STOP evidence up to
2 s from admission. If evidence remains unavailable, emit a critical
`POWER_MOTION_UNCONFIRMED` event and proceed to the existing normal login1
shutdown/reboot once fresh Storage settlement and other existing conditions
are satisfied. This is not a stop certificate, DJI power-off command or
change to program/network/gesture admission. Normal systemd owner retirement
remains mandatory; explicit Motion close permits up to 100 ms protective
STOP/DISABLE TX drain before transport stop. Fault teardown remains immediate.
Separate sender deadline and CAN TX errors; log transport counter snapshot
at control fault. No deadline extension, automatic rearm or new permissions.

Next: determine initial command failure and explicit recovery contract,
then decouple idle speed selection, complete bench/HUD acceptance, diagnose
intermittent HUD link, and only then investigate ESC temperature availability.
Source changes only; neither target build nor installed exchange performed.
Local GCC C++17 SCH Core (including power grace/fences), all three vendor
tests and Motion service/executor tests PASS without CAN. Full generated
SCH Service/Protobuf build, actual shutdown protective dispatch, power-cycle
and control qualification remain pending on target.

### IDLE command continuity and configuration follow-up

Two source-level timing defects were found during the incident review:
HUD scheduled its 40 ms refresh after the receipt instead of the prior
transmission; SCH compared an admitted replacement's receipt time to the
previous command's expiry. Pace from transmission, retaining a single
in-flight request; validate the admitted replacement against its own
immutable deadline. The 100 ms TTL, no-replay rule, STOP fencing and
fresh-evidence motion admission remain unchanged. These defects can
explain false expiry, but the original combined transport log does not
identify which failure occurred.

Max Speed selection is a revision-fenced configuration mutation, not
actuation. Allow it in authorized logical IDLE without an active gesture,
even if STOP remains unresolved or Motion telemetry is unavailable.
Retain existing protection, transitional, ownership and maintenance
fences. Selection does not clear a fault, grant movement or change a
captured gesture's limits. The tested 15 RPM working minimum and agreed
950 RPM ceiling are unchanged.

Local C++17 MotionBridge, MotionOwner/typed ingress and SCH Core tests
and Node ControlChannel tests (27) PASS without CAN; delayed receipt
regressions cover both timing changes. Full target build and physical
acceptance remain pending. Explicit coordinated paired recovery is
still required after a latched transport fault: retire the old owners,
verify new identities and grants, never replay a gesture. Implement and
qualify this through the next release transaction, not by clearing a
live fault flag. Do not treat restored telemetry as re-armed control.

### Explicit IDLE Motion recovery

The applied IDLE archive now supports a root-only, explicitly approved
`recover` operation on a secured bench. Reuse its exact installed hashes,
control drop-in, existing release locks and persistent maintenance gate.
Require operational logical IDLE, current paired receipts (individual
values may be UNAVAILABLE), peripheral readiness, unchanged CAN
configuration and no competing Power/Network maintenance. Stop and retire
the old owners through the existing lifecycle; verify absence and start
the same binaries, requiring fresh SCH/SDH/Motion identities and producer
epochs. No artifact exchange, CAN reconfiguration, fault-bit reset,
gesture replay or automatic recovery. On failed retirement, startup or
identity verification, keep the maintenance fence and stop the incomplete
pair; do not retry. This is not a physical stop or actuation certificate.

Recovery interrupts HUD and dependent services, not the OS/network
configuration; the boot-local SCH speed choice and lease are not
preserved. An explicit fresh operator gesture is required after normal
admission checks. If the owners cannot provide the baseline receipts or
are not operational, this narrow recovery refuses; inspect the fault
instead of bypassing retirement. For the next stabilization release,
bind recovery to its own verified applied archive, not the superseded
IDLE manifest.

Local transaction tests (15) PASS with mocked services and CAN; recovery
tests now run in the target source build. No target execution, install,
or physical recovery acceptance yet.

### Consolidated IDLE stabilization release

A separate immutable archive links to the exact APPLIED IDLE manifest
(`32cb523`). The source scope is limited to the approved Power,
command-timing, speed configuration, transport diagnosis and recovery
changes. Only the Motion and SCH executables and frontend dist are
exchanged; preserve installed SSM, runtime scripts, SCH bindings/client,
backend app, registry, CAN0 configuration and CONTROL drop-in. The build
also runs the three DJI vendor test executables and both release/recovery
transaction suites. A fresh build receipt and isolated separate-principal
no-CAN qualification precede explicit inventory approval and bench apply.

Use `deployment/motion/stabilization_release.py` for stage/status/apply/
rollback/recover. Unlike the historical IDLE exchange, both rollback and
candidate remain CONTROL. Recovery uses the stabilization archive and not
the superseded parent; no automatic recovery of authority or actuation.
Rollback restores the exact former artifacts; failure leaves the existing
maintenance fence, without automatically starting Mixed/unknown owners.
Expected successful cutover result: `MOTION_STABILIZATION_RELEASE_READY`.
This establishes a verified runtime exchange, not physical motion
qualification. Target build, staging and bench acceptance remain pending.

### 30 December 2026 — owner incident follow-up (open)

After reboot of both Pi and DJI, first joystick gesture moves wheels; after release, further movement is delayed for a prolonged unspecified interval. Actual timing, rejection reason and phase sequence not captured. Do not mark the IDLE motion control release accepted. Owner paused propulsion development: complete structured Logger, diagnose Web link and CPU regression, audit actual control chain and compare admission/release/stop/fault/rearm behavior against approved requirements before any behavior correction. See [Logger handover](../../../logger/Developing.md). Source-only Motion observation hook emits existing phase, feedback, actual fault enum and observed stop transitions without changing motion policy.

### 30 December 2026 — KISS B0 target report / B1 proposal

B0 capture reviewed; verified installed release identity and stationary FAULT-state CPU reference. Actual FEEDBACK fault persisted in the ledger despite recovered data. Do not mark actuation or WLAN recovery qualified. See [root KISS audit](../../../MOTION_KISS_AUDIT.md), §§9–10, for evidence, remaining limits and proposed latest-value contract. Next action: owner acceptance of B0/B1, then B2 source implementation with coordinated B3/B4 cutover. No runtime changes; no new hardware tests required at this design gate.

### 30 December 2026 — KISS B1 approval and B2a

Owner accepted B0/B1 and 25/50/75/100% speed selection (25% after restart, 15 RPM nonzero threshold, 950 RPM absolute cap). B2a source separates scoped Neutral from global protective STOP, retains healthy enable between gestures, preserves sender TTL and fences stale input. Explicit reconciliation after genuine fault requires trusted new Arm and fresh stopped transport. See [root audit](../../../MOTION_KISS_AUDIT.md), §§10–11. B2b SCH lane/bridge, B3/B4 complete migration, generated IPC and target verification remain open; no intermediate deployment.

### 30 December 2026 — KISS B2b source

SCH forwards scoped release to Motion Neutral and retains the healthy enabled path across ordinary gestures; protective STOP still dominates. Local native lane/owner/bridge and actual Motion executor with fake port PASS (30 cycles, one Enable). Ambiguous IPC recovery stops without replay; genuine fault reconciliation B3 and coordinated WEB migration B4 pending. Generated IPC and physical qualification remain open. See [root audit](../../../MOTION_KISS_AUDIT.md), §12. No intermediate deployment.

### 30 December 2026 — KISS B3 source

Native Motion owns recovery eligibility; SSM supplies authentic scoped observation freshness, not duplicate positive readiness. Fresh STOP proof and a new authorised gesture are required after genuine fault; normal Neutral remains distinct. Existing bounded power STOP wait and unconfirmed warning preserved. Local SCH/SSM/native and integrated fake-port tests PASS; no generated/target qualification, live CAN or OS power test. Programme/network transition stop evidence remains required. See [root audit](../../../MOTION_KISS_AUDIT.md), §13. B4 next, no intermediate deployment.

### 30 December 2026 — KISS B4a source

Approved profiles are now SCH-owned wheel command ceilings (237/475/712/950 RPM), boot default 25%, unchanged 15 RPM nonzero threshold and real neutral zero. Existing independent yaw/slide constraints and nonlinear input retained. Local native and targeted WEB tests PASS; no generated-wire, installed or physical qualification. B4b latest-value migration remains open. See [root audit](../../../MOTION_KISS_AUDIT.md), §14. No intermediate deployment.

### 30 December 2026 — KISS B4b source

Independent input clock and latest-only HUD/WEB/SCH path implemented; normal release no longer waits for prior ACK. Retain 25 Hz initial admission cadence, 100 ms original deadline, separate protective STOP and existing native fences. Local 57 JS, 25 Python ingress/control and strict C++17 owner/fake-port checks PASS. Generated-wire and target qualification remain pending; no installation or physical test. See [root audit](../../../MOTION_KISS_AUDIT.md), §15. B5 diagnostics and efficiency next.

### 30 December 2026 — KISS B5 stop-event source

Use the existing adapter request timestamp to deduplicate observed standstill for the same admitted STOP/Neutral. Preserve fresh evidence and all native control behavior. Strict C++17 projection and outbox regression PASS; actual target durable receipts, remaining diagnostics and SCH resource analysis pending. See [root audit](../../../MOTION_KISS_AUDIT.md), §17. No CAN or installed changes.

### 30 December 2026 — KISS B5 recovery reporting

Passive retry phase chatter and repeated failure reasons coalesced at the existing logger observer; owner counts real failed attempts and reports bounded cumulative summaries and final outcomes in journal in both modes. Actual recovery cadence, fault latch, evidence, STOP and authority unchanged. Strict local native checks PASS (including 32 counted retry failures per mode and a distinct unresolved outage at shutdown). Raw driver messages remain unchanged. No installed/CAN or durable receipt qualification; SCH efficiency next. See [root audit](../../../MOTION_KISS_AUDIT.md), §18.


### 30 December 2026 — KISS B6 bench and feedback correction

Owner accepted normal bench control, all directions and speed selection, repeated gestures and Logger behaviour; 100% acceleration fault remains open. Distinguish the ESC baseline from the original coherent measurement. Transient rejected intervals cannot refresh its existing age or certify standstill; explicit invalid ESC data still fails immediately. Expanded one-shot CONTROL fault journal with bounded rejection context and original deadline margin. Four strict local native suites PASS; no intermediate deployment or live high-cap acceptance. Next: explicit Motion Reset Fault through existing authority and deadline correlation, separate DMA investigation, then floor joystick tuning. See [root audit](../../../MOTION_KISS_AUDIT.md), §21.

### 30 December 2026 — Native explicit Reset Fault

Separate genuine fault reset from Arm. Reset requires fresh recovered disabled STOP evidence, clears the software latch only, and requires a subsequent new gesture. Existing isolated expiry recovery unchanged. Native interface and existing SCH worker/owner implemented; strict local service/executor, bridge and owner fixtures PASS. Generated-wire qualification, public typed request/HUD button and real bench verification pending; no intermediate deployment. See [root audit](../../../MOTION_KISS_AUDIT.md), §22.

### 30 December 2026 — Reset Fault HUD and command integration

Complete source route through existing WEB and SCH, with a discrete button in Motion. Admission does not clear displayed fault: existing LIVE Motion report remains authoritative. Local 44 Node and 38 Python tests PASS (isolated Web/fake native adapter); generated bindings, native probe, production frontend build and physical acceptance pending consolidated release. See [root audit](../../../MOTION_KISS_AUDIT.md), §23.

### 30 December 2026 — Deadline incident correlation

Motion fault journal includes absolute monotonic deadlines; vendor Handler reports the actual expired scheduler deadline and ACTIVE/QUEUED/ENABLE boundary in its existing incident line. Trace original WEB credit and SCH clipping/dispatch via the existing journal (no per-sample output). Unchanged expiry and recovery policy. Strict local native service and TX scheduler tests PASS; target cause still open. See [root audit](../../../MOTION_KISS_AUDIT.md), §24.

### 30 December 2026 — RP1 SPI/DMA warning

Historical 4-versus-3 DMA source-burst warning matches an upstream Raspberry Pi Linux diagnostic defect (issue #7826, merged PR #7827). No evidence that this warning itself denotes lost CAN frames; verify local DMA channel/driver mapping and stationary counter deltas. Keep CAN boot configuration, DMA, SPI speed and kernel unchanged for consolidated Motion qualification. Source audit only; platform update deferred and actual high-cap fault cause open. See [root audit](../../../MOTION_KISS_AUDIT.md), §25.

Owner stationary check confirms affected kernel, DMA channel and SPI0 ancestry; 27,036 RX and 5,948 TX packets during the 15-second interval, no counter increase in errors or drops despite two warnings. Specific warning attribution accepted; no kernel update/configuration change. Fresh coordinated build/isolated IPC qualification next, then fenced release over the applied KISS parent. Actual high-cap/floor acceptance remains open. See root audit §§25–26.

APT indices refreshed; no fixed stable kernel available (installed/candidate 6.18.65). Upstream diagnostic fix merged, target remediation deferred until approved stable update and comparable stationary CAN/kernel-event regression. Only Debian Security sudo updated. See root audit §25; proceed with §26 fresh candidate qualification, not deployment.

Owner B6 build and isolated qualification complete (262/262 Node tests and successful production build; source `5a7b774c969c0756dc3bdaf506dfb2c35c77697f`). Next use the owner-approved [unified installer](../../../DEPLOYMENT.md), with the immutable B6 descriptor `deployment/release_manifest.json`, to stage and review exact scope; no new Motion-specific installer. Source-level installer regression 12/12 and historical KISS regression 7/7 PASS. No target installation or physical acceptance yet. See root audit §26.

### 30 December 2026 — Manual control/telemetry separation after B6

Owner reports unified B6 applied/READY (not actuation qualified); high-cap fault and manual reset blocked by encoder stop evidence. Supersede the manual/post-fault standstill requirement above: measured RPM and telemetry quality are diagnostic, the requested 950 RPM cap remains, manual reset/arm require current command transport and actual protective zero SocketCAN write, not encoder stillness. No automatic re-enable; maintenance/power/program and physical bench checks retain their separate physical evidence. Reset below chassis with green/red/pending/unknown states. Source checks summarized in [root audit §27](../../../MOTION_KISS_AUDIT.md). Next complete fresh Registry 11 build and isolated qualification; stage Motion/SCH/Web only using existing unified installer; secured-bench high-cap, reset and watchdog tests before joystick tuning. No physical PASS inferred.

### 30 December 2026 — Manual joystick geometry and pivot

Owner reports maximum-speed operation stable without faults after the B6 correction, normal control and approved Reset location. New tuning: geometry-based Drive/Turn (up to 85 px) and Slide (up to 90 px) throw, fixed 4/6/5 px neutral bands, larger isolated hit areas, unchanged Expo and PTZ; Max Speed captions cleaned. Pure manual Turn beyond neutral maps 15 RPM to the configured yaw cap without affecting mixed vectors, maximum command cap, slew or STOP/authority. At current nominal yaw cap pure pivot remains limited to 15–20 RPM; loaded low-speed capability unqualified. See [root audit §28](../../../MOTION_KISS_AUDIT.md). Local five SCH suites and 50 Node checks PASS. Target build/isolated and actual operator tests pending; use existing installer SCH + Web only, then decide further tuning from measured results.

### 30 December 2026 — Direct Yaw and profile-linked turn

Owner accepts joystick geometry but reports ineffective turns on raised chassis at prior commanded 20 RPM. Replace Automotive Steering with Direct Yaw, ±10° horizontal pivot sector and continuous transition; pure-turn command map 15 → 31/47/63/80 RPM for 25/50/75/100%. Provisional 120°/s full-profile ceiling, not a loaded-motion acceptance. Drive, Slide, Motion and protection paths unchanged. See [root audit §29](../../../MOTION_KISS_AUDIT.md) for calculation, evidence and tests. Five SCH suites and 51 focused Node checks PASS; full Pi build and isolated qualification next, then existing installer SCH + Web and secured raised target trials.

### 31 December 2026 — Input expiry without transport restart

Owner incident logs from 30 December show valid feedback at two active-command deadlines and Web retiring a gesture despite fresh accepted input; see [root audit §30](../../../MOTION_KISS_AUDIT.md) for precise timings. Fresh input and SCH receipt now separate; independent TX expiry immediately writes protective zero while retaining CAN feedback/heartbeat on success, then existing owner STOP fence and new gesture only. Actual failures remain critical and latched. Local 43 Python and ten native suites PASS; bench harness compiled, not run. Next fresh Pi Registry 11 build and isolated qualification; stage Motion/Web only. Secured raised acceptance: normal release, uninterrupted input, deliberate input interruption with healthy CAN, successful zero write, measured physical response, retained feedback and explicit new gesture. No floor qualification yet.

**31 December 2026 — Owner acceptance:** Registry 11 source checks, isolated qualification and unified staging PASS (`c353035`); owner subsequently reports correct manual control, turns and pivots, no observed errors. Close the reported joystick/usability and recurrent interruption correction for this bench session. Do not reopen without evidence. Deliberate expiry/STOP, actual feedback continuity during expiry, profile measurements and loaded floor acceptance remain open. See [root audit §30](../../../MOTION_KISS_AUDIT.md).
