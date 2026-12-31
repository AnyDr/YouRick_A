# 21 — Robot Logic

> V05.A supersedes earlier export rules. Archive cleanup requires current server verification under [§03](03_Storage.md) and explicit approval. HDD is transport only. Working sources follow the separate §03 policy.

> **Implementation status (31 Dec 2026, Motion reconciliation):** existing code and [current handovers](../Build_Development/EngineeringAudit.md) are authoritative for implementation. SCH/SSM and operational manual Motion dispatch are installed; owner accepted raised-bench control, not full physical STOP/E-STOP, Mission/AUTO or robot-wide shutdown qualification. Remaining design clauses describe intended behavior, not proof of implementation.

[Русский](../ru/21_Robot_Logic.md) · English

> YORIK-A · Rev. 0.1 · 09.12.2026 · Design specification for review; open policies identified in section 12.

## 1. Purpose and scope

Robot Logic defines the logical operating sequence of YORIK-A inside a blade: inspection preparation, motion, interval capture, detailed inspection, completion, return and recovery. It is not a hardware driver, a new Linux process by default, or an independent safety system.

MAN — the operator commands motion, while START activates the automatic inspection capture program. AUTO — the intended capability for autonomous progress along the surface, stops and capture, cessation of forward progress when the passage narrows, and controlled return under verified conditions. Course-camera viewing and transition to detailed manual inspection remain available in AUTO. Until navigation and traction are qualified, AUTO is unavailable, not simulated. MAN without START permits authorized manual checks, including without a registered mission; such images are test images.

Baseline requirements come from [19 — Software Architecture](19_Software_Architecture.md), [20 — Operator HUD](20_Operator_HUD.md), [16 — Safety and Diagnostics](16_Safety_and_Diagnostics.md), and the relevant hardware chapters. Rules previously left open are collected in section 12 as design proposals for owner confirmation. Until confirmation and testing, this is a functional specification for review, not authorization for operation. Exact thresholds, timeouts and speeds are not assigned here.

## 2. Command and data ownership

| Component | Responsibility |
|---|---|
| Robot Logic | Mission context, stage sequence, point triggers, action requests, program result |
| SCH | Authorization of each request, lease, priorities, cancellation, limits, confirmations |
| SSM | Readiness, inhibits and protective limits; decisions are not overridden by mission logic |
| Motion / Device Services / HAL | Execution, local watchdogs, actual state and errors |
| Navigation | Pose, orientation and clearance estimates and motion proposals; no direct traction control |
| SDH / YCL | Versioned state and communication; source, time, units, validity |
| Storage Service | Durable storage, catalog, Manifest, export and transfer recovery |
| SRM / YAS / HUD | Resource limits, notifications, display and operator requests |

Robot Logic does not bypass SCH, write PWM/CAN directly or substitute a request for confirmed state. P0/P1 (emergency, protective STOP and inhibits) do not wait in the ordinary queue. P2 comprises operational actions subject to permissions and resources; P3 comprises background operations. Critical recording of already acquired materials is not discarded merely because of priority. Continuous motion uses the latest valid value, seq, TTL and a valid lease; discrete capture uses a bounded queue and unique Operation ID. Retrying a network request is not a new exposure. Lease loss, ownership change, restart or reconnect invalidate old commands. Acknowledgment of request acceptance does not mean execution. Contract details are in 19.F–I.

All stages have bounded waiting and return the reason for the result. Protective reactions do not wait for the database, UI, audio or export completion. Do not introduce separate middleware, a simulator or a duplicate safety manager.

## 3. State model

Do not conflate the boot phase, selected mode, program state, current stage and archived mission status.

| Dimension | Values / meaning |
|---|---|
| Power / system | Phases from 19.L, including STANDBY, OPERATIONAL, SHUTTING_DOWN, HALTED; readiness and protection state are separate |
| Operating mode | MAN / AUTO; selected in IDLE or confirmed stationary PAUSE; locked during RUN |
| Program | IDLE / RUN / PAUSE — confirmed state for HUD; transition pending and reasons are published separately |
| Program phase | Preparation, progress, stopping, lighting, AF, capture, saving, verification, return, completion; working labels, not a new public API |
| Control ownership | None, authorized operator or authorized automation; transfer via SCH |
| Inspection context | No registration / test / registered Mission ID and its Manifest; completeness and end reason independent of Program |
| View | Main HUD, Detailed Inspection, Media Viewer and other approved views; a screen transition does not permit motion |
| Safety / health | Limits, severity, validity, latch, subsystem states; FAULT does not replace MAN/AUTO |

IDLE does not mean that traction is de-energized or available. PAUSE does not mean motion is ready. RUN does not mean the robot is moving: during an automatic photo stop the program remains RUN. The display changes only after confirmation by the state owner. During an unresolved transition show pending or uncertain state and refresh via SDH; PAUSE remains available; protective STOP independent.

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> RUN: authorized START
    RUN --> PAUSE: confirmed pause / inhibit
    PAUSE --> RUN: explicit RESUME and checks
    RUN --> IDLE: confirmed internal stop or FINISH
    PAUSE --> IDLE: confirmed internal stop or FINISH
    note right of RUN
        MAN or AUTO stays locked
        Capture stops do not end RUN
    end note
```

The diagram shows only stable program states; intermediate stopping/confirmation stages and inhibits remain part of implementation.

## 4. Preparation and admission

After power is applied, perform normal boot, discovery, self-test, recovery of unfinished writes and readiness assessment per 19.L. Do not restore an old command, lease or autonomous motion. HUD may be available for diagnostics when a mission or traction is unavailable. Connection/authorization does not start the program.

| Check | MAN without program | MAN START | AUTO START |
|---|---|---|---|
| Authorization and current lease | Required for motion | Required for manual control | Program authorization and separate permission for automation |
| Traction, wheel profile, SSM, watchdog | As required by functions | Required | Required |
| Course view and link | Valid control and adequate view, including direct sight for manual return | Adequate course view, valid control and required cameras ready | Sufficient operator monitoring and current link under the proposed policy |
| Object identification | Optional for tests | Mission record and acknowledgement of omissions per §20A | Same |
| Cameras, AF, light, NVMe | Only for requested function | Readiness of expected set and capacity | Same |
| Navigation / distance | As required by functions | Valid longitudinal distance estimate for interval capture | Qualified pose, clearance, path and return resources |
| Energy | SSM permission and sufficiency for action | Sufficiency for pass and recovery | Verified reserve for pass and return |

The matrix depends on the active Hardware Profile, SubS stage and requested operation. An absent capability blocks dependent functions and does not create fictitious readiness. Physical operation inside a blade is prohibited until DJI behavior on Pi/CAN loss and safe retrieval are verified on a bench.

HUD-01 registers the mission per §20A. Acknowledged documentation gaps alone do not block MAN or AUTO. Enforce authority, program parameters, mode-specific localization, storage and SSM checks. At Finish recheck critical omissions before closing the record without delaying STOP or storage. Continue Existing retains Mission ID, Manifest and history; Create New creates a separate mission. After the first frame, identification cannot be silently changed. Selection in the archive alone neither changes active context nor moves the robot.

Before START, confirm the installed Wheel Profile, origin at the entrance, longitudinal axis direction, capture spacing, expected camera plan and applied revisions. For continuation verify actual position and orientation; previously saved distance is not current position. Storage Service checks reserve for the complete set, pending transfers, journal and safe completion. On failure, leave the program unauthorized and show the reason.

Record Mission Video (default OFF) is assigned at authorized MAN/AUTO START and starts optional local CAM05 recording, preferably before movement. PAUSE/RESUME, Detailed Inspection and terminal link loss do not end recording. Confirmed FINISH finalizes the recording and reconciles resulting media/metadata before durable closure; Cancel leaves Mission OPEN. Recording failures/gaps explicitly reported; optional video never overrides mandatory photos or protective response. Recovered Missions resume recording only with explicit renewed operation and linked segment/recording, no automatic movement. [D02.C.05](../Build_Development/01_Operator_HUD/VideoMedia.md).

## 5. Motion and distance

| Parameter | Logic |
|---|---|
| Drive / Turn / Slide | −100 to +100%, neutral on touch. Releasing Motion Joystick zeros Drive and Turn together. Releasing Slide zeros Slide only. |
| Speed | Longitudinal target v_x_target = u × V_max, where u is from −1 to +1; limits in m/s, angular velocity, acceleration and combined vector apply |
| Slide and combined translation | Scale Slide by a fraction of Max Speed per Mecanum profile (initially 50%). If the magnitude of the requested Drive and Slide velocity vector exceeds Max Speed, scale both components equally to preserve direction. Motion Control applies wheel, acceleration and yaw constraints and all SSM limits. |
| Wheel Profile | DJI Mecanum, goBILDA GripForce Mecanum, Gecko, All-Terrain; separate calibration for each set |
| Kinematics | Mecanum: vx, vy, omega; Skid Steering: vx, omega, vy prohibited in SCH and executor |
| Actual Speed | Valid estimate of actual speed, not setpoint; otherwise N/A/STALE |
| Max Speed | Applied operator limit, further constrained by profile, SSM, visibility and navigation |
| Distance | Lock Start Offset at START. Record the offset, Blade Station (offset plus signed longitudinal displacement), accumulated path and validity for robot frames. Preserve the local capture grid. |

Motion input is allowed only with valid permission. View changes, gesture/focus loss, modal windows, lease loss and protective stops cancel corresponding old setpoints. Independent permitted axes combine per 20.C.5. In AUTO, manual sliders do not take traction ownership; transfer is described in section 8. The reduced detailed-inspection limit remains mandatory. PTZ deflection alone does not restrict chassis speed in MAN or AUTO; preserve operator Max Speed, independent protections and existing video-loss policy. See [B.05.05](../Build_Development/01_Operator_HUD/MainHUD.md#05--course-ptz-control--approved-77). 15.00 m/s is the HUD mockup limit, not an authorized speed.

Change Wheel Profile only with confirmed standstill and no active commands; apply a consistent revision to control and odometry, reinitialize encoder baselines without an artificial pose jump. Unqualified profiles are unavailable. Record the revision in metadata. Wheel parameters are in chapter 10.

Proposed distance policy (12.P1): interval points are referenced to the longitudinal coordinate relative to the entrance origin, not accumulated absolute path length. Turning in place, lateral displacement and reverse motion do not by themselves create a new progress point. Use an estimate with time, coordinate frame and validity; with slip do not treat encoders as exact position. MAN may use qualified odometry, while AUTO requires a suitable fused estimate. Reset is allowed only at standstill for the displayed count; do not reset the mission origin during an active program. Re-referencing requires explicit confirmation and retained history.

## 6. MAN and interval capture program

In MAN IDLE the operator performs authorized manual motion; automatic interval capture is absent. START activates the registered program, not a speed command. In MAN RUN the operator controls progress; on reaching the next point Robot Logic requests a stop and executes the cycle in section 7. Transfer of authority for stopping does not allow the operator to drive through capture.

Proposed policy (12.P1–P3): a positive spacing d in m is set in Settings for a new mission and fixed in its profile. The planned grid is built from the confirmed origin; the first set at the origin if it is within the inspection area and suitable for capture. Subsequent points have planned longitudinal coordinate s0 + k × d, where k is the sequence number, while actual position is recorded separately. Triggering accounts for estimated stopping distance, uncertainty and latency, not merely comparing the current number with a threshold. Acceptable deviation, choice of s0 and spacing are determined from frame overlap, geometry, speed and testing. If a point is overshot, do not create a false frame at its coordinate: mark the gap and let the operator complete it. A time interval is an original supplementary concept, not included in the baseline distance-based program; introduce it only after determining spatial coverage.

During reverse motion and course correction, do not reset the counter, create a new point every d meters of absolute path, or overwrite previously accepted frames. Return or repeat passes use existing incomplete points and an explicitly defined direction; new points outside the plan require an explicit Manifest update. If valid distance is lost, pause the interval program; manual test motion is possible only after separate permission. Do not count an incomplete point as successful.

After successful capture, manual motion permission returns when conditions are met; a nonzero gesture active before the stop is not replayed. The operator starts a new gesture and the program remains RUN. In ordinary PAUSE the proposal is a zero motion command without interval capture; for maneuvering, explicitly enter Detailed Inspection and request new authorized motion. This prevents silently passing inspection points while paused.

## 7. Inspection point cycle

The baseline expected set for a normal point is CAM01–CAM04, four full-resolution JPEGs; RAW/DNG optional. CAM05 is used for separate detailed frames or an explicitly planned slot. TABLET is identification, not part of the interval set.

| Stage | Transition condition / action |
|---|---|
| Approach (preparation only) | Navigation look-ahead geometry and local range feedback when available; prepare per-sector capture/light plan under chapter 08 ownership, without authorizing motion or exposure |
| Point due | Create or select Capture Point ID; check context, distance, sector geometry/validity, expected set and NVMe capacity |
| STOPPING | Request zero motion via SCH; inhibit old manual and automatic setpoints |
| STATIONARY | Confirm standstill from qualified feedback and allow required settling; do not capture when uncertain |
| LIGHTING / PREPARE | Apply and confirm permitted light; allow stabilization, prepare independent exposure and white balance for each camera |
| FOCUSING | Independent AF of each camera before every actual frame; do not report failure as successful focus |
| CAPTURING | Acquire full-resolution originals, in parallel where possible; standstill and stable lighting during exposure |
| SAVING | Associate capture-time metadata, durably store and verify integrity via Storage Service |
| VERIFY | Check expected slots, quality and actual spatial reference; update Manifest after confirmed write |
| CONTINUE / PAUSE | If conditions suffice, continue MAN or AUTO according to its rules; on incomplete set/failure, hold pause per 12.P3 |

Preparation, AF and capture are parallelized where possible; hardware shutter synchronization is not mandatory, but node time synchronization and association of each actual frame are mandatory. Do not substitute fictitious success for missing AF/lens-position support. Successful AF alone does not guarantee sharpness. Quality criteria (sharpness, exposure, banding, spatial overlap) are qualified on real surfaces and lighting. Do not automatically declare a frame accepted without the required check.

Adaptive lighting: per chapter 08, preliminary assessment of ROI brightness, over/underexposure with exposure time, gain and AE accounted for; smooth brightness correction of paired zones within limits. Approved 12.P4 (B.05.06): confirmed MAN gives the operator independent inspection brightness/CCT and inhibits adaptive writes. Confirmed AUTO gives pair brightness to Adaptive Lighting Manager, applies §08 FIXED/ADAPTIVE CCT policy and inhibits manual inspection adjustment; MID/FAR remain manually controllable in both modes subject to protection/exposure lock. Start from current applied values on ownership change; no restoration of old manual targets, no separate mode or deferred commands. Freeze applied lighting before final AF/exposure; do not change it until all camera exposures finish. Protective shutdown always takes priority; mark affected frames. MID/FAR are independent fixed-CCT logical groups, brightness/ON/OFF, no unintended activation when changing brightness; search lighting does not compete with inspection. PWM and driver details are in 08/13.

On transfer failure, first recover the existing original from persistent spool, do not create a new exposure. If recapture is necessary, use new Frame ID/Operation ID/attempt, new AF and actual metadata; do not modify an already stored original. Retries are bounded, count and deadlines TBD. Proposal 12.P3: after retries are exhausted, leave the point INCOMPLETE and program PAUSE until an explicit operator decision; do not conceal gaps by automatic progress. On STOP, E-STOP or pause, inhibit new exposures except for the operator PAUSE case under Complete Current Station below. Safely reconcile operations already started and preserve acquired materials where possible; motion protection does not wait for writes.

## 8. Detailed Inspection and transitions

| State / action | Result |
|---|---|
| IDLE + START | Admission check; MAN RUN or AUTO RUN according to selected mode |
| RUN + PAUSE | Stop progress immediately. No new stations. Apply Complete Current Station to an ongoing series, confirm standstill and pause. Mode locked until confirmed PAUSE |
| PAUSE + RESUME | Recheck admission, same Mission ID and plan; new gesture in MAN, newly authorized progress in AUTO |
| IDLE/RUN/PAUSE + FINISH | End program, confirm standstill, reconcile writes and close Mission on confirmation; protective STOP independent |
| IDLE or stationary PAUSE + change MAN/AUTO | Select mode after standstill; this is not START |
| IDLE + INSPECT | After permission, Detailed Inspection with reduced limit |
| MAN RUN + INSPECT | PAUSE capture program, stop and cancel old gestures; then new manual control with reduced limit |
| AUTO RUN + INSPECT | PAUSE autonomous motion and capture, confirmed standstill and explicit lease transfer to operator |
| PAUSE + INSPECT | Keep pause; only newly authorized manual control |
| HUD-03 CAPTURE | Confirm chassis/PTZ standstill, AF, full-resolution frame, durable commit; then HUD-04 |
| HUD-04 | No manual motion/PTZ. Supervised AUTO may continue from Archive in RUN per §20B. × returns to invoking view |
| HUD-03 × | Request HOME/minimum zoom and return to Main HUD; program remains PAUSE or IDLE |

HUD-03 hides the program bar; FINISH/RESUME are in HUD-02. × remains accessible on PTZ return failure, reports cause and retains applicable motion restrictions. Detailed Drive ceiling is 50% of ordinary operator Max Speed, Turn 50% of ordinary Max Turn Rate, Slide profile fraction of the reduced Drive limit; existing restrictions take precedence. See §20.E.

Mode change allowed in IDLE or confirmed stationary PAUSE, not during RUN or Detailed Inspection. Stay paused with same Mission ID/plan; explicit RESUME with new mode admission. Never replay traction/PTZ setpoints.

INSPECT preserves the plan, pose, direction, last fully committed panorama station and incomplete sets. Only verified complete sets recorded in the Manifest count. Retain gaps and originals. On explicit RESUME recheck admission and localization. Unknown position blocks continuation.

- MAN: report whether displacement skipped a required panorama station. Show unknown if coverage cannot be assessed. The operator decides how to reposition using a new gesture. No automatic return.
- AUTO: target the next required station in pass order after the last successfully completed station, including a partial station. With no completed station, start at the first required one. If already there, continue in place. Move only along a verified route, otherwise remain paused. Do not revisit a complete station as a resume target or skip ahead based on current position. If no target remains, apply the plan completion checks.

Detailed CAM05 frame: retain the actual UVC source (still if supported, otherwise frame from the maximum supported video mode), actual AF and metadata. Without confirmed registration, keep separate test material. Optical zoom; Pan/Tilt commands rate of angular change, release stops rotation, holding only within mechanically safe behavior. Do not disable holding if dangerous. On failure show reason, no false SAVED. Recapture from HUD-03 after leaving the clean Media Viewer. Applied MID/FAR are identical in both HUD windows. Exact limits/sensitivity and verification of UVC capabilities are in 06/07/20.E.

## 9. AUTO: progress and return

The intended automation uses isolated Navigation (ROS 2, Livox, IMU, odometry) and the existing traction control path. Do not preselect SLAM, a path planner or new sensors. Navigation provides valid pose and traversability estimates; Robot Logic requests actions, SCH/SSM authorize them, Motion executes. The operator retains course view, PAUSE, FINISH and access to INSPECT.

| Stage | Logic |
|---|---|
| Start / reference | Check AUTO admission, wheel profile, position at entrance or validated continuation, capture plan and return feasibility |
| Outbound | Progress along the surface within the permitted corridor; monitor clearance, direction, obstacles, estimate quality, speed and resources |
| Capture point | Execute the same cycle in section 7; continue only with confirmed readiness |
| End condition | Reach explicitly set boundary, confirmed narrowing or another agreed end-of-pass reason; stop before dangerous contact |
| Return assessment | Check return path suitability, localization, traction, energy and permissions; an unknown path is not considered safe |
| Return | Only with a qualified strategy and within the permitted corridor; recheck conditions throughout |
| Finish | Confirmed stop in a safe location, record pass/mission result, IDLE after program completion |

Proposed policy 12.P5: on obstacle or narrowing, do not proceed blindly; stop and classify the reason. Do not treat mere disappearance of LiDAR data as a free passage. Progress and return are constrained by actual stopping distance and uncertainty, not just measured distance to the wall. Automatic return is not the default response to every failure. If return is not demonstrated, hold protective state and inform the operator; MAN for retrieval only with sufficient view, traction and other permissions. Do not provide autonomous obstacle detours into unknown areas without qualification. In a baseline return pass, do not create duplicate interval points; completion follows an explicit plan of existing slots. Forward/reverse strategy, rear-space verification, path reference and clearances TBD; front LiDAR alone does not confirm safe reverse motion.

D02.A.03 (12.P6): loss of operator connection/lease in AUTO triggers protective stop and PAUSE, not autonomous return or unattended continuation. Link recovery does not initiate motion; explicit RESUME and renewed position/path checks are required. Without verified navigation, AUTO remains unavailable. Targets of 25 min for a typical inspection, 85 m link range, accuracy of 1 m per 100 m (acceptable 2 m per 100 m) and AUX of at least 1 h are README targets, not measured safety thresholds or a promise of autonomous operation.

**Complete Current Station** · On operator PAUSE or controller loss during an already started automatic series, finish remaining exposures at the same confirmed standstill if SSM permits, power and temperature allow, no critical fault exists and neither chassis nor PTZ must move. STOP, E-STOP and protection immediately inhibit further exposures. Preserve committed work, mark incomplete if interrupted. Unless superseded by STOP or protection, end in PAUSE without advancing or auto-resuming. [B.02.08](../Build_Development/01_Operator_HUD/ApplicationShell.md)

## 10. Manifest, completion and export

| Object | Requirement |
|---|---|
| Mission / pass / session | Stable Mission ID, separate passes and sessions, applied versions and end reason |
| Capture Point | Planned coordinate and expected slots, actual reference with validity, state and history |
| Frame | Camera ID, Frame ID, Operation ID, attempt, actual exposure time, source clock, pose/odometry where available, AF/exposure/light, calibration, versions, format/path/size/SHA-256 |
| Identification | TABLET, category, actual format/name, size/hash, object and associations; no invented pose or Camera ID |
| Completeness | Expected Capture Point × Camera, accepted frames and reasons for missing/failed/rejected/pending/unknown; N/A for unrequired slots |
| Commit | Originals, metadata, catalog and Manifest reconciled per 19.J; acknowledgment of network receipt is not durable save |

Distinguish end of motion/program from material completeness. STOP does not delete the mission or turn an interrupted inspection into a successful one. At normal termination check the expected plan, missing slots and pending writes; a completed pass may have an incomplete inspection. Do not assert full surface coverage merely from the number of images. Retain planned locations of absent frames, actual telemetry, reasons and attempts. Completion does not require immediate export. Confirmed termination and continuation do not erase history.

Continue Existing and Completeness allow selection of the original point/camera for manual completion. Verify location and orientation against the original reference and available estimate, not merely the previous distance. First recover available remote spool; a new exposure receives a new ID and does not replace the original. After storage and validation, update Manifest revision. Recapture can take multiple passes/sessions. AUTO travel to a selected missed point is an approved Navigation requirement; unavailable until qualified accuracy, route and safety.

All related CAM01–CAM05 and TABLET files belong to one export; shared identification photos may have multiple references without copies, and one ID is not duplicated in the package. Ethernet via USB3, external SSD or Wi-Fi per 19.J/20D; do not re-encode originals or route them through the tablet. VERIFIED requires hash and revision completeness checks and acknowledgment of durable save by the receiver. On repeat export, send new/missing materials and current Manifest. An old receipt does not verify a new frame. Delete only by explicit command after VERIFIED for the relevant material and all dependent unexported inspections; never automatically delete originals. SQLite, metadata, history and receipts persist over the robot service life. Stitching is offboard; continuous video and point clouds are not stored by default. Details are in 03, 19.J, 20A and 20D.

## 11. Failures, protective reactions and shutdown

| Event | Program reaction |
|---|---|
| E-STOP / NC open | P0 latched inhibit, traction STOP request, inhibit new captures and PTZ, protective indication/light when permitted; not poweroff |
| Loss of Pi, CAN, Motion or uncontrolled motion | Inhibit normal motion, available local/lower-layer reaction; do not consider stop confirmed without feedback |
| Loss of controller or lease | Stop, clear manual inputs, PAUSE active mission or retain IDLE. No replay on reconnect |
| Course video frozen or lost | Mark frame invalid. Pause AUTO. Preserve authorized manual return under direct sight of robot and path. Stop without sufficient view. No bypass of control lease, mode or protection checks. No automatic resume. |
| Invalid distance / pose / clearance | Pause dependent program; no blind return, manual mode only with permissions |
| AF, lighting, camera, transfer failure | Bounded retry or spool recovery, then incomplete slot and pause per 12.P3 |
| Insufficient capacity / NVMe failure | Inhibit new captures when reserve is insufficient, retain pending materials; restrict mission, no automatic deletion |
| YBMS one channel / low DJI or AUX reserve | Warning and limits per SSM; request replacement when hot swap permitted; assess safe completion/return feasibility |
| Dangerous power, critical heat | Stop normal operation, autonomous electrical protections independent of software; available reaction per 16 |
| ESP32 / PTZ failure | Inhibit dependent functions; local safe state, hold PTZ if disabling is dangerous |
| CPU/RAM/I/O overload | SRM limits secondary workloads; protection and critical writes must not starve |
| YAS / diagnostic field failure | Explicit degradation/N/A; do not inhibit independent functions solely for missing noncritical telemetry |

Do not develop additional hardware traction inhibit; E-STOP is one NC input on Pi 5 GPIO, a software reaction, STOP on Pi/CAN failure is not guaranteed. DJI and AUX are galvanically separated; shutting down AUX does not disconnect traction. Until DJI behavior and physical retrieval are verified, protected bench only. Do not treat a software watchdog, STOP ACK or zero setpoint as independent protection or evidence of standstill.

Recovery: remove cause, obtain valid data, check readiness/configuration and explicitly authorize operation. A06.1 terminal priority/lease may be restored automatically after verified synchronization under [CommandControl §03](../Build_Development/01_Operator_HUD/CommandControl.md); this never authorizes motion or program RESUME. Releasing E-STOP does not clear all inhibits. Old leases/setpoints are invalidated; automatic continuation after failure, reboot or link recovery is prohibited. Multiple failures combine their restrictions; acknowledging a notification does not remove a physical failure. Publish STALE/OFFLINE on loss of freshness, unsupported as N/A; source, time, units and validity are mandatory. Operator gets actual status, short reason and required actions; YAS/logging do not delay protection.

Evacuation uses one explicit operator activation. Pause and checkpoint the mission, confirm stop, align course camera, set retrieval lighting and inhibit traction before wheel release. No second rope prompt. Independent retrieval remains required. Compliant hold, slope behavior and loss of power/CAN require protected bench verification.

Normal shutdown only via HUD Shutdown Robot or the native Pi 5 power button. Both requests initiate 19.L: inhibit new operations, revoke motion, stop and check, complete/record pending writes, put peripherals in safe state, orderly shutdown of Pi Zero and Pi 5. HALTED does not mean AUX power removed; the operator manually removes power when needed. Do not design external POWER/J2, hardware Shutdown ACK, latching supply or automatic AUX removal. Hot swap with stable power is not shutdown. Warn of low energy reserve; normal shutdown is requested by the operator. Autonomous electrical protection is separate and does not wait for Linux. Do not consider link loss proof of completed shutdown.

## 12. Proposals for confirmation and open parameters

Approved P4 and P6 are excepted. The following are proposed concretizations of previously open rules. They do not change the hardware architecture, HUD or interfaces. Until confirmed by the owner, do not treat them as approved policy or implement hazardous motion on their basis.

| ID | Proposed decision | Reason |
|---|---|---|
| P1 | Distance grid from reference, first set within initial inspection area, reverse/lateral motion/turning do not increment point number; no time trigger in baseline | Preserve spatial coverage and prevent duplicates |
| P2 | MAN PAUSE means stop; move via explicit Detailed Inspection, new gesture after each interval | Prevent unnoticed progress and replay of old command |
| P3 | After bounded retries and transfer recovery, PAUSE with INCOMPLETE; continuation with a gap only by explicit decision and recording in Manifest | Preserve evidence of insufficient coverage |
| P4 | Approved in B.05.06: MAN manual, AUTO adaptive pair brightness with §08 CCT policy; MID/FAR manual; no separate mode | Prevent competing setpoints and artifacts; verification pending |
| P5 | At boundary/narrowing AUTO stops and assesses return path; return only under verified conditions, no arbitrary detour; baseline return without duplicate points | Do not treat an unknown path as safe |
| P6 | Approved in D02.A.03, excluded from open proposals | Protective stop and PAUSE on controller loss. Verification pending |

| Parameters TBD | How determined |
|---|---|
| Spacing d, s0, coordinate tolerance and overlap | Capture of actual walls, GSD/sharpness/optics and geometry; coverage validation |
| Standstill confirmation, settling, stopping distance | Traction and camera bench with actual load, slip, acceptable delays |
| Speed, acceleration, turn, clearance, PTZ limits | Geometry, Wheel Profile, braking, visibility, navigation, safe corridor |
| AUTO / return algorithm, direction, localization | SubS03 integration, tests in safe geometry, verification of front/rear space |
| Lease, heartbeat, TTL, freshness, timeout | Measured worst-case delays and allowable travel before stop, fault tests |
| AF, exposure, light stability, quality and retry | Camera bench, real surfaces, duration and throughput measurements |
| DJI/AUX/NVMe reserves and low-battery reaction | Measure pass and return energy, spool, peak write, safe completion |
| Contract schemas and versions, plan persistence | Existing Registry/YCL/SQLite per chapter 19; no new DB or service by default |

Numeric settings come from validated Hardware/Calibration/Safety/Operation profiles. Settings applies only permitted parameters and revisions via SCH; do not silently change spacing, reference, identification or wheel profile during an active program. Do not use demonstration HUD values as safety configuration.

## 13. Integration tests and acceptance criteria

Use the existing SubS sequence of chapter 18 as real hardware becomes available. The following are verifiable requirements, not test results. A separate simulation environment or CI/CD is not mandatory.

| Test | Criterion |
|---|---|
| Boot / reconnect / watchdog | No nonzero motion or repeated START before new authorization; reconcile unfinished materials |
| Lease / SCH | Expired command rejected, P0/P1 delivered when ordinary queue is loaded, two owners cannot control the same traction |
| MAN gesture | Neutral on touch, axis release, loss of focus/link; no jump when slider geometry changes |
| Wheel Profile | Consistent control and odometry for all qualified sets; lateral prohibited for Skid Steering independently of HUD |
| Distance / reversal | Test forward, reverse, turning, lateral motion, slip, Reset, overshoot and reference recovery; no false points |
| Capture cycle | Confirmed standstill, stable light, AF for every frame, four originals and exposure-time metadata |
| Partial capture / stop | One channel failure, storage/transfer fail, STOP/PAUSE/E-STOP at every stage; no false complete, retain already acquired originals |
| Lighting | Manual/adaptive ownership, eight zones, unchanged unselected targets, no banding within qualified range |
| Detailed Inspection | MAN/AUTO → PAUSE → INSPECT → CAPTURE → Media Viewer → Main HUD; no old gesture, explicit RESUME only |
| AUTO / return | Only after qualification: detect narrowing, obstacle, invalid pose, link and energy loss; confirmed stop and safe path |
| Archive / export | Incomplete points, repeat pass, common TABLET export, SHA-256, new Manifest revision, deletion only VERIFIED and on command |
| Safety / power | E-STOP, CAN/Pi loss, low reserves, hot swap, shutdown by both normal commands; no automatic restart, verified retrieval |

Record conditions, hardware/software versions, applied configurations, raw observations and results. Do not assert that all functions are available before they are verified. Initial practical implementation is normal MAN and a reliable capture set, then AUTO after navigation and protection qualification. If stopping or retrieval inside a blade cannot be assured, operation there is not permitted regardless of readiness of other functions.

Related chapters: [01 — Chassis](01_Chassis.md), [03 — Storage](03_Storage.md), [05 — Inspection Cameras](05_Inspection_Cameras.md), [06 — Course and Zoom Camera](06_Course_and_Zoom_Camera.md), [07 — Pan-Tilt](07_Pan_Tilt.md), [08 — Inspection Lighting](08_Inspection_Lighting.md), [09 — LiDAR](09_LiDAR.md), [10 — IMU and Odometry](10_IMU_and_Odometry.md), [14 — Power System](14_Power_System.md), [15 — Battery Management](15_Battery_Management_System.md), [16 — Safety and Diagnostics](16_Safety_and_Diagnostics.md), [18 — System Integration](18_System_Integration.md), [19 — Software Architecture](19_Software_Architecture.md), [20 — Operator HUD](20_Operator_HUD.md), [20A — Inspection Setup](20A_Inspection_Setup.md), [20B — System Status](20B_System_Status.md), [20C — Startup and Connection](20C_Startup_Connection.md), [20D — Inspection Archive](20D_Inspection_Archive.md), [20E — Settings](20E_Settings.md).

[Mission Lifecycle](../Build_Development/01_Operator_HUD/MissionLifecycle.md) is the final D02.B policy.
