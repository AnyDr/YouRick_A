# DJI RoboMaster CAN controller — YORIK-A vendored C++ transport

Upstream: [iml130/robomaster_can_controller](https://github.com/iml130/robomaster_can_controller)
at [273d51cd0bd983c7d5f1e1965b4a2388ad08be44](https://github.com/iml130/robomaster_can_controller/tree/273d51cd0bd983c7d5f1e1965b4a2388ad08be44).
MIT, Copyright 2023 Fraunhofer IML. Original LICENSE and upstream README retained.
The seven native C++ sources and eight headers are vendored; Python bindings,
examples, Python packaging and upstream test harness are not used by YORIK-A.
Do not update against a floating upstream branch.

## Local changes — H01.4.1

| Files | Change and reason |
|---|---|
| can_socket.h/.cpp | Explicit fixed-width integer include for GCC 14; invalid descriptor starts at -1; reject invalid interface names and close failed binds; positive timeout actually sets SO_RCVTIMEO and checks the result; timeout/interruption yields no frame, not a transport error; reject non-DJI frame formats and invalid DLC; require full frame TX/RX; nonblocking TX to avoid blocking heartbeat/shutdown. |
| handler.h/.cpp | Atomic transport flags, idempotent stop/join and thread-start failure handling; wake workers on stop/fault, bounded receive wait and monotonic heartbeat scheduling without catch-up bursts; timeout is not counted as a CAN failure; stop transport on first failed TX or queue overflow rather than silently continuing heartbeat after an incomplete command. |
| queue_msg.h/.cpp | Add bounded non-dropping tryPush for TX; existing receive queue overwrite behavior retained, not used as a command queue. |
| robomaster.h/.cpp | Explicit stopTransport and destructor joins transport before internal callback destruction; bind callbacks before init and keep external callback state alive until stopTransport returns. |
| CMakeLists.txt, tests/transport_tests.cpp | Small native C++17 static-library target and hardware-free regression tests; no Python or example dependencies. |

## Local changes — H01.4.2

| Files | Change and reason |
|---|---|
| stream_decoder.h/.cpp, message.h/.cpp | Bounded classic-CAN stream framing, 10-bit packet length (10–1023), header CRC8 and full CRC16, resync after invalid data, 100 ms partial expiry; validate direct raw Message construction too. Encode consistent length and reject oversize TX. Preserve host monotonic packet-completion time. |
| handler.h/.cpp | RX decoder owned by receiver thread; classify telemetry, observed reply families and other diagnostic packets. Only telemetry/replies enter the bounded RX queue. Overflow or callback failure stops transport instead of silently hiding data loss. Counter snapshot covers framing, classified packets, RX/TX errors and overflow. |
| robomaster.h/.cpp, data.h | Raw observed-reply callback, diagnostics snapshot and host receipt time in decoded state. Callbacks are bound before init. No inferred ACK meaning, no fabricated controller measurement time. |
| tests/stream_decoder_tests.cpp, CMakeLists.txt | Regression tests with exact owner CAN packet and generated corruption, fragmentation, bounds, expiry, reply and source-filter cases. |

## Scope and qualification

This is an isolated source-hardening slice, **not an operational Motion Service**.
No systemd unit, CAN configuration, SCH/SSM permission, SDH or HUD changes.
Transport init means socket/thread setup, not controller readiness or a motion ACK.
stopTransport ends communication; it is not proof of physical standstill.
Single transport lifecycle per instance; create a fresh object after a fault.
Calls and callback binding are owned by the future adapter, not concurrent public
users. Do not bind a new callback after init.

Remaining before operational binding: subscription readiness (fresh required sensor
fields, not just classified telemetry or socket open), reply correlation and
result semantics, priority/expiry/latest-value handling and no stale motion replay;
independent command watchdog and explicit STOP confirmation. The observed reply
families are exposed un-interpreted. Packet receipt time is host monotonic RX
completion, not device sample time.
TX fault deliberately stops heartbeat instead of retrying a partially sent
packet; physical behavior of this changed implementation is unqualified.
Actual queue budget and CAN restart/recovery must be verified on Pi.
The 950 RPM YORIK-A command ceiling is enforced in the future adapter/control
layer, not claimed as a change to the generic upstream API.

Local x86_64 GCC 14.2 C++17 compile/link of all seven sources and
transport_tests PASS. Tests check unopened descriptor ownership, failed init
and repeated stop, and bounded non-dropping queue/FIFO order. CAN socket creation
was unavailable in this environment, so successful socket lifecycle, timeout,
actual bus faults, heartbeat delivery and target ARM64 build are not verified.
CMake executable not installed locally; CMake target has not been exercised.

H01.4.2: local GCC 14.2 x86_64 C++17 build/link, existing transport regression
and new stream regression PASS. Stream test also passed AddressSanitizer and
UndefinedBehaviorSanitizer (leak detection disabled). No Pi/actual CAN test;
CMake execution remains unverified.
