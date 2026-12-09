# 14 — Power System

[Русский](../ru/14_Power_System.md) · English

## 1. Subsystem purpose

YORIK Power System (YPS) provides distribution, conversion and delivery of electrical energy to YORIK-A auxiliary equipment. The original DJI RoboMaster S1 propulsion system retains its own battery, Motion Controller, ESCs and motors.

The auxiliary power source is the independent YORIK Battery Management System (YBMS) with two replaceable Makita LXT 18 V batteries. The physical boundary between YBMS and YPS is the XT30 input connector of the power distribution system. Battery management, individual protection and hot swapping belong to YBMS.

Power rails and grounds GND_DJI and GND_AUX are not connected together; full galvanic isolation of domains is mandatory. Motion Controller is controlled via galvanically isolated CAN. During integration, prevent unintended connections between electrical domains via signal cables and the enclosure.

## 2. Hardware configuration

| Component | Quantity | Purpose |
|---|---:|---|
| Electrokit PowerPi V EKM002 (41022175) | 1 | Dedicated Raspberry Pi 5 power |
| goBILDA 30A XT30 BEC (3119-2829-0030) | 2 | 5 V peripheral and 12 V lighting rails |
| goBILDA XT30 Power Distribution Board (3108-2833-0802) | 1 | VBAT input rail distribution |
| Individual branch protection | 4 groups | Protection of conductors and connected equipment |
| AUX XT30 connection | 1 set | Manual connection/removal of power; YBMS output accounted for in chapter 15 |

| Project-relevant parameter | Value |
|---|---|
| Nominal input voltage | 18 V DC |
| Preliminary VBAT operating range | 15–21 V DC |
| Input connector | XT30 |
| EKM002 | 6–32 V DC → 5.1 V / 5 A |
| BEC 01 | 5 V, 30 A class |
| BEC 02 | 12 V, 30 A class |
| PDB | 8 XT30 outputs; claimed total continuous current 30 A |

Parameters are carried over from the agreed architecture. Before purchase and installation, verify exact revisions, pinout, continuous-load conditions and manufacturer restrictions. The lower VBAT limit is refined when selecting YBMS protection. BEC rating is not the consumed current or permissible current of the whole system.

## 3. Connection architecture

```mermaid
flowchart TD
    subgraph DJI["DJI / Propulsion"]
        DB["Original DJI battery"] --> MC["Motion Controller"]
        MC --> MOT["4 × ESC / BLDC"]
    end
    subgraph AUX["AUX / YORIK Power System"]
        YB["YBMS / 2 × Makita LXT"] -->|"XT30 / VBAT"| PDB["goBILDA PDB"]
        PDB --> F1["F1"] --> E["EKM002 / 5.1 V"] --> PI["Pi 5 / NVMe / CAN HAT / CSI / USB"]
        PDB --> F2["F2"] --> B1["BEC 01 / 5 V"] --> PER["ESP32 / camera nodes / PTZ / hub / YBMS MCU / peripherals"]
        PDB --> F3["F3"] --> B2["BEC 02 / 12 V"] --> LED["Lighting"]
        PDB --> F4["F4"] --> LID["Livox Mid-360L"]
    end
    PI <-->|"Isolated CAN"| MC
```

This is a functional diagram, not a wiring diagram. F1–F4 denote input branch protection; additional output branch protection is determined by wire cross-section and load characteristics. Main switch implementation is refined during design.

| PDB port | Connection |
|---|---|
| XT30 INPUT | YBMS directly, manual AUX connection |
| OUT 01 | EKM002 |
| OUT 02 | BEC 01 — 5 V |
| OUT 03 | BEC 02 — 12 V |
| OUT 04 | Livox Mid-360L |
| OUT 05–08 | Reserve |

The port map serves as the initial wiring layout. Available connectors do not imply corresponding available power capacity.

## 4. Power rails and load groups

| Rail | Source | Purpose |
|---|---|---|
| VBAT | YBMS / PDB | Unregulated input rail, direct LiDAR supply |
| 5V1_COMPUTE | EKM002 | Pi 5 and equipment powered through Pi 5 |
| 5V_PERIPHERAL | BEC 01 | ESP32-S3, Pi Zero 2 W, YBMS diagnostics and compatible peripherals |
| 12V_LIGHTING | BEC 02 | Lighting and compatible drivers |
| GND_AUX | YBMS | Common AUX return |

Positive lines 5V1_COMPUTE and 5V_PERIPHERAL are not connected together. Common AUX ground does not imply galvanic isolation of individual DC/DC converters from each other.

Functional grouping is used for the power budget and does not have to match physical PDB outputs. P01 Computing includes the main computer, its interfaces and camera nodes, even if some devices are powered from a separate 5 V rail.

Livox Mid-360L LiDAR connects directly to protected VBAT: the previously adopted 12–27 V DC supply range covers the preliminary AUX range. Inrush currents and transients are checked during integration.

## 5. Power budget

The budget is calculated from equipment operating and peak consumption. Converter power rating determines available capacity, not constant battery load.

| Load | Operating power | Peak power | Note |
|---|---:|---:|---|
| EKM002 5.1 V branch (Pi, NVMe, CAN HAT, fan, 2 CSI and direct USB CAM05) | TBD | TBD | 25.5 W is supply limit, not measured load |
| 2 Pi Zero 2 W + 2 CM3 (5 V AUX) | TBD | TBD | Part of preliminary 8/11 W total camera budget; measure separately |
| Livox Mid-360L (VBAT) | 4.2 W nominal | TBD | Direct protected branch |
| ESP32-S3 and YBMS diagnostics (5 V AUX) | TBD | TBD | P05, ESP reserve 5 W |
| USB3 Hub with downstream (5 V AUX) | TBD | TBD | 15 W reserve, includes GbE/ALFA/SSD; do not add downstream twice |
| Pan-Tilt (5 V AUX) | TBD | TBD | 15 W reserve; actual startup/stall TBD |
| Inspection Lighting (12 V AUX) | TBD | 26.88 W calculated LED | P02 reserve 48 W; driver losses TBD |
| Search Lighting / YAS and other loads | TBD | TBD | Separate physical branches, do not count twice |

Consolidated map: [Power Budget](../registers/Power_Budget.csv). The 8/11 W budget of the entire imaging system is not added to loads of its individual branches. Total operating and peak current are still TBD.
`P_input = Σ(P_output / η) + P_direct + P_aux`

`I_input = P_input / VBAT`

Here η is the efficiency of the corresponding converter at the load considered, P_direct is direct-load power, P_aux is additional losses and self-consumption not yet accounted for in efficiency. Verify at minimum permissible VBAT, accounting for simultaneous loads and short peaks. One battery must support the permissible AUX operating load during hot swapping of the other.

## 6. Computing system and peripheral power

EKM002 is dedicated exclusively to Raspberry Pi 5 and equipment powered by it. The 5 A budget includes NVMe Base Duo (including its PCIe switch), SSD, CAN HAT, Active Cooler, CSI cameras and USB loads. Take the manufacturer's stated Raspberry Pi 5 compatibility as the basis; verify combined placement of HAT, pass-through GPIO, cooling and NVMe Base Duo during physical assembly.

Two Pi Zero 2 W are powered from the auxiliary 5 V rail. For USB Gadget Ethernet, prevent VBUS backfeeding. CAM05 is powered from a direct Pi port if budget is confirmed; ALFA via USB3 Hub, a separate protected 5 V / 3 A branch for hub and downstream.

Sensitive electronics and STS3032-C036 receive separate 5 V AUX branches. PTZ reserve 3 A; verify local decoupling, filtering and voltage dips during startup and stall. A separate 5 V DC/DC converter is allowed only if proven necessary.

## 7. Protection and power control

| Function | Implementation |
|---|---|
| Individual battery protection, reverse current, deep discharge | YBMS, hardware |
| Hot swap and limiting hazardous inrush current | YBMS, hardware |
| Individual branch protection | Fuses and additional hardware protection if necessary |
| Reverse polarity | Input protection and polarized connectors |
| DC/DC overheating | Built-in protection where available and system diagnostics |
| USB backfeed | Prevented by circuit design |
| Pi 5 supply dip | Diagnostics and load testing |

Joint discharge of two Makita batteries is allowed. Forced selection and strictly sequential discharge are not required. Individual telemetry and protections are retained; the operator replaces batteries before total reserve is exhausted. Battery power path architecture is determined separately in YBMS.

Fuses are located near the distribution point. Ratings are determined by operating and inrush currents, wire cross-section, permissible connector currents, cooling conditions and DC breaking capacity. Hardware protection does not depend on Pi 5, ESP32, ROS 2 or Web HMI.

```mermaid
flowchart TD
    RUN["YORIK-A operation"] --> REQ{"Shutdown type"}
    REQ -->|HUD or native Pi button| STOP["Stop movement"]
    STOP --> SAVE["Complete recording / Linux shutdown"]
    SAVE --> HALT["HALTED / AUX remains powered"]
    REQ -->|Emergency Shutdown| ESTOP["Safe motion stop"]
    REQ -->|Electrical fault| PROT["Hardware disconnection of affected branch"]
```

The diagram describes functional requirements, not an approved automation implementation. In an electrical fault, protection does not wait for Linux shutdown. Disconnecting AUX does not de-energize DJI propulsion; safe stopping on loss of CAN or Pi 5 power is verified separately.

## 8. Diagnostics and subsystem interaction

| Functional module | Responsibility |
|---|---|
| YBMS MCU | Individual battery diagnostics |
| ESP32-S3 Peripheral Controller | YPS and peripheral load diagnostics |
| Raspberry Pi 5 | Telemetry aggregation, event recording |
| Operator HMI | Display status, warnings and faults |

A separate controller exclusively for YPS is not required. The YBMS diagnostic MCU is retained; power is provided from the peripheral 5 V rail. Absence of this power must not block autonomous YBMS hardware protection or initial appearance of VBAT.

| Parameter | Purpose |
|---|---|
| VBAT / Rail Voltage | Input and regulated rail voltages |
| Total Current / Input Power | Total AUX current and power |
| Converter / Enclosure Temperature | Thermal behavior |
| Protection / Fault Status | Protection states and recorded faults |
| Power Events | Voltage dips, power-on and shutdown |
| Battery Telemetry | Individual battery data obtained from YBMS |

Diagnostics are available via Web HMI. Unavailable data are explicitly indicated. Specific sensors, measurement points, accuracy, interfaces, polling rate and warning thresholds are determined during design; YBMS readings may be used for the total power budget without duplicating measurement channels.

## 9. Mechanical integration

- Access to power connectors, fuses and converters without removing the computing system.
- Individual module replacement, voltage and conductor labeling, cable retention and strain relief.
- Protection against accidental contact with live parts, adequate DC/DC cooling and no pinched cables.
- Separate routing of power and sensitive signal wires; verify electrical separation of DJI and AUX.
- Verify mechanical compatibility of EKM002, CAN HAT, Active Cooler and NVMe Base Duo during assembly.

The main architecture is based on ready-made replaceable modules; a custom integrated YPS PCB is not required at this stage. Final mounts, dimensions, cable lengths and cross-sections are determined in [01_Chassis.md — mechanical integration](01_Chassis.md).

## 10. Integration verification

| Stage | Verification criterion |
|---|---|
| Unpowered installation | Correct polarity, no shorts or unintended domain connections |
| PDB from bench supply | Stable VBAT with current limiting |
| EKM002 and both BECs | Output voltages within permissible limits across the design VBAT range |
| Pi 5 / NVMe / interfaces | No undervoltage, restarts or storage errors |
| Camera nodes / USB | No overload or backfeeding |
| Pan-Tilt / sensitive electronics | No unacceptable voltage dips, interference or restarts |
| Lighting and LiDAR | Stable concurrent operation |
| Maximum operating load | Currents and temperatures within permissible limits |
| Branch protection | Safe containment of fault; verify in a controlled manner |
| Normal Shutdown | Complete recording and orderly Linux shutdown before power removal |
| YBMS integration | Replace either battery with the other suitable source present without AUX restart |
| AUX / CAN loss | Verify actual DJI response; STOP not guaranteed until bench validation |

Tests are performed by gradually connecting loads, initially from a current-limited laboratory supply. Transients during load switching and hot swapping are checked by measuring voltages including brief dips. Physical operation of the complete architecture has not yet been confirmed.

## 11. Open technical questions

| Question | Closure stage |
|---|---|
| Actual operating and peak budget, lower VBAT limit | Load selection and YBMS integration |
| Protection ratings, wire cross-sections, permissible currents | Electrical detailing |
| Native Pi button and HUD shutdown, HALTED confirmation | Software integration / testing |
| HAT placement and cooling | Physical assembly |
| USB device power and backfeed prevention | Camera and communication integration |
| 5 V servo currents and need for separate 5 V DC/DC | Pan-Tilt testing |
| YPS sensors and telemetry parameters | Diagnostics design |
| DJI response to CAN and AUX loss | Propulsion system testing |

YBMS implementation questions, including specific power path components, protection thresholds and hot-swap tests, are not closed by this specification.

## 12. Components and technical sources

| Component | Quantity | Note |
|---|---:|---|
| Electrokit EKM002 PowerPi V | 1 | 41022175 |
| goBILDA 30A XT30 BEC | 2 | 3119-2829-0030; 5 V and 12 V |
| goBILDA XT30 PDB | 1 | 3108-2833-0802 |
| Fuses / holders | According to schematic | Ratings after calculation |
| XT30, conductors, branches, mounts | According to wiring layout | After prototyping |
| Diagnostic sensors | As necessary | After measurement channel selection |
| Separate servo DC/DC | Optional | Not in mandatory BOM |

The table describes operating YPS components, not the number of spare modules to purchase. Batteries and YBMS components, Pi 5, cameras, LiDAR, lighting and Peripheral Controller belong to their own sections and are not duplicated in the YPS BOM.

**Related documents:** [02_Main_Computer.md](02_Main_Computer.md), [03_Storage.md](03_Storage.md), [04_Communication_Buses.md](04_Communication_Buses.md), [05_Inspection_Cameras.md](05_Inspection_Cameras.md), [06_Course_and_Zoom_Camera.md](06_Course_and_Zoom_Camera.md), [08_Inspection_Lighting.md](08_Inspection_Lighting.md), [12_Operator_Terminal.md](12_Operator_Terminal.md), [01_Chassis.md — mechanical integration](01_Chassis.md), [19_Software_Architecture.md](19_Software_Architecture.md), [21 — Robot Logic](21_Robot_Logic.md).

**Primary sources:**

- [Electrokit EKM002 PowerPi V](https://docs.electrokit.com/en/modules/EKM002/)
- [goBILDA — Voltage Regulators / BECs](https://www.gobilda.com/voltage-regulators-becs)
- [goBILDA — XT30 Power Distribution Board](https://www.gobilda.com/xt30-power-distribution-board-xt30-input-8-x-xt30-outputs/)
- [Livox Mid-360L — Specifications](https://www.livoxtech.com/mid-360l/specs)
- [Raspberry Pi 5](https://www.raspberrypi.com/products/raspberry-pi-5/)
