# D02.A · Operator HUD — approved design

> **Implementation status (24 Dec 2026):** existing code is authoritative for Preview behavior. [Current checkpoint](../../../web/Developing.md). The remaining design describes the intended complete system, not evidence of implementation or qualification.

[Русский](Overview.ru.md) · [Progress](Developing.md) · [Acceptance](../../en/18_System_Integration.md)

18 Dec 2026 · Design review against main 1531000. Implementation and all checks are NOT TESTED. Use this baseline for D02.B. The grouped runs below replace the 18 separate HUD runs. They do not qualify physical subsystems.

## A.01–02 · Data and control

- Pi 5 serves the local Web HUD. One shared frontend store and one subscription per data group per client. HTTPS/WSS JSON, separate video. After session checks get capabilities and a fresh snapshot, then baseline subscriptions plus view-specific deltas. Remove unused subscriptions. Resync on gaps, restart or reconnect. Never replay old commands.
- Backend supplies LIVE from SDH and individually marked TEST values editable on Pi without restarting HUD. Separate source from availability, age and validity. A missing LIVE source never falls back to TEST. Keep TEST out of real telemetry, mission records, permissions and actuators. Early UI tests have no physical dispatch path.
- Browser handles rendering, input and navigation. Backend handles sessions, validation and routing. SCH, SSM, Robot Logic and services own authorization, protections, execution and confirmed state.

## A.03 · Navigation and recovery

- Persistent SPA shell, shared HUD-02/03 video, auxiliary views on demand. Retain tab, scroll and filters. Drop gestures and stale setpoints. Pause unused client video without interrupting capture. First connection opens HUD-01. Confirmed documentation gaps alone permit MAN and AUTO subject to all operational checks per [HUD-01](InspectionSetup.md).
- In-app navigation neutralizes MAN. Authorized AUTO continues on permitted auxiliary views while supervision and operating conditions remain valid. Current Activity stays in the tray. On auxiliary views during RUN/PAUSE show Mission Control Bar below the tray, shifting content only while visible. Keep PAUSE/FINISH accessible. Verify each layout under forced UI states without granting commands.
- Archive viewer during RUN retains tray and mission controls. From Detailed Inspection or archive in PAUSE/IDLE use full screen with close and critical alerts. Closing restores context only. Leaving a draft or cancellable operation prompts for discard/cancellation. Cancel only on confirmation, await outcome and finish protected writes.
- Background, lock, controller loss or expired lease trigger a robot-side stop with watchdog fallback. Active mission to PAUSE, otherwise IDLE. Confirm standstill and holding separately. No automatic resume. Compliant hold, slope behavior and retrieval on power/CAN loss require protected bench verification. Evacuation is one explicit operator activation, pause, checkpoint, stop, course camera, lighting and traction inhibit before release. No second rope prompt. Physical retrieval remains independent.
- Hold INSPECT to pause a running program. Confirm standstill and restricted manual control transfer. Preserve context per [HUD-02](MainHUD.md). NAV CAM stays in HUD-03. Close returns to HUD-02 in PAUSE or IDLE. MAN reports missed stations for operator action. Explicit AUTO RESUME targets the next required station after the last complete one per §21.

## A.04–05 · Feedback and events

- Animate interactive elements, no global touch marks. Continuous and parameter controls use natural feedback and confirmed values. Latest valid setpoint wins. Discrete commands use a thin outline, no double submit. Distinguish receipt, authorized limit, applied value and measurement. Reconcile timeout by operation ID. STOP does not wait behind ordinary commands. Explain disabled actions. Manual shutter sound follows durable save only.
- Tray triangle opens active Events. Green OK only with reliable healthy state, yellow for WARNING/DEGRADED, red for CRITICAL, grey ? for unknown. Pulse for new issues, steady after ACK, pulse and sound again on escalation. Group known dependencies and repeats. ACK never clears protection. Bulk ACK excludes critical/emergency. Explicit E-STOP indication. Keep routine feedback local, optional short notices. Warning sound, critical/link-loss sound and haptics where supported.

## A.06 · Profiles and permissions

- Pi owns versioned JSON. Use Data, Command, Configuration, Widget and Screen registries. Standard widgets, anchors and viewport profiles. Registered devices populate diagnostics automatically. Working screens require approved layouts. No arbitrary scripts. New widget types require code.
- Inspector: one six-digit PIN slot; Observer: three passwordless slots; Developer: one slot via separate PIN from an authenticated session. Inspector automatically receives vacant/returned logical Lease. TAKE/RELEASE only in Console; reservation 180 s without authority. No independent INHIBIT/CLEAR or persistent token; physical stop remains unqualified.
- Developer only for restricted Console and TEST fixture maintenance. Source-built layout and registered settings; invalid build inhibits control and is recovered by protected redeployment of a known working version. Retain config revision checks; no runtime HUD Editor.

## A.07 · Measurement and logging

- Measure Pi, services, Backend, network, frontend and video separately in the same run using standard Linux/SSH/browser tooling and existing diagnostics. Operational monitoring always on. No custom profiler or movable overlay. Compare equivalent load windows; counts, min/mean/max, p95/p99 and deadline misses where meaningful; separate browser timing, RTT, ACK, completion and measured glass-to-glass latency.
- Provisional targets under interaction on a compatible display: 60 FPS, p95 frame interval ≤20 ms, local feedback ≤50 ms, view change ≤200 ms, local RTT ≤30 ms, ACK ≤100 ms (all timing targets p95). Video ≥25 FPS, glass-to-glass ≤200 ms. Set conditions before measuring. No unbounded queue growth, sustained leak or lost critical events in the test. These are engineering targets, not qualified motion limits.
- Separate acquisition, SDH publication, HUD update and history policies per Data ID. PERIODIC / ON_CHANGE / ON_DELTA / ON_EVENT / DISABLED with min/max intervals and event override. Motion history 1 Hz while moving plus stops. Temperature example 1 Hz HUD, log meaningful changes at most every 5 s plus heartbeat. Record final servo positions and actual capture-time metadata independently.
- Preserve mission originals and telemetry per §3/19.J. No automatic deletion of originals. Retain initial ordinary log budgets in GB: operational 2, events 2, journald 1. Bound queues and storage, count drops, shed trace/debug first, never block protection. Dedicated high-rate incident RAM ring deferred until demonstrated need.

## A.08 · Development and grouped acceptance

D02.B Detailed Design → D02.C Implementation Design → D02.D Implementation. Track components as Layout Ready → Interaction Ready → Data Ready → Integrated → Validated. A TEST result cannot qualify a real device.

- D.01–07 — VS Code Remote SSH environment, idle reference before feature load, backend and connection, shell, data/commands, configuration/registries, widgets.
- D.08–10 — System Status first (Computing, Network, Overview, Events, then remaining tabs), Main HUD, real test camera. Include minimal setup, events, access and instrumentation early. HUD Foundation enables parallel hardware work.
- D.11–17 — Detailed Inspection and viewer, notifications, setup, settings, archive, minimal Developer Console, integrated validation as dependencies mature.

### G1 · Start, data and recovery · T001–007, T012

T001 login · T002 reauthentication · T003 Wi-Fi loss · T004 backend restart · T005 resync · T006 source loss · T007 TEST/LIVE · T012 invalid profile

One continuous Pi run. Mark idle → backend → desktop → telemetry → iPad. Check first login, remembered Operator, LIVE computing and static TEST JSON. Change TEST fixture values, remove a source and verify stale/unavailable without substitution. Interrupt Wi-Fi, recover, then restart Backend separately. Verify a fresh snapshot after each interruption, no replay. Check invalid source-built configuration rejection or protected build recovery. Add a registered test temperature through configuration without rebuilding Frontend.

### G2 · Operator workflow and permissions · T008–011, T013

T008 lease · T009 multi-touch · T010 touch loss · T011 navigation · T013 roles

Use iPad as Operator and desktop as second client. Walk setup → Main HUD → all nine status tabs → back. Exercise simultaneous axes, release one, cancel touch, open menu, lose focus. Check neutralization, panel layout and diagnostic events. Check read-only second client, explicit Developer login, denied operations and no automatic promotion. Use isolated requests for lease loss, inhibit and takeover. Verify old setpoints are never replayed. Actual braking and physical authority transfer stay NOT TESTED until bench integration.

### G3 · Video, load and endurance · T014–018

T014 endurance · T015 load · T016 video · T017 Observer · T018 monitoring overhead

Mark Main HUD → real camera → additional Observer → telemetry burst and recovery. Compare monitoring modes under the same repeatable workload. Check video loss/recovery, queue drain, latency, memory trend and event counts. Mark video path and camera version. Extend this run for endurance at major milestones only. Observer video deferred until available. A test camera qualifies only its own pipeline.

### Evidence and exit

One report and timestamped log per run. Record build, device/browser versions, roles, data sources, conditions and thresholds once. For each step record ID, expected/actual, PASS / FAIL / NOT TESTED / N/A (justify N/A) and log time or evidence link per §18. Separate injected faults by recovery markers. No separate benchmarking campaign. Mixed windows show trends only. Repeat an isolated window if a result is ambiguous, outside the target or safety-related. After local edits run only affected steps and a nearby regression check. Use short smoke/functional windows within these runs, 30–60 min for integration as needed, extend G3 to 4–8 h only at major milestones.

Foundation requires working desktop and iPad access, registry-driven JSON, authorization, navigation, tray, LIVE Pi diagnostics and TEST tabs, interactive Main HUD, resync, a real camera and recorded stable performance. Keep deferred functions visible as NOT TESTED. Physical motion, watchdog response, slope hold and emergency retrieval require dedicated §18 evidence. No hardware commands in Foundation.

## A.09 · Review against earlier chapters

D02.A takes precedence over earlier HUD text and SVG examples. Design aligned in §§12, 19, 20, 20A–F and 21. Behavior and physical performance remain unverified. D02.B.01 covers visual standards and the design system, then B.02 covers the application shell. Review HUD-00, HUD-01, HUD-02 and HUD-05 for entry, permissions, subscriptions, loss and recovery.

[Mission Lifecycle](MissionLifecycle.md) is the final D02.B policy.
