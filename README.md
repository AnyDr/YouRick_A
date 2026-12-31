# InspektoCrawler “Yorik” — YORIK-A

> **Implementation status (28 Dec 2026):** logical Core, single CAM01 diagnostic capture/TEST archive, shared persistent preset selection, bench Pi power and Network Admission accepted within their scopes. Reviewed source `2cc1be7` (Data Registry 10, Command Registry 7); local hostname `yorik-a.local` installed and owner-confirmed working. [Active audit and software-first development plan](docs/Build_Development/EngineeringAudit.md) · [Web handover](web/Developing.md). Mission, full M1/traction, multi-camera, production archive/export and remaining hardware are not qualified; Safari preview, intermittent multi-terminal outage and Windows hostname lookup remain open and owner-deferred; S01.A existing bounded system diagnostics verified; S01.B additional watchdog qualification deferred; S01.C LIVE Logger activation and native ownership lifecycle fix qualified in stated scope; Inspector Events visible (owner screenshots). UTC release target PASS; Safety/Computing tray accepted by owner on target; full Logger-only outage receipt qualification pending. [Logger handover](logger/Developing.md).
>
> **31 Dec 2026 update:** Registry 11 manual Motion functional commissioning and physical Slide correction accepted; Core KISS (SDH/Web) qualified, applied and scoped owner verification accepted. [Propulsion](docs/Build_Development/03_Propulsion/Developing.md) · [Computing](docs/Build_Development/02_Computing/Developing.md). Next: YAS hardware/OS verification, then Operator Interface. Full M1/actuation, actual CAM01 capture (currently DEVICE_NOT_FOUND) and shared qualification remain open.

English · [Русский](README.ru.md)

> Mobile robotic platform for inspection of wind turbine blade interiors.

## 1. Purpose

YORIK-A is intended for remote and automated inspection of internal blade surfaces: visual examination, detailed photography, spatial scanning, localization and inspection data retention. DJI RoboMaster S1 retains its original traction system; Raspberry Pi 5 coordinates motion, processing and recording, while ESP32-S3 controls lighting and forwards peripheral and battery telemetry. The local Web HMI requires no Internet access.

## 2. Architecture

| Subsystem | Configuration |
|---|---|
| Propulsion | DJI RoboMaster S1, four M3508I; four interchangeable wheel profiles, Mecanum/Skid Steering, passive guide rollers |
| Computing | Raspberry Pi 5 8 GB, Active Cooler, 1 TB NVMe, recovery microSD |
| Vision | Four autofocus CM3 (2 CSI + 2 Pi Zero 2 W); CAM05 IADIY UVC optical zoom, 5 V PTZ |
| Lighting | 8 CCT zones; fixed-CCT MID/FAR, brightness only |
| Navigation | Livox Mid-360L, IMU, odometry; ROS 2 isolated in Navigation container |
| Operator | Local Web HMI, exclusive lease, iPad mini 5 / Galaxy Tab Active |
| Power | Full galvanic isolation of DJI/AUX; YBMS with 2× Makita LXT 18 V, autonomous protection and hot swap |
| Data | NVMe, SQLite, CAM01–CAM05/TABLET originals, manifest, verified unified export |
| Diagnostics | SDH, SSM and System Status; data validity, N/A for unsupported fields |

```mermaid
flowchart TD
  HMI[Operator Terminal / Web HMI] <-->|Wi-Fi| PI[Raspberry Pi 5]
  PI --- SSD[NVMe 1 TB]
  PI <-->|Isolated CAN| DJI[DJI Motion Controller]
  DJI --> MOT[4 BLDC / ESC]
  DB[DJI Battery] --> DJI
  PI <-->|CSI x2 / USB2 x2| CAM[CAM01–04]
  PI <-->|UVC USB2 link| PTZCAM[CAM05]
  PI <-->|UART| PTZ[5 V PTZ]
  PI <-->|Ethernet| NAV[Livox Mid-360L]
  PI <-->|USB3| HUB[USB3 Hub / GbE / SSD / Wi-Fi B]
  PI <-->|UART| ESP[ESP32-S3]
  ESP -->|16 PWM| INS[8 CCT zones]
  ESP -->|2–4 PWM| SEARCH[MID / FAR]
  ESP <-->|UART| YB[YBMS diagnostic MCU]
  MB[2 Makita LXT] --> PDB[YBMS / AUX distribution]
  PDB -.-> PI & CAM & PTZCAM & PTZ & NAV & HUB & ESP & INS & SEARCH
  ES[NC E-STOP] --> PI
```

This is a functional diagram, not a wiring schematic. DJI and AUX grounds are not connected; CAN crosses the galvanic isolation barrier. E-STOP connects only to Pi and initiates a software stop; no independent traction inhibit is specified. Normal shutdown is via HUD or native Pi button; HALTED does not mean AUX power has been removed.

## 3. Modes and design targets

MANUAL provides direct remote control. AUTO is intended to automate movement, stops, photography and return, subject to validated navigation capabilities. AF before each inspection capture is mandatory. Targets, not measurements: up to 25 min per typical inspection, at least 85 m wireless range, localization error 1 m per 100 m (permitted 2 m per 100 m), at least 1 h AUX endurance. Speed, safe traction response, localization, endurance and hardware compatibility require integration tests. Until DJI behavior on Pi/CAN loss and extraction conditions are verified, motion is restricted to a protected bench.

Principles: KISS, modularity, serviceability, local operation, data integrity, fault containment and observability. A software module boundary does not necessarily require a separate process. Robot Logic is specified in chapter 21 (review draft).

## 4. Main functionality and design principles

| Function | Purpose |
|---|---|
| Mobility | Travel inside the blade |
| Manual Control | Remote operator control |
| Automatic Inspection | Automated motion, stops, capture and return |
| Live Video | Real-time video transmission to the operator |
| Photo Inspection | Detailed surface photography with autofocus before each inspection image |
| Spatial Mapping | Spatial scanning of the interior cavity |
| Localization | Position and orientation estimation using LiDAR, IMU and odometry |
| Inspection Lighting | Independent control of inspection lighting zones |
| Data Recording | Local retention of original photographs, video when recording is enabled, metadata and telemetry |
| System Diagnostics | Monitoring equipment state |
| Power Management | Power supply and battery hot swap |
| Safety Management | Fault and emergency handling within confirmed capabilities |

| Principle | Description |
|---|---|
| KISS | The simplest implementation sufficient for the requirements |
| Modularity | Independent functional subsystems with defined interfaces |
| Serviceability | Convenient diagnostics, maintenance and component replacement |
| Reliability | Predictable hardware and software behavior |
| Local Operation | Full operation without Internet access |
| Platform Independence | Web HMI on compatible tablets and computers |
| Observability | Access to subsystem diagnostic data |
| Scalability | Functional expansion without redesigning the entire platform |
| Data Integrity | Preservation of original inspection materials and associated metadata |
| Fault Isolation | Containment of faults and limitation of their impact on other subsystems |
| Hardware Reusability | Reuse of developed subsystems in other projects |

In AUTO, the operator retains access to the course view and equipment. Travel along the surface, stops based on distance or time, and return when the passage narrows are intended capabilities. Transition to manual control for detailed inspection and subsequent continuation of the interrupted mission must be supported through safe transitions; the exact sequence is defined in Robot Logic. Motion resumption requires explicit authorization and does not occur automatically after a failure or restart.

## 5. Documentation

- [Unified deployment](DEPLOYMENT.md) — mandatory workflow for ordinary runtime component updates.

- [Design Development](docs/Design_Development/README.md) — conceptual design and research candidates, not approved requirements.
- [Build Development](docs/Build_Development/README.md) — detailed design, implementation progress and verification.
- [Web Operator HUD](web/Developing.md) — Web subsystem development handover and current checkpoint.
- [Engineering history](docs/ENGINEERING_HISTORY.md) · [Project instructions (AGENTS.md)](docs/AGENTS.md) · [Project resources workbook](docs/YouRick_A_PROJECT_RESOURCES.xlsx). Read project instructions before working.

The EN/RU technical baseline is organized by subsystem:

| Chapter | Russian source | English |
|---|---|---|
| 01 — Chassis | [RU](docs/ru/01_Chassis.md) | [EN](docs/en/01_Chassis.md) |
| 02 — Main Computer | [RU](docs/ru/02_Main_Computer.md) | [EN](docs/en/02_Main_Computer.md) |
| 03 — Storage | [RU](docs/ru/03_Storage.md) | [EN](docs/en/03_Storage.md) |
| 04 — Communication Buses | [RU](docs/ru/04_Communication_Buses.md) | [EN](docs/en/04_Communication_Buses.md) |
| 05 — Inspection Cameras | [RU](docs/ru/05_Inspection_Cameras.md) | [EN](docs/en/05_Inspection_Cameras.md) |
| 06 — Course & Zoom Camera | [RU](docs/ru/06_Course_and_Zoom_Camera.md) | [EN](docs/en/06_Course_and_Zoom_Camera.md) |
| 07 — Pan-Tilt | [RU](docs/ru/07_Pan_Tilt.md) | [EN](docs/en/07_Pan_Tilt.md) |
| 08 — Inspection Lighting | [RU](docs/ru/08_Inspection_Lighting.md) | [EN](docs/en/08_Inspection_Lighting.md) |
| 09 — LiDAR | [RU](docs/ru/09_LiDAR.md) | [EN](docs/en/09_LiDAR.md) |
| 10 — IMU & Odometry | [RU](docs/ru/10_IMU_and_Odometry.md) | [EN](docs/en/10_IMU_and_Odometry.md) |
| 11 — Wireless Communication | [RU](docs/ru/11_Wireless_Communication.md) | [EN](docs/en/11_Wireless_Communication.md) |
| 12 — Operator Terminal | [RU](docs/ru/12_Operator_Terminal.md) | [EN](docs/en/12_Operator_Terminal.md) |
| 13 — Peripheral Controller | [RU](docs/ru/13_Peripheral_Controller.md) | [EN](docs/en/13_Peripheral_Controller.md) |
| 14 — Power System | [RU](docs/ru/14_Power_System.md) | [EN](docs/en/14_Power_System.md) |
| 15 — Battery Management System | [RU](docs/ru/15_Battery_Management_System.md) | [EN](docs/en/15_Battery_Management_System.md) |
| 16 — Safety & Diagnostics | [RU](docs/ru/16_Safety_and_Diagnostics.md) | [EN](docs/en/16_Safety_and_Diagnostics.md) |
| 17 — Audio System | [RU](docs/ru/17_Audio_System.md) | [EN](docs/en/17_Audio_System.md) |
| 18 — System Integration | [RU](docs/ru/18_System_Integration.md) | [EN](docs/en/18_System_Integration.md) |
| 19 — Software Architecture | [RU](docs/ru/19_Software_Architecture.md) | [EN](docs/en/19_Software_Architecture.md) |
| 20 — Operator HUD | [RU](docs/ru/20_Operator_HUD.md) | [EN](docs/en/20_Operator_HUD.md) |
| 20A — Inspection Setup | [RU](docs/ru/20A_Inspection_Setup.md) | [EN](docs/en/20A_Inspection_Setup.md) |
| 20B — System Status | [RU](docs/ru/20B_System_Status.md) | [EN](docs/en/20B_System_Status.md) |
| 20C — Startup & Connection | [RU](docs/ru/20C_Startup_Connection.md) | [EN](docs/en/20C_Startup_Connection.md) |
| 20D — Inspection Archive | [RU](docs/ru/20D_Inspection_Archive.md) | [EN](docs/en/20D_Inspection_Archive.md) |
| 20E — Settings | [RU](docs/ru/20E_Settings.md) | [EN](docs/en/20E_Settings.md) |
| 20F — Developer Console | [RU](docs/ru/20F_Developer_Console.md) | [EN](docs/en/20F_Developer_Console.md) |
| 20G — Main HUD | [RU](docs/ru/20G_Main_HUD.md) | [EN](docs/en/20G_Main_HUD.md) |
| 20H — Detailed Inspection | [RU](docs/ru/20H_Detailed_Inspection.md) | [EN](docs/en/20H_Detailed_Inspection.md) |
| 20I — Media Viewer | [RU](docs/ru/20I_Media_Viewer.md) | [EN](docs/en/20I_Media_Viewer.md) |
| 20J — Lighting Control | [RU](docs/ru/20J_Lighting_Control.md) | [EN](docs/en/20J_Lighting_Control.md) |
| 21 — Robot Logic | [RU](docs/ru/21_Robot_Logic.md) | [EN](docs/en/21_Robot_Logic.md) |

## 6. Shared resources

[BOM](docs/registers/BOM.csv) · [Power Budget](docs/registers/Power_Budget.csv) · [Resource Map](docs/registers/Resource_Map.csv) · [Technical references](docs/references/README.md).

Registers are maintained in English only. All 32 original SVGs are in `docs/assets/`. [Chapter 21 — Robot Logic](docs/en/21_Robot_Logic.md) is the review draft.
