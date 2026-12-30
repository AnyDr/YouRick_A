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

## Local changes — H01.4.3

| Files | Change and reason |
|---|---|
| tx_scheduler.h/.cpp | Single externally locked TX policy: retained STOP and Disable slots before heartbeat, latest-value speed slot, bounded ordinary FIFO, motion rejected until an explicit Enable has been sent. Protective submission clears pending ordinary/drive commands and closes the local send gate; only a new Enable reopens it after successful send. Reject mislabeled traction messages on ordinary lane. |
| handler.h/.cpp | Select and transmit under the same sender lock (one packet can already be in flight); preserve heartbeat cadence and prioritize STOP/Disable. Local monotonic 100 ms provisional transport TTL checks pending commands and the last successfully sent nonzero command, not merely the latest enqueue. Expiry stops transport/heartbeat instead of allowing an old DJI command to persist. Count rejected/replaced/expired/sent packets. |
| robomaster.h/.cpp | Enable/Disable/STOP/velocity calls report admission only (bool); typed TX lanes. Reject non-finite body commands and request STOP. Generic library RPM range unchanged; YORIK-A 950 RPM limit belongs to the adapter/profile. |
| tests/tx_scheduler_tests.cpp, CMakeLists.txt | Virtual-clock positive/negative policy tests; no actual CAN device. |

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
result semantics, Motion Service command watchdog and explicit STOP confirmation.
The local transport gate is dispatch-only, not a physical enable ACK or SCH permission. The observed reply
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

H01.4.3: local GCC 14.2 x86_64 C++17 compile/link, transport, stream and TX
virtual-clock regressions PASS. TX tests also PASS under ASan/UBSan (leak detection
disabled). The transport TTL is provisional (5 nominal 20 ms command cycles), not
a measured braking time, independent hardware protection or operator lease. The
transport expires unsent drive/Enable and the last sent nonzero drive; normal zero
commands do not expire an already confirmed transport send of zero. New enqueue
never renews the last transmitted nonzero deadline. STOP/Disable remain protective
priority and can be dispatched at expiry; no automatic recovery after a fault.
Fallback expiry suppresses heartbeat; no guarantee of physical stop or holding.
No actual CAN/ARM64 verification, no operational authority or service changes.

## Local changes — H01.4.5

Optional absolute monotonic source deadline propagated through the wheel RPM API, Handler and TX scheduler; the earlier of source deadline and local 100 ms transport TTL governs pending drive and last sent nonzero. Expired source requests rejected under sender lock, never refreshed by intermediate enqueue. Expose successful local Enable dispatch gate under the sender lock, not controller ACK. Existing caller signatures remain source-compatible via optional parameter. Added virtual-clock rejection/expiry tests. Local native source build and vendor tests PASS; no CMake/Pi/CAN verification. Application readiness and service tick now implemented in isolated core, not deployed; physical STOP/ACK, timing and queue qualification remain pending.

H01.5.2 — Optional absolute source deadline now also propagated through Enable to the TX scheduler (earlier of original source deadline and local TTL, rejected after expiry). Reason: SCH-arm authorization must not be extended by intermediate queueing. Generic callers retain default TTL when no deadline supplied. Virtual-clock expired Enable test, local native compile/link and vendor/Motion regressions PASS; no actual CAN/ARM64 verification of changed source.

## Local changes — DJI feedback completion (29 December 2026)

Decode battery temperature with the existing signed 16-bit accessor, matching
the signed destination field; current remains signed 32-bit. This makes the
wire interpretation explicit for temperatures below zero. Added signed
temperature/current and truncated-payload regression to the existing transport
test. Local GCC 14.2 compile/link and no-hardware transport test PASS. Physical
unit/scale and charge/discharge sign qualification remains separate.

## Local changes — telemetry-only reconnect (29 December 2026)

Optional passive startup on a fresh Handler/RoboMaster connection: do not
dispatch heartbeat or subscriptions until the existing stream decoder receives
a complete CRC-validated DJI packet on CAN ID 0x202 (including diagnostic
broadcasts). The regular driver default is unchanged. The owner retires the
old object, waits for thread join and socket destruction, and retries with a
new instance, never reopening the old TX scheduler. The current telemetry-only
owner does this outside the command endpoint wait; no new connection starts
while retirement is pending. No new Enable/nonzero request is permitted by
the telemetry-only service. TX/expiry fault behavior of the regular actuation
path remains latched. Counters describe the current/latest retired transport
instance; they are not lifetime or kernel CAN statistics. Driver and native
service regressions PASS locally without CAN hardware; passive startup and
real controller resubscription require target verification.

**Controlled owner shutdown:** `stopTransport(true)` allows at most 100 ms
for retained STOP/DISABLE packets to leave the scheduler under the sender
lock, then stops the transport. No controller ACK or physical standstill is
inferred. Fault retirement and the default stop remain immediate. Distinguish
`COMMAND_DEADLINE_EXPIRED`, `CAN_TX_FAILED` and queue overflow in the sender
log; the existing counters and fail-closed deadline behavior are unchanged.

KISS B2a — Added explicit Neutral admission using the existing priority STOP
slot, without closing a healthy dispatched Enable gate. Neutral only accepts
zero wheel RPM, clears older pending drive, and must dispatch before a newer
drive. Protective STOP/Disable still supersede it and close the gate. A
successfully sent neutral clears the prior active-drive deadline; mere enqueue
does not extend it. No DJI packet format change. This is a coordinated peer
migration, not an independently deployable driver update.
