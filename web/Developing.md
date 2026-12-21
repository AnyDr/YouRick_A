# Operator HUD — development handover

## Current checkpoint · 21 December 2026

- D02.A–C approved; D02.D planned visual screen set implemented in 0.1.11-dev. Owner supplied iPad screenshots for HUD-00–09. No operational qualification.
- [Screen index and current visual references](../docs/en/20_Operator_HUD.md).
- [Implementation contracts and environment evidence](../docs/Build_Development/01_Operator_HUD/ImplementationContracts.md).
- [Preview verification and detailed gaps](../docs/Build_Development/01_Operator_HUD/PreviewVerification.md). [Exact prior implementation handover](https://github.com/AnyDr/YouRick_A/blob/3fc5048a1d6f64240ce3ff8193d93010634ca192/web/Developing.md).
- [Detailed design and progress index](../docs/Build_Development/01_Operator_HUD/Developing.md).

## D02.D.02 — Data Registry foundation

- Canonical [registry](../contracts/data_registry.json), schema version 1 / registry revision 1: 15 Computing and Network Data IDs. Logical types: boolean, integer, float, string, enum and object. Unit null means dimensionless/unspecified. Initial periodic interval 1000 ms, freshness limit 3000 ms, provisional until measured.
- [Reader and validation](backend/app/data_registry.py): strict metadata, unique IDs/JSON keys, supported versions/policies, finite interoperable JSON values, explicit null, immutable metadata and no coercion. Integer values are limited to the exact browser JSON safe-integer range. Object validation checks JSON compatibility, not yet specific domain-object fields. PREVIEW_READ is metadata only, not a permission grant.
- Isolated [unit checks](tests/test_data_registry.py): 10 tests passed on the development executor (Python 3.12.16); owner reported 10 tests / OK on Pi 5. From repo root: `PYTHONPATH=web/backend python -B -m unittest discover -s web/tests -p test_data_registry.py -v`.
- No runtime wiring, API or screen changes. Existing OS endpoints remain untouched; CPU utilization/cores and other value normalization will be connected in the LIVE integration block. Fan RPM is registered as integer; normalization must be explicit. No physical commands, TEST fixture, role/lease, SDH or new dependencies. Data Validity, Source and Freshness behavior are next, then TEST fixture and shared State Store. Update policies are metadata only at this stage.

## D02.D.03 — Data validity, provenance and freshness

- [Data state](backend/app/data_state.py) provides all seven agreed validity states, independent LIVE/TEST/null source and MEASURED/CALCULATED/REPORTED/CONFIRMED_APPLIED/FIXTURE provenance. Registered value validation; VALID/STALE require a value, unavailable/invalid/unknown/uninitialized never expose rejected values. Explicit producer and UTC times where known. No invented measurement time or age.
- Freshness evaluated from the registered limit, using monotonic receipt time and source-established measurement age when available. `age_ms` is physical measurement age only if known; `received_age_ms` separately bounds receipt silence. Equality with limit is STALE. Publication and wall-clock changes do not refresh samples. Explicit LIVE loss produces a latched replacement record preserving last-known value; only a new validated sample can replace it. The future gateway/store must retain the replacement and reject old generation/sequence/replayed samples; no actual link-loss detection or transport implemented.
- TEST records require FIXTURE provenance, do not expire and cannot carry actual measurement time/age. This is logical validation, not source assignment or a fixture loader; actual LIVE/TEST selection and isolation remain block 04 and later gateway work. No authorization decisions, hardware control or new dependencies.
- Isolated [unit checks](tests/test_data_state.py): 16 new tests + 10 registry tests passed on executor Python 3.12.16; owner reported 26 tests / OK on Pi 5 (0.024 s). From root: `PYTHONPATH=web/backend python -B -m unittest discover -s web/tests -p 'test_data_*.py' -v`. No runtime wiring, API, scheduler or HUD changes. Next block 04: agree static TEST fixture selection and values, with no automatic LIVE fallback.

## D02.D.04 — Static TEST fixture

- Owner approved 24 illustrative numeric TEST values covering Power, Motion, Navigation, Peripherals and Wi-Fi RSSI. [Registry](../contracts/data_registry.json) now has 39 entries, schema 1 / registry revision 2; 15 earlier LIVE IDs preserved unchanged. New IDs have provisional 1000/3000 ms periodic/freshness metadata for later LIVE integration; these intervals do not expire static TEST data.
- One [fixture](backend/app/config/test_data.json) and [loader](backend/app/test_fixture.py). Values are explicit registered TEST assignments; loader requires the complete configured LIVE ID set even if those producers are offline, rejects overlaps, unknown/duplicate IDs, invalid headers/types/nulls, and returns validated TEST/FIXTURE records atomically without measurement timestamps. No health-based source selection. Source assignment, publication and display are not yet wired; gateway must provide full LIVE assignments, never infer them from successful samples.
- No simulated safety/readiness, lease, physical execution, mission records, camera availability or saved captures. Drafts remain local. Power (W) is not a separate fixture value. No new dependencies, runtime endpoints, scheduler or HUD changes.
- Isolated [unit checks](tests/test_test_fixture.py): 10 new fixture tests plus 26 previous tests passed on executor Python 3.12.16; owner reported 36 tests / OK on Pi 5 (0.053 s). Prior registry-test revision assertion now uses the declared revision to support intentional registry updates (previous ID/type checks retained). Root command: `PYTHONPATH=web/backend python -B -m unittest discover -s web/tests -p 'test_*.py' -v`. Next: shared Web State Store design and implementation.

## D02.D.05 — Shared Web State Store foundation

- [Store](frontend/src/store/webStateStore.ts) and [React provider/hooks](frontend/src/store/WebStateProvider.tsx): one instance per application provider, Registry and Telemetry only; other approved logical sections deferred until their actual contracts. No new dependencies.
- Validated immutable registry/assignment and data snapshots; exactly one latest record per registered ID, selective subscriptions, atomic batch admission before any notification, no notification for identical data, explicit unsubscribe and cache reset. Full registry replacement clears all cached telemetry (including same revision during resync); unchanged registry metadata retains snapshot identity. No physical state inference or client source selection. Source assignment supplied by future Backend independently of reachability; conflicting TEST/LIVE records rejected. Gateway still responsible for generation, sequence, role invalidation and replay admission.
- [Node checks](tests/test_web_state_store.mjs): 15 passed on executor Node 24.24.0, including 500 repeated updates with bounded record count, rejected partial batch, source conflicts, immutable snapshots, reset, subscription cleanup and notification isolation. All 36 Python contract tests passed again. Owner reported Pi 5 Python 36/36 OK and TypeScript/Vite production artifacts; preceding Node command exited successfully in the supplied && chain, though its detailed summary and the final Vite exit line were not pasted. Executor lacks installed frontend compiler/dependencies; owner performs target build. From root: `node --test web/tests/test_web_state_store.mjs`; `PYTHONPATH=web/backend python -B -m unittest discover -s web/tests -p 'test_*.py' -v`; then `cd web/frontend && npm run build`.
- Provider is not mounted and hooks are not used by existing screens yet. No runtime data delivery, API, polling, age scheduler, hardware controls, authorization or UI changes. Next block 06: subscription/update policy; existing screens and draft state kept unchanged until planned integration.

## D02.D.06 — Subscription demand and registered update rates

- [Subscription Manager](frontend/src/services/subscriptionManager.ts) aggregates Core/Operational/Screen/Extended consumer demand into one desired subscription per configured group. Fastest requested interval clamped to the permitted group minimum; explicit per-group consumer bound supplied by integrator (no qualified production cap assigned). One release timer per idle active group, 3000 ms grace, cancellation token for queued callbacks. Revoke/reset remove demand immediately, invalidate handles and block reacquisition until a new explicit access context. Inspectable plan is local demand, NOT a transport ACK.
- [Registry](../contracts/data_registry.json) revision 3 updates 21 existing IDs to the approved visual cadences in ApplicationShell §06: speed/attitude/moving PTZ 100 ms; distance/clearance/current 200 ms; voltage/Wi-Fi RSSI 500 ms; storage 5000 ms; remaining OS interface snapshots and other values unchanged at 1000 ms. Freshness limits provisionally three times intervals. TEST remains static. Schema 1 and all 39 IDs/fixture values unchanged; original fixture test now accepts intentional registry revision increments.
- [Node checks](tests/test_subscription_manager.mjs): 13 new checks + 15 previous store checks passed on executor Node 24.24.0, including 500 repeated subscribe/release cycles, exact 3000 ms grace, rate clamping, bound and revocation. 36 Python contract tests passed again. Target check pending. From repo root: `node --test web/tests/test_web_state_store.mjs web/tests/test_subscription_manager.mjs`; `PYTHONPATH=web/backend python -B -m unittest discover -s web/tests -p 'test_*.py' -v`; then `cd web/frontend && npm run build`.
- No mounted manager, network polling, WebSocket, transport acknowledgement, acquisition/delivery scheduler, immediate critical-event path or UI change. Group definitions, source limits and actual transport reconciliation depend on later integration. Next: block 07 LIVE OS data integration, including shared registered-source routing and freshness without LIVE-to-TEST substitution.

## Next work

1. Complete D02.D data foundation blocks 07–09 in agreed order. Owner-deferred Viewer refinements and agreed direct media entry; visual regression, especially tray LIGHT/status overlap and scroll boundaries.
2. Session/role/lease, shared data validity and independent protective/critical event path.
3. Mission START/PAUSE/FINISH/context semantics; offline Turbine Catalogue and separate metadata/media sync design.
4. Actual subsystem data/commands, camera/video/storage and configuration registry integration. G1–G3 and physical tests remain open. No automatic replay or fake readiness.

## Update rule

Keep this handover current; record historical evidence in Git and Engineering History, screen-specific requirements in chapter 20. Build and target verification by owner. No runtime change in the unmounted data foundation and subscription blocks.
