# 17 — Audio System

[Русский](../ru/17_Audio_System.md) · English

## 1. Subsystem purpose

YORIK Audio System (YAS) is an independent reusable local audio notification subsystem. It plays sound signals and prepared voice messages in response to robot events. YAS runs on Raspberry Pi 5, does not depend on internet and does not participate in motion or safety decisions.

Web HMI visual notifications remain the primary information channel. Audio is auxiliary; Pi or YAS failure must not block protective responses. Microphone, speech recognition, voice control and cloud speech synthesis are not provided.

## 2. Hardware configuration

| Component | Quantity | Purpose |
|---|---:|---|
| Raspberry Pi 5 | 1 | Central computer, audio signal source |
| PAM8302A Class D Mono | 1 | Existing amplifier module with gain adjustment |
| Speaker from AI-Thinker VC-02 | 1 | Existing compact speaker |
| Analog filter / matching | 1 set | Digital output filtering, attenuation and coupling |

| Project-relevant parameter | Value |
|---|---|
| Amplifier supply | 5V_PERIPHERAL, 5 V DC |
| GPIO logic levels | 3.3 V |
| Amplifier output | Mono BTL, both wires to speaker |
| Supported load of selected module | 4–8 Ω according to board marking |
| Amplifier power | Up to 2.5 W at 5 V, 4 Ω and 10% THD according to IC specification |
| Speaker | Preliminary 8 Ω / 2 W; actual unit marking OPEN |

Before connection verify speaker resistance/marking, input coupling capacitors, SD pin, gain and permissible signal levels. Do not connect a low-impedance speaker directly to GPIO or connect either bridge amplifier output to GND.

## 3. Audio output architecture

| Option | Implementation |
|---|---|
| Plan A | RP1 / Pi 5 digital audio output → analog filter and matching → PAM8302A → speaker |
| Plan B | USB Audio DAC → PAM8302A → speaker; if Plan A incompatible |

Plan A preserves USB ports and does not require separate MCU. Standard I²S on GPIO18/19/21 overlaps SPI1 in selected CAN HAT Mode A configuration and is not included in baseline. No CAN reallocation for audio is required.

```mermaid
flowchart LR
    PI["Pi 5 / ALSA / YAS"] --> GPIO["RP1 / GPIO12 or GPIO13"]
    GPIO --> FIL["LPF / attenuation / AC coupling"]
    FIL --> AMP["PAM8302A"]
    AMP -->|BTL| SPK["VC-02 speaker"]
    PWR["YPS / 5V_PERIPHERAL"] --> AMP
    PI -.->|Plan B| DAC["USB Audio DAC"]
    DAC -.-> AMP
```

GPIO12 (physical pin 32) and GPIO13 (pin 33) are audio output candidates. Official Raspberry Pi 5 Device Tree Overlay supports this pair. Both pins are reserved during pinmux audit; for mono use one channel with software mixing to mono/duplication to both channels. Do not connect GPIOs together. Specific channel and absence of conflict with actual CAN HAT revision, UART, E-STOP and other interfaces are verified before final assignment.

| Existing module contact | Preliminary connection |
|---|---|
| A+ | Matched analog signal after filter |
| A− | Signal reference potential for single-ended input, according to actual board schematic |
| SD | Hardware shutdown active LOW; boot/off state and control need OPEN |
| VIN | 5V_PERIPHERAL |
| GND | Common GND_AUX |
| Speaker + / − | Only two speaker terminals |

Filter and input attenuation are mandatory for Plan A. Do not apply unprocessed 3.3 V digital output as a finished analog audio signal. Values are determined from actual waveform, switching frequency, input impedance, gain and measurements. Do not unnecessarily duplicate existing input AC coupling. Verify absence of backfeeding when Pi and amplifier are switched off separately, noise and clicks at boot/shutdown, local power decoupling and Class D impact on cameras, CAN and other sensitive circuits.

## 4. Software audio output and OS verification

The official Raspberry Pi repository documents overlay `audremap-pi5`. To verify Plan A on a compatible OS/kernel version, use the following configuration:

```ini
dtoverlay=audremap-pi5,pins_12_13
```

This is an initial experimental setting, not a finished YORIK-A configuration. In Raspberry Pi OS the corresponding file is usually `/boot/firmware/config.txt`; verify location and overlay availability on the final selected OS. The `swap_lr` parameter swaps channels. Alternative GPIO18/19, 40/41 and 40/45 pairs are not supported for `audremap-pi5` according to overlay documentation.

Example Linux diagnostic commands if ALSA utilities are available:

```bash
aplay -l
aplay -L
```

After identifying the actual device and safely matching input, verify playback of a known test WAV via `aplay -D <device> <file.wav>` (replace placeholders with actual names). Start at low volume and minimum gain. Do not hardcode ALSA card number before verification; provide stable device identification. Overlay support, output quality and concurrent CAN operation have not yet been tested.

## 5. YAS software architecture

```mermaid
flowchart TD
    SSM["SSM"] --> SDH["System Data Hub / Events"]
    RL["Robot Logic"] --> SDH
    SUB["Subsystems / actual results"] --> SDH
    SDH --> RX["Event Receiver"]
    RX --> PM["Audio Manager / Priority / Queue / Filtering"]
    LIB["Audio Event Library / NVMe"] --> PM
    CFG["Configuration / Web HMI"] --> PM
    PM --> PLAY["Playback Engine / ALSA"]
    PLAY --> OUT["Audio Hardware"]
    PLAY --> DIAG["YAS Diagnostics"]
    DIAG --> SDH
```

| Module | Responsibility |
|---|---|
| Event Receiver | Receive events via common exchange mechanism |
| Audio Manager | Single owner of audio device and playback state |
| Priority Manager | Queue, interruption, filtering and expiry |
| Audio Event Library | Map Event ID to tones and voice files |
| Playback Engine | Local playback through OS audio device |
| Configuration | Volume, mode and notification categories |
| Diagnostics | State, errors, queue and playback result |

Other subsystems do not open audio device or control audio GPIO directly. They publish events and YAS interprets them according to its configuration. An audio notification does not confirm operation completion if the event confirms command acceptance only. Audio processing must not block SSM, Command Arbiter, Robot Logic or critical drivers. Specific processes, API, transport and implementation language are defined in Software Architecture.

## 6. Event library and audio assets

Prepared local WAV files for speech and sound signals are used. Speech synthesis during inspection is not required. Main storage is NVMe; library must be available offline. Format, sample rate, channel count, volume normalization, source audio licensing and library version are determined during development.

| Event ID (preliminary) | Message / signal | Priority |
|---|---|---:|
| SYSTEM_READY | System ready | 1 |
| SYSTEM_SHUTDOWN | System shutting down | 1 |
| COMMAND_ACCEPTED | Short tone | 0 |
| COMMAND_REJECTED | Command rejected | 1 |
| MANUAL_MODE | Manual control enabled | 1 |
| AUTO_MODE | Autonomous mode enabled | 1 |
| INSPECTION_START | Inspection started | 1 |
| INSPECTION_COMPLETE | Inspection complete | 1 |
| RETURN_STARTED | Returning to entry point | 1 |
| BATTERY_A_LOW | Battery A low | 2 |
| BATTERY_B_LOW | Battery B low | 2 |
| LIDAR_FAILURE | Navigation sensor failure | 3 |
| CAMERA_FAILURE | Inspection camera failure | 2 |
| CONNECTION_LOST | Operator connection lost | 3 |
| CRITICAL_FAULT | Critical system fault | 4 |
| EMERGENCY_STOP | Emergency stop activated / distinguishable tone | 5 |

The table is an initial dictionary, not an approved final API. English voice messages are currently the working option. The full library is formed after Robot Logic and common event register approval. Also provide signals for service start, readiness and beginning of shutdown. Do not play sounds for every continuous motion command, brightness change and other high-frequency events.

| Library record field (design) | Purpose |
|---|---|
| Event ID | Association with common event identifier |
| Audio Asset | Local speech / tone file |
| Category / Priority | Playback order and rules |
| Repeat / Cooldown / Expiry | Repeat policy, rate limiting and freshness |
| Volume Class | Volume category |
| Version / Integrity | Version, presence and resource verification |

Unknown Event ID or missing WAV are diagnosed rather than stopping the robot. For critical notifications, a simple fallback tone is desirable if audio output is functional; specific implementation OPEN.

## 7. Priorities and queue

| Priority (preliminary) | Category |
|---:|---|
| 0 | Normal acknowledgment |
| 1 | Informational messages |
| 2 | Warnings |
| 3 | Functional restrictions |
| 4 | Critical fault |
| 5 | E-STOP |

Critical messages interrupt less important ones. Repeated events are filtered, stale events removed. Queue must be bounded; overflow by noncritical notifications cannot displace an emergency. Equal-priority policy, replay after interruption, expiry and duration limits are determined during development. Audio priority is not equivalent to SSM severity and does not affect motion permissions.

## 8. Control via Web HMI

| Setting | Purpose |
|---|---|
| Master Volume | Overall volume |
| Voice + Tones | Voice and signals |
| Tones Only | Sound signals only |
| Critical Only | Critical notifications only |
| Command Confirmations | Enable acknowledgments |
| Informational Messages | Enable informational messages |
| Audio Device Status | Audio device state |

Provide minimum critical notification volume independent of normal message settings; exact value and mode rules are refined during design. Hardware amplifier adjustment limits actual maximum volume. Do not claim guaranteed audibility inside blade without testing.

## 9. Diagnostics and SSM connection

| Parameter | Purpose |
|---|---|
| Audio Service Online / Heartbeat | Service operation |
| Audio Device Status | Device availability |
| Audio Library Integrity | Presence and readability of required assets |
| Playback Status | Playback state |
| Queue Depth | Queue load |
| Playback Errors / Dropped Events | Errors and discarded events |
| Last Event | Last processed notification |

YAS publishes its own diagnostics through common exchange. Audio system failure sets SSM to YELLOW if other functions are operational, but does not prohibit motion or inspection solely due to lack of audio. On YAS failure, do not rely on its own sound notification; visual indication and logs remain independent of audio. Prevent recursive generation of audio errors from its own diagnostics.

Software playback confirmation does not guarantee physical sound: no microphone or acoustic feedback measurement exists. Audio is also unavailable if Pi 5 freezes. Details: [16_Safety_and_Diagnostics.md](16_Safety_and_Diagnostics.md).

## 10. Power supply and mechanical integration

The amplifier connects to 5V_PERIPHERAL of [14_Power_System.md](14_Power_System.md), with common AUX signal ground. No additional DC/DC is provided. Power and current are measured at idle and maximum permitted volume; the 2.5 W output is not constant consumption from YPS. Add actual operating and peak YAS load to power budget without counting Pi 5 twice.

Secure speaker and amplifier with cable strain relief; provide audibility of signals with closed enclosure, protection against damage and service access. Routing of bridge output and amplifier power circuits must not impair sensitive interfaces. Mechanical implementation and environmental requirements are determined with chassis design.

## 11. Integration verification

| Verification | Criterion |
|---|---|
| Actual PAM8302A / speaker | Confirmed pinout, load, power and no shorts |
| GPIO / overlay / CAN | OS compatibility, no pinmux conflicts, stable concurrent operation |
| Filter and matching | Safe signal levels, no overload, acceptable waveform and sound quality |
| Tones and speech | Distinguishable signals, intelligible WAV with closed enclosure |
| Priorities | E-STOP interrupts less important message; stale events not played |
| Software load | Audio does not delay critical operations, bounded queue |
| Errors | Unavailable device/file shown in HMI and SSM, robot does not freeze |
| Power / EMC | No backfeeding, unacceptable clicks, overheating or interference with other subsystems |
| Shutdown | Notification does not delay safe shutdown; no playback of stale events after reboot |

If stable Plan A cannot be ensured, switch to Plan B after checking USB budget, power and selecting a specific DAC. Physical YAS verification has not yet been performed.

## 12. Open technical questions

| ID | Question | Stage |
|---|---|---|
| YAS-01 | Actual speaker model/marking and existing amplifier schematic | Bench |
| YAS-02 | audremap-pi5 support by selected OS and kernel | Software Architecture / bench |
| YAS-03 | Final GPIO12/13 pinmux and reserve interfaces | GPIO audit |
| YAS-04 | Filter, attenuation, AC coupling, SD and power | Circuit design |
| YAS-05 | Complete event dictionary, language, audio files and queue policy | After Robot Logic |
| YAS-06 | Volume, audibility, EMC, consumption and mounting | Integration |
| YAS-07 | USB DAC and USB availability if switching to Plan B | If necessary |

## 13. Components and technical sources

| Component | Quantity | Note |
|---|---:|---|
| PAM8302A Mono Class D module | 1 | Available |
| Speaker from VC-02 | 1 | Available; verify parameters |
| Resistors and capacitors | As per schematic | Filtering, matching, coupling |
| Cables, connectors and mounts | As designed | Mechanical integration |

Pi 5 and YPS belong to their own sections. USB Audio DAC is not in the main BOM. No additional piezo sounder or ESP32-S3 for audio is provided.

**Related documents:** [02_Main_Computer.md](02_Main_Computer.md), [03_Storage.md](03_Storage.md), [04_Communication_Buses.md](04_Communication_Buses.md), [12_Operator_Terminal.md](12_Operator_Terminal.md), [14_Power_System.md](14_Power_System.md), [16_Safety_and_Diagnostics.md](16_Safety_and_Diagnostics.md), [19_Software_Architecture.md](19_Software_Architecture.md), [Robot_Logic.md — draft](../../Robot_Logic.md).

**Primary sources:**

- [Raspberry Pi — Device Tree Overlays (`audremap-pi5`)](https://github.com/raspberrypi/firmware/blob/master/boot/overlays/README)
- [Raspberry Pi Linux — overlay documentation](https://github.com/raspberrypi/linux/blob/rpi-6.18.y/arch/arm/boot/dts/overlays/README)
- [Diodes Incorporated — PAM8302A](https://www.diodes.com/part/view/PAM8302A)
- [PAM8302A — Datasheet](https://www.diodes.com/datasheet/download/PAM8302A.pdf)
- [Waveshare — 2-CH CAN FD HAT](https://www.waveshare.com/wiki/2-CH_CAN_FD_HAT)
- [ALSA Project](https://www.alsa-project.org/)
- [Adafruit — PAM8302 breakout reference](https://learn.adafruit.com/adafruit-pam8302-mono-2-5w-class-d-audio-amplifier/pinouts) — reference module, not proof of identity with existing board.

