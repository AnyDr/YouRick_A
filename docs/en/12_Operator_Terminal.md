# 12 — Operator Terminal

> **Implementation status (24 Dec 2026):** existing code is authoritative for Preview behavior. [Current checkpoint](../../web/Developing.md). The remaining design describes the intended complete system, not evidence of implementation or qualification.

[Русский](../ru/12_Operator_Terminal.md) · English

## 1. Purpose and hardware configuration

The YORIK-A operator terminal is a replaceable client of the local Web HMI. Computing, motion control, navigation, data processing and safety monitoring are performed on Raspberry Pi 5. The terminal is not the source of truth for robot state.

| Terminal | Purpose | Configuration |
|---|---|---|
| Apple iPad mini 5 | Development and testing | Available; Safari, Add to Home Screen, Guided Access |
| Samsung Galaxy Tab Active | Field operation | Rugged Android tablet; exact model not selected |
| Desktop browser | Development, control and service | Compatible browser on an ordinary computer |

No mandatory native application for iOS, Android or Windows is developed. Terminal replacement does not require robot software changes: a new client connects to the local network, authenticates, obtains current state and requests control ownership.

## 2. Web HMI architecture

```mermaid
flowchart TD
    IP["iPad / Safari"] <--> WLAN["YORIK Wi-Fi AP"]
    TAB["Samsung / Kiosk Browser"] <--> WLAN
    PC["Desktop Browser"] <--> WLAN
    WLAN <--> WEB
    subgraph PI["Raspberry Pi 5"]
        WEB["Local Web HMI"] <--> API["Application Interface"]
        API <--> AUTH["Authentication / Control Lease"]
        AUTH <--> CTRL["Robot Control"]
        API <--> NAV["Navigation"]
        API <--> CAM["Camera Manager"]
        API <--> LIGHT["Lighting Manager"]
        API <--> DIAG["System Diagnostics"]
    end
```

| Parameter | Design |
|---|---|
| Server | Raspberry Pi 5 |
| Network | Local Wi-Fi AP, Plan A / Plan B |
| Internet and cloud services | Not required |
| Specialized client software installation | Not mandatory |
| Inspection data | Robot NVMe SSD |
| Web HMI update | On Raspberry Pi 5 |
| Active control ownership | One authorized operator |

All resources required for HMI operation must be available locally, including without internet. Internal camera node and LiDAR networks are not exposed directly to the client. See [Wireless Communication](11_Wireless_Communication.md), [Storage](03_Storage.md).

## 3. Interface functional blocks

| Section | Functions |
|---|---|
| Drive | MANUAL / AUTO, motion control, speed, STOP, return |
| Navigation | Map, position, distance traveled and localization validity |
| Cameras | Active camera selection, video, additional photography, local recording |
| Pan-Tilt | Rotation, tilt, zoom, focus, HOME; automatic zoom-based Precision |
| Lighting | 8 independent CCT zones, brightness, color temperature, manual / adaptive mode, search lighting |
| Inspection | Inspection cycle settings, capture state and progress |
| System | Power, computing nodes, memory, storage and communication status |
| Data | Session browsing and on-command data export |
| Configuration | Installed wheel set selection, system settings |
| Diagnostics | Equipment state, warnings and errors |

The main screen focuses on motion control and observation: course video, navigation, communication and power status, motion and Pan-Tilt controls, available software STOP command. Settings and detailed diagnostics are separate sections. Final layout, visual style and touch ergonomics are determined during HMI development.

## 4. Mandatory wheel profile

After physically changing wheels, the operator selects the actual installed set from the **Installed Wheel Type** dropdown. The profile is stored and applied on Pi 5, not only in the browser.

| Profile | Kinematics | Lateral movement |
|---|---|---|
| DJI Mecanum | Mecanum | Permitted |
| goBILDA GripForce Mecanum | Mecanum, individual calibration | Permitted |
| goBILDA Gecko | Skid Steering, verification required | Blocked |
| goBILDA All-Terrain | Skid Steering, verification required | Blocked |

Profile change is permitted only while stopped. Pi 5 confirms profile application, then HMI updates available movement directions. The profile simultaneously defines kinematics, effective wheel diameter, command-to-RPM conversion, odometry, speed and acceleration limits and slip-accounting parameters. The prohibition of lateral movement for conventional wheels applies in MANUAL and AUTO on the control software side, independently of the browser.

Exact profile parameters and suitability of Skid Steering must be confirmed by testing. See [Chassis](01_Chassis.md) and [IMU and Odometry](10_IMU_and_Odometry.md). This requirement is subject to mandatory verification during final project review.

## 5. Software foundation

| Candidate | Purpose |
|---|---|
| OpenAMRobot UI | Browser-based ROS 2 operator interface, control, visualization, cameras and missions |
| Vizanti | Browser-based ROS visualization, control, map and configurable interface elements |

OpenAMRobot UI and Vizanti were historical candidates. The current Preview uses the repository React/FastAPI implementation; full robot and ROS 2 integration remain unqualified.

Video protocol, HTTPS, browser versions and specific software stack are selected after compatibility verification. Do not introduce mandatory internet dependence or separate native clients.

## 6. Control ownership and safety

```mermaid
flowchart TD
    CONNECT["Connect and authenticate"] --> SYNC["Read current robot state"]
    SYNC --> LEASE{"Control lease granted?"}
    LEASE -->|No| READ["No motion control"]
    LEASE -->|Yes| CTRL["Authorized control and heartbeat"]
    CTRL --> VALID{"Commands and lease valid?"}
    VALID -->|Yes| CTRL
    VALID -->|No| STOP["Safe stop / invalidate stale commands"]
    STOP --> RECONNECT["Reconnect and authenticate"]
    RECONNECT --> SYNC
```

| Event | Response |
|---|---|
| New terminal | Per robot, at most 1 controlling Operator, 3 passwordless Observers and 1 separate Developer session. [Access rules](20C_Startup_Connection.md). |
| Release touch joystick | Zero motion command |
| Browser close, minimize or freeze | Command and session freshness monitoring on Pi 5 |
| Controller background, lock, loss or lease expiry | Stop, revoke stale commands, PAUSE active mission, otherwise retain IDLE. Confirm standstill and holding independently. |
| Reconnection | Resync and check authority again. No automatic promotion of an Observer or resumption of motion. |
| Resume movement | Only on a new valid command |
| Terminal replacement | Without robot software changes, with reauthentication |

Software watchdog and command freshness monitoring are performed on Pi 5. Do not rely on the browser managing to send a stop command before disconnection. STOP in Web HMI is not an independent hardware emergency system. Loss of control never initiates automatic return. See [§20C](20C_Startup_Connection.md) for roles and takeover.

## 7. Kiosk Mode and compatibility

- iPad mini 5: development and testing only; Safari, Add to Home Screen and optional Guided Access.
- Samsung Galaxy Tab Active: approved target for field operation with Fully Kiosk Browser PLUS, subject to target qualification; exact tablet model, Android and WebView versions remain open. Transition operational terminal testing to Android at the terminal qualification stage; retain the universal Web HUD and desktop development/service access.
- Desktop: compatible browser support for control, service and development.

Verify actual operation of touch controls, video, fullscreen mode, authentication, reconnect and offline mode. Verify behavior during screen lock, backgrounding and Wi-Fi disconnection. Kiosk Mode does not replace server-side control ownership monitoring.

### Terminal-local diagnostics — Fully Kiosk Browser PLUS

Decision, 23 December 2026: no separate Android application or iOS workaround. The Android kiosk's [JavaScript Interface](https://www.fully-kiosk.com/docs/en/api/javascript) provides local device data to the existing Web HUD:

| Terminal parameter | Documented JavaScript method |
|---|---|
| Battery charge / external power | `fully.getBatteryLevel()`, `fully.isPlugged()` |
| Wi-Fi signal / connection | `fully.getWifiSignalLevel()`, `fully.isWifiConnected()` |
| Connected Wi-Fi identity | `fully.getWifiSsid()`, `fully.getWifiBssid()` |
| Local network address | `fully.getIp4Address()` |
| Display / storage | `fully.getScreenBrightness()`, `fully.getInternalStorageFreeSpace()` |
| Device and runtime identity | `fully.getDeviceModel()`, `fully.getAndroidVersion()`, `fully.getWebviewVersion()` |

Fully Kiosk is Android-only. Safari/PWA on iPad does not expose battery or Wi-Fi RSSI to the HUD through standard Web APIs. Keep a single capability-detected terminal-local provider in the Web HUD (future implementation); do not introduce new robot network requests, publish local client measurements as shared robot telemetry or infer signal from WSS latency. The requested Wi-Fi metric is received signal at the terminal from its connected AP, not Raspberry Pi's received signal from another AP. Confirm method return format/units, invalid values, cadence, OS permissions, and quality conversion on the chosen Android device before enabling LIVE indicators. Unavailable data displays as a dash; no TEST fallback as actual measurements.

Enable the PLUS JavaScript interface only for the trusted, certificate-validated robot HTTPS origin using a restrictive [URL Whitelist](https://www.fully-kiosk.com/docs/en/faq/whitelist). The bridge exposes broader device capabilities, not a read-only security boundary. Do not enable Remote Administration for this feature, unrestricted local-file access, external navigation or untrusted scripts. Test kiosk boot, landscape lock, screen awake, protected exit, Wi-Fi recovery, offline startup, and crash recovery without Internet; the kiosk is not a safety mechanism.

[PLUS licensing](https://www.fully-kiosk.com/docs/en/legal/fully-plus-license): advertised EUR 8.90 per device plus tax, one-time lifetime license (checked 23 December 2026); features can be tried before purchase. Initial single-license activation requires Internet; offline activation if necessary is separately documented. Neither purchase nor Android qualification has occurred.

## 8. System screen

| Group | Displayed data |
|---|---|
| Raspberry Pi 5 | CPU, RAM, temperature, uptime |
| ESP32-S3 | Internal temperature, memory, UART status |
| Storage | Free space, SSD temperature, errors |
| Power | Voltage, current, remaining charge where telemetry is available |
| Cameras | Availability of all five cameras, stream and capture status |
| LiDAR | Data stream, IMU, localization validity |
| Motion | ESC status, active wheel profile |
| Pan-Tilt | Position, load, servo temperature where data is available |
| Lighting | Zone setpoints and adaptation mode |
| Communication | RSSI, latency, message omissions, connection status |

Distinguish requested parameters, measured values and unavailable data. For example, requested PWM does not confirm actual strip illumination. Do not substitute fictitious readings for unavailable measurements. Separate external temperature sensors are not mandatory.

## 9. Components and testing

| Component | Quantity | Condition |
|---|---:|---|
| iPad mini 5 | 1 | Available, development |
| Samsung Galaxy Tab Active | 1 | Operation, refine model |
| Desktop browser | — | Compatible computer, no separate procurement planned |

1. Start local HMI without internet, verify Safari, Android WebView and desktop browser operation.
2. Verify touch control, video, camera switching, lighting, Pan-Tilt and STOP availability.
3. Verify wheel profile changes only while stopped, server confirmation and rejection of lateral commands in both modes for conventional wheels.
4. Verify competing control requests from two clients, authentication, lease and watchdog.
5. Verify joystick release, Wi-Fi loss, client minimization and freezing; prevent stale command execution.
6. Verify connection recovery and terminal replacement without robot software changes or spontaneous movement.
7. Verify display of actual telemetry, session data availability and operation at target communication distance.

Open parameters: Samsung model, HMI framework selection, video and HTTPS, specific Safari/WebView versions, timeouts, final ergonomics. Hardware and browser tests have not yet been performed.

## 10. Technical sources

- [OpenAMRobot UI — repository](https://github.com/openAMRobot/openamrobot-ui)
- [OpenAMRobot UI — documentation](https://docs.openamrobot.ai/ui/)
- [Vizanti — repository](https://github.com/MoffKalast/vizanti)
- [Vizanti — ROS Index](https://index.ros.org/p/vizanti/)
- [Apple — Guided Access](https://support.apple.com/en-us/111795)
- [Fully Kiosk Browser — documentation](https://www.fully-kiosk.com/en/)
