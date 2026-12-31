# 16 — Safety and Diagnostics

[Русский](../ru/16_Safety_and_Diagnostics.md) · English

## 1. Subsystem purpose

System Safety Monitor (SSM) is the central Raspberry Pi 5 software module intended to monitor YORIK-A technical health, interpret faults, establish functional restrictions and execute available protective responses. SSM uses data from existing subsystems and does not replace their drivers, controllers or autonomous hardware protections.

Numerical thresholds, physical availability of individual parameters, exact response logic and test results remain open. The baseline has no separate redundant safety controller capable of independently disconnecting all loads and propulsion. Do not consider SSM a certified safety system or a confirmed hardware E-STOP.

## 2. Protection levels and responsibility

| Level | Responsibility |
|---|---|
| Hardware Protection | YPS/YBMS fuses, Protect+, internal battery, DC/DC and ESC protections within confirmed capabilities |
| Local Controllers | Local safe responses, watchdog, diagnostics and monitoring availability of own functions |
| System Safety Monitor | Overall health assessment, restrictions, protective action requests and event recording |
| Operator | Health monitoring, STOP, recovery and safe shutdown requests |

Lower levels must not depend on availability of upper levels to perform their own protection functions. YBMS protects power channels independently of diagnostic MCU. Raspberry Pi 5 failure must not cancel hardware protections. Development and controlled bench tests are not conditional on prior qualification of DJI command/CAN-loss response: these tests establish that evidence. With the CAN and/or all motor paths physically disconnected, software and controller-interface development may proceed within the disconnected boundary; with motors connected, use a protected bench with wheels raised or equivalent restraint. The developer controls the physical test setup. Qualification is required before unrestricted operation, and no protective mechanism or operational authorization is bypassed.

A separate Safety Controller and independent traction inhibit are not part of the baseline project. If tests reveal unacceptable propulsion response on Pi/CAN failure, operation is blocked until the problem is resolved; a second signal input without an independent actuation path does not solve it.

## 3. Common data and command architecture

**Manual commissioning policy (implemented):** distinguish expired operator input, degraded measured feedback and true executor/transport failure. Independent Motion TX deadline stops expired input with protective zero; retain healthy feedback/heartbeat, retire old gesture, require fresh authorized input. Actual transport/write failures stay latched; explicit Reset Fault requires command transport and protective zero transmission, not encoder immobility. Measured overspeed/encoder invalidity alone is diagnostic in manual commissioning. Independent protective restrictions, physical E-STOP/command-loss/loaded qualification, program/maintenance physical readiness and safe power lifecycle remain mandatory. A SocketCAN write is not physical stop evidence. See [Propulsion handover](../Build_Development/03_Propulsion/Developing.md).

Each measurement or state has a single responsible data producer. System Data Hub (SDH, working name) provides access to the same information for all necessary consumers: SSM, Robot Logic, navigation, HMI, logging and YAS. Competing polling of one physical interface by different services or uncoordinated modification of shared state is not permitted.

```mermaid
flowchart TD
    DR["Drivers and local controllers"] --> SDH["System Data Hub / snapshots / events"]
    SDH --> SSM["System Safety Monitor"]
    SDH --> RL["Robot Logic / Navigation"]
    SDH --> HMI["Web HMI"]
    SDH --> LOG["Event Logger"]
    SDH --> YAS["YORIK Audio System"]
    SSM -->|Restrictions / protective requests| ARB["Command Arbiter"]
    RL -->|Operating commands| ARB
    HMI -->|Operator requests| ARB
    ARB --> DEV["Device Controllers"]
    DEV -->|Actual state / result| SDH
    SSM -->|State and events| SDH
```

Snapshots must contain source identifier, measurement time, units, validity flag and consistent state of related fields. The producer publishes data; consumers obtain immutable snapshots or consistent copies. Synchronization, transport, QoS, buffering, ownership and format versions are defined in Software Architecture. SDH is a logical exchange architecture, not necessarily a single database or process.

SSM does not obtain exclusive ownership of telemetry or generate routine mission commands. Robot Logic makes global decisions, Command Arbiter checks permissions and priorities, local controllers execute commands. Protective prohibitions cannot be bypassed by a normal operator command. The emergency path must not wait for processing of the noncritical task queue. Action request, acceptance and confirmed physical result are distinct states.

## 4. Indication and event classification

| Internal level (preliminary model) | Indication | Interpretation |
|---|---|---|
| NORMAL | GREEN | Required functions available |
| NOTICE | GREEN | Informational event without restrictions |
| WARNING | YELLOW | Warning; restriction if necessary |
| DEGRADED | YELLOW | Operation possible with explicitly defined restrictions |
| CRITICAL | RED | Continued routine operation prohibited |
| UNKNOWN / OFFLINE | GREY | No reliable current status of SSM itself |

Grey is not an additional fault severity. During boot, communication loss or stale status, HMI must not retain green indication. Unknown state of a critically required sensor within a functioning SSM is assessed according to functional impact, up to RED.

Each event has its own severity, functional impact, validity and available response. Global status is determined by the most severe active event, accounting for required functions and current mode. Missing diagnostics are not equivalent to a normal value.

Preliminary logical permissions: `MANUAL_ALLOWED`, `AUTO_ALLOWED`, `INSPECTION_ALLOWED`, `PTZ_ALLOWED`, `LIGHTING_ALLOWED`, `DATA_EXPORT_ALLOWED`, `RECOVERY_ALLOWED`. These are functional labels, not approved API names. Restrictions from multiple faults apply jointly. RED prohibits routine mission continuation; safe data preservation and special recovery actions are considered separately, without automatic permission to move.

## 5. Register of monitored subsystems

Tables list target data. Availability in equipment interfaces, need for additional sensors, ranges and accuracy are verified during design. No unconfirmed parameter is considered implemented merely because it appears in the register.

| Subsystem | Target data |
|---|---|
| DJI Motion / propulsion battery | CAN communication, Motion Controller and ESC status, battery voltage, SoC and temperature; RPM, current, temperature and encoders of each motor; correspondence of requested and actual motion |
| YPS | VBAT, total current and power, 5V1_COMPUTE / 5V_PERIPHERAL / 12 V voltages, DC/DC and enclosure temperatures, branch and protection states where measured |
| YBMS | Presence and ID of each battery, individual V/I/P, SoC, five cell groups of each pack, imbalance, temperature, health, Protect+ protection events, reserve readiness, runtime estimate, MCU status |
| Pi 5 | CPU °C, frequency and load, throttling, undervoltage, RAM, Active Cooler RPM, uptime, service heartbeat, watchdog, restarts |
| NVMe | Availability, free space, temperature, SMART/health, media/write errors, filesystem status, write acknowledgment, queue and latency |
| LiDAR / IMU / odometry | Availability, freshness, point cloud rate and quality, errors, IMU from both sources, odometry, localization validity and motion consistency, distances |
| ESP32-S3 | UART, heartbeat, core load, die temperature, SRAM/PSRAM, stack headroom, watchdog/reset reason, queues, PWM and peripheral errors |
| Inspection Cameras | Availability of 4 cameras and 2 Pi Zero 2 W, AF, capture, exposure/gain, transfer, write ACK, time synchronization, metadata, node temperatures, errors and retries |
| Course / Zoom Camera / PTZ | Video availability and age, FPS, AF/zoom, axis positions, servo communication, voltage, load/current, temperature and positioning errors where supported |
| Lighting | Requested brightness, applied WW/CW PWM, CCT, driver state, current and temperature where sensors exist, lighting result from image |
| Wi-Fi / HMI | Link, RSSI, RTT, losses, command and video age, operator heartbeat, control lease, reconnections |
| YAS | Service, audio device, file library, queue, playback, errors, last event |
| E-STOP / Power | State of one Pi NC input; normal shutdown request and stage, HALTED is not power removal |

YBMS and YPS data are used according to [14_Power_System.md](14_Power_System.md) and [15_Battery_Management_System.md](15_Battery_Management_System.md). YAS diagnostics are described in [17_Audio_System.md](17_Audio_System.md).

## 6. Fault interpretation and available responses

| Subsystem / event | Preliminary assessment | Response |
|---|---|---|
| DJI: low charge or approaching thermal limit | YELLOW | Warning, mission or load restriction |
| DJI: motor failure, loss of control, uncontrolled movement | RED | Prohibit routine movement, available STOP command; result must be confirmed |
| YPS: heating or overload of noncritical branch | YELLOW | Reduce available load, cease controlled operations |
| YPS: unsafe power or critical overheating | RED | Stop mission; appropriate protective response or shutdown if possible |
| YBMS: one slot empty, one channel disconnected, low charge of one pack | YELLOW if other pack has sufficient capacity | Notification, limit operation without reserve, request replacement |
| YBMS: loss of Makita diagnostics | YELLOW with sufficient alternative telemetry | Use confirmed Matek data, indicate unavailable fields |
| YBMS: critical capacity or unsafe common bus | RED | Cease routine mission |
| Pi 5: sustained high load, RAM shortage, heating, fan failure | YELLOW, RED for critical impact | Limit secondary processes, monitor temperature |
| Pi 5: critical service unavailable, critical overheating | RED | Stop affected operation; shut down if safe and available |
| NVMe: low space, elevated temperature, frame write error | YELLOW | Warning, suspend capture, restrict recording |
| NVMe: inspection saving impossible | YELLOW if OS operational | Prohibit inspection; manual control only with other permissions |
| NVMe: system media failure | RED | Critical computing system failure; response depends on OS availability |
| LiDAR / localization: degradation or failure | YELLOW if safe manual mode available | Limit or prohibit AUTO, MANUAL only with sufficient view and other permissions |
| IMU: one source unavailable | YELLOW | Assess validity of remaining navigation data |
| ESP32-S3: peripheral controller error | According to impact | Restrict unavailable functions; local safe outputs and watchdog |
| Inspection CAM: AF, capture, transfer or metadata unsuccessful | YELLOW | Bounded retry, prohibit confirmation of incomplete inspection point |
| PTZ: overheating or position error | YELLOW if safe state maintained | Stop movement of affected axis; do not disable holding if dangerous |
| Course camera: video loss | YELLOW or RED depending on mode | Prohibit manual movement without sufficient alternative view |
| Lighting: insufficient brightness or zone failure | YELLOW | Adjust available zones, restrict capture |
| Lighting: critical overheating | RED | Switch off controlled lighting, stop routine operation |
| Wi-Fi: link degradation | YELLOW | Warning, restrict manual movement |
| Control lease / command expired | RED for active manual control | Stop manual movement; no automatic resumption |
| YAS: audio failure | YELLOW | Visual notifications remain primary; do not block other functions solely because of audio |
| E-STOP: activation or NC break | RED | Software STOP and movement inhibition until reset |

Final mode dependencies, AUTO responses to connection loss, return, timeouts, retries and recovery conditions are defined in Robot Logic. An obstacle is not itself a sensor fault. Zero current from a serviceable battery does not necessarily mean failure. Insufficient visibility, invalid localization and absence of a confirmed safe route must not be masked by permission for manual or automatic return.

| Action type | Current architecture capabilities |
|---|---|
| Propulsion | DJI commands via CAN; independent physical disconnection not yet implemented |
| Lighting | PWM via ESP32-S3; command shutdown does not guarantee current cessation on driver failure |
| PTZ | Stop/position commands, torque control only after verifying support and mechanical safety |
| Pi / cameras / NVMe | Stop operations, restart services, preserve data, orderly OS shutdown if available |
| YPS | Indirect load reduction; controlled common power switch provided for, implementation OPEN |
| YBMS | Autonomous hardware protection; Protect+ Sleep under investigation, software channel control not approved |
| YAS | Generate notifications; no independent audio channel on Pi failure |

## 7. Validity, watchdog and thresholds

Applicable checks are defined for parameters: range, threshold, timeout, availability, command/result consistency, rate of change, trend, resources and devices' own errors. For analog measurements, define normal range, warning/critical, exceedance duration, hysteresis, maximum age and response to invalidity. Immediate emergency responses are not delayed by general filtering.

Threshold values are determined from documentation of specific components, operating conditions and testing. Heartbeat verification does not prove correct device operation. Control command freshness and observable actuator response are checked separately.

Provide local controller watchdogs, service heartbeat monitoring, command/lease timeout and prohibition of spontaneous movement after reboot, connection recovery or protection reset. SSM on Pi is not an independent watchdog of Pi itself. Low-level DJI response to loss of CAN and central computer remains a mandatory verification.

## 8. Physical E-STOP button

A red mushroom button with a yellow base, mechanical latching, twist release and positive-opening NC contact connects only to Raspberry Pi 5 GPIO. Opening on activation or cable break must initiate software movement inhibition. Exact BCM, pull-ups, input protection and interference immunity TBD. 3.3 V logic, no power voltage applied to GPIO. A direct NC-to-GPIO connection without circuit verification is not a finished design. Verify behavior during power loss.

```mermaid
flowchart TD
    ES["E-STOP / NC"] --> PI["Pi 5 / SSM / SCH"]
    PI --> STOP["DJI STOP / motion inhibit"]
    PI --> LIGHT["ESP32 / safe light request"]
    PI --> HMI["RED / HMI / logs / YAS"]
```

In an emergency, routine motion commands are prohibited, and inspection and PTZ movement stop. Via the available interface, ESP32 receives a request for a configurable minimum lighting mode if safe; if lighting is faulty or unsafe, hardware electrical protection takes priority. Available cameras, video, telemetry and logging are preserved. YAS plays a distinctive notification if Pi is available.

This is a software emergency stop with a physical button, without independent hardware traction inhibition. STOP is not guaranteed if Pi freezes or CAN fails. Do not claim a safety rating. Additional traction inhibit is not designed in this revision; actual DJI behavior on CAN/Pi loss is verified on a protected bench. Movement inside a blade is not permitted before confirming safe response and extraction conditions.

Releasing E-STOP does not resume motion. Condition verification, explicit recovery confirmation and a new command are required. Exact transitions are defined in Robot Logic.

## 9. POWER and safe shutdown

Normal shutdown only via authorized Shutdown Robot command in HUD or native Raspberry Pi 5 button. External J2 button, backlight, additional power controller, hardware Shutdown ACK, latching power circuit and automatic AUX removal are not provided.

```mermaid
flowchart TD
    HUD["HUD Shutdown"] --> BLOCK["Motion inhibit / stop mission"]
    PB["Native Pi 5 power button"] --> BLOCK
    BLOCK --> STOP["Stop / verify stationary"]
    STOP --> OK{"Stationary confirmed?"}
    OK -->|Yes| SAVE["Save originals / metadata / logs"]
    OK -->|No| FAULT["Fault / notify / hold inhibits"]
    SAVE --> PER["Peripheral safe state / Pi Zero shutdown"]
    PER --> PI["Linux poweroff Pi 5"]
    PI --> HALT["HALTED / AUX remains powered"]
```

Both interfaces must initiate the same sequence via SCH/systemd; without confirmation of stopping or recording, report an error, preserve protective prohibitions and do not claim successful completion. Verify native button and EEPROM behavior, shutdown of Pi Zero/Pi5. Long forced Pi power-off is not a routine operation and may lose data. After HALTED, AUX remains powered; physical power removal is manual only after verifiable completion. Network loss alone does not prove completion. Electrical protection is autonomous, DJI propulsion separate.

**Current Pi-only Power behavior:** authorized admission revokes/fences Motion immediately. The existing SCH sequence waits up to 2 s for Motion STOP evidence; if absent, it records critical POWER_MOTION_UNCONFIRMED and only invokes ordinary OS shutdown/reboot after other existing IDLE/fresh Storage settlement checks. This is not a qualified robot-wide halt/stop, and does not switch DJI traction power. Physical protection and full shutdown acceptance remain open.

## 10. Diagnostics, HMI and logs

Diagnostics of all active subsystems use existing SDH/SSM/HUD and logs. Each field records source, owner, unit, timestamp, age and validity; requested/applied is separated from measured. OK/WARNING/DEGRADED/FAULT/OFFLINE/STALE/N/A are diagnostic indicators, not a new SSM FSM. Use available driver, SDK and Linux data; sensors only where justified. Logs are bounded and rotated, inspection events are saved in metadata. Thresholds and polling rates TBD by subsystem.
The main Web HMI screen provides a compact GREEN/YELLOW/RED/GREY SSM icon. Pressing it opens diagnostics of all subsystems, active causes, affected functions and available actions. E-STOP displays an explicit emergency message. Stale SSM status is shown grey even if the last received value was green.

| Event field | Purpose |
|---|---|
| Event ID / Source / Component ID | Unambiguous identification |
| Timestamp / Data Age | Event time and data freshness |
| Parameter / Value / Unit / Limit | Cause if event relates to measurement |
| Validity / Severity | Validity and severity |
| Functional Impact | Affected permissions |
| Requested / Applied / Confirmed Reaction | Request, execution and confirmed result |
| Event State | Active / resolved / awaiting acknowledgment |

Logs are stored on NVMe when available; write failure is diagnosed without infinite event recursion. Formats, storage and repeat policies are defined in Software Architecture. Audio is auxiliary via YAS; audio failure does not replace visual notifications or block emergency actions.

## 11. Recovery and physical extraction

Recovery must not automatically repeat the previous motion command. Verify cause resolution, data freshness, SSM permissions, subsystem readiness and new operator request. Acknowledging a warning does not resolve a physical fault. Automatic return is permitted only with verified route, position, propulsion and energy conditions; detailed logic has not yet been approved.

Holding/braking mechanism, possibility of safe physical extraction on propulsion or power failure, attachment points and personnel procedures remain open. Requirements are retained during chassis design and integration; specific rescue equipment has not yet been selected.

## 12. Integration verification

| Verification | Criterion |
|---|---|
| SSM / SDH | Single data source, consistent snapshots for multiple consumers, stale/invalid not treated as normal |
| Thresholds and hysteresis | Correct classification, no false transitions, timely emergency responses |
| Concurrent faults | Restrictions accumulate; neither operating command nor recovery bypasses protection |
| E-STOP / NC break | RED, motion inhibition, emergency lighting when permitted, explicit indication; no auto-start after reset |
| Pi / CAN / lease loss | Verified safe propulsion response, including software STOP failure |
| YPS / YBMS | Autonomous hardware protection and correct diagnostics on MCU failure |
| Cameras / NVMe / LiDAR | Prohibit unavailable operations, preserve data and accurately display restrictions |
| HMI / YAS | Correct indication and events; connection loss gives GREY, audio does not delay protection |
| POWER / Shutdown | Orderly recording completion, shutdown confirmation, AUX disconnection, restart, no backfeed |
| Extraction | Verified safe extraction procedure on movement failure |

Fault tests begin on a current-limited bench, then in a safe area. Expensive loads are connected after power checks. Propulsion tests initially prevent uncontrolled movement. Do not proceed to operation inside a blade before critical protections are confirmed.

## 13. Open technical questions

| ID | Question | Stage |
|---|---|---|
| SSM-01 | Available DJI and other device telemetry, units and validity | Drivers / integration |
| SSM-02 | Actual DJI response to Pi freeze and CAN loss; independent inhibition not provided | Before motion tests outside protected bench |
| SSM-03 | Protect+ Sleep and permissibility of software channel control | YBMS design |
| SSM-04 | Physical branch, light and temperature sensors | Design |
| SSM-05 | Thresholds, delays, hysteresis, functional dependencies and recovery | Robot Logic / tests |
| SAF-01 | Electrical implementation of Pi NC input and verification of software STOP | Propulsion integration |
| SAF-02 | Verify Pi boot on manual AUX application | YPS |
| SAF-03 | Orderly Linux shutdown and fault handling, no hardware ACK | Software |
| SAF-04 | GPIO, input protection, resources and pinout | Interface audit |
| SAF-05 | Safe state and ability to disconnect DJI propulsion system | Integration |
| SAF-06 | E-STOP model and mount | BOM / mechanics |
| SAF-07 | Physical extraction, safe test conditions | Chassis / Integration |

## 14. Components and technical sources

| Component | Quantity | Note |
|---|---:|---|
| E-STOP NC, latching | 1 | One Pi signal input; model and circuit TBD |
| Signal input protection and level matching | As designed | After schematic approval |
| Mounts, cables and connectors | As designed | Mechanical integration |

Pi 5, ESP32-S3, protection modules and audio equipment belong to their own sections and are not duplicated in the SSM BOM.

**Related documents:** [02_Main_Computer.md](02_Main_Computer.md), [03_Storage.md](03_Storage.md), [04_Communication_Buses.md](04_Communication_Buses.md), [05_Inspection_Cameras.md](05_Inspection_Cameras.md), [12_Operator_Terminal.md](12_Operator_Terminal.md), [14_Power_System.md](14_Power_System.md), [15_Battery_Management_System.md](15_Battery_Management_System.md), [17_Audio_System.md](17_Audio_System.md), [19_Software_Architecture.md](19_Software_Architecture.md), [21 — Robot Logic](21_Robot_Logic.md).

**Primary sources:**

- [Raspberry Pi — Power button / J2 / Hard shutdown](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html#power-button)
- [Waveshare — 2-CH CAN FD HAT](https://www.waveshare.com/wiki/2-CH_CAN_FD_HAT)
- [PN Labs — Protect+](https://pnlabs.ca/shop/protect-plus/)
- [Matek — CAN-L4-BM](https://www.mateksys.com/?portfolio=can-l4-bm)

