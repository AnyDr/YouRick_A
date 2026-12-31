# YORIK-A — Motion control and core integration: KISS audit and correction plan

**Date:** 2026-12-30 (Europe/Berlin)  
**Audited source baseline:** `AnyDr/YouRick_A`, `main`, `316e1012a2d82d611af7bf47ae1bd754b46ad7cf`.  
**Status — 31 December 2026:** historical correction record, B6/feedback/joystick/Direct Yaw/input-expiry functional commissioning accepted by owner on the secured development bench. Current residual qualification and architecture are in the [Propulsion handover](docs/Build_Development/03_Propulsion/Developing.md); physical SubS01/M1 remain open.  
**Lifecycle:** Superseded as an active plan; retained as historical evidence pending explicit owner approval for removal. §§1–28 include earlier requirements, proposed actions, deadlines and assumptions superseded by later entries; do not execute their deployment/checklists or reintroduce old encoder/steering/ACK gates. §§29–30 and the current handover define the final disposition. The [immutable pre-reconciliation record](https://github.com/AnyDr/YouRick_A/blob/68b8922f8d14fb939d3b1742844b795c75e76c43/MOTION_KISS_AUDIT.md) retains the full audit. No second architecture specification.

## 1. Purpose and boundaries

Restore the intended distributed architecture: each subsystem owns its own job, control is responsive, status reflects reality, and resource expenditure is proportional to actual requirements. This is an inspection rover, not an exercise in maximising the number of interlocks.

The audit is based on the pinned repository tree, source inspection of the motion/control/SSM/driver path, applicable repository instructions and architecture documents (especially `docs/en/19_Software_Architecture.md`, `docs/en/21_Robot_Logic.md`, `docs/Build_Development/EngineeringAudit.md`), and the owner's actual Pi/CAN/HUD observations. Relevant local source snapshots were compared against Git blob identities. Source inspection is not proof of the currently installed binaries, hardware behaviour, or causation of every reported incident. Confirm these on the target before implementation or cutover. No additional motor experiments, deployment, or live CAN operation were performed for this document.

**Preserve:** existing SCH authority, Inspector/Developer/Observer policy and exclusive control lease; Robot Logic IDLE/MAN/AUTO semantics; SDH typed data and validity; SSM independent restrictions; one CAN owner; native driver stop/deadline protection; system power management; network configuration transaction and rollback; logger durable ledger; cameras, storage and inspection workflow; existing HUD appearance except agreed functional corrections. Do not create another service, database, mode, watchdog thread, command queue, or permission authority merely to simplify the existing ones.

**Scope:** joystick-to-wheel control, readiness, stop/recovery semantics, associated status/logging, avoidable hot-path work and non-regression interfaces. Do not implement MAN/AUTO programmes, redesign hardware protection, change Wi-Fi/router settings again, or investigate motor temperature protocol until after connection/control stabilisation.

## 2. Established evidence

| Evidence | Status and implication |
|---|---|
| 32,768 encoder counts per revolution; six-stage wheel test PASS (four individual, all forward and reverse) | Bench verified, mapping and signs retained. |
| Wheel diameter 100 mm, wheelbase 200 mm, track width 200 mm | Owner-approved geometry. Command order FR, FL, RL, RR; physical forward signs +, -, -, +. Preserve lateral slide and yaw kinematics. |
| 12 RPM: 0/80; 13, 14, 15 RPM: each 80/80 passes | Repeatable unloaded start/sustain threshold 13 RPM. Approved operating minimum 15 RPM (about 0.079 m/s ideal wheel circumferential speed, not an enforced minimum chassis speed). |
| Maximum-speed trials aborted by ESC instantaneous speed peaks near 1,000 RPM; encoder window averages continued tracking | ESC instantaneous RPM is noisy at high speed. 950 RPM is the approved command ceiling, **not** a qualified sustained speed under load (ideal wheel circumferential speed 4.97 m/s). Preserve common proportional wheel saturation; no claim of safe field speed. |
| Heartbeat retained but wheel commands suppressed: wheel continued rotating for entire 2 s observation | Merely ceasing setpoints while maintaining heartbeat is not a stop. |
| All CAN TX suppressed: wheel stopped in roughly 300–400 ms; heartbeat restored without motion in tested case | Useful measured fallback under specific unloaded bench conditions; not a universal stop-distance guarantee. |
| Disabled / lost heartbeat: free wheel by hand; enabled zero / heartbeat restored: perceptible resistance | Holding vs braking torque and thermal capability not quantified. No indefinite holding or hillside safety claim. |
| Telemetry and battery hot swaps on three packs recovered; initial releases required CAN boot configuration | Preserve automatic telemetry recovery and configured CAN0 boot; do not conflate telemetry recovery with authority to move. |
| Owner reports motion until first joystick release, long delay before subsequent motion, later propulsion FAULT; speed selection rejected | Confirmed symptom; causal chain below is a source-supported hypothesis, not a fully correlated trace of every failure. |
| Target incident: COMMAND_DEADLINE_EXPIRED; Motion fault 4 (ADMISSION), tx_expired=1, tx_failures=0, rx_errors=0, rx_overflows=0 | At least one real deadline/admission-related fault, not evidence that DJI mechanics are faulty. Capture initiating condition separately from resulting fault. |
| CPU snapshot near boot: 13.5–15% aggregate busy; SCH main thread around 18% of one core, WEB hot thread ~7%, SDH ~6%, CAN IRQ ~5% of one core | Measured snapshot, not steady-state budget. User also reports ~20% per core in HUD. Suspected excess policy arbitration/IPC work requires A/B profiling. 59.3 C, throttled=0x0, 6.6 GiB available, no swap in sample. |
| Connection loss: WEB CONTROL_LINK_END peer code 4101; separate Wi-Fi GTK rekey sequence, disconnect reason 2, 5 GHz -> 2.4 GHz -> 5 GHz | Correlation to investigate, not proof of a single root cause. One incident's Wi-Fi event occurred approximately 208 s after the control-link event. Power save was on in captured output; owner subsequently changed Wi-Fi settings/split SSIDs. No post-change long-run proof yet. |
| Ledger grew from 670 to 1017 normal records over roughly five minutes; repeated MOTION_STOP_OBSERVED; critical fault receipt committed | Event spam can bury useful faults. A clean HUD view is not proof of a clean ledger. Inspect both projection and durable receipt. |

Scope of earlier PASS results: isolated fake-port/native IPC, separate-principal and source acceptance passed at their respective releases. These do not qualify physical actuation. The last deployed release receipt explicitly reported `actuation_qualified: false`.

## 3. Actual command path and findings

Current path (logical, not one process):

```text
HUD ManualMotion -> Control WSS -> WEB MotionIngress
 -> SCH admission / MotionOwner / MotionLane / MotionBridge
 -> Motion IPC -> MotionExecutor / MotionService
 -> DJI adapter -> Handler / TX scheduler -> CAN0 -> DJI
                          |
              Motion telemetry -> SDH -> SSM -> SCH policy
                              -> HUD and Logger
```

| ID | Source locus (relative to audited HEAD) | Finding / consequence |
|---|---|---|
| A01 | `web/frontend/src/services/manualMotion.ts`, `controlChannel.ts`; `web/backend/app/sessions/motion.py`; `core/sch/motion_ingress.hpp` | Frontend TTL=100 ms, period=40 ms, one pending receipt. Clock request yields one-shot server anchor, next anchor depends on admitted input response. A slow/lost receipt blocks the next fresh sample; release can wait behind pending BEGIN/AXES. Freshness is valid in principle, but the per-sample round trip competes with the deadline. |
| A02 | `core/sch/motion_lane.hpp` (`begin`, `offer`, `revoke`, `confirm_stop`), `motion_owner.hpp`; `core/motion/motion_service.cpp` (`arm`, command and stop transitions) | Exact zero ends gesture and sets stop-required. A new BEGIN needs standstill and clears prior fences only after evidence; executor separately demands readiness/standstill. Feedback standstill uses 250 ms quiet window, per-wheel cumulative absolute count limit 64; stop wait can be 2 s. This contributes to an avoidable re-enable cycle after ordinary joystick release. Do not demand physical standstill for every change in direction or vector. |
| A03 | `core/sch/motion_bridge.cpp`, `motion_bridge.hpp`; `core/motion/ipc/motion_ipc.cpp`; `contracts/motion/v1/motion_command_v1.proto` | Native bridge polls ~10 ms active/stop, waits in 5 ms increments, idle status ~50 ms, bounded RPC 20 ms; motion endpoint uses ~5 ms receive/tick. One RPC in flight is good, but status/arm/STOP/command and chained deadline checks contend. A rejected STOP or thrown transport exception can end the worker without rebind: a transient transport loss can become a permanent unusable command path until restart. |
| A04 | `core/ssm/assessment.cpp` (`diagnostic_ready`, `assess`); `core/sch/safety_fence.hpp`, `service.cpp::motion_policy`; `motion_lane.hpp` | Motion publishes readiness through SDH; SSM accepts only selected phases (IDLE, ENABLING, ARMED) with fresh feedback/battery/encoder; SCH then uses SSM evidence deadline plus direct bridge evidence. Positive readiness is duplicated; STOPPING suppresses the same evidence needed upstream. Keep independent SSM restrictions, remove this circular positive dependency on Motion's own status. |
| A05 | `core/motion/motion_service.cpp`, `dji_adapter.cpp`, `feedback.cpp`; `libraries/robomaster_can_controller/src/handler.cpp`, `tx_scheduler.cpp` | Source, lane, bridge, executor and driver all enforce parts of expiry. Driver TX scheduler prioritises STOP/disable; expiry can stop all transport. Motion latches admission/transport faults and may recover telemetry while leaving actuation latched. Preserve original deadline to final owner; classify ordinary timeout separately from hardware/transport malfunction; don't turn every neutral or normal expiry into a permanent fault. A downstream local watchdog remains necessary. |
| A06 | `core/sch/service.cpp::step`, `motion_policy`; `core/sch/network_maintenance.hpp::fenced` | Three policy/advance calls per service pass; network fencing reads root-managed transaction state from filesystem. Protect channel poll can be 2 ms. Repeated reads and identical policy recomputation are credible resource costs; actual loop cadence and cost not yet measured. Use one consistent snapshot per pass and refresh on relevant state/action, without caching a permissive state across a fence. |
| A07 | `core/sch/service.cpp::power_block`, `advance_power`, `read_authority`, configuration/network sections; `motion_owner.hpp::configuration_idle` | Current source no longer uses motion stop as a veto in power admission; bounded wait then POWER_MOTION_UNCONFIRMED event and OS action if existing non-motion conditions hold. Verify deployed version and actual reboot/shutdown. Speed selection is a configuration operation; stale lane/bridge ownership can reject it. Network transition has a separate stop-confirmation dependency: retain its present policy pending specific review, not a stealth bypass. |
| A08 | `core/motion/log_events.hpp::MotionEvents::observe`; current logger/WEB read path | Every false->true standstill observation is logged, even without a new real stop episode. Normal event history can grow rapidly. Actual faults and recovery must be attributable to original transition; do not log polling ticks as incidents. Verify the HUD event feed and role filters against ledger receipts, not only console output. |
| A09 | SDH producers in `core/motion/telemetry.cpp` / `telemetry_contract.hpp`; data registry; HUD state/presentation | Telemetry validity is distinct from motion readiness and authority. Zero presentation needs a display-only near-zero rule (no signed zero flicker); encoder-derived average speed, raw ESC data and odometry quality must remain distinct. Do not fabricate unavailable values. Preserve DJI battery as one of four separate batteries. |
| A10 | WEB control lifecycle/logging; Linux WLAN evidence; SCH ownership events | Ownership RESERVED is downstream of control loss, not by itself the cause. No evidence that increasing ownership lease or heartbeat timeout repairs WLAN. Keep reconnect policy and network fault investigation separate from Motion changes; collect same incident across layers. |

## 4. Target architecture and control contract

**Single ownership by responsibility, not one monolithic process:**

- **HUD:** current joystick vector, nonlinear input shaping, owner-selected speed ceiling; no physical readiness authority. Release/cancel sends zero promptly; no automatic continuation after loss.
- **WEB:** authenticated transport, session/context and message validation, latest-value delivery. No drive permit or simulated executor state. No per-sample dependency on a command receipt.
- **SCH:** sole authority for operator lease, IDLE program permission, protective and maintenance fences; latest admitted vector and its original deadline. One decision for each new intent and relevant authority transition. Speed limit authorised here, immutable for each intent.
- **Motion:** sole physical execution state/readiness; converts authorised body twist to wheel setpoints (existing kinematics); checks local readiness, limits and expiry; owns normal zero/stop, transport recovery and measurement. CAN driver retains separate local expiry/ordering boundary because it must stop even if upper execution stalls. No additional independent policy decision at every layer.
- **SSM:** independent scoped restrictions with explicit freshness and health. Missing required SSM state is not permission. It consumes SDH diagnostics, not the command stream; it must not reconstruct Motion's own positive readiness as a second mandatory motion permit. Preserve unrelated storage/capture protections.
- **SDH / Logger:** state distribution / event recording respectively. Neither acknowledgement is a prerequisite for each joystick sample. Diagnostics never extend a command lifetime.

### 4.1 Latest value and freshness

Use the existing interfaces and bounded native mailbox/bridge where possible. One pending latest nonzero sample, overwrite obsolete samples; at most one native RPC in flight. STOP/neutral/fence has priority and invalidates queued older samples. No FIFO of movement commands, no retry of old nonzero commands, no change of deadline on forwarding/retry, no replay after process/session/ownership generation change. Differentiate admitted from applied, measured and stopped.

Proposed protocol migration (verify against existing v1 schema before changes): decouple freshness from per-input ACK by reusing the existing authenticated server-clock mechanism as an independently supplied short-lived freshness credit. During a live input context the server supplies bounded, short-lived anchors at the input cadence; each sample references an authenticated anchor issued before that sample and carries increasing input sequence plus gesture/context/generation. Server validates the anchor and sets the original Pi monotonic deadline from its issue time, not receive time. Limit retained anchors to the few still within TTL; reject expired/foreign/replayed/out-of-order inputs. Browser must sample the current input after receipt, never relabel an old buffered vector. Bound pending output; if congestion prevents freshness, stop rather than buffer movement. Neutral/cancel remains session-bound and may invalidate movement without waiting for a fresh anchor or former sample receipt. No new endpoint or trust in unsynchronised browser clock. Avoid duplicating clock traffic outside active input context. This is a proposed wire design, not an existing API; B1 must establish exact fields and verify deadline budget under jitter before authorising implementation.

Native Motion calls can continue returning bounded admission/status responses for diagnostics and control state, without coupling the next browser sample to the previous native response. Reconnect creates a fresh context and a neutral starting state; old gestures, pending samples, replies and anchors cannot enable movement.

### 4.2 Three different outcomes

| Condition | Required result |
|---|---|
| Normal zero/release, valid control | Zero current target promptly, retire old input sequence/gesture so delayed nonzero cannot restart; retain valid ownership and ready control path. New intentional input may resume without a full arm/standstill round-trip just because the previous vector was zero. Do not keep resending an expired nonzero. |
| Input expired, session lost, lease revoked, or protection/maintenance fence | Clear latest target, stop through local mechanism even with no upper messages, invalidate gesture and pending replies; do not restart on heartbeat, restored link or owner lease alone. Re-admit only fresh explicit user input after relevant conditions are satisfied. Show reason; distinguish recoverable input expiry from transport/hardware fault. |
| Genuine transport/actuator failure, uncertain STOP or invalid physical feedback | Stop/inhibit motion, expose precise fault and current evidence, bounded recovery of communication only; require reconciled readiness and explicit renewed intent before enabling. Never turn an admission ACK into physical stop proof or present an unqualified state as ready. |

Standstill remains measured evidence for genuine transitions requiring confirmed immobility, including applicable program/maintenance gates and post-fault reconciliation. It is not a per-vector precondition. Do not falsely assert standstill when encoders disappear. Normal zero holding / disable behaviour must be explicitly defined against currently verified driver capabilities; no indefinite torque/thermal guarantee. Keep normal stop separate from operator emergency/protective stop. Preserve existing shutdown admission and bounded best-effort stop with unconfirmed warning; do not create a Motion veto on OS recovery.

### 4.3 Timing and resource budget

Owner decision: begin with proposed polling/cadence and reduce progressively based on joystick feel and measurements. Separate browser input sampling, native status polling, CAN TX heartbeat/watchdog and physical feedback. Do not reduce all clocks together.

Initial reference: existing 25 Hz joystick (40 ms), 100 ms immutable source expiry, ~10 ms active / ~50 ms idle native status cadence. Keep known CAN/device and low-level watchdog timing initially. Set a single authoritative configuration value for each distinct clock; separate idle/active status cadence where appropriate. Instrument command age, receipt-to-application age, deadline margin, overwrite/drop/expiry counts and release-to-zero; counters/histograms only, not per-tick durable logs. Candidate joystick reductions: 25 -> 20 -> ~16.7 Hz, each after qualification; 10 Hz equals the entire current 100 ms deadline and is not acceptable under that bound. Continue reducing only if measured worst-case jitter plus transport/dispatch delay fits within expiry with margin, and owner confirms responsiveness. Do not extend timeout to make a failing test pass. Stop and protective messages must not wait for next polling period.

Measure five-minute settled idle and active periods under identical conditions: same image, Wi-Fi band, HUD clients, DJI power, camera preview state, no build jobs; report per-service CPU seconds/s, aggregate CPU, per-core distribution, RSS, temperature/throttling, loop/IPC counts and latency percentiles. Add representative preview/capture workload before final acceptance; compare median and p95 to baseline. Target elimination of redundant work and no regression, not an invented percentage saving. No unbounded sleep-loop or new event broker as a substitute for existing bounded waits.

## 5. Migration plan and acceptance gates

One existing repository branch, atomic commits; re-read HEAD and affected files each block. Prefer removal/reuse over wrappers. For each block obtain approval of concrete interfaces/behaviour before code edits, validate compatible generated bindings and installed artifacts; no simultaneous old/new CAN owners. Source/fake tests first, target staging then controlled cutover and short physical check as appropriate. Reuse existing deployment mechanisms and backup/rollback controls; don't accumulate permanent one-off release scripts. Document rollback and bound maintenance time; rollback must never restore stale movement. If a gate fails, isolate its cause rather than proceeding.

| Block | Concrete work / affected areas | Exit evidence |
|---|---|---|
| B0 — Baseline | Verify installed binary/config hashes vs pinned source, CAN setup, running principals, exact motion fault/rejection/ledger reason, stable CPU baseline, current control/WLAN incident history. Inspect tests and existing deployment manifests. Confirm hold/disable baseline without adding sustained high-torque tests. | Reproducible baseline and known gaps; one trace ties UI input, SCH decision, Motion and driver reason, or records missing evidence. No changes to running services in this block. |
| B1 — Contract | Review `contracts/motion/v1/motion_command_v1.proto`, SCH contracts/registry, WSS shape, `manualMotion.ts`, WEB `sessions/motion.py`, SCH ingress. Define latest slot, sequence/anchor lifetime, release precedence, fault/state vocabulary, compatible upgrade and generated-binding scope. | Approved exact contract; tests for delayed/lost receipts, stale/reordered/duplicate samples, expired credit, zero with message pending, wrong owner/session/generation, recovery without replay. |
| B2 — Native execution | Refactor `motion_lane.hpp`, `motion_owner.hpp`, `motion_bridge.*`, Motion IPC/executor/service, adapter and existing driver scheduler only as required. Keep one physical owner; regular zero != fault; local deadline/STOP retained; bounded IPC rebind with new context and no replay. Inspect `feedback.*` for true readiness/standstill use. | Fake-port tests demonstrate repeated neutral/re-engage without 250 ms standstill/2 s retry gate, stop priority under stalled RPC, independent expiry with upper stream gone, no stale restart. Genuine fault/recovery state tested. Preserve all wheel directions, limits and kinematics. |
| B3 — Authority and policy | `core/sch/service.*`, `safety_fence.hpp`, `core/ssm/assessment.*`, related SSM contract and tests: remove reciprocal positive readiness check only once replacement direct Motion evidence and independent scoped safety policy are verified. Preserve lease, emergency/protective transitions, role permissions, IDLE gating, program/storage/capture policy. Speed selection separate from transient lane fault where no movement can result. Verify existing power path; audit separate network stop gate without changing it implicitly. | Owner/Observer and override tests; independent stale/missing required restriction state denies; normal zero does not change owner; genuine transport faults cannot move. Power dialog available with DJI unavailable; target actual shutdown/reboot tested separately. Network maintenance rollback and unrelated programmes unchanged. |
| B4 — WSS / HUD integration | Implement B1 client/WEB/SCH contract together; remove chained per-sample receipts and obsolete transitions, retain admission/error/status visibility. Keep real joystick nonlinearity and simultaneous drive/slide/turn, approved 25/50/75/100% speed profiles and 950 RPM ceiling. Correct signed zero display without changing raw data. | Browser/native simulated delay and loss cases pass; no early-new input stall under normal neutral; first input after link recovery must be intentional; no change to Observer read-only rights or existing reconnect UI. |
| B5 — Diagnostics and efficiency | `core/motion/log_events.hpp`, relevant SCH/WEB event producers and existing logger projection; log one actual stop episode (not every standstill fluctuation), incident transitions with source/reason/identity/time and repeat counters, recoveries as transitions. Keep critical records and historical interpretation; check HUD filters (independent severity toggles, selected levels combined) and durable commit. Reduce redundant policy reads in SCH and unnecessary IPC polling based on profiling; keep safety-fence handling immediate. | One normal stop event per actual episode, no repeated at-rest flood; induced fault visible accurately in HUD and ledger; repeat failures bounded but counted. CPU comparison under identical conditions, no missed deadline regression. |
| B6 — Target qualification | Coordinated release with unchanged unrelated components: source checks, generated IPC tests, separate-principal tests, installed identity/power/CAN boot verification, short owner-operated secured bench test. Test repeated tap/release/re-engage, all directions/slide/rotation, speed selection idle, link loss and recovery at conservative test speed; approved operating cap remains 950 RPM. Then controlled floor test and representative camera capture. | No movement on boot/reconnect; normal repeat gestures responsive; fresh exact limit tracking; STOP and local expiry behave as qualified; battery hot-swap recovers telemetry without motion; shutdown/reboot works with DJI absent. Short physical tests with owner only. No high-speed retest unless required by a specific defect. |
| B7 — Closeout | Reduce polling incrementally only after B6 baseline. Confirm Wi-Fi/WSS stability and resource headroom separately. Update canonical docs, existing development status and tests; remove retired functions/templates after dependency review. | All acceptance records present; remaining unknowns explicit; owner confirms closeout; remove this working file. Motor-temperature protocol remains a later task. |

B2/B3/B4 form one coordinated runtime contract migration: do not cut over an intermediate incompatible version. Implement and test in source-sized increments, stage the coherent set once. B5 can be prepared from existing diagnostics without changing logger database schema. B6 is the first acceptance of the combined live behaviour, not merely a build.

### 5.1 Regression and test inventory

Reuse `core/motion/tests/`, `tests/sch_motion_bridge_tests.cpp`, `sch_motion_lane_tests.cpp`, `sch_motion_owner_tests.cpp`, `sch_ownership_tests.cpp`, `ssm_tests.cpp`, `accept_motion_capabilities.py`, `accept_sch_ownership.py`, `accept_ssm_integration.py`, `accept_ssm_observation.py`, `accept_network_profile.py`, logger native/IPC and deployment tests, `web/tests/test_motion_ingress.py`, `test_control_channel.mjs`, `test_control_connection.py`, state/data/ownership acceptance. Check names and actual coverage at implementation HEAD; change obsolete expectations intentionally rather than making tests silently pass. New cases belong in existing suites where possible.

Proposed measurable gate: 30 consecutive normal neutral/re-engage cycles without timeout/fault or permission loss; no nonzero replay in delayed/reordered/lost transport tests; max command 950 RPM, finite values and signed direction checked; none of 30 repeated neutral/cancel trials can be overtaken by an older command. Measure p50/p95/p99 and maximum end-to-end software response; no intentional delay awaiting standstill for normal neutral-to-new-input; under healthy bench transport target p95 admission-to-native dispatch <= one input period (40 ms initial), no expiry under nominal test, original deadline respected in every admitted command. Physical stopping is a separate measurement, not inferred from dispatch. For loss/recovery, verify expiry actually reaches zero/stop mechanism and no motion on reconnection without new input; if stop evidence unavailable report unknown, not PASS. Final timing/CPU requirements must be approved against measured target baseline; do not treat proposed numbers as established performance.

## 6. Migration risks and decisions

| Risk | Mitigation |
|---|---|
| Simplification accidentally removes real authority or watchdog | Explicit invariant tests for wrong principal, stale generation, emergency, lost control and local expiry; only remove duplicate positive readiness. No general safety bypass. |
| Race between old nonzero and STOP | Single latest slot, sequence/fence precedence, re-check on final dispatch, no replay across retire/rebind. |
| Different source and installed versions | Baseline hashes, generated bindings and coordinated cutover; verify remote HEAD; restore known compatible artifacts, no history rewrite. |
| SSM change silently affects camera/storage or future MAN/AUTO | Scope only propulsion positive readiness; validate all unrelated authority/evidence and program transitions. |
| Lower polling rate makes control sluggish or causes deadline starvation | One clock change at a time; stop precedence, latency/jitter and owner response acceptance; revert frequency if gate fails. |
| Logs hide failure or add load | Transition-only semantic events, coalesced repeat counts, bounded diagnostic measurements; critical receipts retained and HUD compared to ledger. |
| Recovery masks hardware fault or permits stale motion | Telemetry recovery separate from execution eligibility, fresh session/input required, actual evidence for reconciliation. |
| WLAN and Motion bugs confused | Timestamped cross-layer correlation, separate experiments; no change to heartbeat/lease merely to hide dropouts. |
| Deployment leaves no remote recovery | Retain power path, maintenance bounds and rollback; verify with DJI disconnected and normal/failed link; no new Motion veto. |

## 7. Tracking / open items

- [x] Audit pinned source, reported bench data and major control/diagnostic dependencies; record correction proposal.
- [x] B0: installed identity and stationary fault-state CPU baseline captured and reviewed; initiating historical gesture trace remains unavailable (see §9). Owner accepted.
- [x] B1: exact wire contract, states/timing and speed-profile amendment approved.
- [x] B2: execution lifecycle and native IPC source correction (B2a/B2b local native tests PASS; generated IPC and integrated target acceptance pending B6).
- [x] B3: policy/ownership and power non-regression source; generated/target qualification pending.
- [ ] B4: latest value joystick integration and display correction — source implemented, generated-wire and target qualification pending.
- [ ] B5: logger and measured resource work.
- [ ] B6: target qualification.
- [ ] B7: polling optimisation, documentation and closeout.

Not resolved by this audit: exact cause of every historical WSS loss; sustained CPU cost under inspection load; physical loaded maximum speed, stop distance and holding temperature; actual shutdown/reboot behaviour on current installed release; complete target interaction trace during the failed subsequent gesture; physical actuation qualification. No claimed fixes, runtime PASS or measured savings from this documentation-only change.

## 8. B0 — Baseline evidence and target capture (2026-12-30)

**Status: target capture received and reviewed; see §9 for results and limitations.** There is no live Pi shell in the audit workspace. No build, deployment, mode change, restart or CAN traffic injection has been performed. The collector below is an inspection procedure, not a new project subsystem.

### 8.1 Findings from existing target evidence

| Check | Evidence / decision |
|---|---|
| Source identity | Audit document was added in documentation-only commit `e3f9260768fc8a2c81ad0f41523d1513aa425006`. Runtime source remains at audited baseline `316e1012a2d82d611af7bf47ae1bd754b46ad7cf`. The latter is incident cutover tooling HEAD, not necessarily every installed binary's build HEAD. |
| Release baseline | The owner supplied LOGGER_INCIDENTS_RELEASE_READY, CONTROL mode, motion_event=true and actuation_qualified=false. The actual build artifact identity must be checked against the applied incident and stabilization manifests, not against a freshly rebuilt binary. The incident release overlays a subset of stabilization artifacts; retained binaries and Web files need independent verification. |
| Initiating observable driver fault | 00:55:27 local: Handler COMMAND_DEADLINE_EXPIRED; Motion fault=4 ADMISSION, tx_expired=1, tx_failures=0, rx_errors=0, rx_overflows=0. At 00:55:29 telemetry recovered but actuation fault remained latched. This is a concrete command expiry and resulting state transition, not evidence of motor failure. The captured records lack correlated per-input command/dispatch timestamps, so the specific expired command and reason it was not renewed are still unknown. No forced reproduction tonight. |
| Log delivery | Motion producer critical lane accepted=1 and committed=1 at 00:55:45, with zero dropped/refused/uncertain in the supplied report. This demonstrates critical delivery, not the exact receipt identity or the correctness of HUD filtering. The normal lane advanced from 116 at 00:55:15 to 338 at 00:58:15 (222 records/180 s = 1.23/s in that interval); recent ledger pages were dominated by repeated MOTION_STOP_OBSERVED. Verify instance-level transitions rather than assuming every one of these records was a physical stop. |
| Link fault | 00:59:40.879235 WEB ended with peer code 4101, heartbeat RX age 1502 ms / ACK age 1498 ms, native elapsed 2 ms and send elapsed 0 ms (reported integer milliseconds). 01:03:04–07 repeated WPA group rekeying; 01:03:08.455 disconnect reason 2; associated to 2.4 GHz at 01:03:08.698 and returned to 5 GHz at 01:03:53.442. WLAN disconnection follows WEB link-end by about 207.6 s. Neither a slow native heartbeat call nor WLAN association loss at the instant of the initial WSS close is established. Repeated rekey/steering is a separate observed failure mode; verify post-configuration stability, no new network changes now. |
| CPU snapshot | Earlier 2-second top windows: 15.0%, 13.5%, 14.9%, 13.6% aggregate busy (mean 14.25%); SCH thread about 18% of one core (~4.5% total quad-core capacity). WEB, SDH and SPI IRQ are also visible. These windows were near startup and not a matched, settled baseline. Measure per-service cgroup CPU usage and aggregate/per-core CPU over five minutes, not lifetime process averages as if they were instantaneous measurements. |
| Known-good limits | Keep accepted encoder mapping and 15/950 RPM settings. No need to repeat previous wheel tests, maximum-speed sweep or experiment with motor temperatures for B0. |

### 8.2 Target procedure and evidence to retain

Run on the actual Pi from the operator account, with the robot secured, joystick untouched, IDLE, normal HUD connected and normal DJI power state. Report whether preview was active, connected client count, DJI on/off and whether CPU load was affected by build/VS Code activity. Leave the conditions unchanged for five minutes. No active-drive baseline is required tonight: the current unresolved drive fault makes it unsuitable as a qualified movement comparison. Revisit active timing and camera-load baseline during B6. The collector only reads applied manifests, hashes and installed file trees, systemd/process/cgroup state, SDH via its installed read client, the existing logger read endpoint, CAN/WLAN counters and bounded journal records. It creates a private report in the operator home directory; no installed files or services are changed. A capture-end marker is not a PASS: review mismatches, status errors, changed PIDs, sampling gaps and environment first. Only the script syntax has been checked in the workspace; it has not been run on Pi hardware.

CPU service figures are percentages of a single core, host CPU percentages are per-core or total as labelled. Cgroup memory includes more than RSS; process RSS is reported separately. Ten 30-second averages provide an idle reference, not fine-grained joystick timing or a reliable instantaneous p99. Nearest-rank p95 with ten windows is the maximum window. A service restart invalidates its before/after comparison. Retain the report on Pi and paste the summary/mismatches for review before B1. Future comparisons must use matching HUD/preview/DJI conditions; avoid setting numeric improvement targets without a valid baseline.

<!-- B0-COLLECTOR-BEGIN -->
```bash
#!/bin/bash
set -uo pipefail
umask 077
cd "$HOME/YouRick_A" || exit 1
[ "$(uname -m)" = aarch64 ] || { echo "Expected Raspberry Pi aarch64"; exit 1; }
sudo -v || exit 1
REPORT="$HOME/yorik-b0-$(date +%Y%m%d-%H%M%S).log"
exec > >(tee "$REPORT") 2>&1
echo "=== B0 BASELINE: $REPORT ==="
date --iso-8601=seconds
git rev-parse HEAD
git status --short --untracked-files=no
uptime
echo "=== CAN / WLAN INITIAL ==="
ip -details -statistics link show can0
iw dev wlan0 link
sudo iw dev wlan0 get power_save
ip -s link show wlan0
echo "=== MEMORY / TEMPERATURE INITIAL ==="
free -h
vcgencmd measure_temp
vcgencmd get_throttled
echo "=== RELEASE / STATUS / CPU (300 s idle; no commands to Motion) ==="
sudo /usr/bin/python3 -I -B - <<'PY'
import hashlib, json, os, stat, statistics, subprocess, sys, time
from pathlib import Path
from datetime import datetime

def emit(name, obj):
    print(name, json.dumps(obj, sort_keys=True), flush=True)

def sha(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

base = Path("/var/lib/yorik-motion-stabilization-release")
inc = Path("/var/lib/yorik-logger-incidents-release")
core = Path("/usr/local/libexec/yorik-core")
sch = Path("/usr/local/libexec/yorik-sch")
units = ("yorik-motion", "yorik-sch", "yorik-sdh", "yorik-ssm",
         "yorik-robot-logic", "yorik-system-monitor", "yorik-web",
         "yorik-vision", "yorik-storage", "yorik-logger", "yorik-can0")
units = [u + ".service" for u in units]

def manifest(folder):
    for p in (folder, folder / "manifest.json"):
        st = p.lstat()
        if st.st_uid != 0 or st.st_gid != 0 or st.st_mode & 0o022 or stat.S_ISLNK(st.st_mode):
            raise RuntimeError("untrusted manifest: " + str(p))
    raw = json.loads((folder / "manifest.json").read_text())
    token = hashlib.sha256(json.dumps({k:v for k,v in raw.items() if k not in ("phase","approval")},
        sort_keys=True, separators=(",",":")).encode()).hexdigest()
    if token != raw["approval"]:
        raise RuntimeError("manifest approval digest differs: " + str(folder))
    return raw

def tree(folder):
    result = {}
    for p in [folder, *sorted(folder.rglob("*"))]:
        st = p.lstat()
        if st.st_uid != 0 or st.st_gid != 0 or st.st_mode & 0o022:
            raise RuntimeError("untrusted installed or archived entry: " + str(p))
        if stat.S_ISDIR(st.st_mode):
            result[str(p.relative_to(folder))] = "directory"
        elif stat.S_ISREG(st.st_mode):
            result[str(p.relative_to(folder))] = sha(p)
        else:
            raise RuntimeError("unexpected tree entry: " + str(p))
    return result

try:
    before = manifest(base)
    latest = manifest(inc)
    baseline = before["baseline"]
    parent_matches = sha(base / "manifest.json") == latest["baseline"]["parent"]
    expected = {**baseline["unit_files"], **baseline["preserved"],
                **baseline["candidate"]["files"], **latest["baseline"]["common_bindings"],
                **{p: row["new"] for p, row in latest["files"].items()}}
    mismatches = []
    for name, digest in sorted(expected.items()):
        p = Path(name)
        try:
            st = p.lstat()
            actual = sha(p) if stat.S_ISREG(st.st_mode) else "not_regular"
            if st.st_uid != 0 or st.st_gid != 0 or st.st_mode & 0o022:
                actual = "untrusted:" + actual
        except FileNotFoundError:
            actual = None
        if actual != digest:
            mismatches.append(name)
    web_mismatches = {}
    for name, relative in (("app", "backend/app"), ("dist", "frontend/dist")):
        live = sch / "web" / relative
        wanted = tree(base / "candidate/web" / name)
        for path, row in latest["files"].items():
            p = Path(path)
            if live in p.parents:
                key = str(p.relative_to(live))
                if row["new"] is None:
                    wanted.pop(key, None)
                else:
                    wanted[key] = row["new"]
        observed = tree(live)
        web_mismatches[name] = sorted(k for k in wanted.keys() | observed.keys()
                                      if wanted.get(k) != observed.get(k))
    emit("RELEASE", {"stabilization_head": before["head"], "stabilization_phase": before["phase"],
         "incident_head": latest["head"], "incident_phase": latest["phase"],
         "parent_manifest_matches": parent_matches, "checked_files": len(expected),
         "file_mismatches": mismatches, "web_tree_mismatches": web_mismatches,
         "maintenance_markers": [str(p) for p in Path("/etc/systemd/system").glob(".yorik-*-maintenance")],
         "boot_permit_present": Path("/run/.yorik-registry11-release-permit").exists()})
except Exception as error:
    emit("RELEASE_CHECK_ERROR", str(error))

groups = {}
for unit in units:
    raw = subprocess.check_output(["systemctl", "show", unit,
          "-p", "User", "-p", "ActiveState", "-p", "SubState", "-p", "MainPID",
          "-p", "ControlGroup", "-p", "NRestarts", "-p", "FragmentPath", "-p", "DropInPaths"], text=True)
    props = dict(line.split("=", 1) for line in raw.splitlines() if "=" in line)
    pid = int(props.get("MainPID", "0"))
    if pid:
        try:
            proc = Path("/proc") / str(pid)
            fields = dict(line.split(":", 1) for line in (proc/"status").read_text().splitlines() if ":" in line)
            props["uid_gid"] = [fields["Uid"].strip(), fields["Gid"].strip()]
            props["groups"] = fields["Groups"].strip()
            props["exe"] = os.readlink(proc/"exe")
            native = {"yorik-motion.service": core/"bin/yorik_motion",
                      "yorik-sch.service": sch/"bin/yorik_sch",
                      "yorik-sdh.service": core/"bin/yorik_sdh"}
            if unit in native:
                props["running_exe_sha256"] = sha(proc/"exe")
                props["installed_exe_matches"] = props["running_exe_sha256"] == sha(native[unit])
        except OSError as error:
            props["process_check_error"] = str(error)
    emit("UNIT", {"unit": unit, **props})
    if props.get("ControlGroup"):
        groups[unit] = Path("/sys/fs/cgroup") / props["ControlGroup"].lstrip("/")

def motion_snapshot():
    try:
        # Use the installed read-only SDH client; no lifecycle actions or commands.
        sys.path[:0] = [str(core), str(core/"generated")]
        import core_runtime as runtime
        from google.protobuf.json_format import MessageToDict
        with runtime.Runtime(runtime.Identities.load()).snapshot_client() as client:
            records = client.sync().records
        wanted = ["motion.propulsion.status", "motion.odometry.encoder_pose",
                  "power.battery.dji.soc", "robot.program.status", "system.safety.status"]
        emit("SDH_STATUS", {r.id: MessageToDict(r, preserving_proto_field_name=True)
                           for r in records if r.id in wanted})
    except Exception as error:
        emit("SDH_STATUS_ERROR", str(error))

def snap():
    host = {}
    for line in Path("/proc/stat").read_text().splitlines():
        bits = line.split()
        if bits and (bits[0] == "cpu" or bits[0].startswith("cpu") and bits[0][3:].isdigit()):
            # Linux guest fields are already included in user/nice.
            v = list(map(int, bits[1:9]))
            host[bits[0]] = (sum(v), v[3] + v[4])
    usage, mem = {}, {}
    for unit, c in groups.items():
        try:
            d = dict(line.split() for line in (c/"cpu.stat").read_text().splitlines())
            usage[unit] = int(d["usage_usec"])
            mem[unit] = int((c/"memory.current").read_text()) / 1048576
        except (OSError, KeyError, ValueError):
            continue
    return time.monotonic(), host, usage, mem

motion_snapshot()
emit("IDLE_SAMPLE_START", datetime.now().astimezone().isoformat())
samples = {}
prev = snap()
for i in range(10):
    time.sleep(30)
    current = snap()
    dt = current[0] - prev[0]
    row = {}
    for name, a in current[1].items():
        if name in prev[1]:
            total, idle = a[0]-prev[1][name][0], a[1]-prev[1][name][1]
            if total > 0:
                row[name] = 100 * (total-idle) / total
    for name, value in current[2].items():
        if name in prev[2] and value >= prev[2][name]:
            row[name] = (value-prev[2][name]) / (dt*10000) # percent of one core
    for name, val in row.items():
        samples.setdefault(name, []).append(val)
    emit("CPU_WINDOW", {"n": i+1, "seconds": round(dt, 2),
                       "percent": {k: round(v, 2) for k,v in row.items()}})
    prev = current
emit("CPU_SUMMARY", {k: {"median_pct": round(statistics.median(v), 2),
                         "p95_nearest_rank_pct": round(sorted(v)[max(0, (95*len(v)+99)//100-1)], 2),
                         "max_pct": round(max(v), 2), "windows": len(v)}
                     for k,v in samples.items()})
emit("CGROUP_MEMORY_MIB", {k: round(v, 1) for k,v in prev[3].items()})
motion_snapshot()
emit("UNIT_FINAL", {u: subprocess.check_output(
    ["systemctl", "show", u, "-p", "MainPID", "-p", "ActiveState", "-p", "NRestarts"], text=True).splitlines()
    for u in units})
PY
profile_status=$?
echo "=== CPU PROFILE EXIT: $profile_status ==="
echo "=== TOP PROCESS RSS (KiB) ==="
ps -eo pid,user,comm,rss,nlwp --sort=-rss | head -21
echo "=== CAN / WLAN FINAL ==="
ip -details -statistics link show can0
iw dev wlan0 link
sudo iw dev wlan0 get power_save
ip -s link show wlan0
echo "=== MEMORY / TEMPERATURE FINAL ==="
free -h
vcgencmd measure_temp
vcgencmd get_throttled
echo "=== LOGGER CURRENT RECEIPTS ==="
sudo /usr/bin/python3 -I -B /usr/local/libexec/yorik-logger/read_ledger.py
echo "=== RECENT INCIDENTS (bounded; current boot) ==="
sudo journalctl -b --since "2 hours ago" --no-pager -o short-iso-precise -n 120 \
  -u yorik-motion -u yorik-sch -u yorik-web -u yorik-logger -u wpa_supplicant -u NetworkManager -u avahi-daemon \
  -g 'MOTION_CONTROL_FAULT|COMMAND_DEADLINE_EXPIRED|MOTION_TELEMETRY_RECOVERED|MOTION_STOP_UNCONFIRMED|CONTROL_LINK_END|CTRL-EVENT-DISCONNECTED|CTRL-EVENT-CONNECTED|Group rekeying|POWER_MOTION_UNCONFIRMED|TX fault|Failed to send frame'
date --iso-8601=seconds
echo "B0_CAPTURE_END profile_exit=$profile_status; report=$REPORT; review required"
```
<!-- B0-COLLECTOR-END -->

**B0 closeout:** report reviewed in §9. Owner accepted B0 and approved the contract in §10 before B2 source implementation.


## 9. B0 — Target results (2026-12-30)

Evidence: owner-provided output of `/home/yorick/yorik-b0-20261230-020146.log`, `B0_CAPTURE_END profile_exit=0`. Target capture was stationary, program IDLE, Motion already fault-latched; it is not a healthy-control latency benchmark. No actuator command, deployment or service restart was performed by the collector.

| Check | Observed result |
|---|---|
| Installed identity | Stabilization `440f0aa23d5de427d088a3915a74a0c38e7d0f1d`, incidents `61399c785be1a30e35ccb8a30ecba5f7e3f84df8`: both APPLIED, parent manifest matches; all 51 checked files and both WEB trees match; running native SCH/SDH/Motion images match installed files. No maintenance marker or boot permit. |
| CPU acquisition | 10 x 30 s windows, services active with no restart. Aggregate median 16.79%, maximum 17.95%. Host peak here is a 30 s average, not instantaneous peak. |
| Service CPU median / max (% of one core) | SCH 23.69/23.94; WEB 11.47/11.80; SDH 8.08/8.16; Vision 6.43/6.83; Motion 3.17/3.21; Logic 2.90/2.92; SSM 2.85/2.93; Logger 0.67/0.70; Storage 0.50/0.52; Monitor 0.22/0.25. SCH is the first profiling priority, not a proven bottleneck. |
| Thermal / memory | 58.7 C, throttled=0x0, 1.1 GiB used, swap unused. `CGROUP_MEMORY_MIB {}`: no per-service cgroup memory measurements, only process RSS snapshot. No memory regression claim. |
| CAN | ERROR-ACTIVE, error counters zero, 1 Mbit/s, qlen 128, restart-ms 1000. Around 1,803 RX and 397 TX frames/s over 300 s; no new CAN drop/error count during capture. Historical RX drop count remains 2071. |
| Motion / SDH | VALID diagnostic status: phase FAULT, fault FEEDBACK, feedback_ready/encoder_valid/esc_fresh/battery_fresh/stop_observed true at both snapshots. Odometry UNAVAILABLE, despite fresh telemetry. TX expiration/failure and RX error/overflow counters zero. |
| SSM / programme | SSM observations current (15/15), health UNKNOWN / HARDWARE_UNQUALIFIED, physical_execution_allowed false; programme MAN selection, IDLE stage. This is not actuation qualification or safety permission. |
| Fault provenance | 01:41:24.574038 journal `MOTION_CONTROL_FAULT fault=2` (native Feedback enum, not wire ordinal). Durable ledger record 3230: MOTION, CRITICAL, FAILED, FEEDBACK. Following phase and feedback-ready/stop transitions show that recovery of data does not clear the fault. The older DEADLINE_EXPIRED/ADMISSION incident is separate. Neither historical initiating gesture has a complete correlated UI-to-driver trace. |
| Logger | Real Motion critical receipt is present; normal=3226, critical=18 at snapshot; no capacity/conflict/uncertain rejection in reported receipt summary. This proves persistence, not HUD projection, and a single end count does not establish incident rate. |
| WLAN / WEB | 5 GHz, signal about -64 to -66 dBm; power save on again; RX dropped +302. Historical WEB peer close 1005 at 01:52:44.125935; subsequent group rekey 01:53:54.559554. No new disconnect captured in the five-minute CPU window and no definite causal link to GTK, power saving or Motion. |

**Disposition:** baseline capture/release inventory gate satisfied and accepted by owner. Preserve this stationary FAULT reference. Before comparing savings, repeat a matching CPU acquisition after the correction with DJI, HUD clients, preview, development tools and operating phase recorded; also obtain healthy stationary and representative capture measurements. The original report does not establish those matched workload details. Complete the missing gesture/dispatch timing evidence in B2/B4 acceptance rather than repeat unloaded speed and encoder qualification. Investigate Wi-Fi persistence separately; no network configuration change in B0.

## 10. B1 — Approved exact latest-value contract

Reviewed existing `manualMotion.ts`, `sessions/motion.py`, `sessions/control.py`, `sessions/native_ownership.py`, `libraries/sch/client.py`, `motion_ingress.hpp` and both existing command schemas. The current WEB receive loop awaits native input and receipt; the browser waits for the next one-shot anchor through the previous ACK. Retain the same authenticated WSS and native endpoints, not an additional service or authority.

### 10.1 Browser / WEB

| Existing WSS kind | Proposed payload and behaviour |
|---|---|
| `control.motion.clock.request` | `generation, lease_id, request_id` (fresh canonical UUID per deliberate gesture). Open only for a current bound, authorised control context; duplicate request does not renew or replace a gesture. |
| `control.motion.clock` | `request_id, code, anchor`. CLOCK immediately on open, then every 40 ms while context live; each token is independent, single-use, opaque, scoped to this request, stream pair, credential, generation and lease. Denial carries null anchor. |
| `control.motion.input` AXES | `kind="AXES", generation, lease_id, request_id, anchor, sequence, drive, slide, turn`. Sequence strictly increasing positive integer < 2^53. All axes finite [-1,1]. First nonzero sample is also gesture admission; remove empty BEGIN round trip. Sample current held vector only after clock receipt; do not restamp buffered events. |
| `control.motion.input` RELEASE | `kind="RELEASE", generation, lease_id, request_id, sequence`; same authenticated current context, no motion anchor. Explicit release/cancel/neutral retires request and pending input immediately. Repeated/stale release is harmless and cannot cancel a different new gesture. No wait for previous receipt or motion rate budget. |
| `control.motion.receipt` | `request_id, sequence, code`, for initial admission, release and terminal rejection/expiry. No next_anchor, no receipt required to transmit next sample. ADMITTED means admission only. Retain speed select/receipt endpoints; update profile semantics per §10.3. |

Initial cadence 25 Hz, TTL 100 ms from **server anchor issue**, not arrival. At most three unexpired credits per active request; prune/consume on use, reject stale/foreign/replayed/out-of-order samples. Stop issuing if initial sample or subsequent accepted command expires, context retires or session loses authority. Credit issuance itself never renews movement. Idle has zero motion clock traffic. Use existing event loop / receive-wake path with bounded serialized output and at most one native request in flight; one replaceable nonzero slot, one dominating release/fence flag. Do not accumulate tasks or FIFO. Limit native motion admission rate, preserve existing control/heartbeat budget, allow authorised release independently; a congested WSS cannot guarantee immediate delivery, so original native lease/deadline fallback remains. Browser discards old receipts and requires fresh intentional engagement after expiry/reconnect, not after every ordinary release.

### 10.2 SCH / Motion native interface

Proposed additive private wire changes (coordinated cutover; no mixed peers):
- SCH `MotionInput`: retain fields 1–6, retire the empty BEGIN tag 7 without reusing it; AXES tag 8 also opens a newer gesture atomically with the first nonzero vector. Existing server-issued gesture identifier denotes the open context (monotonic ns), not an independently issued credit timestamp. Enforce original issue/expiry on all nonzero input. Add `MotionRelease { uint64 sequence = 1; }` and `release = 9` in its oneof. Release uses Pi receipt time for its bounded non-motion RPC; cannot extend movement. Keep verified role/session/source/generation/lease/profile checks in SCH.
- Motion `Request`: add `Neutral { uint64 control_sequence = 1; uint64 gesture_sequence = 2; uint64 dispatch_sequence = 3; }` as oneof tag 6; existing Setpoint fields unchanged. Neutral retires only that gesture, commands zero with priority, and preserves a healthy control path. Newer gesture and sequence can enter a healthy ready path without requiring a second standstill or hardware enable solely because of normal release. Retain Arm for actual enable/reconciliation where required; existing Stop remains global stop/disarm/fence; do not overload it with ordinary zero. Wire headers still bound RPC lifetime. Reject older dispatch after the native fence is observed; an already in-flight request may precede the fence, never replay after it. Local deadline/driver stop remains independent if a neutral RPC cannot reach Motion.
- Keep existing Phase/Fault wire values; distinguish normal input expiry from genuine admission/feedback/transport failure in lifecycle and diagnostic reasons. Telemetry recovery does not itself arm or replay motion. Retain physical stop observation separate from admission. No forced permanent fault just for normal neutral or ordinary input expiry.
- Initially retain existing native status/driver timings, 15/950 RPM limits, geometry, direction and nonlinear joystick shape; apply approved percentage profile amendment in B4. Optimise SCH redundant work in B5 after measuring.

Affected areas: existing peer/WEB adapter and client, SCH command schema/ingress/owner/lane/bridge, Motion private schema/executor/service and required driver transition handling, generated bindings, existing tests and coordinated release. No changes to camera/storage/programme modes, unrelated SSM rules, role policy, CAN0 configuration or WLAN in this block.

Acceptance: test delayed/lost receipts, token expiry, reorder/duplicate, release during in-flight admission, old release vs new gesture, owner/generation/stream loss, congestion and stale native reply, no nonzero replay, no idle credit stream, no new movement on recovery. Use existing fake-port/IPC/WSS suites and explicit deadline margin metrics; target bench qualification in B6. Verify 30 release/re-engage cycles and preservation of stop/fault/authority invariants. Budget and responsiveness must be measured, not inferred from nominal 40 ms period. Owner has approved B1; B2–B4 form a coordinated runtime migration.


### 10.3 Owner-approved speed profile amendment

Replace the existing HUD speed choices with 25%, 50%, 75% and 100%; default to 25% after robot software restart. SCH owns the selected percentage and derives the authoritative wheel RPM cap on the robot. Keep the joystick's nonlinear input curve identical across profiles. At every profile the minimum sustainable nonzero wheel command remains 15 RPM; neutral is zero, not 15 RPM. Preserve mecanum vector proportions and common saturation for combined drive/slide/turn, and enforce existing independent axes constraints. No artificial nonzero command for input inside the deadband. Nominal caps are 237.5, 475, 712.5 and 950 RPM; integral commands must not exceed the cap (237, 475, 712, 950 RPM respectively). This rounding policy is an implementation choice; exact low-speed vector handling and cap enforcement will be verified in B4. The HUD selects a profile, not authoritative RPM. No profile implementation or target qualification in B2a.

## 11. B2a — Motion execution and driver source increment (2026-12-30)

- Ordinary release now has scoped Neutral at Motion IPC, executor, service, adapter and vendor sender. Priority zero clears queued older drive; renewed movement cannot overtake the zero barrier. Healthy hardware enable is retained, no standstill wait between deliberate gestures. Global STOP/Disable remains separate and takes precedence. Legacy zero Setpoint retains protective STOP until the coordinated peers are migrated.
- Native executor retires the released gesture, fences stale axes/releases, and permits a fresh gesture on a healthy enabled Idle path. Pending Enable is cancelled by protective STOP if release arrives before dispatch. Independent sender deadlines remain unchanged; ordinary source expiry requests protective STOP rather than a permanent fault. A clearly isolated sender expiry can recover readiness following fresh STOP evidence, without replay or automatic enable. Genuine faults remain visible; only a new trusted Arm on a fresh stopped transport may reconcile them. Existing upstream authority must be adapted in B3 before this path is usable live.
- Source tests cover 30 successive neutral/re-engage cycles (one hardware Enable), stale input and release, pending enable cancellation, disconnect/expiry, recovery without replay, vendor zero ordering and stop priority. See test sources for exact assertions. Five native desktop executables passed (`motion_tests`, `service_tests`, `stream_decoder_tests`, `transport_tests`, `tx_scheduler_tests`); `bench_smoke` compiled but not executed. The telemetry suite did not compile in the isolated snapshot (missing SDH/generated headers); it and Logger/wire/bridge suites are unverified here. Generated protobuf IPC, ARM64 build, coordinated installed exchange, physical response and resource measurements remain pending. B2b must migrate SCH lane/owner/bridge; B3 and B4 follow. Do not deploy this increment alone.


## 12. B2b — SCH native latest-value lane and bridge (2026-12-30)

- Existing authorised AXES admission now opens a new gesture atomically on its first nonzero vector. Scoped RELEASE (SCH oneof tag 9) retires only that gesture, including release received before its first AXES; old, reordered and foreign-context input cannot resurrect a retired gesture. Retain the original monotonic deadline for movement; release does not renew credit.
- Existing lane and single bridge worker retain one latest vector and one priority Neutral barrier. Release clears pending input; an in-flight call may finish but its gesture cannot replay or overtake zero with renewed motion. A fresh enabled Idle path accepts a newer gesture without a new native Arm RPC solely because the preceding one ended normally. Global STOP remains dominant; loss of authority or valid policy/evidence still stops even in enabled Neutral. No additional service, thread or accumulating queue.
- A normal expired input triggers protective STOP without being made a permanent bridge fault. Physical stop remains distinct from admission and must be fresh relative to the stop fence and last dispatched movement. Ambiguous IPC failure fences input, discards pending gesture and rebinds the existing port with 500 ms bounded retry spacing; on the same pinned Motion identity, send STOP only, never replay old actuation. Genuine native fault remains distinct and latched; B3 must complete explicit trusted reconciliation and policy integration. A different boot identity requires the existing paired lifecycle, not automatic retargeting. Existing 20 ms RPC budget retained; unresolved STOP observation uses 50 ms status cadence after two seconds instead of 10 ms.
- Transitional BEGIN tag 7 and legacy all-zero AXES protective STOP stay available solely for the existing WEB caller until the synchronous B4 migration. B4 retires the obsolete call and tag; no mixed installed peers. Percentage speed selection remains B4 scope. Power and programme/network fences and independent SSM restrictions have not been redesigned in B2b.
- Local strict C++17 lane, owner and bridge tests PASS, including 30 AXES/RELEASE gestures with one Arm, no intervening protective STOP, authority loss while neutral, stale release, release-before-AXES, in-flight coalescence, natural expiry, lost admitted receipt without replay, bounded rebind and genuine fault distinction. Bridge and owner exercised repeatedly. An isolated in-process check linking actual B2a MotionExecutor/Service and B2b SCH owner/bridge to a fake motor port also passed 30 neutral/re-engage cycles, one Enable and loss STOP. Existing generated wire integration fixture extended; not executed here. No generated protobuf qualification, complete native production build, ARM64 target test, CAN or physical validation; no measured CPU or latency improvement. Do not deploy B2 separately. 


## 13. B3 — Separate native fault recovery from supervisory observations (2026-12-30)

- Source review confirmed a circular gate: SSM required a positive Motion readiness/fault predicate to grant its scoped observation deadline, while SCH required that deadline and healthy Motion before it could request the explicit native Arm which reconciles a genuine fault. The B0 FAULT with recovered data is consistent with that blocking condition; it does not prove the initiating cause of the historical incident.
- SSM now supplies a bounded deadline for authentic, current LIVE REPORTED Motion status from the registered producer, with generation, source age and snapshot validity checks. It no longer duplicates the native phase/fault/readiness predicate. This is observation evidence, not actuation authority; missing, stale or foreign evidence still denies, the independent restricted-state fence and 3 s observation cap remain, and the global hardware-unqualified safety result is unchanged.
- MotionService owns recovery eligibility: Latched control, FAULT, recovered monitoring transport, running/ready, fresh observed STOP and no requested/sent enable. The private Motion Status adds field 14, fault_rearm_ready, gated by valid physical stop timestamps; telemetry-only never advertises it. SCH verifies the same pinned instance and fresh STOP relative to prior dispatch/local fence, retires the lane STOP requirement without claiming healthy/maintenance-ready status, and allows only a new authorised, unexpired gesture to request Arm. No nonzero dispatch until successful native Arm, no automatic enable after telemetry recovery, no replay of denied/retired gestures. A denied STOP takes the existing bounded rebind/STOP-only path. Ownership, actual protection, lease, program and configuration fences remain independent.
- Power source review: the existing power admission path already excludes Motion readiness. It fences new movement, gives protective STOP up to 2 s once other prerequisites are satisfied, records POWER_MOTION_UNCONFIRMED if physical proof is absent, and proceeds with the authorised OS power request. Preserve the existing storage, IDLE, pending operations and role checks. The core regression test explicitly admits power with program_motion_settled=false; no actual OS power execution tested. Speed configuration already requires no active gesture, not a healthy/settled motor; test during unresolved STOP and genuine fault.
- Programme Start/Resume and network maintenance still require their existing real disabled-stop evidence; normal Neutral deliberately retains enable. A transition immediately after Neutral may therefore be denied until an explicit protective STOP has completed. Do not equate neutral with physical maintenance readiness or silently loosen this gate. Verify the transition preparation when qualifying those workflows; not part of this source change.
- Strict local C++17 SSM observation, SCH core (18 groups, including bounded power wait), ownership (10 groups), lane, bridge, owner and Motion service/executor tests PASS. In-process actual SCH owner/bridge with MotionExecutor/Service and fake motor port passed 30 neutral/re-engage cycles, genuine feedback fault, new explicit authorised Enable, rejection without scoped observation, and ownership-loss STOP. Recovery with stale proof, old gesture and Observer is denied. Generated private protobuf/bridge fixture extended but not executed here, full production/ARM64 build, live CAN, physical behaviour and actual shutdown/reboot remain unqualified. No CPU/latency reduction asserted. B4 must complete WEB/HUD and percentage profile migration before the coordinated runtime release.


## 14. B4a — Authoritative speed profiles and display regression (2026-12-30)

- SCH owns the boot-local 25/50/75/100% selection (default 25%), revisioned on actual change. UI presents only native readback and sends the selected percentage. Old mm/s protobuf tags/names are reserved, not repurposed; mixed installed versions are unsupported.
- Integral common wheel command ceilings are 237/475/712/950 RPM (floor of the nominal percentage of 950). The existing nonlinear joystick mapping, independent yaw bound, half-speed slide and proportional mecanum common saturation remain unchanged in principle. A low independent yaw bound need not reach the profile ceiling. Zero remains zero, the minimum nonzero wheel command remains 15 RPM at every profile; sub-threshold wheel commands are suppressed, not inflated. These are command constraints, not measured chassis speed or qualified maximum performance.
- Existing unsigned-zero presentation retained: stationary jitter within the display resolution is shown as zero, raw measured data and availability unchanged. Regression extended across alternating signs.
- Local strict C++17 SCH core (18 groups, including the actual mecanum inverse), ownership (10 groups), 57 targeted JS checks + Max Speed presentation contract and 7 Python ingress checks PASS. Python syntax checked. Native generated wire, full WEB build, target runtime and physical response remain unqualified. No CPU/latency improvement inferred.
- This is a source increment only. B4b must replace chained BEGIN/receipt credits with the approved latest-value contract and verify release/expiry/recovery under delay, loss and congestion. No intermediate deployment.


## 15. B4b — Independent input clock and latest-value WEB/HUD ingress (2026-12-30)

- Remove the obsolete empty BEGIN wire message (reserve tag 7 and name). First nonzero AXES admits the gesture; bare zero AXES is rejected at the public ingress. Normal neutral/up/cancel sends scoped RELEASE without a credit or previous ACK. Retain the native neutral barrier, independent protective STOP, original issue-time deadline, and authority/source/profile checks. No change to driver, hardware, geometry, RPM limits, roles, SSM or heartbeat period.
- A bound WEB peer issues independent 40 ms credits only during a live deliberate gesture, with at most three unexpired tokens and a 100 ms original issue-time TTL. A single latest pending AXES, one dominating RELEASE and one native RPC in flight replace the chained per-input receipt. Initial admission, terminal rejection/expiry and release have correlated receipts; ordinary updates have none. A local RELEASE before any native submission returns RETIRED, not a physical-stop claim. The loop can process heartbeat and RELEASE while a native motion RPC is pending; the existing native client performs that bounded exchange independently of the ownership-event lock without changing the adapter event sequence. No retries of uncertain movement; no idle clock traffic or new service.
- HUD samples the current held vector on independent credits rather than queuing pointer events. Do not send AXES when the browser WebSocket buffer is nonempty; existing retry path closes an excessively backed-up motion socket (8192-byte bound). Lost context/terminal receipt requires a fresh deliberate pointer engagement; ordinary neutral permits the next gesture without an extra release/enable round trip. Gesture UUID replay history is bounded to 4096 per bound connection, after which a new WSS pair is required. These buffer/history bounds and RETIRED receipt are implementation decisions.
- Local source checks: 57 targeted JS tests, 11 Python ingress tests, 14 ASGI/control tests (unchanged dependency fixtures from the earlier isolated snapshot, not an installed runtime), and strict C++17 SCH owner/typed-ingress fake-port test PASS. Coverage includes delayed/lost receipts, original TTL, latest replacement, release dominance, stale request/credit, source/lease loss, no replay, 30 ordinary release/re-engage cycles and preservation of genuine fault handling. ASGI test explicitly keeps a motion RPC pending while processing heartbeat and release. Python syntax checked. Actual generated native WSS/IPC and concurrent native client regression updated, not executed here: protobuf build toolchain/bindings are unavailable. Full production build, CPU/latency/physical qualification and coordinated release remain pending. No CAN traffic or installed changes. B5 next; no intermediate deployment.


## 16. B5 — HUD Logger severity filter (source increment)

Owner requests cumulative severity selection instead of exclusive filter buttons. Keep the existing session-local App state as the sole owner: Critical, Degraded, Warning, Notice and Normal toggle independently; selection is an OR within severity and remains AND-combined with source, search and time range. Existing pressed styling reflects each selected level. All clears the selection; removing the final selected level returns to All (unfiltered default). Preserve selection while navigating in the current status context and reset with the existing context reset. No new transport, subscription, database changes, backend query, role changes or additional polling; history still covers loaded records only, in existing ledger order. Active Conditions retains its separate live view.

Local targeted presentation suite: 28/28 PASS, including multi-select, independent deselection, All/reset, pressed state and existing UI state wiring. Full TypeScript/Vite and target HUD interaction not yet qualified. This is only the filter portion of B5; incident coalescing, persistence evidence and resource optimisation remain open. No intermediate deployment.

## 17. B5 — Motion stop-event coalescing (source increment)

A08 confirmed at f73bc0c: Motion's snapshot observer logs a Boolean rising edge of standstill, even if the same STOP/Neutral request is still in effect. The adapter already owns the monotonic request timestamp, admission and encoder-derived evidence. Use these existing fields to emit one observation per confirmed, new request within the Motion producer lifetime. Temporary loss/reconfirmation of evidence, absent timestamps and rejected admissions cannot generate another stop observation. Distinct later requests still log, and phase/fault/feedback transitions retain their meaning. This does not alter stop evidence, authority, controller timing, acquisition, event schema, outbox, receipt identity or read permissions; historical records remain unchanged.

Strict C++17 projection and actual bounded outbox test PASS using HEAD-matched headers: 1,000 standstill loss/reconfirmation cycles for the same request produce exactly one stop record, with original observation time and no invalid/dropped offers. New request, missing/unadmitted request, older request, genuine fault and clearance, critical lane and passive severity checked. These are source-local evidence, not durable target receipt or physical qualification. Other retry-loop diagnostics and SCH redundant work remain open; B6 must verify actual ledger/HUD and CPU under comparable conditions. No intermediate deployment.

## 18. B5 — Recovery retry diagnostics (source increment)

At 40247a6 the passive Motion owner emits a journal line per retry start/failure and its snapshot observer offers repeated FAULT/WAITING_FEEDBACK and alternating fault reason records while DJI remains unavailable. In CONTROL the original actuation fault remains latched, but failed replacement attempts lack cumulative diagnostics.

Keep Motion as the sole recovery owner. No change to retry/STOP/deadline/authority decisions, fresh evidence, transport, SDH status, permissions, Logger schema or historical receipts. While passive feedback remains unavailable and a fault exists, the ledger retains the actual first fault/phase, one warning for each distinct observed failure reason, and omits repeated WAITING_FEEDBACK attempts following FAULT. Genuine feedback restoration/loss, fault clearance, new outages, other phase changes and all CONTROL critical fault transitions remain observable. This is diagnostic projection only, not a change to the actual published Motion phase. Count each failed recovery attempt exactly once in the service, by native reason (including port start failures as TRANSPORT), not polling ticks. Journal reports first failed retry, cumulative counts no more often than every 60 s during continuing failures, and final totals on recovery or shutdown. An admitted STOP after feedback restoration in CONTROL is not physical stop evidence or fault clearance. Raw driver error lines remain unchanged for low-level investigation; they are not structured HUD retry records.

Strict C++17 local Motion service, kinematics/feedback, telemetry and logger/outbox tests PASS with HEAD-matched dependencies. Simulated 31 failed starts plus one feedback timeout in both modes give two pending summaries and one exact recovery summary; next outage resets counters and shutdown reports the unresolved attempt. Existing timing and no-auto-enable assertions pass, including 30 Neutral/re-engage cycles. Passive outbox retains first distinct reasons across 1,000 alternating failures without drops, then records actual feedback and new incident. No generated runtime, live CAN or installed/persistent ledger test. SCH efficiency remains next, followed by B6 coordinated qualification (no intermediate deployment).
## 19. B5 — SCH background policy work (source increment)

At 6cff920, the sole SCH arbitration owner calls Motion advance three times per pass, even with no incoming messages. Each call rebuilds authority and Motion policy; the latter can read the root network transaction through the secure boot-ID/status-file read and JSON parser. This is redundant on a completely retired lane: no Arm, nonzero vector or Neutral is pending without an active or retained gesture. B0 measured SCH at 23.69% of one core; the contribution of this specific path was not isolated by that measurement.

- Keep protection and the first Motion advance unconditional each arbitration pass. Only repeat at the existing channel boundaries when a parsed request reached respond, even if its reply route was subsequently unavailable. Receive each channel independently; do not skip a channel due to another's result. The no-message path has one background advance instead of three.
- Read current authority/policy during background advance only when the lane has an active or retained enabled gesture (including healthy Neutral). Otherwise use deny-by-default facts to service existing bridge status and STOP reconciliation; no permissive policy cache. New input still checks the current source, authority, policy, evidence and original deadline on admission. Protection, 2 ms protect poll, 40 ms WEB credit, 100 ms input TTL and existing active/idle/slow STOP status intervals are unchanged. External network state changes between empty receives are checked on the next unconditional pass when authority is required, not against a claimed hard scheduling bound.
- Settled root network revision marker cleanup may be deferred while the entire lane is idle; the next authority-sensitive operation reads the live root status and reconciles it using the existing rule. Root transaction owner, confirmation and rollback are unchanged. No new worker, state owner, persistent schema or polling loop.

Five strict local C++17 SCH suites (core, ownership, lane, bridge, owner/typed ingress) PASS at -O0 with HEAD-matched registry generator inputs; owner fixture passes ten consecutive runs including idle status refresh, 1,000 fully idle and 1,000 unresolved STOP ticks without policy-reader calls, current policy denial at new admission, 30 ordinary Neutral/re-engage cycles, fresh active/retained checks and authority/policy loss without stale replay. GCC 14 -O1 -Werror reports a maybe-uninitialized diagnostic in the existing MotionArmDispatch optional destruction path on both parent and candidate; no unrelated fix included. Generated Service/IPC compilation and actual target timing remain unverified (local CMake/protobuf toolchain unavailable). The call-count reduction is structural, not a measured CPU saving; B6 must compare like-for-like host/process load, response and protection/expiry behaviour; retain the original B0 reference. B5 source changes complete, measured acceptance and durable logger/HUD evidence pending B6. No intermediate deployment.


## 20. B6 — Coordinated KISS target release (2026-12-30)

- The owner reports successful source/build checks at `9495a41f7f6933cbe23452e81f6a075b05cf1e1f`, including 259 frontend tests and the production TypeScript/Vite build. The candidate remains in `/tmp/yorik-kiss-release.aGAEDL`. Separate-principal Motion/SDH and generated Web/SCH IPC qualification completed; the final owner marker is KISS IPC QUALIFICATION COMPLETE. The Web test-only correction at `cff034a4162296afd7573e010c440a9936ea09b7` supplies explicit zero axes and checks the native fence receipt; no runtime source or candidate binary changed. This evidence is isolated/fake-port qualification, not real CAN actuation.
- Stage once over the applied incident-Logger release. Freeze the exact candidate and previous installed Motion/SCH/SSM binaries, SCH client, existing affected generated bindings and Web trees; preserve Registry, unrelated executables, Logger and durable receipts, unit configuration and CAN setup. Verify source/extra probe receipts and independently regenerate bindings before staging. Use the existing maintenance fence, owner retirement, coordinated exchange and fresh producer generation checks. Explicit inventory approval and secured bench are required for apply or rollback. Failed transition stays fenced for inspection; no automatic drive or automatic rollback. No new runtime service.
- Seven local release-scope/transaction tests PASS (mocked service/IO boundaries, no CAN or installed changes). Target staging and actual rollback have not yet been executed. After cutover, inspect all telemetry/status and logger receipts, then qualify deliberate IDLE movement, release/re-engage, link-loss recovery, percentage selections and power with DJI absent; finish the comparable CPU and camera-load checks. Do not mark B6 complete on build/IPC or cutover readiness alone.


## 21. B6 — Owner bench results and feedback correction (2026-12-30)

The applied KISS release passed the owner's checks: no unsolicited movement upon HUD connection, 25% default, Drive/Reverse, Slide both sides, turning and combined Slide/turn, ten consecutive release/re-engage gestures, all four stationary speed selections, no ordinary false FAULT/repeated Logger records, and cumulative severity filters. Low-speed response needs floor tuning; owner observed opposing wheel rotation during pivot, so the existing kinematics are not changed. The 100% acceleration attempt produced a latched fault. Owner requests explicit Reset Fault in Motion without rebooting Pi. The accepted development cap remains 950 RPM, minimum nonzero 15 RPM. High-cap motion and ground acceptance are not complete.

The submitted log shows separate episodes: startup FEEDBACK at 17:45:23; driver deadline expiry at 17:50:43 with recovery and new-gesture requirement; FEEDBACK at 17:51:07 and 17:51:14 with zero reported driver failure counters. Recorded Web disconnect at 17:52:21 is later. Repeated kernel DMA source-burst warnings occurred throughout the capture; no causal link to the Motion failures has been established. CAN was ERROR-ACTIVE at capture. Lifetime process CPU figures are indicative only, not a comparable B0 sample.

Source inspection at 6d5b97c: every rejected ESC interval immediately cleared RPM and caused ready to fall, even if a coherent measurement was still within its existing 100 ms freshness budget. Separate the candidate baseline from the last accepted measurement. Timing/partial-stamp/missing ESC/receipt-order rejection never renews the accepted sample, and immediately invalidates accumulated standstill evidence and encoder pose continuity. Explicit nonzero ESC state, invalid angle, backward stamp, ambiguous or implausible delta within the accepted interval still invalidate encoder feedback immediately. The 5–25 ms unwrap interval, 1000 RPM plausibility bound, 100 ms existing feedback and command TTL, 250 ms observed stop window and 950 RPM command cap are unchanged. Battery/IMU interpretation, reconnect, drive mapping, slew, authority, and speed profiles unchanged. No synthesized timestamps, extra polling or new transport.

Retain only a cumulative rejection count and last rejection context in the existing tracker snapshot. Existing CONTROL fault journal record now includes previous phase, ESC/battery validity and age, last rejection reason/age, raw wheel index, interval, detail and stamp delta, and original previous/attempted command deadline margin at the owner call. Last rejection is evidence, not automatically the fault cause. Structured ledger fault categories, receipt and coalescing behaviour are unchanged. No periodic per-frame output. Full WEB/SCH deadline correlation and explicit Reset Fault through existing command path remain next; no intermediate deployment.

Four strict local C++17 suites (feedback/kinematics, MotionService/Executor, telemetry and logger/outbox) pass with HEAD-matched dependencies. Cases cover stale age not renewed by repeated 26 ms gaps, partial/missing data, immediate backward stamp/implausible delta/ESC state rejection, fresh standstill requalification with pose continuity unavailable, existing 30 Neutral/re-engage cycles and original expiry recovery, and a captured original deadline/failure diagnostic. No generated IPC build or live CAN/physical test performed in this increment; whether it resolves the reported 100% fault is unproven. Continue Reset Fault and deadline diagnostics; separately identify DMA channel ownership before making kernel/config changes. Joystick tuning stays deferred to floor tests.

## 22. B6 — Explicit fault reset, native source increment

The owner-approved Reset Fault supersedes the earlier gesture-driven reconciliation of a genuine latched actuation fault. A new gesture may still recover the existing isolated, qualified command-expiry case, but Arm cannot clear a genuine fault. Native reset is a separate, sequenced and deadline-bound request on the existing Motion IPC. It requires recovered, fresh disabled STOP evidence; it clears only the software latch and never sends Enable or a wheel target. Unresolved faults, expired/replayed commands, active motion and telemetry-only execution deny reset.

SCH admits reset only for the current Inspector/Developer with valid context, IDLE policy, current scoped safety observation and fresh native stopped fault evidence. The existing bridge worker sends it once; priority STOP cancels a queued reset and transport ambiguity triggers the existing protective STOP/rebind without replay. A lost reset reply is not a success receipt: only fresh healthy disabled STOP evidence permits reconciliation. Retire gestures predating the completion/cancellation boundary so that a new gesture is required after reset. Original command deadlines, polling, speed/kinematics, STOP priority, and ordinary expiry recovery remain unchanged. No new service or transport.

Strict local C++17 MotionService/Executor, SCH bridge and owner/ownership fixture suites pass, including unresolved/stale fault denial, explicit no-actuation reset, duplicate/expired request rejection, Observer denial, missing safety observation, lost reset receipt without replay, and existing repeated Neutral/re-engage behaviour. Generated native wire tests updated but not built or run locally; no CAN or installed test. Public typed SCH/WEB request, existing status readback and Motion HUD button are the next source increment. Native eligibility is not itself authorization or proof that a reset completed. Do not deploy this intermediate increment; high-cap and floor acceptance remain open.

## 23. B6 — Explicit fault reset, public command and HUD

Expose the native reset of §22 via one typed SCH request/receipt on the existing CMD capability and existing Control WSS. The request binds the current credential, State/Control pair, session, lease and epoch, with the original terminal deadline capped by the existing 100 ms native exchange budget. SCH alone admits under current motion policy, owner, IDLE and stopped fault evidence; the receipt reports admission, denial or uncertainty, not successful fault clearance. No new registry ID, socket, service, polling or storage. The existing Web ingress rejects a reset while a gesture, pending vector, RELEASE or motion RPC remains active; it does not interfere with RELEASE/expiry. No automatic retry.

The Motion card shows Reset Fault for a genuine current FAULT. Current feedback, observed stop and control ownership determine whether the button is enabled; SCH independently checks every actual condition. Invalidate the held HUD gesture before sending, suppress nonzero input during the bounded request, and ignore stale receipts. Lost connection/authority or timeout leaves outcome unconfirmed; only the existing LIVE Motion diagnostic indicates the actual fault state. Display admission separately from the reported fault, not a local success status. A rejected or ambiguous request may be followed by a new deliberate operator action. The existing control/telemetry publication, speed and kinematics, authority, Logger and power logic are unchanged.

44 local Node Control/presentation tests and 38 Python Control/ingress/protocol tests PASS using HEAD-matched dependencies (isolated ASGI/fake native adapter, not hardware). Includes one bounded request, held-gesture retirement, no automatic replay on disconnect, late receipt correlation, denial while motion ingress is active and current status/ownership presentation. Added generated-client and real isolated SCH probe cases (old pair/current healthy owner denial); these are source-only until generated bindings and target qualification run. Python syntax checked; generated C++ SCH Service build, generated Python client test, TypeScript production build, installed service and physical reset remain unverified locally. The consolidated release must regenerate both Motion and SCH bindings and include the exact changed native binaries, SCH client and Web candidate; do not deploy intermediate source changes. Deadline correlation, DMA attribution, high-cap recovery and floor tuning remain open.

## 24. B6 — Deadline incident correlation (source increment)

The first recorded driver DEADLINE event (§21) is not explained by the subsequent ESC feedback failures. The WEB credit supplies an absolute monotonic deadline (100 ms from issue, not reception). SCH clips it against the current authority and scoped evidence; the bridge also bounds its exchange against the confirmed moving deadline. The CAN scheduler takes the earlier of the source deadline and its own transport bound. A fault code alone does not identify which step consumed the allowance.

Keep the latest timing evidence only, using the existing Pi monotonic clock domain (nanoseconds). Emit at actual incident/active gesture retirement, not per input, credit, status poll or normal RELEASE:

- `MOTION_WEB_INPUT_END`: gesture (original monotonic open ID), sample sequence, credit issue/deadline, receive, native dispatch/receipt observation and pending sample; zero means no observation. No session credentials or anchors logged. An unused credit or ordinary RELEASE is not an incident.
- `MOTION_SCH_INPUT_EXPIRED`: accepted sample, original/effective deadline, native admission and expiry observation; `MOTION_SCH_BRIDGE_END`: selected and pending samples, dispatch/control sequence, source/effective deadline, selected/reply observations, prior confirmed deadline and end reason. Zero means unavailable; OWNER_STOP is a protective owner decision, not a diagnosis.
- `MOTION_CONTROL_FAULT` adds absolute previous/attempted deadlines when present and observation time to the existing feedback/counter fault summary. The existing Handler deadline line adds `MOTION_CAN_DEADLINE`, exact expired deadline, observation time and ACTIVE (previously sent), QUEUED or ENABLE boundary. These are scheduler decisions, not DJI acknowledgements.

Join WEB/SCH by gesture and input sequence; join bridge/Motion/CAN by effective absolute deadline and nearby monotonic time within the same boot. A latest-value replacement may never reach a downstream stage, and no diagnostic is a claim of per-sample delivery. Compare remaining allowance and observed times only; identified boundary is not yet a proven scheduling/load root cause. No new registry IDs, IPC schema, queue, polling, task, deadline, speed or recovery change. Journal evidence supplements existing operator event coalescing; no additional HUD ledger row per gesture.

Acceptance: 40 local isolated Python Control/ingress/protocol tests PASS including expiry correlation and no ordinary release/unused credit log. Strict C++17 lane, owner, bridge (one incident per expired gesture, correct correlation), Motion service and vendor TX scheduler tests PASS with fake clocks/ports; driver source rebuilt locally. No CAN hardware, target build/generated IPC, actual timing or load measurement performed. Source only; consolidate with Reset Fault and feedback fix after DMA investigation. On target collect `journalctl -b -o short-precise -u yorik-web -u yorik-sch -u yorik-motion` around a real failure; compare these markers without changing TTL before evidence.

## 25. B6 — RP1 DMA/SPI warning attribution (2026-12-30)

The owner's 17:54 incident attachment contains 340 occurrences of the same dma2chan2 source-burst warning from 17:23:42 to 17:53:36 (about 11.4 logged lines/minute, excluding suppressed callbacks). Warnings occur well before and between the isolated Motion incidents. The 17:50:43 DEADLINE and 17:51:14 FEEDBACK events share a wall-clock second with a warning; the 17:51:07 FEEDBACK event follows the nearest warning by three seconds at the available timestamp resolution. This is not a causal or exclusive correlation. The CAN snapshot is ERROR-ACTIVE with zero reported CAN bus errors, restarts or TX drops and 2,059 cumulative RX drops out of 17,704,781 received packets; it does not locate those drops in time or prove uninterrupted feedback.

Primary external evidence: [raspberrypi/linux issue #7826](https://github.com/raspberrypi/linux/issues/7826) describes the exact warning on Pi 5 with 6.18.65+rpt-rpi-2712 and maps dma2chan2 to RP1 SPI0 RX on the reporter's target. [PR #7827](https://github.com/raspberrypi/linux/pull/7827), merged into rpi-6.18.y on 7 December 2026, fixes the diagnostic comparison. The downstream check compares a request for four beats with the encoded ARLEN/AWLEN value of three (beats minus one), although the actual maximum is four. The patch changes the warning comparison, not the physical DMA transfer configuration. The report demonstrates warning removal on a patched kernel; it does not establish error-free operation of YORIK's particular hardware or that any packaged update already contains the fix.

The qualified project CAN provisioner at the audited HEAD (`deployment/motion/can0_boot.py`) verifies SPI parent spi0.0, mcp251xfd, 40 MHz controller clock, 1 Mbps CAN, sample point 0.750, SJW 5, queue 128 and restart-ms 1000; it does not configure DMA burst length or SPI transfer timing. No reason to modify it, disable DMA, increase queues, change SPI clocks or mask kernel logs based on this message. No experimental rpi-update/kernel replacement on the NVMe boot system. Track upstream fix as a platform diagnostic issue separately from actuation fault evidence.

Next gate: owner supplies current kernel/package version, DMA client ownership from the existing debugfs summary (if exposed), SPI parent path, and two CAN counter snapshots with a short stationary interval and intervening kernel events. Read-only; no kernel/boot/service change, CAN injection or motion. If mapping/version matches, classify this specific warning as the known diagnostic defect; actual CAN loss still needs counter deltas and the §24 incident correlation during consolidated release acceptance. If mapping differs or genuine SPI/CAN errors are present, investigate separately. Kernel package upgrade is deferred unless a supported fixed version is independently qualified and approved. No target test performed in this increment; no claim that DMA caused or resolved the motion faults.

Owner follow-up, 18:56: running kernel 6.18.65+rpt-rpi-2712, installed and cached APT candidate 1:6.18.65-1+rpt1. dma2chan2 is 1f00050000.spi:rx, and spi0.0 (CAN0 parent) resolves under that controller; both match issue #7826. In the 15-second stationary interval RX packets 6,309,924 → 6,336,960 (+27,036), TX packets 1,396,514 → 1,402,462 (+5,948); RX drops stayed 2,098, all reported RX/TX errors, missed frames, bus errors and bus-off/restart counters unchanged at zero. CAN stayed ERROR-ACTIVE. Two instances of the exact warning occurred during that interval. PASS for the limited stationary counter check and warning attribution, not proof of no intermittent loss or high-cap reliability. Treat this kernel warning as the known diagnostic defect; retain current kernel/CAN configuration and log visibility. No supported newer package is indicated by the current local APT cache. Actual motion failure attribution remains open.

Owner follow-up, 30 December 2026: refreshed all configured APT indices successfully. Installed and candidate linux-image-rpi-2712 remain 1:6.18.65-1+rpt1; simulated full-upgrade lists only sudo. Owner subsequently installed signed Debian Security sudo 1.9.16p2-3+deb13u9 (from deb13u5), with no kernel update reported. Upstream fix #7827 (merge ad827f9) is referenced by the Raspberry Pi firmware 6.18.67 bump, but a fixed stable APT package is not yet available on this target. Status: upstream fixed; target remediation deferred, non-blocking for B6 source/isolated IPC qualification. Retain kernel, SPI, DMA and CAN configuration and raw warnings. At the next approved stable update verify that the package contains the fix, boot the updated kernel, repeat the stationary CAN counter and kernel-event check under comparable traffic, and run affected platform regressions. Close only when this specific warning no longer occurs and no new CAN/SPI errors or drops are observed during the comparable check. Existing historical drops and actual high-cap motion fault attribution remain independent open questions; no physical motion acceptance inferred.

## 26. B6 — Consolidated correction release preparation

Build a fresh candidate rather than reuse the pre-correction KISS binaries. Existing unprivileged Registry 11 build and source regression pipeline covers Motion/SCH/SDH, regenerated native and Python wire contracts, full Web regression and production frontend. Additionally build/run Motion log tests, build both SCH probes, run generated SCH client checks, and qualify isolated Motion/SDH separate-principal and actual Web/SCH fake-port exchanges. Retain the immutable build/source and additional probe receipts. No installed changes or CAN injection during qualification.

The previous KISS release archive is APPLIED and immutable. A subsequent transaction must use that release as its installed parent, not the older incident-only ancestry. Planned exchange: only Motion and SCH executables, changed SCH client, existing affected Motion/SCH generated bindings, Web app/dist. SDH/SSM, other binaries, registry, Logger ledger, units and CAN setup retained; independently validate unchanged artifacts and receipt hashes. Use existing owner retirement/maintenance and rollback lifecycle; scope approval after target build and IPC qualification. Do not execute the historical kiss_release.py stage/apply with the new candidate. Physical high-cap motion, explicit Reset Fault, deadline/feedback incidents and comparable CPU/floor checks remain target acceptance.

Owner B6 qualification follow-up, 30 December 2026: full Node regression 262/262, production frontend build successful (existing chunk-size warning), `REGISTRY11_SOURCE_CHECKS_COMPLETE`, followed by `=== B6 ISOLATED QUALIFICATION COMPLETE ===`. Source `5a7b774c969c0756dc3bdaf506dfb2c35c77697f`; Registry 11 receipt SHA-256 `54949a9a7a3dc56af569f39bd482f9e6587f8166ad4e34e8733d4c3a0f0c5157`, qualification log `e27b831236b3dd88804c003d0a7043149ffca8b0ea416bfe7f6cb02f906edb07`; owner-reported three probe digests recorded in `deployment/release_manifest.json`. Isolated qualification accepted in its scope; no live CAN/actuation qualification inferred.

Owner-approved process correction: [unified deployment](DEPLOYMENT.md) and `deployment/install.py` replace the need for another B6-specific installer. Fixed selected artifact mapping, one staged parent/inventory, existing fenced lifecycle, explicit apply/rollback; immutable historical archives. Installer source tests 12/12 and existing KISS installer tests 7/7 PASS locally; target stage/apply/rollback still require qualification. B6 is the first unified release; no functional runtime source changes, no installed mutation. Next: stage the existing B6 build and review its exact inventory, then separately approve apply on a secured bench.

First target stage rejected `binding/motion_command_v1`: the target has no standalone installed Python Motion binding in the permitted runtime locations. This is a mistake in the B6 artifact selection, not a deployment algorithm failure. Native Motion/SCH executables and the original full build receipt still cover the Motion contract; the separate installed SCH binding and client remain selected. Remove only the nonexistent artifact from the descriptor; preserve the strict missing-destination check and all receipt hashes. Local installer and historical KISS regressions 12/12 and 7/7 PASS with target-shaped fixture. No live exchange occurred; repeat stage only.

Second target stage rejected `yorik-network-boot.service` because the unified preserved-service check incorrectly required a nonzero MainPID for every active unit. The repository confirms network boot and operator isolation are completed `Type=oneshot`, `RemainAfterExit=yes` services; only Logger is the retained live daemon. Correct PID expectations, retain active-state, layout, byte and CAN checks. Local installer 15/15 and historical KISS 7/7 PASS, including both completed oneshots, inactive/failed state, absent Logger and layout drift rejection. No live exchange; repeat stage only.

## 27. B6 follow-up — Separate manual command transport from measured feedback

Owner reports unified B6 stage and apply completed (YORIK_RELEASE_READY, CONTROL, actuation_qualified=false); manual control and Reset Fault work but maximum-speed operation caused a fault, and subsequent Reset could be blocked by unconfirmed encoder stop evidence. Source identifies the arbitrary measured 1000 RPM rejection and a chain from encoder/battery quality to manual readiness, plus the 250 ms observed-standstill recovery requirement. Owner approved correcting that coupling, not redesigning the joystick or installer. These observations supersede the manual/post-fault standstill statements in §§3, 21–23; the separate physical maintenance/program/power evidence remains mandatory where already required.

- Preserve the 950 RPM maximum **requested** wheel command, existing speed profiles, command TTL/watchdog, protection, authority/lease, sequence and transport failure handling. Do not compare measured RPM with a command cap to create a fault. Preserve honest telemetry validity (ambiguous half-turn unwrap, stale/invalid input and missing data remain diagnostic). Encoder/battery feedback is not a manual command readiness or Reset/Arm gate. Hardware protections are not modified.
- Existing vendor sender records successful protective zero (STOP) SocketCAN write. Admission or selection is not evidence; tie it to the latest STOP request, no pending protective write or enabled command path. Command setup and current verified Motion RPC determine manual transport readiness. This is **not** a remote ACK, confirmed wheel immobility, brake or hardware interlock. Reset clears the software fault only after the transport and STOP write reconcile; a fresh authorized gesture is required, never automatic motion. Preserve existing independent physical evidence for maintenance/power/program gates and bench qualification.
- Existing private Motion IPC gains a monotonic STOP-write timestamp; coordinated Motion and SCH binaries required. Existing LIVE Motion diagnostic object separates feedback quality, command readiness, STOP transmission and rearm readiness (no new registry ID, producer or polling). HUD Reset under chassis: green No faults, red Reset, animated pending, disabled unknown/unauthorized, no optimistic clearance, degraded feedback yellow. No joystick tuning or installer-runtime changes.

Local strict C++17 Motion feedback/service/telemetry/log and vendor TX suites, SCH core/ownership/lane/bridge/owner suites PASS; physical bench smoke compiled only, not run. Focused Node presentation 42/42 PASS. No generated IPC build, production frontend or live CAN/actuation test in executor; use the existing complete Registry 11 source build and isolated qualification before staging Motion/SCH/Web with the unified installer. Target secured-bench acceptance: high-cap repeated commands, manual Reset with unavailable encoder stop evidence, fresh gesture after Reset, independent watchdog/authority loss STOP, and real physical stopping observation. Then tune joystick separately. No statement of physical PASS or inferred hours.

## 28. Manual joystick tuning — geometry and pure pivot

Owner acceptance after B6 follow-up: source checks and isolated qualification complete, unified release staged and applied; owner reports steady maximum-speed operation without faults, normal manual operation and accepts the Reset placement. This closes the reported high-cap false-fault issue in the tested conditions; no broader physical stopping or loaded-speed qualification inferred.

Owner approved larger working throw and a pure pivot mapping beginning at the established 15 RPM working command, with the independent configured yaw maximum retained. Existing manual gesture path measures actual ring/track and grip widths at pointer-down, freezes the throw for that gesture (up to 85 px Drive/Turn, 90 px Slide; smaller if geometry requires), enlarges only their centre hit areas, keeps Slide centred and preserves other HUD positions/PTZ. Keep 4/6/5 CSS-pixel Drive/Turn/Slide dead zones regardless of throw; retain existing Expo values for this first comparison. No extra filter, polling, settings authority or transport change. Remove confirmed Selected and the 950 RPM caption; keep actual pending/rejected/unconfirmed state and Start Offset TEST label.

SCH manual lane maps a deliberate nonzero pure Turn (Drive=Slide=0) from the previously measured 15 RPM minimum to the existing configured yaw cap, bounded by the selected wheel ceiling. If the cap cannot accommodate the working minimum, do not raise it. Zero remains zero, mixed input stays linear in shaped axes, automotive held-turn reversal interlock remains, native slew/quantization and Neutral/STOP/watchdog unchanged. At the existing configured 30 deg/s maximum the nominal pure pivot range is 15–20 RPM (22.5–30 deg/s); slower sustained pivot is not established by this change. The yaw maximum remains an independent SCH profile value, not a new live settings control. No Motion executable/driver, CAN, Registry or installer modifications.

Local strict C++17 SCH lane, owner, bridge, core and ownership suites PASS; 50 focused Node tests PASS. Positive pivot sign, full range, lower yaw cap, all four speed profiles, genuine neutral, unchanged mixed axes, larger throw and fixed dead zones checked. Generated isolated MAN fake-port expected pure-pivot vector updated, Python syntax checked; generated-wire/production build and physical target tests pending. Build and qualify using the existing pipeline; stage only SCH and Web through the unified installer. Confirm geometry on the actual iPad, fine motion/Slide, left/right pivot from neutral and mixed motions, immediate release/no unintended motion; defer further Expo/Slew adjustment to that evidence. No elapsed labour inferred.

## 29. Direct Yaw and linked turn profiles — 30 December 2026

Owner confirmed the larger gesture pads improve control, but pure turns on the secured raised chassis were still ineffective and speed selection did not change yaw. The supplied CAN trace contained repeated valid 20 RPM pure-pivot commands; this establishes commanded output, not physical rotation or a sustainable loaded minimum. No floor trials yet. The prior 30°/s ceiling and automotive reversal interlock in §28 are superseded.

Approved commissioning map: Drive caps 237/475/712/950 RPM and the existing 50% Slide fraction are unchanged. Pure pivot maps nonzero shaped Turn from 15 RPM to 31/47/63/80 RPM at 25/50/75/100% Max Speed (nominal 46.5/70.5/94.5/120°/s at the 0.1 m wheel / 0.2 m yaw lever). The cap is calculated by flooring 15 + selected_fraction × (80 − 15), never raising a lower configured cap. DJI's [S1 specifications](https://www.dji.com/robomaster-s1/specs) give 3.5 m/s forward, 2.8 m/s lateral and 600°/s maximum yaw; the [DJI programming guide](https://www.dji.com/robomaster-s1/programming-guide) uses 30°/s as an example, not a recommended minimum. [Woosh OSH100-MEC-DV](https://www.wooshrobot.com/en/products/osh100-mec-dv) lists 120°/s. These are references, not a universal ratio or loaded qualification for YORIK.

Web shapes original pointer displacement with the existing pixel dead zones and Expo, plus the ±10° horizontal sector; Drive enters continuously outside the sector, Turn never changes sign based on Drive. No retained steering interlock or new setting. SCH owns the profile-to-yaw conversion and fades the pure-pivot minimum increment to zero over one 15 RPM wheel-equivalent translation speed (including half-speed Slide), so near-pivot mixed input does not jump to the old linear yaw mapping. Normal mixed input, exact neutral, existing wheel saturation and slew, command authority, STOP, watchdog, and CAN remain unchanged. No Motion executable, protocol, registry or installer changes.

Local strict C++17 SCH core, lane, owner, bridge and ownership suites PASS; 51 focused Node tests PASS. Full local Node invocation is not qualified (256 passed, 9 failed in the incomplete environment; use the supported Pi regression runner). Actual SCH Service/generated IPC and production Web build must still pass on Pi. Stage only SCH and Web through the existing unified installer. Secured raised bench: check both directions, all four profiles, pivot entry/exit, actual measured wheel response, neutral/release and watchdog. If 15 RPM is not sustainable do not claim a working minimum; determine under controlled trials before floor operation. No actuation qualification or hours inferred.

## 30. Separate input freshness from receipt and transport expiry — 2026-12-31

Direct Yaw isolated qualification/staging passed at `7855f1e`; owner logs from the installed control session show stops at 23:54:47 and 23:55:13 CET on 30 December. In the first incident Web dispatched sample 122 8.839 ms before the prior confirmed deadline but did not observe a reply before its local fence. In the second, Web dispatched sample 141 7.240 ms before the prior Web deadline; SCH selected and got Motion's reply 4.130 ms before that deadline, while Web retired the gesture 2.134 ms after it (reply not observed). The newer native deadline then expired 79.923 ms after Web retirement. Both Handler ACTIVE deadlines were observed about 65 us late; ESC/battery fresh (4/19 ms), no logged transport errors/rejected intervals at the incident. At 23:53:40 another pending SCH command arrived 0.011 ms before the prior bridge deadline. The observed one historical Bus-off/restart and DMA warning lack incident-specific attribution. Physical yaw map acceptance remains open.

Owner-approved correction: Web Gesture.until is now input freshness, extended only by a validated fresh, single-use, ordered credit carrying its original issued+100 ms deadline; admission confirmation is tracked separately (`authorized_until_ns` now records the last SCH admission, `input_until_ns` the local input deadline). No ACK creates freshness. One latest slot/one in-flight RPC, original expiration, explicit denial/timeout, RELEASE, role/lease/stream/generation and native fences remain. A late reply cannot resurrect a retired gesture. A native admission is not execution. No new transport, polling, timeout or protocol.

The independent TX scheduler distinguishes ordinary input expiry (active, queued or Enable) from true fault. Inhibit and discard old work; sender writes the existing typed protective zero immediately under its lock, using the existing shared drive sequence (now owned by Handler); on successful full SocketCAN write continue heartbeat and acquisition. Enable remains fenced until explicit owner STOP admission and write; the owner reconciles via its existing STOP path and retires the gesture even when the lower watchdog wins before its deadline. A second owner STOP supplies fresh owner-correlated transmission evidence; no claim of physical standstill. Any write failure stops the transport, and an actual transport fault stays latched even if an earlier cumulative expiry exists. Normal deadline/neutral and genuine fault paths, independent safety/authority/maintenance gates and existing 40/100 ms cadence remain. No SCH source/contract changes; existing lane/bridge rejection and STOP fences reviewed and tested.

Logger observes the owner expiry episode once as WARNING `MOTION_INPUT_EXPIRED/DEADLINE`, and NOTICE `MOTION_INPUT_RECOVERED/STOP_DISPATCHED` after healthy Idle with protective write evidence. Feedback outage remains independent; true control faults continue using the established CRITICAL `MOTION_CONTROL_FAULT` with specific TRANSPORT/STOP_TIMEOUT/ADMISSION reason (no redundant code aliases and no historical record rewrite). HUD renders the new codes with its existing generic labels. The actual CAN zero write is not a DJI acknowledgement; no physical acceptance inferred.

Local verification: 43 Python tests (16 ingress, 15 Control, 12 protocol) PASS; strict native TX scheduler, Motion service/executor, logger, kinematics/feedback, telemetry and five SCH suites PASS. Bench expiry criterion now requires preserved transport, Idle, protective write and fresh stationary ESC feedback; compiled only, never executed locally. New tests cover ACK across older Web deadline, denied/unconfirmed native sample, expired drive/Enable and no re-enable before owner STOP, prior expiry followed by real transport failure, same-gesture rejection and coalesced warning/recovery. Full ARM build, generated-wire and secured raised physical tests remain required. Use only Motion and Web artifacts via the unified installer; no hardware/kernel, CAN config, installer, registry or joystick changes. No time/hours inferred.

**Target follow-up — 2026-12-31:** Owner-supplied Registry 11 source checks and isolated qualification completed at `c353035375beb68ef144c6533dc205804b522f7d`. Unified staging `motion-input-expiry` selected only Motion and Web backend; no frontend/SCH replacement. Owner subsequently reports excellent manual control, turns and pivot turns, with no error events during the reported test. Functional operator acceptance of the correction and Direct Yaw is recorded for the ongoing raised-bench campaign; test duration, all individual profile measurements, deliberate expiry/loss, verified STOP write/physical standstill during expiry, retained telemetry during actual expiry and loaded floor operation were not separately evidenced. Installer actuation qualification remains false; no broader safety or floor qualification inferred. Freeze functional tuning; next physical qualification should isolate remaining evidence gaps.
