# 03 — Storage

## V05.A — media retention (24 Dec 2026, target contract)

This supersedes earlier capture JPEG and external-export cleanup rules. Commit working DNG and segmented MJPEG/MKV on NVMe with telemetry before durable ACK. Automatic or manual batch processing follows FINISH. Archive one final file per result (JPEG or AVIF, MP4 H.264 or H.265), source links, metadata, telemetry and recipe revision. Archive files are immutable. Retain sources in development. Release working files only with retention off for that type, a qualified workflow and a complete, decodable, quality-checked, durable result. Preserve sources on failure.

HDD export never authorizes cleanup. Even after HDD import, reconcile IDs, sizes, SHA-256, metadata, telemetry and current Manifest revision/hash with the server. Server independently verifies and commits the package. Persist its receipt locally. Recheck current server presence before deletion, exclude active or unverified dependencies and require explicit lease-owner confirmation. Preserve history, catalogue, metadata and receipts. One configured SQLite catalogue per environment. Earlier layout and sizing examples define neither a second database nor a capacity budget.

### Diagnostic captures (27 Dec 2026)

Owner-approved simple layout, relative to the configured Storage root: `TEST/YYYY-MM-DD/CAMxx/`. Each camera directory contains that day's real diagnostic photographs and matching contemporaneous metadata; an optional viewing derivative belongs alongside its original, not in a second archive. Use the existing Catalogue, immutable capture/media identities and durable commit/reconciliation; no extra database, Mission directory or copy of the original. Storage generates and validates paths from recorded capture identity and date, not user-supplied paths. Use the UTC capture date, frozen at capture so a late commit/retry cannot change the path. TEST here is the diagnostic material purpose, not synthetic data or permission to bypass SCH/SSM. Keep diagnostic material outside Mission archives and statistics.

[Русский](../ru/03_Storage.md) · English

**InspektoCrawler “Yorik” · YORIK-A**

## 1. Primary storage

Yorik uses a single primary **1 TB NVMe SSD**, connected to Raspberry Pi 5 through **Pimoroni NVMe Base Duo (PIM704)**. It holds the operating system, robot software and inspection data.

| Parameter | YORIK configuration |
|---|---|
| Adapter | Pimoroni NVMe Base Duo PIM704 |
| Interface | PCIe 2.0 ×1 via switch; shared bandwidth between slots |
| Drive | M.2 NVMe SSD, 1 TB |
| Preferred form factor | 2280 |
| Preferred memory type | TLC NAND |
| OS boot | NVMe |
| Slot A | 1 TB TLC NVMe: OS, software and data |
| Slot B | Empty, reserved for expansion |
| Mounting | Under Raspberry Pi 5 |

Mounting the adapter underneath leaves the upper part of the computing assembly available for the Active Cooler and CAN HAT. The general layout is described in [02 — Main Computer](02_Main_Computer.md).

SSD selection prioritizes low power consumption, moderate heat generation, write endurance (TBW), sustained write performance, NVMe Base Duo compatibility and availability of NVMe Health/SMART. Maximum rated speed is secondary because of the PCIe interface limit. The specific SSD model is determined before procurement.

PIM704 is selected for hardware expansion headroom; the initial configuration remains single-drive. A second SSD, RAID, physical separation of OS and data between drives, and a PCIe accelerator are outside current procurement and development scope. Both M.2 slots share one upstream PCIe Gen 2 ×1 connection; Gen 3 is not used. Duo NVMe boot requires Raspberry Pi 5 EEPROM firmware dated 17 May 2024 or later. During integration verify dimensions, cooling, switch and SSD consumption, adequacy of the dedicated 5.1 V / 5 A supply, and NVMe/microSD boot. If supplementary Duo power is needed, use only the coordinated Pi 5 supply and prevent backfeeding. Install or remove SSDs only with power disconnected. Populating slot B requires separate verification.

## 2. Storage architecture

Raspberry Pi 5 is the central owner of inspection data. Materials are stored locally regardless of operator terminal availability. The terminal is used for control, observation and data export but is not a mandatory part of the recording path.

```mermaid
flowchart TD
    C12["2 × Camera Module 3"] -->|CSI| PI["Raspberry Pi 5 · Data Management"]
    C34["2 × Pi Zero 2 W + CM3"] -->|USB Gadget Ethernet| PI
    UVC["Course camera"] -->|USB| PI
    NAV["LiDAR / IMU / odometry"] --> PI
    TEL["Subsystem telemetry"] --> PI
    PI -->|PCIe| SSD["NVMe SSD · 1 TB"]
    SSD --> SYS["OS / software / configuration / system logs"]
    SSD --> DATA["Inspection sessions"]
    DATA --> EXPORT["External export after inspection"]
    PI <-->|Web HMI / Wi-Fi| HMI["Operator terminal"]
```

| Category | Contents |
|---|---|
| System | OS, software, configurations and calibration data |
| Inspection | Original photographs, recorded video |
| Navigation | LiDAR, IMU, odometry and spatial maps |
| Metadata | Timestamps, identifiers and capture parameters |
| Diagnostics | System logs, telemetry and emergency events |

System and inspection data are logically separated. Filling the inspection storage area must not deprive the OS of necessary free space. Implementation using separate partitions or quotas is determined in [18 — Software Architecture](19_Software_Architecture.md).

## 3. Inspection data organization

Each inspection forms an independent session. All materials from one inspection have a common identifier and can be exported as a single package.

Conceptual directory structure:

```text
Inspections/
└── Inspection_ID/
    ├── Photos/          # Original frames
    ├── Video/           # Video recordings
    ├── LiDAR/           # Spatial data
    ├── Navigation/      # Trajectory, IMU, odometry
    ├── Telemetry/       # Equipment status
    ├── Metadata/        # Associated data
    ├── Logs/            # Inspection log
    └── Manifest.json    # Session description
```

| Frame metadata | Purpose |
|---|---|
| Inspection ID / Camera ID / Frame ID | Unambiguous identification of session, camera and frame |
| Timestamp | Capture time; UTC and monotonic time scale for correlating events |
| Robot Position / Orientation | Position and orientation at capture time |
| Camera Settings | Capture parameters, including exposure |
| Lighting State | Active zones and lighting intensity |

Original frames are retained independently of panorama generation and further processing. Derived images do not replace original materials. Synchronization procedure, recording formats, filenames and exact manifest structure are defined in the software architecture chapter.

D02.C.06 refines this conceptual layout: stable hierarchy and IDs; ordinary originals plus SQLite catalogue; staged durable acquisition and versioned Manifest; direct incremental HTTPS server sync and verified external drive export preserving relative hierarchy in a unique directory. Keep logical separation without repartitioning the current installation. The installed Pi 5 SD card may host isolated test data without modifying boot/recovery data. Explicit cleanup requires the current verified revision and confirmed retained external copy. See [approved detailed storage contract](../Build_Development/01_Operator_HUD/StorageMissionSync.md).

## 4. Raspberry Pi 5 service storage

A microSD card is used as an auxiliary medium for servicing, diagnostics, software recovery and independent hardware tests. The primary OS and inspection data reside on NVMe.

EEPROM boot priority is configured for NVMe while retaining the possibility of service boot from microSD. A service card does not replace SSD data backups.

## 5. Raspberry Pi Zero 2 W camera node storage

Each of the two independent camera nodes has its own microSD for the OS. High Endurance cards are preferred, along with reducing unnecessary continuous OS writes. The primary storage for capture results remains on Pi 5.

```mermaid
sequenceDiagram
    participant CAM as Pi Zero 2 W + CM3
    participant BUF as Temporary buffer
    participant PI as Raspberry Pi 5
    participant SSD as NVMe SSD
    CAM->>BUF: Save acquired frame
    BUF->>PI: Transfer frame and metadata over USB Ethernet
    PI->>SSD: Write to inspection session
    SSD-->>PI: Successful write
    PI-->>CAM: Storage ACK
    CAM->>BUF: Permit deletion of temporary copy
    Note over CAM,PI: Without ACK the copy is retained for retransmission
```

Transfer acknowledgement is issued after the frame and metadata have been successfully stored on NVMe, not simply after a network message has been received. Duplicate frames during retransmission must be prevented. The detailed protocol and durable-write criterion are defined in the software architecture.

The temporary buffer type (RAM or microSD) is determined during camera node development. RAM reduces card wear but loses its contents on power loss; microSD storage allows pending frames to survive if a correct write mechanism is used. Card capacity and buffer overflow policy are determined together with [05 — Inspection Cameras](05_Inspection_Cameras.md).

## 6. Estimated storage budget

The 1 TB capacity is intended to hold multiple inspection sessions without mandatory export after every pass. The following calculation is an example for estimating drive capacity, not a prescribed capture rate or approved formats.

| Input parameter | Example value |
|---|---:|
| Inspection duration | 25 min |
| Inspection cameras | 4 |
| Capture interval | 10 s |
| Number of frames | 600 |
| JPEG / RAW size | 6 / 18 MB |
| Total recorded video bitrate | 8 Mbit/s — Historical example only, invalid for CAM05 MJPEG input. |

| Scenario | Photographs | Video | Total |
|---|---:|---:|---:|
| JPEG | 3.6 GB | 1.5 GB | 5.1 GB |
| RAW | 10.8 GB | 1.5 GB | 12.3 GB |
| JPEG + RAW | 14.4 GB | 1.5 GB | 15.9 GB |

LiDAR, navigation data, telemetry and file overhead are not included in the example. Assuming 800 GB allocated to inspections, this corresponds to approximately 156, 65 or 50 sessions respectively before additional data are included. Decimal MB/GB/TB units are used.

The final budget is refined using actual frame sizes, recording duration, capture rate and spatial data volume. System area size and free space reserve are not yet fixed.

## 7. Reliability and data integrity

| Event | System requirement |
|---|---|
| Loss of terminal connection | Already recorded data remain stored; continued recording depends on the inspection state |
| Loss of camera node connection | Retain temporary copy and retransmit |
| Insufficient free space | Warn operator, prohibit a new inspection when reserve is insufficient, protect system area |
| Low battery charge | Save data and perform controlled shutdown |
| Sudden power loss | Minimize losses and recover incomplete sessions |
| SSD overheating or degradation | Diagnostics, warning and actions according to safety logic |
| Inspection completion | Check material completeness and allow export |
| Archive deletion | Explicit command only after current server verification (§03 V05.A) |

CAM01–CAM05 and TABLET originals are stored on NVMe and registered in the common SQLite database. Hierarchy: Wind Farm → Turbine → Blade → Mission; shared turbine identification photographs may be linked to several missions without duplicating the original. Unified export includes all sources and manifest/metadata; Ethernet, external SSD or Wi-Fi. Repeat export transfers missing/new materials, checking SHA-256 and completeness. A shared original is not deleted while related unexported inspections exist. SQLite, metadata, history and export confirmations are retained throughout the robot's service life.
Backups of robot software and configuration, and external storage of exported inspection materials, are envisaged. A single SSD does not provide hardware redundancy. The specific filesystem, backup mechanism and export verification method are defined in the software chapter.

Integration checks include booting from NVMe and service microSD, writing under concurrent camera and navigation load, SSD temperature and power consumption, behavior when storage fills, communication interruption and power loss, recovery of incomplete sessions and export integrity.

## 8. Diagnostics

The Web HMI provides the following parameters:

| Parameter | Purpose |
|---|---|
| Storage Capacity / Free Space | Total and available capacity |
| Estimated Inspections | Estimated remaining inspection count based on actual space consumption |
| SSD Temperature / Health | NVMe temperature and health |
| Data Written | Total data written |
| Storage Errors | Read and write errors |
| Camera Transfer Status | Frame transfer status |
| Inspection Data Size | Current session size |

## 9. Subsystem interaction

| Subsystem | Interaction |
|---|---|
| [Main Computer](02_Main_Computer.md) | Drive, OS and data recording management |
| [Communication Buses](04_Communication_Buses.md) | PCIe and USB Gadget Ethernet |
| [Inspection Cameras](05_Inspection_Cameras.md) | Original frames, metadata and transfer acknowledgement |
| [Course & Zoom Camera](06_Course_and_Zoom_Camera.md) | Video materials |
| [LiDAR](09_LiDAR.md) / [IMU & Odometry](10_IMU_and_Odometry.md) | Spatial data and trajectory |
| [Operator Terminal](12_Operator_Terminal.md) | Storage status and data export |
| [Power System](14_Power_System.md) | Drive power and controlled shutdown |
| [Chassis / Mechanical integration](01_Chassis.md) | Mounting, cooling and securing PCIe FFC |
| [Safety & Diagnostics](16_Safety_and_Diagnostics.md) | Storage errors and protective actions |
| [Software Architecture](19_Software_Architecture.md) | Formats, filesystem, recording and backup |
| [Robot Logic](21_Robot_Logic.md) | Inspection session lifecycle |

## 10. Components and sources

| Component | Quantity |
|---|---:|
| Pimoroni NVMe Base Duo PIM704 | 1 |
| NVMe SSD 1 TB | 1 |
| PCIe FFC | 1, included |
| NVMe Base Duo mounting kit | 1 set |
| Service microSD for Raspberry Pi 5 | 1 |
| Operating microSD for Raspberry Pi Zero 2 W | 2 |

The SSD model, microSD models and capacities are determined before procurement. Adapter, cable and mounting kit are accounted for as a supplied kit, without duplicate entries in the common BOM.

**Manufacturer documentation:**

- [Pimoroni NVMe Base Duo](https://shop.pimoroni.com/products/nvme-base-duo-for-raspberry-pi-5)
- [Pimoroni NVMe Base Duo installation guide](https://learn.pimoroni.com/article/getting-started-with-nvme-base-duo)
- [Raspberry Pi — hardware documentation](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html)
- [Raspberry Pi — configuration and boot](https://www.raspberrypi.com/documentation/computers/configuration.html)
