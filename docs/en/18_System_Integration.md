# 18 — System Integration

[Русский](../ru/18_System_Integration.md) · English

## 1. Section purpose

YORIK-A system integration defines the sequence of development, procurement, connection and verification of individual subsystems within one robotics platform. Equipment composition is defined in the relevant sections; this specification does not replace them or authorize procurement of all components.

Development begins with a minimal controllable mobile platform and continues through successive functional expansion. Autonomous auxiliary power YPS/YBMS is physically integrated last. Until then, a laboratory power supply is used for auxiliary equipment, while original DJI propulsion retains its own battery.

## 2. Functional groups and identifiers

| Identifier | Functional group | Composition | Development stage |
|---|---|---|---:|
| SubS01 | Propulsion | DJI chassis, Motion Controller, ESCs, motors, propulsion control interface | 1 |
| SubS02 | Autonomous Power | YPS, YBMS, Makita LXT, power control | 7 |
| SubS03 | Navigation | Livox Mid-360L, IMU, odometry, navigation processing | 6 |
| SubS04 | Peripheral Systems | ESP32-S3, lighting, PTZ, additional peripherals | 5 |
| SubS05 | Inspection & Vision | Four inspection cameras, two Pi Zero 2 W, course and zoom camera | 4 |
| SubS06 | Operator Interface | Wi-Fi, local Web HMI, operator terminal | 3 |
| SubS07 | Central Computing + YAS | Raspberry Pi 5, NVMe, cooling, main software and audio system | 2 |

SubS groups organize development. They are not new independent controllers, document numbers or physical power domains. System-wide modules including SSM are integrated gradually, beginning with the minimal platform. YAS remains an independent subsystem but is implemented during SubS07. PTZ belongs to SubS04, while the camera mounted on it belongs to SubS05; until PTZ integration, the camera may be tested on a fixed mount. Odometry sources may physically belong to SubS01, while navigation processing belongs to SubS03.

| Identifier namespace | Purpose |
|---|---|
| SubSxx | Functional development groups, retaining previously agreed P01–P07 numbers |
| PowSxx | Power load groups, retaining original power budget numbers |
| YPS / YBMS / YAS / SSM / RP-CAM-01 | Individual subsystem and technology identifiers |
| File numbers | Documentation section order, independent of implementation stages |
| Historical decision numbers | Identifiers of previously agreed architecture decisions |

For example, former P01 Computing power group becomes PowS01 Computing, while SubS01 denotes Propulsion. Do not transfer functional group numbers into the power budget or renumber historical decisions. Power branch map and identifier correspondence are in [Power Budget](../registers/Power_Budget.csv).

## 3. Development sequence

```mermaid
flowchart TD
    A["1 · SubS01 / Propulsion"] --> B["2 · SubS07 / Central Computing + YAS"]
    B --> C["3 · SubS06 / Operator Interface"]
    C --> M1["Milestone 1 / end-to-end control"]
    M1 --> D["4 · SubS05 / Inspection & Vision"]
    D --> E["5 · SubS04 / Peripheral Systems"]
    E --> F["6 · SubS03 / Navigation"]
    F --> M2["Milestone 2 / functional prototype"]
    M2 --> G["7 · SubS02 / Autonomous Power"]
    G --> M3["Milestone 3 / autonomous platform"]
```

| Stage | Result and specific verification |
|---|---|
| SubS01 | Verify original propulsion, CAN command and telemetry availability; identify behavior when commands cease and communication is lost |
| SubS07 + YAS | Pi 5 controls platform, receives feedback, stores data on NVMe and plays local audio notifications |
| SubS06 | Operator controls platform and sees actual state via local Web HMI; control ownership and connection loss verified |
| SubS05 | Video and full-resolution inspection originals obtained with autofocus, telemetry and write confirmation |
| SubS04 | Lighting control, PTZ and ESP32-S3 integrated; concurrent camera operation and diagnostics verified |
| SubS03 | LiDAR and navigation information sources connected; data quality and consistency with movement confirmed |
| SubS02 | YPS/YBMS, protections, power control, hot swapping and safe shutdown integrated; actual loads verified |

SubS01 may require a minimal test host and CAN interface before completion of SubS07. Group order defines the sequence of obtaining verified results, not a prohibition on using necessary bench equipment from later stages.

Software development, documentation preparation and independent bench tests of later subsystems may proceed in parallel. Each successive physical integration builds upon the last verified configuration. Development of SSM, Data Hub, Command Arbiter, HMI and YAS software modules is not postponed until all hardware is complete.

## 4. End-to-end integration and checkpoints

**31 December 2026 checkpoint:** SubS01 functional MAN commissioning on the secured raised chassis accepted; current code and scoped tests recorded in [Propulsion handover](../Build_Development/03_Propulsion/Developing.md). Remaining physical SubS01/M1 loss/STOP, loaded and E-STOP gates are open. Proceed with SubS07 Central Computing + YAS review, then SubS06, without claiming physical M1 completion. The approved sequence and independent software development allowance are unchanged.

```mermaid
flowchart LR
    HMI["Operator / Web HMI"] --> CMD["Robot Logic / Command Arbiter"]
    CMD --> DEV["Driver / actuator"]
    DEV --> ACT["Actual state / measurement"]
    ACT --> HUB["System Data Hub"]
    HUB --> HMI
    HUB --> SSM["SSM / diagnostics"]
    SSM -->|Restrictions| CMD
    HUB --> LOG["Log / YAS"]
```

Each new actuator is verified along the path from operator request to actual result and feedback. For measurement subsystems, verify the path from physical measurement to all required consumers. Command receipt acknowledgment does not replace execution confirmation.

| Checkpoint | Criterion |
|---|---|
| Milestone 1 | SubS01, SubS07 and SubS06: end-to-end control, telemetry and available safe response to command loss verified |
| Milestone 2 | SubS05, SubS04 and SubS03 added: main inspection and navigation functions confirmed under permissible bench conditions |
| Milestone 3 | SubS02 added: autonomous auxiliary power configuration confirmed; transition to comprehensive testing permitted after protection verification |

A checkpoint does not automatically imply readiness for operation inside a blade. Motion, autonomous mission and robot extraction conditions are additionally verified according to Safety and Diagnostics and Robot Logic.

## 5. Temporary power and load measurement

Until SubS02, use the existing laboratory power supply. It is not part of the final robot BOM. Provide each load with intended voltage, permissible current, branch protection and required common signal reference. Direct connection of 18 V to 5 V or 12 V loads is not permitted. Use suitable temporary converters or separate supplies if necessary.

- Verify polarity, current limiting, startup transients and absence of backfeeding before connecting expensive devices.
- Do not connect positive DJI and AUX power lines together; verify actual grounding, galvanic isolation and connections through interfaces.
- Before safe stopping is confirmed, test propulsion on a protected bench with wheels raised or equivalent motion restraint.
- During mobile bench tests prevent tension, entanglement and damage to external power cables.
- Measure operating, peak and inrush currents, idle consumption and thermal behavior of each new unit. Verify combined load after platform expansion.

Measurements populate Power Budget during development. At SubS02, use actual data to verify selected DC/DC converters, fuses, connectors, conductors, runtime and ability of one battery to supply load during hot swapping of the other. Converter rated power is not consumption. YPS/YBMS requirements remain independent of implementation order.

## 6. Components and procurement

Master BOM describes final robot configuration. Stage BOM defines specific components for the next stage. Procurement follows Stage BOM after verifying critical compatibility parameters of that stage. Full physical readiness of all later subsystems is not a prerequisite for procurement for the current bench.

| Category | Purpose |
|---|---|
| Existing | Components already available, verify actual model and quantity |
| Development | Required for next development and bench work |
| Integration | Required at connection to overall system |
| Deferred | Deferred items including expensive later-stage devices and unselected models |

| BOM field | Content |
|---|---|
| Component ID / SubS / PowS | Unique item, functional and power group membership |
| Part Number / Revision | Exact model, part number, revision |
| Required / Spare / In Stock / To Purchase | Operating quantity, spare, availability and procurement remainder |
| Supplier / Unit Price | Supplier, price with currency and verification date |
| Datasheet | Primary source and applicable version |
| Development Stage | Stage requiring component |
| Verification Status | Confirmed characteristics and open questions |

A shared component is accounted for once in Master BOM even if several subsystems use it. Spare units, bench tools and consumables are accounted for separately from operating configuration. Fallback Plan B/C options are not mandatory procurement without separate decision. Consolidated specification: [BOM.csv](../registers/BOM.csv); open parameters and availability are refined before procurement.


SubS07 includes official [Raspberry Pi USB 3 Hub](https://www.raspberrypi.com/products/usb-3-hub/) (4 downstream USB3, separate 5 V / 3 A branch) and USB3–Gigabit Ethernet adapter (model TBD). Hub handles export, fallback ALFA, external SSD and service. Cameras are connected directly to Pi. Hub powered by peripheral YPS 5 V after checking current budget, protections and absence of backfeeding. Initial bench operation without hub is permissible; availability and procurement refined by stage. See [19 — Software Architecture](19_Software_Architecture.md), J.9.2.

## 7. Centralized resource registers

| Register | Purpose |
|---|---|
| Master BOM | Composition, quantity, availability, procurement, component versions |
| GPIO Map | Physical and logical pins of each controller |
| Interface Map | SPI, CAN, UART, USB, CSI, Ethernet, I²C and other interfaces |
| Power Map | Rails, sources, protections, PowS groups and loads |
| Device Registry | Stable identifiers, network addresses, CAN Node IDs and device membership |
| Resource Map | Hardware channels, timers, peripherals, DMA, system resources and software owners |

Registers serve as single sources of project assignments. Resource changes are coordinated with affected subsystems and reflected in the register before implementation. Absence of an entry does not imply a free resource.

### 7.1. GPIO and hardware resources

For each controller record GPIO, physical pin, function, direction, logic level, hardware peripheral, startup state and required failure state, responsible module, status `RESERVED`, `ASSIGNED`, `FREE` or `UNVERIFIED`. Account for multiplexing, timers, PWM, DMA, IRQ, strapping and board limitations. A free GPIO does not guarantee availability of the required hardware channel.

Maps are maintained for Pi 5, ESP32-S3, YBMS controller and camera nodes. Exact YBMS MCU model and architecture are approved before its hardware development.

### 7.2. Interfaces and device identification

| Device | System interface | Note |
|---|---|---|
| DJI Motion Controller | CAN via Waveshare CAN HAT | Channel, protocol, termination and response to communication loss verified |
| NVMe | PCIe | Pimoroni NVMe Base Duo |
| CAM-01 / CAM-02 | Pi 5 CSI | Two local channels |
| CAM-03 / CAM-04 | USB Gadget Ethernet | Two independent Pi Zero 2 W |
| Course & Zoom Camera | USB UVC | Verify exact device binding and power |
| Livox Mid-360L | Ethernet | Refine network configuration and addresses |
| Raspberry Pi USB 3 Hub | Pi5 USB3 | 4 downstream, 5 V supply; verify shared bandwidth and failure |
| Export Ethernet adapter | USB3 via hub | Gigabit Ethernet, separate service interface; model OPEN |
| ESP32-S3 Peripheral Controller | UART | Refine lines, levels and protocol |
| PTZ Servos | UART via Bus Servo Adapter | Separate interface; verify pinmux |
| Matek A/B | DroneCAN | Internal YBMS interface |
| YBMS MCU | TBD | External interface determined by controller architecture |
| YAS | RP1 audio / PWM, USB Audio reserve | Verify GPIO12/13, overlay and matching |
| E-STOP / Power | GPIO / native Pi button | E-STOP NC on Pi only; native Pi button or HUD for shutdown |

Passive guide rollers are included in mechanical integration of SubS01; quantity and mounts TBD. Verify composite contact, lateral movement and absence of sensor obstruction.
The table records functional connections, not approved pin numbers. Camera, battery slot, light zone and actuator identifiers must not depend on incidental OS detection order. Verify duplicate addresses, CAN identifiers, USB topology, physical connector access and driver interaction.

### 7.3. Power Map

For each load record SubS, PowS, source and rail, voltage range, currents and power by mode, DC/DC, protection and connector, load simultaneity conditions and value origin (specification, calculation, measurement). Do not count a load twice within total parent unit power. Separately verify conversion losses, current at minimum VBAT and transient headroom.

## 8. Workflow of each subsystem

```mermaid
flowchart TD
    SPEC["Specification and architecture"] --> BOM["Stage BOM / compatibility verification"]
    BOM --> BUY["Procure required items"]
    BUY --> DEV["Hardware and software development"]
    DEV --> TEST["Bench testing"]
    TEST --> OK{"Criteria met?"}
    OK -->|No| DEV
    OK -->|Yes| INT["Integrate into current platform"]
    INT --> REG["Acceptance / regression testing"]
    REG --> DONE{"Criteria met?"}
    DONE -->|No| FIX["Isolate and correct"]
    FIX --> INT
    DONE -->|Yes| BASE["Record baseline configuration"]
```

| Mandatory stage material | Content |
|---|---|
| Development Specification | Goal, responsibility boundaries, invariants, completion criteria |
| Stage BOM | Exact components and required procurement |
| Hardware & Software Architecture | Diagrams, pinout, interfaces, software modules and dependencies |
| Implementation Plan | Work sequence and intermediate checkpoints |
| Standalone Test Plan | Independent subsystem verification |
| Integration Checklist | Integration into overall platform |
| Regression Test | Confirmation of retained previous functionality |
| Acceptance Report | Actual results, versions, limitations and residual questions |

Materials may be combined into one or several files. Document count is not a readiness criterion. Equipment and fault simulators are permitted for development before real devices are available; all synthetic data are explicitly labeled and not used as actual measurements to control the physical platform.

## 9. System-wide integration and checklist

Each new subsystem is connected to necessary system-wide mechanisms concurrently with implementation of its own functionality.

| Mechanism | Requirement |
|---|---|
| System Data Hub | Single parameter owner, consistent snapshots, time and validity |
| Command Arbiter | Single ordinary command path, priorities, SSM permissions |
| SSM | State, errors, restrictions and available responses |
| Web HMI / HUD | Indication, necessary controls and rejection reasons |
| YAS | Audio notification events where applicable |
| Event Logger | Record events, measurements and operation results |
| Configuration | Parameter management and verification, version preservation |
| Robot Logic | Interaction with other subsystems |

Local autonomous hardware protections and available emergency responses do not depend on ordinary commands passing through the central arbiter.

**Hardware integration:**

- [ ] Power, logic levels, polarity, protection and pinout verified.
- [ ] Operating, peak and inrush currents measured; thermal behavior verified.
- [ ] Mounts, cable bend radii, retention and service access verified.
- [ ] Interface conflicts, backfeeding and unintended domain connections excluded.

**Software integration:**

- [ ] Driver and interface work, device identification reproducible.
- [ ] Commands follow agreed control path; feedback confirms result.
- [ ] Telemetry available via Data Hub with freshness and validity flags.
- [ ] Subsystem integrated into SSM, log and configuration.
- [ ] Control, state and restrictions displayed in HMI; YAS events added where necessary.

**Faults and acceptance:**

- [ ] Communication loss, restart, erroneous and stale data verified.
- [ ] Available safe state and recovery without spontaneous motion verified.
- [ ] Subsystem-specific criteria and end-to-end tests completed.
- [ ] Absence of regressions in previously accepted functions confirmed.
- [ ] Results, versions, settings and open questions saved.

The checklist is a baseline template, not a record of acceptance already performed. Inapplicable items require justification; additional criteria are defined before testing the specific subsystem.

## 10. Readiness levels and statuses

| Level | Name | Result |
|---|---|---|
| L0 | Specification | Requirements and interfaces agreed |
| L1 | Component Verification | Individual components verified |
| L2 | Subsystem Validation | Independent subsystem operation confirmed |
| L3 | Interface Integration | Communication with central system confirmed |
| L4 | System Integration | Concurrent operation with other units confirmed |
| L5 | Operational Testing | Operating modes, movement, inspection and faults verified |
| L6 | Field Validation | Planned testing under real conditions performed |

Readiness is determined separately for each subsystem. Agreed architecture does not mean completed implementation.

| Status | Meaning |
|---|---|
| CANDIDATE | Option under consideration |
| APPROVED | Decision approved by user |
| DATASHEET_VERIFIED | Specific property confirmed by applicable documentation |
| AVAILABLE | Component physically available |
| BENCH_TESTED | Independent bench test passed |
| INTEGRATED | Component connected to operating architecture |
| VALIDATED | Agreed acceptance criteria met |
| OPEN | Question requires resolution |
| BLOCKED | Further dependent stage impossible without resolving issue |

Statuses can coexist; confirmation of one property by datasheet does not establish compatibility of the entire assembly. VERIFIED in earlier documents denotes availability of specific evidence, not automatically BENCH_TESTED or VALIDATED.

## 11. Testing and acceptance criteria

| Test type | Purpose |
|---|---|
| Component Test | Individual component and its electrical characteristics |
| Subsystem Test | Complete independent subsystem functionality |
| Interface Test | Communication compatibility and correctness, errors and timeouts |
| End-to-End Test | Command-to-actual-result path or measurement path |
| Fault Injection | Response to controlled fault under safe conditions |
| Regression Test | Retention of confirmed functions from earlier stages |
| Performance Test | Latency, load, throughput, consumption, temperature |
| Acceptance Test | Compliance with predefined stage criteria |

Each check has an identifier, conditions and configuration, expected result, actual result, status `PASS`, `FAIL`, `NOT TESTED` or `N/A` and reference to evidence (log, measurement, photograph, test recording). N/A is accompanied by justification. A test without saved results is not considered confirmed. Numerical criteria are defined from relevant specifications, manufacturer data and project requirements before performing the check.

Particular attention is given to CAN loss and Pi freeze, E-STOP, operator session loss, camera and storage errors, peripheral failures, overheating, supply dips, hot swap and recovery. Physical tests of dangerous failures are conducted on a protected bench; independent traction inhibition is not provided; STOP on Pi/CAN failure is not guaranteed. Field acceptance occurs only after closure of corresponding critical questions and preparation of a robot extraction method.

## 12. Baseline configurations and changes

After stage acceptance, preserve hardware version and connection diagram, software/firmware versions, Git commit/tag, OS and dependency configuration, setup parameters, resource maps, test records and known limitations.

A new subsystem must not disrupt previously confirmed functionality. On regression compare current configuration with last accepted one, isolate cause, correct and repeat required tests. Changes to agreed interfaces, components or requirements are recorded explicitly; update related documents and registers.

## 13. Open questions and cross-audit

Integration technical questions C01–C08 retain identifiers for traceability.

| ID | Question | State / action |
|---|---|---|
| C01 | 18 V versus 36 V | Architecturally closed: 18 V Makita AUX, check obsolete entries |
| C02 | EKM014 and lighting topology | Compare with approved CCT zones and drivers |
| C03 | MID-360 / Mid-360L | Model selected: Mid-360L; verify specifications and driver |
| C04 | Course / zoom camera and USB | Configuration selected; verify exact USB mapping and power |
| C05 | CAN HAT, SPI/UART, library | Verify final pinmux, HAT version and software interface |
| C06 | Incomplete power budget | Update for all loads and actual measurements |
| C07 | Historical identifiers | Verify decision index, SubS, PowS and file numbers |
| C08 | YBMS / Hot-Swap | Architecture selected; protection and hot-swap tests TBD, no automatic YPS switch |
| SSM-02 / SAF-01 / SAF-05 | DJI response to failures, Pi NC input, extraction conditions | Blocks unsafe motion tests, not documentation creation |
| SAF-02 / SAF-03 | Verify manual AUX application/removal, restart and orderly Linux shutdown; no hardware Shutdown ACK | YPS and software detailing |
| SAF-04 / SAF-06 | GPIO, signal circuits and button models | Resource map and design |
| SAF-07 | Physical extraction and mechanical safety | Chassis, testing and Robot Logic |
| YAS | Pi 5 audio output, GPIO, filter, speaker | SubS07 bench verification |
| YBMS | MCU, Makita protocol, protection and hot swap | Detailed architecture before hardware implementation, then testing |

Verify end-to-end consistency on every change. Complete Robot Logic is developed separately.

## 14. Section structure and related documents

| File | Purpose | State |
|---|---|---|
| 18_System_Integration.md | Main development, integration and acceptance strategy | This document |
| [BOM.csv](../registers/BOM.csv) | Common BOM (EN) | Populated during development |
| [Resource_Map.csv](../registers/Resource_Map.csv) | GPIO and interfaces (EN) | Refined during integration |
| [Power_Budget.csv](../registers/Power_Budget.csv) | Rails, loads and measurements (EN) | TBD refined by measurements |
| Integration Checklist | In section 9 | No empty duplicate |
| Open Issues | In relevant chapters and audit report | Refined through testing |

HUD belongs to SubS06, does not form a new hardware group and is specified in [20 — Operator HUD](20_Operator_HUD.md) and chapters 20A–20F.

**Related documents:** [02_Main_Computer.md](02_Main_Computer.md), [03_Storage.md](03_Storage.md), [04_Communication_Buses.md](04_Communication_Buses.md), [05_Inspection_Cameras.md](05_Inspection_Cameras.md), [06_Course_and_Zoom_Camera.md](06_Course_and_Zoom_Camera.md), [12_Operator_Terminal.md](12_Operator_Terminal.md), [14_Power_System.md](14_Power_System.md), [15_Battery_Management_System.md](15_Battery_Management_System.md), [16_Safety_and_Diagnostics.md](16_Safety_and_Diagnostics.md), [17_Audio_System.md](17_Audio_System.md).

[Software Architecture](19_Software_Architecture.md), [Operator HUD](20_Operator_HUD.md), [21 — Robot Logic](21_Robot_Logic.md). Primary sources for equipment characteristics are in the relevant sections.
