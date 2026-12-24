# 06 — Course and Zoom Camera

> V05.A design. When enabled, CAM05 records MJPEG streamcopy in MKV segments (60 s trial). After FINISH encode MP4 H.264, with H.265 as second candidate. Live Preview is independent. Apply §03 V05.A retention and cleanup. Bitrate and load unmeasured.

[Русский](../ru/06_Course_and_Zoom_Camera.md) · English

## 1. Subsystem purpose

YORIK-A uses one combined course and zoom camera, CAM-05, on a two-axis Pan-Tilt platform. It complements the four fixed inspection cameras described in [05_Inspection_Cameras.md](05_Inspection_Cameras.md). The robot has five cameras in total.

| Function | Purpose |
|---|---|
| Course View | Visual monitoring of the direction of travel |
| Live Video | Video stream for the operator |
| Optical Zoom | Detailed examination of distant areas |
| Pan-Tilt | Changing the viewing direction |
| Manual Inspection | Additional photographs and video recordings on operator command |
| Route Assessment | Visual assessment of obstacles, narrow passages and surfaces ahead of the robot |

The camera remains under operator control in MANUAL and AUTO modes. Automatic navigation and localization do not depend on its images: LiDAR, IMU and odometry are used for these tasks.

## 2. Hardware configuration

The selected module is **IADIY ZCM8M30M33QX10**, 1 unit. Motorized optical zoom allows course viewing and remote examination without an additional camera.

| Project-relevant parameter | Value |
|---|---|
| Sensor | Sony IMX415 |
| Resolution | 3840 × 2160 px |
| Optical magnification | 10× |
| Focal length | 4.9–47 mm according to the datasheet; 4.7–47 mm according to the product page |
| Diagonal field of view | 68–7° |
| Focusing | Autofocus and software adjustment |
| Camera video stream | 4K MJPEG, 30 FPS according to the manufacturer's documentation |
| Interface | USB 2.0 Type-C, UVC |
| Power supply | 5 V DC via USB |
| Operating current | 500 ± 50 mA according to the datasheet |
| Approximate dimensions | 87 × 38 × 38 mm according to the mounting drawing |
| Mass | Approximately 80 g according to the datasheet; 95 g according to the product page |

The manufacturer specifies Linux support and zoom and focus control. The actual set of UVC/V4L2 commands, frame rates, latency and compatibility with YORIK's software environment must be verified on the offered unit before purchase.

## 3. Use of optical zoom

During travel, minimum magnification is primarily used for a wide course view. During examination, the operator can aim the camera at an area of interest, change optical magnification and adjust focus without moving the robot closer to the object.

Calculated diagonal size of the surface area at the extremes of the field of view:

| Distance | 1× / 68° | 10× / 7° |
|---:|---:|---:|
| 5 m | 6.75 m | 0.61 m |
| 10 m | 13.49 m | 1.22 m |
| 20 m | 26.98 m | 2.45 m |
| 50 m | 67.45 m | 6.12 m |
| 100 m | 134.90 m | 12.23 m |

Calculation: `diagonal = 2 × distance × tan(DFOV / 2)`. This is a geometric estimate for a flat surface perpendicular to the optical axis, not a guaranteed defect detection range. Actual capabilities are limited by illumination, blade geometry, optics, focusing, vibration and video stream quality. Digital magnification is not considered additional optical resolution.

The camera is used with the directional search lighting described in [08_Inspection_Lighting.md](08_Inspection_Lighting.md).

## 4. Connection architecture

```mermaid
flowchart TD
    HMI["Operator Web HMI"] <-->|Wi-Fi| PI["Raspberry Pi 5"]
    PI <-->|USB 2.0 / UVC| CAM["CAM-05 / IADIY 10x Zoom"]
    PI <-->|UART0| ADP["Waveshare Bus Servo Adapter A"]
    ADP <-->|Servo Bus| PAN["Pan / STS3032-C036"]
    ADP <-->|Servo Bus| TILT["Tilt / STS3032-C036"]
    PI --> SSD["NVMe Storage"]
```

| Connection | Interface |
|---|---|
| CAM-05 ↔ Pi 5 | USB 2.0 through dedicated physical USB 3.0 port No. 1 |
| Optical control | UVC/V4L2, subject to confirmation of the required commands |
| Pan-Tilt ↔ Pi 5 | UART0, GPIO14/15, via Bus Servo Adapter A |
| Pi 5 ↔ operator | Wi-Fi / local Web HMI |
| Data recording | Main NVMe SSD |

The camera operates at USB 2.0 speed regardless of its connection to a USB 3.0 port. No separate UART line is provided for optical control. The second USB3 port is occupied by the Raspberry Pi USB 3 Hub (export, Wi-Fi Plan B, SSD, service). CAM05 is not connected through the hub.

Interface allocation: [04_Communication_Buses.md](04_Communication_Buses.md). Actuator design: [07_Pan_Tilt.md](07_Pan_Tilt.md).

## 5. Video streaming and local recording

```mermaid
flowchart LR
    CAM["CAM-05"] --> PI["Pi 5 / Video Manager"]
    PI --> LIVE["Live Stream"]
    PI --> REC["Local Recording / Snapshot"]
    LIVE --> HMI["Operator Web HMI"]
    REC --> SSD["NVMe SSD"]
```

| Mode | Purpose |
|---|---|
| 640×360 / 15 FPS | LOW, degraded link |
| 1280×720 / 30 FPS | NORMAL, default live profile |
| 1920×1080 / 30 FPS | HIGH, optional live profile |
| Custom | Qualified settings |
| Maximum verified native quality (4K30 MJPEG candidate) | Local recording, not baseline streaming |

These modes are target streaming profiles, not confirmed camera and browser operating modes. Local recording resolution may differ from streaming resolution. Two independent hardware streams from the camera are not required: the stream generation method is determined during software development.

Requirements: minimum practical latency, quality switching, stream recovery after a connection loss, local recording independent of the wireless connection and no unacceptable impact of video processing on control and navigation. D02.C.05 selects WebRTC/H.264 as the primary candidate, MJPEG over HTTP as diagnostic fallback, native MJPEG streamcopy for maximum-quality recording if concurrently verified. Exact modes, bitrate, codec implementation, latency, container and total load remain subject to testing.

Automatic Mission Video Recording: registered Operation Settings toggle **Record Mission Video** (default OFF), fixed at authorized START in MAN/AUTO; preferably begin before motion. PAUSE, RESUME, Detailed Inspection and tablet link loss do not stop an active recording. Confirmed FINISH finalizes the logical recording (segmented files; exact container/duration TBD); cancelled Finish does not close the Mission. REC only from confirmed recording state. Preserve original compressed source quality independently of reduced live video, report gaps/failures and prioritize mandatory inspection photographs if resources are limited. [Approved media design](../Build_Development/01_Operator_HUD/VideoMedia.md).

Additional photographs and video recordings are stored on NVMe with the camera identifier, timestamps and associated telemetry; export is performed on operator command. Storage organization: [03_Storage.md](03_Storage.md).

## 6. Control via Web HMI

| Command | Action |
|---|---|
| Pan | Horizontal camera movement |
| Tilt | Vertical camera movement |
| Zoom In / Out | Change optical magnification |
| Autofocus | Automatic focusing |
| Manual Focus | Manual focus adjustment |
| Home | Return to the course position and minimum zoom |
| Snapshot | Additional photograph |
| Record | Start and stop local video recording |
| Stream Quality | Change streaming quality |

The operator is shown the actual camera direction, magnification status and video stream availability. If the camera does not provide a reliable zoom or focus value, the interface must not present the requested position as a measured value. Implementation of the controls depends on confirmed UVC and servo capabilities.

Interface design and access rules: [12_Operator_Terminal.md](12_Operator_Terminal.md).

## 7. Interaction with motion modes

| Capability | MANUAL | AUTO |
|---|---|---|
| View video stream | Yes | Yes |
| Control Pan-Tilt, zoom and focus | Operator | Operator |
| Additional photographs and video recording | Yes | Yes |
| Automatic visual navigation | No | No |

During manual control, pointing the camera sideways and using high magnification limit visual monitoring of movement. The Home command allows the course view to be restored quickly. The robot's response to video stream loss and whether further movement is permissible are defined in [16_Safety_and_Diagnostics.md](16_Safety_and_Diagnostics.md) and [21 — Robot Logic](21_Robot_Logic.md).

## 8. Mechanical integration

The camera is installed on a two-axis rotating platform. The Pan axis changes the viewing direction horizontally, the Tilt axis vertically. A custom mount, designed in-house and manufactured by 3D printing, is required.

- Rigid camera mounting, balancing about the Tilt axis and lens protection.
- Forward and side views without unacceptable obstruction of the field of view by the enclosure.
- Elimination of mechanical conflicts with LiDAR, inspection cameras and lighting.
- Rotation limits accounting for permissible USB cable bending and twisting.
- Cable retention and independent camera removal.

Mount dimensions, operating angles and mechanical stops are determined from the actual camera dimensions and Pan-Tilt design. Details: [07_Pan_Tilt.md](07_Pan_Tilt.md), [01_Chassis.md — mechanical integration](01_Chassis.md).

## 9. Power supply

| Parameter | Value |
|---|---:|
| Voltage | 5 V DC |
| Nominal operating current | 0.50 A |
| Upper limit of specified operating current | 0.55 A |
| Nominal power | 2.50 W |
| Power at 0.55 A | 2.75 W |
| Power group | P01 Computing |

Power directly from the Raspberry Pi 5 USB port is permitted subject to confirmation of sufficient total and device-available current, including USB 2.0 limitations and actual zoom and autofocus peaks. If the standard USB supply is insufficient, an appropriately coordinated separate supply is provided without backfeeding Pi 5 through VBUS. The 0.55 A value is not a guaranteed inrush current limit.

Camera power is included in the existing P01 budget; Pan-Tilt servo consumption is accounted for separately. Details: [14_Power_System.md](14_Power_System.md).

## 10. Diagnostics and integration verification

| Parameter | Purpose |
|---|---|
| Camera Online / Stream Status | Camera and stream availability |
| Resolution / FPS | Actual video stream parameters |
| Stream Latency | Image latency estimate |
| Zoom Position / Focus Status | Optical diagnostics, if data is available |
| Recording Status | Local recording status |
| Dropped Frames / USB Errors | Transmission errors and lost frames |

Diagnostics are displayed in Web HMI; independent recovery of the camera and video service without a mandatory Pi 5 restart is provided.

During integration, verify actual UVC commands under Linux, available resolutions and FPS, focusing on nearby and distant surfaces at different zoom levels, image quality with the standard lighting, operator terminal latency, recovery after connection loss, simultaneous local recording and streaming, current consumption, Pi 5 load while the other cameras and navigation are operating, free Pan-Tilt movement and cable integrity.

## 11. Components and technical sources

| Component | Quantity |
|---|---:|
| IADIY ZCM8M30M33QX10 | 1 |
| USB-A → USB-C Data Cable | 1 |
| Camera mount | 1 |
| Protective enclosure | 1 |

Pan-Tilt, its servos and adapter are accounted for in [07_Pan_Tilt.md](07_Pan_Tilt.md), not duplicated in this list.

**Primary sources:**

- [IADIY — ZCM8M30M33QX10](https://www.iadiy.com/8M-Zoom-camera-module-ZCM8M30M33QX10)
- [IADIY — Datasheet v1.0 and mounting drawing](https://www.iadiy.com/image/catalog/IADIY/products/camera-module/ZCM8M30M33QX10/8M-motorized-zoom-lens-usb-camera-module-ZCM8M30M33QX10.pdf)
- [Linux Video4Linux — V4L2 documentation](https://docs.kernel.org/userspace-api/media/v4l/v4l2.html)
