# 07 — Pan-Tilt

[Русский](../ru/07_Pan_Tilt.md) · English

## 1. Subsystem purpose

The YORIK-A two-axis rotating platform positions the combined IADIY ZCM8M30M33QX10 course and zoom camera and the two independently controlled MID/FAR directional lighting groups. The camera and lighting move as a single assembly.

View control is available to the operator in MANUAL and AUTO modes. Rotation speed automatically adapts to camera optical magnification for precise positioning. Pan-Tilt is not a mandatory data source for automatic navigation.

## 2. Hardware configuration

| Component | Model | Quantity |
|---|---|---:|
| PAN Servo | FEETECH STS3032-C036 (ST-3032-C036) | 1 |
| TILT Servo | FEETECH STS3032-C036 (ST-3032-C036) | 1 |
| Servo Adapter | Waveshare Bus Servo Adapter (A), SKU 25514 | 1 |

Identical compact servos with aluminum housing, metal gearing, magnetic encoder and bidirectional serial communication are used. This simplifies mechanical integration, servicing and spare parts.

| STS3032-C036 parameter | Value |
|---|---|
| Dimensions | 32 × 12 × 27.5 mm |
| Mass | 20.6 ± 1 g |
| Operating voltage in YORIK-A | 5 V DC |
| Specified range according to manufacturer table | 4.8–6 V |
| Rated torque at 6 V | 1.5 kgf·cm (0.147 N·m) |
| Stall torque at 6 V | 4.5 kgf·cm (0.441 N·m) |
| No-load current at 6 V | 0.15 A |
| Stall current at 6 V | 1.2 A |
| Encoder | 12 bit, 4096 counts per revolution |
| Encoder resolution | 0.088° |
| Specified gear backlash | ≤ 0.5° |
| Interface | TTL, half-duplex STS serial bus |

The manufacturer notes discrepancies in voltage range between the model table and PDF; 5 V falls within both published ranges. Verify the exact revision before purchase. The torques and currents above refer to tests at 6 V, not the robot's operating rail. Adequacy of torque, current, smoothness and accuracy at 5 V must be confirmed by testing. Stall torque is not a permissible continuous torque, and encoder resolution is not equivalent to positioning accuracy.

The servo operating rail is 5 V AUX. No additional 6 V rail is provided.

## 3. Kinematics and mechanical integration

| Parameter | PAN | TILT |
|---|---|---|
| Purpose | Horizontal rotation | Vertical tilt |
| Operating angles | −90° … +90° | 0° … +90° |
| Full operating range | 180° | 90° |
| Neutral position | 0° | 0° |
| Preliminary Servo ID | 1 | 2 |

The neutral camera position corresponds to the forward chassis axis, regardless of driving direction. Positive angle direction and the mapping to encoder counts are determined during calibration. HOME: PAN 0°, TILT 0°, optical magnification 1×.

```mermaid
flowchart TD
    CH["YORIK-A chassis"] --> PAN["PAN: −90° … +90°"]
    PAN --> TILT["TILT: 0° … +90°"]
    TILT --> CAM["IADIY CAM-05"]
    TILT --> L1["MID group"]
    TILT --> L2["FAR group"]
```

The custom mechanical assembly is designed in Fusion 360. Bearing supports for both axes, balancing of the camera and lighting assembly about the Tilt axis, minimization of radial and axial loads on servo shafts, lens protection, adjustable mounts and independent component replacement are provided.

Calibrated software angle limits inside the mechanical range and mechanical protection prevent travel beyond the safe range. Soft Limits reduce permitted angular rate near the software boundary; verify stopping reserve on the bench. The USB cable and lighting wiring must move freely throughout the range of both axes without obstructing the view or creating substantial resistance to rotation. Check for interference with LiDAR, the inspection arc and the enclosure.

### Load calculation

For initial prototyping, assume a moving Tilt assembly mass of up to 300 g (camera, search lighting modules, mounts and wiring). The target center-of-gravity offset from the axis is no more than 10 mm, if achievable without compromising layout.

`M = m × g × r`

| Condition, mass 300 g | Static torque | With threefold margin |
|---|---:|---:|
| 10 mm offset | 0.0294 N·m / 0.30 kgf·cm | 0.0883 N·m / 0.90 kgf·cm |
| 20 mm offset | 0.0588 N·m / 0.60 kgf·cm | 0.1766 N·m / 1.80 kgf·cm |

The calculation is an estimate of maximum static gravitational load. It excludes friction, inertia, acceleration, cable loads, robot inclination and impacts. At a 20 mm offset, the calculation with margin already exceeds the actuator's rated torque even at 6 V. Balancing is therefore mandatory; final confirmation of the selection is performed at 5 V with actual loads on both axes, including the mass of the Tilt mechanism for the Pan axis.

## 4. Control architecture

```mermaid
flowchart TD
    HMI["Operator Web HMI"] <-->|Wi-Fi| PI["Raspberry Pi 5"]
    PI <-->|"UART0 / 3.3 V"| ADP["Bus Servo Adapter A"]
    ADP <-->|"STS Bus / ID 1"| PAN["STS3032-C036 PAN"]
    ADP <-->|"STS Bus / ID 2"| TILT["STS3032-C036 TILT"]
    PI <-->|"USB UVC"| CAM["CAM-05 / Zoom"]
    PI <-->|UART2| ESP["ESP32-S3"]
    ESP --> LIGHT["MID/FAR brightness"]
```

| Parameter | YORIK-A configuration |
|---|---|
| Servo controller | Raspberry Pi 5 |
| Interface | UART0, GPIO14 TX (Pin 8), GPIO15 RX (Pin 10) |
| Pi logic levels | 3.3 V |
| Bus Servo Adapter mode | Jumper A |
| Communication speed | Up to 1 Mbit/s; confirm actual value and settings |
| Servo mode | Position control |
| Number of STS devices | 2, unique IDs |

Connect the adapter to Pi according to Waveshare labeling (TX–TX, RX–RX, common ground). This rule applies to this board, not to UART in general. Before connection, verify electrical levels on both sides, D/V/G cable pinout and compatibility with a 5 V supply. Apply level shifting if necessary; 5 V on Pi GPIO is not permissible.

Verify the specific FEETECH model's compatibility with Bus Servo Adapter A, the STS library, registers, commands and feedback on the bench. Configure servos individually before connecting them to the shared bus to avoid duplicate IDs. ESP32-S3 handles lighting but does not control the servos.

## 5. Positioning logic and automatic Precision Mode

| Command | Action |
|---|---|
| Pan Left / Right | Horizontal movement |
| Tilt Up / Down | Vertical movement |
| Set Position | Set target angles |
| Stop | Stop movement safely |
| Home | Return both axes and zoom to the course position |
| Read Status | Obtain actual position and telemetry |

Precision Mode activates automatically when the start of an increase in optical zoom is detected. Speed and control sensitivity on both axes decrease progressively as zoom increases and are restored as it decreases. No separate manual switching is required.

Initial calibration curve: `ω_target = ω_normal / Z`, where Z is current optical magnification (1–10), and ω is angular velocity.

| Optical magnification | Calculated relative speed |
|---:|---:|
| 1× | 100% |
| 2× | 50% |
| 5× | 20% |
| 10× | 10% |

Initial tuning curve. The rate-limit fraction at maximum optical zoom is configurable in PTZ Hardware Profile (B.05.07); it is not a minimum nonzero motion command. Calibrate on hardware.

```mermaid
flowchart TD
    Z["Zoom command / actual magnification"] --> V{"Magnification reliably known?"}
    V -->|Yes| K["Calculate Precision factor"]
    V -->|No| SAFE["Conservative speed limit"]
    K --> L["Smooth speed adjustment within axis limits"]
    SAFE --> L
    HMI["Operator commands"] --> L
    L --> P["PAN / TILT"]
```

Speed reduction starts with the zoom-in command, without waiting for zooming to finish. Feedback on the actual optical position is preferred; in its absence, reliable command tracking and calibration are required. If zoom position is unknown, maximum speed must not be restored unconditionally. Transition smoothness, minimum stable servo speed, maximum speed and acceleration are determined by testing. The approximate inverse proportional relationship is not a final calibration characteristic.

After power-on, Pi 5 first reads the actual positions and checks servo readiness. Unconditional movement to HOME at startup is not performed. Approved [HUD PTZ design](../Build_Development/01_Operator_HUD/MainHUD.md#05--course-ptz-control--approved-77) uses independent rate commands mapped by Pi 5 to position targets, zero on release, and configurable, interruptible HOME return with verified actual position and zoom. Do not treat command acceptance as physical movement or stop. On recovery, require fresh feedback and explicit input.

## 6. Power supply

Pan-Tilt is powered by the existing auxiliary 5 V rail through a separate protected P04 branch. No new rail or additional DC/DC converter is required. Servo power does not pass through Raspberry Pi GPIO, USB or power circuits.

```mermaid
flowchart TD
    PDB["Power Distribution Board / 5 V"] --> F["P04 / protected 3 A branch"]
    F --> A["Waveshare Bus Servo Adapter A"]
    PI["Raspberry Pi 5"] <-->|"UART0 / GND_AUX"| A
    A <-->|"STS Data + 5 V + GND"| S1["PAN Servo"]
    A <-->|"STS Data + 5 V + GND"| S2["TILT Servo"]
```

| Parameter | Configuration |
|---|---:|
| Nominal P04 branch voltage | 5 V |
| Preliminary design current capacity | 3 A |
| Preliminary design power capacity | 15 W |
| Previous P04 capacity | 72 W, no longer applicable |
| Reduction in design reserve | 57 W |
| Maximum adapter board current according to FAQ | 5 A |

The adapter does not regulate output voltage and passes input power to the servos. The manufacturer permits powering the board from 5 V. Combined specified stall current of the two selected servos is 2.4 A **at 6 V**; current at 5 V has not yet been measured. The 3 A capacity is a preliminary calculation, not a confirmed load limit or fuse rating. A power bypass around the adapter is not provided in the current configuration; suitability of the circuit is verified during simultaneous movement, holding and controlled overloads.

Ensure permissible voltage at the adapter and both servo terminals under load: account for wiring voltage drop, ripple, inrush currents, braking transients, possible backfeeding and the effect of servos on the computing node. If voltage drops below the permissible range, the selected circuit is not accepted. The common 5 V rail must have appropriate reserve; P04 failure must not shut down Pi 5 or LiDAR. Branch protection and its selectivity are defined in the power section.

Average operating power is recalculated after measurements; the old estimate for ST3215 (12 V) is not treated as a characteristic of the new STS3032-C036 actuators (5 V). Details: [14_Power_System.md](14_Power_System.md).

## 7. Telemetry and diagnostics

| Parameter | Purpose |
|---|---|
| Actual / Target Position | Actual and requested angle |
| Position Error | Positioning error |
| Moving Status / Speed | Motion status and speed |
| Motor Load | Mechanical load estimate |
| Temperature | Thermal monitoring |
| Supply Voltage | Power diagnostics |
| Motor Current | If confirmed for the specific model and protocol |
| Communication / Servo Status | Servo availability and errors |
| Zoom / Precision Factor | Current magnification and speed limit |

The STS3032-C036 manufacturer explicitly specifies feedback for position, speed, voltage, temperature and load. Separate current telemetry and additional flags are not considered confirmed. YORIK software calculates positioning error and availability. Both axis states are displayed in Web HMI; errors are logged.

## 8. Safety and integration verification

| Event | Response |
|---|---|
| Command outside the operating range | Limit command |
| Mechanical blockage / absence of expected motion | Stop attempting movement and record the fault |
| Overload or overheating | Protective response and operator warning |
| Servo communication loss | Block new commands and notify; verify physical behavior |
| Operator connection loss | Stop manual camera movement |
| Pi 5 restart | Read positions again before enabling commands |

Do not assume automatic servo stopping on UART disconnection. The safe stopping method, position holding and conditions for disabling torque are determined after testing: disabling torque on an unbalanced axis may cause the camera to fall.

During integration, test both axes with full moving mass at 5 V, holding on an inclined platform, movement smoothness at 10×, backlash and HOME repeatability, absence of mechanical conflicts, wiring integrity, reliability of telemetry, recovery after communication loss and electrical transients. If torque is insufficient or instability occurs, first reconsider balancing and actuator selection; adding a 6 V rail is not provided for.

## 9. Components and technical sources

| Component | Quantity |
|---|---:|
| FEETECH STS3032-C036 | 2 |
| Waveshare Bus Servo Adapter (A), SKU 25514 | 1 |
| STS Bus and UART cables | Set |
| Protected P04 connection to 5 V rail | 1 set |
| Bearing supports and mounts | Set, after CAD |
| Two-axis platform | 1, custom design |

The camera and light sources are accounted for in their respective sections, not duplicated in P04 or the Pan-Tilt BOM.

**Related documents:** [04_Communication_Buses.md](04_Communication_Buses.md), [06_Course_and_Zoom_Camera.md](06_Course_and_Zoom_Camera.md), [08_Inspection_Lighting.md](08_Inspection_Lighting.md), [12_Operator_Terminal.md](12_Operator_Terminal.md), [14_Power_System.md](14_Power_System.md), [01_Chassis.md — mechanical integration](01_Chassis.md), [16_Safety_and_Diagnostics.md](16_Safety_and_Diagnostics.md), [19_Software_Architecture.md](19_Software_Architecture.md), [21 — Robot Logic](21_Robot_Logic.md).


**Primary sources:**

- [FEETECH ST-3032-C036 — specification and integration materials](https://ftservo.github.io/ftservo-wiki/products/models/st-3032-c036/main/)
- [FEETECH STS — series register table](https://ftservo.github.io/ftservo-wiki/reference/parameter/memory-sts/)
- [Waveshare Bus Servo Adapter A — documentation](https://docs.waveshare.com/Bus_Servo_Adapter_A)
- [Waveshare — UART connection](https://docs.waveshare.com/Bus_Servo_Adapter_A/Product-Wiring-Example)
- [Waveshare — FAQ, voltage and permissible current](https://docs.waveshare.com/Bus_Servo_Adapter_A/FAQ)
- [Raspberry Pi — Device Tree Overlays](https://github.com/raspberrypi/firmware/blob/master/boot/overlays/README)
