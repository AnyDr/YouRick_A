# 20G — Main HUD (HUD-02)

[RU](../ru/20G_Main_HUD.md) · [HUD index](20_Operator_HUD.md)


## Current visual reference

> **Implemented visual reference · 0.1.11-dev · 21 December 2026.** Owner-provided iPad screenshots. TEST fixtures are not real robot measurements or operational permission. OS values, where marked LIVE · OS, were observed at capture time. Screenshots do not qualify hardware, control, transport, persistence or safety. Earlier SVG drawings below are historical design references, not current screenshots.

![Main HUD](../assets/HUD/Screenshots/IMG_2261.webp)

**Implementation boundary (31 December 2026):** authorized manual joystick commissioning in logical program IDLE is LIVE for the original DJI Mecanum profile, including Max Speed, Direct Yaw, Slide and measured speed; owner accepted the raised-bench control path. Start Offset and unbound Mission/CAM05/AF/PTZ functions remain TEST/design where not implemented. Applied alternative wheel profiles, actual traveled distance, Mission START/FINISH and loaded/physical M1 protection qualification remain open. See [Propulsion development](../Build_Development/03_Propulsion/Developing.md).

Detailed approved design and outstanding contracts: [MainHUD](../Build_Development/01_Operator_HUD/MainHUD.md).

### C.1. Appearance

[SVG · Main HUD — IDLE](../assets/20_HUD_assets/20_01_Main_IDLE.svg)

**Fig. 20.1.** Main screen, program not started. All numeric readings in figures are illustrative. The background simulates a camera image and is replaced by the actual video stream.

Landscape orientation. Mockup reference viewport is 800 × 600 logical units (4:3), not the tablet's physical resolution. Layout scales relative to the available viewport; video retains its own aspect ratio without geometric distortion. The visible image area and actual optical axis must be considered for crosshair placement; with crop/letterbox, do not use the center of the whole window as an unverified image center.

| Area | Elements |
|---|---|
| Top status tray | Wi-Fi, DJI, A, B, TERM, SYS, Current Activity, CAM, Pi 5, Audio, Menu |
| Upper left below tray | LIGHT, MAN/AUTO, IDLE/RUN/PAUSE, FINISH, START/PAUSE/RESUME |
| Upper right | Brief object identification |
| Center | Live video, thin converging reticle |
| Left | Motion Joystick (Drive + Turn) |
| Right | INSPECT, PTZ joystick and separate horizontal Slide at bottom right for Mecanum |
| Bottom center | Translucent readouts for Distance, Max Speed and Actual Speed |

Status tray in the mockup is 25 of 600 units high, approximately 4.2% of screen. Outside the tray, transparent/translucent borders and backgrounds, without a permanent wide sidebar or massive bottom strip. Large elements are motion controls and clearly readable distance; other buttons and labels are compact. A visually small icon may have a larger invisible touch area. Contrast over video is provided by a soft shadow/backing as needed. Mockup dimensions and specific shades are not rigid physical parameters.

### C.3. Inspection modes and program

[SVG · Main HUD — RUN](../assets/20_HUD_assets/20_02_Main_RUN.svg)

**Fig. 20.2.** Program running: FINISH and PAUSE (earlier sketch historical).

[SVG · Main HUD — PAUSE](../assets/20_HUD_assets/20_03_Main_PAUSE.svg)

**Fig. 20.3.** Program paused: PAUSE is replaced by RESUME.

| Element | Function |
|---|---|
| MAN / AUTO | New Mission defaults to MAN. Continue Existing restores the saved mode. Reconnect reflects the confirmed mode without automatic motion. Selection never starts the program. |
| IDLE / RUN / PAUSE | Read-only [transparent indicator](../Build_Development/01_Operator_HUD/MainHUD.md) beside MAN/AUTO. Show the confirmed state alone in ordinary operation, with a second line only for an operation, pending transition or pause reason. Use UNKNOWN with a reason if state is unreliable. |
| START (IDLE) | MAN: start inspection program with manual control and automatic photography at specified distance interval; AUTO: start full automatic cycle |
| FINISH (OPEN Mission) | 3000 ms hold, stop program, verify completeness, confirm and durably close Mission |
| PAUSE (RUN) | Request program pause; after confirmation — RESUME. Finish an existing series only under §21 Complete Current Station conditions. Protective STOP overrides completion |
| RESUME (PAUSE) | Continue same program after permission checks, without creating new mission |

Hold Mission Control Bar action buttons within their original target until the shared fill completes. The confirmed MAN/AUTO selector opens its small selection dialog after a hold. START/FINISH share the primary action position; PAUSE/RESUME remain independently visible where applicable. The present stand does not have OPEN Mission evidence; actual FINISH eligibility remains governed by Mission Lifecycle. FINISH hold is 3000 ms; PAUSE and protective stop timings are unchanged. Protective actions remain independent of this gesture.

For a blocked action show the primary inhibit and count of further reasons on tap, without starting a hold. List all reasons in Events. SSM may lift a temporary limit. A paused program still requires explicit RESUME and renewed admission under §21.

| Current state | Mode selector | Finish button | Program button |
|---|---|---|---|
| IDLE | Operator with lease and confirmed standstill | FINISH | START subject to admission |
| RUN | Locked | FINISH | PAUSE |
| PAUSE | After confirmed standstill | FINISH | RESUME |

Lock AUTO if unsupported. Temporary unavailability permits selection but blocks START. Show the reason on tap. In AUTO keep manual traction controls visible but disabled where fitted, with PTZ subject to its limits.

START refers to the inspection program, not robot power or initial permission for manual testing. In MAN, motion is commanded by the operator; photographs from the four fixed cameras are taken according to the inspection algorithm after stopping, with independent autofocus before each image. Interval, stop sequence, reverse and slip behavior, completion of current set and resumption are defined in Robot Logic. AUTO is not simulated if corresponding capabilities are not implemented/ready. Full inspection START requires registered object and readiness of necessary subsystems; manual testing with incomplete registration does not imply authorization for normal mission.

Program STOP removed from UI; FINISH replaces it. PAUSE cancels motion and old setpoints; explicit RESUME with admission only. Internal protective STOP, E-STOP and watchdog unchanged. HUD-03 allows fresh restricted gestures after confirmed standstill.

Transitions follow confirmed state of the program owner. Pending response, the button shows waiting or blocks repeated sending; PAUSE and protective stops are not blocked by pending ordinary commands. Error/timeout is displayed as indeterminate state with refresh via SDH, not fictitious RUN/IDLE. Failure, lease loss, stale video or protective restriction must not be masked by changing color to green. Automatic repetition of old START/RESUME command after reconnect is prohibited.

### C.4. Video and navigation

| Element | Function and changes |
|---|---|
| Live video | CAM05 course stream outside SDH/JSON. [Contain + Adaptive HUD](../Build_Development/01_Operator_HUD/MainHUD.md) preserves the full frame and uses spare bands for overlays. Video accepts no camera gestures. INSPECT opens HUD-03 without a separate HUD-02 full-screen mode. |
| Crosshair | Thin narrow converging lines; visibility configurable via Crosshair in Settings |
| Object ID | Wind Farm · Turbine Number above Blade Position / Chamber. [Object ID](../Build_Development/01_Operator_HUD/MainHUD.md) uses a grey border for noncritical omissions only, yellow for critical gaps and no status border when complete. Tap for full details, photo counts and permitted access to HUD-01. Show UNREGISTERED or TEST as applicable. |
| INSPECT | Hold with animated progress to enter HUD-03. Preserve context without a snapshot per [HUD-02](../Build_Development/01_Operator_HUD/MainHUD.md). |

Course and detailed functions use the same PTZ camera. A separate NAV CAM button on Main HUD is not needed. Return to course mode on exit from Detailed Inspection; HOME in Course PTZ restores initial orientation without switching physical device. On entering Detailed Inspection, permitted motion is restricted to low speed if allowed by current mode and protections; old control gesture is not carried to new screen. Transition must not silently change Control Lease ownership between operator and automation. Entering from active MAN or AUTO pauses the program with confirmed stopping of autonomous motion and transfer of permitted manual control according to 20.E. On exit, the program remains paused.

The TEST reticle is illustrative only; on a qualified video source it must align with the verified camera axis, not indicate a calibrated trajectory or clearance. Display measured Pan/Tilt deviations beside HOME. Hide at confirmed HOME and show PTZ ? if feedback is missing or stale. HUD-02 has no motion direction indicator. Defer clearance guides to Navigation/LiDAR.

Keep the camera count separate from the stream status border. Show numeric video latency on Main HUD only above the provisional 200 ms target. See [HUD-02](../Build_Development/01_Operator_HUD/MainHUD.md) for display bands and Camera popup diagnostics.

Mark VIDEO FROZEN / VIDEO LOST explicitly. Show the invalid last frame dimmed in grayscale without the reticle. Offer Retry Video after failed automatic recovery. Cancel current manual chassis gestures once per confirmed video outage. CAM05 loss alone does not lock a fresh authorized manual return gesture under direct sight of robot and path. AUTO pauses. Control loss and independent protections remain governed by §21. Verify detection thresholds in tests.

### C.5. Motion controls

[SVG · Motion Slider — compact / precision](../assets/20_HUD_assets/20_07_Motion_Slider.svg)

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
| Drive + Turn | Direct Yaw: Turn sign does not depend on Drive direction. In the ±10° horizontal sector Drive is zero; it enters continuously outside. Normalize the pair after dead zones and sector remapping, before Expo. SCH links the maximum Turn to selected Max Speed (see [HUD-02](../Build_Development/01_Operator_HUD/MainHUD.md)). Neutral, release and protections remain independent. |
| Adjustable Expo | Independent linear/cubic blend for Drive, Turn and Slide after applicable dead zones. Max Speed scales Drive after shaping. No HUD time smoothing. |
| Pointer move | Update normalized setpoint within permitted range |
| Hold | Periodically transmit current setpoint only while gesture and lease are valid |
| Pointer up / cancel / lost capture | Immediately zero affected axes and send zero without waiting for periodic transmission; preserve independent permitted gestures |
| Gesture or focus loss / navigation | Clear manual inputs. For controller background or lock apply §20B protective stop |
| Link loss / lease expiration | Server and execution watchdogs terminate expired setpoint independently of browser zero delivery |

Concurrent permitted gestures combine into a latest-value vector of longitudinal, lateral and angular velocities. Releasing one element zeros all axes owned by that gesture; it must not cancel other valid gestures without a protective reason. Actual coordinate transformation, overall velocity normalization, wheel limits, acceleration and angular velocity are handled on the motion side. With a non-Mecanum profile, Slide is hidden; backend/SCH and execution layer prohibit lateral motion regardless of element visibility. Motion controls do not take over manual control during AUTO without explicit permission and control transfer according to Robot Logic.

Control feedback uses the [approved visual states](../Build_Development/01_Operator_HUD/MainHUD.md#8--control-feedback--approved). The grip tracks finger displacement, not measured motion. A brief cyan perimeter glow after confirmed renewed admission signals fresh input availability, not motion. No sound or vibration.

Each control keeps its first pointer. Crossing another target or releasing the first pointer never transfers ownership. Allow Motion Joystick, Slide and PTZ together. Unobstructed nonmodal information overlays preserve active gestures. Full-screen Lighting Control cancels manual gestures. See [HUD-02](../Build_Development/01_Operator_HUD/MainHUD.md) for Multi-Touch requirements.

Expanded elements must not obscure PAUSE/FINISH of an active program or cause accidental control of an adjacent axis. Opening a modal settings window terminates active motion gestures; PTZ Correction is a nonmodal working overlay designed for concurrent permitted course and camera control. Browser events do not replace watchdogs on Pi and execution layer. Motion commands do not accumulate in FIFO; they have seq/TTL and current session/lease according to chapter 19.

### C.6. Distance and speed

[SVG · Max Speed picker](../assets/20_HUD_assets/20_05_Max_Speed.svg)

**Fig. 20.5.** Translucent speed limit selection window; figures are illustrative.

| Element | Function |
|---|---|
| Distance | One widget in metres. Large Blade Station shows estimated distance from the root. Small Start Offset shows the initial reference. Travelled Distance is optional if space permits. |
| Start Offset | Tap Distance to expand the editor like Max Speed. At confirmed standstill before START set the initial reference, including 0 m. Apply confirms. Tap outside or Cancel to collapse without changing it. |
| Max Speed | Applied SCH user command profile 25/50/75/100% (default 25% after SCH restart); picker shows percentages without redundant RPM or Selected captions |
| ACTUAL X | Valid measured longitudinal velocity estimate in m/s; if missing/stale show unavailable, not target or zero |
| Speed picker | Four percentage options (25/50/75/100); APPLY submits revision-fenced SCH request, ×/Cancel closes without change |

Normalized Drive input requests a fraction of the selected profile: nominal wheel caps 237/475/712/950 RPM (not measured speed thresholds), 50% Slide fraction, profile-linked Direct Yaw; combined wheel saturation and slew are applied in Motion. ACTUAL X is the valid measured encoder-derived longitudinal body estimate, not the slider position, with compact unavailable indication. No measured overspeed alone causes a manual command fault. Loaded effective velocity and traction remain unqualified.

Numeric range of interface mockup: 0.25…15.00 m/s in 0.25 m/s steps (60 positions). **15.00 m/s is solely the preliminary mockup upper limit, not a permitted chassis speed**; it corresponds to 54 km/h. The actual picker receives the safe range from the active profile/SCH. Do not permit an unproven limit before measurements; UI cannot increase a hardware or protective limit. If the validated permitted range requires a step smaller than 0.25 m/s, this is a separate decision during hardware platform tuning. Detailed Inspection, angular motion and PTZ speed limits are refined separately. Before APPLY the limit remains unchanged; after APPLY display applied value from feedback, not merely local selection. Changing the limit does not resume previously terminated motion.

Blade Station = Start Offset + signed longitudinal displacement from the start. Travel towards the tip increases the value, return towards the root decreases it. Accumulated path is separate. Lock the reference at START and preserve it on continuation. Do not shift local odometry, capture spacing or historical coordinates. Mark invalid localization explicitly. Verify Mission ID, Capture Point ID and actual reference for recapture.

### C.7. Course PTZ Correction

[SVG · Course PTZ joystick](../assets/20_HUD_assets/20_04_Course_PTZ.svg)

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


[Lighting Control](20J_Lighting_Control.md)

[Common status tray and contracts](20_Operator_HUD.md).
