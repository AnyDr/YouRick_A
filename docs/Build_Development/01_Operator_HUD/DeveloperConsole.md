# Developer Console — minimum implementation scope

D02.B.11 — approved scope reduction, 21 December 2026. Design complete; HUD-08 visual preview implemented, operational integration and G1–G3 NOT TESTED. Supersedes earlier proposed Developer Console, TEST UI, dedicated profiling and former runtime visual editor. [§20F](../../en/20F_Developer_Console.md). [Archived rejected editor concept](../../Design_Development/Operator_HUD/HUD_Editor.md).

## 01 · Console
Developer-only entry via the existing locked Navigation Drawer item and PIN. One compact screen, four tabs: Control, Services, Configuration, System. Standard shell and existing registries; no independent database, process manager, diagnostic engine or frontend editor. [Static reference SVG](../../assets/20F_HUD_assets/20F_01_Developer_Console.svg).

## 02 · Control
Show confirmed role, exclusive Control Owner/Lease, actual motion status (unknown is not stopped), Mission state and Developer Inhibit. Existing held TAKE CONTROL / RELEASE CONTROL per B.10. INHIBIT CONTROL invalidates old setpoints/lease, requests protective stop and PAUSE independently of terminal; prevent new lease while active. CLEAR INHIBIT removes only Developer's own inhibit; never clears E-STOP/SSM/other protections or auto-restores lease/motion. Confirm standstill/readiness before takeover; former Inspector sees CONTROL OVERRIDDEN, retains live read-only control-deprived view and may explicitly REQUEST CONTROL after release. CONTROL INHIBITED BY DEVELOPER persists until cleared. Developer uses ordinary HUD-02/03 controls, no new joysticks. Existing logging and authorization remain.

## 03 · Services
Reuse HUD-05 Computing service status/readback (actual processes, not assumed logical modules), startup/health/restart counts. Only registered necessary safe Restart actions, with approved dependency/state checks, verified stop where needed, protection independent, result/readiness confirmed. No universal Start/Stop UI, arbitrary shell/root access, custom service orchestration or watchdog disable. Complex/core restart and maintenance via protected SSH/systemd following §19.L. Existing Shutdown Robot remains normal software halt.

## 04 · Configuration and System
Simple table of needed registered editable parameters, read-only actual value, draft, unit/range and apply class. Existing Configuration Manager Apply/Discard, revision validation, readback and protected constraints. No generalized calibration framework or wizards; qualify individual calibration with hardware when necessary. System: PIN change with current/new/repeat confirmation, existing config backup/recovery. No duplicate control/shutdown buttons or general Linux administration.

## 05 · TEST and diagnostics
One explicit developer-maintained JSON fixture on Pi for registered known signals; static test values, edit via protected development access, display TEST. No automatic LIVE fallback, never affect protection, real actuator dispatch or measurement/mission records. LIVE where available; unavailable/stale retained. Early UI tests isolated from physical commands. No dedicated TEST editor/profile manager, signal generator, scenario simulator or synthetic runtime fault injector. Use existing Developer-only HUD-05 Data Explorer/tables/chart/history and Events, standard Linux/SSH/browser tooling, bounded ordinary logs; keep essential measured performance criteria and grouped verification. No integrated Profiler, overlay, component gallery, high-frequency Incident Recorder or report generator. Overlay/incident capture deferred only if actual need is demonstrated, not current obligations. Do not remove independent monitoring/protection or diagnostic evidence.

## 06 · HUD source, verification and next
No runtime visual editor, Interact.js dependency, runtime layout composition, drag/resize, arbitrary widget bindings/scripts, user layout import or dedicated layout-profile recovery system. Change React/CSS/SVG and developer-maintained static configuration in the build; Git version history and normal protected redeployment. Supported Terminal Profile, appearance/joystick settings and approved responsive layout remain; mandatory control access, fail-closed UI on bad build, reconnect/resync and source validation remain. No automatic motion on recovery.
G1: static Console layout, session, roles, basic parameter apply/readback, test JSON, LIVE loss without substitution, source-build error/recovery. G2: existing authorization/lease/inhibit/release, approved service restart constraints, no physical dispatch before bench. G3: ordinary resource/log limits, performance/stream under load with existing tools, no new campaigns. Runtime and hardware pending.
Mission Lifecycle approved; D02.C next.

