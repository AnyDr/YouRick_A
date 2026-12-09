# 02 — Main Computer

[Русский](../ru/02_Main_Computer.md) · English

**InspektoCrawler “Yorik” · YORIK-A**

## 1. Computing platform

**Raspberry Pi 5 8 GB** is used as the main computer. The RAM capacity is selected to accommodate navigation, image processing and concurrent subsystem operation. Heavy local AI models are not envisaged at this stage.

| Function | Purpose in YORIK |
|---|---|
| System Management | Coordination of subsystems and operating modes |
| Motion Control | High-level DJI chassis control |
| Navigation | Processing LiDAR, IMU and odometry |
| Inspection Management | Organizing routes, stops and image capture |
| Camera Management | Camera control, autofocus and image acquisition |
| Video Streaming | Transmitting the selected video stream to the operator |
| Data Recording | Local recording of originals, video and metadata |
| Web HMI | Hosting the operator interface |
| Network Management | Providing an autonomous local network |
| Diagnostics | Collecting system telemetry and logging |
| Peripheral Management | Exchanging commands and data with ESP32-S3 |

The main computer coordinates robot operation without replacing the original low-level DJI motion controller or independent emergency protection mechanisms.

## 2. Hardware interface allocation

| Interface | Purpose |
|---|---|
| MIPI CSI/DSI ×2 | Two Raspberry Pi Camera Module 3 inspection cameras |
| USB 2.0 ×2 | Two Raspberry Pi Zero 2 W nodes via USB Gadget Ethernet |
| USB 3.0 ×1 | Course UVC camera |
| USB 3.0 ×1 | Raspberry Pi USB 3 Hub: Gigabit Ethernet export, ALFA Plan B, external SSD, service as ports permit |
| Gigabit Ethernet | Dedicated Livox LiDAR connection |
| PCIe 2.0 ×1 | Pimoroni NVMe Base and 1 TB SSD |
| GPIO 40-pin | Isolated CAN HAT and peripheral interfaces |
| Micro HDMI ×2 | Service display connection |
| Debug UART | Low-level service diagnostics |
| Fan Connector | Active Cooler |
| RTC Battery Connector | Clock backup supply |
| USB-C | Computing node power connection option |
| microSD | Auxiliary or recovery boot medium |
| Power Button | Local service power control |
| PoE Connector | Not used in baseline configuration |

Both MIPI interfaces are allocated to cameras. No built-in display is envisaged. The primary operator interface is the local Web HMI.

```mermaid
flowchart LR
    PI["Raspberry Pi 5 · 8 GB"]
    PI <-->|CSI 0 / 1| CAM["2 × Camera Module 3"]
    PI <-->|USB 2.0 Gadget Ethernet| ZERO["2 × Pi Zero 2 W + CM3"]
    PI <-->|USB 3.0| UVC["Course camera"]
    PI <-->|USB 3.0| RES["USB3 Hub / export / Wi-Fi Plan B"]
    PI <-->|Gigabit Ethernet| LIDAR["Livox LiDAR"]
    PI <-->|PCIe| SSD["NVMe SSD · 1 TB"]
    PI <-->|SPI / GPIO| CAN["Isolated CAN HAT"]
    PI <--> MCU["ESP32-S3 / peripherals"]
    PI -->|PWM| FAN["Active Cooler"]
    RTC["RTC Battery"] --> PI
```

GPIO allocation and bus configuration are described in [04 — Communication Buses](04_Communication_Buses.md). The peripheral controller communication interface is defined in its corresponding section.

## 3. Cooling system

The official **Raspberry Pi Active Cooler** is connected to the dedicated fan connector. Factory automatic PWM control according to SoC temperature and tachometer feedback are retained; no separate fan controller is required.

| SoC temperature | Factory PWM step |
|---|---:|
| Below 50 °C | 0% |
| 50–59 °C | 30% |
| 60–66 °C | 50% |
| 67–74 °C | 70% |
| 75 °C and above | 100% |

When temperature decreases, the factory hysteresis of 5 °C is applied. Actual settings depend on system configuration.

The design must provide unobstructed air intake and exhaust, sufficient clearance under the CAN HAT and no obstructions from cables. SoC temperature, fan status and indications of thermal throttling are included in system telemetry.

Final diagnostic thresholds are determined when integrating cooling into the enclosure.

## 4. Power supply

The computing node is powered by the YORIK auxiliary power system. Calculated parameters of group P01:

| Parameter | Value |
|---|---:|
| Bus voltage | 5.1 V DC |
| Pi 5 supply capacity | 5 A |
| P01 operating power | 20 W |
| Calculated peak power | 35 W |
| Design capacity of entire group | 8 A / 40.8 W |

The 8 A capacity applies to the entire computing group, not current through Raspberry Pi. The standard total USB power budget is 600 mA or 1.6 A with the appropriate power source configuration. Separate power for camera nodes is allowed, with backfeeding via USB VBUS prevented.

<<<<<<< HEAD
Pi 5 power delivery, DC/DC selection, protection and shutdown sequence are described in [14 — Power System](14_Power_System.md).
=======
Pi 5 power delivery, DC/DC selection, protection and shutdown sequence are described in [14 — Power System (RU)](../ru/14_Power_System.md).
>>>>>>> 3474f91986a4a21faef329e494d88df2648f21f7

## 5. RTC — Real-Time Clock

Backup power for the integrated clock is necessary to retain absolute time when the main batteries are disconnected and during autonomous operation without Internet access.

RTC is used for timestamps of photographs, video recordings, inspection sessions, system logs and emergency events.

The official Raspberry Pi RTC Battery or a compatible rechargeable cell is envisaged. For a compatible rechargeable battery permitting charging up to 3.0 V, the following setting is envisaged:

```ini
dtparam=rtc_bbat_vchg=3000000
```

Non-rechargeable cells must not be used with charging enabled. Synchronization of camera and navigation timestamps is implemented separately in software.

## 6. Mechanical integration

The computing block is constructed as a compact, serviceable assembly.

```mermaid
flowchart TD
    HAT["Isolated CAN HAT"]
    GAP["Mounting and airflow clearance"]
    COOL["Active Cooler"]
    PI["Raspberry Pi 5 · 8 GB"]
    BASE["Pimoroni NVMe Base + SSD 1 TB"]
    HAT --- GAP --- COOL --- PI --- BASE
    PI -. PCIe FFC .-> BASE
```

*The diagram shows relative component placement, not a mechanical assembly drawing.*

Preliminary space allowance: **100 × 70 × 50 mm**, excluding protruding connectors, cables and additional mounting clearances.

Layout requirements:

- Access to mounting screws and service interfaces.
- Replacement of Raspberry Pi without dismantling the entire robot.
- Securing CSI and PCIe cables, protection against vibration and board-to-board contact.
- Adequate airflow around the Active Cooler and SSD.

Detailed layout and dimensions are determined in [01 — Chassis / Mechanical integration](01_Chassis.md).

## 7. System diagnostics

| Group | Monitored parameters |
|---|---|
| CPU | Temperature, load, frequency, thermal throttling |
| Cooling | Fan status |
| Power | Undervoltage indications |
| Memory | RAM usage |
| Storage | Free space, SSD status |
| Network | Network interface and connection status |
| System | Uptime, system time, peripheral availability |

<<<<<<< HEAD
Key indicators are conveyed to the operator through the Web HMI. Errors and emergency events are stored in the system log. General error handling logic is defined in [16 — Safety and Diagnostics](16_Safety_and_Diagnostics.md).
=======
Key indicators are conveyed to the operator through the Web HMI. Errors and emergency events are stored in the system log. General error handling logic is defined in [16 — Safety and Diagnostics (RU)](../ru/16_Safety_and_Diagnostics.md).
>>>>>>> 3474f91986a4a21faef329e494d88df2648f21f7

## 8. Subsystem interaction

| Subsystem | Interaction |
|---|---|
| [Chassis](01_Chassis.md) | Motion commands and DJI telemetry |
| [Storage](03_Storage.md) | OS, inspection data and logs |
| [Communication Buses](04_Communication_Buses.md) | Hardware interfaces |
| [Inspection Cameras](05_Inspection_Cameras.md) | Capture control and original image acquisition |
<<<<<<< HEAD
| [Course & Zoom Camera](06_Course_and_Zoom_Camera.md) | Forward view and video stream |
| [Pan-Tilt](07_Pan_Tilt.md) | Camera positioning control |
| [Inspection Lighting](08_Inspection_Lighting.md) | Lighting commands via peripheral MCU |
| [LiDAR](09_LiDAR.md) | Spatial data |
| [IMU & Odometry](10_IMU_and_Odometry.md) | Position and orientation estimation |
| [Wireless Communication](11_Wireless_Communication.md) | Autonomous local network |
| [Operator Terminal](12_Operator_Terminal.md) | Web HMI and operator commands |
| [Peripheral Controller](13_Peripheral_Controller.md) | Peripheral control and telemetry acquisition |
| [Power System](14_Power_System.md) | Power and controlled shutdown |
| [Safety & Diagnostics](16_Safety_and_Diagnostics.md) | System telemetry and error handling |
| [Software Architecture](19_Software_Architecture.md) | Software environment and services |
=======
| [Course & Zoom Camera (RU)](../ru/06_Course_and_Zoom_Camera.md) | Forward view and video stream |
| [Pan-Tilt (RU)](../ru/07_Pan_Tilt.md) | Camera positioning control |
| [Inspection Lighting (RU)](../ru/08_Inspection_Lighting.md) | Lighting commands via peripheral MCU |
| [LiDAR (RU)](../ru/09_LiDAR.md) | Spatial data |
| [IMU & Odometry (RU)](../ru/10_IMU_and_Odometry.md) | Position and orientation estimation |
| [Wireless Communication (RU)](../ru/11_Wireless_Communication.md) | Autonomous local network |
| [Operator Terminal (RU)](../ru/12_Operator_Terminal.md) | Web HMI and operator commands |
| [Peripheral Controller (RU)](../ru/13_Peripheral_Controller.md) | Peripheral control and telemetry acquisition |
| [Power System (RU)](../ru/14_Power_System.md) | Power and controlled shutdown |
| [Safety & Diagnostics (RU)](../ru/16_Safety_and_Diagnostics.md) | System telemetry and error handling |
| [Software Architecture (RU)](../ru/19_Software_Architecture.md) | Software environment and services |
>>>>>>> 3474f91986a4a21faef329e494d88df2648f21f7
| [Robot Logic](../../Robot_Logic.md) | Implementation of MANUAL and AUTO modes |

## 9. Components

| Component | Quantity | Purpose |
|---|---:|---|
| Raspberry Pi 5 8 GB | 1 | Main computer |
| Raspberry Pi Active Cooler | 1 | Cooling |
| RTC Backup Battery | 1 | Clock backup supply; model determined separately |
| Mounting standoffs | 1 set | Board integration |
| Raspberry Pi USB 3 Hub | 1 | 4 downstream, separate 5 V / 3 A branch (reserve) |
| USB3–Gigabit Ethernet adapter | 1 | Wired export, model TBD |

Related assembly components: Pimoroni NVMe Base and 1 TB SSD are accounted for in Storage; the isolated CAN HAT in Communication Buses. They are not duplicated in the procurement BOM.

## 10. Sources

- [Raspberry Pi 5 — official page](https://www.raspberrypi.com/products/raspberry-pi-5/)
- [Raspberry Pi Active Cooler](https://www.raspberrypi.com/products/active-cooler/)
- [Raspberry Pi — hardware documentation](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html)
- [Raspberry Pi — config.txt](https://www.raspberrypi.com/documentation/computers/config_txt.html)
<<<<<<< HEAD

=======
>>>>>>> 3474f91986a4a21faef329e494d88df2648f21f7
