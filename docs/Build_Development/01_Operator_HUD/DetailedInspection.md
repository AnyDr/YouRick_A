# D02.B.06 · HUD-03 Detailed Inspection

[Русский](DetailedInspection.ru.md) · [Progress](Developing.md) · [Main HUD](MainHUD.md) · [§20.E](../../en/20_Operator_HUD.md)

Design approved (7/7). Implementation, calibration and verification pending.

## 1 · Architecture & layout

Specialized view of Main HUD, not a separate application. Prioritize camera image with Contain + Adaptive HUD. Reuse translucent Motion and PTZ joysticks, compatible Slide, LIGHT and shared controls. Show only SLOW DRIVE, AF, Optical Zoom, CAPTURE, × and inherited crosshair (Developer can disable). No Status Tray, Mission Control Bar, Distance, Max Speed/Actual Speed, HOME, PTZ LIGHT, angle readings or routine notification popups. Background monitoring, protection and immediate critical warning display remain active independently of screen. Program controls only in HUD-02.

![Static reference](HUD-03_Detailed_Inspection.svg)

800 × 600 reference, contained illustrative 16:9 video, neutral controls, sample zoom/AF. Exact sizing, contrast and positions verified on terminal; not a working HUD or real image. Earlier [layout](../../assets/20_HUD_assets/20_08_Detailed_Inspection.svg) and [PTZ popup](../../assets/20_HUD_assets/20_09_Detailed_PTZ_Light.svg) are historical.

## 2 · Entry, exit & context

Hold INSPECT 400 ms initial, one-shot. Cancel old gestures, stop chassis, confirm applicable PAUSE/standstill/control admission before manual detailed operation. IDLE remains IDLE; MAN/AUTO program stays locked in PAUSE, no automatic transfer or resumption. Pi retains one Inspection Context in current Mission: Requested Position at qualified hold start, Actual Stop Position after verified standstill (both with timestamps/validity), mode, progress/plan and last complete panorama, Max Speed, applied inspection lighting and applicable camera settings. No Snapshot, separate entry history or tablet mirror; use existing event log.

× ordinary tap cancels motion/PTZ, requests course HOME and optical 1×, restores applicable camera settings and prior inspection lighting only as permitted, preserves latest MID/FAR states. Restore ordinary speed after confirmed transition; return HUD-02 PAUSE/IDLE without automatic motion. × remains available even if camera/PTZ return fails; report failure in HUD-02, retain applicable restrictions and do not claim HOME. MAN reports missed stations (unknown if unassessable); operator chooses fresh gesture. AUTO explicit RESUME targets next required station after last fully complete one subject to §21. No return to previous completed station.

## 3 · Motion

Reuse HUD-02 profile, gesture/cancellation rules, Dead Zone/Expo, Automotive Steering and independent Slide/PTZ. Detailed Drive ceiling = 50% of operator Max Speed in HUD-02 before separate restrictions; Slide initially 50% of reduced Drive ceiling for compatible Mecanum profile (use its configured lateral fraction), Turn = 50% of ordinary Max Turn Rate (Developer tuning). Enforce all wheel/vector, actuator, lease and SSM limits independently; no additional speed limit derived from angle or zoom. No fixed 0.10 m/s; no speed adjustment/readout here. SLOW DRIVE indicates detailed mode, not measured speed. CAPTURE cancels gestures, confirms stationary chassis/PTZ before exposure and requires fresh gesture after viewing.

## 4 · PTZ, Optical Zoom & AF

Reuse Rate Control, independent Pan/Tilt, calibrated Soft Limits, Precision Mode 1/Z initial curve, fault handling and existing profile. No HOME or angle display. Vertical translucent absolute optical zoom slider, initial 1–10×, retain setpoint on release; effective range and supported control/feedback from camera. Show confirmed actual magnification; if unavailable distinguish setpoint/unknown, no fictitious absolute telemetry. Relative-only camera adapter uses supported commands. No Digital Zoom. Prefer supported continuous AF in live view, separate final AF on every capture; no manual focus yet. AF READY white only if confirmed, FOCUSING pulse, FAIL red, UNKNOWN grey AF?. Verify UVC capabilities; no fictitious AF area or confirmation. Crosshair centred on calibrated optical axis.

## 5 · Lighting

Only LIGHT opens shared HUD-09; Back returns to caller, old gestures cancelled on entry/return. If navigation exits Detailed Inspection to Main HUD, apply the same confirmed exit transition as ×; lighting navigation cannot resume the program. No compact PTZ popup or duplicated state. Latest MID/FAR retained across HUDs. Inspection illumination follows approved MAN/AUTO ownership and exposure lock; paused AUTO does not grant manual inspection-light ownership. Freeze affected lighting during final AF/exposure; protection overrides, no delayed blocked commands.

## 6 · Capture & storage

Translucent circular shutter, hold 400 ms initial, animated perimeter, one-shot; no duplicate while pending. READY white, PROCESSING pulsing, SAVED briefly green, FAIL red + reason. Cancel gestures; confirm stationary chassis and PTZ; freeze lighting/zoom, final AF and exposure, get maximum supported quality frame, save original and metadata on NVMe through Storage Service. Open HUD-04 only on durable commit. Prefer native full-resolution still; otherwise frame from maximum supported video mode with source identified, no HUD screenshot or browser recompression. If a required condition is unconfirmed or save fails, report failure; no successful state from an ACK or displayed image. Verify actual AF support.

Use existing Mission ID, Capture ID/Frame ID and Blade S/N, capture time, Blade Station, pose/orientation, measured Pan/Tilt, supported optical zoom and exposure/camera parameters, applied lighting and all available capture-time telemetry with source/validity. Missing is not zero; unregistered material kept as TEST separately. New intentional capture creates new original without auto-overwrite. Viewer returns to HUD-03, preserving achieved orientation/zoom/lighting; fresh manual gesture required.

## 7 · Failure & acceptance

VIDEO LOST/FROZEN explicit. Existing direct-sight policy: camera loss alone does not inhibit otherwise permitted manual return with adequate direct observation; AUTO paused, protection overrides. PTZ affected axis unavailable, AF/capture failure local indicator, critical alerts visible without tray; no special diagnostics. Reconnect reconcile Mission, actual camera/light states and Capture ID (query durable outcome if ACK lost); no replay, no duplicate, fresh authorized input. Exit remains available on PTZ failure per §2.

Reuse G1: recovery, context, sources. G2: entry/exit, reduced Drive/Turn/Slide, gestures, PTZ/zoom/AF and limits, shared LIGHT, one-shot capture, durable save/Viewer, no auto-resume, no duplicate, critical warnings with hidden tray. G3: latency/load and repeated transitions. Hardware separately verifies stationary confirmation, speed/stopping, camera controls, optical quality, AF and calibrated PTZ. Grouped evidence per §18; no tests claimed.

[Mission Lifecycle](MissionLifecycle.md) is the final D02.B policy.
