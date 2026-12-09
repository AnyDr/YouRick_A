# 15 — Battery Management System

[Русский](../ru/15_Battery_Management_System.md) · English

## 1. Subsystem purpose

YORIK Battery Management System (YBMS) combines two replaceable Makita LXT 18 V batteries, provides independent hardware protection for each source, hot swapping and individual diagnostics. YBMS is an independent reusable technology platform; it does not replace the batteries' internal BMS or control the original DJI propulsion battery.

Architecture Rev. 1.0 was approved on 08.12.2026. Physical operation, specific protection thresholds and diagnostic interface compatibility have not yet been confirmed by testing. This document is an architecture specification, not assembly instructions.

The YBMS power boundary is the XT30 output connected to the input of [14_Power_System.md](14_Power_System.md). Diagnostic electronics receive external 5 V power from YPS; the power path must start and protect the load regardless of this supply's availability and MCU state.

## 2. Hardware configuration

| Component | Quantity | Purpose |
|---|---:|---|
| Makita LXT 18 V | 2 | Replaceable energy sources |
| Full-pin Makita LXT Dock | 2 | Power and diagnostic contacts |
| PN Labs Protect+ (SKU 9803) | 2 | Independent hardware protection and Power ORing |
| Matek CAN-L4-BM | 2 | Individual voltage and current measurement |
| Fuse and accessible holder | 2 sets | Protection of positive battery lines |
| YBMS MCU | 1 | Diagnostics and telemetry transmission |

| Project-relevant parameter | Value |
|---|---|
| Nominal voltage | 18 V DC |
| Preliminary operating range | 15–21 V DC |
| Power output | XT30 |
| Diagnostic module power | 5 V from YPS |
| Source mode | Power ORing; joint discharge permitted |
| Hot swap | Mandatory with the other suitable source present |
| Onboard charging | Not provided |
| Internal BMS access | Diagnostic reading only |

Forced selection and strictly sequential discharge are not required. Battery modification is not permitted. Capacity and specific battery models are refined before testing. The lower voltage limit is preliminary, not an approved UVLO setting.

## 3. Connection architecture

```mermaid
flowchart TD
    A["Makita LXT / Slot A"] --> FA["Fuse A"] --> MA["Matek A / V, I"] --> PA["Protect+ A"]
    B["Makita LXT / Slot B"] --> FB["Fuse B"] --> MB["Matek B / V, I"] --> PB["Protect+ B"]
    PA --> BUS["Common VBAT / XT30"]
    PB --> BUS
    BUS --> YPS["YPS / Power Distribution"]
    A -. "DATA / ENABLE A" .-> MCU["YBMS MCU"]
    B -. "DATA / ENABLE B" .-> MCU
    MA -. "DroneCAN" .-> MCU
    MB -. "DroneCAN" .-> MCU
    PA -. "Fault A" .-> MCU
    PB -. "Fault B" .-> MCU
    YPS -. "5V_PERIPHERAL" .-> MCU
    YPS -. "5 V" .-> MA
    YPS -. "5 V" .-> MB
    MCU --> PI["Robot Controller / Web HMI"]
```

This is a functional diagram; the common AUX return is not shown. Meter and protection ordering is preliminary, finally determined after checking measurement points, unpowered module behavior and conductor protection. Positive lines are combined only downstream of reverse-current-blocking stages. The negative line is common within AUX, without connecting DJI and AUX power domains.

Each channel must independently withstand the entire actual operating and peak YPS load at permissible battery voltage. ORing does not guarantee even current sharing: the source with higher voltage may supply the entire load. The operator replaces batteries using individual telemetry before total reserve is exhausted.

## 4. Power protection and implementation options

### Plan A — approved configuration

Two PN Labs Protect+ and two Matek CAN-L4-BM. No additional ideal-diode board is required.

| Protect+ parameter | Manufacturer value |
|---|---|
| SKU | 9803 |
| Input voltage | 7–60 V DC |
| Continuous current | 28 A at ambient temperature of 25 °C |
| UVLO / OVLO | Adjustable |
| UVLO hysteresis | 0.5–5.4 V |
| OCP | 2 / 5 / 10 / 20 / 30 A; mode without OCP is not used in operating configuration |
| OCP response | Approximately 50 ms; typical accuracy ±15% |
| OCP recovery | Latched until reset |
| Reverse Current Blocking | Provided; manufacturer permits Power ORing |
| Soft Start | Approximately 0.2 V/ms |
| Built-in fuse | 40 A, does not replace external conductor protection |
| Signals | Isolated Fault (open collector), Sleep |
| Dimensions / mass | 68 × 44 mm / 45 g |
| Power connectors | XT60 |

Source: [PN Labs Protect+](https://pnlabs.ca/shop/protect-plus/) (includes datasheet Rev 2 and STEP). Values are carried over from the agreed specification with manufacturer reference; characteristics within the enclosure and dynamics of specific modules require testing.

| Protection | YBMS requirement |
|---|---|
| Short circuit and conductor overload | External replaceable fuse in B+ of each slot as close to source as possible |
| Deep discharge | Hardware UVLO disconnection, verify hysteresis and recovery |
| Overvoltage | Hardware OVLO of each channel |
| Overload | Hardware OCP, no automatic software reset |
| Reverse current | Block current between batteries |
| Inrush current | Soft Start; verify actual transients on power-on and hot swap |
| MCU failure / loss of 5 V | Preserve autonomous protection and power path operation |

Setpoints are determined from specific battery characteristics, actual load, permissible current of docks, XT30, conductors and all intermediate connections. The 28 A rating of one module is not the permissible current of the whole system, and two modules do not imply permissible 56 A at the common output. Verify fuse breaking capacity and time-current characteristics at potential battery short-circuit current. Delayed OCP does not replace short-circuit protection.

UVLO based on total voltage does not guarantee protection of each cell group. Serviceable compatible batteries and confirmation of internal protection behavior are required; group diagnostics are used for early warning, not as a substitute for hardware protection. Voltage may recover after load removal; verify absence of cycling of the discharged channel. Sleep state at startup and on MCU failure must not prevent VBAT from appearing. Automatic OCP reset is not provided.

### Plan B — fallback architecture

[Auvidea 38174](https://auvidea.eu/pdb/) — integrated dual-source board with telemetry. Use only after confirming availability, specific revision, hardware protection capabilities, reverse blocking, hot swapping and CAN protocol. Not included in main BOM.

### Plan C — development fallback

[Analog Devices LTC4421](https://www.analog.com/en/products/ltc4421.html) / [DC2866A](https://www.analog.com/en/resources/evaluation-hardware-and-software/evaluation-boards-kits/dc2866a.html). Priority PowerPath controller, not an equivalent of parallel load sharing. Switching to this variant requires separate agreement of circuit, currents, voltages and protections. Not included in main BOM.

## 5. Individual voltage and current measurement

| Matek CAN-L4-BM parameter | Manufacturer value |
|---|---|
| Measurement IC | TI INA239, 16 bit |
| MCU | STM32L431xC, 256 KB Flash |
| Voltage range | 0–85 V |
| Current range | 0–204.8 A |
| Measurement path resistance | 200 µΩ, typical |
| Claimed V / I accuracy | ±0.1% / ±2% |
| Power supply | 4.5–5.5 V; approximately 10 mA per module |
| Interface | CAN / DroneCAN |
| Firmware | AP_Periph / MatekL431-BattMon |
| Dimensions / mass | 30 × 22 × 3 mm / 4 g |

Source: [Matek CAN-L4-BM](https://www.mateksys.com/?portfolio=can-l4-bm). Values are carried over from the agreed specification. Measurement range is considerably higher than expected operating currents. At 0.1 A, shunt voltage drop is 20 µV, at 1 A — 200 µV, at 5 A — 1 mV. Low-current accuracy, zero offset and validity of readings with channel disconnected are checked on the bench. Data are not used as the sole protection.

Both modules are powered from 5V_PERIPHERAL. Verify absence of backfeeding through measurement and CAN contacts with YPS off and batteries present.

## 6. Docks and Makita electrical interface

Two full-pin docks provide standard mechanical battery retention and access to B+, B− and diagnostic contacts. Specific part number, permissible current and contact arrangement are determined before procurement. Simple two-contact adapters do not satisfy diagnostic requirements.

The Makita LXT protocol was reverse-engineered by third-party developers from communication between original devices. It is not an officially guaranteed interface for third-party equipment. According to [Makita LXT Protocol](https://github.com/rosvall/makita-lxt-protocol), the diagnostic connector has a pitch of 2.54 mm; contact 1 is nearest the negative power terminal.

| Contact | Purpose according to research documentation |
|---|---|
| B− | Reference potential |
| Pin 2 | DATA, 1-Wire-based interface |
| Pin 6 | ENABLE, active high |
| Others | Do not connect without confirming purpose |

Initial reference: separate 4.7 kΩ pull-ups for DATA and ENABLE to 3.3 V; DATA driven in open-drain mode. ENABLE is raised before communication and held during the transaction. This is not an approved schematic. Before connecting MCU, verify connector orientation, actual levels, input currents, need for level shifting, ESD, protection against accidental contact with B+, line state without MCU power and pull-up disconnection. Voltage of 18–21 V on GPIO is not permissible.

```mermaid
flowchart LR
    A["Makita A / DATA, ENABLE"] <--> IA["Protected Interface A"]
    B["Makita B / DATA, ENABLE"] <--> IB["Protected Interface B"]
    IA <--> MCU["YBMS MCU / independent channels"]
    MCU <--> CAN["CAN Transceiver"]
    CAN <--> MA["Matek A"]
    CAN <--> MB["Matek B"]
```

Physical Makita channels are independent. Verify 1-Wire timings with a logic analyzer: Rosvall reports standard timings working, whereas existing OBI implementations require separate analysis. Do not assume a standard library is automatically compatible.

## 7. Makita read protocol

### 7.1. Commands and exchange structure

Each transaction begins with Reset / Presence. After determining the supported battery type, use the corresponding command set. Below is a Type 0 and basic request reference carried over from the agreed Rosvall reference. Support on actual project batteries has not yet been verified.

| HEX command | Response, bytes | Purpose |
|---|---:|---|
| `33` | 8 | ROM ID |
| `CC AA 00` | Type-dependent | Basic information |
| `CC DC 0B` | 17 | Type 0 identification; last byte `06` |
| `CC DC 0C` | 16 | Model string |
| `CC D7 00 00 0C` | 13 | Battery voltage and five cell groups |
| `CC D7 0E 00 02` | 3 | Temperature |
| `CC D7 19 00 04` | 5 | Raw charge value |
| `CC D4 BA 00 01` | 2 | Deep discharge counter |
| `CC D4 8D 00 07` | 8 | Overload counters |
| `CC D4 50 01 02` | 3 | Raw health indicator |

Sources: [Type 0](https://github.com/rosvall/makita-lxt-protocol/blob/main/type0.md), [Basic information](https://github.com/rosvall/makita-lxt-protocol/blob/main/basic_info_cmd.md). For other generations see [Type 2](https://github.com/rosvall/makita-lxt-protocol/blob/main/type2.md), [Type 3](https://github.com/rosvall/makita-lxt-protocol/blob/main/type3.md), [Type 5](https://github.com/rosvall/makita-lxt-protocol/blob/main/type5.md), [Type 6](https://github.com/rosvall/makita-lxt-protocol/blob/main/type6.md). Existence of Type 6 documentation does not imply compatibility of 36 V batteries with YBMS.

Only confirmed diagnostic read operations are permitted. Writing, unlocking, resetting counters and errors, and service programming are not implemented. The source separately describes entering and leaving test mode: necessity of this mode for specific requests has not yet been established. Do not include mode-changing commands in operating firmware without separate analysis of their effects and agreement; if safe reading is unavailable, the corresponding field remains UNSUPPORTED.

### 7.2. Type 0 data decoding

Byte indexing begins at 0. LE means little endian. Length includes trailing status if provided by the specific response.

| Field | Bytes / format | Interpretation |
|---|---|---|
| ROM ID | 8 bytes | Battery identifier, retain leading zeros |
| Model | 0–15 / ASCII | Null-terminated string bounded by response length |
| Pack Voltage | 0–1 / uint16 LE | mV |
| Cell Groups 1–5 | 2–11 / 5 × uint16 LE | mV; byte 12 is status `06` |
| Temperature | 0–1 / uint16 LE | 0.1 K; byte 2 is status `06` |
| Charge Raw | 0–3 / 32 bit LE | Raw field; byte 4 is status `06` |
| Health Raw | 0–1 / uint16 LE | Raw field; byte 2 is status `06` |
| Overdischarge Count | 0 / uint8 | Counter; byte 1 is status `06` |
| Overload Counters | 0–6 / packed | Three 10-bit fields; byte 7 is status `06` |

Temperature and imbalance formulas:

`T [°C] = Raw / 10 − 273.15`

`Delta_Cell [mV] = Max(Cell_Group) − Min(Cell_Group)`

Example: temperature response `9D 0B 06` corresponds to 2965 → 296.5 K → 23.35 °C.

Overload counter decoding (b is the byte array):

```text
Counter_A = (b[0] >> 6) | (b[1] << 2)
Counter_B = b[3] | ((b[4] & 0x03) << 8)
Counter_C = (b[5] >> 4) | ((b[6] & 0x3F) << 4)
```

The purpose of individual counters has not been conclusively established. Basic response `CC AA 00` contains type and state information; capacity, cycles and other fields are decoded according to battery profile and original materials, without assuming a universal layout. For Charge Raw in Type 0 the source inconsistently specifies a 32-bit field in the table and a 16-bit field in the formula explanation. Until verified, retain raw bytes and do not present the number as SoC percent. Health Raw is likewise not a ready-made SoH percentage.

For all commands verify length, status, ranges, timeouts and integrity according to the specific profile. `06` indicates a successful response where documented, not a universal checksum. Do not assign zero to a physical parameter in response to an unsupported or corrupted reply.

## 8. Diagnostic controller architecture

**Mandatory condition:** before developing controller hardware, final routing, purchasing dependent components and fabricating the enclosure, separately design and agree the detailed YBMS MCU hardware/software architecture. Preliminary laboratory experiments to obtain input data are permitted. ESP32-C3 is a candidate, not an approved model.

| Resource | Purpose |
|---|---|
| 2 × DATA, 2 × ENABLE | Independent protected Makita interfaces |
| CAN Controller / external Transceiver | Receive DroneCAN from Matek |
| GPIO Inputs | Fault signals of individual Protect+ modules |
| Temperature sensor interface | Equipment thermal monitoring |
| External 3.3 V UART | Bidirectional diagnostic communication with robot ESP32-S3 |
| USB / UART | Programming and service |
| Watchdog / NVS / Flash | Recovery, configuration, versions |

ESP32-C3 has a TWAI controller but requires an external CAN transceiver. Number of physical CAN interfaces, GPIOs and need for additional controllers are determined before board selection.

```mermaid
flowchart TD
    A["Makita A"] --> DR["Makita Protocol Driver"]
    B["Makita B"] --> DR
    DR --> DEC["Battery Decoder"]
    M["Matek A / B"] --> CAN["DroneCAN Receiver"]
    DEC --> STATE["Battery State Manager"]
    CAN --> STATE
    F["Protect+ Fault / Temperature"] --> DIAG["Diagnostics Manager"]
    STATE --> DIAG
    STATE --> EST["Energy Estimator"]
    DIAG --> PUB["Telemetry Publisher"]
    EST --> PUB
    PUB --> HMI["Robot Controller / Web HMI"]
```

| Functional module | Responsibility |
|---|---|
| Makita Protocol Driver | Reset / Presence, timings, communication on two channels |
| Battery Decoder | Type determination, validation and response decoding |
| DroneCAN Receiver | Measurement reception, node identification, freshness monitoring |
| Battery State Manager | Single owner of both slot states |
| Energy Estimator | Power, energy integration, SoC estimation with validity flag |
| Diagnostics Manager | Errors, hardware Fault, temperatures and warnings |
| Telemetry Publisher | Publication of a consistent state snapshot |
| Configuration Manager | Settings, identifiers, versions and persistent data |
| System Monitor | Watchdog, memory, task state, restart reasons |

Names denote functional roles, not approved filenames or FreeRTOS task names. Hardware protections do not depend on these modules.

Before hardware implementation approve: MCU model, memory and GPIO map; interface and power schematics; CAN topology and external UART frames; firmware structure, FreeRTOS tasks, data ownership and inter-task exchange; state machines; telemetry structures; polling frequencies, timeouts and error policy; startup, shutdown, battery replacement and recovery; service interface, firmware update and testing. Determine hardware peripheral capabilities and scheduler limitations for the selected MCU.

## 9. CAN / DroneCAN

Two Matek units form an internal DroneCAN measurement network. Each is assigned a unique Node ID and permanent slot association. Speed, topology and termination of the internal network TBD. External YBMS communication with ESP32-S3 is a separate UART; do not connect the internal network to DJI CAN.

| Parameter / tool | Purpose |
|---|---|
| MatekL431-BattMon | Target AP_Periph firmware for CAN-L4-BM |
| DroneCAN GUI Tool | Node configuration, update and diagnostics |
| `uavcan.equipment.power.BatteryInfo` | Battery telemetry message, Data Type ID 1092 |
| `BATT_MAX_AMPS = 204.8` | Range setting according to Matek instructions for suitable firmware version |
| `BATT_SHUNT = 0.0002` | Shunt resistance in Ω according to Matek instructions |

Parameters are not a mandatory YBMS setup script. The manufacturer reports current readings limited to 90 A in AP_Periph V1.7.0 and older; a compatible update is required if full range is needed. For YORIK's low currents, verifying accuracy is more important than extending the range. Before changing parameters, verify their presence and meaning in the specific firmware version.

Use a verified DroneCAN implementation handling multi-frame transfers rather than interpreting each CAN message as an independent BatteryInfo. Actually populated fields, publication period, identifiers, units and restart behavior are checked on the bench. References: [DSDL](https://github.com/dronecan/DSDL), [BatteryInfo](https://github.com/dronecan/DSDL/blob/master/uavcan/equipment/power/1092.BatteryInfo.uavcan), [GUI Tool](https://dronecan.github.io/GUI_Tool/Overview/), [AP_Periph](https://github.com/ArduPilot/ardupilot/tree/master/Tools/AP_Periph).
### External YBMS interface

| Parameter | Setting |
|---|---|
| Physical link | Hardware UART, TX/RX/GND_AUX, 3.3 V logic |
| ESP32-S3 | UART2; GPIO47 RX / GPIO48 TX are candidates |
| Format | 115200 bit/s, 8N1 preliminary, CRC |
| Publication | 2–10 Hz preliminary; timestamp, validity, sequence |
| Return channel | Diagnostic/service requests; no control of autonomous protection |

ESP32 forwards data to Pi over the existing UART. Pi CAN1 is reserved. Loss of diagnostic MCU, UART or ESP32 does not disable autonomous protections; HUD explicitly indicates telemetry loss. Verify levels, interference, backfeeding, invalid/stale data, restart, protocol and actual pinout.

## 10. Telemetry, diagnostics and Web HMI

| Parameter of each slot | Source |
|---|---|
| Presence / Slot ID / ROM ID | Presence detector and Makita; detection method TBD |
| Model / Capacity / Cycle Count | Makita, if supported by profile |
| Terminal Voltage / Current | Matek |
| Pack Voltage / Cell Group 1–5 | Makita |
| Cell Imbalance | Difference between maximum and minimum group voltage |
| Internal Temperature | Makita |
| Overdischarge / Overload Counters | Makita |
| Health Raw / Charge Raw | Makita |
| SoC / SoH | Only after confirming algorithms and validity |
| Power / Consumed Energy | Calculation from measured V and I |
| Protection Fault | Protect+; cause detail depends on available signals |
| Timestamp / Validity / Errors | YBMS MCU |

`P [W] = V [V] × I [A]`; energy in Wh is calculated by integrating power over time in hours. Total source power is the sum of individual powers with fresh measurements; it does not precisely equal power at the YBMS output due to losses. Do not present common bus voltage as the measured value of an individual battery; separate VBAT measurement or retrieval from YPS is determined during design.

Validity indicators are provided for each field, including UNSUPPORTED, STALE and INVALID. When replacing a battery, statistics are associated with its identifier rather than the physical slot. In the absence of a reliable identifier, discharge sessions are not combined automatically. Missing measurements are not interpreted as zero current or zero charge.

| State / flag | Meaning |
|---|---|
| EMPTY | Battery absence confirmed |
| DETECTING | Identifying installed battery |
| AVAILABLE | Channel available according to confirmed criteria |
| DISCHARGING | Current delivery detected |
| LOW_CHARGE | Low charge warning |
| PROTECTION_TRIP | Hardware protection triggered |
| DIAGNOSTIC_FAILURE | Diagnostic communication error |
| UNSUPPORTED | Unknown or unsupported diagnostic profile |

The final state machine is determined during architectural design. Power channel state, diagnostic quality and warnings may coexist; a diagnostic communication error does not indicate battery absence. Zero current from a serviceable source is permissible during ORing.

A dedicated YBMS screen is mandatory in Web HMI with two individual battery cards: model, charge if a reliable estimate exists, voltage, current, temperature, five cell groups, imbalance, counters, protection state and diagnostic availability. The common screen area shows VBAT if reliably measured, total current, power and redundancy warnings. Hot-swap readiness must not be displayed based solely on battery presence or voltage; criteria for suitability of the second channel must be developed and verified under load.

On telemetry loss, the operator receives an explicit warning. Autonomous hardware protection continues to operate. Robot stopping policy on insufficient energy or data loss is defined in [Robot_Logic.md — draft](../../Robot_Logic.md); interface in [12_Operator_Terminal.md](12_Operator_Terminal.md).

## 11. Mechanical integration and service

- Separate custom-designed enclosure, manufactured by 3D printing after layout agreement.
- Two replaceable batteries with secure retention and access to each slot without enclosure disassembly.
- Two external fuses accessible for inspection and replacement after safe de-energization of corresponding equipment; prevent contact with live parts.
- Independent replacement of each Protect+, Matek and diagnostic controller.
- Mark polarity, slot identifiers, power and diagnostic connectors; secure cables and provide strain relief.
- Monitor thermal conditions, sufficient clearances and insulation; assess enclosure material properties under heat and fault conditions.
- Account for vibration, center of gravity, cable bend radii and battery removal accessibility.

Charging takes place outside the robot using a compatible original Makita charger. Enclosure, docks, fuses and connectors have no approved common IP rating. Do not apply a component's protection rating to the entire assembly.

General requirements of the former Mechanical Integration section belong to Chassis: exact Pi 5 / NVMe Base / Active Cooler / CAN HAT stack dimensions, camera and light mounts, Livox tilt, center of gravity, vibration, cable bend radii, sealing, cooling and safe extraction of a stuck robot. The reference of 100 × 70 × 50 mm plus cables is not an exact measurement. These issues are not considered closed by section replacement.

## 12. Development and integration verification plan

| Stage | Task / criterion |
|---|---|
| 01 | YBMS architecture Rev. 1.0 approved |
| 02 | Detailed MCU architecture agreed before hardware implementation |
| 03 | Laboratory Makita interface: levels, timings, no backfeeding |
| 04 | Verify commands and decoding on actual battery models |
| 05 | Integrate two Matek units: ID, DroneCAN, V/I accuracy, low currents |
| 06 | Firmware prototype, communication, state and invalid data tests |
| 07 | Hardware design, rating and switching selection |
| 08 | Configure protection using a current-limited laboratory supply |
| 09 | One power channel: entire operating load, thresholds and heating |
| 10 | Two channels: ORing, different voltages, no reverse current |
| 11 | Hot-swap either slot under load, no AUX restarts |
| 12 | MCU failure and 5 V loss: power section autonomy |
| 13 | Final enclosure and mechanical integration |
| 14 | YPS, Web HMI, warnings and logging |
| 15 | Sustained load, thermal behavior and acceptance |

Hot-swap testing verifies insertion of a charged battery with a partially discharged battery present, removal of the source carrying the entire load, disconnection of one channel by protection, continued operation of the other, absence of cyclic UVLO recovery, VBAT and regulated rail transients. Additional output capacitance is determined from measurements, not beforehand. Fault-mode tests are performed on a controlled bench without deliberately short-circuiting real batteries.

## 13. Open technical questions

| ID | Question | Closure stage |
|---|---|---|
| B02 | Specific Makita models, generations and internal protections | Before integration |
| B03 | MCU and detailed controller architecture | Before hardware implementation |
| B04 | Full-pin Dock: part number, contacts, current, retention | Design |
| B05 | Fuse ratings, breaking capacity and wire cross-sections | Design |
| B06 | UVLO / OVLO / OCP, hysteresis, Sleep, recovery and protection coordination | Design and bench |
| B07 | Protected DATA / ENABLE, levels, power-off and read-only mode | Design |
| B08 | CAN topology, Node ID, external protocol, 5 V and communication connectors | MCU architecture |
| B09 | Matek low-current accuracy, measurement points | Bench |
| B10 | Command support, test mode necessity, formats and SoC/SoH | Bench |
| B11 | Hot swap, peak loads, transients and reserve suitability | Bench |
| B12 | Enclosure, thermal behavior, mechanical layout | Integration |

B01 (selection of Protect+ as Plan A) was closed by the user's decision of 08.12.2026. Remaining questions do not prevent architecture approval but must be closed before their corresponding implementation and acceptance stages.

## 14. Components and technical sources

| Component | Quantity | Note |
|---|---:|---|
| Makita LXT 18 V | 2 | Models TBD |
| Full-pin Makita LXT Dock | 2 | Part number TBD |
| PN Labs Protect+ SKU 9803 | 2 | Plan A |
| Matek CAN-L4-BM | 2 | Plan A |
| Fuse / holder | 2 sets | External, replaceable |
| YBMS MCU | 1 | After controller architecture |
| CAN Transceiver / CAN connections | As designed | After topology selection |
| Protected Makita Interface | 2 channels | DATA / ENABLE |
| Temperature sensors | TBD | As designed |
| XT30 Output | 1 set | YPS boundary |
| XT60 / cables / adapters | As designed | Protect+ connection |
| 5 V and communication connector | TBD | Additional robot interface |
| Enclosure, mounts, insulation | 1 set | After layout |

Plan B and Plan C are not included in Plan A procurement. The 5 V source is already included in YPS; no additional converter exclusively for YBMS is provided. Main computer, Web HMI and original DJI battery are not duplicated in the BOM.

**Related documents:** [04_Communication_Buses.md](04_Communication_Buses.md), [12_Operator_Terminal.md](12_Operator_Terminal.md), [14_Power_System.md](14_Power_System.md), [19_Software_Architecture.md](19_Software_Architecture.md), [Robot_Logic.md — draft](../../Robot_Logic.md).

**Hardware primary sources:**

- [PN Labs Protect+ — SKU 9803, datasheet and STEP](https://pnlabs.ca/shop/protect-plus/)
- [Matek CAN-L4-BM — parameters, firmware, connection diagram](https://www.mateksys.com/?portfolio=can-l4-bm)
- [TI INA239](https://www.ti.com/product/INA239)
- [Auvidea PDB — fallback option](https://auvidea.eu/pdb/)
- [Analog Devices LTC4421](https://www.analog.com/en/products/ltc4421.html) and [DC2866A](https://www.analog.com/en/resources/evaluation-hardware-and-software/evaluation-boards-kits/dc2866a.html)

**Software sources and reference projects:**

| Source | Development application |
|---|---|
| [Open Battery Information](https://github.com/mnh-jansson/open-battery-information) | Study implementations of Makita diagnostic protocol |
| [OBI Makita Wiki](https://github.com/mnh-jansson/open-battery-information/wiki/Makita) | Battery compatibility and generations |
| [ArduinoOBI](https://github.com/mnh-jansson/open-battery-information/tree/main/ArduinoOBI) | Physical communication and decoding reference |
| [Rosvall / Makita LXT Protocol](https://github.com/rosvall/makita-lxt-protocol) | Commands, response structures and electrical interface; GitHub archive |
| [Rosvall / Codeberg](https://codeberg.org/rosvall/makita-lxt-protocol) | New project location |
| [OBI-ESP32](https://github.com/appositeit/obi-esp32) | Candidate for studying ESP32-C3 implementation |
| [PocketOBI](https://github.com/TheRepairforge/PocketOBI) | Candidate for studying a standalone diagnostic device |
| [ArduPilot AP_Periph](https://github.com/ArduPilot/ardupilot/tree/master/Tools/AP_Periph) | Matek firmware, actual telemetry population |
| [DroneCAN DSDL](https://github.com/dronecan/DSDL) | Message format definitions |
| [DroneCAN BatteryInfo](https://github.com/dronecan/DSDL/blob/master/uavcan/equipment/power/1092.BatteryInfo.uavcan) | Standard battery telemetry |
| [DroneCAN GUI Tool](https://dronecan.github.io/GUI_Tool/Overview/) | Service, configuration and CAN node verification |

Repositories are retained as sources for future development, not approved software dependencies. Before use, verify availability of specific files and licenses, pin versions or commit SHA, compare implementations with Rosvall documentation and perform measurements on actual hardware. Specifications and links are carried over from the agreed list; primary sources and source code must be rechecked at the controller architecture stage.
