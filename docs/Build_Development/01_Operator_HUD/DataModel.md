# D02.C.02 — Data Model & State Management

> **Implementation status (24 Dec 2026):** existing code is authoritative for Preview behavior. [Current checkpoint](../../../web/Developing.md). The remaining design describes the intended complete system, not evidence of implementation or qualification.

21 December 2026 · Blocks 01–05 approved. Logical design, not wire schema or implementation evidence. [Русский](DataModel.ru.md) · [Software Architecture §19.F–I](../../en/19_Software_Architecture.md) · [Operator HUD §20.C.10](../../en/20_Operator_HUD.md) · [Robot Logic §21](../../en/21_Robot_Logic.md) · [Application Shell](ApplicationShell.md).

## 01 · Data ownership

One authoritative producer per parameter. Device/subsystem services produce measured and calculated values, SDH exposes consolidated current state, SCH owns command authorization and Control Lease, Robot Logic owns Mission and Program State, SSM owns Safety State/readiness and inhibits, Web Backend owns user authentication and session state, Configuration Manager owns robot configuration, Storage Service owns inspection originals/catalogue, Logger owns event and telemetry history. Frontend owns UI state; it is not a second authority for robot facts.

Separate confirmed Robot State, confirmed Session State, Local UI State and Draft/Request State. A requested brightness/speed is not applied or measured until confirmed by its responsible owner. Frontend may format, convert units, render, animate, process gestures and observe its connection; it must not fabricate actual device states, safety/readiness, hardware limits, control permissions, or execution results. New subsystems implement compatible registered data contracts without rewriting universal UI components.

## 02 · Logical data model

Three complementary structures:

- Data Registry: stable Data ID (e.g. `system.cpu.temperature`), data owner, datatype, unit, update policy/rate, freshness limit, access policy, schema version. Provide metadata at synchronization or relevant registry revision change, not with every sample. Reuse SDH registry; do not introduce a competing source of truth.
- Live Data: Data ID, value, validity, source/provenance and time information. The approved illustrative record was `id`, `value`, `validity`, `source`, `timestamp`; exact clock domains, encoding and envelope remain D02.C.03 and §19.F. Never invent measurement time or substitute zero for unknown/unavailable; represent absence with null. Logical types: Boolean, Integer, Float, String, Enum and Structured Object.
- Domain Objects: coherent related fields for Robot Identity, Mission, Control Lease, Hardware Capability, Inspection Point and Media Metadata. Publish related state consistently; do not make a client assemble inconsistent fragments. Original media remains separate.

For controlled parameters, keep Requested, Authorized, Applied and Measured distinct (e.g. 100/80/80/76 mm/s, illustrative only). Do not require false measured feedback where none exists. Stable identifiers and explicit versions; JSON/Protobuf and WebSocket schemas to be specified in D02.C.03.

## 03 · Data validity and provenance

Retain §19.F.3 validity: VALID, STALE, SIGNAL_LOST, UNKNOWN, INVALID, UNAVAILABLE, UNINITIALIZED. LIVE/TEST is independent of validity and value. LIVE may be measured, calculated or confirmed applied information; retain responsible producer and provenance. TEST is neither a fault nor a real measurement.

SDH checks per-parameter/group freshness independently of heartbeat. Preserve measurement/receive/publication time as available; unknown physical measurement age remains unknown. Pi uses its monotonic timeout basis; frontend tracks age of received data/link loss without assuming synchronized clocks. A heartbeat does not refresh measurement time.

HUD: actual valid value, retained last-known value explicitly STALE, SIGNAL LOST on established source loss, dash before a value, N/A for unavailable, INVALID for rejected data, violet TEST source marker. Retained last-known value cannot establish current standstill, permissions or readiness. Distinct device health, system safety state and data validity remain independent.

One static developer-maintained JSON fixture on Pi for explicitly assigned registered signals. LIVE and TEST can coexist in a screen for unimplemented signals. No automatic substitution after LIVE failure; unknown/unavailable/stale state retained. TEST never affects actual protection, actuation/dispatch, authorization, real telemetry or Mission records; no invented physical measurement timestamp. No simulator, synthetic signal generator or additional editor. Early UI tests isolated from physical commands.

## 04 · Frontend state management

One shared Web State Store per application instance: logical Connection, Session, Registry, Capabilities, Telemetry, Mission, Operations and Events sections, not separate independent stores. Components subscribe selectively to needed state; share one subscription per data group and update only affected rendering. Keep local gestures, animations, provisional slider positions, scroll and expansion in local component state; promote genuinely shared UI state to Application Shell. No Redux or additional management library without measured need.

Keep terminal preferences and recoverable scoped drafts per approved Application Shell; restore permitted UI context, not robot facts. Confirm session, role, lease, actual Mission and telemetry after restart/reconnect. Clear active commands/gestures on control/view loss as specified; reconcile operations by ID, never replay. New robot/Boot ID invalidates old confirmed authority and state; role loss removes no-longer-permitted data from active client state. Retain appropriate last-known display only with explicit stale/unknown status; no cached control authority or Mission Mirror. Scope drafts to owner, robot, Mission and object; recover explicitly without overwriting server state.

No video frames, original photos, full archive, complete history or unbounded event list in State Store. Separate bounded media/history paths and caches.

## 05 · Update and rendering policy

Device acquisition, SDH publication, Backend delivery and Frontend rendering are independent. Base periodic confirmed HUD visual refresh 1 Hz with per-parameter override; slower signals may update less often, without inventing new samples. State changes, Mission/Program transitions, command confirmation and safety state update immediately. Motion/PTZ telemetry rate individually tuned; command rate specified in D02.C.04, not derived from FPS. Video independent.

Retain Core, Operational, Screen and Extended subscriptions from Application Shell. Share one subscription per group at highest needed permitted rate, release after 3 s unless session/authority ends or immediate removal is required. Hidden screens suspend rendering and unnecessary subscriptions. Under load coalesce continuous/latest-state data, never accumulate old samples; preserve critical events and active state per approved reliable/persistent paths. Reduce secondary charts and effects first; control and safety independent of visual load.

Provisional targets: 60 FPS, p95 frame interval ≤20 ms, p95 local feedback ≤50 ms, p95 view change ≤200 ms (existing A.07 targets). Local animation may interpolate presentation between actual samples but must not fabricate measured data or command confirmations. No performance guarantee before G1–G3.

## Verification and handover

Historical design-stage verification plan (not current status). G1: registry, LIVE/TEST isolation, source loss, freshness, reconnect and selective subscriptions. G2: permissions/lease invalidation, no stale command replay; isolated from actuators until protected integration. G3: load, frame timing, bounded queues and caches, recovery with existing tools. Reuse grouped checks, no new test campaign. D02.C.03 defines versioned transport/envelopes, subscription/snapshot protocol and API; .04 defines command authorization, timing and lifecycle.



## Current approved follow-up

[Inspection Setup](../../en/20A_Inspection_Setup.md#approved-follow-up--offline-turbine-catalogue). See the new requirement; previous contracts remain valid unless explicitly superseded. Offline turbine catalogue implementation status is separate from the current data runtime.

Registry revision 4 adds one read-only LIVE object `network.profile` (active/confirmed profile and phase), owner network.management, 1000 ms interval / 3000 ms freshness. Root-verified status only, unknown if absent/invalid; no transaction identifiers or credentials. Existing Network group and role projections reused; total 40 IDs (16 LIVE, 24 TEST).
