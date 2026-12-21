# D02.C.03 — Communication / API / WebSocket

21 Dec 2026 · Blocks 01–05 approved. [Русский](Communication.ru.md) · [Data Model](DataModel.md) · [Application Shell](ApplicationShell.md) · [§19.I](../../en/19_Software_Architecture.md). Protocol design, not implementation or test evidence. Command authorization/timing in D02.C.04; media and archive details in .05/.06.

## 01 · Communication architecture

One Pi-native Web Backend (FastAPI/Uvicorn, one process/worker); local HTTPS REST, WSS State, separate WSS Control and independent video transport. Native service boundary remains ZeroMQ/Protobuf/YCL. No direct browser access to devices. State and Control have separate queues and connection state; separation reduces contention but cannot guarantee network latency or replace independent protection. Observer uses permitted REST, WSS State and authorized video; no Control socket needed for normal viewing.

## 02 · Message structure and versioning

Browser JSON envelope: `version` (MAJOR.MINOR), `type`, `payload`; `stream_id`, `seq` and other fields only when applicable. Example of State message: `{"version":"1.0","type":"state.delta","stream_id":"stream-01","seq":1428,"payload":{"id":"system.cpu.temperature","value":46.5,"validity":"VALID","source":"LIVE"}}` (illustrative). String Robot ID, Boot ID, Stream ID, Session ID, Request ID, Operation ID and Data ID; IDs distinguish identity, generation, authentication context and correlation. Identity in payload is not authentication. Per-stream sequence; no global sequence. Missing sequence triggers resync. Number only dispatched messages after filtering/coalescing. Backend restart changes stream generation, Pi restart changes Boot ID. Keep JSON integers representable without loss; use strings where needed.

Separate Application Version, Protocol Version, Schema Version, Registry Revision, Configuration Revision. MINOR compatible additions; MAJOR breaking changes need explicit compatibility/migration. Ignore unknown optional compatible fields; do not arbitrarily interpret unknown critical states or commands. Retain measurement, receive, publication times, UTC for logs and monotonic timeout/age; propagate age only where known, no cross-device clock assumptions. Backend maps JSON to Protobuf without duplicating domain semantics. Native version/field numbers per §19.I.8.

## 03 · HTTPS REST API

Prefix `/api/v1`.

| Method and path | Meaning |
|---|---|
| GET /info | Minimal robot identification, Boot ID, versions; only necessary pre-auth info |
| POST /session | Establish session |
| GET /session | Confirm current session/role |
| DELETE /session | Logout |
| POST /session/developer | Developer authorization |
| GET /capabilities | Permitted capabilities |
| GET /registry | Permitted Data Registry |
| GET /commands | Permitted Command Registry |
| GET /configuration | Permitted configuration data |
| POST /requests | One-off non-operational actions (configuration apply, export etc.) |
| GET /requests/{id} | Read/reconcile request status |

D02.C.04 confirms no separate Developer downgrade or exit endpoint; use common Logout. Control freshness window details in [CommandControl](CommandControl.md).

Mission/media/archive route families (`/missions`, `/media`, `/archive`) detailed in .05/.06. Operational Motion/PTZ/inspection requests through Control, not duplicate REST route. No continual REST telemetry polling.

Standard status codes: 200 processed, 201 created, 202 accepted for processing (not execution), 400 invalid request, 401 unauthorized, 403 forbidden, 404 missing, 409 conflict/revision, 422 invalid values, 429 rate limit, 503 unavailable. Error structure `{"error":{"code":"CONFIG_REVISION_MISMATCH","message":"Configuration has changed","request_id":"req-001"}}` illustrative; stable code for logic, message for human context. Long jobs async, return request ID, publish progress via State, reconcile via GET on uncertainty; no automatic duplicate operation. GET read-only, session credentials/PIN not in URL, per-request server-side authorization; no generic shell/filesystem/device access.

## 04 · WSS State, subscriptions and synchronization

`/ws/v1/state` persistent per active session across screens. Types: state.hello, state.subscribe, state.unsubscribe, state.subscription (confirmation), state.snapshot, state.delta, state.event, state.heartbeat, state.resync, state.error. After authentication establish connection → hello/version check → Core subscription → complete permitted initial snapshot → apply newer deltas → synchronized. Subscription/snapshot consistency must account for updates while synchronizing. Mandatory initial data includes permitted robot, safety, subsystem, Mission, session/lease, active events/restrictions; explicit UNKNOWN is present but does not permit motion; missing required field means incomplete sync.

Snapshot = complete current state of requested groups; Delta = changed data, coherent groups updated together. One shared subscription per group, ACK effective scope and update policy based on access, capability, registry and allowed rate. Client cannot demand arbitrary rate. Preserve ordered stream, assign sequence to actual outbound messages, not dropped/coalesced candidates. On gap, reconnect, Boot/Stream ID change, inconsistent state or affected access revision: request full current Snapshot of active groups; no replay of every historical telemetry packet. Keep old data explicitly stale/unknown until resync; current critical states from reliable authoritative state, not solely event history.

Initial State heartbeat 1 s (send if no other eligible activity for that interval) and connection timeout 3 s, provisional for G1/G3; not control/protection timeout. Heartbeat confirms Backend link only, not freshness of measurements or actuator response. Do not equate transport liveness with subsystem health.

## 05 · WSS Control, reliability and limits

`/ws/v1/control`; types control.hello, control.request, control.setpoint, control.heartbeat, control.receipt, control.error. Receipt = receipt only, not SCH authorization or actual execution. Confirmed outcomes/values via WSS State. Discrete calls (START/PAUSE/FINISH/CAPTURE/PTZ HOME) tracked by Request ID and operation result, query/reconcile rather than blind repeat. Continuous Motion/Slide/PTZ: latest valid value wins, bounded/coalesced pending values, coherent motion vector; TTL, authority, timing and lifecycle in .04.

Provisional upper sizes of JSON messages: Continuous Setpoint 4 KiB, Discrete Command 16 KiB, State Delta 64 KiB, State Snapshot 512 KiB. Validate before processing; adjust after measured sizes, split oversized snapshots by consistent data groups rather than unbounded increase. No video/original images in these channels. Bounded per-client/per-class queues; coalesce telemetry, limit secondary traffic for slow client without blocking others, reject discrete overflow, discard expired setpoint, resync inconsistent state. Control channel failure invalidates old control data and invokes approved protective response, not an assumed physical stop. Keep independent Network, State, Control, Video and Session health. P0/P1 priority software paths and local/hardware protection independent of UI; WebSocket availability is not a safety guarantee.

Reconnect: Robot/Boot ID, session, State resync, fresh permission/lease checks, reconcile incomplete operations and allow fresh deliberate actions only. No replay of old commands/gestures/setpoints. G1–G3 and physical tests remain NOT TESTED; use approved grouped verification, no separate infrastructure.
