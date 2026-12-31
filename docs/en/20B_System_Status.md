# 20B — System Status (HUD-05) & Navigation

> **Implementation status (24 Dec 2026):** existing code is authoritative for Preview behavior. [Current checkpoint](../../web/Developing.md). The remaining design describes the intended complete system, not evidence of implementation or qualification.


Approved detailed design: [HUD-05](../Build_Development/01_Operator_HUD/SystemStatus.md). Detailed diagnostics reference: [SVG](../Build_Development/01_Operator_HUD/HUD-05_Parameter_Details.svg).

[Русский](../ru/20B_System_Status.md) · English

> YORIK-A · Rev. 1.0 · Diagnostics, wheel profile selection and common Operator HUD navigation. All SVG values are illustrative; the mockups do not establish hardware telemetry availability.



## Current visual reference

> **Implemented visual reference · 0.1.11-dev · 21 December 2026.** Owner-provided iPad screenshots. TEST fixtures are not real robot measurements or operational permission. OS values, where marked LIVE · OS, were observed at capture time. Screenshots do not qualify hardware, control, transport, persistence or safety. Earlier SVG drawings below are historical design references, not current screenshots.

![Overview](../assets/HUD/Screenshots/IMG_2264.png)

![Power — AUX](../assets/HUD/Screenshots/IMG_2265.png)

![Power — traction / terminal](../assets/HUD/Screenshots/IMG_2266.png)

![Computing](../assets/HUD/Screenshots/IMG_2267.png)

![Computing — services](../assets/HUD/Screenshots/IMG_2268.png)

![Motion](../assets/HUD/Screenshots/IMG_2269.png)

![Motion — controller](../assets/HUD/Screenshots/IMG_2270.png)

![Vision](../assets/HUD/Screenshots/IMG_2271.png)

![Vision — capture](../assets/HUD/Screenshots/IMG_2272.png)

![Navigation](../assets/HUD/Screenshots/IMG_2273.png)

![Peripherals](../assets/HUD/Screenshots/IMG_2274.png)

![Peripherals — lighting](../assets/HUD/Screenshots/IMG_2275.png)

![Network](../assets/HUD/Screenshots/IMG_2276.png)

![Events](../assets/HUD/Screenshots/IMG_2277.png)

**Implementation boundary:** Nine tabs; see current Web handover for qualified Core, Computing/Network and CAM01 diagnostic scope. Inspector Events History reads LIVE Logger; Active Only uses current SSM, UTC release target PASS (see Logger handover). Observer denied. Extended RTC/SMART, detailed diagnostics/Data Explorer, wheel transaction, ACK/export and remote battery data remain pending.

Detailed approved design and outstanding contracts: [SystemStatus](../Build_Development/01_Operator_HUD/SystemStatus.md).

## 20B.1. Common navigation

[SVG · Navigation Drawer](../assets/20B_HUD_assets/20B_11_Navigation_Drawer.svg)

The React SPA uses the common AppShell, StatusTray, NavigationDrawer, ScreenManager, OverlayManager and shared state. Navigation between pages does not reload the application or require recreation of the WebSocket. SDH is the source of actual data; commands go through Web Backend and SCH. In the baseline implementation, current screen state and navigation history are sufficient; a separate routing library is not mandatory. Mission context and connection state belong to the common shell, not to an individual screen.

| Element | Action / change |
|---|---|
| Access level | Show the confirmed OBSERVER / INSPECTOR / DEVELOPER immediately left of the menu button wherever present (Inspector is the UI label for Operator). Update on role changes. Developer privileges alone do not imply a Control Lease. |
| Menu (three bars at right of Status Tray) | Opens a translucent right-hand drawer approximately one-third of the screen width; icon changes to × when open |
| Main HUD | Return to FPV |
| Lighting Control | HUD-09, full-screen inspection and search lighting per §20.C.8 |
| Inspection Setup | Register/select object |
| System Status | Diagnostics, Overview by default |
| Inspection Archive | Archive and export |
| Settings | Settings |
| Developer Console | Always visible, locked before authorization; tap opens PIN popup, successful entry opens Console. |
| Logout | Ends session, owner releases control safely; return HUD-00 |
| Power (Preview) | Isolated Pi Restart/Shutdown, synchronized Inspector/Developer owning current lease; full §19.L robot shutdown not implemented |
| Help | Simple local operator instructions; no separate application |
| Back | Previous page/context; close top overlay before navigating |
| Home | Directly to Main HUD |
| Current menu item | Highlighted; does not change program mode |
| Status Tray | Safety opens active Events, device cards link to their tabs. System Status menu opens Overview |
| Tabs | Change contents of one page, highlight active tab |

HUD-00 opens on startup/recovery and is absent from the menu. HUD-03 opens via INSPECT, HUD-04 via CAPTURE, HUD-01 photo review or Archive Inspections/Files; closing returns to the invoking view. Media Viewer follows §20.F for tray visibility. Parameter popups are not separate pages; HUD-09 is a dedicated screen. Do not use swipes across the working screen for navigation. Menu side, width, opacity, item order and appearance are configurable within permitted limits; access to Main HUD and critical functions is not hidden.

Menu and internal navigation clear manual gestures and neutralize MAN. No program STOP on navigation. Authorized AUTO continues on permitted auxiliary screens while supervision and operating conditions remain valid. Covered controls are inactive. Retain the view context without replaying setpoints. Pause unused client video without interrupting capture. Confirm discard or cancellation before leaving unfinished work, await the result and complete protected writes.

Show Mission Control Bar below the tray on auxiliary screens during RUN/PAUSE only, except the clean viewer (§20.F). Shift content only while visible. Keep PAUSE/FINISH accessible. Verify each page with source-level test states without granting command rights.

Controller background, screen lock or control loss triggers robot-side stop with watchdog fallback. Active mission to PAUSE, otherwise IDLE. Confirm standstill and hold separately. Never infer standstill from missing data or resume on reconnect. Independent traction protection remains subject to §§16/19.

## 20B.2. Diagnostic shell

System Status is one screen with nine tabs: Overview, Power, Computing, Motion, Vision, Navigation, Peripherals, Network, Events. Common top Status Tray, Back, Home, Menu. Dark readable background, scrollable content, active tab highlighted in blue. Operator and Observer see permitted basic live data. Detailed Parameter Table, TimeSeriesChart and Data Explorer are Developer-only in the UI; compact passive summary traces may remain. Existing role-specific Backend read restrictions remain; Events is not available to Observer. Existing command authorization remains. Auto-refresh without Refresh. Predominantly read-only; authorized Wheel Profile transactions and authorized Inspector/Developer diagnostic Test Capture are the limited exceptions. Acknowledging an event and exporting do not clear protection.

### 20B.3. Overview

[SVG · Overview](../assets/20B_HUD_assets/20B_01_Overview.svg)

| Element | Function |
|---|---|
| SSM overall | NORMAL/NOTICE green, WARNING/DEGRADED yellow, CRITICAL red; UNKNOWN/OFFLINE gray if reliable SSM status is unavailable |
| Active warning | Highest-priority cause, count, functional impact, View event → Events with filter |
| Propulsion | 4 motors, readiness → Motion |
| Autonomous Power | A/B, redundancy → Power |
| Computing | CPU, temperature, available RAM → Computing |
| Storage | Actual partition usage and save status → Computing |
| Vision | Cameras and availability → Vision |
| Navigation | LiDAR, IMU, odometry → Navigation |
| Peripherals | ESP32, PTZ, lighting → Peripherals |
| YAS Audio | Audio service and status → Peripherals |
| Network | Link quality/RTT → Network |
| Operation Permissions | MANUAL/AUTO/INSPECT/PTZ/LIGHT/EXPORT; permitted, limited, inhibited or unknown; click for restriction cause; not a permission toggle |
| E-STOP / Control owner | Pi NC input state and current lease owner; not evidence of independent stopping |
| Uptime / Data age | Operating time and age of current snapshot |

### 20B.4. Power

[SVG · Power](../assets/20B_HUD_assets/20B_02_Power.svg)

The primary Power block contains four separately identified batteries: Makita A and B (AUX/YBMS), DJI (traction) and Remote (operator terminal). Display the YBMS and YPS power management/distribution diagnostics together below; unsensed rails are not independent measured systems. Do not combine energy from independent domains. Developer may open all available parameters, including numeric measurement history. The tray and Power card charge indicators use green for valid 40–100%, orange for 20–<40%, red for 0–<20%, and gray for absent, invalid or stale live SOC. TEST values never establish an actual battery charge state.

| Device | Complete list of target data |
|---|---|
| Makita A/B | Presence, Slot ID, ROM ID/serial, model, nominal Ah, cycle count, Health Raw/Charge Raw, SoC/SoH only with validated algorithm, terminal V, pack V, signed current A, power W, consumed energy Wh, internal °C, C1…C5 V, max cell imbalance mV, overload/overdischarge counters, Protect+ fault/available signals, diagnostic status, timestamp/validity/errors |
| YBMS | Channel A/B available/discharging, diagnostic MCU, link, protection events, hot-swap readiness, estimated runtime if a reliable model exists |
| YPS | VBAT, 5.1 V Pi, 5 V peripheral, 12 V; actual voltage/current/temperature/protection/undervoltage only if measured, total source current and power |
| DJI | SoC, voltage V, current A, temperature °C, protection/diagnostic data, CAN and controller readiness if exposed |

P=V×I (W), Wh is integrated over time in hours; total source power is not exactly equal to power at the YBMS output. Voltage of one battery does not replace VBAT measurement. Slot and battery identifier are distinct; history is not mixed when batteries are replaced. Hot-swap READY/NOT READY/UNKNOWN is determined by qualified criteria for the remaining source's availability under load, not by the presence of two batteries. Absence of diagnostic communication does not imply absence of a battery. Rails without sensors show only the explicitly labeled nominal value or N/A, not fictitious measurements.

### 20B.5. Computing

[SVG · Computing](../assets/20B_HUD_assets/20B_03_Computing.svg)

| Group | Parameters |
|---|---|
| Raspberry Pi 5 | Total CPU and per-core %, frequency MHz, CPU °C, thermal throttling, undervoltage/current and historical flags, RAM used/available MB/GB, swap MB, cooler RPM, uptime, OS/kernel/build/Git revision, last reboot reason if available, system date/time, RTC state and clock validity/sync source |
| NVMe | System/data partition total/free/used GB/%; mount; filesystem state; temperature °C; SMART health, percentage used, data read/written GB/TB, media errors, unsafe shutdowns, write rate MB/s, queue, latency ms, last successful save timestamp, pending export count/GB |
| Service Monitor | State, version, uptime, heartbeat age, CPU/RAM, threads, restart count, queues, timeouts, last error for each actual service/process; CPU normalization must be explicitly defined |
| SDH | Messages/s, bytes/s, publishers/subscribers, stale datasets, validation errors |
| SCH | Received/authorized/rejected/timeout commands, queue lengths, active operations, latency and applied status |
| SSM | Safety events, functional inhibits, state validity |
| SRM | Applied resource profile, CPU/RAM limits, pressure/throttling |
| Data Explorer (Developer UI) | Search by Data ID/name/source; value, units, owner, timestamp, age, validity, schema revision. Read-only, no arbitrary commands |

Detailed charts and expanded service parameter rows are available after Developer Authorization. Separate indicators for system and data partitions. Do not interpret low RAM utilization or lack of SMART errors as a guarantee of health. Do not display logical services as independent processes when the actual implementation combines them.

System filesystem capacity composition uses muted red for used, muted amber for reserved/unavailable and muted green for available; numbers and labels remain explicit. This is capacity composition, not a severity or RAM reservation indicator.

### 20B.6. Motion

**Implemented Motion view:** original DJI Mecanum only; four encoder-derived wheel RPM/directions, real supported ESC, velocity, IMU and Motion status from Registry 11, unavailable fields explicitly marked. Beneath the chassis diagram the live Reset Fault button is green No faults, red Reset, gray unavailable and animated pending; authorized request admission does not claim fault cleared. The current native fault and transport/STOP readiness determine button state. Alternative profile selection and per-motor current/temperature or physical distance are not qualified LIVE functions.

[SVG · Motion](../assets/20B_HUD_assets/20B_04_Motion.svg)

Top-view diagram with four wheels FL/FR/RL/RR; each wheel opens a motor card. Chassis heading and speed signs must match the actual coordinate system.

| Group | Parameters |
|---|---|
| Motor/ESC FL FR RL RR | State, requested/actual RPM, direction, current A if unit is confirmed, temperature °C, encoder ticks/counts, speed error RPM, telemetry age ms, errors/timeouts |
| Kinematics | Applied wheel profile/revision, diameter mm, requested/actual vx/vy m/s, yaw rate °/s, Blade Station and Start Offset m, Travelled Distance if implemented, effective max speed m/s, lateral permission, motion watchdog |
| DJI MC / CAN | Controller readiness, nodes, bitrate, message rate, RX/TX errors, bus-off, timeouts, feedback age, stop request/ACK/result/actual stationary evidence |

#### Wheel Profile — contextual selector

[SVG · Wheel Profile](../assets/20B_HUD_assets/20B_10_Wheel_Profile.svg)

The active profile is always visible. Change profile opens a dropdown list with an easily recognizable thumbnail of each wheel type registered in the catalog, its name and supported axes. Four physical profiles: DJI Mecanum, goBILDA GripForce Mecanum, GripForce Gecko and All-Terrain. Two kinematic models, Mecanum and Skid Steering. The retained SVG shows two illustrative categories, not an exhaustive list of sets. Thumbnails in the original SVG are illustrative; actual set images are used during UI implementation after mechanical selection; the original mockup is retained. Additional types are added as profile data without changing the component. Cancel changes nothing; Apply confirms physical replacement. Apply is prohibited during an incomplete program, motion, lack of authorization or invalid configuration. After stopping and checking the expected revision, the request goes through SCH/Config Manager; Motion Service applies a verified diameter, kinematics and odometry profile; only the confirmed active revision is displayed in HUD and saved. On error, retain the previous confirmed profile or inhibit motion until reconciliation; do not mix parameters. For conventional wheels, Slide is hidden on HUD-02/03 and lateral motion is prohibited in SCH and the execution layer. Old odometry/metadata are not recalculated. Changes require new referencing if necessary. The operator confirms the physical set; HUD does not claim automatic wheel recognition. Diameters, coefficients and permitted speeds come from validated hardware/calibration profiles. Motion settings in HUD-07 lead here; there is no second independent selector.

### 20B.7. Vision

[SVG · Vision](../assets/20B_HUD_assets/20B_05_Vision.svg)

| Group | Parameters |
|---|---|
| CAM01/02 | Pi 5 CSI, Camera Module 3 |
| CAM03/04 | Pi Zero 2 W over USB gadget Ethernet, Camera Module 3 |
| CAM05 | IADIY UVC, course/PTZ; live stream and optical zoom |
| Each camera | ID/model/link, availability, capture state (idle/focusing/capturing/error), AF mode/result, lens position if supported, resolution px, exposure µs/ms, analogue/digital gain, white balance/gains, last capture duration ms, counts and failed captures, last saved Frame ID, transfer/save result, capture timestamp, validity/age; CAM05 actual optical zoom if supported, FPS and stream age |
| Each Pi Zero | Heartbeat, CPU %, °C, RAM MB, temporary storage MB, spool/pending count, transfer MB/s, retries, last transfer timestamp, service state, time sync validity/offset if measured |
| Capture statistics | Expected/accepted/saved/failed/missing slots, last cycle duration, pending transfer; distinguished from test captures |

One compact interactive horizontal row: CAM05 course/PTZ on the left, CAM01–04 inspection on the right, with a visual separator and the approved availability colors. Tap a camera to open its selected-source modal (Photo and Close only); show live video only when available, otherwise explicit source state. The Photo button reuses the Main HUD icon, not its panorama command. Use a consistent compact detail layout for all five cameras, fitting the tablet viewport in normal orientation. Extended parameters remain Developer-only. Inspector or Developer holding required Control Ownership may request Test Capture with SCH admission, applicable SSM restrictions and inspection priority; Observer cannot capture. The modal starts with the opened camera selected. At multi-camera qualification, use compact camera selection toggles and Select All in the spirit of Lighting Control, distinct from availability colors; retain one preview source and only Photo/Close as action buttons. One intent freezes the selected camera set; no silent omission of unavailable cameras or automatic exposure replay. Report per-camera outcomes, group captures by a common request identity, and qualify actual concurrency rather than assuming synchronized exposure. Store each capture and its contemporaneous metadata in a distinct diagnostic TEST directory through shared Storage, outside mission archives and statistics. CAM05 remains the only Main HUD video source. Do not start five continuous diagnostic streams. AF ready, storage and camera presence are different indicators. Do not promise UVC AF/result/optical zoom readback before verification.

Owner clarification, 27 December 2026: keep immutable hardware identity/capabilities and observed diagnostics in one aligned information card per camera, separate from the versioned selectable capture preset inside the camera selection panel. Selection immediately submits a configuration change through SCH (no second confirmation). The Configuration Manager (§19.K, IDLE_ONLY) persists one active revision on Pi/NVMe shared by all terminals; Vision confirms applicability, and SDH distributes the confirmed selection on change with initial synchronization and freshness. A missing or invalid persisted revision is not a browser default. Use three permanent versioned recipes: Auto (L05 automatic WB; fixed exposure/gain), Fast (L09, 4500 K single-frame reference) and Quality (L09B, 6500 K RAW processing reference), with Fast as the first-provision default. These labels denote intended workflows, not measured speed or resolution improvements; all three initially use a 50 ms single-frame exposure, with operational acceptance required for each. The diagnostic material purpose TEST is independent of the recipe. A capture freezes the confirmed recipe identity/revision at admission; do not silently promote historical BENCH identities or present requested settings as measured. Allow dismissal of the result panel without deleting media. Diagnostic selection may include all five cameras, including CAM05, irrespective of later inspection panorama membership. One intent freezes the selected targets; report per-camera admission/result and no silent omission or repeat. Measure terminal-local monotonic time from Photo admission request to first correlated durable Storage completion confirmation per camera and for the complete selected set; distinguish failed/unknown from committed, and exclude viewer generation. This is diagnostic TEST capture only, not a Mission panorama, stitch or synchronized shutter guarantee.

### 20B.8. Navigation

[SVG · Navigation](../assets/20B_HUD_assets/20B_06_Navigation.svg)

| Group | Parameters |
|---|---|
| Livox Mid-360L | Link, point rate pts/s, update Hz, age ms, invalid points/lost packets count/%, temperature if available, front/left/right/rear clearance m only in reliably observed directions, obstacle state, processing latency ms, SDK/driver version |
| LiDAR and DJI MC IMU | Separate acceleration XYZ m/s², angular velocity XYZ °/s, derived roll/pitch/yaw ° where valid, update Hz, calibration, age, validity/source |
| Localization / odometry | Pose XYZ m / orientation °, longitudinal distance m, velocity, localization validity/uncertainty, active source, frame/reference, discrepancy between estimates |
| Navigation Processing | ROS container/native service, applied resource profile, CPU/RAM, calculation frequency, latency, errors |

Clearance diagram displays known directions; an unknown sector is not regarded as clear. The artificial horizon uses a valid orientation estimate, not raw accelerations. No mandatory 3D visualizer; ROS/SDK tools are used separately during development. Data and geometry require actual qualification.

### 20B.9. Peripherals

[SVG · Peripherals](../assets/20B_HUD_assets/20B_07_Peripherals.svg)

| Group | Parameters |
|---|---|
| ESP32-S3 | Firmware, UART link, uptime, core 0/1 load %, chip temperature °C (not ambient), internal SRAM/PSRAM, min free heap/largest block KB, stack high-water bytes (unit confirmed by SDK), watchdog, reset reason, UART RX/TX bytes/s, CRC/frame errors, queue count/capacity, PWM status |
| Inspection Light Z1…Z8 | Requested/applied brightness %, CCT K, WW/CW duty %, driver state if available, measured current/temp only if instrumented |
| PTZ MID / FAR | Two logical fixed-CCT groups, on/off, requested/applied brightness %, driver state/current/temp if available |
| STS3032-C036 PAN/TILT | Axis/ID, target/actual angle °, error °, rate °/s, voltage V, current/load with supported units, temperature °C, mechanical limits °, link, positioning errors |
| YAS | Audio service/device, library integrity, volume %, mute, playback status, queue depth, dropped events, errors, last played event |

The read-only diagram follows HUD-09: front Z1–4, rear Z5–8, paired Z1/Z5 through Z4/Z8; wider zones in the SVG, final dimensions during implementation. Developer can expand zone/servo details. PWM and CCT are applied setpoints/calculated quantities, not measured light output; absence of acoustic feedback prevents confirmation of physical sound. Lighting control remains in working windows and is not duplicated in diagnostics.

### 20B.10. Network

[SVG · Network](../assets/20B_HUD_assets/20B_08_Network.svg)

| Group | Parameters |
|---|---|
| Wireless | SSID, adapter, IP, band/channel/width, RSSI dBm, normalized link quality %, negotiated PHY rate Mbps vs actual throughput, packet loss if measured |
| Application connection | WebSocket, RTT ms, heartbeat age, command latency, telemetry age, reconnect count, message drops, video age/FPS/bitrate, lease state, control owner/session ID, clients |
| Internal interfaces | DJI CAN, ESP32 UART, PTZ UART, Pi Zero 01/02 USB Ethernet, Livox Ethernet, YBMS host interface; link/rate/errors/age if supported; click opens related diagnostics |
| Terminal | Device/browser/version, HUD build, viewport, profile, supported features, battery only if browser exposes it |

Show connected roles against limits (1 Operator, 3 Observers, 1 Developer); session identifiers in Developer UI. The quality percentage and color in Status Tray use one indicator from a confirmed source with a validated RSSI/quality conversion; do not interpret 100% as a guarantee of reliable communication. Internet access is not required. Wi-Fi AP and service export do not join isolated networks without an agreed decision.

Network Profile is a read-only LIVE row in External · Wi-Fi for Observer, Inspector and Developer. Verified active Development/Office are blue, Standalone green, pending transition/recovery yellow, unavailable or stale gray. Use the existing Network State group; change profiles only in Developer Console. No credentials or transaction identifiers in shared telemetry.

### 20B.11. Events

[SVG · Events](../assets/20B_HUD_assets/20B_09_Events.svg)

Recorded timestamps are optional UTC at the source observation; show calendar time in the terminal local zone and explicitly label boot-relative records if UTC was unavailable. Never recover missing UTC by assigning a later delivery time. Sequence orders stored history; time-period filters exclude unknown UTC. Source monotonic time remains separate from calendar time.

Application event log, not all Linux stdout. Filters: source/subsystem, severity, time interval, active/history/acknowledged, text/ID search. The event card expands; Copy/Export generates a filtered diagnostic file without secrets. Auto-refresh retains viewing position; active critical events are accessible from Overview.

Fields: Event ID, source/device, timestamp, severity (NORMAL/NOTICE/WARNING/DEGRADED/CRITICAL where applicable), description, parameter/value/unit, threshold, functional impact, requested system reaction, confirmed result, active/resolved/acknowledged, occurrence count. Acknowledgement does not delete the record, resolve the fault or clear a latch. Absence of a protective action result is displayed as unknown/pending, not successful.

Newest first; Safety opens Active Only without overwriting ordinary filters. Group repeats of the same cause with first/last time and count; preserve unrelated critical events. Show new-event count without changing scroll position. No Clear Log. Exclude critical and emergency events from bulk ACK. Observer has no Events access (including read, ACK, copy and export). Inspector/Developer event reads are subject to Backend role authorization. See §20 for indication.

## 20B.12. Common display and implementation rules

| Element | Function / state |
|---|---|
| Card / status dot | Select device or tab; green normal/notice, yellow warning/degraded, red critical, grey unknown/offline, blue selection |
| Parameter row | Value + units, timestamp/source/details; Developer-only detailed chart if history exists |
| VALID | Current value |
| STALE | Last value with explicit label and age; do not use as current |
| SIGNAL LOST | Link loss, gray and text |
| UNAVAILABLE / UNSUPPORTED | — / N/A |
| INVALID / UNINITIALIZED | Invalid / Waiting for data |
| Progress bar | CPU/RAM/storage/battery, only valid quantities |
| Time Series Chart | 60 s / 5 min / 15 min / 1 h, min/avg/max, unit and time axis; actual retained samples, point inspection and comparable same-unit signals, gaps marked; no invented history |
| Close / Back / Home | Close details, previous page, Main HUD |
| Export | Diagnostic file via existing Logger/Storage; does not control hardware |

Common reusable components: DeviceCard, ParameterTable, StatusIndicator, BatteryWidget, ProgressBar, TimeSeriesChart, EventList, DeviceSchematic, DataExplorer. Data Registry supports standard row generation and availability filtering. History uses existing Logger/Storage with bounded retention; no separate HUD database. Update rates are chosen according to physical signal and load; do not overload control. Lists are target interface specifications; unsupported capabilities do not require purchasing a sensor solely to populate a field. Hardware constraints, DJI/Makita/STS3032-C036/UVC protocol availability, rail sensors, exact thresholds, rates and history depth are qualified in the respective chapters during integration. Do not introduce new safety predicates on the browser side.

Related documents: [20 — Operator HUD](20_Operator_HUD.md), [20A — Inspection Setup](20A_Inspection_Setup.md), chapters 14–19. Stop/recovery mechanisms, profile identification and API scheme are defined by the respective subsystem owners; mockups are not a functional HUD.

Navigation follow-up: Developer Console, Logout and Shutdown Robot occupy the bottom of the drawer. No role badge/menu added to clean views without a Status Tray/menu. Role and lease independent; the old Inspector receives CONTROL OVERRIDDEN after confirmed takeover, with persistent control status and live viewing. See [settings design](../Build_Development/01_Operator_HUD/Settings.md) and §20C.

[Mission Lifecycle](../Build_Development/01_Operator_HUD/MissionLifecycle.md) is the final D02.B policy.

**Screenshot observations:** Network reports iPad, viewport 1024 × 736 CSS px, five touch points, and one 36 ms HTTP request sample; this is not command/video latency or a multitouch test. Computing shows 0% load, 48.5 °C, 2309 RPM, RAM 0.95/7.87 GiB at the captured instant. Check filesystem percentage definition against free/total and reserved blocks before interpreting the 1% reading.
