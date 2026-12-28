# HUD-05 — System Status

> **Implementation status (24 Dec 2026):** existing code is authoritative for Preview behavior. [Current checkpoint](../../../web/Developing.md). The remaining design describes the intended complete system, not evidence of implementation or qualification. Observer: Computing and Network screens; no real camera feeds. Network Profile is read-only for all roles.

D02.B.08 detailed design — approved (12/12). Implementation and G1–G3 NOT TESTED. The complete target parameter inventory remains in [§20B](../../en/20B_System_Status.md). All displays use the actual available data registry and existing status semantics.

## 01 · Shell and access
Nine designed tabs: Overview, Power, Computing, Motion, Vision, Navigation, Peripherals, Network, Events. Preview Inspector/Developer use standard shell; Observer has Computing and Network only, without control or real video. Remaining tabs and diagnostics below are intended full-system design.

## 02 · Overview
Nine cards: Propulsion, Autonomous Power, Computing, Vision, Navigation, Peripherals, Network, Storage, YAS Audio. SSM owns overall status; show highest-priority cause and count, not a browser-derived safety decision. Operation Permissions MANUAL/AUTO/INSPECT/PTZ/LIGHT/EXPORT: allowed (green), limited (yellow), inhibited (red), unknown (gray); show reason, not a toggle. E-STOP input does not establish standstill. Show control owner, uptime and data age.

## 03 · Power
Retain complete §20B.4 data set. Individual Makita A/B and independent DJI traction battery; YBMS/YPS diagnostics. Hot Swap READY/NOT READY/UNKNOWN based on qualified availability under load. Validated SoC/SoH only; actual rail sensors only; do not combine power domains or battery history across replacement. No control actions.

## 04 · Computing and Storage
Retain §20B.5 Pi 5, NVMe and service metrics. Show system clock/date, RTC and time validity/sync source; actual system/data partition capacity separately, not nominal SSD capacity. CPU per core, frequency, temperature, cooling, RAM/swap, flags, uptime and build; SMART and write status as available. Do not double-count combined logical services. Developer Data Explorer is read-only. No cleanup/restart actions here.

## 05 · Motion
FL/FR/RL/RR schematic with requested/actual measurements; Blade Station and Start Offset, optionally Travelled Distance. Wheel Profile uses the existing contextual selector and authorized verified stationary transaction with no active program. Four wheel profiles, lateral availability by kinematics. No other hardware command here.

## 06 · Vision
Registry CAM01/02 CSI, CAM03/04 Pi Zero, CAM05 UVC. Compact topology row: CAM05 left, CAM01–04 right, separated, interactive availability colors. Selected-camera modal displays available video with only Photo (existing icon, diagnostic command) and Close. Consistent compact detail cards fit the normal tablet viewport; show supported FPS/latency/age and node/capture statistics without invented data. Test Capture admits Inspector or Developer holding required Control Ownership through SCH/SSM, not Observer; inspection has priority. Default selection is the opened camera; R05 adds compact camera toggles/Select All like Lighting Control, a frozen target set and per-camera results without additional preview streams. Separate diagnostic TEST capture directory and metadata via shared Storage, excluded from mission archive/counts. Main HUD always reserves video for CAM05. No camera settings here. Implementation gated by R04.

## 07 · Navigation
Known clearance directions only, artificial horizon from validated orientation, LiDAR and separate IMUs, local pose/source/frame/uncertainty/discrepancy and processing resources. Unknown clearance is not clear. No map editor, route editor, calibration or mandatory 3D viewer.

## 08 · Peripherals
Reuse HUD-09 scheme for read-only ESP32, PTZ, YAS and lighting diagnostics. Front Z1–4, rear Z5–8, pairs Z1/Z5 through Z4/Z8. Wider zone surfaces in the [updated SVG](../../assets/20B_HUD_assets/20B_07_Peripherals.svg); final visual dimensions during implementation. Applied PWM/CCT are not measured light; playback is not confirmation of acoustic output. MID/FAR remain independent.

## 09 · Network
Shared link indicator, SSID, RSSI, band/channel, negotiated PHY versus measured throughput; actual packet loss where available. Separate RTT, video and command latency; heartbeat/telemetry age, reconnect and lease. Capacity: 1 Operator, 3 Observers, 1 Developer; identifiers in Developer UI. Terminal capability and battery where exposed. Internet not required. Read-only.

Network Profile is a read-only LIVE row in External · Wi-Fi for Observer, Inspector and Developer. Verified active Development/Office are blue, Standalone green, pending transition/recovery yellow, unavailable or stale gray. Use the existing Network State group; change profiles only in Developer Console. No credentials or transaction identifiers in shared telemetry.

## 10 · Events
Newest first. All/Critical/Warning/Notice, Active Only, source, time and text/ID filters. Safety opens Active Only without overwriting ordinary filters. Preserve scroll and show new event count. Group repeated same cause with first/last time and count; do not hide unrelated critical events. Active/resolved and ACK independent. Authorized ACK/Copy/Export; no bulk critical/emergency ACK, no Clear Log; Observer has no Events access, including read/ACK/copy/export. Application events only, not Linux stdout.

## 11 · Detailed diagnostic view
[Reference SVG](HUD-05_Parameter_Details.svg). Developer authorization required in UI; no special Backend read restriction. Reuse ParameterTable and TimeSeriesChart with value, unit, source, timestamp, age and validity. Select recorded values for 60 s / 5 min / 15 min / 1 h ranges; min/avg/max and point inspection. Multiple comparable signals sharing a unit may be plotted together. Show gaps and unsupported values honestly. Per-signal retention/rates use existing bounded Logger/Storage; no invented history or uniform high-rate capture.

## 12 · Verification
G1: tab/menu context, cards, display roles, invalid/stale/offline/TEST data, history/gaps and event filters/ACK. Check Developer-only detailed view at UI level. G2: existing authorization and Wheel Profile transaction with physical dispatch disabled; requested/confirmed/actual distinction, no false ACK. G3: resource use, subscription release, sustained event and chart updates, reconnect/recovery and bounded history. Hardware capability and calibration remain pending. No separate test campaigns.

## Remaining detailed design
- D02.B.09 — HUD-06 Inspection Archive: Inspections with integrated media browsing; reuse HUD-04.
- D02.B.10 — HUD-07 Settings and Developer Authorization.
- D02.B.11 — minimal Developer Console using existing detailed diagnostics; HUD Editor rejected.
- Review Mission lifecycle separately before D02.C. No programming before implementation specification.

[Navigation Drawer reference](../../assets/20B_HUD_assets/20B_11_Navigation_Drawer.svg) shows the Operator menu; Developer Console is always visible with locked PIN entry; successful authorization opens Console. Observer menu contains permitted live views and authorized session functions. Detailed remaining screen contents and role/navigation transitions are reserved for the above blocks.

[Mission Lifecycle](MissionLifecycle.md) is the final D02.B policy.
