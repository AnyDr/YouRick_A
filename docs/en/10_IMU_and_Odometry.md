# 10 — IMU and Odometry

[Русский](../ru/10_IMU_and_Odometry.md) · English

## 1. Purpose and hardware configuration

YORIK-A navigation uses LiDAR, the built-in Livox IMU and wheel odometry from the original DJI drives. Raspberry Pi 5 calculates position, orientation, velocity and navigation estimate quality. These data are used for AUTO control, MANUAL diagnostics, photo association and return to the entry point.

| Source | Equipment | Interface |
|---|---|---|
| Spatial geometry | Livox Mid-360L | Ethernet |
| Primary IMU | ICM40609 in Mid-360L | Ethernet via Livox |
| Rotation of four wheels | Original DJI M3508I / ESC | Motion Controller → CAN0 |
| Additional IMU for comparison and diagnostics | Original DJI Motion Controller IMU | CAN0 |
| Processing | Raspberry Pi 5 | Local |

No separate IMU, external encoders, visual localization or additional odometry controller are provided. No additional procurement, GPIO or independent hardware power loads are required; Pi 5 computational load must be verified.

## 2. Original DJI Motion Controller data

**Current implementation:** Motion publishes distinct measured wheel RPM/velocity, ESC, DJI IMU/attitude and encoder pose in Registry 11. Invalid, stale or discontinuous encoder intervals never fabricate odometry; the old origin remains unavailable after continuity loss. Feedback quality limits the use of measurements, not authorization of otherwise valid manual transport. Navigation/fused pose and effective loaded geometry are not qualified; the protected-bench encoder displacement is not actual traveled distance. See [Propulsion handover](../Build_Development/03_Propulsion/Developing.md).

The open-source [robomaster_can_controller](https://github.com/iml130/robomaster_can_controller) library described in [Chassis](01_Chassis.md) is used.

| Telemetry field | Purpose and format according to library documentation |
|---|---|
| `esc.speed` | Speed of four wheels, RPM |
| `esc.angle` | Angular position, 0–32767 corresponds to 0–360° |
| `esc.timestamp` | Individual timestamps, units undocumented |
| `esc.state` | ESC status, decoding requires verification |
| `velocity` | Native chassis velocity estimate, m/s |
| `position` | Native odometry relative to DJI power-on |
| `imu` | Acceleration and angular velocity from native IMU |
| `attitude` | Native roll / pitch / yaw estimate, degrees |

Bench-verified ESC array and `commandWheelRPM` argument order: FR, FL, RL, RR; physical forward signs +, −, −, +. One wheel revolution corresponds to 32768 encoder counts. Structured callback measured approximately 50 Hz on the protected bench. Per-field timing and loaded calibration remain open; the owner measured original wheelbase and track at 200 mm each, nominal wheel diameter 100 mm. If an angle wrap/sample interval is ambiguous, do not integrate displacement.

Physical mobility commissioning revealed reversed lateral motion. The corrected original DJI Mecanum transform preserves body +X forward, +Y left and +yaw CCW: pure +Y uses raw FR/FL/RL/RR signs −,−,+,+ and pure −Y the opposite. Apply the same lateral sign in inverse and forward kinematics so commanded direction, measured Y velocity and encoder pose use the same coordinate system. Original forward wheel signs and yaw are unchanged; owner confirmed actual corrected left/right movement following Motion-only target release `2303274` (31 December 2026). This does not qualify loaded odometry accuracy.

Native `velocity` and `position` serve as diagnostic references; their correctness after fitting other wheels is not assumed. Individual drive data with the selected profile form the basis of custom odometry.

## 3. Replaceable wheels and mandatory control profile

After physically replacing a wheel set, the operator **must select the actual installed set from the Wheel Type dropdown in Web HMI**. A single shared active profile on Pi 5 simultaneously determines motion control, limits and odometry calculation. The selection applies in both MANUAL and AUTO.

| Set | Kinematics | Longitudinal | Lateral | Rotation |
|---|---|---|---|---|
| DJI Mecanum | Mecanum | Yes | Yes | Yes |
| goBILDA GripForce Mecanum | Mecanum, separate calibration | Yes | Yes | Yes |
| goBILDA Gecko | Skid Steering, after testing | Yes | No | With slip |
| goBILDA All-Terrain | Skid Steering, after testing | Yes | No | With slip |

Specific dimensions and adapters for additional sets remain open. Store for each set:

- profile identifier and version, kinematics type;
- effective diameter / radius under load, m;
- chassis geometry, wheelbase, track width and effective turning parameters;
- wheel order and rotation directions, conversion and calibration coefficients;
- speed, acceleration and rotation limits and permitted movement directions;
- odometry confidence and slip-accounting parameters.

For Mecanum, `vx`, `vy`, `omega` commands are permitted. For conventional wheels, lateral movement `vy` is prohibited: Web HMI does not offer unavailable directions and Pi 5 motion controller independently rejects incompatible commands from any source. Diagonal movement without body rotation is also prohibited. Applicability of individual RPM control via DJI Motion Controller to Skid Steering, traction and turning limits must be tested; until then the profile is not permitted for operation.

Safe profile change requirements (implementation details to be agreed in Robot Logic): stop the robot, exclude active motion commands during change, apply one profile version to control and odometry, confirm selection to operator, reinitialize encoder baselines without artificial position jumps. Do not use unverified profiles or change parameters while moving. For a new inspection, confirm that the selected profile matches installed wheels. Automatic wheel recognition is not provided.

```mermaid
flowchart TD
    HMI["Web HMI / Wheel Type dropdown"] --> P["Active wheel profile on Pi 5"]
    P --> K["Motion kinematics and limits"]
    P --> O["Wheel odometry and calibration"]
    K --> M["Mecanum: vx, vy, omega"]
    K --> S["Skid Steering: vx, omega"]
    M --> DJI["DJI Motion Controller"]
    S --> DJI
    DJI --> E["Individual wheel feedback"]
    E --> O
    O --> N["Navigation"]
    P --> META["Inspection metadata / profile version"]
```

## 4. Navigation data fusion

```mermaid
flowchart TD
    L["Livox Mid-360L"] --> PC["3D point cloud"]
    L --> IMU["Primary IMU"]
    DJI["DJI Motion Controller"] --> ESC["Individual ESC feedback"]
    DJI --> DI["DJI IMU / diagnostic reference"]
    ESC --> WO["Profile-specific wheel odometry"]
    PC --> LIO["LiDAR-inertial odometry"]
    IMU --> LIO
    LIO --> SF["Sensor fusion"]
    WO --> SF
    DI --> D["Consistency diagnostics"]
    SF --> D
    SF --> POSE["Pose, velocity, covariance and quality"]
    POSE --> AUTO["Autonomous navigation"]
    POSE --> META["Inspection metadata"]
```

LiDAR measures environmental geometry; IMU helps estimate rapid changes in orientation and motion; wheel odometry complements longitudinal displacement estimation. Geometric degeneracy of LiDAR localization is possible in a uniform cavity, and wheel slip on composite surfaces is possible. IMU also accumulates integration errors. No source alone guarantees the required accuracy.

| Software component | Role |
|---|---|
| robomaster_can_controller | DJI telemetry acquisition and chassis commands |
| Livox SDK2 / Livox ROS Driver 2 | Point cloud and IMU acquisition |
| FAST-LIO2 | LiDAR-inertial odometry candidate |
| robot_localization | Navigation estimate fusion candidate |
| tf2 | Coordinate transforms when using ROS 2 |

Final algorithm, Mid-360L compatibility, ROS 2 version, filter parameters and ARM64 performance remain development tasks. Avoid double-counting the Livox IMU already used in the LiDAR-inertial estimate and incorrect fusion of correlated DJI data. The native DJI IMU is initially used only for comparison and diagnostics.

## 5. Coordinates and time

When using ROS 2 follow REP-103 / REP-105: `base_link` — X forward, Y left, Z up; linear quantities in meters, angles in radians, velocities in m/s and rad/s, acceleration in m/s².

| Frame | Purpose |
|---|---|
| `map` | Inspection session map, origin at entry point |
| `odom` | Continuous local motion estimate |
| `base_link` | Chassis coordinates |
| `lidar_link` | LiDAR mounting position |
| `imu_link` | Primary IMU coordinates |
| Individual camera frames | Position of each camera for photo association |

Calibrate mounting transforms including LiDAR tilt; avoid applying a transform twice. Distinguish DJI coordinates from power-on and inspection session coordinates. Use a single comparable session timebase; account for measurement and reception time, CAN and Ethernet latency. PTP for Livox is a candidate from [LiDAR](09_LiDAR.md); DJI timestamp units have not yet been established.

## 6. Accuracy, diagnostics and fault tolerance

| Parameter | Requirement |
|---|---|
| Target localization error | ≤1 m per 100 m traveled |
| Permissible error | Up to 2 m per 100 m traveled |
| Photo association | Exposure time, pose, estimate quality, active wheel profile |

Accuracy is confirmed on a real surface and known trajectory, not by specified ranging accuracy. Refine longitudinal, lateral and angular error evaluation criteria in the test plan.

Monitor freshness and availability of each data source, consistency of velocities and IMU, indications of slip, localization quality, covariance and time synchronization. Reduce confidence in wheel estimates during slip; suspend AUTO and notify the operator on LiDAR loss or invalid localization. Do not continue autonomous movement on stale data. Conditions for further manual movement and recovery are defined in Safety and Diagnostics / Robot Logic.

Store raw LiDAR data, IMU, wheel telemetry, navigation estimates and profile change events on NVMe within the inspection session. Do not mix data from different profiles without appropriate labeling. Coordinate recording formats with Storage.

## 7. Integration and test plan

1. Verify DJI CAN telemetry: order, signs, RPM and angle scaling, timestamps, 0/360° transition, data freshness.
2. On original wheels, calibrate radii, geometry and odometry against known distances and turns; compare to the native DJI estimate.
3. Verify Livox IMU data, units, mounting transforms and temporal consistency.
4. Implement and verify the Wheel Type dropdown, a single motion/odometry profile and incompatible command rejection on Pi 5.
5. For each additional set, measure effective diameter and calibrate kinematics; verify turns, slip, drive loads and profile changes without pose jumps.
6. Integrate LiDAR-inertial and wheel estimates; verify operation on uniform sections and loss of individual sources.
7. Confirm the 1–2 m per 100 m requirements on reference routes including return, with cameras, lighting and data recording operating concurrently.

## 8. Project relationships and final review check

| Section | Requirement |
|---|---|
| [Chassis](01_Chassis.md) | Physical wheel sets, motion limits and CAN |
| [Storage](03_Storage.md) | Raw data, wheel profile and navigation metadata |
| [LiDAR](09_LiDAR.md) | Point clouds, IMU and synchronization |
| [Operator Terminal](12_Operator_Terminal.md) | Mandatory Wheel Type dropdown and active profile display |
| [Chassis / Mechanical integration](01_Chassis.md) | Actual dimensions, adapters, effective geometry |
| [Safety and Diagnostics](16_Safety_and_Diagnostics.md) | Blocking impermissible commands and invalid navigation |
| [System Integration](18_System_Integration.md) | Testing each set and profile switching |
| [Software Architecture](19_Software_Architecture.md) | Single profile owner, kinematics, odometry |
| [Robot Logic](21_Robot_Logic.md) | Profile confirmation, MANUAL / AUTO, safe change |

Mandatory final review item: verify Wheel Type consistency across all listed sections. Physical wheel replacement must change actual control logic and odometry calculation, not just the interface label. Do not consider alternative wheel support confirmed before hardware testing.

## 9. Sources

- [robomaster_can_controller — API and telemetry structures](https://github.com/iml130/robomaster_can_controller)
- [Livox Mid-360L — specification](https://www.livoxtech.com/mid-360l/specs)
- [Livox SDK2](https://github.com/Livox-SDK/Livox-SDK2)
- [Livox ROS Driver 2](https://github.com/Livox-SDK/livox_ros_driver2)
- [FAST-LIO2](https://github.com/hku-mars/FAST_LIO)
- [robot_localization](https://github.com/cra-ros-pkg/robot_localization)
- [ROS REP-103](https://www.ros.org/reps/rep-0103.html)
- [ROS REP-105](https://www.ros.org/reps/rep-0105.html)
- [ROS 2 Jazzy — tf2](https://docs.ros.org/en/jazzy/Concepts/Intermediate/About-Tf2.html)
