# 08 — Inspection Lighting

[Русский](../ru/08_Inspection_Lighting.md) · English

## 1. Purpose and architecture

YORIK-A lighting provides reproducible photography of the blade's internal surface and directional viewing through the course zoom camera. Two independent functional groups are used:

| Group | Configuration | Control |
|---|---|---|
| Inspection Lighting | 2 transverse arcs, 8 COB CCT zones | Brightness of each zone, color temperature, adaptive optical feedback |
| Search Lighting | Light modules on Pan-Tilt, MID / FAR optical groups | Two independent brightness groups, fixed CCT |

There is no separate fixed Front Lighting. The course camera uses its own directional illumination. Power is supplied only from the existing 12 V / 5 V rails; no additional voltages are introduced.

## 2. Inspection lighting geometry

Four IMX708 inspection cameras form a transverse row. Two lighting arcs are positioned in front of and behind this row, parallel to the cameras. Each camera has a pair of zones illuminating its sector from both sides to reduce shadows.

```mermaid
flowchart TB
    F["Direction of travel"]
    subgraph FRONT["Front lighting arc"]
        direction LR
        Z1["Z1"] ~~~ Z2["Z2"] ~~~ Z3["Z3"] ~~~ Z4["Z4"]
    end
    subgraph CAM["Transverse camera row"]
        direction LR
        C1["CAM-01"] ~~~ C2["CAM-02"] ~~~ C3["CAM-03"] ~~~ C4["CAM-04"]
    end
    subgraph REAR["Rear lighting arc"]
        direction LR
        Z5["Z5"] ~~~ Z6["Z6"] ~~~ Z7["Z7"] ~~~ Z8["Z8"]
    end
    F ~~~ Z2
    Z1 --- C1 --- Z5
    Z2 --- C2 --- Z6
    Z3 --- C3 --- Z7
    Z4 --- C4 --- Z8
```

The diagram shows zone associations, not mounting dimensions or optical axis directions. Cameras and zones are oriented radially outward according to [05_Inspection_Cameras.md](05_Inspection_Cameras.md).

| Camera | Front zone | Rear zone | Power channels |
|---|---|---|---:|
| CAM-01 | Z1 | Z5 | 4 |
| CAM-02 | Z2 | Z6 | 4 |
| CAM-03 | Z3 | Z7 | 4 |
| CAM-04 | Z4 | Z8 | 4 |

Each zone has independent WW (Warm White) and CW (Cool White) control. Initially 4 segments per zone, 32 segments in total, approximate length 60 mm per segment, 240 mm per zone and 1.92 m overall. Dimensions are refined on the prototype according to geometry and cutting pitch. Segments within one zone are wired in parallel with a common positive supply and the corresponding WW/CW returns. Additional segments do not require extra PWM channels.

## 3. COB CCT — strip selection

Main candidate: **SK-LED Art. 22987**, EAN 4262543213415, or a superior equivalent of the same type. Strip width does not constrain the selection. Priorities: 12 V supply, luminous flux of each channel separately, color rendering, efficiency, uniformity and thermal behavior.

| Parameter | SK-LED 22987 |
|---|---:|
| Type | Non-addressable COB CCT, PWM-dimmable |
| Nominal voltage | 12 V DC |
| Color temperature | 2700–6500 K |
| CRI | >90 (prefer higher CRI when selecting an equivalent) |
| Power per meter | 14 W/m |
| WW / CW flux | 650 / 842 lm/m |
| Total WW + CW flux | 1492 lm/m (approximately 1490 lm/m on the product page) |
| Width / cutting pitch | 10 / 13.16 mm |
| Beam angle | 180° |
| Protection rating | IP33 |
| Supply format | 5 m reel |

[SK-LED 22987 product page](https://sk-led.com/led-streifen/led-streifen-12v/cob-cct-led-streifen-10-mm-608-leds-m-12v-14w-m-1490-lm-m-5m-2700-6500k-cri-90-ip33-tunable-white/22987).

COB reduces spatial nonuniformity of illumination; it does not inherently eliminate temporal PWM flicker. Maximum flux depends on CCT: at extreme color temperatures only one channel operates. Combined flux and power with both channels on are calculation estimates until actual WW/CW currents are measured and operation at 100% + 100% is verified as permissible. Brightness and CCT are calibrated against actual light, not linear Kelvin interpolation or identical Duty Cycle.

## 4. Power controllers

Baseline choice for main lighting: **4 × Electrokit EKM014**, part number 41024394. Each board serves two CCT zones of one camera (4 independent outputs). This is a compact ready-made board with MOSFET switches and UCC27524 gate drivers. A custom power PCB, analog DAC and linear regulators are not required for the baseline implementation.

| EKM014 parameter | Value |
|---|---|
| Channels | 4 |
| Dimensions | 32 × 30 mm |
| Power stage supply VH | 5–50 V DC |
| Driver supply VL | 4.5–12 V DC; VH ≥ VL |
| Logic inputs | 3.3 V compatible, active high |
| Switching | Low-Side |
| VH protection | Common 10 A slow-blow fuse |
| Project power supply | 12 V on VH and VL subject to voltage limits |

[EKM014 documentation](https://docs.electrokit.com/en/modules/EKM014/).

If the strip's common positive terminal is confirmed, its +12 V remains common; WW− and CW− are switched separately. ESP32 and EKM014 share signal ground. Negative strip terminals downstream of the switches must not be shorted together, to the enclosure or directly to GND. Power currents must not flow through GPIO or controller signal wires. Permissible VL including ripple must not exceed 12 V; if this cannot be ensured from the 12 V rail, use the existing 5 V supply for VL. Verify power, absence of backfeeding, input levels and safe startup/reset state. The 10 A fuse is not a guarantee of continuous board or channel current capacity. High gate-driver switching speed does not establish a permissible frequency for the entire loaded board.

```mermaid
flowchart LR
    P["12 V / protected P02 branch"] --> D["4 x EKM014"]
    E["ESP32-S3 / 3.3 V logic"] -->|16 PWM| D
    D -->|4 channels per board| Z["8 CCT zones / WW + CW"]
    Z --> S["32 parallel-connected segments within zones"]
```

| Board | Channels 1–2 | Channels 3–4 |
|---|---|---|
| EKM014-01 | Z1 WW/CW | Z5 WW/CW |
| EKM014-02 | Z2 WW/CW | Z6 WW/CW |
| EKM014-03 | Z3 WW/CW | Z7 WW/CW |
| EKM014-04 | Z4 WW/CW | Z8 WW/CW |

The channel assignment is a design connection map, not the final pinout. Ready-made search modules may have their own drivers; the control method and need for an additional power module are determined when selecting them.

## 5. Hardware PWM and GPIO

ESP32-S3-WROOM-1-N16R8 generates hardware PWM via LEDC and MCPWM. Configuration parameters are determined during single-zone testing.

| Parameter | Design setting |
|---|---|
| PWM frequency | 25 kHz (initial candidate), period 40 µs |
| Operating frequency | Constant after selection and initialization |
| Logical brightness scale | 10 bit, 0–1023 |
| Setpoint updates | 2–5 Hz, preliminary |
| Initial output state | OFF |
| During exposure | Setpoint changes prohibited |

Duty cycles of all WW/CW channels are set independently. Values 0% and 100% are implemented as guaranteed constant OFF/ON levels; effective resolution near 0% and 100% is verified with an oscilloscope and photometric measurements. 25 kHz / 10 bit corresponds to a nominal pulse-width step of approximately 39 ns, which does not guarantee 1024 distinguishable light levels. Timer settings, clock sources, 20 outputs and absence of unintended startup pulses are verified on the target board.

| PWM resource | Main lighting | Search lighting | Total |
|---|---:|---:|---:|
| LEDC | 8 | 0 | 8/8 |
| MCPWM | 8 | 2 preferred / 4 maximum | 10–12/12 |
| Total | 16 | 2–4 | 18–20/20 |

MCPWM: independent duty cycles with a separate comparator allocated to each generator; timer configuration and actual frequencies require verification.

GPIO budget reference: official ESP32-S3-DevKitC-1 v1.1 N16R8, 36 exposed GPIOs. Excluded: GPIO35–37 (Octal PSRAM), GPIO0/3/45/46 (strapping), GPIO19/20 (USB), GPIO43/44 (UART0), GPIO38 (RGB LED). Conservative pool: GPIO1, 2, 4–18, 21, 39–42, 47, 48 (24 pins; external JTAG is not used, USB-JTAG retained).

| Purpose | GPIO |
|---|---:|
| Inspection Lighting | 16 |
| Search Lighting | 2 preferred / 4 reserved |
| UART TX/RX to Pi 5 | 2 |
| YBMS UART TX/RX | 2 |
| Available with two / four Search PWM | 2 / 0 |
| Total | 24 |

YBMS UART is bidirectional via ESP32-S3, GPIO47/48 candidates; Pi CAN1 remains reserved. UART2 on Pi: GPIO4 TX / GPIO5 RX, 3.3 V, common AUX ground. ESP map: [13_Peripheral_Controller.md](13_Peripheral_Controller.md). No additional lighting MCU or external PWM generators are required in the baseline. External temperature sensors are not mandatory; the planned near-zone range sensors and an optional heatsink sensor connect to Pi 5 rather than occupying ESP32 GPIO. Hardware reset of Pi and peripheral power switching are not assigned to ESP32. Independent hardware electrical protections are retained.

## 6. Adaptive Inspection Lighting

The cameras form a closed optical control loop. During movement each camera evaluates illumination of its own sector; Pi 5 adjusts the brightness of its zone pair. After stopping, final adjustment, light locking, autofocus and capture are performed. Inspection mode determines ownership: in MAN, manual control of all eight zones is available and the adaptive controller does not write; in AUTO, Pi 5 owns pair brightness, applies §08 FIXED/ADAPTIVE CCT policy and blocks manual inspection adjustments. Search Lighting remains manually controlled in both subject to exposure lock and protection. MAN→AUTO begins from current applied settings with fresh statistics; AUTO→MAN retains applied settings rather than restoring older manual targets. See [B.05.06](../Build_Development/01_Operator_HUD/MainHUD.md#06--lighting-control-hud-09--approved-77).

```mermaid
flowchart TD
    HMI["Operator Web HMI"] <-->|Mode / brightness / CCT| PI["Pi 5 / Adaptive Lighting Manager"]
    NAV["Navigation: look-ahead sector geometry"] -->|Predicted range / confidence| PI
    NEAR["Camera-row range sensors"] -->|Local range / validity| PI
    C1["2 native CSI IMX708"] -->|Preview statistics / metadata| PI
    C2["2 Pi Zero 2 W / IMX708"] -->|USB Ethernet / statistics| PI
    PI -->|Exposure / AF / capture| C1
    PI -->|Exposure / AF / capture| C2
    PI <-->|UART2 / setpoints and ACK| E["ESP32-S3"]
    E -->|16 PWM| D["4 x EKM014"]
    D --> Z["8 COB CCT zones"]
    Z -->|Optical feedback| C1
    Z -->|Optical feedback| C2
    E -->|4 reserved PWM| S["Search Lighting"]
```

| Component | Responsibility |
|---|---|
| Camera Manager | Auxiliary frames, statistics, actual metadata, autofocus and capture |
| Adaptive Lighting Manager | Zone pair adjustment, current/brightness limiting, prevention of conflicting control loops |
| Inspection Sequencer | Stopping, stabilization, light locking, capture, verification and resumption of movement |
| ESP32-S3 | Hardware PWM, safe setpoint application, acknowledgment and telemetry |

Implementation in Linux userspace: libcamera/Picamera2, Python, NumPy, OpenCV if necessary, pySerial or another verified UART API. Two remote Pi Zero 2 W camera nodes calculate statistics locally; they transmit results and metadata to Pi 5 rather than a continuous stream of full-resolution frames. Initial settings: reduced auxiliary frames of approximately 640 × 360 px, 2–5 measurements per second from each camera. Verify simultaneous streams, metadata support and load on the selected OS and camera configuration.

Controller: compare ROI brightness and fractions of overexposed/underexposed pixels with known exposure parameters; adjust pair brightness smoothly with step limits, hysteresis/deadband and filtering. Initially regulate both zones of a pair together while retaining independently configurable zones for MAN. Separate automatic adjustment of two zones for one camera requires additional measurements/calibration because a single frame cannot uniquely identify the contribution of each source. Account for illumination from adjacent zones. Do not rely solely on average frame brightness with AE active: exposure time and gain compensate for illumination changes. For auxiliary measurements, fix or account for exposure, gain and processing; select exposure separately for the final frame.

The camera does not send commands directly to ESP32: Pi 5 is the sole coordinator. Setpoints and responses must have a change/state identifier to associate measurements with the applied light. Do not adjust light based on a stale frame. The final UART protocol and timeouts are agreed during software development.

### 6.1 Distance-aware Adaptive Lighting & Capture — approved design (24 December 2026)

The front-mounted LiDAR observes upcoming blade cross-sections as YORIK-A moves; the transverse inspection camera row reaches those sections later. Navigation associates the observations with the predicted inspection point and camera extrinsics, providing independent surface range, local shape/orientation, coverage, timestamp and confidence for each camera sector. Existing navigation/pose estimation and a bounded rolling geometry window are used; no duplicate mapping stack is required. This is a look-ahead prediction, not a guarantee of surface visibility, precision or absence of blind zones.

Near-zone distance sensors at the camera row are planned to verify/refine sector ranges at capture position. Exact quantity, sensing technology/model, mounting, interfaces, coverage and accuracy remain to be qualified. Fuse valid local and predicted estimates in the common coordinate/time frame; account for odometry/pose uncertainty, occlusion and changing geometry. Conflicting, missing or stale data are invalid/degraded, not zero distance or free space.

In AUTO, use range/geometry as feed-forward to preselect a bounded brightness and capture plan per sector during approach; use recent camera ROI luminance, per-channel clipping, exposure/gain and focus feedback to refine it. Close surfaces normally need less light; distant sectors may use qualified ambient illumination, longer exposure or another qualified capture plan. Never infer actual illumination from range alone. Final local verification, lighting stability, focus and image quality checks occur at the point. Incomplete/insufficient quality is explicitly reported under chapter 21; optical-only fallback is allowed only within a qualified operating envelope, without bypassing navigation or safety interlocks. Brightness, CCT ownership, MAN/AUTO behavior, motion permissions and the independent detailed camera/Search Lighting retain their existing contracts.

**V05.A.07 approved design, unimplemented.** Developer Console → Vision & Media → Adaptive CCT. FIXED defaults to holding WW/CW. With ADAPTIVE enabled in confirmed AUTO only, Adaptive Lighting Manager selects a qualified CCT/WB pair using fresh sector statistics, channel clipping, exposure and gain accounting for adjacent zones. Camera Manager applies corresponding WB. Without qualified pairs or valid feedback, inhibit CCT changes, report why and reassess admission. Stabilize and lock lighting before final AF through all exposures. Protection overrides. MAN and MID/FAR unchanged. CCT setpoint is not a measurement. Validate on production COB and composite.

Operator selects inspection intent, not individual distance-based camera/light parameters. Specific capture presets, frame count, AF lock for a burst, numerical range/flux thresholds and controller implementation remain separate acceptance items. See [05](05_Inspection_Cameras.md), [09](09_LiDAR.md), [21](21_Robot_Logic.md), [bench report](../Build_Development/05_Vision/CAM01_Bench_Test_Report.md).

## 7. PWM and photography synchronization

IMX708 uses Rolling Shutter. A high PWM frequency reduces phase-dependent exposure nonuniformity; frequency alone does not guarantee absence of banding. For ideal stable periodic light with an exposure time that is an integer multiple of the PWM period, all rows integrate the same light energy. Actual exposure time is discrete, light pulses are imperfect and clock sources may differ.

| PWM 25 kHz | Exposure time | Periods per exposure |
|---|---:|---:|
| 40 µs | 1 ms | 25 |
| 40 µs | 5 ms | 125 |
| 40 µs | 10 ms | 250 |
| 40 µs | 20 ms | 500 |
| 40 µs | 40 ms | 1000 |

At a stationary inspection point, sufficiently long exposure with moderate gain is preferred. Investigate ExposureTime, AnalogueGain, FrameDurationLimits, AeFlickerMode / AeFlickerPeriod and actual metadata. Do not consider AeFlickerPeriod = 40 µs a guaranteed supported setting; if necessary, set manual exposure close to an integer number of periods. Verify support through available controls and capture results on the specific libcamera version. PWM frequency of all inspection channels remains constant; hardware phase synchronization of frame start with PWM is not a baseline requirement. Lighting remains stable throughout the exposure of all rows and cameras. Search lighting must also not change illumination uncontrollably during inspection capture.

```mermaid
flowchart TD
    M["MOVING / optical feedback"] --> A["Approach / adaptive lighting"]
    A --> B["STOP / stationary confirmed"]
    B --> C["Final light adjustment and ACK"]
    C --> L["Lock illumination"]
    L --> F["AF each camera / exposure / white balance"]
    F --> P["Capture four original images"]
    P --> V{"Images and metadata saved?"}
    V -->|Yes| R["Release light lock / resume"]
    R --> M
    V -->|No| X["Bounded retry or fault / robot logic"]
    X -->|Retry| C
```

For every photograph, save camera, point and lighting state identifiers, mode, WW/CW setpoints for all eight zones, requested CCT, PWM frequency, actual exposure/gain parameters, white balance, AF and telemetry. A setpoint acknowledged by ESP32 is not a measured photometric value. Originals are stored on NVMe; panorama stitching is performed on an external server, not on the rover. Details: [03_Storage.md](03_Storage.md), [05_Inspection_Cameras.md](05_Inspection_Cameras.md), [21 — Robot Logic](21_Robot_Logic.md).

## 8. Search Lighting

Search lighting moves with CAM05 on Pan-Tilt. High-intensity LED modules with fixed color temperature and suitable optics are used. Two independent logical groups MID (medium beam) and FAR (narrow beam); ON/OFF and brightness only. Prefer one 3.3 V PWM per group, distributing the control signal to compatible driver inputs. Up to four physical outputs are allowed if required by equipment selection. This is not a direct parallel connection of high-power LEDs.

LED count and placement, CCT, beam patterns, constant-current or other suitable power drivers, voltage, power and cooling are determined during development. Do not power COBs without appropriate current limiting; do not modulate power to a ready-made module without confirmed compatibility. Verify illuminance, video/photo banding, thermal behavior and PTZ mass.

## 9. Power Budget and scaling

Calculation for SK-LED 22987, 14 W/m and 1492 lm/m (conditional summation of WW + CW). Lengths are nominal; the specified cutting pitch applies during fabrication.

| Parameter | Segment | Zone | Two zones / board | Total |
|---|---:|---:|---:|---:|
| Length | 60 mm | 240 mm | 480 mm | 1920 mm |
| Power | 0.84 W | 3.36 W | 6.72 W | 26.88 W |
| Current at 12 V | 0.07 A | 0.28 A | 0.56 A | 2.24 A |
| Combined flux | 89.5 lm | 358.1 lm | 716.2 lm | 2864.6 lm |

| P02 Inspection Lighting parameter | Value |
|---|---:|
| Maximum calculated strip power | 26.88 W |
| At assumed 50% total power | 13.44 W |
| Branch capacity | 12 V / 4 A / 48 W |
| Margin to design limit, excluding losses | 21.12 W |
| Strip energy for 25 min at maximum | 11.2 Wh |

Driver self-consumption, wiring and reserve are included within P02; Search Lighting is accounted for separately, not in P02 or P04 Pan-Tilt. Average consumption in adaptive mode is determined by measurement, not a fixed 50% PWM. The supply branch is protected independently of other subsystems; fuse and DC/DC parameters are coordinated in [14_Power_System.md](14_Power_System.md).

| Scale | Segments per zone | Total length | Strip power | Branch current | EKM014 load current | Combined flux |
|---|---:|---:|---:|---:|---:|---:|
| Baseline | 4 | 1.92 m | 26.88 W | 2.24 A | 0.56 A | 2865 lm |
| +50% | 6 | 2.88 m | 40.32 W | 3.36 A | 0.84 A | 4297 lm |
| ×2 | 8 | 3.84 m | 53.76 W | 4.48 A | 1.12 A | 5729 lm |

Scaling does not change the number of zones, drivers or GPIOs. Feasibility is determined by measured WW/CW current, thermal behavior of switches and strips, fuse/connector/wire ratings and permissible power supply output. +50% is provisionally within P02 for strip power; ×2 exceeds P02. Even with adequate MOSFET current margin, additional illumination is allowed only after verification of all these conditions. Lumens do not guarantee the required surface illuminance in lux.

## 10. Mechanical design, diagnostics and testing

The arcs are designed in Fusion 360 with an aluminum heat-dissipating base, replaceable segments, protected solder joints and wiring. Verify bending radius, adhesion, heat dissipation, absence of direct light into lenses, glare, shadows and mechanical interference. Shields/diffusers are used if necessary. A permanent external temperature sensor is not mandatory: first perform thermal testing at maximum output. If necessary, connect the heatsink sensor to Pi 5 (I²C GPIO2/3). The built-in ESP32 temperature is used for MCU diagnostics; it does not replace measurement of strip or switch temperature.

Web HMI displays mode, zone setpoints, CCT, Search Lighting, communication status and errors. If a camera fails or its statistics become stale, adaptation of the corresponding pair ceases and its state is marked invalid. On UART loss, MCU restart or inability to maintain the requested lighting state, an inspection frame must not be considered valid. Light behavior on control loss (limited holding/shutdown) is coordinated with safe rover stopping; exact timeouts are in Safety and Diagnostics. Hardware branch protection operates independently of software.

| Stage | Verification |
|---|---|
| 1 — Single zone | SK-LED and EKM014, pinout, WW/CW current, both channels on, pulse shape, heating |
| 2 — Light + IMX708 | 5/10/20/25/50 kHz, exposures, minimum and maximum brightness, extreme and mixed CCT, RAW/JPEG; brightness and color bands |
| 3 — Optics | Illuminance in lux at different distances, reflective and matte surfaces; shadows, uniformity, sharpness and color rendering |
| 4 — Closed loop | One camera and its two zones; latency, stability, no AE conflict, correct CCT retention |
| 5 — Full lighting | 8 zones / 16 PWM, then 4 additional PWM, GPIO, startup/reset, thermal behavior, current, EMC and 12/5 V voltage dips |
| 6 — Integration | 4 cameras, Pi Zero, movement, stopping, AF, light locking, metadata recording, errors and repeated captures |
| 7 — Scaling | Verification if lighting is insufficient: additional segments, new P02 budget, wiring and heat dissipation |

Completion criteria: independent manual and stable adaptive control, absence of unacceptable banding and color artifacts within the operating exposure range, sufficient illuminance, safe thermal behavior and continued camera/navigation functionality. Numerical limits for lux, permissible nonuniformity and banding are established from prototype results.

## 11. Components and open decisions

| Component | Quantity / note |
|---|---|
| COB CCT 12 V SK-LED 22987 or better equivalent | 1 reel of 5 m for the baseline 1.92 m, if the selected model is retained |
| Electrokit EKM014 41024394 | 4 for main lighting |
| Lighting arc with aluminum base | 2, custom design |
| COB segments | 32 in baseline prototype |
| Power and signal harnesses, branch protection | Set |
| Search Lighting | Fixed-CCT LED modules, MID/FAR optics and drivers; models and quantities TBD |
| ESP32-S3 DevKit N16R8 | Shared controller, accounted for in section 13, do not duplicate |

Before purchase/fabrication, refine final strip selection, arc dimensions, confirmation of 25 kHz and actual PWM range, target DevKit GPIO, search lighting type, thermal and total power budget, CCT calibration and adaptive control stability. No need to approve analog dimmers or a second ESP32 before bench test results.

Consistency of adjacent sections: the former single-color COB figures of 15 W/m, 28.8 W and 3245 lm are no longer the calculation basis for P02. In section 07, interpret the two directional sources as two sides of the platform; variant B will have four separate modules, requiring mass and torque verification. Synchronize sections 04, 05, 06, 07, 13, 14, 15, 16, 18 and 19 during the relevant discussion/final audit.

## 12. Technical sources

- [SK-LED Art. 22987 — strip parameters](https://sk-led.com/led-streifen/led-streifen-12v/cob-cct-led-streifen-10-mm-608-leds-m-12v-14w-m-1490-lm-m-5m-2700-6500k-cri-90-ip33-tunable-white/22987)
- [Electrokit EKM014 — documentation and connection](https://docs.electrokit.com/en/modules/EKM014/)
- [TI UCC27524 — gate driver](https://www.ti.com/product/UCC27524)
- [Espressif ESP32-S3-DevKitC-1 v1.1](https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32s3/esp32-s3-devkitc-1/user_guide_v1.1.html)
- [ESP-IDF LEDC](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-reference/peripherals/ledc.html)
- [Espressif MCPWM FAQ — 12 independent ESP32-S3 outputs](https://docs.espressif.com/projects/esp-faq/en/latest/software-framework/peripherals/mcpwm.html)
- [Raspberry Pi — Camera software](https://www.raspberrypi.com/documentation/accessories/camera-software.html)
- [Picamera2 — source code and documentation](https://github.com/raspberrypi/picamera2)
- [libcamera — Camera Controls](https://docs.libcamera.org/master/internal-api/namespacelibcamera_1_1controls.html)
