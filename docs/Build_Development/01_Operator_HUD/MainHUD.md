# D02.B.05 · HUD-02 Main HUD

[Русский](MainHUD.ru.md) · [Progress](Developing.md) · [Design System](DesignSystem.md) · [§20](../../en/20_Operator_HUD.md)

## 01 · Layout and controls

Approved motion scheme · Left Motion Joystick combines vertical Drive and horizontal Turn. Keep Slide on a separate horizontal slider for Mecanum only. Use the right joystick for PTZ. The earlier three-slider sketches are historical. Coordinates and dimensions remain open.

Start each gesture at zero. One pointer owns both joystick axes. Release, cancellation or lost capture clears both without disturbing independent permitted Slide or PTZ gestures. Global inhibition and loss of authority take precedence. Preserve §21 motion checks, expiry and watchdogs.

**Hybrid Joystick approved.** Fixed rest anchor. A touch in the central activation area defines neutral at the contact point for that gesture. Expand and brighten without shifting the gesture origin. Only subsequent displacement can produce a command. Zero both commands immediately on release while the artwork returns smoothly to centre.

**Release · Motion and PTZ.** Immediately zero both axes of the released joystick and return its grip to centre. Hide its ring after a short visual delay. A new touch cancels the pending collapse and starts at zero. PTZ retains its angles. Only HOME requests a return to the course position. No PTZ close button.

Both joysticks show a translucent white ball and thin X/Y arrows at rest. Touch adds a thin translucent ring without a filled disc. Keep lower readouts translucent and avoid global video shading. Place Mecanum Slide at bottom right for the right thumb.

**Approved layout** · [Neutral](HUD-02_Main.svg) · [Touch down](HUD02_Touch.svg). MAN RUN, Mecanum, illustrative video. At 800 × 600 the centres are (116, 420) and (684, 420), grip diameters 26 and 52 px, touch rings 184 and 144 px. Both gestures start at zero even with the left offset (+16, −10) px. HOME marks the future course return icon. Finalize dimensions, icons and visual delay during screen development. Verify dimensions, simultaneous Drive + Slide and contrast on live video.

## 02 · Mission Control Bar

### 1 · MAN / AUTO — approved

Use one blue selector displaying the confirmed MAN/AUTO mode. Holding it for 400 ms opens an anchored selection dialog; a fresh tap on MAN or AUTO requests the change through the existing authority and revision checks. Opening the dialog alone cannot dispatch a command. Cancel other manual gestures while it is open and close on authority loss. Keep the confirmed selection until Robot Logic confirms the change.

Default MAN for new Mission; restore mode on Continue Existing. Select in IDLE or confirmed stationary PAUSE, locked in RUN and Detailed Inspection. After mode change in PAUSE require explicit RESUME with admission checks.

Selecting AUTO never starts motion. Keep Motion Joystick and applicable Slide visible but disabled. PTZ remains subject to its limits. If the hardware profile lacks AUTO, lock AUTO. If supported but temporarily unready, allow selection, inhibit START and report the reason through existing notifications. Tapping a blocked control explains the reason without dispatch. Recheck admission at START per §21.

### 2 · Program indicator — approved

Read-only transparent indicator beside MAN/AUTO and program actions. The ordinary state is text only: white IDLE, green RUN or yellow PAUSE. RUN includes stationary capture. Program state alone never confirms chassis motion or standstill.

Show a second line only for the current operation (Moving, Stopping, Focusing, Capturing 2/4, Saving, Verifying, Returning, Waiting) or the confirmed PAUSE reason (Operator, Inspection, Obstacle, Camera, Storage, Navigation, Power, Safety, Link). Details remain in notifications and System Status.

Keep confirmed state with STARTING, PAUSING, RESUMING or FINISHING. If uncertain show UNKNOWN and reason; confirm PAUSE after recovery. Link loss is not confirmed stop.

Check visual fit, spacing and label legibility together during screen development.

### 3 · START / PAUSE / RESUME / FINISH — approved

Visual refinement (27 December 2026): START and FINISH share the primary action position, with PAUSE/RESUME retained independently in RUN/PAUSE. In the present uncommissioned Mission UI, IDLE shows disabled START, RUN/PAUSE show disabled FINISH and PAUSE/RESUME. OPEN Mission FINISH eligibility remains governed by Mission Lifecycle; reconcile the OPEN/IDLE case during its integration.

- START checks admission and clears previous inputs. MAN starts interval capture and waits for a new drive gesture. AUTO runs the authorized plan.
- PAUSE requests immediate standstill and preserves pose, direction, plan and progress. Inhibit ordinary driving. Allow Detailed Inspection after confirmed standstill and transfer. PTZ and lighting remain subject to permissions.
- During an automatic series, operator PAUSE finishes only the current station under §21 Complete Current Station conditions. Show PAUSING until confirmed. Protective STOP overrides this at any time and prevents further exposures. Preserve acquired material and flag gaps. Motion protection never waits for writes.
- RESUME continues the same program after rechecking hardware, localization, course camera, incomplete points, SSM and control link. Require a fresh gesture in MAN or renewed automation permission in AUTO.
- FINISH: 3000 ms hold, stop program, inhibit new exposures and check/confirm durable closure per Mission Lifecycle. Protective STOP unchanged.

### 4 · Availability and touch safeguards — approved

All Mission Control Bar action buttons, including PAUSE and FINISH, require a deliberate hold; MAN/AUTO instead uses the held selector described above. Only a fresh contact starting inside an enabled button can arm it. Show shared left-to-right fill progress immediately. Cancel on early release, exit, lost touch, loss of authority or a change of action. Sliding into a button never arms it. At threshold, recheck eligibility and dispatch once. Require a new contact for any further action. Show pending feedback separately from hold progress.

Hide inapplicable actions; explain inhibits. Observer read-only; Developer needs lease. Prevent duplicates and guard START/RESUME repeat (500 ms initial); PAUSE remains accessible during ordinary pending request. Protection independent of UI.

Only operator input on this bar changes. No delay on joystick release, protective stops, watchdogs or E-STOP. Initial holds for tuning: PAUSE 200 ms, FINISH 3000 ms, MAN/AUTO selector and MAN START/RESUME 400 ms, AUTO START/RESUME 800 ms. In grouped checks include swipes, rapid button changes, gloves and interruptions. Measure activation delay and additional travel before accepting settings.

### 5 · SSM and Robot Logic — approved

HUD displays SDH data and requests actions through SCH, which checks authority and routes commands. Robot Logic owns program execution. SSM sets permissions, limits and protective responses.

- Report minor warnings in the Status Tray. Continue only within permitted limits. SSM may lift a temporary limit when its cause clears.
- When continuation is inhibited, show PAUSE and the cause only after confirmation. Clearing the cause may enable RESUME after checks. It never resumes the program. Prioritize emergency alerts and show active inhibits.
- A blocked button never starts a hold. On tap show the highest-priority reason and the number of additional reasons. Events lists all reasons.
- On loss of reliable state show UNKNOWN, cancel gestures and resynchronize without replay. Require explicit operator action before renewed motion.

## 03 · Video Surface & Navigation

### 1 · Contain + Adaptive HUD — approved

Fit the entire CAM05 frame to the largest available rectangle without cropping, stretching or global dimming. Centre it in the usable landscape viewport. Use the dark Design System background in unused bands. Anchor the reticle to the displayed frame accounting for the optical axis.

Use available bands for the tray and lower controls where they fit. Overlay remaining controls with the approved transparency. At 800 × 600 a 16:9 frame occupies 800 × 450 with 75 units above and below. Verify 4:3, 16:10 and 16:9 profiles. Keep controls fixed within each profile during stream changes.

Bare video ignores taps, double taps, swipes, pinches and long presses. An outside tap may dismiss an open popup without triggering another action. Use PTZ controls for orientation and INSPECT for HUD-03 Detailed Inspection. No separate full-screen video mode in HUD-02.

### 2 · Crosshair and PTZ orientation — approved

Crosshair ON by default. Settings → Appearance → Crosshair applies the existing terminal-local setting to the operator Main HUD. Use thin narrow translucent converging white lines, open at the centre, without animation. The static TEST overlay is illustrative, not calibrated; live alignment requires the qualified optical axis. It does not represent a path or clearance. Observer view remains without the reticle.

PTZ orientation indication is automatic in MAN and AUTO. Show measured deviations beside HOME, with direction arrows and degrees for each displaced axis, per approved §05. Hide angles at confirmed HOME. Show PTZ ? when feedback is missing or stale. Use calibrated encoder feedback only. The touch sketch illustrates an existing offset, independent of the current gesture.

Review vehicle clearance guides during Navigation/LiDAR design. A separate motion direction indicator is excluded from HUD-02.

### 3 · Object ID — approved

Upper right: Wind Farm · Turbine Number above Blade Position / Chamber. Shorten the farm name first with trailing dots. Preserve the full values in the popup. Use — for missing fields, UNREGISTERED for no mission and TEST for a test session. Acknowledged omissions do not turn a registered inspection into TEST.

Reuse HUD-01 validation. No status border when complete, grey for noncritical omissions only, yellow when any critical field or required photo is missing. No extra icon. Optional Notes do not count. The border reports documentation gaps independently of inspection progress and system alarms.

Tap to toggle a read-only popup. An outside tap dismisses it. Show full farm, turbine number, name and type, blade position, serial and type, chamber, inspection date and inspector. Mark missing items in text and colour. Show accepted/required counts for Turbine ID, Blade S/N and Root Photos (1, 1 and 6 required).

Go to Setup preserves the mission and follows HUD-01 access and correction rules. Disable in RUN. Allow in IDLE or confirmed stationary PAUSE subject to safe access. Focus the first omission and highlight all gaps. Preserve original identification and edit history after capture. Respect Observer restrictions.

### 4 · Video quality and latency — approved

Retain the camera availability count. Use an independent border on the tray camera icon: none for NORMAL, yellow for DEGRADED or DELAYED, red for FROZEN or LOST. The Camera popup identifies the active stream and shows actual resolution, displayed FPS, bitrate, estimated video latency, frame age, dropped frames and stream status. Keep network RTT separate. Unreliable latency is UNKNOWN.

Show numeric latency on the main view only above 200 ms. Initial display bands: NORMAL ≤200 ms, WARNING >200 through 400 ms, CRITICAL >400 ms. These classify the latency reading independently of stream state. They are not freeze timeouts or motion limits. Validate against measured glass-to-glass latency in G3.

Follow Application Shell adaptation: reduce secondary traffic, then bitrate, resolution and FPS. Recover with hysteresis. Briefly report quality reductions and restoration with the resulting profile, suppress repeats and require no acknowledgement.

### 5 · Video freeze, loss and recovery — approved

Check source sequence, capture time and actual presentation independently. A static scene alone cannot establish a freeze. Repeated images with advancing timestamps may escape detection. Validate detection limits in G3 separately from latency display bands.

For VIDEO FROZEN or VIDEO LOST, show the last valid frame in grayscale with about 40% dimming, no crosshair, a prominent warning and elapsed age when known. Use a dark background without a frame. Keep controls accessible. Never present an old frame as live.

CAM05 loss alone does not lock authorized manual control. With direct sight of the robot and its path, allow manual return using Motion Joystick and applicable Slide. Keep PTZ available if independently operational. Existing mode, lease, link, SCH, SSM, watchdog and E-STOP rules still apply. Do not assume visibility from a working link. Without adequate direct sight, stop. Pause AUTO and never transfer authority implicitly. Observer video loss has no effect on the Operator.

Show RECOVERING during automatic video reconnection. Discard backlog and verify fresh, advancing, stable presentation before restoring normal colour and crosshair. If automatic recovery fails, offer Retry Video for the stream only. Preserve the control session and Mission. Do not restart the camera or service. Record failure and recovery. Never replay commands or resume a paused program automatically.

### 6 · HUD-02 ↔ HUD-03 — approved

Hold INSPECT with animated perimeter progress. Apply the same one-shot and cancellation rules as the Mission Control Bar. Tune duration during development. Do not capture a video snapshot. Retain the position at initial contact as Requested Position only if the hold completes. Record Actual Stop Position separately after verified standstill. Keep timestamps and validity for both.

Preserve Mission ID, mode, plan, travel direction, last complete panorama station, pending work, Max Speed, PTZ orientation, zoom, lighting and applied camera settings. Cancel previous gestures. Pause a running program, preserve IDLE or PAUSE otherwise. Require confirmed standstill and authorized transfer before restricted manual control.

On ×, end motion and PTZ commands, request course HOME and minimum zoom, restore prior inspection lighting where permitted and applicable camera settings; preserve the latest MID/FAR values and ON/OFF. Restore Max Speed only after confirmed transition within current limits. Return to HUD-02 in PAUSE or IDLE. No automatic movement.

After displacement, MAN reports whether a panorama station was missed. The operator chooses the path with a fresh gesture. AUTO on explicit RESUME targets the next required station after the last complete one in plan order, subject to §21. No return to the completed station and no destination dialog.

## 04 · Motion Controls

### 1 · Motion Joystick geometry — approved

Tune all geometry in Developer Mode per terminal profile. At 800 × 600 use a fixed rest centre (116, 420), a 26 px ball and a 10 px radial acquisition margin. The nominal 46 px start diameter is subject to the 48 CSS px touch minimum after scaling. Keep the 184 px visual ring and 40 px radial throw independently adjustable.

A fresh touch inside the acquisition area centres the ring and neutral at that contact, e.g. (132, 410). Both stay fixed throughout the gesture. Clamp displayed grip travel and the normalized command to the configured radial limit. A valid captured pointer may travel beyond the ring without shifting neutral or transferring control. On release or cancellation, zero both axes immediately. Return the grip to its rest anchor. Verify centre and edge starts, overshoot, return to neutral and cancellation in grouped checks.

### 2 · Independent axis dead zones — approved

Measure each axis from the fixed gesture origin, symmetrically in both directions. Initial values for a 40 px throw are ±4 px for Drive and ±6 px for Turn. Tune independently per terminal profile. Each threshold must remain below full throw.

Within or exactly on its threshold, an axis commands zero immediately without cancelling the other axis. Beyond the threshold, map the remaining travel continuously from zero to full scale, preserving direction. Re-entry and reversal require no new touch. A single-axis full throw retains 100% input. Combined motion remains subject to radial and chassis limits.

Hide guides in normal operation. An optional Developer Mode overlay shows both dead zones, touch position, gesture origin and normalized Drive/Turn commands. In G2 check both signs, exact thresholds, continuity, full throw and straight travel with lateral thumb drift.

### 3 · Adjustable Expo — approved

Apply the response to each signed input x in [−1, 1] after its applicable dead zone. Use y = (1 − e)x + ex³, with e set independently from 0% to 100% in 5 percentage point steps. Start with Drive 40%, Turn 60% and Slide 50%. At 0% the response is linear. Preserve zero, sign and full scale.

Max Speed scales the resulting Drive request without changing the curve. Do not add temporal smoothing to HUD commands. Motion Control owns acceleration, braking and actuator limits. SSM enforces protective limits.

Developer Mode shows an interactive curve and live input/output point for tuning. Hide the graph during normal operation. Verify zero, symmetry, monotonicity and full throw in G2. Tune initial coefficients on the terminal and check physical low-speed response separately.

### 4 · Combined Drive and Turn — approved

Apply independent dead zones to the original displacement and scale each remaining axis by its usable throw. Divide both values by the greater of 1 and their Euclidean length. Apply the individual Expo curves next. Visual grip saturation must not clip the input before dead-zone processing. Slide is separate. Motion Control retains responsibility for combined chassis and wheel limits.

Use Direct Yaw: right Turn always steers the nose right, left Turn always left, regardless of Drive sign. Within ±10° of either horizontal axis, Drive is zero; outside, Drive enters continuously after subtracting the sector boundary. SCH links the Turn ceiling to Max Speed: 25/50/75/100% select 31/47/63/80 RPM equivalent pure pivot (46.5/70.5/94.5/120°/s nominal). The 15 RPM minimum and 120°/s maximum are commissioning candidates, not verified loaded performance. No independent live yaw setting.

Owner correction 30 December 2026 supersedes B.05.07: no reverse inversion or held-Turn interlock. Neutral, release, ownership and protections remain unchanged.

### 5 · Slide — approved

Show the bottom-right horizontal slider for DJI Mecanum and goBILDA GripForce Mecanum only. Hide it for Gecko and All-Terrain. SCH and the executor independently prohibit lateral motion with incompatible profiles.

Developer tuning defaults at 800 × 600: 200 × 50 px track, central 68 × 50 px acquisition area, ±40 px travel, ±5 px dead zone and 50% Expo. The first central contact sets zero. Edge arrows do not activate Slide. Ignore vertical drift. Expand and brighten the translucent slider, highlight direction and track horizontal displacement within the travel limit. Release zeros Slide immediately while the grip returns to centre. No extra lateral speed readout.

Left and right follow the chassis regardless of reversing or PTZ orientation. Allow simultaneous Drive, Turn and Slide. Configure the lateral speed fraction independently per compatible wheel profile in Developer Settings, initially 50% of Max Speed. Apply the vector limit in §21. Verify both signs, combined movement, independent release and incompatible profiles in grouped checks.

### 6 · Multi-Touch — approved

A fresh contact acquires one available control until release or cancellation. The first pointer owns it. Ignore additional contacts on that control for their entire lifetime. Never transfer a held pointer across controls or let an ignored contact take over. Keep acquisition zones separate, especially Slide and PTZ.

Allow all permitted combinations of Motion Joystick, Slide and PTZ, including all three together. Release clears only the axes of that gesture unless protection overrides. Nonmodal information popups may coexist with motion if they leave active controls unobstructed. Entering full-screen Lighting Control cancels manual gestures per §06.

Keep applicable FINISH, PAUSE and INSPECT reachable during gestures. Once activated, FINISH and PAUSE cancel chassis commands. INSPECT, opening navigation or switching views cancels chassis and PTZ gestures. Require fresh contact after cancellation. SSM restrictions take priority.

Require at least three simultaneous contacts and target five. No extra HUD-wide contact cap. In G2 verify acquisition order, crossing, duplicate fingers, independent release, access to program controls and OS interruptions on iPad mini 5 and the Android terminal.

### 7 · Release and cancellation — approved

On release, pointer cancellation or capture loss, immediately zero the affected axes, publish the zero without waiting for a periodic tick and release ownership. A widget failure also disables that widget. Other valid gestures remain independent unless safety requires broader cancellation. Initial visual timing: return to centre 120 ms, ring dismissal delay 300 ms from release, fade 150 ms. A fresh touch interrupts the animation and starts at zero.

Cancel all manual gestures on focus loss, rotation, navigation or reload. Controller background, terminal lock, loss of control link or lease and closing the application trigger the existing robot-side protective response; active programs go to PAUSE per Application Shell. Invalidate previous commands and never restore them from a held pointer. Retain the bench candidates of 20 Hz active updates, 250 ms manual command timeout, 500 ms heartbeat, 1 s link warning and 2 s link loss. Execution-side expiry is independent of session detection and animation. Verify latency and stopping distance before physical operation.

At the first confirmed FROZEN or LOST event of a video outage, cancel current chassis gestures once. Do not lock manual controls solely because of CAM05 loss. A fresh gesture permits direct-sight return subject to existing mode, lease and safety permissions. Do not cancel repeatedly within the same continuous outage. AUTO pauses; Observer loss has no effect on Operator commands.

In MAN retain Fresh Gesture after each successful automatic panorama series. Invalidate the prior gesture when capture stops motion. The operator must release and touch again after renewed admission. Program remains RUN. Evaluate ergonomics during grouped checks; Hold to Continue is excluded from the approved design.

### 8 · Control Feedback — approved

| State | Visual feedback |
|---|---|
| Idle | White translucent grip and thin axis/direction marks; ring hidden |
| Touch down | Brighten grip and reveal thin translucent ring or Slide track |
| Active | Grip follows the finger within permitted visual travel |
| Neutral | Keep the acquired ring open; command is zero in the dead zone |
| Release | Return and dismiss using the approved visual timing; zero command immediately |
| Disabled | Dim control; no acquisition |
| Inhibited | Protection status border; no prohibited command |

The grip represents finger displacement, not measured motion or filtered command. Numeric command diagnostics are available only in Developer Mode. Briefly illuminate the perimeter on saturation; no sound or vibration. Use white for available, yellow for constrained, red for protection and grey for unavailable; use existing YAS notices for reasons. After a successful MAN panorama and confirmed renewed admission, show a brief cyan perimeter glow to indicate that a fresh gesture is available. The glow does not start motion or restore an old gesture. Check states, limit feedback, availability and contrast in G2/G3; no additional notification mechanism.

## 05 · Course PTZ Control — approved (7/7)

### 1 · Pan & Tilt Control

Use Rate Control with independent Pan (horizontal) and Tilt (vertical) axes, relative to the chassis: right/left and up/down move the camera accordingly, regardless of reverse driving or chassis inclination. Allow diagonal input without additional combined-rate normalization. Reuse the approved Motion Joystick acquisition, neutral, release and cancellation behavior. Pi 5 converts rate commands to bounded position targets for the position-mode servos; release immediately zeros the requested rates and requests a safe stop/hold at the achieved position. Actual stopping and holding require feedback and bench verification. Releasing never invokes HOME.

The current mechanical baseline in [§07](../../en/07_Pan_Tilt.md) is Pan −90°…+90°, Tilt 0°…+90°; these are preliminary, not calibrated limits. Read effective limits from the robot profile rather than hardcoding them in HUD. Review the owner's desired approximately 220° total Pan travel during mechanical design, not as an approved range.

### 2 · Sensitivity and Precision Mode

Reuse the same input processing module, with independently configurable PTZ profiles for Pan and Tilt in Developer Settings. Initial candidates: 10% dead zone on each axis (±4 px for illustrative 40 px throw), Expo 60% each, adjustable 0–100% in 5 percentage-point steps. Preserve signed continuous remapping from the dead zone to full-scale input. Configure Pan Max Rate and Tilt Max Rate separately; final dimensions, response and actual limits require calibration.

Pi 5 automatically scales the rate limit with optical zoom per §07: initial factor 1/Z (1×: 100%, 2×: 50%, 3×: 33%, 5×: 20%, 10×: 10%). Begin reducing on zoom-in request; use reliable actual magnification or validated tracking, a conservative speed if unknown, and no UI temporal smoothing. No Precision Mode button. Reuse this behavior for HUD-03; ordinary course view is 1×.

### 3 · Angular & Speed Limits

Apply mechanical, calibrated software and active operational limits on Pi 5. Soft Limits progressively lower the permitted rate near the software boundary; derive the slowdown zone and reserve from measured stopping behavior, delay and mechanics. Enforce the most restrictive applicable rate; execution owns acceleration and braking. Stop only the prohibited direction of the affected axis. Reverse and the independent axis remain available if permitted, without requiring a new gesture. Briefly flash the corresponding ring sector red at the limit and on renewed outward demand; a directional arrow is an acceptable alternative after visual review. This is local directional feedback, not a new global alarm. Use existing YAS and protection indications for genuine faults.

### 4 · HOME Logic

HOME explicitly requests calibrated chassis-forward Pan 0°, Tilt 0° and optical zoom 1× via SCH/Device Service. Hold with animated progress, dispatch once and no modal confirmation. If already confirmed at HOME, no movement. Use separate configurable Home Return Speed within all active limits; axes may return concurrently, without forced synchronization of arrival. A fresh eligible PTZ touch cancels the return, zeros the old command and acquires at neutral. Do not change chassis, lighting, mode or Mission. Cancel on loss of authority/link or protection; no automatic continuation after recovery. Confirm completion from valid actual angle and zoom feedback, with calibrated tolerances; never infer HOME from dispatch. White idle, pulsing while returning, brief green success, red frame and existing notification on failure, PTZ ? for unknown position.

### 5 · PTZ Position Indication

Display only measured calibrated angles beside HOME in MAN and AUTO, using direction arrows and whole degrees (e.g. left 35°, up 45°); display only displaced axes. Hide angles at confirmed HOME. Show PTZ ? for unknown/stale data, retaining the valid axis indication when only one axis is unavailable. Developer diagnostics may display 0.1° resolution where supported; this is not physical accuracy. Baseline 1 Hz with HOME-state, validity and fault changes by event; adjust based on terminal tests. Translucent white text, no permanent shaded panel or additional scales.

### 6 · Concurrent Motion and PTZ

Retain independent permitted Motion Joystick, Slide and PTZ gestures; full-screen Lighting Control cancels manual gestures per §06; MAN and AUTO may adjust PTZ within permissions. Do not derive a chassis speed restriction from PTZ angle alone, and do not alter operator Max Speed. Retain the separate lower Detailed Inspection limit, wheel/profile limits, SSM, motion ownership, video-loss policy and other independent protective restrictions. No angle-based speed scaling, automatic chassis lock or new speed widget.

### 7 · Fault Handling & Recovery

Loss of reliable feedback or a fault inhibits the affected axis and cancels its commands; retain the other axis only if independently confirmed operational and safe. A common bus/power fault inhibits both. Cancel HOME on an affected fault. Blockage stops further movement attempts; overload/temperature follow SSM. Show unavailable controls grey, protection red, PTZ ? for unknown angles and details in System Status via existing YAS; no new reset or reconnect widget. PTZ failure alone does not block chassis motion; obey existing video-loss and independent protection rules and do not proceed without sufficient observation. On recovery read fresh actual positions, verify readiness and require a new explicit gesture/request. Never restore prior commands or automatically move HOME. Physical behavior on UART loss, stop/hold and torque disable is unverified; do not assume power/torque off is safe.

Grouped G2/G3: check independent signed rate input, dead zones, Expo, zoom factor/unknown zoom, direction-limit feedback, HOME hold/cancellation/confirmation, valid/stale angle indication, simultaneous gestures, unchanged Max Speed, fault/recovery without replay and contrast/latency. Protected hardware checks: measured limits and braking reserve, loaded stability at 5 V, backlash, HOME repeatability, zoom-dependent fine positioning, blockage, UART loss, safe holding and recovery; retain evidence in existing grouped tests. No implementation or physical PASS yet.

## 06 · Lighting Control (HUD-09) — approved (7/7)

[Reference SVG · 800 × 600, illustrative MAN RUN at standstill](HUD-09_Lighting_Control.svg). Dedicated auxiliary screen, not an overlay and not a separate application. This replaces the earlier popup design; dimensions and final icons remain subject to terminal checks.

### 1 · Screen and layout

Enter from Main HUD LIGHT or the common navigation menu; retain the existing General Lighting entry from HUD-03. Back returns to the caller, Home to Main HUD. Keep common Status Tray, confirmed program state, applicable Mission Control Bar including PAUSE/FINISH, Back and Menu. A dark full-screen layout shows a schematic robot above-view on the left and shared brightness/CCT plus separate MID/FAR on the right. No motion/PTZ controls, video overlay or tabs. Cancel manual chassis and PTZ gestures at entry; MAN stops and waits for fresh permitted control after return, without implicitly ending the program. AUTO may continue only while existing supervision, permissions and operating conditions remain valid. No replay or click-through. Observer/read-only access and command admission follow the existing role/lease policy.

Use functional schematic, not CAD or photometric rendering. The transverse arcs map Z1–Z4 in front, Z5–Z8 behind CAM01–04 respectively, so pairs are Z1/Z5, Z2/Z6, Z3/Z7, Z4/Z8. Cameras are static visual references, not commands. Use Hardware Profile mapping, adequate touch targets and existing tokens; final chassis silhouette can change after assembly.

### 2 · Selection Logic

Touch zones independently to toggle selection (checkmark); Select All and Clear Selection. Selection never switches light or sends device commands. All eight selected on first opening, remember the most recent selection per session and robot, reset for another robot. Freeze the group during a parameter gesture. When none selected, disable Brightness/CCT and show —; MID/FAR independent. Show MIXED for different confirmed values independently per parameter; no fictitious mean. Selection is available for viewing in AUTO but not to enable manual commands.

### 3 · Brightness

One horizontal Absolute Brightness slider, 0…100%, initial 5 percentage-point step for tuning. An intentional gesture sets the same requested absolute value for selected zones, retaining individual CCT; unselected zones unchanged. Touch without adjustment is inert. MIXED has no fictitious thumb position. 0% switches inspection output off without erasing CCT; increasing restores light at the saved CCT. No per-zone ON/OFF or APPLY. Rate-limit intermediate commands, send final value on valid release, display confirmed applied value and immediately invalidate old gestures on authority/lock change. No queued commands after exposure or recovery.

### 4 · CCT

One horizontal absolute slider with warm-to-cool white gradient and Kelvin value, initial 2700…6500 K / 100 K step, actual range from Hardware Profile. Apply to selected zones only, keeping their individual brightness; changing CCT at 0% never turns on a zone. Use same MIXED and live-update logic. Pi/Peripheral Controller own calibrated WW/CW mapping and limits; HUD never calculates PWM or claims measured light from a setpoint. No presets.

### 5 · Search Lighting MID/FAR

Two independent logical groups moving with CAM05, fixed CCT, each ON/OFF and Brightness 0…100%; both may be on. Routine tap of ON/OFF with existing feedback. OFF retains its brightness setting and changing that setting does not silently turn it on. At 0% light output is zero regardless of toggle. Use one shared Lighting Control HUD-09 from HUD-02 and HUD-03; navigation preserves both group values and ON/OFF rather than restoring old search-light settings. Represent MID as the wider and FAR as narrower beam; illumination drawing is illustrative, not measured optics. No extra light control groups.

### 6 · MAN / AUTO ownership

Inspection mode determines ownership; no separate lighting mode selector. In confirmed MAN, operator controls inspection Brightness and CCT; adaptive control does not write. In confirmed AUTO, Adaptive Lighting Manager controls pair brightness and applies §08 FIXED/ADAPTIVE CCT policy; inspection sliders are read-only and MID/FAR stay manually controllable subject to protections and capture lock. On MAN→AUTO, adapt gradually from current approved/applied values with fresh measurements. On AUTO→MAN, stop adaptation and expose current applied values; never restore old manual targets. Freeze all lighting that affects AF/exposure before final AF through all exposures, except higher-priority protection. Do not accumulate blocked manual changes; fresh gesture after unlocking. AUTO can resume adaptation only with fresh data and valid admission.

### 7 · Status, failures and recovery

Separate selection from applied/status indication. Show CCT/brightness illustratively from confirmed applied setpoints, off dimmed, restricted yellow, fault/protection red, unknown grey with ?. Do not show actual light output without measurement. Display the applied limit (e.g. 80% after requesting 100%) and existing notification reason. Local fault inhibits affected zone/group, healthy ones continue only within common-resource and SSM limits. Loss of camera statistics stops the affected pair's adaptation, preserving last safe light if permitted and marking invalid adaptation; other qualified pairs continue. An inspection frame with invalid/unconfirmed lighting is not automatically accepted; existing capture recovery applies. UART loss/MCU restart blocks affected controls, show unknown, discard prior commands; never assume actual light state. On recovery verify fresh state, readiness and permissions; MAN waits for fresh adjustment, AUTO adapts from new valid samples if program permits. No new Reset/Reconnect, logs or sounds; use SDH/SSM/YAS/System Status.

Grouped G2/G3: check navigation from LIGHT/menu, MAN neutralization, authorized AUTO continuation and access to STOP, no replay, correct eight-zone mapping, group selection/mixed/empty, absolute per-parameter updates, no unintended ON, preserved MID/FAR states, ownership transitions, exposure lock, partial limit/fault and recovery, role admission and screen fit. Hardware integration as §08; no implementation or tests claimed.

## 07 · Tuning & Verification — approved (5/5)

All values below are initial tuning candidates, not qualified hardware limits. Final geometry, icons, contrast and timings are refined on the actual terminal in D02.D. D02.C defines implementation contracts.

### 1 · Motion Joystick & Slide

| Parameter (800 × 600 reference) | Motion | Slide |
|---|---:|---:|
| Grip diameter / track | 26 px | 200 × 50 px |
| Acquisition | +10 px radial | 68 × 50 px central |
| Visual ring | 184 px | — |
| Usable throw | 40 px | ±40 px |
| Dead zone | Drive 10%, Turn 15% | 12.5% |
| Expo | Drive 40%, Turn 60% | 50% |
| Lateral speed fraction | — | 50% of Max Speed |

Independent geometry; preserve the minimum touch area from Design System. Direct Yaw preserves Turn sign across Drive reversals; the horizontal pivot sector suppresses only Drive. Slide remains independent. SCH fades the pure-pivot minimum increment over one minimum wheel-equivalent translation speed; ordinary mixed input retains its linear mapping. No HUD time smoothing. Motion Control owns ramps and SSM protections remain unchanged.

Terminal Profile owns UI geometry, dead zones and Expo; Wheel Profile owns Max Turn Rate and lateral speed fraction. Operator Settings owns Max Speed. Persist profiles between restarts; Developer changes only without active control gestures, validate against permitted limits, Reset to Defaults. No authority or commands restored.

### 2 · PTZ Joystick

At the same reference: 26 px grip, +10 px radial acquisition, 144 px visual ring, 40 px throw, Pan/Tilt dead zones 10% and Expo 60% each. Earlier SVG grip sizes are illustrative. Separate Pan Max Rate, Tilt Max Rate and Home Return Speed, calibrated after assembly. Automatic Precision Mode starts at 1/Z (10% at 10×); configurable rate-limit fraction at maximum optical zoom, not a minimum nonzero motion command. Exact curve constraints in D02.C. Direction-specific Soft Limits calibrated from actual stopping behavior; PTZ Hardware Profile on Pi owns limits, rates, HOME and precision parameters, Terminal Profile owns input geometry/curves. Existing diagnostic overlay shows input, normalized Pan/Tilt, requested rate, actual angles, zoom and active restrictions; hidden during normal operation.

### 3 · Timing, Animation & Response

Initial holds (ms): PAUSE 200; FINISH 3000; MAN/AUTO selector, MAN START/RESUME, INSPECT and HOME 400; AUTO START/RESUME 800. Existing one-shot, cancellation, pending and repeat protection rules apply. Ordinary navigation, camera selection and adjustment do not require a hold. Only Developer tuning within allowed limits. Both joysticks: ring appearance 80 ms, centre return 120 ms, dismissal delay from release 300 ms, fade 150 ms; Slide analogous return. Fresh touch interrupts animation and starts at neutral. Continuous input, release and protective cancellation never wait for animation or periodic tick. Active command updates 20 Hz (bench candidate); ordinary HUD telemetry 1 Hz with agreed per-signal exceptions. Reduce decorative effects first under load. One Timing & Animation group in Developer Settings.

### 4 · Adaptive Layout & Terminal Profiles

Landscape 4:3, 16:10, 16:9. Use existing Hybrid Layout and Contain, anchored elements, independent touch geometry, minimum hit sizes and no overlap; use extra width for observation. Automatically choose base profile from usable viewport on startup; Developer may adjust supported sizes, transparency and touch parameters through registered Terminal settings; layout positions changed in source. Cancel gestures before viewport/orientation/browser display changes, recalculate layout, require fresh input; inhibit manual control if mandatory controls cannot fit without conflicts. No per-ratio SVG requirement. Dedicated Android Terminal keeps PWA; verify fullscreen/kiosk, system bars, multitouch, thin gloves, lock, offline startup, reconnect and brightness. No separate native app without need.

### 5 · Acceptance & grouped verification

Reuse [G1–G3](Overview.md#a08--development-and-grouped-acceptance); no new standalone HUD campaign.

- G1: persistence/defaults, profile selection and invalid profile rejection, Hardware Profile limits, recovery without replay or automatic motion.
- G2 (physical dispatch disabled): straight tracking with thumb drift, both axis signs/thresholds/continuity/full throw, direct yaw through Drive reversal, horizontal sector continuity and profile-linked turn ceiling, Slide and wheel applicability, PTZ/HOME/limits/precision, simultaneous independent gestures, hold cancellation and one-shot dispatch, Lighting Control, navigation, Developer settings and role checks. Zero unintended commands in test cases, zero inside dead zones, full single-axis normalized input, no automatic yaw inversion, no conflicting active targets, at least 3 simultaneous contacts (target 5), no hold duplicate; bare hands and thin touchscreen gloves. Log input, processed output, unintended axis output and cancellation.
- G3: HUD 60 FPS; p95 frame interval ≤20 ms, feedback ≤50 ms, view transition ≤200 ms, local RTT ≤30 ms, ACK ≤100 ms; video ≥25 FPS, glass-to-glass latency ≤200 ms, using agreed A.07 measurement conditions. Concurrent video, telemetry, controls and Observer when available. No sustained memory growth, unbounded queues or lost critical events during test.
- Protected integration: actual low-speed response, turn precision, Mecanum combination, stopping time/distance, link loss, PTZ positioning/precision, limits and independent protections. TEST data and UI evidence do not qualify physical behavior.

Tune in order: geometry, throw, dead zones, Expo, motion/rates, timings, combined inspection conditions. Change one parameter or related group at a time; save verified profiles. Record evidence per §18, repeat uncertain or safety-related windows. All implementation, calibration and G1–G3/physical acceptance remain pending.

**D02.B.05 design complete.** The Mission lifecycle remains a separate review. Next Detailed Inspection HUD-03.

[Mission Lifecycle](MissionLifecycle.md) is the final D02.B policy.

Current mockups: [RUN](HUD-02_Main.svg) · [Touch](HUD02_Touch.svg) · [IDLE](HUD-02_IDLE.svg) · [PAUSE](HUD-02_PAUSE.svg) · [FINISH](HUD-02_Finish.svg).

Owner visual refinement, 27 December 2026: compact Mission Control Bar with read-only transparent program state at the right, dark Login, slightly lower Motion/PTZ anchors where clearance permits, centered HOME under PTZ readings, responsive Inspection Identity dialog. Preserve control target minimums, gesture geometry, command admission and protective behavior. Restore the former Start Offset and Max Speed editors as explicitly marked session-local TEST drafts in the uncommissioned Mission UI. They reset with the work context/new inspection and never alter Robot Logic, odometry, actual speed or physical limits; actual ownership remains a Mission/Configuration integration requirement. Start Offset draft editable only in confirmed IDLE; both editors require current control authority and synchronized access.
