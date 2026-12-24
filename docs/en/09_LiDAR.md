# 09 — LiDAR

[Русский](../ru/09_LiDAR.md) · English

## 1. Subsystem purpose

Livox Mid-360L provides spatial perception of the blade interior, mapping, assessment of available space and YORIK-A localization. Its built-in IMU is used together with the point cloud and wheel odometry from the original DJI Motion Controller. Cameras are not used for visual odometry.

LiDAR connects directly to Raspberry Pi 5. No separate computing module, Ethernet switch or ESP32-S3 GPIO is required.

## 2. Hardware configuration

| Parameter | Livox Mid-360L |
|---|---|
| Quantity | 1 |
| Housing dimensions | 65 × 65 × 63 mm |
| Mass | 245 g |
| Horizontal / vertical FOV | 360° / −10° … +34° (typ.) |
| Near blind zone | 0.1 m |
| Range at 10% reflectivity | 45 m (typ., 100 klx) |
| Maximum range | 100 m |
| Ranging accuracy (1σ) | ≤3 cm at 10 m; ≤5 cm at 0.2 m, under manufacturer's test conditions |
| Angular accuracy (1σ) | <0.3° |
| Point rate | 100,000 points/s, first return |
| Frame rate | 10 Hz (typ.) |
| Scanning | Non-repetitive |
| IMU | ICM40609, built-in |
| Interface | 100BASE-TX Ethernet |
| Synchronization | PTP v2, GPS UTC + PPS |
| Operating voltage | 12–27 V DC |
| Operating power | Approximately 4.2 W |
| Operating temperature | −20…+65 °C |
| Sensor protection rating | IP67 |
| Laser safety | Class 1, 905 nm |

Source: [official Mid-360L specification](https://www.livoxtech.com/mid-360l/specs). Do not use MID-360 or MID-360S specifications for Mid-360L calculations. Range depends on reflectivity, beam direction and environmental conditions. Data in the 0.1–0.2 m range is suitable only as an indication; detection of small and low-reflectivity objects at distances up to 1 m is not guaranteed. Absence of points is not evidence of free space.

## 3. Mechanical integration

The sensor is mounted at the front with a forward tilt. Initial prototype candidate: 10–15°; final angle is determined from enclosure geometry and test results. In the forward longitudinal plane with a 15° tilt, the vertical sector is approximately −25° … +19°. Sector changes differ at other azimuths.

Design requirements:

- Rigid mounting with reproducible position and a known coordinate transform relative to the chassis.
- Verify the field of view using official sensor CAD and FOV models; minimize obstruction by the enclosure, Pan-Tilt, cameras and lighting arcs.
- Protect the optical window without beam-obstructing parts or glass; provide cleaning and removal access. Do not use the sensor housing as a structural support for other peripherals.
- Metal base with thermal contact: Livox recommendations are at least 3 mm thickness, 100 cm² exposed heat-dissipation area and 10 mm clearance around the sensor. Bottom housing temperature must remain below 80 °C; verify thermal conditions inside the blade.
- Secure connector and cable, observe cable bend radius of at least 60 mm according to the manual; account for connector protrusion when designing dimensions.

The LiDAR and built-in IMU coordinate systems are calibrated relative to `base_link`. Mounting geometry parameters are stored in the robot configuration. Transforms must not be applied twice in the driver and navigation stack.

## 4. Power supply

| P03 parameter | Value |
|---|---:|
| Design rail | Protected VBAT (18 V nominal; range and transient qualification required) |
| Typical consumption | 4.2 W / 0.35 A at 12 V |
| Startup load | Approximately 14 W / 1.17 A at 12 V, about 1 s |
| Preliminary calculated branch allowance | 18 W / 1.5 A at 12 V (calculation point, not the VBAT protection rating) |
| Energy for 25 minutes at 4.2 W | 1.75 Wh |

The specified 12–27 V range applies to voltage at the sensor input. The manufacturer recommends 15 V and a higher minimum voltage at low temperatures. Nominal 12 V does not guarantee sufficient margin; the currents at 12 V above are retained as calculation references. For direct VBAT, verify the full battery and YBMS protection range, harness voltage drop, cold startup, battery changeover and maximum lighting load. Do not allow voltage below the permissible minimum or transients above 27 V. Startup consumption is indicative, not a guaranteed upper limit.

No new 15 V system rail is introduced. According to [Power System](14_Power_System.md), the baseline is direct supply from protected VBAT, only after verification of the full voltage range and transients. If the branch cannot provide stable operation, revisit the supply solution before assembly; suitability has not yet been confirmed.

The P03 branch is protected independently of lighting and Pan-Tilt. Failure of another load must not shut down LiDAR. Protection rating, wiring and permissible transients are determined during power distribution design.

## 5. Ethernet and cable integration

```mermaid
flowchart LR
    PDB["Power Distribution Board"] --> P03["Protected P03"]
    P03 --> C["M12 cable harness"]
    PI["Raspberry Pi 5"] <-->|"Ethernet / UDP"| C
    C <--> L["Livox Mid-360L"]
```

| Parameter | Configuration |
|---|---|
| Pi 5 interface | Dedicated built-in Ethernet |
| Link speed | 100 Mbit/s |
| Transport | UDP |
| Addressing | Static IPv4 |
| Pi 5 IP candidate | 192.168.1.50/24 |
| Factory LiDAR IP | 192.168.1.1XX, XX is the last two serial number digits |
| Netmask | 255.255.255.0 |
| PoE | Not used |
| Pi 5 / ESP32 GPIO | 0 / 0 |

The LiDAR subnet is logically isolated from operator Wi-Fi and camera node USB Ethernet. Avoid address conflicts and do not assign a default route to this interface. Coordinate IP and UDP ports with the specific Mid-360L driver configuration; do not automatically copy MID-360 configuration.

For bench use, a separately purchased Livox Aviation Connector 1-to-3 Splitter Cable is used (M12 A-code 12-pin, RJ45, power, synchronization lines, 1.5 m length). The manufacturer limits its use to testing and debugging. For the operating rover, provide a reliable shielded harness with secured connectors according to the official pinout; specific implementation is determined during mechanical integration. Do not connect PoE or apply power to signal lines. Insulate unused GPS/PPS lines individually. Connect with power disconnected.

## 6. Software integration

| Component | Purpose |
|---|---|
| Livox Viewer 2 | Bench setup, diagnostics and point cloud verification |
| Livox SDK2 | Device communication, data and status acquisition |
| Livox ROS Driver 2 | Publishing LiDAR and IMU data to ROS 2 |
| RViz2 | Visualization of clouds, coordinates and trajectory |
| FAST-LIO2 | Candidate for LiDAR-inertial odometry |
| robot_localization | Candidate for fusion of navigation estimates |

The official Livox ROS Driver 2 changelog indicates Mid-360L support from 1.2.8 and Ubuntu 24.04 / ROS 2 Jazzy support from 1.2.6. This does not guarantee a ready-to-use build on Pi 5 ARM64. The main OS is Raspberry Pi OS Full 64-bit; Ubuntu 24.04 / ROS 2 Jazzy applies to the isolated Navigation container, native Livox SDK2 is the fallback. See [Software Architecture](19_Software_Architecture.md).

Pin compatible LiDAR firmware, SDK and driver versions after bench verification. Verify actual message formats, point and IMU timestamps, topic/frame IDs and coordinate transforms. SLAM and sensor fusion selection is a separate task; do not consider FAST-LIO2 or robot_localization approved.

PTP v2 via dedicated Ethernet is the preferred synchronization candidate. Verify Pi network interface timestamping support and modes, clock roles, synchronization accuracy and behavior on synchronization loss. GPS is not a mandatory dependency inside the blade. Photograph and navigation times must be comparable on the common session timebase.

## 7. Navigation and localization

```mermaid
flowchart TD
    L["Livox Mid-360L"] --> PC["3D point cloud"]
    L --> IMU["Built-in IMU"]
    DJI["DJI Motion Controller"] --> O["Wheel odometry"]
    PC --> N["Navigation and sensor fusion"]
    IMU --> N
    O --> N
    N --> MAP["3D map"]
    N --> POSE["Robot pose and quality"]
    N --> CLR["Clearance and obstacles"]
    POSE --> META["Inspection photo metadata"]
    CLR --> AUTO["Autonomous control"]
    POSE --> AUTO
```

Functions: mapping, estimation of robot position and orientation, assessment of clearance and constrictions, support for autonomous movement and return. The inspection coordinate origin is the blade entry point.

| Parameter | Design requirement |
|---|---|
| Desired localization error | ≤1 m per 100 m traveled |
| Maximum permissible error | 2 m per 100 m traveled |
| Photo association | Pose, time, position estimate quality |

Ranging accuracy is not equivalent to global localization accuracy. In a long uniform cavity, geometric degeneracy is possible: longitudinal displacement is weakly observable in point clouds. Wheel odometry helps compensate for this effect but itself depends on wheel type, slip and calibration. Accuracy requirements are confirmed by tests on a known trajectory, including return travel.

The front LiDAR also provides look-ahead geometry for future camera positions: associate observed blade areas with estimated pose/time and the camera row extrinsics in the common coordinate system, and supply per-sector predicted distance, orientation/shape, coverage and confidence to [Adaptive Inspection Lighting §6.1](08_Inspection_Lighting.md). Planned near-zone range sensors at the camera row (ToF is a candidate) locally validate/refine those estimates when the row reaches the point. Sensor quantity/model, coverage, accuracy and integration remain open; no new LiDAR guarantee, independent navigation system or replacement for hardware safety. Fusion details: [IMU and Odometry](10_IMU_and_Odometry.md).

## 8. Data storage

Provide optional recording of raw point clouds and IMU throughout the inspection for navigation reprocessing. When needed, store on the NVMe SSD in the corresponding inspection session, bounded by time and size; raw cloud recording is off by default (19.J). Mandatory customer export includes inspection materials and associated navigation metadata, not raw clouds. Exact format, retention and export policy for diagnostic data remain open and are coordinated with Storage and the software architecture.

| Calculation at 100,000 points/s | Volume |
|---|---:|
| At 16–32 bytes per point | 1.6–3.2 MB/s |
| For 25 minutes | 2.4–4.8 GB |
| For one hour | 5.76–11.52 GB |

This estimate excludes compression, metadata, IMU, file overhead and additional navigation products; it is not a specified network data rate or measured rosbag size. Verify reliable recording concurrently with cameras and video streaming. Raw data and export must not depend on external server availability during inspection.

## 9. Diagnostics and fault handling

Monitor Ethernet availability, data freshness, cloud rate and completeness, IMU reception, time synchronization, available sensor warnings, localization quality and recording status. Estimate UDP losses using available markers/counters and network measurements; do not assume a specific diagnostic field exists without verifying the SDK.

On loss of valid LiDAR data or localization, automatic movement is suspended. Do not continue autonomous navigation using a stale cloud. Resume after checking data freshness and navigation state under the rules of [Safety and Diagnostics](16_Safety_and_Diagnostics.md) and [Robot Logic](21_Robot_Logic.md). Manual recovery mode is defined separately.

## 10. Components and testing

| Component | Quantity |
|---|---:|
| Livox Mid-360L | 1 |
| Livox M12 1-to-3 Splitter Cable, bench | 1 |
| Operating shielded M12 harness | 1, implementation open |
| Mount and metal base | 1 set |
| Protected P03 branch | 1 |

Integration sequence:

1. Verify model markings, cable, polarity and input voltage; start using Livox Viewer 2.
2. Connect to dedicated Pi 5 Ethernet, build and verify SDK/ROS driver on the selected OS; visualize cloud and IMU.
3. Verify cold startup, voltage dips and transients during lighting activation and power source changeover.
4. Verify thermal behavior, mechanical FOV obstructions, installation angle and coordinate calibration.
5. Verify detection of near, thin and low-reflectivity objects, composite surfaces, behavior with window contamination and vibration.
6. Verify time synchronization, concurrent camera operation and NVMe recording; measure data loss and CPU load.
7. Test localization along a known trajectory with different wheel profiles and safe response to data loss.

Open parameters: final supply branch, operating harness, mounting angle and calibration, navigation stack selection, synchronization method and confirmation of accuracy. Hardware testing has not yet been performed.

## 11. Related sections and sources

- [Main Computer](02_Main_Computer.md), [Communication Buses](04_Communication_Buses.md), [Storage](03_Storage.md).
- [IMU and Odometry](10_IMU_and_Odometry.md), [Power System](14_Power_System.md), [Chassis / Mechanical integration](01_Chassis.md).
- [Software Architecture](19_Software_Architecture.md), [Robot Logic](21_Robot_Logic.md).
- [Livox Mid-360L — product](https://www.livoxtech.com/mid-360l), [specification](https://www.livoxtech.com/mid-360l/specs), [FAQ](https://www.livoxtech.com/mid-360l/faq).
- [Documentation, Viewer 2, CAD and FOV](https://www.livoxtech.com/mid-360l/downloads); User Manual v1.0, 2026.09, sections 1.2, 2.1, 3.1–3.3.
- [Livox SDK2](https://github.com/Livox-SDK/Livox-SDK2), [Livox ROS Driver 2](https://github.com/Livox-SDK/livox_ros_driver2), [changelog](https://github.com/Livox-SDK/livox_ros_driver2/blob/master/CHANGELOG.md).
- [FAST-LIO](https://github.com/hku-mars/FAST_LIO), [robot_localization](https://github.com/cra-ros-pkg/robot_localization) — candidates, compatibility unconfirmed.
