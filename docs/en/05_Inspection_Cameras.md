# 05 — Inspection Cameras

[Русский](../ru/05_Inspection_Cameras.md) · English

## 1. Subsystem purpose

The YORIK-A inspection imaging system is intended for detailed photography of internal wind turbine blade surfaces at successive points along the inspection route.

Four fixed cameras face radially outward from the transverse mounting arc toward the walls and upper part of the blade. Images are captured while the robot is stopped. Each camera performs an independent autofocus cycle before every photograph.

The robot's responsibility is limited to acquiring high-quality full-resolution originals, collecting and associating all accompanying telemetry with each frame, storing data locally and exporting it on operator command to an external computer or company server. Panorama processing is performed on the company server, not onboard the robot.

<<<<<<< HEAD
The course and zoom camera is addressed separately in [06_Course_and_Zoom_Camera.md](06_Course_and_Zoom_Camera.md).
=======
The course and zoom camera is addressed separately in [06_Course_and_Zoom_Camera.md (RU)](../ru/06_Course_and_Zoom_Camera.md).
>>>>>>> 3474f91986a4a21faef329e494d88df2648f21f7

## 2. Hardware configuration

| Component | Quantity | Purpose |
|---|---:|---|
| Raspberry Pi Camera Module 3 Standard | 4 | Inspection imaging channels |
| Raspberry Pi Zero 2 W | 2 | Independent control nodes for CAM-03 and CAM-04 |
| Raspberry Pi 5 8 GB | 1 | Central control and two local cameras |

Camera Module 3 Standard with Sony IMX708 sensor and factory IR-cut filter is used. Wide and NoIR variants are not part of the selected configuration. The priority is surface detail with sufficient angular overlap between the four cameras.

| Project-relevant parameter | Value |
|---|---|
| Full-resolution frame | 4608 × 2592 px (11.94 MP) |
| Field of view (H / V / D) | 66° / 41° / 75° |
| Focus range | 0.10 m — ∞ |
| Focusing | Software-controlled autofocus |
| Formats | JPEG; optional RAW/DNG |

Full specification: [Raspberry Pi Camera Module 3](https://www.raspberrypi.com/products/camera-module-3/).

## 3. Connection architecture

Two cameras connect directly to Raspberry Pi 5, and two to separate Raspberry Pi Zero 2 W boards. All four channels are controlled by the central computer through a unified logical interface.

| Identifier | Controlling computer | Link to Pi 5 |
|---|---|---|
| CAM-01 | Raspberry Pi 5 | CAM/DISP 0 (CSI) |
| CAM-02 | Raspberry Pi 5 | CAM/DISP 1 (CSI) |
| CAM-03 | Pi Zero 2 W No. 1 | USB 2.0 Gadget Ethernet |
| CAM-04 | Pi Zero 2 W No. 2 | USB 2.0 Gadget Ethernet |

```mermaid
flowchart TD
    PI["Raspberry Pi 5 / Camera Manager"]
    PI <-->|CSI 0| C1["CAM-01 / IMX708"]
    PI <-->|CSI 1| C2["CAM-02 / IMX708"]
    PI <-->|USB 2.0 Gadget Ethernet| Z1["Pi Zero 2 W No. 1"]
    PI <-->|USB 2.0 Gadget Ethernet| Z2["Pi Zero 2 W No. 2"]
    Z1 <-->|CSI| C3["CAM-03 / IMX708"]
    Z2 <-->|CSI| C4["CAM-04 / IMX708"]
    PI -->|Originals and metadata| SSD["NVMe SSD 1 TB"]
```

Each camera has a persistent identifier independent of OS device detection order. Each remote node has its own network connection and controls its camera locally.

Compatible 22-pin → 15-pin CSI cables are used for all four cameras. Length is determined by the mechanical layout. Cameras connect directly; the USB3 Hub is used only for export, backup communication and servicing, not camera nodes. Ethernet switches and CSI multiplexers are not envisaged.

Interface allocation: [04_Communication_Buses.md](04_Communication_Buses.md).

## 4. Inspection viewing geometry

The target sector is the upper half of the blade cross section (180°). Cameras are mounted on a transverse arc; the long dimension of the image follows the arc and the lenses point **radially outward from the arc**, not along the robot's longitudinal travel axis.

```text
                    Upper blade wall
             .-----------------------------.
          .-'      ↑               ↑        '-.
        .'     ↖   /               \   ↗       '.
       /          /                 \             \
      |      [C02]                   [C03]         |
      |         ╲                     ╱            |
      |  ←── [C01]╲_________________╱[C04] ──→   |
      |             Transverse arc                 |
      |         ┌───────────────────┐              |
      |         │    YORIK / ⊗      │              |
      |         └───────────────────┘              |
      '--------------------------------------------'

     Rear view in the robot's direction of travel.
     ⊗ — robot longitudinal axis pointing away from viewer.
     Arrows — optical directions outward from the arc.
```

Schematic representation, not to scale. Optical axes lie predominantly in the plane of the cross section shown. Exact directions are given in the calculation model below.

| Camera | Preliminary optical axis angle α |
|---|---:|
| CAM-01 | 157.5° (outward, up-left) |
| CAM-02 | 112.5° (outward, up-left) |
| CAM-03 | 67.5° (outward, up-right) |
| CAM-04 | 22.5° (outward, up-right) |

Angle α is measured counterclockwise from the right horizontal axis in the cross section shown. With 45° spacing and a 66° field of view, theoretical overlap between neighboring channels is 21° (approximately 31.8% of the angular field).

This is an initial angular model, not approved mounting dimensions or a guarantee of no blind spots. Actual overlap depends on lens spacing, wall shape, distance to the surface, enclosure features and optical distortion. One image set covers the transverse sector, not the entire three-dimensional upper hemisphere. Longitudinal coverage is achieved by successive inspection stops.

Exact angles, arc height, camera spacing and inspection interval are determined during mockup construction and verification of actual coverage.

## 5. Calculated spatial detail

To assess defect detection capability, use a geometric reference for a full-resolution frame with a 66° horizontal field of view:

`Frame width = 2 × distance × tan(33°)`

`GSD = frame width / 4608 px`

| Distance from lens | Width of captured area | Calculated spatial detail |
|---:|---:|---:|
| 0.10 m | 0.130 m | 0.028 mm/px |
| 0.25 m | 0.325 m | 0.070 mm/px |
| 0.50 m | 0.649 m | 0.141 mm/px |
| 1.00 m | 1.299 m | 0.282 mm/px |
| 2.00 m | 2.598 m | 0.564 mm/px |

The calculation assumes a flat surface perpendicular to the optical axis and idealized lens geometry. GSD is not a guaranteed minimum detectable defect size. Actual spatial detail is tested on nearby, distant, dark and reflective surfaces under normal lighting. Minimum focus distance and wall inclination must be considered.

## 6. Inspection capture cycle

```mermaid
flowchart TD
    STOP["STOP: stop and confirm stationary state"] --> LIGHT["LIGHTING: set and stabilize illumination"]
    LIGHT --> PREP["PREPARE: four cameras ready"]
    PREP --> AF["AUTOFOCUS: independent cycle for each camera"]
    AF --> F{"Focus confirmed?"}
    F -->|Yes| EXP["EXPOSURE: stabilize exposure and WB"]
    F -->|No| ERR["Error handling / limited retry"]
    EXP --> CAP["CAPTURE: full-resolution frames + capture time"]
    CAP --> META["Associate telemetry with each frame"]
    META --> TRANS["TRANSFER: obtain frames from remote nodes"]
    TRANS --> SAVE["SAVE: originals and metadata to NVMe"]
    SAVE --> CHECK{"Frame set and metadata saved?"}
    CHECK -->|Yes| NEXT["CONTINUE: permit cycle continuation"]
    CHECK -->|No| ERR
    ERR -->|Retry possible| PREP
    ERR -->|Retries exhausted| POLICY["Record failure and Robot Logic decision"]
```

Preparation, focusing and capture for individual channels are performed in parallel where possible. Independent exposure and white balance for each camera must stabilize under the selected lighting mode. A repeated capture request performs a new autofocus cycle.

Hardware shutter synchronization is not required at this stage. Instead, each frame is assigned its own capture timestamp, and all frames from one cycle are linked to a common inspection point. Software time synchronization of camera nodes and the main computer with navigation telemetry is required.

Retry count, timeouts and the decision whether to continue motion with an incomplete frame set are defined in [Robot_Logic.md — draft](../../Robot_Logic.md). Continued motion is not automatically permitted after a capture error.

## 7. Control and autofocus

`libcamera` / `Picamera2` are envisaged for control of all four cameras. The specific compatible software environment for Pi 5 and Pi Zero 2 W is verified during integration; detailed configuration belongs to the software chapter.

| Functional module | Responsibility |
|---|---|
| Inspection Manager | Start cycle at inspection point |
| Camera Manager | Coordinate local and remote cameras |
| Local Camera Service | Control two Pi 5 CSI cameras |
| Remote Camera Service | Control individual Pi Zero 2 W camera |
| Storage Manager | Receive, associate telemetry, save and acknowledge write |
| Diagnostics | Camera status, errors and operator notification |

Names indicate functional roles, not final software class, process or ROS 2 Node names.

| Result | System response |
|---|---|
| Focus Success | Permit capture; AF result stored in metadata |
| Focus Failed / Timeout | Record error and limited retry |
| Capture Failed | Repeat capture cycle with autofocus |
| Transfer / Storage Failed | Repeat transfer or write without losing frame identifier |
| Repeated Failure | Notify central controller and operator |

Autofocus success confirms AF completion but does not guarantee required image sharpness. Image quality is checked separately during imaging system tests.

## 8. Originals, telemetry and data transfer

Full-resolution JPEG is the primary working format. RAW/DNG capability is retained as an optional mode; final recording modes are refined during testing.

Each photograph must be unambiguously linked to all related telemetry. The following data are retained (values or unambiguous references to corresponding telemetry records):

| Data | Purpose |
|---|---|
| Inspection ID / Capture Point ID | Inspection session and capture point |
| Camera ID / Frame ID | Original image identification |
| Capture Timestamp | Actual frame acquisition time, UTC and association with monotonic time scale |
| Robot Position / Orientation | Position and orientation at capture time |
| Navigation Telemetry | LiDAR, IMU, odometry and related navigation data |
| Camera Metadata | Exposure, gain, white balance, lens position, AF result |
| Camera Calibration | Identifier of active geometric calibration |
| Lighting State | Active zones, intensity and lighting parameters |
| System Telemetry | Accompanying equipment status and errors at capture time |

Telemetry must correspond to capture time, not the time when the file is received over USB or written to NVMe. Unavailable or unreliable data must be explicitly marked rather than replaced by fictitious values. Exact synchronization and interpolation scheme and metadata formats are defined in the software chapter.

A remote camera node temporarily stores the original and transfers it to Pi 5. ACK is issued only after the frame and associated metadata have been successfully stored on NVMe. Until acknowledged, the copy remains available for retransmission. Buffer type (RAM or microSD) has not yet been selected; the need to retain data on power loss is considered in selection.

```mermaid
flowchart LR
    C["4 inspection cameras"] --> PI["Pi 5 / data association"]
    T["Telemetry, navigation, lighting"] --> PI
    PI --> SSD["NVMe / originals + metadata"]
    HMI["Operator / export command"] --> PI
    SSD -->|Export on command| DEST["External computer or company server"]
    DEST --> S["Company server"]
    S --> P["Panorama processing / stitching"]
```

| YORIK-A responsibility | External company server responsibility |
|---|---|
| Capture full-resolution originals | Receive inspection materials |
| Collect, time-synchronize and associate telemetry | Panorama processing and image stitching |
| Local storage and completeness checks | Further inspection data processing |
| Export originals and associated data on command | Generate derivative materials |

The robot does not perform panorama processing and does not depend on external server availability during inspection. On communication loss, already saved materials remain on NVMe. Derived panoramas do not replace originals. Deleting source materials from the robot is allowed only on explicit command after export, according to [03_Storage.md](03_Storage.md).

Export protocol, integrity verification and server implementation are defined separately; receipt by an external computer is allowed as an intermediate step in transfer to the company server.

## 9. Mechanical integration and calibration

- Rigid mounting of four cameras on a transverse arc with lenses pointing outward.
- Angle adjustment during initial setup and reproducible position after servicing.
- Protection of lenses, boards and connectors and securing CSI/USB cables; independent replacement of each node.
- Keep enclosure and lighting elements out of the working field of view; prevent direct lens glare.
- Individual optical calibration of each camera and determination of its position and orientation relative to the robot coordinate system.
- Retain calibration parameters with inspection data for subsequent server processing.

Final construction and cable lengths are determined in [01_Chassis.md — mechanical integration](01_Chassis.md).

## 10. Power supply

The imaging system belongs to P01 Computing. Cameras are powered through CSI from the corresponding computing boards; Pi Zero 2 W boards are powered from the auxiliary 5 V rail.

| Component | Quantity | Operating power, total | Peak power, total |
|---|---:|---:|---:|
| Camera Module 3 | 4 | 4 W | 5 W |
| Raspberry Pi Zero 2 W | 2 | 4 W | 6 W |
| **Total** | | **8 W** | **11 W** |

These values are a preliminary power budget, not measurement results. They are already included in P01 and must not be added again to the robot budget. Separate node supplies must prevent backfeeding through USB VBUS. Available USB current, actual peaks and supply method are verified during integration.

<<<<<<< HEAD
Details: [14_Power_System.md](14_Power_System.md).
=======
Details: [14_Power_System.md (RU)](../ru/14_Power_System.md).
>>>>>>> 3474f91986a4a21faef329e494d88df2648f21f7

## 11. Diagnostics and integration checks

| Parameter | Purpose |
|---|---|
| Camera Online / Node Status | Availability of each channel and node |
| Autofocus / Lens Position | Focus status |
| Capture Status / Duration | Capture result and duration |
| Exposure / Gain | Image parameters |
| Transfer / Storage Confirmation | Transfer state and storage acknowledgement |
| Frame / Error Counter | Frame and error accounting |
| Time Synchronization / Metadata Status | Reliability of telemetry association |
| Node Temperature | Remote node thermal condition |

Diagnostics are displayed in Web HMI with identification of the specific camera and stage of failure. Individual camera service restart is envisaged without mandatory restart of the entire robot.

During integration, verify concurrent operation of two local and two remote cameras, full-resolution capture with independent AF, actual field of view and overlap, sharpness at different distances and lighting conditions, cycle parallelism, USB throughput, independent exposure, time synchronization, correctness of ACK and retransmission, preservation of materials on link loss and external export completeness. Physical functionality of the hybrid configuration has not yet been confirmed.

## 12. Independent RP-CAM-01 technology

RP-CAM-01 is an independent, reusable technology platform. Camera nodes with local autofocus control, capture, temporary storage and original transfer must remain usable in other Yorik versions, other robots and autonomous or stationary inspection systems.

Replacing the imaging system in a future YORIK version must not invalidate the developed independent camera node technology.

## 13. Components and technical sources

| Component | Quantity | Note |
|---|---:|---|
| Raspberry Pi Camera Module 3 Standard | 4 | IMX708, autofocus |
| Raspberry Pi Zero 2 W | 2 | CAM-03 / CAM-04 |
| CSI Camera Cable 22-pin → 15-pin | 4 | Lengths after mockup |
| USB 2.0 Data Cable | 2 | Gadget Ethernet |
| microSD | 2 | Accounted for in Storage |
| Independent power cables | As needed | According to P01 check results |
| Camera mounts / protective elements | 4 sets | Transverse arc |
| Pi Zero 2 W mounts | 2 sets | Mechanical integration |

Raspberry Pi 5, NVMe and central power system belong to their own chapters and are not duplicated in the imaging system procurement list.

<<<<<<< HEAD
**Related documents:** [02_Main_Computer.md](02_Main_Computer.md), [03_Storage.md](03_Storage.md), [04_Communication_Buses.md](04_Communication_Buses.md), [08_Inspection_Lighting.md](08_Inspection_Lighting.md), [10_IMU_and_Odometry.md](10_IMU_and_Odometry.md), [12_Operator_Terminal.md](12_Operator_Terminal.md), [14_Power_System.md](14_Power_System.md), [01_Chassis.md — mechanical integration](01_Chassis.md), [19_Software_Architecture.md](19_Software_Architecture.md), [Robot_Logic.md — draft](../../Robot_Logic.md).
=======
**Related documents:** [02_Main_Computer.md](02_Main_Computer.md), [03_Storage.md](03_Storage.md), [04_Communication_Buses.md](04_Communication_Buses.md), [08_Inspection_Lighting.md (RU)](../ru/08_Inspection_Lighting.md), [10_IMU_and_Odometry.md (RU)](../ru/10_IMU_and_Odometry.md), [12_Operator_Terminal.md (RU)](../ru/12_Operator_Terminal.md), [14_Power_System.md (RU)](../ru/14_Power_System.md), [01_Chassis.md — mechanical integration](01_Chassis.md), [19_Software_Architecture.md (RU)](../ru/19_Software_Architecture.md), [Robot_Logic.md — draft](../../Robot_Logic.md).
>>>>>>> 3474f91986a4a21faef329e494d88df2648f21f7

**Primary sources:**

- [Raspberry Pi Camera Module 3](https://www.raspberrypi.com/products/camera-module-3/)
- [Raspberry Pi Zero 2 W](https://www.raspberrypi.com/products/raspberry-pi-zero-2-w/)
- [Raspberry Pi Camera Cable](https://www.raspberrypi.com/products/camera-cable/)
- [Raspberry Pi Camera Software](https://www.raspberrypi.com/documentation/accessories/camera-software.html)
- [Picamera2 — GitHub](https://github.com/raspberrypi/picamera2)
- [libcamera](https://libcamera.org/)
