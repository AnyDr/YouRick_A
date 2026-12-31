# Operator HUD — development handover

## Current Computing checkpoint — 31 December 2026

Owner-approved removal of the redundant two-second HTTPS session check only during confirmed AUTHENTICATED + READY State WSS. Keep pre-auth status, explicit login/logout/elevation/return, failed/recovery checks and the existing server-side session validity/role fences (State checks at most one second apart at idle, and on sends/receives). After recovery require one fresh role confirmation for the replacement stream before work; a prior in-flight GET does not suffice. No new transport/authority or motion-control changes. Isolated session tests 24/24 PASS, one-hour simulated stable session has no background GET (old implementation fails with 1,801 calls including initial); selected non-backend Node checks PASS. Owner target `CORE KISS QUALIFICATION COMPLETE` confirms existing regression/build wrapper completion; runtime source `5cbc552`, unified release `core-kiss-optimization` applied READY (only Web dist and SDH binary). Healthy authenticated session: 0 HTTP session requests in 60 s; Web CPU 9.79% → 9.51% of one core (individual stationary samples). Owner accepted the reconnect check; new exhaustive all-role physical and long-run availability qualification not claimed. Freeze the scoped optimization. [Computing handover](../docs/Build_Development/02_Computing/Developing.md).

## Current Motion checkpoint — 31 December 2026

Registry 11, authorized LIVE MAN idle commissioning on original DJI Mecanum, actual velocity/wheels/IMU/battery/status; owner accepted Drive/Slide/Direct Yaw/pivot and last expiry correction at `c353035`. Current contract and residuals: [Propulsion](../docs/Build_Development/03_Propulsion/Developing.md). The earlier evidence below is historical; no reactivation of old TEST-only gating, feedback faults or ACK-derived input freshness. Further Web session outage is shared TD-07/24, not a confirmed Motion cause.

## Current operational checkpoint — 28 December 2026

Source baseline `2cc1be7` Registry 10 / Command 7. Owner accepted Vision selection/preset and revised main/login UI, bench power reboot/reconnect, profile switch and confirmation with Control, hostname `yorik-a.local`. Actual CAM01 diagnostic archive/Viewer; TEST sample project, Completeness and Export presentation are not connected to Mission/export actions. Safari preview remains deferred; reported multi-terminal outage and Windows hostname lookup failure have no confirmed cause and are owner-deferred until operationally material. S01.A persistent system journal verified; S01.B watchdog changes deferred; S01.C.1 isolated Logger target PASS; C.2.1–2.2 native TEST client/owner hooks target PASS. C.2.3 activation PASS; native ownership lifecycle fix target PASS; owner supplied actual Inspector Events History screenshots (19 records / 2 critical). C.3 read-only Events deployed to Inspector, Developer route source-tested, no Observer grant; UTC correction target PASS (all three UTC sources, owner confirmed); distinct Safety/Computing tray owner-accepted on target, full role/operational outage qualification and C.4 retention/load remain open. See [current Logger handover](../logger/Developing.md). [Canonical audit](../docs/Build_Development/EngineeringAudit.md). No repeated visual rewrite or transport changes without evidence.

## Current implementation boundaries

- [Software architecture](../docs/en/19_Software_Architecture.md), [HUD design](../docs/en/20_Operator_HUD.md), [Data Model](../docs/Build_Development/01_Operator_HUD/DataModel.md), [Communication](../docs/Build_Development/01_Operator_HUD/Communication.md), [Command Control](../docs/Build_Development/01_Operator_HUD/CommandControl.md), [Video & Media](../docs/Build_Development/01_Operator_HUD/VideoMedia.md), [Storage/Mission/Sync](../docs/Build_Development/01_Operator_HUD/StorageMissionSync.md), [Terminal/Deployment](../docs/Build_Development/01_Operator_HUD/TerminalDeployment.md) govern requirements. Detailed screen specifications are indexed in the [HUD development index](../docs/Build_Development/01_Operator_HUD/Developing.md).
- Retain the approved TypeScript/React/Vite SPA, original SVG/Lucide, HTML/CSS and shared design tokens; ECharts only where needed. One FastAPI/Uvicorn/Pydantic process/worker, HTTPS REST, separate State/Control WSS and media transport. No Electron, Flutter, Next.js, Three.js, Tailwind, Material UI, Redux, GridStack, Redis or Docker for HUD; no simulator, runtime HUD editor, custom profiler, additional frontend server, cloud dependency or new service without requirement and approval. The existing ROS 2 Navigation container is unaffected.
- One shared application store per client; application shell/screens/components/services/store separated, selective demand and screen subscriptions, preserve state across screens; local gestures/rendering independent of network cadence. Reuse shared tray, controls, dialogs, menu, sliders, inputs, notifications, media viewer and graphs. Browser holds presentation, local drafts and gesture state; Pi owns confirmed facts, authorization/lease, mission, applied settings and original media. No fake LIVE or fallback to TEST.
- Web serves compiled assets and acts as session/telemetry/command/media/configuration gateway; commands via SCH only, SDH is the confirmed data source, SSM/executor protections independent. Bounded delivery and slow-reader isolation; no replay, hardware access, second archive/processor or registry. One Inspector, up to three Observers, one Developer; access role distinct from exclusive Control Lease.
- Owner builds on Pi via VS Code Remote SSH, isolated Web Python environment and project-local Node packages. [Pinned Python requirements](backend/requirements.txt), [frontend manifest](frontend/package.json), [lockfile](frontend/package-lock.json). Node/npm are build-only, no OS/dependency changes without review; Pi serves deployed static release. Pinned compatible dependencies and license/provenance checks; no automatic deployment. Version activation at IDLE, explicit owner approval, known working release retained. Preserve credentials and operational data outside Git. Environment versions and original installation checks are historical evidence, not a normative version promise.

## Outstanding UI and integration work

- S01/TD-07/24: persistent journal verified; preserve bounded diagnostics; active investigation of multi-terminal outage and Windows hostname failure deferred unless operation is affected. Bounded reconnect with same-cookie and fresh snapshot remains a general qualification item. Android/iPad hostname works; Windows name resolution failed independently of Firefox (numeric TCP works); no change to robot networking prescribed. 
- S02/TD-15/17: authoritative Inspection Setup / Mission, identity/history and TABLET identification photos, START/FINISH/completeness and verified Detail Context; real camera/lighting/motion permissions and feedback only as qualified. Preserve approved local warnings, timing and appearance; no new visual rewrite.
- S03/TD-14/32: actual archive/Completeness/Export, verified catalogue and historical read permissions; sample project and TEST tree remain clearly separate. Non-destructive persistent annotations, real media navigation/retake and recording need existing media/mission contracts, not parallel state.
- S04/TD-17/31: remaining actual wheel/profile, settings, audio, peripheral and terminal data, and Developer diagnostics; unknown/unassigned stays explicit. S01 Logger supplies Events; no fake status. MainHUD is CAM05 only, diagnostic CAM01 popup remains separate; Safari preview deferred under TD-13.
- S05: actual browser/terminal compatibility, remaining Viewer and applicable HUD integration checks, resource/cadence measurement, G1–G3 and physical gates as appropriate. Record Mission Video remains OFF default, segmented native CAM05 recording independent of reduced live feed, START/FINISH in MAN/AUTO and survives PAUSE/RESUME and tablet loss; REC only confirmed, gaps/failures explicit. NORMAL 720p30, LOW 360p15 and HIGH 1080p30 / Custom are proposed live profiles, WebRTC/H.264 primary candidate, MJPEG diagnostic fallback; actual formats/concurrency to be qualified, not a transport change now. Reopen accepted UI only for a confirmed defect or approved requirement.

Original approved [D02.C stack, design and environment evidence](https://github.com/AnyDr/YouRick_A/blob/0a4ded999bfb43556d39f00191ff37e8218f31ed/docs/Build_Development/01_Operator_HUD/ImplementationContracts.md) and [D02.D preview verification/gap review](https://github.com/AnyDr/YouRick_A/blob/0a4ded999bfb43556d39f00191ff37e8218f31ed/docs/Build_Development/01_Operator_HUD/PreviewVerification.md) remain pinned. Use governing screen/design contracts and the active audit rather than treating historical Preview gaps as present faults.

## Evidence and history

[Full pre-cleanup handover](https://github.com/AnyDr/YouRick_A/blob/0a4ded999bfb43556d39f00191ff37e8218f31ed/web/Developing.md) — exact earlier decisions, measurements, source links, test qualifications and superseded steps; not an active backlog. [Engineering history](https://github.com/AnyDr/YouRick_A/blob/0a4ded999bfb43556d39f00191ff37e8218f31ed/docs/ENGINEERING_HISTORY.md). Keep this handover current; do not copy the history back into it.

### Safety / Computing tray (28 December 2026)

- Computing replaces Pi 5 (microchip); existing uptime/RAM/filesystem capacity evaluation and Computing navigation unchanged. It does not imply full robot health. Safety replaces SYS (shield), current valid LIVE CALCULATED SSM only: gray question if unavailable/stale, yellow exclamation for current restriction (SCH ACK identified separately). Green/check and red/exclamation reserved for future qualified SSM states. History does not drive current safety. Active Only keeps the actual SSM health UNKNOWN. Observer loses redundant SYS shortcut and safety group demand; other existing access unchanged.
- One static-only [release](../deployment/logger/release_tray.sh) over exact applied UTC archive, retains previous static tree, no service restart or backend changes. Logout before exchange; reload after success. Rollback: `sudo /usr/bin/python3 -I -B deployment/logger/update_tray.py rollback` before UTC rollback. Local 36 frontend presentation/source checks and 10 deployment unit tests PASS; Owner confirmed the updated HUD works and closed the item on 28 December 2026 (`b4329d1`); no separate target test output supplied.

### Motion telemetry projection (29 December 2026)

- Target native Motion telemetry-only cutover APPLIED and all four existing Motion IDs VALID after DJI power restoration and coordinated restart. Web source binds DJI SOC (1 Hz) and measured X/Y velocity and yaw rate (10 Hz) to existing SDH consumer/shared WSS. 30 LIVE assignments, 20 unassigned Registry IDs, 20 isolated TEST fixtures. No new Registry IDs, polling channel, Observer access or motion commands. DJI charge, Actual X and Motion/Power panels display valid LIVE data only; stale/unavailable values are explicit. Source checks only; Web release, target build and browser acceptance pending. Preserve native service identities and prior Web artifacts in deployment.

- Web-only [release wrapper](../deployment/motion/release_web.sh) and [installer](../deployment/motion/web_release.py) prepared. Full isolated regression and frontend build on target before atomic whole-Web directory exchange, changing only the candidate gateway and static dist; archive prior tree, restart Web only, retire/reissue Web grant. Existing native Motion/SCH/SDH, Logger, network, unit files and credentials unchanged. Logout/re-authentication required. Explicit rollback before earlier Motion/Logger releases. Five local installer tests PASS; target execution not yet run.

- Target full backend regression at `0d186e9`: 348 tests, one failure before installation. Reproduced locally: Ownership visibility fixture omitted the required capture_revision field; the real watch retired on AttributeError before publication. Test fixture only corrected to exercise independent capture and Ownership revisions, preserving the original two-snapshot and expiry assertions. All eight native session/visibility tests PASS locally. Full target rerun pending.

- Follow-up: target reached frontend regression, with a stale no-argument CoursePlaceholder source assertion. Corrected to require the existing showReticle binding (Observer remains false). Local broader regression also reproduced an outdated Control payload fixture missing Power fields; use generated OwnershipSnapshot on Pi and explicit absent-operation stub only without generated wire. All 234 frontend tests PASS locally (no skips; includes loopback HTTP/WSS; native contract payload uses the ungenerated fallback here). No runtime changes; target full rerun and installation pending.

- Owner reports the Web release completed and the DJI charge is visible in the real HUD after installation. Battery path accepted by owner; exact release receipt, numerical agreement, motion fields and stale/loss presentation not separately supplied. Do not treat this as physical motion acceptance. Next: continuous MAN ingress in the existing Control channel with the installed telemetry-only endpoint retained until scoped bench authorization and qualification.

**Owner follow-up (29 December 2026):** incomplete Power panel, DJI battery-swap telemetry unavailable with Pi/HUD continuously running, oversized unavailable speed label causing layout displacement, and another idle HUD disconnect while VS Code remained reachable. Causes unverified. [Canonical open defect list and stabilization gate H01-F01–F04](../docs/Build_Development/03_Propulsion/Developing.md#owner-reported-installed-defects--29-december-2026-open-deferred-stabilization). Continue isolated continuous MAN ingress first; resolve and qualify link/recovery before physical HUD MAN acceptance. No runtime edits or new tests for these reports.

**H01.5.11b isolated MAN source:** existing Driver/Turn/Slide pads feed one full vector over Control WSS only in advertised TEST. Per-peer single-use Pi monotonic anchor with immutable 100 ms deadline, provisional 40 ms cadence, independent axis release, zero termination, cancellation and no automatic replay. Native busy/expired request is denied instead of queued. LIVE rejects this ingress; no installed change. Local 237/237 Node and 71 targeted Python tests PASS; actual positive generated native IPC, full target build/regression and physical qualification pending. See [Propulsion handover](../docs/Build_Development/03_Propulsion/Developing.md).

**H01.5.11b generated IPC qualification harness:** actual Web ASGI + NativeOwnership/typed client against a separately compiled native SCH TEST probe with fake MotionBridge port. Combined axes, release, deadline, State loss, recovered pair/native old-source rejection and receipt timings; no real browser/transport latency claim or physical motion. Source/syntax and previous targeted regressions PASS, actual generated-wire run pending. See [Propulsion handover](../docs/Build_Development/03_Propulsion/Developing.md).

**H01.5.11b target qualification:** actual isolated ASGI/native SCH + fake-port acceptance PASS (four expected vectors, independent release, expiry, link loss and recovery). 12 IPC receipts mean 1.683 ms, maximum 3.736 ms; not browser/Wi-Fi/CAN timing. No installed change; H01-F01–F04 stabilization next.

**DJI feedback stabilization — first HUD slice:** presentation-only fixes for rounded negative zero, compact speed validity, four battery cards and combined YBMS/YPS diagnostics, valid DJI SoC thresholds, live Overview observations. Also corrected a pre-existing misplaced `motionInput` hook destructuring in MainHUD (same TEST admission conditions, no changes to commands). Source tests pass; target Vite/TypeScript build and installed UI acceptance pending. See [Propulsion feedback completion](../docs/Build_Development/03_Propulsion/Developing.md#dji-feedback-completion--owner-approved-scope-29-december-2026).

### DJI feedback — Registry 11 source integration (29 December 2026)

The source DataGateway now projects four native Motion groups: DJI battery
(5 IDs, 1 Hz), velocity/ESC/encoder pose (9, 10 Hz), DJI IMU/attitude (9,
10 Hz), and Motion owner diagnostics (1, 1 Hz). Registry 11 retains all
50 previous definitions, adds 20, and assigns 50 LIVE IDs overall.
No Observer scope change or fixture substitution. Existing shared WSS,
initial sync, source fencing, independent freshness and reconnect retained.
Frontend regression 240/240 PASS including real loopback backend; target
generated IPC and installed migration pending. Actual UI field bindings
beyond the previously implemented four IDs are the next presentation slice.
Do not install this gateway independently of the coordinated Registry 11
upgrade. See [Propulsion handover](../docs/Build_Development/03_Propulsion/Developing.md).

**DJI feedback HUD bindings (Registry 11, source):** Power uses all five
battery fields (reported voltage, signed current, temperature, SOC and
calculated signed power). Motion shows four normalized encoder RPM values
and direction, with raw ESC data in expandable details; diagnostics show
observed owner state, encoder stop evidence and selected transport counters,
not hardware readiness. Navigation shows independent DJI IMU, attitude and
relative encoder pose, without replacing the existing unqualified fused
orientation TEST view. Overview reflects available wheel and DJI navigation
feedback. Source, producer, provenance and validity are checked; current
display requires a synchronized connection. No new polling, command routes
or Observer permissions. 246/246 frontend regression PASS, including six
new presentation/contract checks. Target TypeScript/Vite build and real
tablet layout/telemetry acceptance remain pending (frontend dependencies
not installed in the source-check environment). Deployment remains fenced
until the coordinated Registry 11 upgrade and recovery qualification.

29 December 2026 — IDLE Max Speed HUD contract (source slice).
The former local Max Speed TEST draft now uses the native SCH catalogue and
revisioned selection via the existing Control WebSocket; Start Offset remains
a local TEST draft. The UI displays only SCH readback, requires an OK receipt
and the matching next revision for confirmation, and never retries a lost
selection. No default, implicit selection, heartbeat change or motion
enablement. 53 targeted JavaScript checks PASS; Python syntax PASS. Added
adapter acceptance scenario (target Python bindings/dependencies required).
Full regression, generated-wire build and target UI/runtime acceptance pending.

29 December 2026 — IDLE continuous motion ingress (source slice).
Existing one-shot Control clock/input path accepts LIVE only when a current
native Motion profile with a selected speed is reported for the current
owner. Profile retirement/revision or ownership loss discards anchors;
native admission remains decisive. The HUD enables Drive/Turn and Slide
during connected IDLE independently of MAN/AUTO preference, without adding
a mode or changing heartbeat, input cadence, deadline, or retry policy.
Telemetry-only remains unavailable. Existing isolated TEST path is retained.
54 targeted JS and 19 Web Python checks PASS; Python syntax PASS. Generated
native adapter test and paired runtime acceptance pending. No target deployment.

30 December 2026 — KISS B4a source: authoritative SCH percentage profile (25/50/75/100%, boot default 25%). HUD displays the native readback; existing mutation revision and non-replay semantics retained. Old speed-unit fields retired, no local selection. Existing signed-zero presentation retained with alternating jitter regression. 58 targeted JS checks and 7 Python ingress checks PASS; full WEB build, generated wire and target acceptance pending. B4b latest-value WSS contract remains open. No deployment.

30 December 2026 — KISS B4b source: independent 40 ms motion credits, 100 ms server issue-time TTL, latest-only AXES and priority scoped RELEASE. First nonzero sample replaces empty BEGIN; heartbeat no longer waits for motion RPC on the ownership-event lock. No per-sample receipts, idle credits or automatic replay. 57 targeted JS, 11 ingress Python and 14 ASGI/control checks PASS in isolated source fixtures. Generated native WSS/IPC, full build and target tests remain pending. See [root audit](../MOTION_KISS_AUDIT.md), §15. No deployment.

30 December 2026 — B5 Logger HUD severity filters are independent session-local toggles (OR over selected levels, AND with existing source/search/time). All or deselection of the final level restores the unfiltered loaded history; existing pressed styling and status-context reset retained. 28 targeted presentation tests PASS. No new backend calls, polling, data or role changes. Full frontend build and target interaction pending. See [root audit](../MOTION_KISS_AUDIT.md), §16.

30 December 2026 — B6 Reset Fault: explicit current owner command on existing Control WSS/typed SCH route, one bounded admission receipt, no UI-local clearance, no extra polling. Motion card uses current LIVE status and observed stop; actual authority/eligibility remains native. Held gesture retired, stale receipt ignored, disconnect unconfirmed without retry. Local Node Control/presentation 44/44 and Python Control/ingress/protocol 38/38 PASS. Generated-wire/client, full frontend build and target verification pending consolidated release. See [root audit](../MOTION_KISS_AUDIT.md), §23.

30 December 2026 — B6 Deadline diagnostics: record last issued/received/dispatched sample and native reply observation; journal once on abnormal dispatched gesture expiry or denial. No normal RELEASE/unused credit event, no per-sample receipt or log. Existing 40 ms credit/100 ms absolute deadline unchanged. Isolated Python Control/ingress/protocol 40/40 PASS. Actual target evidence pending. See [root audit](../MOTION_KISS_AUDIT.md), §24.

30 December 2026 — B6 target full frontend suite stopped at 261/262: one obsolete source assertion expected an inline workAllowed check instead of the existing Inspector/Developer-gated subscription. Updated only test_live_presentation.mjs, checking each relevant panel and role gate while retaining all existing pose/LIVE assertions. HEAD-matched local presentation 28/28 PASS; five temporary negative source mutations rejected. No production change; fresh full target build and isolated IPC qualification remain required.

30 December 2026 — Direct Yaw replaces stateful Automotive Steering; ±10° horizontal sector suppresses Drive with continuous entry outside. Dead zones, Expo, larger pads, Slide and PTZ unchanged. 51 focused Node checks PASS; production build and physical operator check pending. See [root audit §29](../MOTION_KISS_AUDIT.md).

31 December 2026 — Web input expiry follows validated operator input credit, not last native receipt; immutable 100 ms deadlines, 40 ms cadence, existing single in-flight/latest slot, terminal denial, role/lease/release and replay fences retained. 43 Python ingress/Control/protocol checks PASS. See [root audit §30](../MOTION_KISS_AUDIT.md); Pi build/isolated and operator validation pending.

31 December 2026 — Owner confirms satisfactory operator control after the input-expiry correction and Direct Yaw, without observed errors; target build/isolated and staged scope PASS. Freeze present joystick implementation. Remaining deliberate loss/expiry and physical acceptance are tracked in [Propulsion handover](../docs/Build_Development/03_Propulsion/Developing.md).
