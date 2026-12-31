# 01 — Chassis

[Русский](../ru/01_Chassis.md) · English

> InspektoCrawler “Yorik” · YORIK-A

## 1. Base platform

The YORIK-A running gear is based on the DJI RoboMaster S1, a four-wheel platform with independent drive for each wheel. The original chassis, motors, ESCs, Motion Controller, power wiring and battery compartment are retained.

Raspberry Pi 5 performs high-level control and navigation; the original Motion Controller provides low-level motion control. The original Intelligent Controller is replaced by the project's own computing system.

## 2. Traction motors

| Parameter | Value |
|---|---|
| Model | DJI M3508I |
| Quantity | 4 |
| Type | BLDC |
| Control | Integrated ESC |
| Maximum rotational speed | 1000 rpm |
| Maximum torque | 0.25 N·m |
| Maximum output power | 19 W per motor |
| Feedback | Original DJI system |

Factory motor mounts and electrical connections are retained. The maximum rated parameters are not necessarily achievable simultaneously.

## 3. Interchangeable wheels

Four interchangeable sets of four wheels allow the platform to adapt to different surfaces inside a blade.

| Set | Purpose | Kinematics |
|---|---|---|
| DJI Mecanum | Original set, development and initial integration | Omnidirectional |
| goBILDA GripForce Mecanum | Improved traction while retaining lateral motion; candidate Ø104 mm | Omnidirectional |
| goBILDA GripForce Gecko | Soft contact surface for smooth composite; candidate Ø96 mm | Differential |
| goBILDA All-Terrain | Pronounced tread for uneven and contaminated surfaces | Differential |

The target time for changing a set is 15 minutes. Exact dimensions, part numbers and mounting adapters for the additional wheels are determined during mechanical integration; direct compatibility with DJI is not assumed.

| Capability | DJI Mecanum | GripForce Mecanum | Gecko | All-Terrain |
|---|---|---|---|---|
| Longitudinal motion | Yes | Yes | Yes | Yes |
| Lateral motion | Yes | Yes | No | No |
| Diagonal motion without chassis rotation | Yes | Yes | No | No |
| Rotation in place | Yes | Yes | With slip | With slip |

### Passive Guide Rollers

Passive guide rollers protect the body and protruding elements from contact with walls and reduce the risk of jamming. They are unpowered, removable and serviceable, with a composite-safe contact surface. They must not restrict lateral motion on Mecanum wheels or obstruct cameras, lighting or LiDAR. Quantity, dimensions, mounts and contamination resistance are determined during mechanical design.
## 4. Motion control

The original DJI Mecanum kinematics are retained. The main computer sends motion commands over isolated CAN and receives feedback from the Motion Controller.

```mermaid
flowchart TD
    P[ Raspberry Pi 5 ] <-->|Commands and telemetry| C[Isolated CAN]
    subgraph DJI[Original DJI traction subsystem]
        D[Motion Controller / Mecanum Kinematics]
        D <--> M1[Front left BLDC / ESC]
        D <--> M2[Front right BLDC / ESC]
        D <--> M3[Rear left BLDC / ESC]
        D <--> M4[Rear right BLDC / ESC]
    end
    C <--> D
```

### Wheel profiles

The operator selects the installed set in the Web HMI. The profile defines permitted motion commands, effective wheel diameter, speed limits and odometry model.

For the initial DJI Mecanum profile, the approved absolute per-wheel command ceiling is 950 RPM and the preliminary working minimum is 15 RPM for nonzero steady motion. The measured unloaded stable threshold is 13 RPM. With the corrected control path, the owner reports sustained maximum-command operation without faults on the raised chassis; exact loaded steady RPM, limits and stopping envelope remain unqualified. The ceiling applies to requested commands, not measured speed validity or fault activation. Mixed-vector saturation and zero commands remain available; do not indiscriminately boost each wheel to the minimum. See [Propulsion development](../Build_Development/03_Propulsion/Developing.md).

| Physical wheel set profile | Kinematic model |
|---|---|
| DJI Mecanum | Mecanum: longitudinal, lateral, diagonal motion and rotation |
| goBILDA GripForce Mecanum | Mecanum |
| goBILDA GripForce Gecko | Skid Steering |
| goBILDA All-Terrain | Skid Steering |

Lateral commands are prohibited for conventional wheels. Individual wheel speed control through the original Motion Controller is used if necessary. Differential turning involves lateral slip; its effects on load and odometry are taken into account during integration.

Profiles contain the effective loaded diameter, linear/angular speed and acceleration limits, odometry and slip correction coefficients. Changes are permitted only after a complete stop, operator confirmation of the physical set and application of a verified revision. The active revision is stored in inspection metadata. New sets within the two models are added through configuration.
```mermaid
flowchart LR
    H[Web HMI: wheel selection] --> P[Motion profile]
    P --> M[Mecanum: vx, vy, omega]
    P --> G[Gecko / All-Terrain: vx, omega]
    M --> C[Motion Controller]
    G --> C
    P --> O[Odometry model]
    C --> O
```

## 5. Independent traction power

| Parameter | Value |
|---|---|
| Battery | DJI Intelligent Battery, LiPo 3S |
| Nominal voltage | 10.8 V |
| Maximum voltage | 12.6 V |
| Capacity | 2400 mAh |
| Nominal energy | 25.92 Wh |
| Available stock | 7 batteries |
| Replacement and charging | Original DJI system |

The practical operating reference is approximately three blades per battery when powering traction. Yorik's auxiliary subsystems are not powered from the DJI battery.

## 6. Galvanic isolation

Traction and auxiliary systems form two independent electrical domains. Commands and telemetry are exchanged through galvanically isolated CAN, including isolation of the supply on the corresponding interface side.

```mermaid
flowchart LR
    subgraph AUX[YORIK domain / GND_AUX]
        A[Auxiliary batteries] --> P[PDB]
        P --> R[Raspberry Pi 5]
        R <--> C1[CAN: YORIK side]
    end
    subgraph DJI[DJI domain / GND_DJI]
        B[DJI Intelligent Battery] --> D[Motion Controller]
        D --> M[4 motors / ESCs]
        C2[CAN: DJI side] <--> D
    end
    C1 <-.->|Galvanic isolation barrier| C2
```

- A common electrical ground between domains is not permitted.
- Pi is not powered from the DJI CAN power contact.
- Mounts, cable shields and other connections must not bypass the isolation barrier.
- Electrical faults must be contained within their respective domain.

## 7. Subsystem interaction

| Subsystem | Interaction |
|---|---|
| [Main Computer](02_Main_Computer.md) | Motion commands and telemetry |
| [Communication Buses](04_Communication_Buses.md) | Isolated CAN |
| [LiDAR](09_LiDAR.md) | Navigation and obstacle detection |
| [IMU & Odometry](10_IMU_and_Odometry.md) | Wheel speed and position, displacement estimation |
| [Operator Terminal](12_Operator_Terminal.md) | Manual control and wheel profile selection |
| [Power System](14_Power_System.md) | Independent traction power domain |
| [Safety & Diagnostics](16_Safety_and_Diagnostics.md) | Status monitoring, link loss and safe stopping |
| [Robot Logic](21_Robot_Logic.md) | MANUAL and AUTO control |

During integration, CAN parameters, command rate limits, watchdog, response to communication loss, braking and holding on an incline must be determined. The physical E-STOP button connects only to Pi; STOP on Pi/CAN failure is not guaranteed. No additional independent traction inhibit is specified. Until DJI response and retrieval conditions are verified, motion tests are restricted to a protected bench. Design requirement: with power removed, the robot must remain manually movable and retrievable without wheel locking. On Pi/CAN failure, a safe stop must precede a verifiable means of retrieval without actuator wheel holding; the timeout, method and mechanical equipment are determined during tests. Freewheeling must not permit uncontrolled rolling.

## 8. Software reference and acknowledgements

**[iml130/robomaster_can_controller](https://github.com/iml130/robomaster_can_controller)** is an MIT-licensed open-source library with C++ and Python (pybind11) interfaces. It enables direct CAN control of the RoboMaster chassis while retaining the original Motion Controller and dispensing with the original Intelligent Controller.

Motion and individual wheel speed control, enable and stop commands, battery, ESC, IMU and odometry telemetry are particularly important for YORIK-A. The authors recommend approximately 10–20 ms between commands to avoid overloading CAN. This is an initial reference, not a guarantee of safe behavior.

The YORIK-A project thanks the library developers for their open solution, which enables the original DJI running gear to be used as a standalone robotic platform. When using or distributing source code, copyright notices and MIT license terms are retained. Software integration details are described in [Software Architecture](19_Software_Architecture.md).

## 9. Documentation and catalogs

- [DJI RoboMaster S1 — manufacturer documentation](https://www.dji.com/robomaster-s1/downloads)
- [goBILDA GripForce Mecanum Ø104 mm](https://www.gobilda.com/gripforce-mecanum-wheel-set-o104mm-40a-durometer-rollers/)
- [goBILDA GripForce Gecko](https://www.gobilda.com/gripforce-gecko-wheels/)
- [goBILDA All-Terrain](https://www.gobilda.com/all-terrain-wheels-tires/)
- [robomaster_can_controller — GitHub](https://github.com/iml130/robomaster_can_controller)

[← General architecture](../../README.md) · [Next section: Main Computer →](02_Main_Computer.md)
