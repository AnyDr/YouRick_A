# 20 — Operator HUD

[Русский](../ru/20_Operator_HUD.md) · English

> YORIK-A · Rev. 1.1 · 08.12.2026 · Web HUD: graphics platform, Main HUD (HUD-02), Detailed Inspection (HUD-03) and Photo Viewer (HUD-04). Vector mockups are layout specifications, not a working application or hardware test result.

## 20.A — Graphics platform

### A.1. Purpose and architecture

Operator HUD is YORIK-A's own local browser application (SubS06). The interface is intended for controlling motion, inspection programs, cameras and lighting, viewing images and diagnostics. The main working mode is full-screen first-person video with minimal overlays (Video First). The terminal does not execute motion, mission, safety, photography or original storage algorithms.

| Component | Implementation |
|---|---|
| Environment | VS Code on Windows; Remote SSH on Pi 5 as needed |
| Language and UI | TypeScript, React |
| Build | Vite; the robot serves compiled static files, without mandatory Node.js/Vite runtime |
| Graphics | HTML/CSS, SVG for icons, instruments and overlays |
| Icons | Lucide and custom SVG if necessary |
| Layout editing | Interact.js: moving, resizing, snapping and constraints |
| Charts | ECharts when actually needed, not a mandatory Main HUD dependency |
| Configuration | JSON, versioned HUD profiles on Pi 5 |
| Repository | Git, commits and push to GitHub within common YORIK-A repository |
| Terminals | iPad mini 5 / Safari for development; Samsung Galaxy Tab Active for operation (model TBD); desktop browser |

Pi 5 provides Web Backend, HUD files and a separate video stream. The terminal browser renders HTML/CSS/SVG. Web Backend passes requests to SCH and receives displayed data from SDH. Local Wi-Fi, HTTPS/WSS, authentication and exclusive Control Lease according to chapter 19. Internet and cloud services are not required for operation. Codec and video transport are selected during actual integration; Vite development server is not used as the regular robot server.

Tool references: [React](https://react.dev/), [TypeScript](https://www.typescriptlang.org/), [Vite](https://vite.dev/), [Interact.js](https://interactjs.io/), [Lucide](https://lucide.dev/). Specific versions are fixed during development after browser compatibility checks.

### A.2. Customization

Graphic elements are implemented as reusable React components: Indicator, Button, Slider, Joystick, Numeric Value, Video, Crosshair, Popup and others as needed. Component type determines supported properties; an instance receives placement, parameters and bindings from configuration. The interface is not tied to an existing ROS dashboard and requires no separate Android/iPadOS development.

Configurable properties: coordinates, size, layer, color, transparency, background, border, icon, label, units, font size, state display rules, allowed actions and data source. Settings are stored on Pi 5 and can be saved, copied, imported and exported. A reference profile is supplied with the application. Separate layouts are allowed for different terminal aspect ratios. Working controls must not shrink to a size unsuitable for finger operation.

Use registered screens and widgets with anchors. [D02.A](../Build_Development/01_Operator_HUD/Overview.md) governs HUD behavior where earlier SVGs differ. Integration checks are pending. For visual rules and dimensions see [D02.B.01](../Build_Development/01_Operator_HUD/DesignSystem.md).

Only Developer may edit after confirmed standstill in IDLE or PAUSE (§20F). In Operation Mode, elements perform normal actions. In Edit Mode, layout and properties may be changed, while real control actions of editable elements are blocked; entering editing must not leave active motion or an autonomous program uncontrolled. Data binding uses SDH Data Registry, actions use SCH Command Registry and settings use Configuration Registry. Arbitrary scripts, direct hardware commands, bypassing protections and creating new algorithms in the editor are not envisaged. Critical messages and access to terminating the active program/protective state cannot be hidden or reassigned by arbitrary configuration. Editor details are described in HUD-08.

Implementation: first a working HUD with standard components and JSON layout, then visual editing as needed. Do not develop a universal website builder, separate simulation environment or digital twin.

## 20.B — View structure

| ID | Name | Purpose |
|---|---|---|
| HUD-01 | Inspection Setup | Object registration; displayed before Main HUD on initial connection |
| HUD-02 | Main HUD | Primary FPV screen; motion, inspection start, course camera and lighting |
| HUD-03 | Detailed Inspection | Main HUD working mode with extended PTZ, zoom, lighting and capture |
| HUD-04 | Photo Viewer | Original image, return to invoking view (§20.F) |
| HUD-05 | System Status | Subsystem diagnostics, access from status tray and menu |
| HUD-06 | Inspection Archive | Archive, completeness, search, repeat capture, export |
| HUD-07 | Settings | Robot and terminal settings; subsystem tabs |
| HUD-08 | HUD Editor (Developer) | Visual interface customization |

Six standalone screens, one working mode and one viewing window. The specification of working views HUD-02, HUD-03 and HUD-04 follows below; other views describe navigation boundaries and are detailed separately. Help can be a simple local instruction. Camera, lighting, traction and communication settings do not require separate full-screen applications.

The first controlling Operator enters HUD-01. Acknowledged omissions per §20A allow MAN and AUTO subject to valid mission registration and operational checks. Test images are not mixed with the regular inspection archive. Brief reconnect does not create a new mission or reset already entered data. After reconnection, control resumes only after checking state and obtaining a valid lease.

## 20.C — HUD-02 Main HUD

### C.1. Appearance

![Main HUD — IDLE](../assets/20_HUD_assets/20_01_Main_IDLE.svg)

**Fig. 20.1.** Main screen, program not started. All numeric readings in figures are illustrative. The background simulates a camera image and is replaced by the actual video stream.

Landscape orientation. Mockup reference viewport is 800 × 600 logical units (4:3), not the tablet's physical resolution. Layout scales relative to the available viewport; video retains its own aspect ratio without geometric distortion. The visible image area and actual optical axis must be considered for crosshair placement; with crop/letterbox, do not use the center of the whole window as an unverified image center.

| Area | Elements |
|---|---|
| Top status tray | Wi-Fi, DJI, A, B, SYS, Current Activity, CAM, MEM, Audio, Menu |
| Upper left below tray | LIGHT, MAN/AUTO, IDLE/RUN/PAUSE, START/STOP, PAUSE/RESUME |
| Upper right | Brief object identification |
| Center | Live video, thin axes and crosshair |
| Left | Motion Joystick (Drive + Turn) |
| Right | INSPECT, PTZ joystick and separate horizontal Slide at bottom right for Mecanum |
| Bottom center | Translucent readouts for Distance, Max Speed and Actual Speed |

Status tray in the mockup is 25 of 600 units high, approximately 4.2% of screen. Outside the tray, transparent/translucent borders and backgrounds, without a permanent wide sidebar or massive bottom strip. Large elements are motion controls and clearly readable distance; other buttons and labels are compact. A visually small icon may have a larger invisible touch area. Contrast over video is provided by a soft shadow/backing as needed. Mockup dimensions and specific shades are not rigid physical parameters.

### C.2. Top Status Tray

All indicators are based on actual SDH data and communication state, not local values assigned upon button press. Icons are clickable and open a compact summary and, if necessary, navigation to HUD-05. Devices of the same kind have brief readable labels.

| Icon | Display / functionality | On press |
|---|---|---|
| Wi-Fi | Recognizable Wi-Fi symbol and 0–100% link quality, dynamic color | SSID, RSSI in dBm, band/channel, link bitrate, RTT/loss and video parameters if measured |
| DJI Battery | Percentage inside battery outline, DJI label; traction battery | Charge, voltage, current, temperature and status when available from original system |
| Battery A | Percentage inside outline, A label; Makita LXT slot A | Charge, voltage, current, temperature, presence, protection and diagnostic communication via YBMS |
| Battery B | Same as A, independent slot B | Same as A |
| SYS / Current Activity | Persistent triangle and current activity whenever tray is visible | Open HUD-05 Events with causes and affected functions |
| Camera | Recognizable camera outline with lens, availability counter, e.g. 5/5 | Camera list, active camera, AF/capture readiness, video stream state, available resolution/FPS/zoom |
| MEM | OK inside symbol, MEM beside it; storage/save status | Free/total space, queue, last commit, write errors and pending export |
| Audio | Speaker with 1–3 arcs according to volume; crossed out in Mute | Volume, Mute, YAS voice notification mode |
| Menu | Three horizontal lines | Setup, System Status, Archive, Settings, HUD Editor (Developer), Help; normal Shutdown Robot with confirmation |

SYS summarizes SSM. Green OK requires fresh valid data and no active faults. Yellow ! means warning or degradation, red ! critical, gray ? unknown. Never mask an active critical restriction. New alerts pulse gently, acknowledged alerts stay steady. Escalation restarts pulse and sound. Orange stays local to Wi-Fi/battery. Show critical restrictions and E-STOP explicitly even in full screen.

Initial visual scale for Wi-Fi: green 80–100%, yellow 50–79%, orange 25–49%, red 0–24% while the link is still valid; gray for SIGNAL LOST or unavailable measurements. These are display thresholds, not motion permission thresholds. Conversion of measured RSSI/link quality to percentages and indicator availability are verified on hardware. Do not confuse link rate with actual throughput or quality percentage with delivery probability. Battery charge limits and protection thresholds come from YBMS/DJI and SSM, not HUD styling. If SOC is unavailable, show `—`, not a fictitious percentage. Battery absence differs from data loss.

CAM is green if required cameras are ready and corresponding data current; yellow for degradation/partial unavailability; red for failure of required function; gray for SIGNAL LOST. Camera readiness is not proof of each frame being saved. MEM OK means normal storage is available, not presence of a specific saved file. AF, capture and storage errors are reported as separate events with cause. No separate permanent interval capture icon.

On communication loss or stale values, do not leave a green icon and present last-known data as current. Last known values are allowed in details with age/invalidity flag. The audio icon reflects actual YAS setting; muting audio does not alter safety logic.

### C.3. Inspection modes and program

![Main HUD — RUN](../assets/20_HUD_assets/20_02_Main_RUN.svg)

**Fig. 20.2.** Program running: START is replaced by STOP, PAUSE appears.

![Main HUD — PAUSE](../assets/20_HUD_assets/20_03_Main_PAUSE.svg)

**Fig. 20.3.** Program paused: PAUSE is replaced by RESUME.

| Element | Function |
|---|---|
| MAN / AUTO | New Mission defaults to MAN. Continue Existing restores the saved mode. Reconnect reflects the confirmed mode without automatic motion. Selection never starts the program. |
| IDLE / RUN / PAUSE | Read-only [two-line indicator](../Build_Development/01_Operator_HUD/MainHUD.md) beside MAN/AUTO. Show confirmed state above operation, pending transition or pause reason. Use UNKNOWN with a reason if state is unreliable. |
| START (IDLE) | MAN: start inspection program with manual control and automatic photography at specified distance interval; AUTO: start full automatic cycle |
| STOP (RUN or PAUSE) | Request termination of program and its motion; prevent further exposures and retain the open Mission. After confirmed termination — START, PAUSE hidden |
| PAUSE (RUN) | Request program pause; after confirmation — RESUME. Finish an existing series only under §21 Complete Current Station conditions. STOP overrides completion |
| RESUME (PAUSE) | Continue same program after permission checks, without creating new mission |

Hold any Mission Control Bar command within its original target until the progress outline completes. Program STOP has no additional delay after activation. Protective actions remain independent of this gesture.

For a blocked action show the primary inhibit and count of further reasons on tap, without starting a hold. List all reasons in Events. SSM may lift a temporary limit. A paused program still requires explicit RESUME and renewed admission under §21.

| Current state | Mode selector | Primary button | Secondary button |
|---|---|---|---|
| IDLE | Operator with control link and confirmed standstill on Main HUD | START subject to admission | Hidden |
| RUN | Locked | STOP | PAUSE |
| PAUSE | Locked | STOP | RESUME |

Lock AUTO if unsupported. Temporary unavailability permits selection but blocks START. Show the reason on tap. In AUTO keep manual traction controls visible but disabled where fitted, with PTZ subject to its limits.

START refers to the inspection program, not robot power or initial permission for manual testing. In MAN, motion is commanded by the operator; photographs from the four fixed cameras are taken according to the inspection algorithm after stopping, with independent autofocus before each image. Interval, stop sequence, reverse and slip behavior, completion of current set and resumption are defined in Robot Logic. AUTO is not simulated if corresponding capabilities are not implemented/ready. Full inspection START requires registered object and readiness of necessary subsystems; manual testing with incomplete registration does not imply authorization for normal mission.

STOP is available in both active states. There is no additional permanent software STOP button on Main HUD. Program STOP does not replace the physical E-STOP button connected to Pi. Both paths depend on the functioning traction control. On request to terminate motion, active manual commands are zeroed; a new manual request is possible only with valid lease and SCH permission. PAUSE stops AUTO progress and clears manual setpoints. HUD-03 allows fresh restricted manual commands after confirmed standstill. RESUME requires explicit action and renewed checks.

Transitions follow confirmed state of the program owner. Pending response, the button shows waiting or blocks repeated sending; STOP is not blocked by pending ordinary commands. Error/timeout is displayed as indeterminate state with refresh via SDH, not fictitious RUN/IDLE. Failure, lease loss, stale video or protective restriction must not be masked by changing color to green. Automatic repetition of old START/RESUME command after reconnect is prohibited.

### C.4. Video and navigation

| Element | Function and changes |
|---|---|
| Live video | CAM05 course stream outside SDH/JSON. [Contain + Adaptive HUD](../Build_Development/01_Operator_HUD/MainHUD.md) preserves the full frame and uses spare bands for overlays. Video accepts no camera gestures. INSPECT opens HUD-03 without a separate HUD-02 full-screen mode. |
| Crosshair | Thin translucent vertical/horizontal axes and central crosshair; visibility and appearance configurable |
| Object ID | Wind Farm · Turbine Number above Blade Position / Chamber. [Object ID](../Build_Development/01_Operator_HUD/MainHUD.md) uses a grey border for noncritical omissions only, yellow for critical gaps and no status border when complete. Tap for full details, photo counts and permitted access to HUD-01. Show UNREGISTERED or TEST as applicable. |
| INSPECT | Hold with animated progress to enter HUD-03. Preserve context without a snapshot per [HUD-02](../Build_Development/01_Operator_HUD/MainHUD.md). |

Course and detailed functions use the same PTZ camera. A separate NAV CAM button on Main HUD is not needed. Return to course mode occurs within Detailed Inspection; HOME in Course PTZ restores initial orientation without switching physical device. On entering Detailed Inspection, permitted motion is restricted to low speed if allowed by current mode and protections; old control gesture is not carried to new screen. Transition must not silently change Control Lease ownership between operator and automation. Entering from active MAN or AUTO pauses the program with confirmed stopping of autonomous motion and transfer of permitted manual control according to 20.E. On exit, the program remains paused.

Crosshair marks the calibrated camera axis. Display measured Pan/Tilt deviations beside HOME. Hide at confirmed HOME and show PTZ ? if feedback is missing or stale. HUD-02 has no motion direction indicator. Defer clearance guides to Navigation/LiDAR.

Keep the camera count separate from the stream status border. Show numeric video latency on Main HUD only above the provisional 200 ms target. See [HUD-02](../Build_Development/01_Operator_HUD/MainHUD.md) for display bands and Camera popup diagnostics.

Mark VIDEO FROZEN / VIDEO LOST explicitly. Show the invalid last frame dimmed in grayscale without the reticle. Offer Retry Video after failed automatic recovery. Cancel current manual chassis gestures once per confirmed video outage. CAM05 loss alone does not lock a fresh authorized manual return gesture under direct sight of robot and path. AUTO pauses. Control loss and independent protections remain governed by §21. Verify detection thresholds in tests.

### C.5. Motion controls

![Motion Slider — compact / precision](../assets/20_HUD_assets/20_07_Motion_Slider.svg)

**Fig. 20.4.** Compact slider and expanded working range on touch. Only Slide retains a slider for HUD-02 motion.

| Element | Geometry | Control |
|---|---|---|
| Turn | Left Motion Joystick, horizontal axis | Yaw |
| Slide | Bottom-right horizontal slider. Touch the central grip to establish neutral. Ignore vertical displacement. | Chassis-relative lateral motion for Mecanum, independent of reverse and PTZ. Per-profile speed fraction per §21. |
| Drive | Vertical axis of the same Motion Joystick | Forward and reverse |

Each control is proportional, normalized range −100…+100%, neutral at center. An inactive element is compact. On direct touch, the slider expands, increasing effective finger travel and decreasing sensitivity per unit of travel. A nonlinear response near center is allowed after practical tuning; full travel retains the full requested range. Touch, animation, expansion and geometry changes must not cause command jumps or unintended motion: start at neutral, reference the gesture origin, do not interpret an accidental edge touch as full travel. Use browser pointer capture if necessary; verify support and touch behavior on target terminals.

| Event | Response |
|---|---|
| Pointer down | Motion Joystick starts at zero. The rest anchor is fixed. The first valid contact sets both ring centre and neutral for the entire gesture. |
| Axis dead zones | Drive and Turn independently command zero up to and including their own thresholds. Scale remaining travel continuously from zero. See [HUD-02](../Build_Development/01_Operator_HUD/MainHUD.md) for tuning and diagnostics. |
| Drive + Turn | Normalize the pair to the unit disc after independent dead zones and before Expo. Automotive Steering reverses yaw for the same steering input in reverse. Pivot turns available at neutral Drive. Independent Max Turn Rate in Developer Settings. |
| Adjustable Expo | Independent linear/cubic blend for Drive, Turn and Slide after applicable dead zones. Max Speed scales Drive after shaping. No HUD time smoothing. |
| Pointer move | Update normalized setpoint within permitted range |
| Hold | Periodically transmit current setpoint only while gesture and lease are valid |
| Pointer up / cancel / lost capture | Immediately zero affected axes and send zero without waiting for periodic transmission; preserve independent permitted gestures |
| Gesture or focus loss / navigation | Clear manual inputs. For controller background or lock apply §20B protective stop |
| Link loss / lease expiration | Server and execution watchdogs terminate expired setpoint independently of browser zero delivery |

Concurrent permitted gestures combine into a latest-value vector of longitudinal, lateral and angular velocities. Releasing one element zeros all axes owned by that gesture; it must not cancel other valid gestures without a protective reason. Actual coordinate transformation, overall velocity normalization, wheel limits, acceleration and angular velocity are handled on the motion side. With a non-Mecanum profile, Slide is hidden; backend/SCH and execution layer prohibit lateral motion regardless of element visibility. Motion controls do not take over manual control during AUTO without explicit permission and control transfer according to Robot Logic.

Control feedback uses the [approved visual states](../Build_Development/01_Operator_HUD/MainHUD.md#8--control-feedback--approved). The grip tracks finger displacement, not measured motion. A brief cyan perimeter glow after confirmed renewed admission signals fresh input availability, not motion. No sound or vibration.

Each control keeps its first pointer. Crossing another target or releasing the first pointer never transfers ownership. Allow Motion Joystick, Slide and PTZ together. Unobstructed nonmodal lighting and information overlays preserve active gestures. See [HUD-02](../Build_Development/01_Operator_HUD/MainHUD.md) for Multi-Touch requirements.

Expanded elements must not obscure STOP of an active program or cause accidental control of an adjacent axis. Opening a modal settings window terminates active motion gestures; PTZ Correction is a nonmodal working overlay designed for concurrent permitted course and camera control. Browser events do not replace watchdogs on Pi and execution layer. Motion commands do not accumulate in FIFO; they have seq/TTL and current session/lease according to chapter 19.

### C.6. Distance and speed

![Max Speed picker](../assets/20_HUD_assets/20_05_Max_Speed.svg)

**Fig. 20.5.** Translucent speed limit selection window; figures are illustrative.

| Element | Function |
|---|---|
| Distance | One widget in metres. Large Blade Station shows estimated distance from the root. Small Start Offset shows the initial reference. Travelled Distance is optional if space permits. |
| Start Offset | Tap Distance to expand the editor like Max Speed. At confirmed standstill before START set the initial reference, including 0 m. Apply confirms. Tap outside or Cancel to collapse without changing it. |
| Max Speed | Current applied user limit in m/s; press opens translucent picker |
| Actual Speed | Actual instantaneous speed in m/s from current telemetry/motion estimate. If no valid measurement, unavailable; do not substitute target value |
| Speed picker | Numeric scrolling wheel, step 0.25 m/s; APPLY submits request, ×/Cancel closes without change |

Normalized Drive command `u ∈ [−1, +1]`. Nominal longitudinal setpoint: `v_x_target = u × V_max`. For example, at 100% and Max Speed 0.50 m/s the target speed is +0.50 m/s; at −100%, −0.50 m/s; at 50%, +0.25 m/s. This does not guarantee actual speed: load, slip, traction limits, resultant vector, navigation and SSM can reduce the achievable value. Actual Speed displays actual estimate, not slider position. Motion direction and speed magnitude are distinct; selected source of actual estimate and accuracy are refined during integration.

Numeric range of interface mockup: 0.25…15.00 m/s in 0.25 m/s steps (60 positions). **15.00 m/s is solely the preliminary mockup upper limit, not a permitted chassis speed**; it corresponds to 54 km/h. The actual picker receives the safe range from the active profile/SCH. Do not permit an unproven limit before measurements; UI cannot increase a hardware or protective limit. If the validated permitted range requires a step smaller than 0.25 m/s, this is a separate decision during hardware platform tuning. Detailed Inspection, angular motion and PTZ speed limits are refined separately. Before APPLY the limit remains unchanged; after APPLY display applied value from feedback, not merely local selection. Changing the limit does not resume previously terminated motion.

Blade Station = Start Offset + signed longitudinal displacement from the start. Travel towards the tip increases the value, return towards the root decreases it. Accumulated path is separate. Lock the reference at START and preserve it on continuation. Do not shift local odometry, capture spacing or historical coordinates. Mark invalid localization explicitly. Verify Mission ID, Capture Point ID and actual reference for recapture.

### C.7. Course PTZ Correction

![Course PTZ joystick](../assets/20_HUD_assets/20_04_Course_PTZ.svg)

**Fig. 20.6.** Historical PTZ sketch. The current [HUD-02 touch layout](../Build_Development/01_Operator_HUD/HUD02_Touch.svg) supersedes the close button.

| Element | Function and states |
|---|---|
| PTZ Ball | Translucent white ball with thin X/Y arrows. Touch adds a thin translucent ring without fill, as on Motion Joystick. |
| Joystick X | Proportional horizontal Pan correction speed |
| Joystick Y | Proportional vertical Tilt correction speed |
| Neutral | Release terminates rotation on both axes; graphical lever returns to center, camera retains achieved angles |
| HOME | Explicit return to configured course position; does not switch camera or change robot position |

Motion and PTZ each zero both command axes immediately on release. Only the ring hides after a short delay. A new touch cancels that pending visual change and starts at neutral.

The joystick permits simultaneous correction of both axes during motion within permitted course range. This is a PTZ rate setpoint, not an absolute position based on finger coordinates. Start at neutral on touch; terminate rotation on release, cancellation or lost capture. Angles, Pan/Tilt speed limits, HOME tolerances, Soft Limits and mechanical limits are determined after assembly and calibration. PTZ orientation does not by itself restrict chassis speed; retain Max Speed, the separate reduced Detailed Inspection speed and independent protections. If telemetry is unavailable, do not invent actual angle. Holding a command at a mechanical limit must not continue movement beyond it. HOME return is executed by Device Service through SCH; result is displayed from feedback. The command must not cause unexpected camera rotation on reconnect. [B.05.05 Course PTZ Control](../Build_Development/01_Operator_HUD/MainHUD.md#05--course-ptz-control--approved-77) defines independent input profiles, zoom-dependent Precision Mode, directional limit feedback, hold-to-HOME with separate return rate and interruption by a fresh PTZ touch, and actual position indication and fault handling.

### C.8. Lighting Control

![Light Control — transverse camera and light array](../assets/20_HUD_assets/20_06_Light_Control.svg)

**Fig. 20.7.** Lighting popup over Main HUD. Chassis viewed from above (FRONT at top); transverse inspection assembly of four CM3 and eight CCT zones is positioned at 90° to longitudinal axis. Schematic representation, not an assembly drawing. CM3 optical axes face radially outward from transverse arc according to the camera chapter; top view does not show actual lens elevation angles.

LIGHT is a compact lamp icon at upper left below status tray. Lighting is not part of the permanent top tray. Press opens a translucent window with robot view, CAM01–CAM04 diagram, eight zones Z1–Z8, four PTZ light elements and controls. Zone-to-physical-output mapping is stored in Hardware Profile; the diagram shows logical pairs and does not assign new ESP32-S3 pins. Groups and cameras are rotated together, retaining their relative placement.

| Element | Function |
|---|---|
| CAM01–CAM04 cameras | Schematic indication of fixed inspection camera placement; not capture buttons |
| Light groups Z1…Z8 | Eight independent CCT zones (two WW/CW channels per zone), two beside each camera |
| Zone check mark | Includes/excludes zone from current editing group; does not switch light on or off |
| Select all | Select all eight zones; current parameters unchanged |
| Clear selection | Deselect all; lighting parameters unchanged, common sliders disabled |
| Color temperature | Common CCT slider in K, changes only selected zones |
| Brightness | Common brightness slider in %, changes only selected zones |
| PTZ / Search light | Two independent MID and FAR groups, fixed CCT; separate ON/OFF and brightness |
| × / Close | Close window without changing selected lighting parameters or switching light off |

Basic principle: a check mark determines the scope of the next change, not the power state. When changing CCT, retain brightness of each selected zone; when changing brightness, retain CCT of each zone. Unselected zones retain both values. Selecting a zone, Select all and Clear selection do not themselves generate PWM change commands. Brightness 0% switches corresponding zone off logically without erasing requested CCT. If selected zones have different values, corresponding parameter displays MIXED; no unification before an actual gesture. If no zones selected, value `—` and disabled. Manual adjustment sets an absolute value for selected zones rather than adding relative offset.

Initial CCT range 2700–6500 K for the contemplated COB CCT strip, brightness 0–100%. Demonstration steps of 100 K and 5% do not establish mandatory hardware precision. Actual permitted ranges, increments, warm/cool channel calibration, total power limits and thermal protection are defined by peripheral subsystem. HUD does not directly control 16 PWM outputs. Color of illustrative strip reflects requested CCT, intensity reflects brightness; if zone unavailable or failed, show state rather than a supposedly functioning light. If necessary, current numeric value of an individual zone is displayed by selecting only that zone or in details; do not occupy permanent Main HUD space with a separate table.

Light commands go through SCH to Peripheral Service. Slider changes may be coalesced/rate-limited; final value is transmitted if gesture is valid. Do not accumulate old setpoints. SDH reflects confirmed applied parameters and available measurements, distinguishing requested/applied/measured. For partial group failure, show result for each affected zone. Automatic adaptive lighting and manual settings must not overwrite each other without control; priority/return to automatic policy is defined by Robot Logic. Do not add extra screen modes without practical necessity.

PTZ / Search light is illumination for the rotating camera using fixed-CCT LED modules and MID (medium beam) and FAR (narrow beam) optics, not a separate front spotlight. Two logical groups with independent ON/OFF and brightness; preferably two physical PWM outputs, up to four if necessary. Quantity, layout, optics and power drivers TBD. Both windows use the same state and permitted actions for each group. While OFF, changing brightness must not silently switch light on; retain last setpoint for explicit ON within protective limits. Closing the window does not reset settings. If the subsystem fails or data are invalid, display the reason.

### C.9. Popups and interaction

| Trigger | View | Closing rule |
|---|---|---|
| Wi-Fi / Battery / CAM / MEM / Audio | Compact summary; navigate to corresponding System Status section | ×, return; do not retain stale data as current |
| LIGHT | Lighting Control | × / Close; light retains confirmed state |
| Max Speed | Numeric picker | APPLY on confirmation; ×/Cancel without applying |
| Distance | Start Offset editor | Apply / Cancel, tap outside to collapse |
| PTZ Ball | Nonmodal XY overlay | Release → zero PTZ command, retain angle, then hide ring |
| INSPECT | HUD-03 | Return to Main HUD and course mode according to HUD-03 rules |
| Menu | Compact navigation | Close after selection or cancellation |

Ordinary popups do not require separate routes or processes. One active modal popup at a time is sufficient; do not open chains of overlapping dialogs. Inactive/hidden controls do not accept touches. Active program and restrictions must be visible, access to program STOP must not be blocked by dialog. When a modal covers motion controls, cancel active gestures; if selected dialog requires stopping AUTO, Robot Logic/SCH does it, not a DOM change. Mockups show background through the window; working sizes/contrast are verified on target terminals.

### C.10. Data and action contracts

The names below are conceptual contract groups, not a declaration of existing APIs, topic names or GPIOs. Specific identifiers, types and schemas are part of the common YCL/Web Backend contract in chapter 19. All actions pass SCH authorization; UI is not a protective loop.

| Group | SDH data / actual state | Permitted requests via Backend → SCH |
|---|---|---|
| Connection | Session, lease, validity, link metrics, video freshness | Acquire/release control lease under existing rules |
| Program | Mode, execution state, readiness, mission identity, inhibit causes | MAN/AUTO selection, START, STOP, PAUSE, RESUME |
| Motion | Wheel profile, pose/distance validity, applied setpoint, speed estimate, limits | Latest-value longitudinal/lateral/yaw, max speed request, pre-start offset request |
| Camera/PTZ | Availability, camera mode, AF, stream state, actual angles/zoom if available | Course/detailed mode request, PTZ rate, HOME; capture/zoom in HUD-03 |
| Lighting | Per-zone CCT/brightness applied, availability, fault; PTZ light status MID/FAR | Set CCT/brightness for selected IDs, separate MID/FAR ON/OFF/brightness |
| System | SSM, battery, storage, YAS, capabilities, health | Permitted YAS settings, normal shutdown, specified recovery actions |

After connecting, obtain fresh snapshot and capability profile. SDH validity and age are mandatory; disappearance of device/session changes availability and indication. Appearance does not replace command validation. Display actual state and accepted limit, not HTTP acknowledgement or button press. Configuration/start commands have request ID, confirmation and error; motion/PTZ rate are bounded latest-value commands with TTL. Restarting and recovering control after reconnect require new deliberate actions. Backend does not give browser direct CAN/UART/PWM access or privileged shell commands.

## 20.D — Implementation and practical parameters

Main HUD, Detailed Inspection and Photo Viewer are created within `web/` of the existing repository. Reusable components StatusTray, ModeControls, VideoSurface, MotionJoystick, SlideSlider, PTZJoystick, DistanceSpeed, LightPopup, SpeedPicker and a simple navigation container are sufficient. Names illustrate responsibility separation, not a requirement for a separate process, package or extra library for each component. Permission and mission logic remain in chapter 19 and Robot Logic.

SVG mockups are editable vector sources in `../assets/20_HUD_assets/` alongside the document, with ordinary relative Markdown links for GitHub. Reference viewport 800 × 600; background, colors and readings are illustrative. In the working application, elements are implemented as HTML/CSS/SVG components, not one monolithic SVG over video. In particular touch input, actual picker, pointer capture and bindings are implemented in React; vector mockups are static.

Determine during practical integration: compatible browser/library versions, video resolution and latency, touch sizes and scaling, link quality and color thresholds, actual SOC data, verified chassis range/limits, PTZ speed and angles, slider expansion and sensitivity parameters, physical zone numbering and CCT calibration. In Robot Logic determine capture interval, stop sequence, MAN pause, exact Detailed Inspection transitions according to 20.E and interaction between manual/adaptive lighting. No new mandatory test environments: at existing integration stages verify touch/release/link loss, program transitions, absence of jump during slider expansion, preservation of unselected zones, both PTZ light control points, actual data display and iPad/Android operation. Do not consider operation in a real blade safe until actual safe traction response to Pi/CAN failure and physical retrieval conditions are verified. Independent hardware traction inhibition is not provided.

Related documents: [19 — Software Architecture](19_Software_Architecture.md), [16 — Safety and Diagnostics](16_Safety_and_Diagnostics.md), [15 — Battery Management](15_Battery_Management_System.md), [17 — Audio System](17_Audio_System.md), [18 — System Integration](18_System_Integration.md), chapter 05 Inspection Cameras. The specific camera chapter file in the current working package may have a version suffix. Detailed specification of HUD-01, HUD-05…HUD-08 and Robot Logic is expanded during design.


## 20.E — HUD-03 Detailed Inspection

### E.1. Purpose and layout

![Detailed Inspection](../assets/20_HUD_assets/20_08_Detailed_Inspection.svg)

**Fig. 20.8.** Detailed inspection with PTZ, zoom, lighting control and slow motion. Defect image is illustrative; readings are demonstrative. This is a mode of existing Main HUD, not a separate application. Status tray, Video First, transparent overlays and motion components are inherited from 20.C. In IDLE there is no program STOP; figure shows a paused MAN program. Program state is not determined locally from the screen transition.

| Element / icon | Function | Behavior and changes |
|---|---|---|
| Status Tray | Wi-Fi, DJI, A/B, SYS, Current Activity, cameras, MEM, Audio, menu | Inherits C.2 color, values and actions; does not obscure video beyond thin strip |
| LIGHT | General lighting | Opens same Light Control (C.8), including MID/FAR |
| MAN/AUTO + IDLE/PAUSE | Inspection program mode and state | Actual indication only; primary program start and resume occur in Main HUD |
| STOP | Terminate paused program | Available during active/paused program; disappears after confirmed termination; not physical E-STOP |
| SLOW DRIVE | Reduced limit indicator | Applies throughout Detailed Inspection; invalid data explicitly marked |
| Video | Image from same IADIY PTZ camera | Separate video stream, not HUD screenshot; when stale, explicit VIDEO LOST/FROZEN and C.4 restrictions |
| Crosshair / focus frame | Visual center of frame | Not measurement of chassis direction or confirmation of actual AF area if camera does not report it |
| Pan/Tilt joystick | PTZ angular velocity control in X/Y | Full translucent joystick, both axes simultaneously; control returns to neutral, camera retains achieved angle |
| PAN / TILT ° | Camera position | Actual feedback angles, otherwise unavailable/unknown |
| AF | Autofocus state | READY / FOCUSING / FAIL or UNKNOWN if corresponding data unavailable |
| Zoom +/- | Optical magnification | Vertical slider retaining value after release, range 1–10×; actual range/step according to device capabilities |
| Zoom × | Current magnification | Confirmed value if available; setpoint not presented as measured value |
| NAV CAM | Return camera to course orientation | HOME and minimum optical zoom; remains in HUD-03 |
| PTZ LIGHT | Quick search lighting control | Compact MID/FAR window, current state of both groups |
| CAPTURE | Manual detailed photograph | Round shutter button, changes state during capture, repeated press blocked until result |
| Turn / Slide / Drive | Slow manual motion | Same geometry, touch expansion, smooth response, return to neutral; Slide unavailable for conventional wheels |
| Distance | Position relative to reference point | Inherits C.6; no separate reset in this mode |
| Max Speed / Actual Speed | Limit / actual speed in m/s | Reduced mode limit, effective limit no higher than protective limit; 0.10 m/s in figure is illustrative |
| × | Close mode | Return to Main HUD with restoration of course orientation and minimum zoom; no mission or previous gesture resumption |

### E.2. PTZ, zoom and motion

The joystick commands rate of angular change rather than absolute position from finger coordinates. On touch, command starts from neutral; on release, touch loss or lease loss, rotation ceases and achieved angle is held within execution loop capabilities. Mechanically permitted detailed inspection range is available, not restricted to C.7 course range. With increasing optical zoom, Pan/Tilt sensitivity decreases; exact response, angle limits and servo speeds are calibrated after assembly. NAV CAM and closing mode cancel old PTZ command and request HOME and minimum zoom through SCH. Do not consider return complete before confirmation. On failure, display cause and retain motion restrictions.

Zoom is an absolute optical magnification setpoint, without slider return to neutral. Digital zoom of live video is not used in baseline mode. Absolute control support, step, feedback and UVC camera autofocus are verified on actual device; if only relative zoom commands are available, adapter implements supported method without fictitious absolute telemetry.

Reduced Detailed Inspection limit is set in Settings and applies in addition to active protective restrictions. Full Drive travel corresponds to permitted limit, not ordinary Main HUD limit. PTZ angle alone does not further restrict chassis speed; the operator remains responsible for ensuring adequate observation and all independent protective limits remain in force. Do not carry old nonzero motion or PTZ setpoint between modes. Sliders require valid manual Control Lease. Opening a modal settings window terminates active motion gestures; nonmodal PTZ control is intended for concurrent permitted manual motion.

### E.3. PTZ Light

![Detailed PTZ Light](../assets/20_HUD_assets/20_09_Detailed_PTZ_Light.svg)

**Fig. 20.9.** Compact translucent MID/FAR adjustment window over video. Central observation area remains open; elements behind modal do not accept control touches.

| Element | Function |
|---|---|
| MID ON/OFF | Switch the MID group with medium-range optics on/off |
| MID Brightness | Group brightness 0–100%, one setpoint for the group |
| FAR ON/OFF | Switch the FAR group with long-range optics on/off |
| FAR Brightness | Group brightness 0–100%, one setpoint for the group |
| × / Close | Close window; retain applied parameters of both groups |

MID and FAR are independent and may operate simultaneously. Changing one group does not change the other. When off, changing brightness must not silently switch the group on; applied state and setpoint are distinct. Both windows (C.8 and E.3) use the same values and commands through SCH/Peripheral Service. No separate brightness profiles for two screens. Power and temperature limits apply on execution side; HUD shows actual result on restriction/failure. Two independent logical lighting groups do not mean that power LEDs may be directly connected in parallel: specific electrical implementation is determined from datasheets, drivers and thermal calculation. Pinout, currents and power sources are not assigned in this document.

### E.4. Detailed image capture

| CAPTURE state | Display / function |
|---|---|
| READY | White circular button with camera icon; request permitted when ready |
| STOPPING / FOCUSING | Temporary wait indication for stopping/focusing, repeated request blocked |
| CAPTURING / SAVING | Frame acquisition/write indication, repeated request blocked |
| SAVED | Durable storage confirmation and transition to HUD-04 |
| FAIL | Red status and brief cause, return to available control only after state check |

CAPTURE sequence: SCH stops motion and verifies confirmed stationary state; stops PTZ rotation and holds orientation; initiates autofocus for each frame; acquires full-resolution frame at maximum available quality; Storage Service saves original and metadata to NVMe according to chapter 19 rules; after confirmed storage, HUD-04 opens. Motion and new PTZ commands are blocked during capture and viewing. Do not consider stop command evidence of stopping; do not begin photography if required conditions cannot be confirmed. Repeated CAPTURE before completion does not create a duplicate.

Original is the file obtained from camera/adapter, without HUD overlays or additional browser compression. Verify UVC support for separate full-resolution still capture; if device does not provide it, use a frame from highest-quality supported video stream with corresponding source description. Do not promise RAW mode or AF confirmation that the camera does not provide. On focus/acquisition/storage error, show error, do not mark image saved. Detailed images belong to current registered mission and are linked to Capture Point/Frame ID, spatial data and capture parameters; without registration they are stored separately as test images. Repeat capture creates a new original, does not overwrite previous one. Storage state comes from Storage Service, not inferred from image presence in browser.

### E.5. Program transitions

| Initial state / action | Result |
|---|---|
| IDLE → INSPECT | After readiness check, manual motion with reduced limit available |
| MAN RUN → INSPECT | Pause interval photography program, terminate old gesture, confirm pause and permit new slow manual motion |
| AUTO RUN → INSPECT | Pause autonomous motion and automatic capture; confirm stopping and authorized transfer of control to operator |
| PAUSE → INSPECT | Retain PAUSE; permit only new manual control within mode and lease |
| CAPTURE | Temporary stop and inhibit motion/PTZ until capture and viewing finish |
| NAV CAM | Return camera to course position and minimum zoom, remain in Detailed Inspection |
| × in HUD-03 | Return to Main HUD, restore normal limit after transition confirmation; program remains PAUSE or IDLE if no program |
| RESUME in Main HUD | Recheck admission and localization. MAN reports missed panorama stations and requires a fresh gesture. AUTO proceeds to the next required station after the last complete one per §21. |
| STOP in HUD-03 | Terminate program, stop active motion; remain in detailed manual mode if permitted by SCH |

Entry/exit must not silently change Control Lease, continue automatic motion or repeat prior nonzero command. If pause, stop, camera return or control transfer is not confirmed, corresponding motion function remains inhibited. On link loss or protective event, restrictions of chapters 16/19 apply. Implementation of mission sequence and exact timings remains in Robot Logic.

## 20.F — HUD-04 Photo Viewer

![Photo Viewer](../assets/20_HUD_assets/20_10_Photo_Viewer.svg)

**Fig. 20.10.** IDLE/PAUSE without critical alerts. Illustrative image.

| Element | Function and behavior |
|---|---|
| Image | View stored original using maximum display area; original aspect ratio without cropping, free margins if needed |
| × | Close and return to invoking view |
| Image gestures | Pinch zoom and pan enlarged image; no permanent buttons, labels or frames; viewing zoom does not change file |

From HUD-03 or archive in IDLE/PAUSE show the fitted image and × with zoom to original resolution and pan. Archive in RUN retains Status Tray and Mission Control Bar (§20B). No hidden input, motion or PTZ controls. Critical messages, audio, SSM/SCH and physical E-STOP remain available. Loading must not block protection. On failure show an error and ×, never a partial original. View metadata in Archive and retake via HUD-03. Zoom and close leave the NVMe original intact.

Return to Archive or restore HUD-03 live video, orientation and applied lighting. The viewer never issues PAUSE or RESUME on navigation. HUD-03 retains PAUSE or IDLE. Require fresh video and a new authorized gesture before manual motion. Never replay CAPTURE or motion on reconnect.

### F.1. Practical HUD-03 / HUD-04 implementation parameters

Reuse VideoSurface, StatusTray, MotionSlider, PTZJoystick, LightPopup; add ZoomSlider, CaptureButton and simple full-screen PhotoViewer. Coordinate UVC AF, optical zoom, actual maximum resolution, delay to full-resolution frame acquisition and storage confirmation availability. Determine safe detailed speed limit, relationship between PTZ speed and zoom, angular limits, control method for two MID/FAR channels. Perform checks in existing camera, lighting, traction and HUD integration stages: MID/FAR independence in both windows, MAN/AUTO pause, stop before frame, AF, original and metadata storage, absence of control touches in Photo Viewer, return to live video without spontaneous motion. Do not create separate simulation environment.
