# 19 — Software Architecture

> V05.A supersedes earlier export rules. Archive cleanup requires current server verification under [§03](03_Storage.md) and explicit approval. HDD is transport only. Working sources follow the separate §03 policy.

> **Implementation status (31 Dec 2026, Motion reconciliation):** existing code and [current handovers](../Build_Development/EngineeringAudit.md) are authoritative for implementation. SCH/SSM and operational manual Motion dispatch are installed; owner accepted raised-bench control, not full physical STOP/E-STOP, Mission/AUTO or robot-wide shutdown qualification. Remaining design clauses describe intended behavior, not proof of implementation.

[Русский](../ru/19_Software_Architecture.md) · English

> YORIK-A · Rev. 1.0 · 08.12.2026 · Software architecture. Describes the intended implementation; specific parameters and hardware compatibility are verified during integration.

## 1. Purpose, scope and terminology

The YORIK-A software platform provides manual and subsequently automated control of a mobile platform for inspecting internal blade surfaces, lighting and camera control, telemetry and full-resolution original acquisition and storage, diagnostics and a local Web HUD independent of the terminal. Inspection image stitching is performed outside the robot. Detailed mission logic is specified separately.

The main computer is a Raspberry Pi 5 8 GB with Active Cooler and 1 TB NVMe SSD, with microSD for recovery. DJI RoboMaster S1 retains its original Motion Controller, propulsion motors and battery; ESP32-S3 controls peripherals, and two Pi Zero 2 W nodes serve remote CM3 cameras. ROS 2 is not the common infrastructure of the robot.

| Term | Responsibility |
|---|---|
| SDH — System Data Hub | Unified catalogue and current actual state |
| SCH — System Command Hub | Unified software command arbiter and authorization |
| SSM — System Safety Monitor | Fault assessment, restrictions and protective requests |
| SRM — System Resource Manager | Monitoring and allocation of computing resources |
| YCL — YORIK Communication Library | Message exchange and common contracts |
| HAL — Hardware Abstraction Layer | Abstraction of specific hardware |
| Robot Logic | Mission plan and sequence of actions |
| YAS | Audio system, local audible notifications |
| YPS / YBMS | Power supply and battery module |

**SCH — System Command Hub.** SSH — Secure Shell. A separate logical module does not require a separate Linux process.

```mermaid
flowchart TD
  HUD[Operator HUD] <-->|Web API / video separately| WEB[Web Backend]
  WEB -->|Requests| SCH[System Command Hub]
  LOGIC[Robot Logic] --> SCH
  SSM[System Safety Monitor] -->|Restrictions / protective requests| SCH
  SCH -->|Authorized commands| DEV[Device Services / HAL]
  DEV -->|Applied state / telemetry| SDH[System Data Hub]
  SCH -->|Authorized targets / results| SDH
  SDH --> WEB
  SDH --> LOGIC
  SDH --> SSM
  SDH --> SRM[System Resource Manager]
  SDH --> HIST[Logger / YAS]
  DEV <--> NAV[SubS03 isolated navigation]
  DEV <--> OS[Raspberry Pi OS / Linux drivers]
  OS <--> HW[Hardware]
  PROT[Independent protection / local watchdog] -->|Protective action| HW
```

Normal actions pass through SCH; the owner of the actual state publishes it through SDH. Local watchdogs and independent hardware protections may perform protective actions without waiting for the hubs. SSM on the Pi is not an independent certified safety system. Independent hardware propulsion inhibition is not provided; the actual DJI response to Pi/CAN failure must be verified. See [16_Safety_and_Diagnostics.md](16_Safety_and_Diagnostics.md).

**Project principle: KISS — Keep It Simple, Stupid, and reliable where it does not require too much effort.** During cross-audit, assess the need for every component, process, abstraction and interface, the implementation and maintenance effort for a single developer, opportunities to use standard facilities and defer optional features until a measured need arises. Simplify where possible without sacrificing necessary motion protections and inspection data integrity. Do not turn candidates into mandatory implementations without justification.

## 19.A — Operating System

| Parameter | Decision |
|---|---|
| Main computer OS | Raspberry Pi OS Full 64-bit, Debian Trixie as the selected baseline |
| Desktop | Available for development, servicing and graphical diagnostics |
| Development | Windows + VS Code Remote SSH; local HDMI/keyboard/mouse as needed; VNC as a possible auxiliary option |
| Operational services | Started through systemd, independent of user login and GUI |
| Operation | Boot to CLI without reinstallation is possible after measurements; no mandatory headless-only mode |
| Main storage | NVMe 1 TB, OS and data; recovery on microSD |
| Camera nodes | Independent Raspberry Pi OS / Picamera2 environments on Pi Zero 2 W; exact image and package versions OPEN |
| Network | Local operation without mandatory internet; Pi 5 AP, fallback external adapter according to hardware architecture |

Full is selected for development convenience, Raspberry Pi camera stack support and availability of standard Linux interfaces. ROS 2 does not determine the main OS choice. Do not introduce mandatory containerization of native services.

Qualification: NVMe/recovery boot, Active Cooler, CAN/SocketCAN, two CSI and AF, UVC, USB gadget, GPIO/UART, ALSA/audio overlay, Wi-Fi AP, shutdown, concurrent load and recovery. Compatibility of specific boards, overlays, kernel/libcamera versions and physical results remain OPEN. Image and package versions are pinned after testing; updates are controlled.

## 19.B — Navigation Architecture

### B.1. Dependencies and boundaries

None of the selected hardware components fundamentally requires ROS 2 for access through its respective protocol or SDK. DJI uses SocketCAN and the known application protocol, ESP32 a custom UART protocol, cameras libcamera/Picamera2/V4L2, PTZ a serial protocol, power its own interfaces and LiDAR Livox SDK2. The benefit of ROS 2 is concentrated in SubS03: existing tools, localization algorithms, sensor fusion, navigation and visualization. ROS itself does not calculate pose or guarantee obstacle detection.

| Priority | Implementation |
|---|---|
| Plan A | Isolated ROS Navigation: Docker, Ubuntu 24.04 ARM64 userspace, ROS 2 Jazzy LTS, Livox ROS Driver 2 and selected algorithms |
| Plan B | Native Navigation: Livox SDK2 + PCL/Eigen; independent algorithms as needed |
| Expansion option | More computing resources for the same implementation based on measurements; not a separate mandatory stack |

Plan B candidates: KISS-ICP, small_gicp, FAST-LIO CXX. Nav2, TF2, RViz2, rosbag2 and PlotJuggler are tools/candidates in the ROS environment, not mandatory dependencies. The exact algorithm is selected according to requirements and results inside the blade; homogeneous geometry may impair longitudinal localization, and wheel odometry is subject to slip. A highly detailed 3D map is not required in the baseline version.

### B.2. Data flows

```mermaid
flowchart LR
 L[Livox Mid-360L] -->|Ethernet UDP / host kernel| N[Navigation container / SDK2 / ROS algorithms]
 C[Odometry / DJI IMU / configured geometry] -->|YCL adapter| N
 N -->|Compact navigation snapshot| D[SDH]
 N -->|Motion request| S[SCH]
 N -->|Optional bounded diagnostic stream| V[Debug / storage / visualization]
```

Livox is the selected Mid-360L, nominally 100,000 points/s. Direct UDP input into SubS03 without relaying through SDH/SCH. Plan A uses host networking to simplify UDP; actual network, addresses, discovery, DDS and access are verified. Host networking shares the host network namespace, potentially including SocketCAN; do not treat it as access-rights isolation. Before operation, verify and ensure that unauthorized transmission to the propulsion interface is impossible, use minimal privileges, prohibit privileged mode and access to the Docker socket for navigation; specific technical arrangement OPEN.

| Channel | Content |
|---|---|
| Navigation Input | LiDAR points / IMU, within SubS03 |
| Navigation Context | Odometry, DJI IMU, wheel profile, geometry, consistent configuration |
| Navigation Output | Clearance, pose, orientation, velocity, quality, timestamps, validity, health; motion requests only to SCH |
| Navigation Debug | Separate bounded stream of clouds, maps and diagnostics as needed |

The container does not control propulsion directly. SCH and SDH do not depend on ROS API. Switching Plan A/B does not change the external contract. Illustrative message sizes: 100,000 × 32 B = 3.2 MB/s of software points; 256 B × 20 Hz = 5.12 kB/s of telemetry. This is an estimate, not a UDP measurement or an established format.

### B.3. Resources, SRM and load

Pi 5 has 4 physical CPU cores. Cores are not assigned to individual processes by default. At SubS03 (penultimate stage), collect an actual load profile of already integrated systems, then select affinity, CPU budget, RAM and queues. Use Docker cpuset/cpus/shares, systemd/cgroups and the standard scheduler as needed. Dynamic changes to the allowed CPU set and budget are permissible after testing; core rotation for wear is unnecessary. Shared cache/RAM/thermal budget are not isolated. A hard quota may cause throttling and worsen latency. Container CPU affinity does not reserve a core exclusively for that container or automatically restrict network IRQs.

Example (not an operational configuration): `cpuset: "1-3"`, `cpus: 1.0` gives an aggregate budget of roughly one core within the allowed set, not a dedicated core. Start with a static measured profile rather than dynamic automation.

SRM is a system-wide module, not a replacement for the Linux scheduler. Monitors per-core CPU, per-service CPU, RAM, temperature, frequencies, throttling, queues/latency; supports verified resource profiles and controlled limiting of noncritical streams. Candidate profiles: STANDBY, MANUAL, AUTO DRIVE, INSPECTION CAPTURE, DATA EXPORT, SERVICE, DEGRADED. These are examples of load profiles, not global robot states. Dynamic transitions only when benefits are demonstrated, with hysteresis, rate limits, safe bounds and logging. SRM does not override SSM prohibitions or authorize motion.

SubS03 monitoring: input/processed points/s, UDP losses, queue, p95/p99/max latency, data age, localization quality, CPU/RAM/thermal. Limit diagnostic streams first; do not silently lose critical measurements. On stale or signal lost, restrict dependent actions; on loss of navigation, prohibit autonomous motion. No new points ≠ no obstacles.

Preliminary maximum speed 0.8 m/s (not a verified safe limit): at 10 Hz travel is 80 mm, at 20 Hz 40 mm; 200 ms delay = 160 mm before braking starts. Rates of 10–20 Hz clearance, 5–10 Hz geometry/localization, 20 Hz output, 2–5 Hz debug are candidates only, determined from total reaction time and braking distance. Do not decimate protection data without validating the smallest detectable obstacle.

Verification: build and SDK/driver compatibility with Mid-360L, actual UDP/IMU, bridge, container failure, access rights, whole-system load during sensor integration, extended thermal test, comparison of one/multiple CPUs.

## 19.C — Native Middleware & YCL

### C.1. Stack and contracts

| Decision | Application |
|---|---|
| ZeroMQ | Main middleware for native programs |
| Unix Domain Sockets | Main local ZeroMQ transport (`ipc://`) |
| Protocol Buffers | Internal typed, versioned messages |
| JSON | Web API, settings, human-readable diagnostics |
| YCL | Common communication layer, not an arbiter or a separate mandatory service |
| Shared Memory | Only justified local high-speed interprocess streams |

Candidate installation packages: libzmq3-dev, cppzmq-dev, python3-zmq, protobuf-compiler and corresponding runtime. Verify on selected image and in container; do not mix C++ ABIs of different distributions, maintain compatibility at schema/protocol level. External Pi Zero nodes use USB Ethernet, not IPC/SHM across computers. Network transport arrangements and MCU protocols are agreed separately.

YCL standardizes message APIs, serialization, format validation, identification, timeouts, bounded queues, heartbeat, reconnect, statistics, versioning. A source identifier in payload is not authentication; connection permissions are checked. It does not grant authorization for physical actions.

| Channel | Semantics |
|---|---|
| CMD | Action requests to SCH |
| EXEC | Authorized commands to resource owner |
| STATE | Latest valid snapshots / updates |
| EVENT | System events and controlled recording of critical events |
| CONFIG | Versioned configuration and application confirmation |
| HEALTH | Heartbeat and diagnostics |

A separate high-priority software emergency path does not depend on the fullness of the normal queue. Do not confuse it with independent hardware protection. PUB/SUB for telemetry; ROUTER/DEALER and REQ/REP are request/response candidates. ZeroMQ does not guarantee every PUB/SUB delivery; a full snapshot on connection, sequence numbers, resync, controlled loss/overflow are required. Delivery/receipt ACK does not mean execution. Protective state must be persistent, not a one-off message. On SCH failure, local executors respond safely according to verified watchdogs.

### C.2. Shared Memory and bulk data

| Stream | Policy |
|---|---|
| LiDAR clouds | Within SubS03; standard ROS transport/intra-process first, SHM if justified |
| Inspection photos | Native buffers; SHM possible for interprocess transfer; direct file writing is permissible |
| Course video | Native pipeline, possible GStreamer shmsink/shmsrc between local processes if needed |
| NVMe | Linux filesystem, not Shared Memory as transport to disk |
| Pi Zero / tablet | USB Ethernet / Wi-Fi network protocols, not Shared Memory across computers |

One buffer owner, bounded memory, synchronization and lifetime, integrity, freshness, release on failure, independence of critical control from blocking. Old video frames may be dropped; loss of an inspection original must be logged as an error. Do not make SHM a second common middleware.

### C.3. Integration checks

When connecting services, verify: C++/Python exchange; one producer/multiple readers; simultaneous commands; emergency priority; overflow; slow subscriber; executor restart; SCH loss; snapshot resync; latency under load; container/host bridge; stale/repeated commands; unauthorized source. Specific limits, each channel pattern, reliable event strategy and wire contracts OPEN.

## 19.D — Programming Languages & Development Environment

| Component | Language / tools |
|---|---|
| SCH, SDH, SSM, SRM, YCL, Robot Logic | C++17 |
| Motion, Kinematics, Peripheral, YBMS, Navigation Adapter, System Monitor, YAS | C++17 |
| Camera Manager / Pi Zero nodes | Python + Picamera2 |
| Image Analysis, tools, export | Python; OpenCV/NumPy candidates |
| Web Backend | Python, FastAPI, Uvicorn, Pydantic; initially one process/worker |
| ESP32-S3 firmware | Mainly C, C++ if necessary, ESP-IDF / FreeRTOS |
| YBMS MCU | C/C++ anticipated; specific MCU and SDK OPEN |
| Operator HUD | TypeScript, HTML, CSS, SVG; source-maintained layout |

C++17 is the baseline standard, not a strict constraint on external libraries. GCC/G++, CMake, Ninja, GDB, GoogleTest, clang-format, clang-tidy, ASan/UBSan/TSan in suitable separate builds; do not promise support for every sanitizer on every architecture without verification. Debug / Sanitizer / Test / Release, CMake Presets, host/hardware/integration/regression tests. ESP-IDF version pinned when firmware development begins. System Picamera2/libcamera from a consistent environment, Python venv with access to system libraries as necessary. Controlled SDK/compiler/runtime/dependency versions; record licenses and provenance.

VS Code on Windows is the common IDE; Remote SSH for Pi 5 and Pi Zero (verify VS Code Server compatibility with selected images), build target Linux binaries in the corresponding environment, ESP-IDF on Windows / USB, ROS build in container. Separate windows for remote hosts. Graphical tools: GDB/VS Code, Git Graph, RViz2, PlotJuggler, Wireshark, SavvyCAN (candidate), Browser DevTools, GParted, System Monitor, Markdown/Mermaid. They need not all run on the Pi simultaneously; GUI is not required for operational services.

HUD: TypeScript/React/Vite, HTML/CSS/SVG, Lucide and custom SVG; ECharts as needed. Source-maintained layout, no runtime editor. One Store and one Web Backend, no direct hardware control. Verify iPad mini 5 / Galaxy Tab Active / desktop compatibility. [Web development handover](../../web/Developing.md).

### D.1. Git monorepo (preliminary structure)

```text
YORIK-A/
  docs/             # Architecture / requirements
  contracts/        # Protobuf / commands / state / events
  core/             # Main C++ application
  libraries/        # YCL / reusable modules
  services/         # Device and application services
  firmware/         # ESP32-S3 / YBMS
  camera_nodes/     # Pi Zero
  navigation/       # Docker / ROS / adapter
  web/              # Backend / HUD
  config/           # Versioned profiles
  tests/            # Unit / integration (as needed)
  tools/            # Developer tools
  deployment/       # systemd / install / update
```

One Git repository with independent builds, shared contracts directory and generation of C++/Python interfaces from schemas. Do not store photos, video, point clouds, large logs or OS images in Git. Sections/paths are provisional, exact versions and process structure OPEN.

### D.2. Development, Git and installation

Development takes place in VS Code. Source code, documentation, contracts, reference configurations and necessary scripts are in one YORIK-A Git repository with a remote on GitHub. Separate Pi 5, Pi Zero, ESP32-S3, navigation and Web HUD builds remain within this repository.

For Web HUD, build, dependency setup and execution happen directly on Pi 5 using existing VS Code Remote SSH. Windows is the editor/terminal and browser; no separate Node.js/npm/Python installation on Windows for HUD. Isolate Web Python environment and pin frontend project dependencies in a lockfile; do not replace other subsystem system libraries. Node/npm for build, not production runtime.

Workflow: change the necessary code → build using the selected SDK → verify the changed function and previously working dependent functions → make a commit with a clear description → push to GitHub. Before substantial changes, save a working baseline commit/tag. Record SDK, compiler, dependency, schema and configuration versions for reproducible builds. Installation and startup on Pi use Remote SSH and standard Linux/systemd facilities; MCU firmware is uploaded using standard ESP-IDF or corresponding SDK facilities. On failure, return to a known working commit and compatible configurations/firmware. A separate automated deployment system and CI/CD are not project requirements.

Git excludes secrets, operational logs, inspection images and data, SQLite contents, disk images and reproducible build directories. Inspection data and operational backups are stored separately according to section J.

### D.3. Checks during development

Testing follows the existing hardware chapter plans and integration sequence in chapter 18. Software checks in the relevant sections of this chapter specify what must be verified when connecting a real subsystem, rather than forming a separate testing infrastructure project. Normal builds, manual bench checks and small targeted tests as needed are sufficient to start development. No separate simulation environment, digital twin, universal device emulators or mandatory replay are developed. Missing hardware is marked unavailable; functionality requiring it is not considered verified. Priority is sequential integration, verification of safe behavior and absence of regressions in working functions.

## 19.E — Hardware Abstraction Layer & Device Services

### E.1. Four layers

| Layer | Responsibility |
|---|---|
| OS Driver | System interface to physical hardware |
| Device Adapter | Specific device protocol, formats, units, timing |
| HAL Interface | Stable contract for functions and results |
| Device Service | Lifecycle, readiness, authorized commands, telemetry, recovery |

Do not develop a kernel driver without necessity. Do not create a giant common class for all devices. Common lifecycle and diagnostics, specialized function interfaces. One owner per controlled resource; reading by another observer is allowed if safe. Normal commands only through SCH, local protective responses independent.

| Service (working names) | SubS | Interface / implementation |
|---|---|---|
| Motion Service | 01 | SocketCAN/MCP251xFD, DJI adapter, C++ |
| Power Service | 02 | YPS diagnostics, no automatic AUX switch, C++ |
| Battery Service | 02 | YBMS diagnostics via ESP32 UART gateway, C++ |
| Navigation Service | 03 | Livox SDK2/ROS adapter, Ethernet/IPC |
| Peripheral Service | 04 | ESP32-S3 UART, custom C++ / firmware protocol |
| PTZ Service | 04 | UART / STS3032-C036 / Waveshare SDK, C++ |
| Camera Service | 05 | CSI/libcamera/Picamera2 + 2 remote nodes, Python |
| Course Camera Service | 05 | UVC/V4L2 IADIY, language OPEN |
| Video Service | 05/06 | Separate pipeline, implementation OPEN |
| Operator Gateway | 06 | Web API / Wi-Fi, Python candidate |
| System Monitor | 07 | Linux thermal/hwmon/processes, C++ |
| Audio Service | 07/YAS | ALSA, C++ |
| Storage Service | 07 | NVMe/filesystem, language OPEN |
| Hardware Control Service | 07 | GPIO/Power interfaces, C++ |

14 logical modules ≠ 14 processes. Verify actual available DJI/servo/YBMS fields; a standard interface does not prove availability of specific measurements. E-STOP is one NC input on Pi; shutdown uses HUD or native Pi button. Independent hardware electrical protections are retained according to chapter 16.

### E.2. Hardware Capability Registry / Hardware Profile

Each adapter describes available functions and limitations. Distinguish Supported (physically supported), Available (technically available now), Permitted (SCH permits under current restrictions). HUD displays these flags, but SCH checks permissions itself. An unsupported function does not simulate success.

Versioned Hardware Profile stores the specific hardware configuration, adapter IDs, geometry, wheel profile, cameras, lighting zones and interfaces. YORIK-A example: 4 CM3 (2 CSI + 2 remote), 8 CCT zones, DJI S1 adapter, isolated ROS navigation, ALSA mono. After physical wheel replacement, the operator selects a verified profile through HUD; kinematics/odometry/diameter are recalculated, lateral movement for non-Mecanum is prohibited by SCH and the execution loop. Profile change must not occur while moving; the specific profile change transaction is defined during implementation. Do not assume safety logic remains unchanged after hardware changes: requalification is mandatory.

SI units: m, m/s, rad/s, A, V, °C, s/ms/ns according to contract. Axes, signs, coordinate frames and permitted ranges are specified explicitly; commands do not contain hardware-dependent CAN/PWM fields unnecessarily. Distinguish control profile and actually applied profile.

### E.3. Lifecycle, diagnostics and identity

Lifecycle candidates: UNINITIALIZED, INITIALIZING, READY, ACTIVE, DEGRADED, FAULT, SHUTTING_DOWN, OFFLINE. This is device/service state, not the global robot state machine. Exact transitions OPEN. Common contract: Initialize, Identify, GetCapabilities, SelfTest, ApplyCommand, GetState, GetHealth, EnterSafeState, Recover, Shutdown are working names, not finished APIs.

Common diagnostics: Device/Adapter ID, service/firmware version, lifecycle, connection, last update, validity, errors/timeouts/restarts, latency, restrictions. Subsystem-specific parameters are published if actually available. Unknown values are not replaced with zero.

Stable identification: USB serial/VID/PID/topology, libcamera ID + CSI port, Pi Zero Node ID, CAN interface mapping, UART physical port/stable name, servo ID, Livox serial/network, SSD UUID/PARTUUID, ESP/YBMS device ID and protocol version. Do not rely on arbitrary `/dev/video0`. An unknown actuator device receives no automatic authorization.

Separate SIMULATED/REPLAY modes, virtual robot model and dedicated simulation environment are not required. During debugging, use standard tools, ordinary test data as needed and real hardware on a protected bench. Test data are not published as actual measurements and do not authorize physical motion.

Failure/restart: identification, version check, acquisition of actual state, readiness, new commands only after authorization. No automatic restoration of prior motion. Camera loss restricts capture, LiDAR loss dependent navigation, DJI loss triggers protective response; exact physical stopping capability OPEN. YAS failure alone is not grounds for prohibiting propulsion.

### E.4. Implementation principle

HAL evolves in the order SubS01 → SubS07+YAS → SubS06 → SubS05 → SubS04 → SubS03 → SubS02. Do not design universal adapters for all possible hardware before starting the first motor. Specific interfaces, processes, formats and safe transitions are defined during implementation.

## 19.F — System Data Hub (SDH)

### F.1. Purpose and structure

Independent C++17 service, live state in RAM. One responsible producer per data group, many consumers. Does not calculate kinematics, pose, image quality, safety or permissions. Data Receiver → Registry/Validator → State Store → Snapshot Manager → Data Publisher. Receives measurements, calculation results, device/system state, health, applied configuration, events. Events differ from periodically published state. An active fault must not exist solely in a single event.

Data Registry: Data ID, namespace, owner, datatype, unit, update policy, freshness limit, validity semantics, access policy, schema version. Names such as `motion.velocity.x`, `navigation.clearance.front`, `system.cpu.temperature`, `safety.global.severity` are examples. Independent IMU and odometry sources are separated; fused pose has its own producer. Navigation pose must not be silently replaced by wheel odometry, only by an explicitly indicated fallback mode with validity.

| SubS | Preliminary data groups |
|---|---|
| 01 Propulsion | Requested/authorized/applied/measured speed, motor telemetry, encoders, DJI battery, DJI IMU, odometry, CAN health, wheel profile |
| 02 Autonomous Power | Battery A/B V/I/SoC/temp, YBMS channels/protections, YPS rails if available, power budget, estimated runtime, hot-swap |
| 03 Navigation | Clearance, pose, orientation, velocity, localization quality, LiDAR/processing health, readiness |
| 04 Peripheral Systems | 8 CCT zones, WW/CW PWM, ESP32 health, PTZ position/servo health, PTZ lighting |
| 05 Inspection & Vision | Camera state/settings, AF, capture status, image quality/metadata, video health, storage result |
| 06 Operator Interface | Connection, session, control lease, network health, HUD profile |
| 07 Central Computing + YAS | CPU/RAM/thermal/fan/NVMe, process health, SSM/SRM/YAS, robot state, E-STOP/POWER inputs |

Do not treat every field as physically available before verification. Do not replace unavailable values with zero. The state source has its own write permission; other consumers only read; SCH publishes only its target/authorization fields.

### F.2. Snapshots and versions

Immutable logically consistent snapshots, completely constructed and validated before publication. Internal C++ synchronization mechanism OPEN; interprocess snapshots are self-contained Protobuf messages. Device / Subsystem / Robot / Inspection Snapshots. Robot Snapshot does not imply simultaneous measurement of all physical quantities; each field/group retains its own timestamp, validity and provenance. When synchronization is required, define allowable skew; do not treat arbitrary aggregation as synchronized.

| Type | Owner |
|---|---|
| Requested | Request source |
| Authorized Target | SCH |
| Applied | Executor |
| Measured | Responsible feedback source |

For example, confirmed PWM 75% is not measured optical power. The last known value after link loss is not current confirmed state. Producer/SDH generation changes and sequence numbers reveal restarts and gaps; do not automatically carry validity across a restart.

### F.3. Validity, time and SIGNAL LOST

| Status | Semantics |
|---|---|
| VALID | Current data, passed validation |
| STALE | Permitted age exceeded |
| SIGNAL_LOST | Established loss of source connection |
| UNKNOWN | Actual state unknown |
| INVALID | Data failed validation |
| UNAVAILABLE | Parameter/function unavailable |
| UNINITIALIZED | First measurement not yet received |

Indicate data provenance (measurement or calculation source). Test values are not presented as real. Internal flags may coexist (e.g. connection loss and stale last-known), exact schema OPEN. Freshness is checked automatically against time even without new messages; a connection heartbeat does not refresh stale measurements. On connection loss, operator text **SIGNAL LOST**, not STALE / UNKNOWN; HUD icon color indication mandatory, colors/blinking/last-known display to be agreed in section 20. Do not confuse individual device status with global GREEN/YELLOW/RED/GREY SSM (section 16).

Timestamps: Measurement Time, Receive Time, Publication Time, UTC for calendar logs, monotonic for timeout/age on Pi 5. Do not subtract clocks of different devices without synchronization; account for transport delay and uncertainty. `CLOCK_MONOTONIC` is the baseline candidate for intervals on one host; exact clock domain, epoch/session and clock sync OPEN. System date changes do not affect timeouts. If age of physical measurement is unknown, do not present age since receipt as known measurement age.

Inspection Snapshot is tied to actual image acquisition, not completion of writing. Capture ID, Camera ID, capture time, robot pose/odometry, applied lighting, camera settings, validity, sources. Association requires time history/buffers or consistent capture context; method, accuracy and incomplete metadata policy OPEN.

### F.4. Publication and initial synchronization

| Data | Candidate SDH rate, not specification |
|---|---|
| Motion/odometry | 20–50 Hz |
| Navigation | 10–20 Hz |
| PTZ position | 5–10 Hz |
| Lighting | On change + 1–10 Hz |
| Battery | 1–5 Hz |
| CPU/RAM/thermal | 1 Hz |
| Storage health | 0.1–0.2 Hz |

**Actual Motion Registry 11:** wheel/velocity/IMU/encoder-pose groups publish at 10 Hz (300 ms freshness); DJI battery and diagnostic status at 1 Hz (3 s freshness). The preceding table is design guidance, not the current Motion cadence. The status diagnostic sample provides fresh SSM observations; review discrete on-change projection separately under TD-06/27 without weakening input or protection deadlines.

Acquisition, internal monitoring, SDH publication and HUD refresh may have different rates. Critical changes are published immediately and logged separately; the emergency protective path does not depend on the normal periodic queue. Numbers are not confirmed by sensors or testing.

Snapshot Request + ZeroMQ PUB/SUB: subscribe → request full snapshot → snapshot with version/generation → apply newer updates → detect gap/generation change/expiry → resync. Protocol must account for messages arriving during synchronization; do not assume instant subscription. A slow subscriber does not block SDH; bounded queues, latest-state policy, drop logging. Separate controlled delivery/recording for critical events; ACK and persistence policy OPEN.

### F.5. Separation of live state and storage

| Level | Location / owner |
|---|---|
| Live State | RAM / SDH |
| Telemetry History | NVMe / Logger |
| Mission Data | NVMe / Storage Service |

No photo originals, video frames, full point clouds, archives, commands or emergency requests through SDH. SDH does not wait for disk writes; slow writes appear in diagnostics. File layout, history DB, retention and critical event policy are described in section J. Active safety state and autonomous electrical protections do not depend on logging.

### F.6. Failure and monitoring

Reject invalid snapshot; absent source means invalid/stale/signal lost according to facts; overload means limiting noncritical streams; SDH restart means requesting fresh snapshots. Do not restore permissions from stored history. SDH loss restricts dependent operations; local Motion Service watchdog and hardware protection must not wait for SDH. An external observer checks availability of SDH itself.

Diagnostics: registered groups, active publishers/subscribers, messages/s, kB/s, invalid/sequence gaps/stale/overflows, latency (µs/ms), snapshot generation time, RAM MB, uptime s, restarts. Separate critical data loss metric. Exact counters and thresholds OPEN.

SDH Data Explorer is a read-only graphical tool to view Data ID, owner, value, unit, age, validity, provenance. Search/filter, diagnostics without creating a separate UI for each field. Data Registry is used by reusable source-built HUD components. Read permission does not imply write permission.

## 19.G — System Command Hub & Command Arbitration

### G.1. Purpose

SCH is the sole software point for accepting/authorizing normal control commands. A separate C++17 logical service with one owner of mutable control state is used. Robot Logic defines desired mission sequence, SSM protective restrictions, SDH current facts, SCH permitted targets/commands, Device Service execution and local watchdog. SCH does not build hardware packets, perform LiDAR calculations/capture, or block on disk writes or long operations. Independent hardware/local protections must not wait for SCH.

### G.2. Sources, authority and priority

| Source | Permitted scope (candidate) |
|---|---|
| Operator HUD / Web Backend | Authorized operator actions |
| Robot Logic | Mission execution requests |
| Navigation | Motion/stop proposals based on navigation results |
| SSM | Protective prohibitions, limits, emergency request |
| SRM | Load profile change requests |
| Power Management | Controlled shutdown request |
| Hardware Input | Software-accessible POWER/E-STOP events |
| Service Tools | Diagnostics when permitted by service mode |

A source does not arbitrarily choose its own priority; identification and permissions, current mode, lease, hardware capabilities, freshness of mandatory data and active restrictions are checked. The operator cannot override SSM with a normal command. Navigation has no direct access to propulsion. E-STOP hardware/local reaction has priority outside SCH.

| Class | Purpose |
|---|---|
| P0 Emergency | Emergency request, latched protective inhibit |
| P1 Protective | STOP, connection loss, speed restrictions |
| P2 Operational | Normal commands, equal rank within class |
| P3 Background | Noncritical export/service operations |

P0/P1 do not wait for the normal FIFO or depend on its fullness. Within P2, mode/lease permissions, resource conflicts and sequence determine arbitration; no fixed priority per source. STOP must not be cleared by the next old command. Protection has priority even during overload. Exact classes/source permissions, preemption, deadlines and reactions OPEN; P3 does not mean that completion of critical photo writes may be abandoned.

### G.3. Command types and processing

**Implemented manual Motion contract (31 December 2026):** the existing Control WSS and trusted Web adapter carry one normalized latest vector to typed SCH CMD and one Motion executor. 40 ms nominal input period; each validated Pi monotonic credit has an immutable 100 ms lifetime. Fresh input, native admission, output transmission and measured result are separate; no acknowledgement extends freshness and no retired gesture is replayed. SCH owns the boot-local revisioned user speed selection; Motion owns kinematics and direct local expiry/STOP; SSM is deny-only and supplies independent observation freshness, not the device's readiness. Distinct outcomes: ordinary expiry (protective zero, retain healthy transport, new gesture), degraded measured feedback (diagnostic/validity for MAN), actual transport/control failure (latched, explicit authorized reset with protective write evidence). Maintenance/program/physical protection retain independent evidence gates. See [current handover](../Build_Development/03_Propulsion/Developing.md).

| Type | Policy |
|---|---|
| Continuous motion setpoint | Latest valid value, sequence, short expiry, no replay after reconnect |
| Setpoint lighting/PTZ | Latest authorized target, coalescing only if permitted by contract |
| Discrete action (capture) | Bounded FIFO, unique operation ID; do not merge different actions |
| Long operation (mission) | Async execution, progress/result, controlled cancellation |
| Configuration | Validate, apply, confirm, publish revision; confirmation from affected services |
| STOP / emergency | Separate protective path, active persistent restriction; not one-off PUB/SUB |

Normal FIFO does not block the arbitration thread on overflow: reject/busy and diagnostics. Commands are checked on arrival and immediately before execution, including lease, epoch and expiry validity. Executors reject expired/revoked authorizations and locally observe protective limits. Do not issue accumulated commands after reconnect. On cancellation/timeout, do not consider physical action cancelled without confirmation. Exact priority channel mechanics OPEN.

### G.4. Command Registry and HUD interface

Equivalent of Data Registry for actions. Candidate fields: Command ID, target, typed params/units/ranges, allowed sources/modes, required capabilities, preconditions, priority class, execution policy, timeout, confirmation policy, schema version. Working examples: motion.set_velocity, motion.stop, motion.set_wheel_profile, lighting.set_zone, camera.capture, ptz.set_position, mission.start, system.shutdown. Names are not finished APIs.

Command Registry provides a permitted action catalogue to source-built HUD components. Data Registry is the catalogue of displayed parameters. A HUD element has separate command binding and data binding, e.g. a light button with actual PWM rather than local press variable. Backend and SCH always check permissions/types/mode; UI is not a protective loop. Mandatory control visibility is verified in the source-built HUD.

### G.5. Lifecycle, ACK and actual execution

```mermaid
flowchart TD
  R[RECEIVED] --> V[VALIDATING]
  V -->|denied| RJ[REJECTED]
  V -->|allowed| A[AUTHORIZED]
  A --> D[DISPATCHED]
  D --> X[EXECUTING]
  X --> C[COMPLETED]
  D --> T[TIMEOUT / outcome uncertain]
  X --> T
  X --> F[FAILED]
  X --> K[CANCELLED after confirmation]
```

Received/authorized/dispatched/accepted do not mean executed. Completion according to contract: applied output or verified measurement, distinguish them. Status, reason code, operation ID, progress, timestamps, requested/authorized/applied/measured are published through their respective SDH owners. Timeout may mean uncertain outcome: the command was executed but response lost. Do not blindly repeat a non-idempotent operation; reconcile by operation ID. Cancellation requested ≠ physically cancelled. Continuous setpoints are tracked by sequence/freshness, without a durable transaction log for every packet.

Proposed envelope: schema version, request ID, operation ID if needed, authenticated source/session, boot/generation, target, type, typed params, sequence, timestamp/expiry in defined clock domain, optional correlation ID. Priority derives server-side. Specific Protobuf OPEN.

A06.1: Control Reservation (180 s) is independent of the short Control Lease; it preserves only valid same-session priority, not execution permission. Safe automatic Inspector handback and new lease on fresh synchronized recovery per [CommandControl §03](../Build_Development/01_Operator_HUD/CommandControl.md). Independent protection and fresh commands remain mandatory.

### G.6. Control Lease, conflicts and locks

At any moment, one owner of normal propulsion control. Candidates: STANDBY — nobody; MANUAL — authorized session; AUTO — Robot Logic; SERVICE — authorized service tool; EMERGENCY — nobody. These are not final state names. Lease has expiry, renew/revoke, generation, new command after mode/owner change. Safety requests from authorized sources do not require normal lease. Terminal loss in MANUAL means revocation of permission and verified protective reaction; AUTO policy on terminal loss OPEN, until defined do not continue mission automatically. Transfer: revoke old owner → stop/confirm safe condition → authorize new owner → fresh command. STOP priority and hardware constraints are not overridden by lease transfer.

Different independent resources (lighting and PTZ, for example) may execute authorized operations concurrently, but operations on the same conflicting resource are coordinated. For capture sequence Robot Logic requests interdependent actions through SCH; stationary state, light/AF, write and confirmation before continuation are defined in Robot Logic. Do not hold a mutex while waiting for a device. Resource acquisition and cancellation/timeout must have clear bounds; exact locks/operation reservations OPEN.

### G.7. Protection, failure, restart

On protection activation, SCH immediately prohibits affected commands, invalidates conflicting authorizations and issues protective commands via priority path. SSM provides restrictions and reasons; SCH does not lift them itself. Protections may additionally act locally without SCH communication. On E-STOP retain available cameras, telemetry, logging and configurable minimum lighting only if safe according to section 16; stop motion/PTZ/inspection. Resetting E-STOP does not resume motion. Verify physical state/readiness, explicit reset, new lease/command. On SCH loss, executor watchdogs must place devices in the established safe state. DJI reaction and independent physical stop path OPEN: stopping cannot be promised merely because CAN STOP was sent.

On SCH startup, fail-closed for hazardous actions, new generation, no automatic recovery of previous motion targets. Check fresh SDH snapshots, SSM state, hardware, capabilities and necessary authorizations. SDH/SSM loss prohibits dependent actions; exact reactions per function. SCH availability is checked externally. POWER short software event via SCH if available; hardware cold-start and emergency long-press do not depend on SCH. Normal shutdown halts Linux; AUX remains powered until the operator disconnects it manually. Automatic AUX cutoff and hardware Shutdown ACK are excluded (see L.2–L.3).

### G.8. Checks and diagnostics

SCH publishes counters requests/authorized/rejected/expired/timeouts, queue fill/overflow, processing latency, execution latency, active operations, active lease, protective inhibit and reasons, restart/generation, last accepted command. Limit setpoint update log volume, do not silently lose critical events. During integration verify: MANUAL/AUTO conflict, FIFO overflow and P0/P1, expired setpoint, lost/duplicate ACK, capture timeout without repeated execution, cancellation, wheel profile change, SCH/SDH/SSM loss, reconnect, reboot/no motion, unauthorized command rejection, hardware E-STOP and watchdog on the bench. Concurrent video/write/navigation load. Measure end-to-end delay, worst observed latency and physical response, not only ACK.

## 19.H — Processes, Threads & Services

### H.1. Process boundaries

Hybrid multiprocess architecture: separate address spaces for critical, resource-intensive and independently recoverable components; combine small closely related modules only without impairing fault containment, ownership or access rights. A logical module is not necessarily a process; a Linux service may manage a group of processes, a container uses the host kernel. Vision/Web failure must not terminate Motion/SCH/SSM. Separate processes do not guarantee isolation from shared RAM, CPU or I/O exhaustion, kernel failure, power and dependencies.

| Working name | Composition | Boundary |
|---|---|---|
| yorik-sch | SCH | separate C++17 process |
| yorik-sdh | SDH | separate C++17 process |
| yorik-ssm | SSM | separate C++17 process |
| yorik-motion | DJI, kinematics, odometry | separate C++17 process |
| yorik-logic | Robot Logic | separate C++17 process |
| yorik-system | System Monitor, system telemetry | separate process |
| yorik-srm | SRM, resource management | separate process, restricted privileges |
| yorik-peripheral | ESP32-S3, lighting | separate process |
| yorik-ptz | STS3032-C036 | separate process, candidate |
| yorik-vision | Inspection cameras | independent group, Python/Picamera2 |
| yorik-video | Course camera/video stream | independent group |
| yorik-storage | Material writing/export | independent group, export limited separately |
| yorik-logger | History/events | separate process |
| yorik-web | Web Backend | separate process |
| yorik-yas | Audio | separate process |
| yorik-power | YPS/YBMS | independent group |
| yorik-navigation | Livox/ROS 2/algorithms | separate Docker container (Plan A) |

Two Pi Zero 2 W nodes have their own camera services; their local failure/restart is not equivalent to Pi 5 restart. Common YCL/Protobuf contracts, separate raw data pipelines. Implement gradually by SubS; do not create empty processes in advance. Names and counts are non-normative.

```mermaid
flowchart TD
  OS[systemd / cgroups / Linux scheduler] --> CTRL[SCH / SSM / Motion / Robot Logic]
  OS --> INFO[SDH / Monitor / SRM / Power]
  OS --> APP[Web / Vision / Video / Logger / Storage / YAS / Peripheral / PTZ]
  OS --> NAV[Docker: Navigation]
  CTRL <-->|YCL| INFO
  APP <-->|YCL| CTRL
  APP <-->|YCL| INFO
  NAV <-->|Navigation Adapter / YCL| INFO
  NAV -->|Requests via YCL| CTRL
  SAFE[Local watchdog / electrical protection] --> HW[Actuators]
  CTRL --> HW
```

### H.2. Threads and ownership

SCH: receiver, arbitration loop (sole owner of control state), dispatcher, result handler, diagnostics. SSM has its own health assessment loop and independent observer. Motion: CAN RX, control/kinematics, CAN TX, local watchdog, telemetry; one responsible TX owner, software protective reactions coordinated with it; autonomous electrical protections remain, independent hardware propulsion inhibition is not provided. SDH: receiver, state store, publisher, request handler, diagnostics. These are functional loops, not a requirement for a separate thread per function. Similar bounded event loops/worker pools for peripherals and cameras as implementation proceeds.

Rules: single writer, immutable snapshots, bounded queues, blocking I/O isolation, no busy waiting, controlled shutdown/join, explicit ownership, bounded worker pools, minimal critical sections, do not hold locks while waiting for I/O. ZeroMQ context may be shared among threads; ordinary ROUTER/DEALER/PUB/SUB and other non-thread-safe sockets have one owning thread; YCL does not assume universal socket thread safety. Internal queues and C++17 synchronization selected according to contract. Do not use SHM without a justified stream and ownership/lifetime protocol.

### H.3. System services and supervision

Native processes under systemd, common operational target (candidate name yorik.target); Docker lifecycle controlled by one consistent system, do not create competing endless systemd and Docker restart loops. GUI/login not required. Candidates Type=notify, READY=1, WatchdogSec, Restart=on-failure, StartLimitIntervalSec/StartLimitBurst, TimeoutStartSec/TimeoutStopSec. Actual parameters and boot/shutdown dependencies in separate section 19.L. Process readiness does not mean hardware readiness or authorize motion. After specifies order, does not replace functional readiness check. Heartbeat reflects real progress of critical loop, not merely a live auxiliary thread. systemd restart restores availability, not a safety guarantee. A local actuator watchdog is required within actual supported capabilities; independent hardware traction STOP is not provided. Verify actual traction response to Pi/CAN failure on a protected bench. On crash/restart, new generation, invalidation of data/lease, safe initial state, readiness/resync and explicit authorization; do not automatically restore motion, reset protections or old operations. On repeated failures, limit restarts, record fault and leave dependent functions prohibited.

### H.4. CPU/RAM/I/O and SRM

Linux scheduler by default, no mandatory hard affinity or realtime policy. Load classes (not P0–P3 command classes): control/SSM/motion, information/system, mission/peripherals, bulk/vision/navigation/export, debug. Priority loops must maintain confirmed timing budgets under full load. SDH is necessary for control loops; do not classify as noncritical. SRM applies only measured verified profiles; systemd slices/cgroups v2 and Docker resource controls. CPUWeight is relative share under contention, AllowedCPUs allowed cores, CPUQuota time limit with possible throttling. MemoryHigh is pressure/reclaim threshold, MemoryMax hard limit with OOM risk; I/O limits and TasksMax as needed. Do not apply arbitrary limits to control processes or safe writes. Profiles do not replace end-to-end delay measurements. Do not enable SCHED_FIFO/RR or PREEMPT_RT without necessity, priority analysis and verification. Linux scheduling does not guarantee local protective response.

At each SubS stage record baseline, per-core/per-process CPU, RAM/RSS, cgroup memory, IO latency/throughput, CPU throttling, pressure/queue, temperature/frequency, latency percentiles and maxima, watchdog errors. Before SubS03 measure operating system, select container resources; compare normal scheduler, CPU affinity and budgets on identical scenarios. On overload first limit debug, export and noncritical streams; do not abandon mandatory inspection photo writing; prohibit dependent actions if required data are unavailable. Dynamic changes only after testing, with hysteresis/rollback and logging, initially at safe stop. SRM does not override SCH/SSM restrictions.

### H.5. Permissions and fault containment

Separate system accounts/groups by access boundaries, least privilege, do not run all processes as root. Only assigned owner opens devices; Unix socket permissions, peer identity/ACL, restricted directories and write permissions. Web/Navigation/Logger must not transmit actuator commands directly. Host networking does not guarantee SocketCAN prohibition; separate enforcement mechanism OPEN and verified by negative tests. SRM does not receive unrestricted Docker socket/root by default; privileged operations through restricted interface/policy (implementation OPEN). Systemd sandbox options selected according to actual SDK requirements; access prohibitions must not break cameras/ALSA/CAN. Test actual permissions, not just configuration.

### H.6. Testing and observability

Verify during integration:

- Independent startup without GUI and user session.
- Crash/kill/hang of Vision/Web: control processes remain operational.
- Loss of SCH/SDH/SSM: dependent operations inhibited; local protection.
- Restart/lease generation/resync: no automatic motion.
- Queue overflow, slow consumer, stuck worker, bounded memory.
- CPU/RAM/I/O saturation, timing under video/capture/export/navigation load.
- Restart loop/rate limit, watchdog detects lack of actual progress.
- Permissions check: unauthorized process cannot control propulsion.
- Controlled shutdown/join, preservation of confirmed results.
- Baseline and comparison of resource profiles, no regression.

Collect process uptime/restarts, CPU/RAM, thread count, queues, deadlines, health/freshness, observed latency and reasons, cgroup/thermal/IO metrics. Propulsion tests only under protective conditions of sections 16/18. Numerical tolerances, exact process/thread layout, affinity, priorities, systemd units, sandbox, watchdog intervals and startup policy remain OPEN.

## 19.I — Communication Protocols & API

### I.1. Interface and ownership map

| Connection | Physical/system transport | Application protocol / owner |
|---|---|---|
| Pi 5 ↔ DJI Motion Controller | CAN / SocketCAN | DJI protocol / Motion Service |
| Pi 5 ↔ ESP32-S3 | UART | Custom binary protocol / Peripheral Service |
| Pi 5 ↔ STS3032-C036 | UART via Bus Servo Adapter A | Standard servo protocol / PTZ Service |
| Matek ↔ YBMS MCU | CAN | DroneCAN / YBMS MCU |
| Makita ↔ YBMS MCU | DATA / ENABLE | Makita diagnostic protocol / YBMS MCU |
| YBMS ↔ ESP32-S3 ↔ Pi | UART2 3.3 V / existing UART | YBMS diagnostic protocol, CRC; Battery Service |
| Pi 5 ↔ 2 local CM3 | CSI | libcamera/Picamera2 / Camera Service |
| Pi 5 ↔ 2 Pi Zero 2 W | USB Gadget Ethernet | Camera Node API / Camera Service and corresponding node |
| Pi 5 ↔ IADIY PTZ camera | USB / UVC | V4L2 / Course Camera Service |
| Livox ↔ SubS03 | Ethernet / UDP | Livox SDK2 / ROS Driver 2 / Navigation |
| SubS03 ↔ host | Local IPC | Navigation Adapter / YCL / Protobuf |
| Native services | Unix Domain Sockets | ZeroMQ / Protobuf / YCL |
| Pi 5 ↔ HUD | Wi-Fi | HTTPS / WSS + JSON, candidate APIs below |
| Pi 5 ↔ HUD video | Wi-Fi | Separate browser-compatible video transport, selection OPEN |
| Pi 5 ↔ PC / Server | USB3 Hub → Gigabit Ethernet | Export Service; local rsync candidate, server HTTPS API |
| Pi 5 ↔ external storage | USB3 Hub → SSD | Fallback file and manifest export |
| E-STOP / POWER | Hardware contacts / GPIO / Pi power interface | Protection and accessible software events; not a network protocol |

Do not replace manufacturer protocols with a unified YCL packet. Device Adapter translates physical wire format into canonical application contract. Preserve raw codes and provenance for diagnostics; do not duplicate ownership. Exact CAN bitrates/IDs, UART pins/baud, network addresses, YBMS UART frames and electrical diagrams TBD; do not change hardware architecture.

```mermaid
flowchart LR
  HUD[Operator HUD] <-->|HTTPS / WSS JSON| WEB[Web Backend]
  HUD <-->|Video separately| VID[Video Service]
  WEB <-->|YCL| CORE[SCH / SDH / SSM / Logic]
  CORE <-->|YCL| DEV[Device Services / HAL]
  DEV <-->|SocketCAN / DJI| DJI[DJI]
  DEV <-->|UART / own protocol| ESP[ESP32-S3]
  DEV <-->|UART / servo protocol| PTZ[STS3032-C036]
  DEV <-->|USB Ethernet / Camera API| CAM[Pi Zero nodes]
  ESP <-->|UART2 3.3 V| BAT[YBMS MCU]
  DEV <-->|YCL / compact results| NAV[Navigation container]
  LIDAR[Livox] -->|Ethernet UDP| NAV
  CAM -->|Original images separately| SSD[Storage Service / NVMe]
```

### I.2. YCL endpoints and contracts

| Channel | Candidate pattern | Semantics |
|---|---|---|
| CMD | ROUTER/DEALER | Asynchronous request to SCH and result correlation |
| EXEC | ROUTER/DEALER | Authorized command to resource owner, ACK and actual result |
| STATE | PUB/SUB + snapshot request | Latest valid snapshots, resync after gap/restart |
| EVENT | PUB/SUB; separate acknowledged critical event path | Normal notifications best effort; persistently record critical events, retry in controlled manner |
| CONFIG | Request/reply | Check revision, apply/reject, confirm actual configuration |
| HEALTH | Heartbeat / snapshots | Freshness, progress, signal loss |
| EMERGENCY | Separate endpoint/queue | Priority software path for protective requests to SCH; not a substitute for hardware stopping |

Working envelope: protocol/schema version, message type, source/target (where applicable), source generation/session, sequence, request/operation ID, timestamp + clock domain, validity/deadline/TTL where applicable, typed payload. Source ID in payload is not authentication. Not all fields are needed for every type; requirements defined by contract. Protobuf message boundaries are provided by ZeroMQ; additional framing for local IPC is unnecessary. Message size and queue are bounded at YCL/transport level; HWM is not an exact byte limit guarantee, separate memory budget required. Separate channels/sockets and backpressure control; socket send does not equal delivery. Do not rely on PUB/SUB for the sole emergency message. Emergency inhibit is retained and independently checked.

Working location of IPC endpoints: restricted runtime directory (e.g. /run/yorik), owner/service accounts, filesystem permissions and peer/authorization checks by selected mechanism. Container gets only necessary IPC endpoint/directory, no common access to actuator endpoints. Host networking does not automatically restrict SocketCAN; actual enforcement OPEN. Endpoint names, patterns and exact queue sizes refined through testing.

### I.3. Command, acknowledgment and reconnect semantics

Distinguish transport reception, SCH authorization, executor acceptance, APPLIED/COMPLETED and MEASURED (if feedback exists). REJECTED/FAILED/TIMEOUT/CANCELLED are distinct results. Timeout does not prove absence of action. A discrete operation has operation ID, deduplication within specified window/generation, result query on uncertainty. On restart check actual result using log/device; do not promise exactly-once for physical action without confirmed implementation. Idempotent set commands may be repeated only with current authorization. Motion latest-value, deadline, lease/generation, no replay of old setpoints. On FIFO overflow explicit rejection; STATE uses latest valid snapshot; video drops old frames; inspection originals explicit error, not silent drop. On connection loss SIGNAL_LOST, separate from STALE/UNKNOWN. Reconnect: identification, version check, new generation/lease, snapshot resync, explicit authorization to operate; no automatic motion. Monotonic timers are local, TTL/age from remote device requires established time model; receiving a new packet does not refresh an old measurement.

### I.4. UART Pi 5 ↔ ESP32-S3

A compact custom framed binary protocol is proposed, not mandatory ZeroMQ/Protobuf on MCU. Possible fields: protocol version, message type, sequence/request ID, payload length, payload, CRC; candidate framing COBS + 0x00 delimiter, CRC-32C with exact parameter set and golden vectors during implementation. Check max length before memory allocation, explicitly define byte order/units/scaling, parser with bounded buffers, resync after interrupted/corrupt frame; reject unknown type/version. Do not transmit native C struct with padding directly. CRC protects against accidental errors, not authentication. ESP-IDF UART driver records frame/parity/buffer errors. Both ends monitor timeout/heartbeat and sequence; commands and applied state separate. On Pi loss, peripherals enter agreed safe state; do not assume all lighting must switch off (see emergency lighting).

Electrical: 3.3 V logic TX/RX, crossed TX/RX, common reference GND; do not connect 5 V TTL, RS-232 or power voltages to GPIO, verify pinmux, back-powering and interference. For long/noisy connection assess differential interface as separate hardware option, do not introduce now. 8N1 candidate, baud rate OPEN. Calculation for 8N1: 115200 baud / 10 = 11520 B/s theoretical; 460800 / 10 = 46080 B/s; framing/CRC/overhead reduce useful throughput. Rates, maximum frame, ACK, timeout, CRC/framing finalized after traffic budget and bench tests. YBMS uses separate bidirectional ESP32-S3 UART2 (GPIO47/48 candidates, 3.3 V, preliminary 115200 bit/s 8N1 and CRC); frame format and timeouts defined during implementation, format may be reused if compatible.

### I.5. CAN, PTZ and manufacturer protocols

DJI: native application protocol over CAN, known commands/telemetry verified against reference and bench; CAN FD HAT does not imply use of FD frames on original DJI bus. SocketCAN filters/error frames/bus-off counters, one control TX owner. Bitrate, IDs, periods, watchdog response and guaranteed physical stopping capability OPEN. CAN ACK does not equal device execution. DroneCAN within YBMS uses verified multiframe transfer implementation; do not mix DJI and DroneCAN CAN packets without verifying bus topology. STS3032-C036: standard servo IDs, baud, framing/checksum and SDK responses; one bus owner, timeout, verify actual position; do not replace vendor protocol with custom one. LiDAR: UDP directly into Navigation container, host kernel, no raw transfer through YCL/SDH; loss/delay counters; only compact navigation results to SDH, requests to SCH, odometry/IMU context into SubS03. Do not claim all points delivered or absence of points means absence of obstacles.

### I.6. Camera Node API

Two Pi Zero 2 W are independent network nodes with unique node/camera IDs and generation. Candidate: TCP over USB Gadget Ethernet, HTTP(S)/JSON control API (simple Python access, possible YCL/Protobuf alternative), separate file transfer via HTTP(S) or another verified transport. Choose one option for both nodes after measurements, do not install ROS. Camera Service on Pi 5 remains sole normal owner of requests to nodes, accepts SCH commands. Operations: identify/capabilities/health, configure, AF + capture, status/result, retrieve file, acknowledgement of verified storage. Capture ID + camera ID + metadata; long-running capture is asynchronous. AF before every inspection frame according to requirements; lack of confirmed AF result is not treated as success. Original files transfer separately, temporary file on Pi 5, size/hash verification (SHA-256 candidate), atomic publish/rename within same filesystem; successful write acknowledged only after selected durability level (fsync policy OPEN). Do not delete original on node until confirmed storage; bounded local spool, explicit error when full, reconcile after restart, no duplicate silent capture. Do not transfer originals through SDH. Remote clocks separate: measured capture timestamp, offset/uncertainty/clock sync strategy OPEN, association of Inspection Snapshot with frame.

### I.7. Operator Web API and video

HTTPS + JSON REST-style API proposed for discovery/capabilities/config/mission requests/status; WSS (WebSocket) for live telemetry/events/control requests; separate video session. Web Backend checks session, role/lease, permitted size and schema, routes actions to SCH, receives results and SDH snapshots. Motion commands latest-value, monotonic expiry on Pi 5, new sessions/lease on reconnect, application-level deadman/heartbeat; browser closing/disconnection is not a reliable stopping signal. Do not send joystick setpoints as a queue of HTTP requests. Separate bounded control and telemetry paths (separate sockets if justified), telemetry coalescing, rate limits, explicit resync. Browser WebSocket does not provide full receive backpressure: limit and aggregate server-side. Working candidate endpoints: GET /api/v1/capabilities, GET /api/v1/data, GET /api/v1/commands, POST /api/v1/requests, GET /api/v1/requests/{id}, WSS /ws/v1/state and /ws/v1/control. Not a finished API. No actions through GET. HTTP 2xx/WS delivery does not mean physical execution. Sessions and exclusive control authority, local authentication without internet; verify HTTPS/WSS and offline certificate trust on iPad/Android/desktop, do not disable certificate validation as normal solution. Wi-Fi WPA2/WPA3 per compatibility, ACL/firewall, no public exposure, local IP plan OPEN. Video separate: WebRTC candidate for low latency, MJPEG candidate for simple dev fallback, codec/UVC output/browser compatibility/CPU/latency tests OPEN. Video frame data not through JSON/SDH; reduction of quality/rate or disabling debug stream under load must not block control.

### I.8. Versioning, control and testing

Unified Communication Interface Register / ICD: interface ID, endpoints/device owners, transport, electrical levels or network settings, message schema/versions, units/coordinate frames/clock domain, direction, expected/max traffic, max frame/queue, update rate/deadline/timeout/retry, authorization, error response, readiness/recovery and test reference. Document in contracts/ and corresponding firmware/device documents; distinguish protocol version and firmware/build. Protobuf: do not reuse numbers of removed fields/enum; reserved numbers/names, optional presence where needed, unknown enum/command fail closed, additive evolution and compatibility tests; breaking change requires new contract version and explicit migration. Do not replace absent measurements with zero. Wire format compatible does not imply semantic compatibility. Verify C++/Python/container builds and runtime versions; browser JSON large integer IDs use strings where necessary. No secrets/keys in source or logs. Network isolation/authorization enforcement OPEN; test negative scenarios.

Verify during integration:

- C++/Python/ROS adapter schema roundtrip, versions, unknown fields/enums.
- UART golden vectors, corruption, split/merged frames, oversize, resync, baud/EMI.
- CAN IDs/bitrate, bus-off, response loss and local safe behavior on protected stand.
- Duplicate, expired, reordered command; lost ACK; reconciliation; no automatic motion.
- Queue saturation, telemetry/video load, emergency path latency, bounded memory.
- Restart/disconnect/reconnect of MCU/node/host; new generation, lease and snapshots.
- Camera capture ID, AF, transfer interruption, hash/size mismatch, disk full, storage confirmation.
- Web session/lease, non-owner/unauthorized commands, malformed input, TLS offline.
- iPad/Android/desktop video and telemetry compatibility, end-to-end delay under load.
- Navigation container raw stream remains separate; compact IPC; forbidden actuator access.
- Remote clock/reset/wrap and stale samples; capture metadata alignment.
- Interface traffic/error counters and recovery, regression per SubS.

## 19.J — Storage, Logging & Mission Data

Apply §03 V05.A. Working DNG, AF per exposure, capture-time telemetry and server stitching. Verify writes, recovery and power loss on target SSD.

### J.1. Purpose and storage structure

NVMe 1 TB TLC is primary storage for OS, applications and operational data. Pi 5 microSD is recovery, not normal mission archive. Nominal 1 TB = 10^12 B ≈ 931.3 GiB before partitioning and overhead. Standard Raspberry Pi OS image boot partition, separate ext4 root and data; root target 100 GB, remainder data after boot/service overhead; final layout after measuring OS Full, Docker layers/images, SDK, builds and checking 03_Storage.md. Do not format/repartition existing SSD without backup and separate decision. Partitions on one SSD are not independent media or backup. Data mount by UUID, check expected mount/write availability before storage startup; absent mount must not allow unnoticed mission writes into root. Separate quotas/limits for logs, Docker, temporary files and debug. Monitor root and data independently.

| Category | Storage / policy |
|---|---|
| OS / runtime / Docker | Root, reproducible versions, controlled cleanup |
| Application / config | Installed release and configuration version, no operational data sources in Git |
| Live state | RAM / SDH; do not write every snapshot to disk |
| Mission originals / metadata | Data, immutable original files after commit; automatic deletion prohibited |
| Mission history / events | Data, individual mission history and references to frames |
| System logs / critical events | journald and separate structured event log; volume limits, explicit loss status |
| Debug streams | Optional, bounded by time/size; off by default for raw LiDAR/video recording |
| Temporary / export staging | Bounded buffer, recovery-aware cleanup; do not delete sole unconfirmed original |

Example logical layout (paths are not APIs):

```text
/etc/yorik/                       # configuration / separate secrets with ACL
/opt/yorik/                       # installed versions
/var/lib/yorik/                   # service state, bounded volume
/var/log/journal/                 # system logs (limit)
/srv/yorik-data/                   # separate data mount
  catalogue.sqlite3    # mission catalogue
  missions/<mission_id>/
    mission.json                  # schema version, object/session/platform
    captures/<point_id>/<camera_id>/<readable_filename>.jpg
    captures/<point_id>/<camera_id>/<readable_filename>.json
    history/telemetry.sqlite3      # candidate format
    manifest.json                 # final or explicitly interim manifest
  diagnostics/
  staging/
  exports/
```

Paths are generated from validated IDs, not arbitrary user paths. IDs are unique independently of UTC/clock reset; readable names may supplement IDs. Separate logical roles of Storage Service, Logger, Export Service and local camera buffers; physical process map according to 19.H. Storage Service owns original commit, index/manifest and deletion; Logger owns history; SDH does not block on disk operations. Transfer references/status through YCL, not photo contents.

### J.2. Inspection material model

Hierarchy: Inspection/Mission ID → Capture Point ID → Camera ID → Frame ID; Capture/Operation ID for deduplication, attempt ID for repeated actual capture. Commit four CM3 working DNGs per normal point under §03 V05.A, PTZ still/video according to selected mode. Do not assume UVC has a confirmed still/RAW API. Planned camera set defined by profile; incomplete set explicitly INCOMPLETE, not a successful point. Do not overwrite existing original on repeat capture; frame selection and repeat reason separate. Derived thumbnails/panoramas do not replace original. Stitching outside robot. Do not treat point number as coordinate; store actual available telemetry.

| Metadata | Content |
|---|---|
| Identity | Mission/point/camera/frame/operation IDs, attempt, schema |
| Time | Actual capture time, source clock, UTC if valid, host monotonic mapping/uncertainty |
| Position | Odometry, pose/orientation if valid, frames/units, timestamp and validity |
| Camera | AF result, exposure, gain, white balance, lens position when available; calibration ID |
| Light | Applied CCT/brightness/PWM for relevant zones, validity; not measured light power unless sensor exists |
| System | Relevant health/restrictions, application/firmware/hardware/config versions, wheel profile |
| File | Relative path, encoding, byte count, SHA-256, commit status |

Capture-time snapshots/history must correspond to exposure, not transfer/SSD write. Preserve original camera metadata/EXIF where available; JSON sidecar portable to external server and readable without DB. Missing data marked UNAVAILABLE/STALE etc; no fabricated pose. Mission manifest contains expected and actual frame set, statuses, paths, checksums, relevant metadata/schema references, completeness, end reason. Preserve explicit partial/interrupted missions, don't relabel them completed. Active mission index can change; final manifest versioned on explicit changes, originals immutable.

### J.3. Reliable commit, local camera spool and recovery

```mermaid
flowchart TD
  C[Capture with unique ID and metadata] --> S[Camera local pending copy]
  S --> T[Transfer / write to staging on target filesystem]
  T --> V[Verify size and SHA-256]
  V --> F[Sync files and publish without overwriting]
  F --> D[Sync directories and commit index]
  D --> A[Durable storage ACK]
  A --> R[Remote spool cleanup permitted]
  V -->|Mismatch / interruption| X[Keep source; retry same ID]
  F -->|I/O error| X
  D -->|Crash / uncertainty| Q[Reconcile files, metadata and catalog]
```

Storage ACK only after image AND associated metadata verified and committed: staged files on same target FS, checked writes/close/fsync, publish via atomic rename or equivalent no-clobber method, fsync affected directories, commit durable catalog transaction. Atomic rename is not durable commit by itself; individual file and DB operations are not one atomic transaction. Use explicit pending/committed states and recovery reconciliation; interrupted steps never return success. On duplicate same ID and matching bytes/metadata return verified existing result, conflict quarantine/error instead of overwrite. Hash computed from source and checked against received bytes, not just generated after receipt. Local CSI uses same commit contract, without unnecessary IPC. No guaranteed exactly-once capture or lossless storage if power fails before commit. SSD flush semantics, filesystem/mount options, controller and device power-loss behavior must be qualified; consumer TLC is not assumed to have PLP. Ext4 journal protects consistency, not all unsynced data.

Remote Pi Zero: Plan A candidate persistent bounded spool on its existing microSD (prefer suitable endurance and measure writes), Plan B RAM spool only if explicitly acceptable risk of lost pending image on node reset/power loss. Keep original and metadata until Pi 5 Storage ACK, including after link interruption; recover pending items after boot for persistent spool. No silent overwrite on full spool; backpressure and stop further captures. Do not remove pending data until acknowledged. Actual medium/capacity/write rate still OPEN per 05; local spool not backup after its cleanup. On startup scan incomplete files, verify hashes/index and reconcile orphan files/missing references, keep uncertain items for operator review; no automatic deletion of unconfirmed originals. Fault tests on sacrificial storage/bench, not live mission data.

### J.4. Catalog and telemetry history

SQLite serves as embedded local catalog and structured mission/event history; no separate database server. Originals remain files, not BLOBs by default. Storage/index writer and Logger have clear ownership, separate DBs/queues where justified. WAL candidate for concurrent reads on local filesystem; synchronous=FULL candidate for important commits, batch lower-priority sampled history as allowed by loss budget. WAL NORMAL may lose last commits after power failure; WAL files are part of database state, use SQLite backup API/consistent snapshot for export and backup, not copy live main file alone. Checkpoint/rotation and DB integrity/recovery test; do not hold long reader transactions causing unbounded WAL. Exact schema, versions, retention, batches, timing, power-loss guarantee OPEN. Portable mission exports include JSON manifest/metadata and machine-readable telemetry (CSV/JSONL or SQLite, final format agreed with server); preserve units/schema/validity and sequence/clock domain.
TABLET originals (identification photos) are registered together with CAM01–CAM05. Stable asset ID, source/category, SHA-256, draft→mission link; shared turbine photos may be referenced by multiple missions without duplication. Storage Wind Farm → Turbine → Blade → Mission; SQLite retains relationships. Explicitly mark missing data in manifest. Unified export of all sources via Ethernet/SSD/Wi-Fi; repeat export transfers missing/new materials with SHA-256 and completeness verification. Deletion only on separate explicit command after SERVER_VERIFIED of current manifest; shared photos protected from deletion while dependent unexported missions exist. Metadata/SQLite/history/receipts retained throughout robot service life.

| Stream | Policy |
|---|---|
| SDH live snapshots | Latest only; no disk dependency |
| Mission telemetry | Selected groups at appropriate rate and on changes; sufficient for capture-time association; bounded time history |
| Critical events | Separate structured record + confirmation/retry, dedup event ID; active faults remain in runtime state; no blocking STOP on disk |
| Operational events | Command IDs, source, decisions, outcome, mode/lease changes, configuration revisions and mission events |
| System diagnostics | journald service stdout/stderr with size/rate/retention limits; avoid verbose logs in normal operation |
| Debug | On demand, time/size-limited; explicit lost samples/overflow |

Logger queues bounded; critical events separate from bulk telemetry, preallocated/reserved capacity considered, loss counters and degraded log state. If disk unavailable, no false durable ACK, retain bounded RAM where possible; actual protection does not depend on logging. Record source, boot/session ID, UTC if valid, monotonic timestamp, event ID/severity/code, context; secrets excluded. Critical events are not guaranteed durable through SSD failure or abrupt power loss before commit. Retention for system logs/debug independent of mission originals; auto-delete only expendable data permitted by retention policy, not unexported mission materials. Diagnostic recording of continuous video/raw cloud off by default; operator enables bounded capture if needed.

D02.A.07 separates acquisition, SDH publication, HUD delivery and logging per Data ID. Combine periodic, change, delta and event rules with min/max intervals or disable ordinary history. Motion history uses 1 Hz while moving plus stops. Record final servo positions, changes of validity, faults and capture-time metadata independently. This rate does not govern control, navigation or protection. Self-contained high-frequency incident recording deferred; retain ordinary bounded logs and events. See [logging and test budgets](../Build_Development/01_Operator_HUD/Overview.md).

### J.5. Capacity, free space and load policy

Capacity estimate in decimal units: 4 cameras × stops × mean bytes/frame, add optional RAW/video/cloud, metadata/history, staging/exports and filesystem overhead. Example 100 stops × 4 × 6 MB = 2.4 GB JPEG; 4 × 25 MB RAW × 100 = 10 GB additional if enabled. For 25 min, video 8 Mbit/s ≈1.5 GB; diagnostic cloud at 100k points/s × 32 B ≈4.8 GB. All assumed sizes/bitrates not measurements or camera format guarantees. Measure real size distribution and peak write/transfer/sync latency under combined load; estimate remaining capture sets from free usable bytes less reserve, expected worst-case set size and temporary overhead. Do not impose fixed shooting spacing/mission length here. SSD health, temperature, wear indicators, available capacity, write errors/latency, mount read-only state, root/data free bytes/inodes, spool/queue sizes monitored; SMART/NVMe health through tools where supported, not invented telemetry.

Storage status levels: NORMAL / LOW_SPACE / STORAGE_CRITICAL / STORAGE_FAULT (names and thresholds TBD). Before new mission check capacity; before each capture reserve budget for full set+metadata, pending transfers, index/journal and safe stop. Use free bytes available to service, not nominal capacity. On low space notify operator, restrict optional debug/export staging; on insufficient budget refuse new captures/mission continuation, preserve pending files and safe return/recovery functions according to Robot Logic; no automatic original deletion. Separate root safety headroom, log limits, monitoring; prevent storage overload starving motion/SSM. Candidate threshold 10% data free as early warning only, hard admission by actual reserve and workload; exact thresholds OPEN. No automatic shutdown or movement solely on this proposal. Trim/SSD maintenance and thermal/wear policy validated; avoid discarding mission data to extend SSD life.

### J.6. Export, backup and deletion

Export only explicit operator request / authorized policy through SCH and Storage/Export Service, no internet dependency; target external PC or company server (not operator tablet mandatory). Provide mission manifest, full originals + sidecars, calibration references, mission history and completeness/errors; preserve folder hierarchy. Package format directory or archive (ZIP/other candidate), avoid needless JPEG recompression and full-size duplicate staging if streaming export possible. Per-file size/hash verification and resumable/idempotent transfer, bounded resources under SRM. Export is COMPLETE/VERIFIED only with confirmed receiver-side manifest/hash verification and completion of agreed durable save, not merely HTTP success or local archive creation. Retain originals on robot. Delete local original files (retain archive/index/metadata per J.8) only explicit authorized operator action after verified export, with confirmation and audit; no overwrite/auto purge of originals; incomplete export cannot authorize deletion. Exact receiving API, server workflow, backup retention and deletion confirmation OPEN. A second partition/SSD cache or microSD recovery image is not independent backup of mission files. Recovery media and offline application/config/OS backup stored externally, restore tested. Backup/export of SQLite via consistent snapshot; no copying live database alone.

### J.7. Diagnostics and qualification

Storage/Logger publish compact SDH snapshots: root/data free bytes/inodes, mission/spool/staging bytes, estimated remaining capture sets, last write/export/commit, pending items, CRC/hash failures, IO/ENOSPC/read-only errors, write/fsync and export latency, log drop counts and event persistence state, SSD health/temperature when exposed. HUD can show capacity and mission progress, export verification and SIGNAL LOST/STALE for unavailable sources; final layout deferred. Storage fault restrictions issued by SSM/SCH; never gate safety response on logger.

Integration checks: Mount identity and failure; root cannot receive mission writes when data absent; Complete 4-camera set and capture-time metadata, missing/incomplete set reported; Interrupted remote transfer, duplicate/conflicting IDs, no loss/re-capture on lost ACK; Hash mismatch, disk full, short write, failed sync, read-only filesystem; Kill/restart at each commit stage; orphan/missing index reconciliation; Controlled power-cut qualification with sacrificial media; committed/pending result classification; Persistent spool recovery, capacity/backpressure, no unconfirmed deletion; Logger overload, journal rotation, critical event persistence/loss counters; Concurrent capture/video/navigation/SSD writes, worst-case latency and control deadlines; Interrupted export, receiver hash verification, no deletion before explicit authorization; External backup/restore and SQLite consistent export, mission integrity; Capacity estimates, reserved headroom, SMART availability and storage restrictions.

### J.8. Inspection Completion, persistent Inspection Archive and High-Speed Data Export

#### J.8.1. Inspection Completion

Manifest is used not only by the server but by local logic/HUD to identify missing, corrupt and quality-rejected frames. Distinguish missing file, unsuccessful AF, quality rejection and incomplete transfer: if original exists in remote spool, restore it first rather than repeat capture. Retain planned association for expected location/camera even when file absent. Operator can return to specified area, check position/orientation and manually capture using needed camera through SCH, retaining Mission ID / Capture Point ID; new Frame ID / Operation ID and actual capture-time metadata. No overwriting previous frame. Attempt history and repeat reason retained; completeness calculated by expected slots and accepted valid frames, not file count. After durable commit and quality verification update manifest with new revision; previous export verification does not cover new frames. If mission previously exported, transfer new materials and updated inventory, do not delete new originals before separate VERIFIED. Ability to complete one mission across several passes/sessions, including reassociation with original coordinate system. Odometry does not guarantee return to same place; account for slip, wheel profile, direction/reference point, pose and quality/uncertainty, operator confirmation. Automatic return only as future feature with confirmed accuracy and safety. Quality rules, tolerances and HUD interface OPEN (20/Robot Logic).

#### J.8.2. Persistent Inspection Archive

Retain SQLite on Pi 5: compact local index without mandatory PostgreSQL server or original BLOBs. PostgreSQL permissible on external server for multiuser/multirobot catalogue, not selected as onboard dependency. Use `catalogue.sqlite3`, retain identification of objects/missions/points/frames, manifest revisions, export receipts and selected motion history; long-term storage independent of local JPEG/RAW presence. After VERIFIED and separate authorized command, delete only specified large files, not inspection history, index, necessary metadata or export evidence. Do not automatically delete archive records; retain for robot service life, external backups/consistent SQLite snapshots; determine long-term detailed telemetry retention policy separately.

| Group | Candidate archive fields |
|---|---|
| Object | Wind farm/site ID, turbine ID, blade ID, inspection region and stable reference frame |
| Mission | Mission ID, session/pass IDs, dates, status/completeness, hardware/software/config revisions |
| Point | Expected and actual longitudinal distance (m), odometry, direction/reference origin, pose and orientation, time, validity and uncertainty |
| Frame | Frame ID, operation ID, point/camera ID, original filename, relative path, exposure time, camera mounting/optical orientation and calibration ID, applied settings/light, size, SHA-256, quality and attempt status |
| Export | Destination/archive ID, receiver path or stable object locator, manifest revision/hash, verified timestamp/receipt, local file present/deleted status |
| History | Selected timestamped odometry/pose/events with coordinate frame, provenance and validity; no raw point cloud/video by default |

Search by site/turbine/blade, dates, distance with tolerance, camera and angular association, including previous inspections; indexes by keys and distance, range queries. Filename retained, but Frame ID and SHA-256 identify original even after renaming (if server retains index/hash). Angular association requires defined axes, units, extrinsics and common reference point; do not promise exact matching across missions based solely on odometry. HUD archive read-only search/export of references; authorized annotation edits affect metadata only; do not display absent local original as available. Exact schema/index and retention OPEN.

Estimate, not measurement: 400 frames × 6 MB = 2.4 GB JPEG per mission, at hypothetical 2 kB budget per indexed frame record = 0.8 MB catalogue. 1000 missions = 800 MB catalogue versus 2.4 TB images. Motion history 1 Hz × 1500 s of travel × 100 B = 0.15 MB/mission excluding events useful data, plus SQL overhead; refine sizes with actual records. No continuous storage of massive streams for compact archive.

Media Annotation (HUD-04): use the existing archive metadata/catalogue to bind Annotation ID, stable Media/Frame ID, type, normalized original-image geometry, video-relative time where applicable, comment, author and created/modified time. Keep originals immutable; no extra DB or burned-in duplicates. Authorized edits update exportable metadata revision; previously verified receipt does not verify new changes. Keep annotation/metadata history after permitted local-file removal. Inspections media browser lists present media within authorized inspection material root via Storage Service, read-only; no arbitrary Linux path access. Direct selected video playback from Pi, no mandatory recording. Schema/contracts in D02.C, media browsing design in HUD-06.

#### J.8.3. High-Speed Data Export

Plan A — USB 3.0 → Gigabit Ethernet adapter through USB3 Hub (or directly on initial bench); service RJ45 for direct laptop connection or authorized company network. Built-in Ethernet dedicated to Livox, Wi-Fi to control/HUD. Physical USB allocation in J.9.2. Adapter model determined at procurement by ARM64 compatibility, power and speed. Do not connect USB-A host to USB-A host with ordinary cable. Dedicated addressing/routing, ACL/firewall, no unintended bridge/forward between LiDAR, operator and company networks; control and SDH inaccessible to unauthorized clients.

Fallback Plan B — external USB 3.0 SSD, particularly if company network unavailable on site; safe mounting/disconnection, hash and durable write verification, independent storage, do not automatically consider portable drive proof of server receipt. Wi-Fi 2.4 GHz fallback for small files/catalogue or sufficient time, no obligation to enable 5 GHz. Export mode decision via SCH; by default bulk export after motion/capture completion, SRM limits resources, HUD continues displaying progress and diagnostics. Parallel network operation does not guarantee absence of CPU/RAM/NVMe/USB contention.

Candidate transport for local Linux export: rsync over SSH with partial/resume or SFTP, subject to receiver qualification. Server synchronization uses the approved HTTPS REST API approach in J.8.4. Transfer directory tree + manifest; do not re-encode JPEG, avoid duplicate archives. Receiver verifies SHA-256, current revision completeness and confirms agreed durable save; successful rsync completion alone is not VERIFIED. Retain originals until verified and explicit delete. On interruption resume by IDs/hashes. Save export receipt and local archive before deletion; no transit of originals through tablet, SCH/SDH/YCL.

Example 2.4 GB / 5 MB/s = 480 s (8 min), /15 MB/s = 160 s, /80 MB/s = 30 s. 1 GbE = 125 MB/s theoretical line rate, not guaranteed file speed; verify end-to-end transfer with hashes, encryption, server disk and concurrent workloads. Numbers hypothetical. Monitor transfer rate, bytes/files verified, ETA, failures and receiver identity via SDH. Integration checks: repeat capture, manifest freshness and completeness; archive after original deletion, search and recovery; wired speed, network isolation, transfer interruption and USB/ALFA influence on control. Open: exact export interface/adapter, external server workflow, physical service port, network plan and receipt semantics.

#### J.8.4. Direct server synchronization

19 Dec 2026 · Approved workflow; exact API, transport implementation and radio configuration pending validation. Once the robot returns to stable coverage of a configured Wi-Fi network with internet access, an authorized Operator selects **Sync to Server** in [Archive → Export](20D_Inspection_Archive.md). Coverage alone never starts a transfer. After motion and capture finish, Pi 5 connects to the configured destination and uploads required objects and metadata directly from NVMe. Support all pending inspections and show the scope, size and receiver before starting. The tablet sends the request and monitors progress only. No background Mission Mirror or tablet relay.

Reuse J.8.3 Export Service, including the service USB3→GbE link at base. Check server reachability and identity separately from Wi-Fi signal. Resume missing objects by ID and hash after interruption. Show sent versus verified totals and failures per inspection. Only the server’s durable receipt for the complete current manifest revision qualifies as VERIFIED. Retain originals until separate authorized deletion. Keep job state on Pi across HUD reconnects.

Preserve the operator AP and network isolation per [§11](11_Wireless_Communication.md). Candidate Wi-Fi path uses a separate station interface on a second radio. Verify coexistence, loss of uplink, resume, receipt and HUD responsiveness in the existing export integration run. No automatic radio role changes.

**20 Dec 2026 — approved synchronization and retention contract.** One Export Service; authenticated HTTPS REST API for direct server sync. Logical operations Identify, Sync Plan, Upload, Verify/Commit, Receipt, not endpoint specification. Pi and receiver keep durable per-object delivery catalogues independently of physical retention. Identify by Robot ID, Mission ID, stable Media ID (Frame ID association), filename, size, SHA-256 and metadata revision. Pi submits pending objects and changed metadata; receiver checks durable delivery records and requests only missing/uncommitted versions, not every absent historical original. Track physical availability separately from verified delivery; deliberately archived/deleted originals are not automatically resent. Unexpected loss or identity/hash conflict is a discrepancy, not normal retention.

Receiver stages, independently verifies size and SHA-256, durably saves original and records successful commit in catalogue before issuing object receipt. Receipt ID, Server ID, Media ID, hash, size, verification timestamp, storage reference; Mission receipt covers current manifest revision/hash and confirmed coverage. A successful transport/HTTP response alone is not VERIFIED. A lost receipt may be reissued from durable records without duplicate transfer. Partial transfer resumes or retries per transport. Changed metadata/new frames require current revision verification; an old receipt is historical delivery evidence, not proof of current recoverability or backup. Intentional retirement does not imply a currently complete recoverable package. Store receiver identity and receipt durably on Pi before deletion eligibility. Server retention policy, authenticated API contract, JSON and failure-atomic transactions are pending implementation specification. Maintain job state across Pi restart; no auto-start solely on network coverage.

Local cleanup in HUD-06 requires explicit authorized confirmation, current verified revision and confirmed retained external copy; exclude active Mission, unverified/partial materials, unexported dependencies and sole remaining copies. Retain catalogue, metadata, annotations, receipts and backup. If availability is unknown, do not claim deletion safe. No automatic original deletion. See [HUD-06 detailed design](../Build_Development/01_Operator_HUD/InspectionArchive.md).

### J.9. Readable image naming and USB expansion


**21 Dec 2026 — approved follow-up (not implemented).** The authoritative Turbine Catalogue resides on the central server. Pi maintains a revisioned local offline copy, separate in purpose from the mission index; stable object IDs and catalogue revision are frozen for each Mission. Catalogue download and Mission metadata synchronization form one lightweight operation, independent of bulk original media transfer and its verification. Distinct states and receipts must not imply that originals are verified merely because metadata is synchronized. Existing explicit start, protective guards, authenticated destination, durable receipts and deletion restrictions remain. See [Inspection Setup](20A_Inspection_Setup.md) and [Inspection Archive](20D_Inspection_Archive.md). Exact catalogue schema, update/conflict/resume rules and API are open.

#### J.9.1. Image Filename Convention

Normative structure: `20261208_ARKONA_WTG014_BL-SN782341_CAM02_A090_D23-5m_F000184.jpg`. Eight groups separated by `_`: capture date YYYYMMDD without time, wind farm name, turbine number, actual blade serial number, camera, angle in degrees, distance in metres and frame number. Distance 23.5 m encoded as `D23-5m`; `/` is not used because it is a path separator. Decimal separator within group is hyphen, ASCII unit `m`; exact rounding and encoding of negative/unknown values OPEN. Time and precise physical values retained in metadata; filename does not claim odometry accuracy. Preserve original object strings in metadata; normalized token contains no `_` within group, dangerous characters or reserved names. Check length and collisions on Linux/Windows. Number F000184 is human-readable sequential number (durable global SQLite counter proposed, at least six digits, no reset on restart; atomic allocation and conflict check); internal Frame ID remains unique and independent of filename, e.g. UUID. When restoring old DB do not permit ID reuse/overwrite. Repeated frame gets new IDs; JPEG/RAW/JSON of one frame share basename with different extensions. After commit original name does not change automatically. Clocks and angular system, unknown measurement rules, precision and uniqueness mechanism on recovery OPEN. Do not invent date, position or identifier.

If the serial is missing, use the immutable Blade Record ID in the fourth group instead. Distinguish the two identifiers in metadata. Updating the record does not rename committed files.

**Mission registration.** Create the Mission ID on confirmation and link to Manifest and archive. Repeat passes keep the Mission ID. Apply §20A for incomplete documentation. Require a valid record and storage readiness before inspection START. An immutable Blade Record ID binds materials even without a serial. Record the inspector separately from the authorized session. Permit additions after first capture. Correcting populated values requires separate confirmation and logged old and new values. Preserve IDs, originals and capture facts. Automatically record verified capture time, camera, angle, frame number, Start Offset, Blade Station and path per §21 where available.

#### J.9.2. USB port allocation and expansion

IADIY ZCM8M30M33QX10 uses UVC USB 2.0. Pi 5 has two USB2 and two USB3 (up to 5 Gbit/s each). Two Pi Zero connected directly to USB2, IADIY directly to USB3 No. 1 (USB2 link), active USB3 Hub to USB3 No. 2. Gigabit Ethernet Adapter, ALFA (as needed), external USB SSD and service devices connect to hub. Direct Ethernet connection without hub allowed on initial bench. ALFA backup Wi-Fi and USB DAC backup use available hub ports as needed.

SubS07 includes official Raspberry Pi USB 3 Hub (1 unit): 4 downstream USB3, upstream up to 5 Gbit/s aggregate, optional 5 V / 3 A external input. 5 Gbit/s on every downstream simultaneously not guaranteed. Hub failure affects all its downstream, including ALFA if used for control link; test watchdog/lease, absence of control degradation during export, disconnection/reconnect, power transients. Hub power from YPS peripheral 5 V rail subject to confirmed current budget, protections and elimination of back-powering; do not apply 12/18 V to hub. Pi5 USB current budget per documentation 600 mA or 1.6 A with corresponding high-current configuration (shared with fan); with separate Pi5 DC/DC verify actual setting and available current, do not treat 5 A converter as guarantee of 1.6 A USB. Isolate VBUS for separately powered Pi Zero according to verified USB gadget arrangement; do not connect two USB hosts with cable. Include 1 × Raspberry Pi USB 3 Hub and 1 × USB3–Gigabit Ethernet adapter in main computer package (exact adapter model OPEN); procurement per Stage BOM after verification. Main configuration with hub, direct connection without hub permissible for initial bench. Checks: `lsusb -t`, negotiated link speeds, simultaneous cameras/video/export, USB power measurements, hot-plug and fault recovery, operator latency. Do not use one physical port simultaneously for incompatible connections without hub/switching policy. Equipment and current budget accounted for in main computer documentation, Master BOM, Resource Map and Power Budget. Verification of 5 V supply, physical integration and load OPEN.

## 19.K — Configuration Management

Purpose: change operational settings without recompilation, without weakening hardware protections or permitting unnoticed desynchronization. Specific schemas, authority and ranges determined during implementation.

### K.1. Configuration domains and ownership

| Domain | Content | Owner / access |
|---|---|---|
| Factory / Hardware Profile | GPIO, device, wiring, permitted physical limits, identifiers | Developer / qualified service, not ordinary HUD |
| Calibration | Kinematics, wheels, camera geometry, sensor offsets | Service, controlled calibration and version |
| Safety Policy | Watchdog, motion restrictions, dependencies, protection thresholds | Developer/authorized service; no protection bypass; verify changes on bench |
| Operational Profile | Speed within permitted range, capture spacing, lighting, camera parameters | Operator within permitted limits and states |
| Mission Profile | Object identity, capture plan, applied revisions | Robot Logic / operator before start, immutable snapshot for mission |
| HUD / Terminal settings | Source-maintained layout and supported appearance/input parameters | Registered settings per role; no imported arbitrary layouts |
| Resource / System | SRM, network, logging, export, storage policies | Authorized service; SRM changes only verified profiles |
| Credentials | Passwords, keys, certificates | Separate protected store, not ordinary export JSON, not Git/SDH |

HUD roles are Inspector (operator), Observer and Developer. Service denotes a maintenance function, not a fourth login role. General service configuration requires Developer authorization; isolated Pi power is a scoped Preview exception for synchronized Inspector/Developer owners. Invalid builds inhibit control; recover through approved deployment. See [§20F](20F_Developer_Console.md).

Unified Configuration Manager proposed (logical module; separate process not mandatory) for revision and transaction management. Domain validators and application remain with owners. Normal change requests through SCH, configuration messages through CONFIG/YCL; Config Manager does not become second arbiter. SDH publishes requested/active revision, applied status and diagnostics, but does not store secrets. Hardware limits built into MCU/protection cannot be overridden by Pi config.

### K.2. Registry, files and precedence

Use JSON for human-readable configurations, JSON Schema (draft 2020-12 candidate) for structure/types, plus semantic, cross-field, hardware capability and safety policy checks. Configuration Registry describes ID, type, units, range/enum, default, owner, role, apply policy, dependencies, schema version and persistence. Not all parameters available through HUD. Do not accept unknown fields/enum without explicitly defined compatibility. Do not substitute unverified safety assumptions for missing critical values. Defaults supplied with specific software version; operational profiles in `/etc/yorik/`, state/revisions in `/var/lib/yorik/` (candidate paths); registered terminal preferences and mission snapshots separately; secrets separately. Git stores schemas, reference configs and migrations, not operational passwords/inspection data. Precedence: qualified hardware and safety limits mandatory; factory baseline → validated hardware/calibration profile → operational settings → permitted mission overrides. Lower level does not override upper-level restrictions. Temporary runtime command does not change persistent config without separate save request. Restart restores settings but not old motion commands/hazardous applied outputs.

### K.3. Apply classes and conditions

| Class | Examples | Condition |
|---|---|---|
| LIVE | Volume, permitted interface parameters | Safe application with ACK |
| HUD source build | Layout changes in source, validate and deploy known working build at safe stop | No runtime layout editing |
| IDLE_ONLY | Wheel profile, camera setup, spacing for new inspection | Stopped; check active mission and resource, SCH permits |
| SERVICE_RESTART | Baud rate, network/service configuration | Controlled stop of dependent functions, renewed readiness/lease |
| REBOOT / HARDWARE | Kernel overlay, pinmux, hardware revision | Service mode, backup, reboot/check |

Exact classification of each setting OPEN. Calibration/kinematics change does not rewrite old odometry: new revision, new reference or explicit transition; do not silently change active inspection. Some settings require stop and manual confirmation even if API allows live update. Safety parameters not accessible as ordinary operator sliders.

### K.4. Transaction and applied revision

1. Request through SCH with expected revision, source/role, request ID and proposed changes.
2. Config Manager assembles complete candidate snapshot, validates schema, units, ranges, dependencies, hardware capabilities, robot state and permissions. Domain owners preliminarily confirm applicability without side effects.
3. Save candidate and transaction journal as pending, retain last-known-good. If necessary SCH retains prohibition of dependent actions until completion.
4. Owners apply authorized configuration in agreed sequence, confirm actual revision/available readback, errors and state. Delivery acknowledgment alone does not mean application.
5. Only upon confirmation from all mandatory participants is active revision committed and published in SDH; on error controlled rollback or safe inhibited state with diagnostics. Do not claim distributed atomicity: some devices may have applied settings before failure. Reconcile actual states; if rollback impossible inhibit dependent functions until explicit recovery.
6. For JSON: write temporary file in same filesystem, fsync file, atomic rename, fsync directory; retained revisions and transaction journal for recovery. SQLite if used has separate transactions; no common atomicity with filesystem/MCU. After failure reconcile actual versions and pending records, not blind command repetition. Specific commit/recovery mechanism and power loss tests OPEN.

### K.5. Defaults, backup, migration and HUD

Factory defaults are supplied versioned baseline for specific hardware/software revision, not unconditionally safe for another configuration. Last-known-good is config confirmed for this system and dependencies. Restore/Factory reset is separate authorized request with scope preview, compatibility check and renewed readiness; does not automatically delete mission archive, originals or accounts. Config backup with versions, checksum and timestamp; back up secrets separately in protected manner. Import first staging+validate, do not execute unverified commands. On incompatible schema use explicitly versioned migration with backup and validation; unknown new version not silently loaded. Do not reset configuration to defaults on every error; fault state and recovery using valid revision. HUD shows only permitted settings, current/applied value, pending/restart required, units/range, rejection reasons. Mission Profile parameter not changed after start without separate audited procedure. Log configuration change (who, when, what, old/new revision, result, reason; no secrets).

### K.6. Tests and open issues

Verify during integration:

- Invalid types, ranges, unknown fields, incompatible schema.
- Interparameter dependencies and hardware restrictions.
- Operator cannot modify safety/hardware settings.
- Two concurrent requests with same expected revision.
- Live, idle-only, restart/reboot and inhibition while moving.
- Partial application, timeout, rollback, absent readback.
- Power interruption at commit/recovery stages.
- Backup/restore, factory reset without deleting inspections.
- Version compatibility and migration; wrong hardware profile.
- HUD bindings, mission snapshot, audit and absence of secret leaks.

Exact Registry/JSON schemas, Config Manager placement, version formats, access levels, ranges, rollback groups, secret storage and retention times OPEN. Implementation grows by SubS. Hardware and software tests have not been performed.

### K.7. Settings design follow-up (D02.B.10)

[HUD-07 detailed design](../Build_Development/01_Operator_HUD/Settings.md) defines logical Hardware, Calibration, Safety, Operational, Mission, Terminal, HUD and System profiles; not mandatory separate files. Shared Apply/Discard, draft retained between tabs, Applied/Draft/Pending/Restart Required/Error, owner readback and existing revision/admission rules. Factory Default, Active Configuration and Last Known Good plus bounded change history. Versioned JSON without secrets; restore group or permitted set, preserve archive/accounts/history and qualified limits. Import preview and validation before Apply; safe reconciliation on failure, never assume cross-device atomicity. Developer PIN and session, role/lease, TAKE CONTROL/RELEASE CONTROL and Logout per §20B/20C; standard §19.L shutdown unchanged (no automatic physical cutoff). External network Forget affects only selected saved network, preserve Operator AP and previous working service config for recovery. Exact contracts/ranges/retention pending D02.C.

## 19.L — Boot, Shutdown & Watchdogs

### L.1. Power lifecycle and startup

Distinguish POWER_OFF (AUX disconnected, propulsion domain may be powered), POWER_ON, OS_BOOT, SYSTEM_INIT, DEVICE_INIT, SELF_TEST, STANDBY, OPERATIONAL, SHUTTING_DOWN, HALTED (Linux halted, power still present). These are working names for power/boot phases, not final Robot Logic FSM; faults, severity, restrictions, operating modes are separate flags. After any cold boot, reboot, watchdog reset and reconnect normal motion prohibited, old lease/setpoints not restored. Physical safe defaults must operate before Linux/MCU startup and during reset, do not rely on GPIO initialization. Verify both domains' power appearance/disappearance order, brownout, pull resistors and back-powering. YPS AUX and DJI traction have separate power circuits, separate GND_DJI and GND_AUX; YPS shutdown does not disconnect propulsion. YBMS autonomous protections operate independently of diagnostic MCU and its 5 V supply.

```mermaid
flowchart TD
  P["Power applied / safe defaults"] --> OS["Linux boot / NVMe"]
  OS --> CORE["Core init: SDH / SCH / SSM / CM / Monitor"]
  CORE --> DEV["Device init / identity / protocol"]
  DEV --> CHECK["Self-test / recovery / config readback"]
  CHECK --> READY["SSM assessment / readiness matrix"]
  READY --> ST["STANDBY / motion inhibited"]
  ST -->|"New authorized request only"| OP["Permitted operation"]
  OP -->|"Stop / fault / shutdown"| ST
```

Systemd starts native services and consistently manages container, independent of GUI and login. `After=` specifies order, `Requires=`/`Wants=` dependencies; `Type=notify`, `READY=1`, `TimeoutStartSec`, `Restart=on-failure` candidates. Process Ready is not Hardware Ready or Operation Permitted. Initialize independent resources in parallel with limits and timeouts, do not block boot indefinitely. HUD and diagnostics available where possible on noncritical device failure. Readiness matrix depends on active hardware/stage profile, capabilities, fresh data, applied configurations, safety inhibits. Component absent at current stage is not a fault, but dependent function is unavailable; test data do not authorize hazardous physical platform actions. Separately verify E-STOP, storage mount/recovery, identity, protocols, health/heartbeat, actual feedback. Only SCH authorizes operations. Boot Report: Boot ID, time/source, known reset reason (otherwise UNKNOWN), versions/configs, hardware discovery, stage duration/results, storage/recovery state, safety/readiness, resources. Preserve boot history, interrupted missions and unfinished transactions; do not automatically resume motion.

### L.2. POWER and E-STOP

Native Raspberry Pi 5 button and HUD Shutdown Robot are the only normal operator shutdown methods. External J2, illumination, additional power controller, GPIO poweroff, hardware Shutdown ACK, latching and automatic AUX cutoff are not designed. Verify standard button event routing and EEPROM; forced long-press Pi shutdown is not safe shutdown and can lose data. When AUX power is absent operator applies power manually.

E-STOP: mechanical latching, one NC input on Pi 5 GPIO, 3.3 V logic, input protection and BCM TBD. P0 persistent software inhibit, stop motion, stop inspection/PTZ, safe lighting if permitted, preserve video/telemetry where possible. Electrical protection has priority. E-STOP is not poweroff. Releasing button does not remove all prohibitions: recheck + explicit recovery + new command. Independent traction inhibit is not designed; STOP on Pi/CAN failure is not guaranteed. Until DJI response and extraction conditions are verified, protected bench only.

### L.3. Normal shutdown

Two normal operator interfaces: HUD Shutdown Robot and short press of native Pi button. Both must initiate one safe service shutdown sequence using standard systemd and SCH facilities, without a separate hardware controller. On low energy reserve warn operator and apply motion restrictions; operator requests normal shutdown. Separate Shutdown Coordinator process not required: sequence logic in existing service and systemd is sufficient. Prohibit new operations, revoke motion lease, stop mission and motion, verify available feedback and protective propulsion state. Do not treat sending STOP as proof of stopping. Stop new captures, complete or record pending operations, save originals/metadata/manifest, SQLite and critical events. Preserve unconfirmed remote files in persistent spool or mark uncertainty. Bring lighting/PTZ/ESP32 to agreed safe state; shut down Pi Zero and Pi5 normally. On failure inform operator, retain protective prohibitions, do not declare unconfirmed completion successful. Use standard Linux poweroff; do not invoke privileged command directly from browser. After HALTED, AUX power remains on; operator disconnects it independently if needed. On manual disconnection, confirm computer shutdown using available verified means; separate hardware ACK lines are not designed. Network loss alone does not prove Linux has halted. Independent electrical protections may act immediately, and propulsion safety does not depend on AUX shutdown.

```mermaid
flowchart TD
  HUD["HUD Shutdown"] --> I["Inhibit motion / stop mission"]
  PB["Native Pi 5 power button"] --> I
  I --> D["Save / reconcile inspection data"]
  D --> P["Peripheral safe state / Pi Zero shutdown"]
  P --> H["Pi5 Linux poweroff"]
  H --> S["HALTED / AUX remains powered"]
  S --> M["Manual power removal when needed"]
```

Shutdown status published before connection ends. Reserve energy for normal Linux shutdown based on measurements; hot swap is not shutdown with stable supply. HUD loss alone does not initiate shutdown: revoke manual lease and apply protective policy. E-STOP, reboot, forced Pi off and independent electrical protection are separate functions.

**Bench implementation scope (owner-approved R04 follow-up C):** before motion/peripheral qualification, Inspector or Developer with current Control Ownership may request Pi 5 Shutdown/Reboot via `system.power` in Command Registry 5 and existing Control WSS. SCH is the sole admission owner: confirmed logical IDLE, no unresolved commands, fresh Storage settled evidence; fence new work and require a subsequent actual Storage observation before the standard systemd/login1 request. No new service, Web privilege or direct REST dispatch. Boot-scoped admitted/uncertain fence survives process restart; no auto replay/release on failure, inspect locally and establish a new boot. OS request acceptance is not physical HALTED. The complete robot shutdown and native Pi button routing above remain future qualification.

### L.4. Watchdog hierarchy and recovery

| Layer | Responsibility / action |
|---|---|
| Command expiry / Control Lease | SCH and local executor reject expired/old-generation commands, stop authorized motion on lease loss; local software watchdog, subject to verified DJI failure behavior |
| Device link watchdog | Motion/Peripheral/PTZ etc. assess monotonic age, local safe behavior; MCU UART watchdog independent of Pi; DJI hardware watchdog availability OPEN |
| Service progress watchdog | `WatchdogSec=` + `sd_notify(WATCHDOG=1)` where implemented; verify actual critical-loop progress, not heartbeat thread alone; bounded restart/backoff and fault latch |
| System watchdog | Linux `/dev/watchdog*`, systemd `RuntimeWatchdogSec=` candidate after verifying Pi5 hardware/driver; reset OS on missed servicing, not guaranteed actuator stop |
| MCU watchdog | ESP-IDF IWDT/TWDT, reset/panic policy qualified; output safe during reset and boot, no replay of stale outputs; YBMS protection independent of diagnostics |
| Independent hardware protection | No independent traction inhibit; YPS/YBMS autonomous electrical protections not delayed by software |

Watchdog thresholds are distinct from freshness limits, command deadlines, heartbeat periods and start/stop timeouts. Derive motion timing from hazard assessment and measured worst-case end-to-end delays, braking and clearance; e.g. travel before braking = v × latency; at 0.8 m/s, 250 ms means 0.20 m before actual braking (illustration only, not a threshold). Numeric thresholds are determined from measurements. Validate load, scheduler, UART/CAN queue, network, startup and recovery; timeout must not be blindly enlarged to hide problems. Systemd service watchdog can restart failed service; hardware watchdog resets Pi only if supported/configured and cannot guarantee traction stop. Never feed watchdog merely from a timer thread when essential work is stuck. Local watchdog independence of SCH/SDH/SSM matters; watchdog cannot operate if its own process/MCU is dead, so lower independent layers required. Recovery: detect → inhibit/protect → log known cause → bounded restart → identify/reconcile actual state → readiness + explicit authorization; no old lease/movement, no automatic rearm from E-STOP or critical latch. Reboot loops stop repeated service restarts and expose failure; policy for repeated full-system reset OPEN. During intended shutdown/reboot explicitly coordinate watchdog servicing/disable policy; never mask motion safety. Debug/JTAG behavior and watchdog configuration tested in production profile separately.

### L.5. Diagnostic and qualification plan

Integration checks: Cold boot, AUX/DJI different order, missing components and stage profile; Safe output states during boot/reset/brownout, no unexpected motion; Core readiness, optional failure, boot timeout and Boot Report; HUD / native Pi button short request, repeated request, shutdown while active mission; Stop confirmation failure and actual DJI response under CAN/Pi loss; Pi Zero spool, database/file commit, normal Linux shutdown; Stuck service/critical loop despite helper heartbeat, bounded restart; Pi OS hardware watchdog and ESP32 IWDT/TWDT on protected stand; Lease expiration, lost data/link, stale commands after recovery; E-STOP open wire, release without auto motion, safe light; Low energy warning, hot swap and urgent electrical fault; Poweroff/reboot cycles, manual power removal, backfeed, recovery of interrupted data.

Before mobile test verify actual stop, electrical protection and extraction; initial test with wheels lifted/secured and safe power cutoff. Measure maximum boot/shutdown times, reset causes, progress heartbeats, queue age, watchdog activations, restart counters, applied safe states, shutdown results and rail state where available. Use external observation for process/OS health; a failed node cannot reliably report own failure.

Open issues: native Pi button routing, `/dev/watchdog`, EEPROM, Pi Zero/Pi5 shutdown, actual DJI stop on CAN/Pi loss, safe PTZ/light state, timeouts, power budget and shutdown dependencies.

## 2. Parameters determined during integration

Critical issues: actual DJI behavior on CAN/Pi 5 failure, safe output states, integration of native Pi button with Linux shutdown. Independent hardware propulsion stopping is not provided. Until safe propulsion response and extraction conditions are verified, protected bench only. Hardware and load tests have not yet been performed.

When connecting subsystems, refine software versions, CAN/CSI/USB/audio hardware compatibility, GPIO and overlays, protocol formats and parameters, network restrictions, data freshness intervals, clock sync rules, queues, navigation settings and resources, storage and export parameters, terminal compatibility. Do not interpret absence of data as absence of failure or obstacles. Specific timeouts and interface arrangements are established based on measurements.

Integration order and bench restrictions: [18_System_Integration.md](18_System_Integration.md). SubS01 → SubS07+YAS → SubS06 → SubS05 → SubS04 → SubS03 → SubS02. Before autonomous AUX supply, use laboratory supply; propulsion is powered from separate DJI battery.

KISS: functional boundaries SCH/SDH/SSM/SRM/YCL/HAL/Robot Logic/YAS retained; physical processes and threads separated according to measured load and fault containment needs. Native systemd, isolated ROS 2 Navigation container, SQLite. No separate simulation environment, digital twin, mandatory CI/CD or extra services without necessity. Diagnostics use SDH/SSM/HUD, with source, timestamp, unit, validity, N/A for unsupported parameters, bounded logs. Detailed Robot Logic developed separately.

## 3. Sources and related documents

Documentation for technologies and libraries used. Exact dependency versions pinned during integration of relevant subsystem.

- [Raspberry Pi OS](https://www.raspberrypi.com/software/operating-systems/), [Raspberry Pi camera software](https://www.raspberrypi.com/documentation/accessories/camera-software.html), [Picamera2](https://github.com/raspberrypi/picamera2)
- [Linux SocketCAN](https://docs.kernel.org/networking/can.html), [GPIO character device](https://docs.kernel.org/userspace-api/gpio/chardev.html), [clock_gettime](https://man7.org/linux/man-pages/man3/clock_gettime.3.html)
- [ROS 2 Jazzy](https://docs.ros.org/en/jazzy/), [ROS 2 on Raspberry Pi](https://docs.ros.org/en/jazzy/How-To-Guides/Installing-on-Raspberry-Pi.html), [REP-2000](https://reps.openrobotics.org/rep-2000/), [Nav2](https://docs.nav2.org/)
- [Livox Mid-360L specs](https://www.livoxtech.com/mid-360l/specs), [Livox SDK2](https://github.com/Livox-SDK/Livox-SDK2), [Livox ROS Driver 2](https://github.com/Livox-SDK/livox_ros_driver2)
- [PCL](https://pointclouds.org/), [KISS-ICP](https://github.com/PRBonn/kiss-icp), [small_gicp](https://github.com/koide3/small_gicp), [FAST-LIO CXX](https://github.com/CU-Robotics/FAST_LIO_CXX)
- [Docker resource constraints](https://docs.docker.com/engine/containers/resource_constraints/), [host networking](https://docs.docker.com/engine/network/drivers/host/), [docker update](https://docs.docker.com/reference/cli/docker/container/update/)
- [ZeroMQ Guide](https://zguide.zeromq.org/), [Advanced Pub-Sub](https://zguide.zeromq.org/docs/chapter5/), [Protocol Buffers](https://protobuf.dev/), [GStreamer shared memory](https://gstreamer.freedesktop.org/documentation/shm/)
- [VS Code Remote SSH](https://code.visualstudio.com/docs/remote/ssh), [ESP-IDF](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/), [Waveshare Bus Servo Adapter](https://www.waveshare.com/wiki/Bus_Servo_Adapter_%28A%29)

- [systemd.service](https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html), [systemd.resource-control](https://www.freedesktop.org/software/systemd/man/latest/systemd.resource-control.html), [sd_notify](https://www.freedesktop.org/software/systemd/man/latest/sd_notify.html), [ZeroMQ context/thread safety](https://zeromq.github.io/libzmq/zmq.html), [ZeroMQ sockets](https://libzmq.readthedocs.io/en/latest/zmq_socket.html)

- [Protobuf language guide](https://protobuf.dev/programming-guides/proto3/), [Protobuf best practices](https://protobuf.dev/programming-guides/dos-donts/), [ESP-IDF UART ESP32-S3](https://docs.espressif.com/projects/esp-idf/en/release-v5.5/esp32s3/api-reference/peripherals/uart.html), [MDN WebSocket](https://developer.mozilla.org/en-US/docs/Web/API/WebSocket)

- [SQLite WAL](https://www.sqlite.org/wal.html), [SQLite PRAGMA synchronous](https://www.sqlite.org/pragma.html#pragma_synchronous), [Linux ext4 journaling](https://docs.kernel.org/filesystems/ext4/journal.html), [fsync](https://man7.org/linux/man-pages/man2/fsync.2.html), [journald.conf](https://www.freedesktop.org/software/systemd/man/latest/journald.conf.html)

- [SQLite query planner / indexes](https://www.sqlite.org/queryplanner.html), [PostgreSQL architecture](https://www.postgresql.org/docs/current/tutorial-arch.html), [Raspberry Pi 5 interfaces](https://www.raspberrypi.com/documentation/computers/sbcs.html), [rsync manual](https://rsync.samba.org/ftp/rsync/rsync.1.html)

- [IADIY ZCM8M30M33QX10 — USB 2.0](https://www.iadiy.com/8M-Zoom-camera-module-ZCM8M30M33QX10), [Raspberry Pi USB Hub](https://www.raspberrypi.com/documentation/accessories/usb.html), [Raspberry Pi power requirements](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html), [Windows file naming](https://learn.microsoft.com/en-us/windows/win32/fileio/naming-a-file)

- [JSON Schema 2020-12](https://json-schema.org/draft/2020-12), [Linux rename(2)](https://man7.org/linux/man-pages/man2/rename.2.html), [Linux fsync(2)](https://man7.org/linux/man-pages/man2/fsync.2.html)

- [Raspberry Pi power button / J2](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html#power-button), [systemd system configuration / hardware watchdog](https://www.freedesktop.org/software/systemd/man/latest/systemd-system.conf.html), [Raspberry Pi overlays](https://github.com/raspberrypi/firmware/blob/master/boot/overlays/README), [ESP-IDF ESP32-S3 watchdogs](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-reference/system/wdts.html)

Related project documents: [05_Inspection_Cameras.md](05_Inspection_Cameras.md), [14_Power_System.md](14_Power_System.md), [15_Battery_Management_System.md](15_Battery_Management_System.md), [16_Safety_and_Diagnostics.md](16_Safety_and_Diagnostics.md), [17_Audio_System.md](17_Audio_System.md), [18_System_Integration.md](18_System_Integration.md). Detailed HUD architecture and Robot Logic are described in separate chapters. Exact DJI CAN reference and its version determined during SubS01 implementation. Fully Kiosk Browser is a terminal candidate.

[Mission Lifecycle](../Build_Development/01_Operator_HUD/MissionLifecycle.md) is the final D02.B policy.
