# Robot Logic — development

## Current operational checkpoint — 27 December 2026

28 December 2026 — C.2.1–2.2 optional Logger Sink in actual logical Core initial Mode/Program and applied transitions only; no fabricated Mission. Default launchers pass null. Local/target FSM regression and owner fixture PASS; native service build and isolated Logger IPC PASS at `cfc921f`. No operational binding. See [Logger handover](../../logger/Developing.md).

Registry 10 / Command 7 source; earlier logical Program/Mode accepted, IDLE evidence used by installed bench Power and Network maintenance. Mission remains fixture-only in current Logic source; no physical standstill inference. Next S02 after S01, resolve §21/D02.B and durable Mission/Point/Attempt lifecycle; protect H01 motion gate. [Plan](../../docs/Build_Development/EngineeringAudit.md).

Earlier checkpoints below are historical evidence; follow the current canonical plan for new work.

Historical R02.F.1/F.2 began with isolated TEST; the current operational checkpoint is below. Architecture: [§21](../../docs/en/21_Robot_Logic.md), [final D02.B lifecycle](../../docs/Build_Development/01_Operator_HUD/MissionLifecycle.md). The latter supersedes draft lifecycle wording.


### R02.F.1 / R02.F.2 — isolated Robot Logic (staged, 26 December 2026)

Owner-approved return to §21/D02.B: independent C++17 Program FSM and typed SCH transition command, existing bounded ledger and one-shot TEST Begin; state published via SDH Registry 6 (`robot.program.status`), no additional authority owner. MAN/AUTO and IDLE/RUN/PAUSE remain separate from durable Mission. TEST fixture mission is explicitly not a registered mission. No physical standstill, movement, camera exposure, real mission creation/closure or capture allocation is inferred; AUTO execution and FINISH are denied until prerequisites exist. Capture identity validation only (mission/point pairing, camera/frame/operation IDs and attempt). Isolated executor pins SCH/SDH generations; restriction fixture may only deny physical execution. Invalid fixture stops the executor; SCH inhibition/lease loss pauses logical RUN, no automatic resume. TEST SDH records are static fixtures, not proof of freshness after worker loss. Existing supervised operational SCH remains logical-only, with no route for this command. Command Registry 2 and Data Registry 6 are staged, installed Rev.5 runtime must not be mixed with them. Local strict C++ FSM, SCH and SDH Core tests passed; Python registry generator 12/12 and Web Data Registry 10/10; 34 frontend focused tests pass plus 28/29 transport tests (loopback test not run successfully without configured Web interpreter). Native Pi IPC, full Web regression and actual SSM capability integration remain unverified. R02.F.3 requires separate coordinated operational design and acceptance; R03/R04 and physical execution remain gated.

Target: build `robot_logic_probe`, `robot_logic_tests`, `sdh_ipc_probe`, `sdh_core_tests`, and SCH test probes. Run `tests/accept_robot_logic.py` in disposable roots (both Python environments, no sudo). It checks transition results, idempotency, stale revision, protective inhibit, and invalid restriction fixture. No operational unit installed. Real Mission identity allocation, persistence, confirmed standstill and physical command admission remain outside this slice.


### R02.F.3 — operational Core preparation

Default Core owns real logical MAN/AUTO and IDLE state, with no fixture Mission. Explicit isolated constructor retains automated regression coverage. Real logical mode selection returns MODE_SELECTED; START/RESUME without an implemented Mission owner are refused, FINISH cannot claim a durable closure. SCH Core now distinguishes real logical confirmations from TEST confirmations on the same ledger. Local strict C++ FSM and SCH/Ownership groups passed. The operational path is not yet exposed through IPC: implement dedicated identity, SDH producer and SCH executor with supervised generations, expiry and actual operational confirmation before wiring the HUD. No physical permission or Mission persistence claimed; no deployed service changes.


### R02.F.3.B — actual native execution path (staged)

`robot_logic_probe --local SDH_ROOT SDH_UID WRITE_GID SDH_EPOCH SDH_GENERATION SCH_SOCKET SCH_UID SCH_GID SCH_INSTANCE SCH_GENERATION` starts the real logical owner, no fixture. `yorik_sdh --local ... SSM_GID LOGIC_GID` gives a distinct allowed producer; `yorik_sch --operational-logic ROOT WEB_GID ADMIN_GID ADMIN_INSTANCE SSM_GID LOGIC_GID` gives an independent supervised executor capability. LIVE status contains actual mode/program, revision and Logic instance; publication is acknowledged before readiness or logical completion. No retry across a failed mutation, old generation or expired pulse. Registry 3 requires expected instance in real transitions in addition to expected revision. Existing isolated harness remains regression-only. Actual target native build and `tests/accept_robot_logic_live.py --sdh ... --sch ... --logic ...` with root orchestration and distinct temporary nonroot process identities are pending. The launcher name remains unchanged for existing build/test compatibility; permanent service naming and installation are the next coordinated migration. No real Mission, physical command or installed HUD change.

**R02.F.3.B target evidence:** Pi `cf41fb3`: SCH and Robot Logic/SDH CTest 4/4, SCH client 11/11 per interpreter, isolated and distinct-UID LIVE IPC PASS in both Python runtimes; old five services active. No physical commands or durable Mission.

### R02.F.3.C — operational migration (staged)

Permanent `yorik-robot-logic.service` uses separate Linux grants from SDH and SCH; coordinated Registry 6 / Command Registry 3 release, with persistent start fence during replacement. Web uses explicit LIVE native authority. MainHUD mode/state come from the SDH publisher; a mode request is admitted through SCH with lease, generation, instance and expected revision. Admission is not completion; UI waits for actual SDH change, and lost data remains unavailable. START/RESUME/FINISH cannot simulate Mission execution. Camera capture, real Mission/Archive and physical command admission remain outside this slice. Local Node regression 196/196; focused Web Python 39/39; runtime/migration unit checks 37/37. Target full backend, production build, coordinated installation, authenticated mode transition, loss/recovery, and cold boot still required.

### R02.F.3.C — State delivery defect (26 December 2026)

Pi observations: SDH Program publications approximately 1 s apart and VALID; WSS delivery gaps 2–3 s with `FRESHNESS EXPIRED` matching loss of HUD command availability. The control lease stayed held. `StateConnections.serve` waited for both the pending receive and completed sample (`asyncio.wait` default ALL_COMPLETED); use FIRST_COMPLETED instead. Local reproduction fails on the old scheduler (350 ms completion deadline) and passes after the fix; all 34 State connection tests pass. No freshness/lease deadline relaxation. The larger landscape Program control block is staged. This fixes the transport delay only: Program remains PERIODIC until the coordinated ON_CHANGE policy cutover. Other registry policies are reserved for the full audit. Target HUD acceptance pending.

### R02.F.3.C — Program State delivery correction (implementation, acceptance pending)

- Data Registry revision 7 changes only `robot.program.status` to `ON_CHANGE` with no subscription interval; the existing 3000 ms freshness contract is retained. The native Logic report and SCH pulse remain real producer-liveness evidence at the existing cadence; changes are published at execution, not delayed to that cadence.
- The existing SDH subscriber notifies the Web State Channel on new producer evidence, semantic change, validity/generation change or loss. Initial snapshot, semantic delta and metadata-only `SOURCE_FRESHNESS` event share the existing ordered WSS stream. No periodic Web reads for Program; no freshness extension from a repeated receipt or transport heartbeat. Unsubscribe, reconnect and loss preserve the existing authority boundaries.
- Browser event subscriptions use a null interval and expire on source freshness. Other Registry policies are unchanged; full policy/transport review is explicitly deferred to the full engineering audit.
- Operational cutover requires a coordinated Registry 6 → 7 release of the native SDH/Monitor/SSM/Logic and Web consumers, not a local patch on an installed file. `deployment/core/update_registry7.py` stages and verifies the fixed inventory, fences mixed-generation starts and preserves identities, credentials, network and SCH binaries. Pi build, operational HTTPS acceptance and iPad visual/interaction acceptance remain pending.
- Local checks: Backend regression 320 checks, 3 skipped where generated Protobuf is unavailable; frontend regression 197/197; SDH native core policy checks 8/8; Registry generator 6/6; migration tests 2/2. These do not establish deployment or real hardware acceptance.

### R02.F.3.C — target acceptance and pause (26 December 2026)

Owner-supplied Pi log at [57401b7](https://github.com/AnyDr/YouRick_A/commit/57401b778a4b4cfe6d8c6383e519bd0940c3f72f): native CTest 2/2 in each of the Monitor/SDH, SSM/SDH and Logic/SDH builds, migration checks 2/2 and Registry generator 6/6, Backend 321/321, Node 197/197 and TypeScript/Vite production build PASS. `REGISTRY7_OPERATIONAL_READY` (MAN/IDLE, real Logic instance), `PROGRAM_ON_CHANGE_WSS_PASS` (mode change 27.679/68.189 ms, six freshness-only events, max gap 1035.102 ms), `SCH_OPERATIONAL_HTTPS_PASS` including non-owner/Observer command denial, role/session and browser contract, Logic/Web/SCH restart and fresh grants. All six services active. Owner accepted the step. Separate manual tablet timing/visual trace not supplied; last acceptance `cold_boot_tested:false`, `hardware_commands:false`, `physical_execution_enabled:false`.

The minimum live logical program path and its State delivery correction are accepted; no claim of actual Mission, physical capture/motion or full M1. Other update policies are not accepted by default. See the [consolidated corrective plan](../../docs/Build_Development/EngineeringAudit.md). G0/R02.G before R03/R04; each code block needs owner approval.

### R04 follow-up C — logical IDLE evidence (27 December 2026)

Existing acknowledged LogicPulse additionally carries logical IDLE independently of MAN/AUTO, for the owner-approved bench `system.power` only. No new Robot Logic state, transition, physical standstill inference or Mission. Existing SDH Data Registry and logical ownership remain unchanged. Actual native coordinated release and operational acceptance pending.


28 December 2026 — C.2.3 source candidate: approved optional LIVE client and specific Linux capability group, enabled only by coordinated installed launcher/drop-in configuration. Source offer remains nonblocking; no Logger readiness dependency or source authority change. Prior C.2.1–2.2 acceptance above is historical. New service build and capability IPC qualification pending on Pi; no installed binary, service configuration or operational event qualification changed. [Logger current gate](../../logger/Developing.md).
