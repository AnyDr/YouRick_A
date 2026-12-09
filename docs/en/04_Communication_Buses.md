# 04 — Communication Buses

[Русский](../ru/04_Communication_Buses.md) · English

## 1. Purpose and architecture

The YORIK-A communication infrastructure connects Raspberry Pi 5 to the traction system, cameras, navigation, actuators and peripheral controller. Cameras connect directly; a single USB3 Hub serves export, backup communication and servicing. Ethernet switches, PCIe switches and CSI multiplexers are not envisaged.

| Subsystem | Raspberry Pi 5 interface | Purpose |
|---|---|---|
| DJI Motion Controller | Isolated CAN over SPI | Motion commands, telemetry |
| Livox Mid-360L | Ethernet | Spatial data |
| Inspection cameras No. 1–2 | MIPI CSI | Local capture |
| Camera nodes No. 3–4 | USB 2.0 Gadget Ethernet | Control and frame transfer |
| Course / Zoom Camera | USB 2.0 UVC via physical USB3 No. 1 | Video and camera control |
| Pan-Tilt | UART0 | Servo control |
| ESP32-S3 | UART2 | Peripheral commands and telemetry |
| NVMe SSD | PCIe 2.0 ×1 | Data storage |
| Operator Terminal | Wi-Fi | Web HMI |
| ALFA AWUS036AXM | USB3 Hub (Plan B) | Alternative Wi-Fi |
| Local diagnostics | I²C (reserve) | Potential expansion |

```mermaid
flowchart LR
    PI["Raspberry Pi 5"]
    PI <-->|SPI| HAT["Isolated CAN FD HAT"]
    HAT <-->|Classical CAN| DJI["DJI Motion Controller"]
    PI <-->|Ethernet| L["Livox Mid-360L"]
    PI <-->|CSI 0 / 1| CAM["2 × IMX708"]
    PI <-->|USB 2.0 × 2| Z["2 × Pi Zero 2 W"]
    Z <-->|CSI| ZC["2 × IMX708"]
    PI <-->|USB 2.0 / USB3 port| U["Course / Zoom Camera"]
    PI <-->|UART0| S["Bus Servo Adapter A"]
    PI <-->|UART2| E["ESP32-S3"]
    PI <-->|PCIe| N["NVMe SSD"]
    PI <-->|Wi-Fi| T["Operator Terminal"]
    PI <-->|USB3| HUB["USB3 Hub / GbE / SSD / service"]
    HUB -.- W["USB Wi-Fi Plan B"]
    PI -.- I["I²C reserve"]
```

The diagram shows functional connections, not electrical pin assignments.

## 2. CAN — traction system

**Plan A:** Waveshare 2-CH CAN FD HAT (MCP2518FD, two isolated CAN channels).

**Plan B:** a more compact galvanically isolated CAN interface if the layout requires reduced dimensions. The specific Plan B model has not been selected.

| Parameter | YORIK configuration |
|---|---|
| CAN 0 (physical HAT channel) | DJI Motion Controller |
| CAN 1 (physical HAT channel) | Reserve, no mandatory load |
| DJI protocol | Classical CAN, no CAN FD |
| DJI speed | 1 Mbit/s — preliminary integration reference |
| Linux interface | SocketCAN |
| Isolation | Mandatory, between GND_DJI and GND_AUX domains |
| Board mode | Mode A: separate SPI0 and SPI1 |
| Software reference | [robomaster_can_controller](https://github.com/iml130/robomaster_can_controller), MIT |

Linux names `can0` and `can1` must be mapped to the physical HAT channels. CAN termination, DJI connector pinout, speed and link-loss behavior are refined during integration. Do not automatically add terminators: take existing bus termination into account. If necessary, CAN reference ground connects only to the isolated side of the transceiver. Do not join GND_DJI and GND_AUX via wiring, shields, mounts or external devices.

Detailed description of the traction system: [01_Chassis.md](01_Chassis.md).

## 3. GPIO allocation

Map for Plan A, Waveshare 2-CH CAN FD HAT in standard Mode A. GPIO numbering is BCM; Pin is the Raspberry Pi 5 40-pin connector pin number.

| Subsystem | Signal | GPIO BCM | Pin |
|---|---|---:|---:|
| CAN 0 / SPI0 | MOSI | 10 | 19 |
| CAN 0 / SPI0 | MISO | 9 | 21 |
| CAN 0 / SPI0 | SCLK | 11 | 23 |
| CAN 0 / SPI0 | CE0 | 8 | 24 |
| CAN 0 | IRQ | 25 | 22 |
| CAN 1 / SPI1 | MOSI | 20 | 38 |
| CAN 1 / SPI1 | MISO | 19 | 35 |
| CAN 1 / SPI1 | SCLK | 21 | 40 |
| CAN 1 / SPI1 | CE0 | 18 | 12 |
| CAN 1 | IRQ | 24 | 18 |
| Pan-Tilt / UART0 | TX | 14 | 8 |
| Pan-Tilt / UART0 | RX | 15 | 10 |
| ESP32-S3 / UART2 | TX | 4 | 7 |
| ESP32-S3 / UART2 | RX | 5 | 29 |
| I²C (reserve) | SDA | 2 | 3 |
| I²C (reserve) | SCL | 3 | 5 |
| YAS (reserve) | Audio PWM | 12 / 13 | 32 / 33 |
| E-STOP | NC input, 3.3 V | TBD | TBD |

Of 26 ordinary GPIOs, 18 are allocated or reserved; one more is required for E-STOP (exact BCM TBD). Candidates before selecting E-STOP: GPIO6, 7, 16, 17, 22, 23, 26, 27. Up to 7 will remain after selection; verify HAT, overlays and physical access. GPIO0/1 are not included in the reserve.

Pi 5 overlays `uart0-pi5` and `uart2-pi5` are envisaged; hardware flow control is not used. When selecting the OS, verify overlay availability, SPI/CAN configuration and absence of conflicting assignments to one pin. Do not route the service console to UART0 or UART2.

Physical access to free GPIOs after HAT installation is required (suitable pass-through connector or breakout). The final assembly map depends on the actual board revision and Linux configuration.

## 4. UART0 — Pan-Tilt

**Plan A:** Waveshare Bus Servo Adapter (A), two addressable STS3032-C036 servos (Pan and Tilt). The adapter operates in UART mode, with the jumper in position A.

| Raspberry Pi 5 | Bus Servo Adapter (A) |
|---|---|
| GPIO14 / TX, Pin 8 | TX according to adapter markings |
| GPIO15 / RX, Pin 10 | RX according to adapter markings |
| GND, e.g. Pin 6 | GND |

Verify adapter markings, revision, STS3032-C036 protocol compatibility and 3.3 V levels on the Pi side; use level shifting if necessary. Servo power comes from a separate protected 5 V AUX branch, not Raspberry Pi GPIO. Do not connect adapter power outputs to the dedicated Pi rail.

```mermaid
flowchart LR
    P["Raspberry Pi 5 / UART0"] <-->|"TX, RX, GND"| A["Bus Servo Adapter A"]
    A <-->|"Servo Bus"| S1["STS3032-C036 Pan"]
    S1 <--> S2["STS3032-C036 Tilt"]
    V["5 V actuator branch"] --> A
```

<<<<<<< HEAD
The servos receive unique addresses. Bus settings, commands and motion limits are described in [07_Pan_Tilt.md](07_Pan_Tilt.md).
=======
The servos receive unique addresses. Bus settings, commands and motion limits are described in [07_Pan_Tilt.md (RU)](../ru/07_Pan_Tilt.md).
>>>>>>> 3474f91986a4a21faef329e494d88df2648f21f7

## 5. UART2 — Peripheral Controller

ESP32-S3-WROOM-1-N16R8 is used on a development board with its own regulator and manufacturer-specified **5 V DC** power input. A bare module with an external 3.3 V supply is not the selected configuration. The exact DevKit model and its pins are defined in the peripheral controller chapter.

| Raspberry Pi 5 | ESP32-S3 DevKit |
|---|---|
| GPIO4 / TX, Pin 7 | RX of selected hardware UART |
| GPIO5 / RX, Pin 29 | TX of selected hardware UART |
| GND (e.g. Pin 39) | GND |
| Not connected to ESP power via UART | 5 V from protected peripheral branch |

**A 5 V board supply does not mean 5 V UART.** Signal levels between Pi and ESP32-S3 are 3.3 V. Controllers belong to the same auxiliary electrical domain. Prevent backfeeding via signal lines when either node is switched off; supply the DevKit according to its specific board documentation, including USB programming mode.

```mermaid
flowchart LR
    P["Pi 5 / UART2"] -->|"TX GPIO4 → RX, 3.3 V"| E["ESP32-S3 DevKit"]
    E -->|"TX → RX GPIO5, 3.3 V"| P
    P ---|"Common GND_AUX"| E
    V["5 V peripheral supply"] --> E
    E --> L["Lighting / sensors / peripheral I/O"]
```

<<<<<<< HEAD
The communication protocol must support bidirectional commands and telemetry, integrity checks, heartbeat, critical command acknowledgement, reconnection and safe peripheral state on link loss. Speed, message format, ESP pin assignment and timeouts are defined in [13_Peripheral_Controller.md](13_Peripheral_Controller.md) and [19_Software_Architecture.md](19_Software_Architecture.md).
=======
The communication protocol must support bidirectional commands and telemetry, integrity checks, heartbeat, critical command acknowledgement, reconnection and safe peripheral state on link loss. Speed, message format, ESP pin assignment and timeouts are defined in [13_Peripheral_Controller.md (RU)](../ru/13_Peripheral_Controller.md) and [19_Software_Architecture.md (RU)](../ru/19_Software_Architecture.md).
>>>>>>> 3474f91986a4a21faef329e494d88df2648f21f7

## 6. USB — camera nodes and communication reserve

| Port | Device | Purpose |
|---|---|---|
| USB 2.0 No. 1 | Raspberry Pi Zero 2 W No. 1 | Gadget Ethernet, camera No. 3 |
| USB 2.0 No. 2 | Raspberry Pi Zero 2 W No. 2 | Gadget Ethernet, camera No. 4 |
| USB 3.0 No. 1 | Course / Zoom Camera | UVC |
| USB 3.0 No. 2 | Raspberry Pi USB 3 Hub | GbE export, ALFA Plan B, external SSD, service |

Camera nodes have unique persistent identifiers and separate network connections. Device enumeration order must not affect identification. Automatic reconnection is envisaged.

Verify total USB power budget of Pi and hub; the hub is supplied from a separate protected 5 V branch with 3 A reserve. Prevent VBUS backfeeding from camera nodes. All four Pi ports are occupied; USB3 Hub is the only expansion. CAM05 remains on a direct USB2 link through a physical USB3 port.

<<<<<<< HEAD
See [05_Inspection_Cameras.md](05_Inspection_Cameras.md), [06_Course_and_Zoom_Camera.md](06_Course_and_Zoom_Camera.md), [11_Wireless_Communication.md](11_Wireless_Communication.md) and [14_Power_System.md](14_Power_System.md).
=======
See [05_Inspection_Cameras.md](05_Inspection_Cameras.md), [06_Course_and_Zoom_Camera.md (RU)](../ru/06_Course_and_Zoom_Camera.md), [11_Wireless_Communication.md (RU)](../ru/11_Wireless_Communication.md) and [14_Power_System.md (RU)](../ru/14_Power_System.md).
>>>>>>> 3474f91986a4a21faef329e494d88df2648f21f7

## 7. Ethernet and addressing

The Raspberry Pi 5 built-in Gigabit Ethernet port is dedicated to a direct Livox Mid-360L connection. An internal Ethernet switch is not required. Gigabit refers to the Pi interface, not a mandatory LiDAR link speed.

| Logical network | Purpose |
|---|---|
| ETH | LiDAR; static addressing |
| USB ETH 1 | Camera Node 1 |
| USB ETH 2 | Camera Node 2 |
| WLAN | Operator Terminal / Web HMI |

Non-overlapping IP subnets are used. Routing and service access are controlled by the main computer; do not inadvertently create a common bridge between interfaces. Specific addressing and network settings belong to the software architecture.

## 8. MIPI CSI, PCIe and I²C

| Interface | Purpose |
|---|---|
| CAM/DISP 0 | IMX708 No. 1 |
| CAM/DISP 1 | IMX708 No. 2 |
| PCIe 2.0 ×1 | Pimoroni NVMe Base PIM699 / SSD 1 TB |
| I²C, GPIO2/3 (Pin 3/5) | Reserve for local diagnostics |

Both MIPI interfaces and external PCIe are fully allocated to the specified subsystems. No built-in display is envisaged. I²C remains available without mandatory devices; ESP32-S3 handles the main peripherals. When connecting I²C, observe 3.3 V levels and check pull-ups. Secure FFC cables accounting for permitted bend radius and vibration.

## 9. Resources, reliability and diagnostics

| Resource | Used / available |
|---|---|
| MIPI CSI | 2 / 2 |
| USB 2.0 | 2 / 2 |
| USB 3.0 | 2 / 2, including hub |
| Ethernet | 1 / 1 |
| External PCIe | 1 / 1 |
| GPIO | 18 / 26 allocated or reserved + 1 NC input TBD |

Separate power and signal wiring, mechanically secure connectors and maintain traction domain electrical isolation. During commissioning, verify concurrent operation of CAN, UART0, UART2, cameras, LiDAR and NVMe, GPIO accessibility, absence of backfeeding, behavior on link loss and interface recovery.

<<<<<<< HEAD
CAN status (including Bus-Off), transmission errors, UART state and ESP32 heartbeat, camera node and LiDAR availability and network errors are conveyed to Web HMI and system logs. Failure of a noncritical device must not automatically reboot the entire system. Loss of traction system communication is handled according to [16_Safety_and_Diagnostics.md](16_Safety_and_Diagnostics.md) and [Robot_Logic.md — draft](../../Robot_Logic.md).
=======
CAN status (including Bus-Off), transmission errors, UART state and ESP32 heartbeat, camera node and LiDAR availability and network errors are conveyed to Web HMI and system logs. Failure of a noncritical device must not automatically reboot the entire system. Loss of traction system communication is handled according to [16_Safety_and_Diagnostics.md (RU)](../ru/16_Safety_and_Diagnostics.md) and [Robot_Logic.md — draft](../../Robot_Logic.md).
>>>>>>> 3474f91986a4a21faef329e494d88df2648f21f7

## 10. Components and technical sources

| Component | Quantity | Purpose |
|---|---:|---|
| Waveshare 2-CH CAN FD HAT | 1 | CAN Plan A |
| Waveshare Bus Servo Adapter (A) | 1 | Pan-Tilt Plan A |
| ESP32-S3-WROOM-1-N16R8 DevKit with 5 V input | See chapter 13 | Peripheral Controller |
| CAN, UART, USB, Ethernet and FFC cables | According to layout | Intersystem connections |
| Pass-through GPIO connector / breakout | According to layout | Access to free pins |

Components belonging to other subsystems are not additional entries to their BOM.

- [Waveshare 2-CH CAN FD HAT — product](https://www.waveshare.com/product/raspberry-pi/hats/2-ch-can-fd-hat.htm) and [manual](https://www.waveshare.com/wiki/2-CH_CAN_FD_HAT).
- [Waveshare Bus Servo Adapter (A) — manual](https://docs.waveshare.com/Bus_Servo_Adapter_A) and [wiring](https://docs.waveshare.com/Bus_Servo_Adapter_A/Product-Wiring-Example).
- [Raspberry Pi — interface configuration](https://www.raspberrypi.com/documentation/computers/configuration.html).
- [Raspberry Pi — Device Tree overlays](https://github.com/raspberrypi/firmware/blob/master/boot/overlays/README).
- [robomaster_can_controller — GitHub, MIT](https://github.com/iml130/robomaster_can_controller).
