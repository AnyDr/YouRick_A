# 13 — Peripheral Controller

[Русский](../ru/13_Peripheral_Controller.md) · English

## 1. Purpose and hardware configuration

ESP32-S3 is a separate low-level controller for lighting and its own diagnostics, as well as a gateway for the YBMS diagnostic UART. Raspberry Pi 5 makes adaptive lighting decisions, coordinates photography and sends setpoints. ESP32 executes commands, generates hardware PWM and reports state.

| Parameter | Configuration |
|---|---|
| Board | ESP32-S3-DevKitC-1-N16R8, v1.1 |
| Module | ESP32-S3-WROOM-1-N16R8 |
| Flash / Octal PSRAM | 16 MB / 8 MB |
| DevKit power | 5 V DC |
| Logic levels | 3.3 V |
| P05 power reserve | 5 W (calculated, excluding lighting power load) |
| Board quantity | 2 identical: operating and spare/bench |
| Development environment | ESP-IDF, exact version agreed during software design |

Motor control, Pan-Tilt, cameras, LiDAR, navigation, ToF and optional heatsink sensor remain on Pi 5. Hardware reset of Pi, peripheral power switching and mandatory external temperature sensors are not assigned to ESP32. Electrical protection and Hot-Swap are implemented independently in the power system. Additional lighting MCUs, GPIO-expander and external PWM generators are not required in the baseline configuration.

```mermaid
flowchart LR
    PI["Raspberry Pi 5 / Lighting Manager"] <-->|UART| ESP["ESP32-S3"]
    ESP -->|16 PWM| EKM["4 x EKM014"]
    EKM --> Z["8 COB CCT zones"]
    ESP -->|4 reserved PWM| SEARCH["Search Lighting"]
    BAT["YBMS MCU"] <-->|UART2 / 3.3 V| ESP
    ESP --> DIAG["Internal diagnostics"]
```

## 2. GPIO: availability and restrictions

The reference board exposes 36 GPIOs on headers. Of these, conservatively retain 24 for the project.

| GPIO | Reason for exclusion / reservation |
|---|---|
| 35, 36, 37 | Internal Octal PSRAM interface on N16R8 |
| 0, 3, 45, 46 | Strapping Pins |
| 19, 20 | Native USB / USB-JTAG |
| 43, 44 | UART0, standard programming and debugging |
| 38 | Built-in RGB LED on v1.1 |

Working pool: GPIO1, 2, 4–18, 21, 39–42, 47, 48. GPIO39–42 are used as normal outputs, external JTAG on these pins is not used; built-in USB-JTAG is retained. GPIO47/48 use 3.3 V logic on the selected N16R8 variant; reverify for other module variants.

LEDC, MCPWM and UART are routed through GPIO Matrix. Selected PWM GPIOs support digital output, RX digital input. GPIO numbers are not header pin numbers. Before installation, compare actual J1/J3 labels with the official v1.1 pinout and check breakout continuity.

## 3. Agreed signal map

Each EKM014 board controls two zones of one camera. WW/CW are independent warm and cool white outputs respectively.

| Board / camera | Zone | WW GPIO | CW GPIO | PWM peripheral |
|---|---|---:|---:|---|
| EKM014-01 / CAM-01 | Z1 | 4 | 5 | LEDC |
| EKM014-01 / CAM-01 | Z5 | 6 | 7 | LEDC |
| EKM014-02 / CAM-02 | Z2 | 8 | 9 | LEDC |
| EKM014-02 / CAM-02 | Z6 | 10 | 11 | LEDC |
| EKM014-03 / CAM-03 | Z3 | 12 | 13 | MCPWM |
| EKM014-03 / CAM-03 | Z7 | 14 | 15 | MCPWM |
| EKM014-04 / CAM-04 | Z4 | 1 | 2 | MCPWM |
| EKM014-04 / CAM-04 | Z8 | 16 | 21 | MCPWM |

| Purpose | GPIO | Mode |
|---|---:|---|
| Search CH1 | 39 | MCPWM, MID candidate |
| Search CH2 | 40 | MCPWM, FAR candidate |
| Search CH3 | 41 | MCPWM, reserve |
| Search CH4 | 42 | MCPWM, reserve |
| UART1 TX → Pi | 17 | Output |
| UART1 RX ← Pi | 18 | Input |
| YBMS UART2 RX | 47 | Input, candidate |
| YBMS UART2 TX | 48 | Output, candidate |

Search Lighting consists of two fixed-CCT groups; two physical PWM outputs are preferred, four are the maximum reserve. GPIO39–42 remain available until driver selection. YBMS uses bidirectional UART2, 3.3 V levels, GND_AUX. UART0 for debugging. E-STOP on Pi only.

| GPIO resource | Quantity |
|---|---:|
| Inspection Lighting | 16 |
| Search Lighting | 2–4 |
| UART1 Pi | 2 |
| UART2 YBMS | 2 |
| Available (with two / four Search PWM) | 2 / 0 |
| Total | 24 |

## 4. Hardware PWM

| Peripheral | Allocation | Usage |
|---|---|---:|
| LEDC | Z1, Z5, Z2, Z6 (WW/CW) | 8/8 |
| MCPWM Group 0, Operator 0 | Z3 WW/CW | 2 |
| MCPWM Group 0, Operator 1 | Z7 WW/CW | 2 |
| MCPWM Group 0, Operator 2 | Z4 WW/CW | 2 |
| MCPWM Group 1, Operator 0 | Z8 WW/CW | 2 |
| MCPWM Group 1, Operator 1 | Search CH1/CH2 | 2 |
| MCPWM Group 1, Operator 2 | Search CH3/CH4 (reserve) | 0–2 |
| Total | Independent Duty Cycle | 18–20/20 |

For MCPWM, allocate a separate comparator to each generator; outputs A/B operate independently, without complementary mode. Verify timer settings and frequency allocation on selected ESP-IDF version. Search modules may require their own PWM frequency; compatibility with timer allocation is verified before driver approval.

| Main lighting parameter | Setting |
|---|---|
| Frequency | 25 kHz, initial candidate; period 40 µs |
| Logical scale | 10 bit, 0–1023 |
| Generation | Hardware, no Software PWM |
| Frequency changes | Only during setup / testing, not normal dimming |
| Setpoint updates | 2–5 Hz, preliminary |
| Initial state | OFF |
| During inspection exposure | Setpoints and frequency locked |

Values 0% and 100% must produce constant LOW/HIGH respectively. Verify independence of all channels, frequency, actual resolution and minimum useful pulse under load. Logical 1024 levels do not guarantee that many physically distinguishable light levels. Details: [08_Inspection_Lighting.md](08_Inspection_Lighting.md).

## 5. UART and communication protocol

| Signal | Raspberry Pi 5 UART2 | ESP32-S3 UART1 |
|---|---|---|
| Pi → ESP | GPIO4 TX (Pin 7) | GPIO18 RX |
| ESP → Pi | GPIO5 RX (Pin 29) | GPIO17 TX |
| Ground | GND | GND |

```mermaid
flowchart LR
    P_TX["Pi GPIO4 TX"] --> E_RX["ESP GPIO18 RX"]
    E_TX["ESP GPIO17 TX"] --> P_RX["Pi GPIO5 RX"]
    P_GND["Pi GND"] --- E_GND["ESP GND"]
```

| Parameter | Design setting |
|---|---|
| Logic | 3.3 V, common ground |
| Mode | Full Duplex, 8N1 |
| Speed | 115200 bit/s, initial candidate |
| Hardware Flow Control | None |
| Integrity | CRC |
| Heartbeat | Mandatory |
| Acknowledgment of command application | Mandatory |

At 115200 bit/s and 8N1, theoretical throughput is 11,520 B/s in each direction excluding protocol overhead. Specific packet format, protocol version, message identifiers/counters, timeouts, retries and handling of erroneous and stale commands are agreed before implementation. Configure UART2 on Pi and verify actual pinmux. Do not connect 5 V logic signals to GPIO. Prevent backfeeding through TX/RX when devices are powered separately; provide level matching/isolation if necessary. See [04_Communication_Buses.md](04_Communication_Buses.md).

## 6. Power supply and safe state

ESP32 receives 5 V from protected P05 power branch. Lighting power currents do not pass through DevKit. When connecting USB for debugging, ensure no parallel backfeed from external 5 V: the board's official power supply options are mutually exclusive.

EKM014 inputs are 3.3 V compatible, active high, with internal 120 kΩ pull-downs. Common signal ground is mandatory. Driver VL supply 4.5–12 V, VH not below VL; if the 12 V rail cannot guarantee the VL upper limit, use the existing 5 V rail for VL. Confirmation of search driver electrical levels remains open.

Provide external pull-downs (initial candidate 4.7–10 kΩ, final after verification). Pull-downs hold inputs during Hi-Z but do not suppress actively driven HIGH. Prevent spontaneous lighting activation during power-up, RESET, programming, brownout and watchdog reset. If safe levels cannot be ensured, hardware output inhibition until MCU readiness will be required; agree its resources and implementation separately, GPIO47/48 are reserved as YBMS UART2 candidates; additional pins are determined after Search Lighting selection.

## 7. Controller diagnostics

| Parameter | Purpose |
|---|---|
| Internal Temperature Sensor | Die temperature, not ambient air |
| Watchdog / Brownout | Monitoring freezes and supply dips |
| Reset Reason / Uptime | Restart diagnostics |
| SRAM / PSRAM | Memory use, headroom and errors |
| UART | Error counters, connection freshness, timeouts |
| PWM | Applied setpoints, driver readiness and light locking mode |

Telemetry is sent to Pi 5 and displayed in Web HMI. Requested PWM is not a measurement of actual luminous flux. Diagnostic details and fault response are coordinated in [16_Safety_and_Diagnostics.md](16_Safety_and_Diagnostics.md).

## 8. Mandatory firmware design before implementation

**Project gate: do not start work with the controller, writing or flashing target software until the complete logic of all its subsystems has been designed and agreed.** Optimization and architectural discipline achieved in the HoneyComb project are the minimum quality reference. Do not mechanically transfer HoneyComb code and settings: YORIK-A has its own requirements and hardware configuration.

Before implementation, document for each subsystem:

| Area | What must be defined in advance |
|---|---|
| Functions and boundaries | What is performed, who initiates action, inputs, outputs, dependencies and successful completion criteria |
| Architecture | Modules, single owner of each mutable state and hardware resource, inter-module interfaces |
| FreeRTOS SMP | Tasks, core allocation, priorities, periods, deadlines, permissible blocking and stack/memory budgets |
| Data exchange | Queues, notifications, coordinated setpoint application, overflow, timeouts, contention and stale messages |
| Lifecycle | Initialization, readiness dependencies, normal operation, light locking for capture, stop, reset and recovery |
| Fault and degradation | What happens when a function fails, completes partially, hangs or returns an error; safe outputs, Pi notification, bounded retries and recovery conditions |
| Observability | States, diagnostic counters, telemetry, transition reasons, logging rate limits |
| Verification | Invariants, acceptance criteria, unit/host tests, build, bench tests, fault injection and regression checks |

In particular, define a single source of truth for brightness/CCT, MANUAL and Adaptive Lighting arbitration, atomicity of logical channel group updates, application acknowledgment and light locking until exposure of all cameras is complete. Parameters on UART loss, PWM error and restart must be explicitly agreed, not determined by incidental task startup order. Do not rely on automatic FreeRTOS workload distribution across cores.

The result of this stage must be an agreed execution and fault specification, not immediate code. Transfer this requirement into [19_Software_Architecture.md](19_Software_Architecture.md), [Robot_Logic.md — draft](../../Robot_Logic.md) and verify during final project review. Exact task count, core affinity and recovery policy are not yet approved.

## 9. Components and open checks

| Component | Quantity |
|---|---:|
| ESP32-S3-DevKitC-1-N16R8 v1.1 | 2 |
| Compatible screw-terminal breakout board | 1 |
| Compatible screwless spring-terminal breakout board | 1 |
| Signal harness, pull-downs and mount | Set, refine after testing |

Exact breakout models have not been selected; verify geometry of both 22-pin headers, access to all assigned GPIOs, labeling, absence of conflicts with USB and PSRAM. Power boards are accounted for in the lighting section, battery monitor in the power section.

Before hardware acceptance: verify N16R8/v1.1 markings, startup with Octal PSRAM, all used 18–20 independent PWM outputs on an oscilloscope, absence of parasitic pulses during startup/reset, both UARTs in both directions, light locking and fault tolerance after approval of section 8 specification. Verify search lighting and battery interface compatibility, P05 power, heating and interference at maximum load. Pinout has been agreed based on documentation review; bench testing has not yet been performed.

## 10. Sources and related sections

- [Espressif — ESP32-S3-DevKitC-1 v1.1](https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32s3/esp32-s3-devkitc-1/user_guide_v1.1.html)
- [Espressif — ESP32-S3-WROOM-1 / WROOM-1U datasheet](https://www.espressif.com/sites/default/files/documentation/esp32-s3-wroom-1_wroom-1u_datasheet_en.pdf)
- [ESP-IDF — GPIO](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-reference/peripherals/gpio.html), [LEDC](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-reference/peripherals/ledc.html), [MCPWM](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-reference/peripherals/mcpwm.html), [UART](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-reference/peripherals/uart.html)
- [Electrokit — EKM014](https://docs.electrokit.com/en/modules/EKM014/)
- [04 — Communication Buses](04_Communication_Buses.md), [08 — Inspection Lighting](08_Inspection_Lighting.md), [12 — Operator Terminal](12_Operator_Terminal.md), [14 — Power System](14_Power_System.md).
