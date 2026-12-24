# 11 — Wireless Communication

> **Implementation status (24 Dec 2026):** existing code is authoritative for Preview behavior. [Current checkpoint](../../web/Developing.md). The remaining design describes the intended complete system, not evidence of implementation or qualification. Implemented: Development (STA), Standalone (AP YORIK-A 192.168.10.1), Office (optional STA); one wlan0, Developer-only switching with 300 s confirmation, read-only profile indication for all roles.

[Русский](../ru/11_Wireless_Communication.md) · English

## 1. Purpose and hardware configuration

YORIK-A creates its own local wireless network for control, telemetry and video streaming. The operator terminal connects directly to the robot's access point and uses Web HMI hosted on Raspberry Pi 5. Internet, an external router and cloud services are not required for operation.

| Parameter | Plan A | Plan B |
|---|---|---|
| Equipment | Built-in Raspberry Pi 5 Wi-Fi | ALFA AWUS036AXM |
| Radio interface | Wi-Fi 5 | Wi-Fi 6E, MediaTek MT7921AUN |
| Operating band | 2.4 GHz | 2.4 GHz |
| Antennas | Built-in | Two external RP-SMA |
| Mode | Access Point | Access Point, verify on target OS |
| Connection | Built-in interface | USB3 Hub |
| Additional GPIO | 0 | 0 |

**Plan A** is used for initial development and testing. **Plan B** is used if built-in Wi-Fi range or reliability is insufficient. ALFA has a native Linux `mt7921u` driver (family support from kernel 5.18); verify the required firmware, AP support and stable operation of the specific adapter revision on the selected ARM64 system in practice. No additional radio controller is required.

## 2. Radio link requirements

| Parameter | Requirement |
|---|---|
| Operating range | At least 85 m inside the blade |
| Previous observation | Approximately 65 m with standard antenna; conditions not fully documented |
| Concurrent operation | Motion commands, telemetry, selected camera video stream |
| Connection loss | Safe stop, no continuation of stale commands |
| Recovery | Reauthentication and state refresh, no spontaneous movement |

The 85 m range is a test criterion, not a guaranteed equipment characteristic. Effects of cavity geometry, carbon fibers, reflections and internal structures are verified in a real blade. The 2.4 GHz band is preferred.

## 3. Network architecture

```mermaid
flowchart TD
    T["Operator Terminal"]
    A["Plan A: Native Wi-Fi AP"]
    B["Plan B: ALFA USB Wi-Fi AP"]
    PI["Raspberry Pi 5 / Web HMI"]
    T <-->|Wi-Fi| A
    T <-.-> B
    A <--> PI
    B <--> PI
    PI <-->|Dedicated Ethernet| L["Livox Mid-360L"]
    PI <-->|USB Ethernet 1| C1["Camera Node 1"]
    PI <-->|USB Ethernet 2| C2["Camera Node 2"]
    PI <-->|UART2| E["ESP32-S3"]
```

Plan A and Plan B are alternative access point configurations. Changing the radio interface must not require changes to application logic or Web HMI. Automatic switching between adapters is not provided by the current design.

The operator network is separated from dedicated LiDAR Ethernet and the two camera node USB Ethernet links. Do not combine these interfaces in a common network bridge or provide the terminal with direct access to internal devices. Subnets must not overlap. See [Communication Buses](04_Communication_Buses.md), [LiDAR](09_LiDAR.md) and [Inspection Cameras](05_Inspection_Cameras.md).

### Server synchronization · design candidate

For [§19.J.8.4](19_Software_Architecture.md), keep the working AP on its configured radio. If ALFA operates as AP, evaluate onboard Wi-Fi as the station (STA) on the base network. If onboard Wi-Fi is the AP, evaluate a separate USB station or use service Ethernet. No mandatory adapter change. Single-radio AP+STA is experimental only. Check valid interface combinations with `iw list` on the target OS and verify shared-channel constraints and HUD continuity during association and reconnect. Do not bridge networks or expose HUD/control services on the uplink.

### Preliminary WLAN configuration

| Parameter | Configuration |
|---|---|
| SSID | `YORIK-A` |
| Mode | AP |
| Band / channel width | 2.4 GHz / 20 MHz |
| Channel | 1, 6 or 11, based on testing |
| Raspberry Pi IPv4 | `192.168.10.1/24`, candidate |
| Terminal addresses | DHCP |
| WLAN security | WPA2-Personal / AES-CCMP; WPA3 if compatible |
| Regulatory domain | Country of operation, DE for tests in Germany |
| Startup | Automatically when Pi 5 boots |
| Configuration | NetworkManager or hostapd with required network services |

Coordinate specific network parameters and network manager selection with the final OS. Web HMI must operate without accessing external resources. Wi-Fi security does not replace operator authentication and exclusive control ownership.

## 4. Mounting and power supply

Plan A requires no changes to the standard Raspberry Pi antenna. In Plan B the adapter is mounted inside the computing compartment, with both antennas extended outside it via suitable coaxial extensions and protected mounts.

- Use both adapter antenna paths; verify connector type, frequency band and antenna compatibility.
- Minimize RF cable length and loss; protect connectors from tension and vibration.
- Verify antenna orientation, shielding by metal parts and absence of contact with blade walls.
- Comply with permitted EIRP accounting for transmitter power, antenna gain and cable losses. For standard 2.4 GHz WLAN in Germany, the reference is 100 mW EIRP (20 dBm); verify applicable conditions before operation.
- Account for USB 3.0 interference in the 2.4 GHz band. Test communication with the course camera, NVMe, camera nodes, lighting and drives active.

ALFA receives power through the USB3 Hub with a separate protected 5 V AUX branch. Measure operating and peak consumption, verify total hub budget of 5 V / 3 A and absence of voltage dips. Cameras connect directly to Pi; the hub handles export, ALFA Plan B, external SSD and service. See [Main Computer](02_Main_Computer.md) and [Power System](14_Power_System.md).

## 5. Data transfer and priorities

| Data | Priority |
|---|---|
| Motion, stop and heartbeat commands | Critical |
| Emergency messages | Critical |
| System telemetry | High |
| Selected camera video stream | Medium |
| Export of original photos and inspection data | Low |

When connection quality deteriorates, reduce video bitrate / quality and limit background transfers while maintaining control command freshness. Priorities must be provided by application logic and tested under load, not assumed to be guaranteed by Wi-Fi itself.

Original photos, LiDAR and other inspection data are recorded locally on NVMe. Continuous transfer of originals to the terminal is not required. Export is performed on command according to [Storage](03_Storage.md).

## 6. Connection loss and recovery

```mermaid
flowchart TD
    A["Connected / authorized"] --> B{"Control link healthy?"}
    B -->|Yes| A
    B -->|Degraded| C["Reduce video load / monitor heartbeat"]
    C --> B
    B -->|Command timeout| D["Safe stop"]
    D --> E["Reconnect and authenticate"]
    E --> F["Read current robot state"]
    F --> G{"New authorized motion command?"}
    G -->|No| F
    G -->|Yes| A
```

Raspberry Pi monitors command freshness locally. If the permissible control heartbeat / command interval is exceeded, do not continue movement using the last command. Safe stopping must not depend on receiving a message through an already lost radio link. After recovery, prevent repeated execution of stale commands and spontaneous resumption of movement.

Timeouts, control ownership mechanism, stopping confirmation and AUTO policy during connection loss are coordinated in [Safety and Diagnostics](16_Safety_and_Diagnostics.md) and [Robot Logic](21_Robot_Logic.md). Autonomous return on connection loss has not yet been approved. Loss of operator connection must not compromise data already recorded.

## 7. Diagnostics

Record available radio link quality indicators in Web HMI and logs.

| Indicator | Units / meaning |
|---|---|
| RSSI | dBm, if available for AP client |
| Control channel latency | ms, measured through application exchanges |
| Message losses / omissions | %, with defined measurement method |
| Video bitrate | Mbit/s |
| Age of last heartbeat | ms |
| Active configuration | Plan A / Plan B |
| Connection and control state | Connected / degraded / disconnected / authorized |

RSSI does not replace measurements of latency, missing messages and actual control functionality. Thresholds are determined by testing.

## 8. Components and testing

| Component | Quantity | Condition |
|---|---:|---|
| Raspberry Pi 5 with built-in Wi-Fi | 1 | Already accounted for in Main Computer |
| ALFA AWUS036AXM | 1 | Plan B, if necessary |
| Compatible external antennas | 2 | Plan B, verify package contents |
| RF extensions and protected mounts | 2 sets | Plan B, refine dimensions and type |

1. Verify automatic AP startup, addressing, authentication, connection of iPad mini 5 and target operator terminal.
2. Verify simultaneous transmission of commands, telemetry and video; ensure background transfers do not block control.
3. Measure RSSI, latency, message losses and video quality at distances of 25, 50, 65, 85 and 100 m under controlled conditions.
4. Repeat measurements with drives, lighting, cameras and NVMe operating; verify interference and power.
5. Verify safe stopping on connection loss, session recovery and absence of spontaneous movement.
6. If Plan A does not provide the required connection, install Plan B, verify driver, AP, antennas and USB power; repeat tests.
7. Confirm reliable control, telemetry and usable video at a distance of at least 85 m inside an actual blade.

Open parameters: actual range of both variants, need for Plan B, antenna type and placement, measured ALFA consumption, connection quality thresholds and control timeouts. Bench testing does not replace tests inside a blade.

## 9. Technical sources

- [Raspberry Pi 5 — official specification](https://www.raspberrypi.com/products/raspberry-pi-5/)
- [Raspberry Pi — wireless access point setup](https://www.raspberrypi.com/documentation/computers/configuration.html#host-a-wireless-network)
- [ALFA AWUS036AXM — manufacturer](https://www.alfa.com.tw/products/awus036axm)
- [Linux kernel — mt7921 source](https://github.com/torvalds/linux/tree/master/drivers/net/wireless/mediatek/mt76/mt7921)
- [NetworkManager — documentation](https://networkmanager.dev/docs/)
- [hostapd — documentation](https://w1.fi/hostapd/)
- [USB-IF — USB 3.0 Radio Frequency Interference Impact on 2.4 GHz Wireless Devices](https://www.usb.org/document-library/usb-30-radio-frequency-interference-impact-24-ghz-wireless-devices)
- [Bundesnetzagentur — Allgemeinzuteilungen von Frequenzen](https://www.bundesnetzagentur.de/DE/Fachthemen/Telekommunikation/Frequenzen/Allgemeinzuteilungen/start.html)
