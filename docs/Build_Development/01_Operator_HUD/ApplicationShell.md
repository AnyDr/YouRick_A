# D02.B.02 · Application Shell

> **Implementation status (24 Dec 2026):** existing code is authoritative for Preview behavior. [Current checkpoint](../../../web/Developing.md). The remaining design describes the intended complete system, not evidence of implementation or qualification.

[Русский](ApplicationShell.ru.md) · [D02.A](Overview.md) · [B.01](DesignSystem.md) · [Progress](Developing.md)

19 Dec 2026 · 01–10 approved. No implementation or test results. Numerical values are initial targets, not qualified operating limits.

## 01 · Architecture

Persistent SPA core, global UI and switchable screen container. Share connection, session, state, subscriptions, command tracking, events, navigation, input, video, layout, audio and diagnostics. Screens use registries and one store. Pi owns actual state and authorization. Cache the PWA shell for offline startup, help and diagnostics only. Isolate platform functions for a future dedicated Android terminal.

## 02 · Startup

Local initialization → configured robot → connection → authentication → version and capability checks → synchronization → READY. Either device can start first. For initial connection, retry after failed attempts with 1 s delays for the first 10 s and 3 s through 60 s; at 60 s stop automatic attempts and offer Retry Connection to start a new window. After operational synchronization, link-loss recovery uses the same early delays and then 5 s indefinitely; manual Retry after 60 s may expedite the next attempt, never overlap. Support several registered robots with separate credentials, one active target, explicit switching only. No automatic update during inspection. Optional local animated robot artwork with static fallback never delays readiness.

## 03 · Screen lifecycle

UNLOADED / INITIALIZING / ACTIVE / SUSPENDED / ERROR. Keep HUD-01/02/03/05 warm when possible. Load others on demand. Preload frequent UI without hardware action or extra streams. Suspend hidden rendering and input. Preserve tabs, scroll, filters and chart ranges. Extended diagnostics subscribe on demand while visible; no separate persistent pinning feature. Never restore gestures or permissions from cache.

## 04 · Navigation

Hide role-ineligible actions. Explain temporarily blocked actions. Guard entry and exit. Back unwinds keyboard, dialog, popup, menu then history (20 levels, no duplicate views or sibling tabs). Close returns to caller. Home clears history and opens Main HUD. Tray shortcuts open relevant diagnostics. Mission bar Quick Return restores the last valid working view, otherwise Main HUD with reason. Apply D02.A.03 without replaying commands.

## 05 · Persistence

Pi owns mission, originals, metadata, logs, configuration and layouts. Keep terminal preferences locally and credentials protected. Scope drafts to author, robot, mission and object. Offer recovery without overwriting server data, clear after confirmed save. No Mission Mirror. Use direct export per §19.J.8.4. Snapshot plus sequenced deltas, resync gaps. Separate requested, accepted, applied and measured values. Track source health independently of value changes.

## 06 · Subscriptions

Core / Operational / Screen / Extended. Share each subscription at the highest permitted requested rate, count consumers, release after 3 s unless authority or session ends. Critical events independent of screens. Delivery rates from registered configuration and source limits. Keep acquisition, protection and history independent. Priorities P0 protection, P1 control, P2 operating data/video, P3 status, P4 diagnostics, P5 background. Measure rates, traffic, gaps, drops and resyncs per client.

Initial HUD Hz · speed/attitude/moving PTZ 10, distance/current 5, voltage/power/link 2, charge/temperature/CPU/RAM 1, free SSD 0.2. Lighting and mission on change, alerts immediately.

## 07 · Video

Share CAM05 session and decoder across HUD-02/03. Separate live, preview, original and thumbnail. Trial profiles 360p15, 720p30, 1080p30 and custom. Shed secondary traffic before lowering bitrate, resolution and FPS. Recover with hysteresis. Mark delayed, frozen and lost video explicitly. Inhibit only functions requiring live video. Preserve authorized manual control under direct observation per §21. Vision selects CAM01–05 for supported live preview, last capture, fullscreen and diagnostics. Test capture requires Developer. Inspection wins. Snapshot PiP shows the last saved CAM01–04 image with ID, station, time, age and save state.

## 08 · Recovery

Track network, control, telemetry, video and session independently. Loss of Observer alone has no effect. CAM05 loss pauses AUTO and cancels existing manual chassis gestures once per detected outage. It does not lock fresh authorized manual return with direct sight of robot and path. Controller loss inhibits movement immediately on detection. Display UNKNOWN and unconfirmed stop until verified. Check robot, credentials, Boot ID, snapshot, lease, subscriptions, video and readiness. Reconcile outstanding operations by ID. Never replay commands. New boot invalidates permissions. Verify mission integrity and localization before explicit recovery.

Bench candidates · heartbeat 500 ms, warning 1 s, link lost 2 s, active manual command 20 Hz with independent 250 ms timeout. Track disconnects, RTT, downtime, freezes, gaps, recovery and confirmed watchdog trips.

**Complete Current Station** · On operator PAUSE or controller loss during an already started automatic series, finish remaining exposures at the same confirmed standstill if SSM permits, power and temperature allow, no critical fault exists and neither chassis nor PTZ must move. FINISH/internal STOP, E-STOP and protection immediately inhibit further exposures. Preserve committed work, mark incomplete if interrupted. Unless superseded by FINISH/internal STOP or protection, end in PAUSE without advancing or auto-resuming.

## 09 · Internal errors

Isolate failed widgets with a local placeholder and Retry. Preserve context and drafts on screen failure. Handle async and decoder errors explicitly. Retry read-only initialization once automatically, then wait for manual retry. Never retry actuator commands. A failed control surface clears affected inputs, inhibits dependent actions and requests a protective stop where control is lost. Pi watchdog remains independent. Never claim a confirmed stop from a UI error. Recover core through HUD-00 and full resync. Keep a bounded, deduplicated error log with time, component, operation ID where applicable, count and recovery outcome. No secrets.

## 10 · Performance and resources

Use A.07 targets. Evaluate normal video separately from degraded profiles such as 360p15. Keep responsive working views warm. Bound caches and queues. Under pressure release unused media and hidden views, reduce decorative effects and secondary graphs, then apply B.02.07 adaptation. Never delay control or suppress critical events. Set memory budgets from tablet measurements. Require stabilization under repeated equivalent cycles. Record p95 feedback, frame intervals, video latency, queue depth, memory trend and dropped events. G1 covers widget recovery and resync, G2 control failure with dispatch disabled, G3 sustained load, degradation and recovery. No new standalone runs.

## Navigation follow-up (D02.B.08)

[Updated Navigation Drawer](../../assets/20B_HUD_assets/20B_11_Navigation_Drawer.svg): confirmed role/control owner; Developer Console always visible, locked entry opens PIN, authenticated entry opens Console; role left of menu, Logout and Shutdown at bottom. See [Settings](Settings.md) for role/lease transitions. Minimal Developer Console per [B.11](DeveloperConsole.md); no HUD Editor. See [System Status](SystemStatus.md). Detailed diagnostic tables/charts hidden outside Developer UI; no new Backend gate for telemetry reads; existing protected-command authorization remains.

[Mission Lifecycle](MissionLifecycle.md) is the final D02.B policy.
