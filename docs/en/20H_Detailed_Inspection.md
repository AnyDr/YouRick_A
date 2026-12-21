# 20H — Detailed Inspection (HUD-03)

[RU](../ru/20H_Detailed_Inspection.md) · [HUD index](20_Operator_HUD.md)


## Current visual reference

> **Implemented visual reference · 0.1.11-dev · 21 December 2026.** Owner-provided iPad screenshots. TEST fixtures are not real robot measurements or operational permission. OS values, where marked LIVE · OS, were observed at capture time. Screenshots do not qualify hardware, control, transport, persistence or safety. Earlier SVG drawings below are historical design references, not current screenshots.

![Detailed inspection](../assets/HUD/Screenshots/IMG_2296.webp)

**Implementation boundary:** TEST zoom and lighting context only; Pi-owned stop/context, verified standstill/control transfer, reduced limits, optical zoom/AF, PTZ soft limits, capture admission and durable save, restore confirmation and independent critical alerts pending.

Detailed approved design and outstanding contracts: [DetailedInspection](../Build_Development/01_Operator_HUD/DetailedInspection.md).

## 20.E — HUD-03 Detailed Inspection

[Approved detailed design (7/7)](../Build_Development/01_Operator_HUD/DetailedInspection.md) takes precedence over earlier sketches.

[SVG · Detailed Inspection](../Build_Development/01_Operator_HUD/HUD-03_Detailed_Inspection.svg)

**Fig. 20.8.** Static reference, illustrative blade surface and readings. Specialized Main HUD view: no Status Tray, Mission Control Bar, speed/distance readings, HOME, PTZ LIGHT or routine popups. Background diagnostics/protection and critical warnings remain active. Motion Joystick, compatible Slide, PTZ Joystick, SLOW DRIVE, LIGHT (shared HUD-09), Optical Zoom, AF, CAPTURE, crosshair and × only. Legacy figures 20.8/20.9 are historical; no separate lighting popup.

### E.1. Entry, exit and controls

INSPECT (initial 400 ms hold) cancels gestures, confirms stop/pause and manual admission; IDLE or PAUSE persists. One Pi-owned Inspection Context retains requested/actual stop position, plan/progress, mode, speed, inspection lighting and camera settings; no snapshot. Drive ceiling 50% of ordinary operator Max Speed, Slide profile fraction of reduced limit (initial 50%), Turn 50% of ordinary Max Turn Rate (tunable); independent limits apply. Reuse gestures and Automotive Steering, no angle/zoom-dependent chassis cap. PTZ Rate Control, Precision Mode, Soft Limits; vertical absolute Optical Zoom, initial 1–10× subject to camera support, no digital zoom. Supported continuous AF, final AF on capture; distinguish confirmed/unknown feedback.

× ordinary tap cancels gestures, requests course HOME and optical 1×, restores applicable previous camera/inspection light settings, retains latest MID/FAR; ordinary speed only after confirmed transition. Remains available on PTZ failure, report cause and retain restrictions; no false HOME. Program PAUSE/IDLE, no auto-resume. MAN reports missed stations, AUTO explicit RESUME targets next required station per §21.

### E.2. Capture and recovery

CAPTURE hold (initial 400 ms) once; confirm standstill of chassis/PTZ, freeze affected lighting/zoom, final AF/exposure, native full-resolution original or maximum supported video frame (identify source), save to NVMe with available capture-time telemetry and metadata. No HUD screenshot/recompression. HUD-04 opens only on durable confirmation; no duplicate or auto-overwrite. Return to HUD-03 with achieved camera/light state and fresh gesture. Unregistered material separately TEST. Failure local indication and critical alerts; video loss policy C.4 unchanged. On recovery reconcile Mission, state and Capture ID before new input. G1–G3 and physical tests pending.



[Shared implementation parameters](20I_Media_Viewer.md).
