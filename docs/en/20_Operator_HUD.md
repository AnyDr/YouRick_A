# 20 — Operator HUD

> **Implementation status (24 Dec 2026):** existing code is authoritative for Preview behavior. [Current checkpoint](../../web/Developing.md). The remaining design describes the intended complete system, not evidence of implementation or qualification.

[Русский](../ru/20_Operator_HUD.md) · English

> YORIK-A · Rev. 1.2 · 21.12.2026 · Common architecture and screen index. Visual evidence: 0.1.11-dev.

## 20.A — Graphics platform

### A.1. Purpose and architecture

Operator HUD is YORIK-A's own local browser application (SubS06). The interface is intended for controlling motion, inspection programs, cameras and lighting, viewing images and diagnostics. The main working mode is full-screen first-person video with minimal overlays (Video First). The terminal does not execute motion, mission, safety, photography or original storage algorithms.

| Component | Implementation |
|---|---|
| Environment | VS Code Remote SSH; dependency setup, build and runtime on Pi 5; Windows editor/terminal and browser only |
| Language and UI | TypeScript, React |
| Build | Vite; the robot serves compiled static files, without mandatory Node.js/Vite runtime |
| Graphics | HTML/CSS, SVG for icons, instruments and overlays |
| Web Backend | Python, FastAPI, Uvicorn, Pydantic; initially one worker |
| Icons | Lucide and custom SVG if necessary |
| Charts | ECharts when actually needed, not a mandatory Main HUD dependency |
| Configuration | JSON, versioned HUD profiles on Pi 5 |
| Repository | Git, commits and push to GitHub within common YORIK-A repository |
| Terminals | iPad mini 5 / Safari for development; Samsung Galaxy Tab Active for operation (model TBD); desktop browser |

Pi 5 provides Web Backend, HUD files and a separate video stream. The terminal browser renders HTML/CSS/SVG. Web Backend passes requests to SCH and receives displayed data from SDH. Local Wi-Fi, HTTPS/WSS, authentication and exclusive Control Lease according to chapter 19. Internet and cloud services are not required for operation. Codec and video transport are selected during actual integration; Vite development server is not used as the regular robot server.

Tool references: [React](https://react.dev/), [TypeScript](https://www.typescriptlang.org/), [Vite](https://vite.dev/), [Lucide](https://lucide.dev/). Specific versions are fixed during development after browser compatibility checks.

### A.2. Customization

Reuse React components, responsive anchors, design tokens, registered data/command bindings and supported Terminal Profile settings. Maintain layout, widget placement, properties and bindings in React/CSS/SVG and developer-maintained static configuration in the build. No runtime layout editor, arbitrary bindings, layout imports, scripts or visual builder. Retain permitted theme, font, crosshair, joystick geometry/sensitivity and other operational settings through Configuration Registry. Validate protected controls, viewport fit and source/data compatibility; a failed build inhibits control and is recovered by normal protected deployment of a known working version from Git. No automatic movement on recovery. [D02.A](../Build_Development/01_Operator_HUD/Overview.md) and [D02.B.01](../Build_Development/01_Operator_HUD/DesignSystem.md) define visual behavior.

HUD text must convey an actionable state, source, permission, warning or purpose. Omit generic development/TEST/Preview reminders; the explicitly approved Startup OPENING SOON artwork is a branding exception, not a status indicator. Retain explicit TEST provenance for fixture measurements, sample images, diagnostic archive material and local-only test functions; never present these as LIVE. Keep genuine readiness, unavailability, authority and safety warnings.

## 20.B — View structure

| ID | Name | Purpose |
|---|---|---|
| HUD-00 | [Startup & Connection](20C_Startup_Connection.md) | Startup / connection |
| HUD-01 | [Inspection Setup](20A_Inspection_Setup.md) | Object registration; displayed before Main HUD on initial connection |
| HUD-02 | [Main HUD](20G_Main_HUD.md) | Primary FPV screen; motion, inspection start, course camera and lighting |
| HUD-03 | [Detailed Inspection](20H_Detailed_Inspection.md) | Main HUD working mode with extended PTZ, zoom, lighting and capture |
| HUD-04 | [Media Viewer](20I_Media_Viewer.md) | Photo/video, annotation, return to invoking view (§20.F) |
| HUD-05 | [System Status](20B_System_Status.md) | Subsystem diagnostics, access from status tray and menu |
| HUD-06 | [Inspection Archive](20D_Inspection_Archive.md) | Archive, completeness, search, repeat capture, export |
| HUD-07 | [Settings](20E_Settings.md) | Robot and terminal settings; subsystem tabs |
| HUD-08 | [Developer Console](20F_Developer_Console.md) | Restricted service and control functions |
| HUD-09 | [Lighting Control](20J_Lighting_Control.md) | Dedicated inspection and search lighting screen, LIGHT and navigation menu |

No runtime HUD editor; Developer Console is a restricted screen. Each view is specified in its linked chapter. Help can be a simple local instruction. Camera, traction and communication settings do not require separate full-screen applications. Lighting Control is a dedicated screen within the same SPA.

The first controlling Operator enters HUD-01. Acknowledged omissions per §20A allow MAN and AUTO subject to valid mission registration and operational checks. Test images are not mixed with the regular inspection archive. Brief reconnect does not create a new mission or reset already entered data. After reconnection, control resumes only after checking state and obtaining a valid lease.


The HUD-08 identifier now denotes Developer Console; the former visual editor remains retired. [Historical SVG reference](../assets/HUD/Design_Reference/README.md).

## 20.C — HUD-02 Main HUD

[Main HUD](20G_Main_HUD.md)

### C.1. Appearance

[Main HUD](20G_Main_HUD.md)

### C.2. Top Status Tray

All indicators are based on actual SDH data and communication state, not local values assigned upon button press. Icons are clickable and open a compact summary and, if necessary, navigation to HUD-05. Devices of the same kind have brief readable labels.

| Icon | Display / functionality | On press |
|---|---|---|
| Wi-Fi | Recognizable Wi-Fi symbol and 0–100% link quality, dynamic color | SSID, RSSI in dBm, band/channel, link bitrate, RTT/loss and video parameters if measured |
| DJI Battery | Percentage inside battery outline, DJI label; traction battery | Charge, voltage, current, temperature and status when available from original system |
| Battery A | Percentage inside outline, A label; Makita LXT slot A | Charge, voltage, current, temperature, presence, protection and diagnostic communication via YBMS |
| Battery B | Same as A, independent slot B | Same as A |
| TERM | Terminal battery percentage inside outline, TERM label; — when unavailable | Terminal battery and charging status when supported; acquisition and platform compatibility to be verified |
| Safety | Shield with current SSM safety/restriction symbol; Inspector/Developer only | Open HUD-05 Events, Active Only |
| Camera | Recognizable camera outline with lens, availability counter, e.g. 5/5 | Camera list, active camera, AF/capture readiness, video stream state, available resolution/FPS/zoom |
| Computing | Microchip icon; combined fresh OS Computing and filesystem capacity, green only with coherent normal observations; yellow for incomplete/warning, red for invalid/critical, gray unknown | Computing; actual Storage writer and Safety readiness are separate |
| Audio | Speaker with 1–3 arcs according to volume; crossed out in Mute | Volume, Mute, YAS voice notification mode |
| Menu | Three horizontal lines | Setup, Lighting Control, System Status, Archive, Settings, Help, locked Developer Console, Logout, normal Shutdown Robot with confirmation |

Safety summarizes current SSM evidence, not Logger history. Gray ? means unknown/unavailable; yellow ! current restriction or degradation; red ! confirmed critical condition; green check qualified normal. Current deny-only SSM supports gray/yellow only; acknowledgment does not prove normal health. Observer has no Safety indicator or Events access. Never mask an active critical restriction. New alerts pulse gently, acknowledged alerts stay steady. Escalation restarts pulse and sound. Orange stays local to Wi-Fi/battery. Show critical restrictions and E-STOP explicitly even in full screen.

Initial visual scale for Wi-Fi: green 80–100%, yellow 50–79%, orange 25–49%, red 0–24% while the link is still valid; gray for SIGNAL LOST or unavailable measurements. These are display thresholds, not motion permission thresholds. Conversion of measured RSSI/link quality to percentages and indicator availability are verified on hardware. Do not confuse link rate with actual throughput or quality percentage with delivery probability. Battery charge limits and protection thresholds come from YBMS/DJI and SSM, not HUD styling. If SOC is unavailable, show `—`, not a fictitious percentage. Battery absence differs from data loss.

CAM is green if required cameras are ready and corresponding data current; yellow for degradation/partial unavailability; red for failure of required function; gray for SIGNAL LOST. Camera readiness is not proof of each frame being saved. MEM OK means normal storage is available, not presence of a specific saved file. AF, capture and storage errors are reported as separate events with cause. No separate permanent interval capture icon.

On communication loss or stale values, do not leave a green icon and present last-known data as current. Last known values are allowed in details with age/invalidity flag. The audio icon reflects actual YAS setting; muting audio does not alter safety logic.

### C.3. Inspection modes and program

[Main HUD](20G_Main_HUD.md)

### C.4. Video and navigation

[Main HUD](20G_Main_HUD.md)

### C.5. Motion controls

[Main HUD](20G_Main_HUD.md)

### C.6. Distance and speed

[Main HUD](20G_Main_HUD.md)

### C.7. Course PTZ Correction

[Main HUD](20G_Main_HUD.md)

### C.8. Lighting Control (HUD-09)

[Lighting Control](20J_Lighting_Control.md)

### C.9. Popups and interaction

| Trigger | View | Closing rule |
|---|---|---|
| Wi-Fi / Battery / CAM / Computing / Audio | Compact summary; navigate to corresponding System Status section | ×, return; do not retain stale data as current |
| LIGHT | HUD-09 Lighting Control screen | Back/Home; light retains confirmed state |
| Max Speed | Percentage picker 25/50/75/100 | APPLY submits revision-fenced SCH request; ×/Cancel without applying |
| Distance | Start Offset editor | Apply / Cancel, tap outside to collapse |
| PTZ Ball | Nonmodal XY overlay | Release → zero PTZ command, retain angle, then hide ring |
| INSPECT | HUD-03 | Return to Main HUD and course mode according to HUD-03 rules |
| Menu | Compact navigation | Close after selection or cancellation |

Ordinary popups do not require separate routes or processes. One active modal popup at a time is sufficient; do not open chains of overlapping dialogs. Inactive/hidden controls do not accept touches. Active program and restrictions must be visible, access to PAUSE must not be blocked by dialog. When a modal covers motion controls, cancel active gestures; if selected dialog requires stopping AUTO, Robot Logic/SCH does it, not a DOM change. Mockups show background through the window; working sizes/contrast are verified on target terminals.

Approved initial tuning, profile ownership, holds, terminal layout and grouped acceptance: [D02.B.05.07](../Build_Development/01_Operator_HUD/MainHUD.md#07--tuning--verification--approved-55). Calibration and physical tests remain pending.

### C.10. Data and action contracts

The names below are conceptual contract groups, not a declaration of existing APIs, topic names or GPIOs. Specific identifiers, types and schemas are part of the common YCL/Web Backend contract in chapter 19. All actions pass SCH authorization; UI is not a protective loop.

| Group | SDH data / actual state | Permitted requests via Backend → SCH |
|---|---|---|
| Connection | Session, lease, validity, link metrics, video freshness | Acquire/release control lease under existing rules |
| Program | Mode, execution state, readiness, mission identity, inhibit causes | MAN/AUTO selection, START, PAUSE, RESUME, FINISH, Panorama Capture |
| Motion | Wheel profile, pose/distance validity, applied setpoint, speed estimate, limits | Latest-value longitudinal/lateral/yaw, max speed request, pre-start offset request |
| Camera/PTZ | Availability, camera mode, AF, stream state, actual angles/zoom if available | Course/detailed mode request, PTZ rate, HOME; capture/zoom in HUD-03 |
| Lighting | Per-zone CCT/brightness applied, availability, fault; PTZ light status MID/FAR | Set CCT/brightness for selected IDs, separate MID/FAR ON/OFF/brightness |
| System | SSM, battery, storage, YAS, capabilities, health | Permitted YAS settings, normal shutdown, specified recovery actions |

After connecting, obtain fresh snapshot and capability profile. SDH validity and age are mandatory; disappearance of device/session changes availability and indication. Appearance does not replace command validation. Display actual state and accepted limit, not HTTP acknowledgement or button press. Configuration/start commands have request ID, confirmation and error; motion/PTZ rate are bounded latest-value commands with TTL. Restarting and recovering control after reconnect require new deliberate actions. Backend does not give browser direct CAN/UART/PWM access or privileged shell commands.

## 20.D — Implementation and practical parameters

Main HUD, Detailed Inspection and Media Viewer are created within `web/` of the existing repository. Reusable components StatusTray, ModeControls, VideoSurface, MotionJoystick, SlideSlider, PTZJoystick, DistanceSpeed, LightingControl, SpeedPicker and a simple navigation container are sufficient. Names illustrate responsibility separation, not a requirement for a separate process, package or extra library for each component. Permission and mission logic remain in chapter 19 and Robot Logic.

SVG mockups are editable vector sources in `../assets/20_HUD_assets/` alongside the document, with ordinary relative Markdown links for GitHub. Reference viewport 800 × 600; background, colors and readings are illustrative. In the working application, elements are implemented as HTML/CSS/SVG components, not one monolithic SVG over video. In particular touch input, actual picker, pointer capture and bindings are implemented in React; vector mockups are static.

Determine during practical integration: compatible browser/library versions, video resolution and latency, touch sizes and scaling, link quality and color thresholds, actual SOC data, verified chassis range/limits, PTZ speed and angles, slider expansion and sensitivity parameters, physical zone numbering and CCT calibration. In Robot Logic determine capture interval, stop sequence, MAN pause, exact Detailed Inspection transitions according to 20.E and interaction between manual/adaptive lighting. No new mandatory test environments: at existing integration stages verify touch/release/link loss, program transitions, absence of jump during slider expansion, preservation of unselected zones, both PTZ light control points, actual data display and iPad/Android operation. Do not consider operation in a real blade safe until actual safe traction response to Pi/CAN failure and physical retrieval conditions are verified. Independent hardware traction inhibition is not provided.

Related documents: [19 — Software Architecture](19_Software_Architecture.md), [16 — Safety and Diagnostics](16_Safety_and_Diagnostics.md), [15 — Battery Management](15_Battery_Management_System.md), [17 — Audio System](17_Audio_System.md), [18 — System Integration](18_System_Integration.md), chapter 05 Inspection Cameras. The specific camera chapter file in the current working package may have a version suffix. Detailed specification of HUD-01, HUD-05…HUD-08 and Robot Logic is expanded during design.


## 20.E — HUD-03 Detailed Inspection

[Detailed Inspection](20H_Detailed_Inspection.md)

### E.1. Entry, exit and controls

[Detailed Inspection](20H_Detailed_Inspection.md)

### E.2. Capture and recovery

[Detailed Inspection](20H_Detailed_Inspection.md)

## 20.F — HUD-04 Media Viewer

[Media Viewer](20I_Media_Viewer.md)

### F.1. Practical HUD-03 / HUD-04 implementation parameters

[Media Viewer](20I_Media_Viewer.md)
