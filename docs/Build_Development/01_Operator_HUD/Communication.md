# D02.C.03 — Communication / API / WebSocket

21 Dec 2026 · Blocks 01–05 approved. [Русский](Communication.ru.md) · [Data Model](DataModel.md) · [Application Shell](ApplicationShell.md) · [§19.I](../../en/19_Software_Architecture.md). Protocol design, not implementation or test evidence. Command authorization/timing in D02.C.04; media and archive details in .05/.06.

## 01 · Communication architecture

One Pi-native Web Backend (FastAPI/Uvicorn, one process/worker); local HTTPS REST, WSS State, separate WSS Control and independent video transport. Native service boundary remains ZeroMQ/Protobuf/YCL. No direct browser access to devices. State and Control have separate queues and connection state; separation reduces contention but cannot guarantee network latency or replace independent protection. Observer uses permitted REST, WSS State and authorized video; no Control socket needed for normal viewing.

## 02 · Message structure and versioning

Browser JSON envelope: `version` (MAJOR.MINOR), `type`, `payload`; `stream_id`, `seq` and other fields only when applicable. Example of State message: `{"version":"1.0","type":"state.delta","stream_id":"stream-01","seq":1428,"payload":{"id":"system.cpu.temperature","value":46.5,"validity":"VALID","source":"LIVE"}}` (illustrative). String Robot ID, Boot ID, Stream ID, Session ID, Request ID, Operation ID and Data ID; IDs distinguish identity, generation, authentication context and correlation. Identity in payload is not authentication. Per-stream sequence; no global sequence. Missing sequence triggers resync. Number only dispatched messages after filtering/coalescing. Backend restart changes stream generation, Pi restart changes Boot ID. Keep JSON integers representable without loss; use strings where needed.

Separate Application Version, Protocol Version, Schema Version, Registry Revision, Configuration Revision. MINOR compatible additions; MAJOR breaking changes need explicit compatibility/migration. Ignore unknown optional compatible fields; do not arbitrarily interpret unknown critical states or commands. Retain measurement, receive, publication times, UTC for logs and monotonic timeout/age; propagate age only where known, no cross-device clock assumptions. Backend maps JSON to Protobuf without duplicating domain semantics. Native version/field numbers per §19.I.8.

### C02.01 · Envelope contract (implemented, isolated)

- [Backend codec](../../../web/backend/app/protocol.py) emits `1.0`; accepts canonical same-major MAJOR.MINOR versions of known message types and preserves unknown optional fields for compatible receivers to ignore. Unknown types/major versions fail closed. No payload schema or authorization is implied by envelope admission.
- Initial REST success types: `rest.info`, `rest.registry`; both have object payloads and no stream fields. REST errors retain the documented `{"error":{"code":...,"message":...,"request_id":...}}` shape; omit request ID if unavailable. The same object is the payload of `state.error`. Stable codes and fixed non-sensitive message text are defined in the codec.
- Server State messages (including hello, heartbeat and error) require Stream ID and a positive safe-integer `seq`. Every dispatched server message is sequenced; caller owns ordering, starting at 1 on a new stream. Client subscribe/unsubscribe/resync require the current Stream ID, no server sequence; receiver explicitly allowlists direction/type. Initial heartbeat is server-to-client; possible client probe/echo and the timing model are resolved with State transport. No Control messages admitted.
- Reject duplicate JSON keys, malformed text, non-object payload, non-finite numbers, integers outside the safe JSON range, invalid UTF-8/Unicode and invalid applicable IDs. Opaque envelope IDs are nonempty printable ASCII, at most 128 characters; not credentials. Provisional wire cap 512 KiB, Delta 64 KiB, measured in UTF-8 bytes including envelope. C03 adds inbound transport limits, payload validation, rate and queue bounds, context, sequence continuity and authorization before processing.
- Boot ID is read from Linux `/proc/sys/kernel/random/boot_id`; unavailable/invalid means null, never a generated substitute. Existing Gateway generation and group sample sequence remain independent of WSS Stream ID and sequence. Robot identity, permissions and domain readiness are not fabricated.
- [Contract tests](../../../web/tests/test_protocol.py); C02.01 does not mount endpoints or sockets. C02.02 defines the concrete metadata payloads and binds the REST endpoints; C03/C04 implement State transport and Frontend integration.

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

### C02.02 · Read-only Preview REST metadata (implemented)

- `GET /api/v1/info`: `rest.info` envelope, object payload containing `robot_id` (null until configured), `boot_id` (actual Linux Boot ID or null), `backend_version`, `mode: DEVELOPMENT`, `hardware_dispatch: false`. Minimal pre-auth metadata; independent of Gateway availability. Transport guard still applies.
- `GET /api/v1/registry`: `rest.registry` envelope around the unchanged canonical Gateway registry payload (generation, registry metadata/revision, assignments and groups). Reuse the same Gateway instance and existing Preview Session Cookie; unauthenticated/expired/revoked LAN sessions receive 401. Explicit existing loopback Preview remains available without PIN. No new role or lease.
- Exact new routes are GET only; forbidden transport/method 403, missing valid Preview session 401, unavailable/unencodable registry 503, stable error body from codec; no credentials or internal error detail. Both responses no-store. Legacy status/session/data endpoints and error shapes retained; no polling or Frontend change.
- [Implementation](../../../web/backend/app/main.py) and [HTTP tests](../../../web/tests/test_data_gateway.py). No actual WSS, dispatch or production qualification.

## 04 · WSS State, subscriptions and synchronization

`/ws/v1/state` persistent per active session across screens. Types: state.hello, state.subscribe, state.unsubscribe, state.subscription (confirmation), state.snapshot, state.delta, state.event, state.heartbeat, state.resync, state.error. After authentication establish connection → hello/version check → Core subscription → complete permitted initial snapshot → apply newer deltas → synchronized. Subscription/snapshot consistency must account for updates while synchronizing. Mandatory initial data includes permitted robot, safety, subsystem, Mission, session/lease, active events/restrictions; explicit UNKNOWN is present but does not permit motion; missing required field means incomplete sync.

Snapshot = complete current state of requested groups; Delta = changed data, coherent groups updated together. One shared subscription per group, ACK effective scope and update policy based on access, capability, registry and allowed rate. Client cannot demand arbitrary rate. Preserve ordered stream, assign sequence to actual outbound messages, not dropped/coalesced candidates. On gap, reconnect, Boot/Stream ID change, inconsistent state or affected access revision: request full current Snapshot of active groups; no replay of every historical telemetry packet. Keep old data explicitly stale/unknown until resync; current critical states from reliable authoritative state, not solely event history.

Initial State heartbeat 1 s (send if no other eligible activity for that interval) and connection timeout 3 s, provisional for G1/G3; not control/protection timeout. Heartbeat confirms Backend link only, not freshness of measurements or actuator response. Do not equate transport liveness with subsystem health.

### C03.01 · Preview WSS State admission and lifecycle (implemented)

- `/ws/v1/state` upgrades only after transport (WSS, configured private network and exact Host), exact single Origin and existing Preview Session Cookie checks. HTTP guard is not relied on for socket protection. Explicit local Preview permits WS only from loopback with literal local Host and matching HTTP Origin; no LAN bypass. No session token in JSON or logs.
- One active State socket per Preview session (one for local Preview), five total in the single Backend worker. Duplicate/capacity refusal before upgrade, no eviction. Admission is synchronous within the event loop; cleanup on disconnect, failure, cancellation, revocation and expiry. Idle session check interval 1 s, accept/send/close timeout 3 s (software candidates, not a safety bound). Invalid transport/auth denied before upgrade; after acceptance loss of session or unsupported inbound traffic closes with policy violation (1008). No client State or Control messages admitted in C03.01.
- `state.hello` is server message 1 of a fresh Stream ID; payload: robot_id (null), boot_id (actual or null), preview_generation, registry_revision, mode DEVELOPMENT, hardware_dispatch false. Reuse existing Gateway, do not acquire LIVE data. A hello is connection confirmation only, not completed synchronization or readiness. No subscriptions, delta, application heartbeat or resync yet.
- [Admission and lifecycle](../../../web/backend/app/sessions/state.py), shared [PreviewAccess](../../../web/backend/app/sessions/preview.py), [route](../../../web/backend/app/main.py). ASGI tests and real loopback Uvicorn WebSocket tests; actual positive LAN WSS/TLS and browser behavior remain unverified. Keep Uvicorn auto implementation, one worker; require configured frame/message limits before target WSS activation (512 KiB protocol cap; queue/backpressure enforcement depends on actual Uvicorn implementation and is verified in C03.04). No changes to existing HTTP Preview routes or Frontend.

### C03.02 · State Subscription & ACK (implemented, no publication yet)

- Client `state.subscribe` payload: `{"group":"computing","interval_ms":100,"request_id":"r1"}`; `state.unsubscribe`: `{"group":"computing","request_id":"r2"}`. Envelope must carry current Stream ID, no client seq. Request ID optional, validated opaque string; echoed only when valid. Subscribe requires an explicit interval; unsubscribe has no interval field.
- Server `state.subscription` payload: `{"group":"computing","active":true,"mode":"PERIODIC","interval_ms":1000,"request_id":"r1"}`. Effective policy from canonical Gateway group metadata. PERIODIC interval is positive integer milliseconds (at most existing Browser timer range 2^31−1), clamped to registry minimum; STATIC requires null. Unsubscribe ACK has active false and null interval. Retains group identity, mode and effective rate; membership already defined by Registry.
- One active entry per allowed group in the connection-local [SubscriptionPlan](../../../web/backend/app/sessions/subscriptions.py), bounded by the four configured groups, idempotent update/release. Unknown group or invalid typed request → `state.error`, previous plan unchanged. Invalid envelope/unsupported type or wrong Stream ID → error and policy close, no action. Control/resync not admitted yet. Single sender sequences all ACK/error messages after hello; session rechecked after receive and before send, old revoked context cannot process new requests. Connection disposal drops its plan; no acquisition or scheduler.
- [State handler](../../../web/backend/app/sessions/state.py), [plan tests](../../../web/tests/test_state_subscription.py), [ASGI tests](../../../web/tests/test_state_connection.py), [loopback WS tests](../../../web/tests/test_data_gateway.py). ACK is not Snapshot, measurement, control authority or readiness. C03.03 defines actual Snapshot/Delta publication; full transport limits and resync C03.04.

### C03.03 · State Snapshot & Delta (implemented)

- After a successful subscribe ACK, the first available group sample is sent as `state.snapshot`; subsequent samples as `state.delta` only if their sample_sequence is strictly greater than the last published value for that subscription. Both carry the complete coherent group in the existing Gateway snapshot shape: preview_generation, registry_revision, group, sample_sequence and records. Stream seq orders all sent messages independently of sample_sequence. No per-field diff or separate state cache.
- Each active group has one publication cursor and monotonic next due time. PERIODIC attempts follow the effective interval (computing/network at least 1000 ms, storage 5000 ms); STATIC test is attempted once per subscription activation. Duplicate subscribe does not reset a cursor; unsubscribe removes it, new activation starts with Snapshot. No unsolicited acquisition. Unsubscribe ACK prevents publication from the removed subscription, including an old in-flight read.
- Read through the same DataGateway and shared latest-sample cache as REST. One in-flight Gateway call per registered group across State connections (at most four); one pending read per connection, no queued history. Gateway reads off the event loop; a connection waits at most a provisional 2.5 s before treating its group attempt as unavailable, without cancelling/replacing the shared running read. Other groups can proceed afterward; a slow group can delay this connection's other groups up to this wait. This is not a physical or hard real-time deadline.
- Group-specific `state.error` carries group and the existing error object; identical errors suppressed until a newer successful sample. Other groups remain subscribed. Recovery requires a newer sample; no TEST substitution. Session and ordered sender guards unchanged.
- See [State handler](../../../web/backend/app/sessions/state.py), [SubscriptionPlan](../../../web/backend/app/sessions/subscriptions.py), [ASGI checks](../../../web/tests/test_state_connection.py), [loopback WS](../../../web/tests/test_data_gateway.py). C03.04 still owns application heartbeat, resync and actual transport limits. No Frontend change, LAN WSS activation or Control dispatch.

### C03.04.01 · State Heartbeat (implemented)

- Server-only `state.heartbeat` carries the normal version, current stream_id, next seq and empty payload object. Send when 1 s has elapsed since the last successful State send (hello, ACK, snapshot, delta, error or heartbeat). Prefer ready ACK/data/error; use the existing event-loop wait deadline and single ordered sender, including while a Gateway read is pending. No new sender, periodic acquisition or history.
- Authorize before sending; existing send timeout and session cleanup apply. The 1 s idle interval is a software candidate, not an end-to-end delivery guarantee. Heartbeat indicates Backend link activity only, does not update sample_sequence, record timestamps/validity/freshness, synchronization or control authority. Browser-side 3 s State connection timeout remains C04. Resync and transport caps remain C03.04.02/.03.

### C03.04.02 · State Resync (implemented)

- Client `state.resync` carries current stream_id, no client seq and payload `{"request_id":"resync-01"}` (required opaque ID). Requests apply to all currently active groups; group/interval override or empty plan is INVALID_REQUEST. Session and stream checks unchanged. No separate ACK: for each active group, one correlated `state.snapshot` (request_id in payload) or group `state.error` (request_id inside existing error object). Unsubscribe ACK cancels that group's pending response; newly subscribed groups are not part of the old request. Reject overlapping resync with RATE_LIMITED without mutating its plan. No history or queue; cadence limit remains C03.04.03.
- Reuse the current SubscriptionPlan and Gateway, including any pending shared read. Mark active entries for Snapshot and due now, without altering rates, last published sample_sequence or error latch. Same stream and continuous server seq; heartbeat/normal messages can interleave. STATIC gets one additional attempt for an explicit Resync. No mutation of the Gateway payload; correlation is added to the outgoing copy.
- A same-sequence cached sample may be sent as correlated Snapshot only if no group error is latched. It cannot refresh telemetry age/validity in C04. A lower sample or same sample after a latched error returns a correlated group error, never a successful recovery. A failed Resync attempt ends its correlation; subsequent strictly newer successful PERIODIC sample is Snapshot even if a cursor already existed. STATIC failure can be retried explicitly. Preserve last-known data with its real validity and age; transport synchronization is not robot readiness.
- C04 must reconcile the expected active group set and per-group correlation, validate generation/revision and continuous sequence after the resync boundary, preserve source/freshness latches, and reconnect if subscription scope is uncertain. No browser/runtime change here.

## 05 · WSS Control, reliability and limits

`/ws/v1/control`; types control.hello, control.request, control.setpoint, control.heartbeat, control.receipt, control.error. Receipt = receipt only, not SCH authorization or actual execution. Confirmed outcomes/values via WSS State. Discrete calls (START/PAUSE/FINISH/CAPTURE/PTZ HOME) tracked by Request ID and operation result, query/reconcile rather than blind repeat. Continuous Motion/Slide/PTZ: latest valid value wins, bounded/coalesced pending values, coherent motion vector; TTL, authority, timing and lifecycle in .04.

Provisional upper sizes of JSON messages: Continuous Setpoint 4 KiB, Discrete Command 16 KiB, State Delta 64 KiB, State Snapshot 512 KiB. Validate before processing; adjust after measured sizes, split oversized snapshots by consistent data groups rather than unbounded increase. No video/original images in these channels. Bounded per-client/per-class queues; coalesce telemetry, limit secondary traffic for slow client without blocking others, reject discrete overflow, discard expired setpoint, resync inconsistent state. Control channel failure invalidates old control data and invokes approved protective response, not an assumed physical stop. Keep independent Network, State, Control, Video and Session health. P0/P1 priority software paths and local/hardware protection independent of UI; WebSocket availability is not a safety guarantee.

Reconnect: Robot/Boot ID, session, State resync, fresh permission/lease checks, reconcile incomplete operations and allow fresh deliberate actions only. No replay of old commands/gestures/setpoints. G1–G3 and physical tests remain NOT TESTED; use approved grouped verification, no separate infrastructure.
