# YORIK-A — Consolidated Engineering Audit & Remediation Plan

Date: 26 December 2026  
Status: **active consolidated planning record; G0 inventory recorded; R02.G.1 logical Core installed and operational acceptance PASS; R02.G.2.A isolated native acceptance PASS; R02.G.2.C.2 isolated target acceptance PASS; R02.G.2.C.3 Registry 8 operational HTTPS/WSS/lifecycle acceptance PASS; Command Registry 4 retained; remaining G2 work OPEN. Each subsequent implementation block, contract change and physical test requires separate owner approval.**  
Repository: AnyDr/YouRick_A · main  
Code baseline: [57401b7](https://github.com/AnyDr/YouRick_A/commit/57401b778a4b4cfe6d8c6383e519bd0940c3f72f) · reviewed documentation baseline: [a3c42ec](https://github.com/AnyDr/YouRick_A/commit/a3c42ec2d50b3c9fcd66b2ed9be5b7b86ac83583)  
Previous audit: [original VIS audit at 723d682, immutable historical Git version](https://github.com/AnyDr/YouRick_A/blob/a3c42ec2d50b3c9fcd66b2ed9be5b7b86ac83583/docs/Build_Development/05_Vision/Audit.md) (47 findings). Independent whole-project report: owner-supplied `YORIK-A_Independent_Engineering_Audit_57401b7(1).md`, 825 lines, SHA-256 `3516fe9d3cf8aedca8c23a132e63a521707efb3dc21d2eddff5aeed9746b4503` (46 findings). The old audit is removed from the current tree at owner request; no additional copy of the external report is imported. This document transfers all 93 source IDs, relevant evidence, dispositions, residual work and gates into one active register. Old implementation/evidence chronology remains accessible in [the immutable previous remediation plan](https://github.com/AnyDr/YouRick_A/blob/a3c42ec2d50b3c9fcd66b2ed9be5b7b86ac83583/docs/Build_Development/05_Vision/RemediationPlan.md). Its former path is only a short redirect, not a second active plan.

**27 Dec follow-up checkpoint:** Owner-reported R03.C real CAM01 durable capture PASS, initial R04 photo/viewer quality accepted; A and B isolated acceptance PASS (Vite 248/262 ms), combined installation not yet evidenced. R04 follow-up C owner-approved bench Power restoration staged under §19.L.3, Registry 5 / Data Registry 9, no Web direct dispatch. Combined A/B/C target build/installation and owner practical acceptance OPEN; Safari preview deferred for platform investigation. This does not close full AT11–13, remaining TD-05/06/27 or full robot shutdown qualification. See [SCH and HUD handovers](../../core/sch/Developing.md) and [Engineering History](../ENGINEERING_HISTORY.md).

## 1. Executive decision and evidence

Continue with the existing architecture; no global rewrite, replacement middleware, parallel command authority, new general-purpose scheduler, speculative service partition or unapproved physical dispatch. The logical Core is sound in its ownership boundaries but repeated implementation deviations show that documentation alone is not an effective conformance gate. Correct the existing defects before unnecessary expansion, then return to the previously approved sequence. Deduplicate findings by common corrective work, not by deleting the evidence.

**Baseline:** relative to the VIS audit (723d682), Git compare shows 66 commits to a3c42ec, with no Vision/Storage implementation changes (only handover documents in those directories). Relative to the independent report (57401b7), one documentation-only commit records owner acceptance and measured Registry 7 target evidence. No new implementation fixes after the independent audited code. The current record is a reconciliation, not a second physical audit.

### Accepted work — do not repeat or undo

- R02.A–F minimum logical scope: independent C++17 SDH, SCH, SSM, Robot Logic, System Monitor and Web, separate service identities/grants, canonical Data Registry 7 and Command Registry 3, logical MAN/AUTO through SCH, real SDH Program projection. Preserve one authority, generation/epoch fences, one-shot Begin, deny-only SSM and fail-closed missing physical executor.
- Removed operational synthetic telemetry and legacy Python control authority. Direct Web Power/Network/BENCH capture execution disabled; old code removal only after validated replacements where still present. No actual camera command authority, Mission, full M1 or physical safety qualification implied.
- Program State correction ERR-008: scheduler FIRST_COMPLETED, ON_CHANGE with independent freshness, 3 s freshness contract preserved. This correction is accepted; other Data IDs are not implicitly accepted.
- Pi evidence at 57401b7 recorded in [Robot Logic handover](../../core/robot_logic/Developing.md#r02f3c--target-acceptance-and-pause-26-december-2026) and [ERR-008](../ENGINEERING_HISTORY.md#err-008--program-state-delivery-delayed-by-wss-scheduler-and-periodic-policy): native builds/CTest 2/2 each for Monitor, SSM, Logic; migration 2/2; registry generator 6/6; Web 321/321, Node 197/197, production build; SCH_OPERATIONAL_HTTPS_PASS, six active services, measured Program changes 27.679/68.189 ms and max source-freshness gap 1035.102 ms. Owner accepted; cold boot not tested in this run and no separate post-fix manual tablet timing trace supplied. These are recorded target results, not re-executed here.
- Preserve durable reservation/seal/immutable commit, post-write verification, fsync, SQLite synchronous=FULL and truthful ACK; shared last-frame encode, no stale-as-live or CAM01 substitution for CAM05. The previous test results prove only their actual scope.

### Evidence and limitations

Independent report inspected code, selected docs, tests, deployment and all 42 Data IDs at 57401b7; macOS arm64/Python 3.14 not target Debian/Python 3.13. Five pure C++ suites passed; Monitor build not portable (SOCK_CLOEXEC). Python 454 tests: 449 pass, two skip, three platform-related failures; Web 313 tests with unsupported platform facilities and five capture-gateway IPC failures unlocalized. Node, production build, native IPC/CTest, real Pi/iPad, deployed drop-ins, local untracked files and actual system resource metrics were not independently tested. RU/EN comparison was structural/numerical, not complete semantic review. Audit directly reproduced TD-01; other mechanisms cited below are static code evidence or explicitly hypotheses/risks. Current consolidation checked Git HEAD/diffs and key sources, not target tests/installed state. The updated Git history resolves the report's missing Registry 7 acceptance record; it does not prove cold boot.

Original BENCH evidence preserved for later comparisons: one IMX708 CAM01 4608×2592, 330/330 Web and 184/184 Node earlier baseline, five viewers (1 Inspector, 1 Developer, 3 Observers) 10.013–10.026 FPS, 12.156 Mbit/s aggregate JPEG, acquisition-to-receive median 77.703–78.474 ms, Control RTT median/max 1.092/8.210 ms (not five cameras or actual Wi-Fi mixed load). Capture ~1.984 s, preview gap ~2.129 s, AF ~1.080 s, DNG 23,888,608 bytes; TIFF 54,832,358 bytes, processing ~10.67 s/frame. For 170 points × four originals ≈680 frames, ~2 h serial for that old recipe, ~53.53 GB if DNG+TIFF persist; 680 points × four = 2720 frames, ~214.12 GB using same assumptions. These are benchmark/estimates, not actual mission measurements or final retention policy. Exact point counts, post-FINISH duration and workload remain design/qualification decisions. iPad SIGNAL LOST under BENCH despite HTTP 200; no proven MIME root cause. Prior D.4 final rollback/cleanup evidence remains outstanding. The external report's calculated timing/load impacts are not measured; no hardware incident or actual threat was identified with drives disconnected.

### Disposition of both registers

VIS: 47 source findings; **no complete VIS item closed by evidence**. Seven progressed partially (VIS-002/003/004/018/020/036/041); their already implemented components are removed from redo scope, residuals remain. VIS-024 (actual processing duration/adequacy) and VIS-047 (index overhead) require measurements; do not treat as demonstrated performance defects. Remaining 38 open. External AUD: 46 source findings; source report priority counts P0 4 / P1 16 / P2 20 / P3 6. Reclassified below by remaining work and dependency, not blanket accepted. AUD-038 partially addressed by a3c42ec, no artificial complete closure. AUD-010 automatic/generalized software-release rollback recommendation is rejected/narrowed by owner; reproducible manual recovery and safe coherent install remain. AUD-021 network profile periodic policy had prior approval; change requires explicit approval. Unimplemented future capabilities are gates, not defects of the accepted minimum Core.

| Partial source | Accepted/removed from redo | Residual |
|---|---|---|
| VIS-002/003 | Logical Robot Logic and identity validation | Real durable mission/point membership and completeness; TD-15 |
| VIS-004 | Central SCH authority, legacy direct Web execution disabled | Real camera executor through SCH/SSM; TD-12/25 |
| VIS-018 | Core per-service UID/capability identity/generation | Actual Vision identity and binding; TD-12/18 |
| VIS-020 | Old Web capture-authority path disabled; canonical ledger exists | Bounded ledger, durable capture receipt and reconcile; TD-02/10/12 |
| VIS-036 | Core roles and current State permission projection centralized | Media/stream permissions and explicit group scope; TD-04/32 |
| VIS-041 | Removed operational static TEST telemetry and simulated Program | Remaining UI drafts/fixtures, correct LIVE projection; TD-17 |
| AUD-038 | README and Logic current status; Registry 7 target evidence in Git | Remaining EN/RU contradictions, old banners, technical provenance; TD-28 |
| ERR-008 (not an open AUD/VIS item) | Verified ON_CHANGE Program and scheduler fix | Regression protection; other data policies reviewed in TD-03/04/06 |

## 2. Source-of-truth and approved boundaries

- [§18 integration](../en/18_System_Integration.md), [§19 software architecture](../en/19_Software_Architecture.md), [§21 Robot Logic](../en/21_Robot_Logic.md), [§03 Storage V05.A](../en/03_Storage.md), [§16 safety](../en/16_Safety_and_Diagnostics.md), [D02.B Mission Lifecycle](01_Operator_HUD/MissionLifecycle.md), [Data Model](01_Operator_HUD/DataModel.md), [Command Control](01_Operator_HUD/CommandControl.md), [Communication](01_Operator_HUD/Communication.md) govern expected behavior, subject to already accepted decisions and future explicit approvals. Code describes actual behavior; target test evidence qualifies scope. Earlier provisional Preview/BENCH code does not become normative just because it works.
- Maintain §18 integration order SubS01 → SubS07 + YAS → SubS06 → M1 → SubS05 → SubS04 → SubS03 → M2 → SubS02 → M3. The independent single-camera diagnostic R04 is a restricted milestone before M1, not permission for additional camera scaling, production Mission/AUTO, propulsion, PTZ or light control. No actual hardware action without implemented executor, binding, current authority and applicable interlocks. Unrelated absent peripherals do not alone prevent properly scoped diagnostics.
- CAM05 only in MainHUD (course/PTZ). Individual diagnostic camera selection in System Status → Vision; compact separated CAM05 vs CAM01–04 topology, one modal/selected stream, Photo/Close. Inspector and Developer holding Control Ownership may request diagnostic capture; Observer read-only within approved scope. Real diagnostic photo in isolated non-Mission namespace, not fabricated telemetry or a production point. R04 ends with the actual tablet MediaViewer original-dimension result and 1:1 zoom/pan, not a thumbnail.
- R04 DNG working source + metadata, selected qualified JPEG or AVIF derivative with native dimensions; final production archive after FINISH per V05.A. Legacy §21 JPEG wording requires explicit reconciled EN/RU update, not a different storage policy. Do not retain duplicate sources indefinitely by default or delete sole unverified original.
- **Owner deployment constraint (26 Dec):** software changes only under safe conditions with physical access to Pi. Git holds versioned code; no requirement for automatic rollback of app/core release, separate A/B partitions, generalized release directories or field updates. Controlled operator restoration must identify a known good revision, installed/configured state, compatible dependencies and build/reinstall procedure; Git alone cannot recreate untracked settings or installed binaries without a procedure. Keep existing start fence/mixed-version prevention. The mandatory protected automatic rollback is the existing Network Profile switch/confirmation/timeout (standalone, home/office), independently verified, because a bad network transition can strand control. Preserve authorized isolation/credentials, storage and data. Deployment restore is operational recovery, not authority to restore motion or a stale lease. See TD-09.

## 3. Mandatory architecture-conformance gate (prevention of recurring drift)

This is the corrective process for repeated deviations (including MAN/AUTO and Safety Status polling), not another software subsystem. No process can guarantee zero mistakes; it can prevent an unreviewed deviation from being accepted as completed work. Enforce these gates on **every** new implementation block, not only after another audit.

| Gate | Required evidence / STOP rule |
|---|---|
| C0 — source review | Pin HEAD; read applicable AGENTS, current handover, governing clauses and current code/contract. Identify requirement conflicts, unknowns and inherited temporary assumptions. STOP if unresolved relevant contradiction. |
| C1 — traceability/design before code | For every affected function/command/Data ID: exact requirement reference, owner, source/trigger, transport, permission, update policy, freshness/clock and lifecycle/fault behavior; impacted files and non-regression invariants. Use canonical contracts/registry, not duplicate global specs. Show evidence for each necessary polling timer/queue/extra service. |
| C2 — acceptance agreed first | Define positive and **negative** tests derived from requirement, not existing code. For state changes test immediate event path, initial snapshot and stale/source-loss/reconnect; for command path test authority, idempotency, timeout and independent targets; for storage test durable ACK. Review plan and deviations with owner before editing. STOP if requested policy/safety acceptance is missing. |
| C3 — implementation review | Minimal atomic diff, no scope creep; map changes back to C1. Review frontend↔backend↔native↔registry path and every consumer including Observer; identify hard-coded assumptions/legacy paths. No unapproved fallback/polling, fake LIVE, duplicate owner, shadow registry or hidden timer. Run focused contract and regression tests; where feasible show test fails under intentional wrong behavior before accepting fix. |
| C4 — target acceptance | Use Pi/hardware tests proportional to risk, authorized physical conditions, actual measured output and fault cases. Build/test fixture is not actual hardware result. Compare code and doc, record evidence, remaining uncertainty and owner acceptance. A failed gate returns to fix; no feature expansion across unmet dependency. |
| C5 — handover | Update existing canonical audit/plan status and one per-subsystem Developing.md only as needed; history records evidence and decisions. No new copy of the full audit, no closure of untested item, no automatic approval in later chat. |

**Data policy invariant:** first tick/initial coherent snapshot at connection for all supported sources; discrete states (mode, ownership, safety, authoritative profile, operation results) use ON_CHANGE publication and separate proven liveness/freshness, not a repeated unchanged UI value. Periodic measurements (CPU, temperature, free memory, current) acquired at approved cadence; acquisition, SDH publication and HUD refresh are distinct. On-change detectors may periodically sample sources that cannot signal changes, provided the detection bound, resource cost and reason are documented; no additional periodic duplicate REST/status subscriptions if an authoritative event/snapshot path exists. Heartbeat, safety deadlines, lease expiry and network rollback timers are required, not forbidden polling. Avoid synthetic refresh of measurement timestamps or source health. Safety protective execution never waits on GUI transport. Change a previously approved policy only by owner decision, preserve generation/sequence/init/resync behavior and test all roles.

Implementation review and test requirements are cross-cutting TD-29. For baseline policies, directly inspect `contracts/data_registry.json` rev7 (42 IDs, 41 PERIODIC, robot.program.status ON_CHANGE); at G2 produce the exact approved per-ID policy comparison in the **existing registry/contract documentation** and verify automated compatibility across publisher, SDH, Web, WSS, HUD and health. No competing machine-readable registry. Static model/capacity values and network/interface discrete states differ from periodically sampled CPU/memory/free/usage; future motion, clearance, battery and PTZ rates require applicable subsystem qualification. Current 24 unbound IDs must stay UNINITIALIZED; no fake TEST/LIVE. Preserve initial first-tick acquisition and established lease timing.

### 3.1. Data ID audit snapshot (all 42; preserved from independent audit and verified against Registry 7)

Read-only baseline for G2, not a second registry or new approved frequency table. Actual configured interval/freshness shown in ms. `owner` is the canonical registry owner, not necessarily the actual bound producer. All A/Monitor paths use initial acquisition, SDH snapshot/announcement and current per-subscriber periodic WSS groups; B/SSM adds periodic evaluation, C/Logic uses ChangeWake with separate freshness, D/network profile reads Web local file, E/unbound has no LIVE assignment. Current repeated full group publication is approved for periodic snapshots; unrelated global version and duplicate REST/status timers are TD-05/06. Future binding and UI validity remain TD-17. Candidate frequencies from §19.F.4/§15 are not qualified limits. Approve precise updated registry and tests here only via canonical contract change.

| Data ID | Canonical owner | Current policy / interval / freshness | Actual path | Proposed disposition / norm |
|---|---|---|---|---|
| `system.safety.status` | `system.safety` | PERIODIC / 1000 / 3000 | SSM cycle → SDH → computing (1 s) | Critical change immediate; ON_CHANGE + separate freshness (TD-03/04) |
| `system.identity.model` | `system.computing` | PERIODIC / 1000 / 3000 | Monitor → SDH → computing | INIT + ON_CHANGE capacity/model (TD-04); capacities may change |
| `system.uptime` | `system.computing` | PERIODIC / 1000 / 3000 | Monitor → SDH → computing | Periodic 1 Hz HUD, appropriate; preserve unless measured requirement changes |
| `system.cpu.utilization` | `system.computing` | PERIODIC / 1000 / 3000 | Monitor → SDH → computing | Periodic 1 Hz HUD, appropriate; preserve unless measured requirement changes |
| `system.cpu.cores` | `system.computing` | PERIODIC / 1000 / 3000 | Monitor → SDH → computing | Periodic 1 Hz HUD, appropriate; preserve unless measured requirement changes |
| `system.cpu.temperature` | `system.computing` | PERIODIC / 1000 / 3000 | Monitor → SDH → computing | Periodic 1 Hz HUD, appropriate; preserve unless measured requirement changes |
| `system.cpu.load_average` | `system.computing` | PERIODIC / 1000 / 3000 | Monitor → SDH → computing | Periodic 1 Hz HUD, appropriate; preserve unless measured requirement changes |
| `system.cooling.fan_speed` | `system.computing` | PERIODIC / 1000 / 3000 | Monitor → SDH → computing | Periodic 1 Hz HUD, appropriate; preserve unless measured requirement changes |
| `system.memory.total` | `system.computing` | PERIODIC / 1000 / 3000 | Monitor → SDH → computing | INIT + ON_CHANGE capacity/model (TD-04); capacities may change |
| `system.memory.available` | `system.computing` | PERIODIC / 1000 / 3000 | Monitor → SDH → computing | Periodic 1 Hz HUD, appropriate; preserve unless measured requirement changes |
| `system.memory.swap.total` | `system.computing` | PERIODIC / 1000 / 3000 | Monitor → SDH → computing | INIT + ON_CHANGE capacity/model (TD-04); capacities may change |
| `system.memory.swap.free` | `system.computing` | PERIODIC / 1000 / 3000 | Monitor → SDH → computing | Periodic 1 Hz HUD, appropriate; preserve unless measured requirement changes |
| `system.storage.total` | `system.computing` | PERIODIC / 5000 / 15000 | Monitor → SDH → storage | INIT + ON_CHANGE capacity/model (TD-04); capacities may change |
| `system.storage.free` | `system.computing` | PERIODIC / 5000 / 15000 | Monitor → SDH → storage | Periodic 0.1–0.2 Hz candidate, current 5 s; preserve approved cadence |
| `system.storage.used` | `system.computing` | PERIODIC / 5000 / 15000 | Monitor → SDH → storage | Periodic 0.1–0.2 Hz candidate, current 5 s; preserve approved cadence |
| `network.interfaces` | `network.os` | PERIODIC / 1000 / 3000 | Monitor network → SDH → network | Discrete interfaces; detect changes, publish ON_CHANGE; periodic acquisition if needed (TD-04) |
| `network.profile` | `network.management` | PERIODIC / 1000 / 3000 | Web file → network (1 s), extra REST | Discrete ON_CHANGE candidate; Rev4 1000/3000 approved; change approval TD-04/05 |
| `power.battery.a.voltage` | `power.ybms` | PERIODIC / 500 / 1500 | Not connected; UNINITIALIZED | Periodic future battery 1–5 Hz candidate; §15 2–10 Hz preliminary; LIVE projection TD-17 |
| `power.battery.a.current` | `power.ybms` | PERIODIC / 200 / 600 | Not connected; UNINITIALIZED | Periodic future battery 1–5 Hz candidate; §15 2–10 Hz preliminary; LIVE projection TD-17 |
| `power.battery.a.soc` | `power.ybms` | PERIODIC / 1000 / 3000 | Not connected; UNINITIALIZED | Periodic future battery 1–5 Hz candidate; §15 2–10 Hz preliminary; LIVE projection TD-17 |
| `power.battery.a.temperature` | `power.ybms` | PERIODIC / 1000 / 3000 | Not connected; UNINITIALIZED | Periodic future battery 1–5 Hz candidate; §15 2–10 Hz preliminary; LIVE projection TD-17 |
| `power.battery.b.voltage` | `power.ybms` | PERIODIC / 500 / 1500 | Not connected; UNINITIALIZED | Periodic future battery 1–5 Hz candidate; §15 2–10 Hz preliminary; LIVE projection TD-17 |
| `power.battery.b.current` | `power.ybms` | PERIODIC / 200 / 600 | Not connected; UNINITIALIZED | Periodic future battery 1–5 Hz candidate; §15 2–10 Hz preliminary; LIVE projection TD-17 |
| `power.battery.b.soc` | `power.ybms` | PERIODIC / 1000 / 3000 | Not connected; UNINITIALIZED | Periodic future battery 1–5 Hz candidate; §15 2–10 Hz preliminary; LIVE projection TD-17 |
| `power.battery.b.temperature` | `power.ybms` | PERIODIC / 1000 / 3000 | Not connected; UNINITIALIZED | Periodic future battery 1–5 Hz candidate; §15 2–10 Hz preliminary; LIVE projection TD-17 |
| `power.battery.dji.soc` | `motion.propulsion` | PERIODIC / 1000 / 3000 | Not connected; UNINITIALIZED | Periodic future battery 1–5 Hz candidate; §15 2–10 Hz preliminary; LIVE projection TD-17 |
| `motion.velocity.x.measured` | `motion.propulsion` | PERIODIC / 100 / 300 | Not connected; UNINITIALIZED | Motion/odometry 20–50 Hz candidate; choose control vs HUD rate TD-20/17 |
| `motion.velocity.y.measured` | `motion.propulsion` | PERIODIC / 100 / 300 | Not connected; UNINITIALIZED | Motion/odometry 20–50 Hz candidate; choose control vs HUD rate TD-20/17 |
| `motion.yaw_rate.measured` | `motion.propulsion` | PERIODIC / 100 / 300 | Not connected; UNINITIALIZED | Motion/odometry 20–50 Hz candidate; choose control vs HUD rate TD-20/17 |
| `motion.blade_station` | `robot.logic` | PERIODIC / 200 / 600 | Not connected; UNINITIALIZED | Motion/odometry 20–50 Hz candidate; choose control vs HUD rate TD-20/17 |
| `navigation.clearance.front` | `navigation.clearance` | PERIODIC / 200 / 600 | Not connected; UNINITIALIZED | Clearance 10–20 Hz candidate; choose control vs HUD rate TD-20/17 |
| `navigation.clearance.rear` | `navigation.clearance` | PERIODIC / 200 / 600 | Not connected; UNINITIALIZED | Clearance 10–20 Hz candidate; choose control vs HUD rate TD-20/17 |
| `navigation.clearance.left` | `navigation.clearance` | PERIODIC / 200 / 600 | Not connected; UNINITIALIZED | Clearance 10–20 Hz candidate; choose control vs HUD rate TD-20/17 |
| `navigation.clearance.right` | `navigation.clearance` | PERIODIC / 200 / 600 | Not connected; UNINITIALIZED | Clearance 10–20 Hz candidate; choose control vs HUD rate TD-20/17 |
| `navigation.attitude.roll` | `navigation.localization` | PERIODIC / 100 / 300 | Not connected; UNINITIALIZED | Attitude 10–20 Hz candidate; qualify before connection; TD-17 |
| `navigation.attitude.pitch` | `navigation.localization` | PERIODIC / 100 / 300 | Not connected; UNINITIALIZED | Attitude 10–20 Hz candidate; qualify before connection; TD-17 |
| `navigation.attitude.yaw` | `navigation.localization` | PERIODIC / 100 / 300 | Not connected; UNINITIALIZED | Attitude 10–20 Hz candidate; qualify before connection; TD-17 |
| `peripherals.ptz.pan.measured` | `peripherals.ptz` | PERIODIC / 100 / 300 | Not connected; UNINITIALIZED | PTZ 5–10 Hz candidate; qualify before connection; TD-17 |
| `peripherals.ptz.tilt.measured` | `peripherals.ptz` | PERIODIC / 100 / 300 | Not connected; UNINITIALIZED | PTZ 5–10 Hz candidate; qualify before connection; TD-17 |
| `peripherals.esp32.temperature` | `peripherals.esp32` | PERIODIC / 1000 / 3000 | Not connected; UNINITIALIZED | Thermal 1 Hz candidate; TD-17 |
| `network.wifi.rssi` | `network.os` | PERIODIC / 500 / 1500 | Not connected; UNINITIALIZED | No confirmed numeric norm found; qualify TD-17 |
| `robot.program.status` | `robot.logic` | ON_CHANGE / — / 3000 | Robot Logic → SDH → program (ON_CHANGE) | Accepted ERR-008; preserve ON_CHANGE + source freshness |

## 4. Consolidated register — 32 corrective work packages

Priority is relative to the relevant gate, not evidence that a future subsystem is already broken: P0 blocks a contracted milestone/safety boundary, P1 reliability/integrity or integration, P2 conformance/optimization/debt, P3 localized or future planning. Each item starts OPEN/RESIDUAL unless noted as partially addressed or hypothesis. `Gx` = R02.G.x except G0. All listed tests are **required future evidence/proposed thresholds**, not new PASS claims. Original IDs mapped once to primary package; dependencies may be resolved jointly. IDs stable; append disposition/evidence rather than renumbering.

### TD-01 — SCH dispatch/target isolation (P0; G1)

- **Type:** Deviation. **Source:** AUD-005.
- **Evidence / risk:** §19.G.6; core/sch/core.cpp:109–130,207–221. Single active_ blocks independent operations; reproduced PAUSE expiry and retained Uncertain. Claim has no target-specific fence.
- **Scope / corrective direction:** Keep one SCH/ledger; allocate bounded queue/slot per conflicting resource, capability-bound Claim/Begin/Report, preserve distinct protective lane. Program PAUSE must not wait for capture or imply a physical stop. No extra arbiter or arbitrary parallel tasks.
- **Acceptance:** Isolated capture/Uncertain + PAUSE; no cross-target claim, no duplicate Begin, expired authority denied. Measure PAUSE admission-to-dispatch; proposed ≤100 ms p99, confirm target before acceptance.
- **Disposition (R02.G.1 accepted):** Resource isolation and capability fences implemented; isolated Pi native IPC PASS in both runtimes. PAUSE n=100 each: p99 2.108/2.130 ms, max 2.112/2.155 ms; proposed 100 ms p99 met. Coordinated installation and operational HTTPS/roles/lease/recovery PASS at ef4f113. G1 CLOSED in logical scope; no physical action claimed.

### TD-02 — Bounded command ledger and outcome identity (P0; G1)

- **Type:** Defect / partially addressed VIS. **Source:** AUD-006; VIS-020.
- **Evidence / risk:** core/sch/core.hpp:14, core.cpp:157–173; permanent 1024-entry limit; Web ambiguity map was retired from authority but disabled capture has no durable result path.
- **Scope / corrective direction:** Bound live/unresolved operations; terminal retention/replay window and stale-request fence; explicit reconcile, never evict ambiguous operation as success or re-execute expired ID. Keep durable capture evidence in Storage, not a second SCH DB. R03/R04.B qualify receipts.
- **Acceptance:** Stress well beyond 1024 (external proposal 100,000 logical requests), exact replay/conflict, expired request after eviction/restart cannot execute; loss of reply returns durable receipt or explicit unknown (AT06).
- **Disposition (R02.G.1 accepted slice):** Resource quotas, bounded terminal retention and generation/deadline-fenced normal Request ID implemented; 100,000 mixed TEST requests and local replay/expiry/regression PASS; Pi SCH IPC, ownership and Robot Logic acceptance PASS in both runtimes. Coordinated installation and operational acceptance PASS at ef4f113. G1 ledger/identity scope CLOSED; durable physical capture receipt/reconciliation remains OPEN in R03/R04.
- **R03.C acceptance update (27 Dec):** R03.C real receipt slice PASS: confirmed unstarted first request and separate successful LIVE operation with independently verified DNG/JSON and stable exact status lookup. Actual lost-ACK/restart reconciliation and R04.B delivery remain open. [Evidence](../ENGINEERING_HISTORY.md#r03c--real-diagnostic-cam01-acceptance-27-december-2026).

### TD-03 — Safety State update policy (P0; G2)

- **Type:** Deviation. **Source:** AUD-009.
- **Evidence / risk:** §19.F.4/SDH; contracts/data_registry.json:6–12, core/ssm/service.cpp:94–129, data_gateway.py:17–22. SSM acquisition and WSS publication each 1 s; risk of ~2 s combined lag (estimate).
- **Scope / corrective direction:** Separate safety state ON_CHANGE from bounded acquisition/heartbeat; immediate processing of relevant SDH state changes, independent 3 s freshness evidence where approved. Preserve deny-only SSM, authorization and protective path independent of UI; do not make HUD the safety loop.
- **Acceptance:** Change safety state under other traffic, verify all permitted sessions; no delay from unrelated group, valid freshness on idle/reconnect. Proposed WSS change ≤100 ms p99 after producer change, measured separately from detection and physical response.
- **R02.G.2.A staged:** Native assessment prerequisite at pinned base `6ae81ccf`: reuse SDH PUB/SUB wake and correlated Snapshot RPC, derive relevant keys from existing assessment membership, exclude own/unrelated state and derived ages; independent 1 s heartbeat/3 s freshness retained. Change of coverage/cause immediately publishes existing deny-only restriction and state, no physical permission. Registry 7/Web unchanged pending coordinated Registry 8. Local SSM/SDH core/generator PASS; Pi distinct-UID event/heartbeat/fault/regression acceptance pending. See [SSM handover](../../core/ssm/Developing.md#r02g2a--immediate-relevant-observation-assessment-staged-26-december-2026). Remains OPEN; a native event alone does not close WSS acceptance.
- **R02.G.2.A Pi evidence:** owner output at `11d775c`: six CTest checks, registry 6/6, SSM isolated observation, YCL Python 60/60 and seven native interoperability checks in each runtime, distinct-UID SSM/SDH/SCH integration PASS. Grant retirement → status 22.814/23.146 ms in system/Web runtimes respectively; deliberate SCH loss failed closed. All six existing services active; no installed changes, physical authority or hardware commands. TD-03 native source prerequisite accepted; actual WSS delivery remains OPEN.

- **R02.G.2.C.3 target evidence:** actual SSM LIVE HTTP and WSS restriction projection PASS for the five authorized peers; native event prerequisite previously accepted. Safety WSS change timing and freshness under concurrent traffic remain OPEN; Program timing is not Safety timing.

- **TD-03 operational verification staged (owner approved, 27 December 2026):** test-only `deployment/sch/accept_safety_delivery.py`, no installed source/configuration/permissions change. Require accepted Registry 8/Command Registry 4 runtime inventory, confirmed/locked Network journal, IDLE Program and deny-only SSM before action. Five authenticated HTTPS/WSS peers with existing State groups, ordinary Computing/Storage subscriptions for all peers, Program liveness only for Inspector/Developer and Inspector 500 ms heartbeat; Developer remains passive. Stop only the existing System Monitor once, observe the real coverage loss through native SSM/SDH and WSS, restart Monitor for fresh epochs and restored initial coverage; keep SDH/SCH/SSM/Logic/Web/Network identities and artifacts unchanged, restore Monitor on controlled failure. Correlate each of the ten first loss/recovery WSS deltas to the corresponding native SDH receipt (same Pi monotonic domain, conservative <1 ms age quantization), and verify at least three genuine stable freshness events per peer in each 4.5 s window, no fabricated periodic samples from the retired Monitor and continuing permitted Program/other traffic. Require 3 s freshness throughout; report maximum/descriptive nearest-rank p99 against proposed 100 ms (timing REVIEW if exceeded, not a physical or statistical long-run qualification). Local acceptance-rule tests 8/8, existing HTTPS startup 5/5, deployment regression 39/39 PASS. Target-only native/live run pending; TD-03 stays OPEN until actual evidence. No repeated build or deployment required.

- **ERR-012 target retry — role scope of the test client:** owner run at `f687a07` aborted at `state_sync` with generic synchronization assertion and `Five peers not ready; Monitor untouched` before the actual coverage change. Source review confirms the test requested Program for all five peers, contrary to the approved Observer projection; actual error frame was not logged. Reproduced deterministically through existing `registry_view` and `SubscriptionPlan` (`UNKNOWN_DATA_GROUP` for Observer Program). Fix only test subscriptions and traffic criteria: all five Safety/Computing; Program only Inspector/Developer, deny any Program data at Observers. Preserve contextual error type/group/code, fail closed. Local acceptance-rule 10/10 and HTTPS startup/actual role-projection admission 6/6 PASS. No production code, permissions or installed service change; retry the same target gate, TD-03 still OPEN. [ERR-012](../ENGINEERING_HISTORY.md#err-012--safety-acceptance-client-requested-controller-only-program-at-observers-27-december-2026).


- **TD-03 operational acceptance PASS / CLOSED (27 December 2026):** owner supplied `TD03_INSTALLED_INVENTORY` and `TD03_SAFETY_WSS_ACCEPTANCE_PASS` after `87f9d3f` test correction. One actual Monitor stop/start, native SSM/SDH coverage CURRENT 15/15 → UNKNOWN 0/15 → CURRENT 15/15, health UNKNOWN and physical_execution_allowed=false throughout, SCH restriction ACK true. Ten matched SDH receipt-to-WSS upper-bound samples on five role-scoped sessions: loss 4.259–5.352 ms; recovery 8.101–8.680 ms; descriptive nearest-rank p99/max 8.680 ms, within proposed 100 ms. Five genuine freshness events per peer per phase (50 total), max gap 1001.687 ms, max age upper bound 1005.987 ms (3 s limit); independent Computing/Program traffic by role, no Observer Program leak. Monitor fresh epochs and restored profile visibility, unchanged SDH/SCH/SSM/Logic/Web/Network identity/artifact checks PASS. Boot ID `567025df-4251-4493-98d6-4f8ce1638340` unchanged; no hardware commands / physical execution. This is diagnostic delivery evidence (not physical detection/stop, cold boot or long-run statistical p99). TD-03 current Core scope and ERR-012 CLOSED. Initial/recovered 15/15 observations report unknown measurement age; TD-27 remains open. Actual D.3 deployed six-artifact inventory now recorded in Engineering History; original exchange/fence transcript still not supplied. No repeat deployment required.

### TD-10 — Independent Storage owner, recovery and read path (P0; R03.A)

- **Type:** Defect / failure domain. **Source:** AUD-001, AUD-012; VIS-001, VIS-005, VIS-006, VIS-017, VIS-023.
- **Evidence / risk:** vision/worker.py:91–118 opens/reconciles storage before provider; manager.py/capture_execution.py block on unresolved/lookup; catalogue flock, scheduler status may mutate and contend.
- **Scope / corrective direction:** One writable catalogue/storage authority; separate camera lifecycle and read-only receipt/status, bounded admission/commit, reconcile unresolved by operation ID preserving evidence. Independent process preferred if fault tests justify (R03 design); no microservice per function or second catalogue. Preview may recover while capture remains unavailable; never bypass reservation, durability or unknown-owner fencing.
- **Acceptance:** AT04–08: kill at commit stages, disk full, old unsettled op, SQLite read errors, separate healthy preview, no false durable ACK/duplicate exposure, no mutation on status; reconcile with actionable state. Confirm recovery bound (external proposes ≤10 s preview).

### TD-12 — Real camera executor and permissions (P0; R03.C/R04.B)

- **Type:** Missing executor / partial. **Source:** AUD-003; VIS-004, VIS-018.
- **Evidence / risk:** SCH service.cpp:360–366 operational only logical program; old CaptureGateway disabled; Core has separate identities but Vision BENCH trust not equivalent to operational capability.
- **Scope / corrective direction:** Use actual Vision target bound to authenticated SCH Claim→Begin→execution→Storage receipt→Report; SSM relevant restrictions, fresh Control Ownership with Inspector/Developer and no Observer writes. No direct Web authority or fake hardware confirmation; remove bypass after verified replacement. Unknown unrelated peripherals do not alone block diagnostic action if relevant constraints established.
- **Acceptance:** AT01/06/13: both authorized roles, non-owner/Observer/expired/unauthenticated deny; scope receipt vs physical outcome; lost ACK no duplicate shot, exact namespace/UID/capability. Preserve no motion dispatch.
- **R03.C acceptance update (27 Dec):** R03.C bounded real diagnostic CAM01 PASS: actual Inspector Control WSS → SCH → Vision → Storage → completed receipt; preview restored. Observer capture-status read denied; full write-role/expiry/lost-ACK and R04.B operator Photo acceptance remain open. [Evidence](../ENGINEERING_HISTORY.md#r03c--real-diagnostic-cam01-acceptance-27-december-2026).

### TD-15 — Mission / Capture Point coordinator (P0; R06 (minimal identity R03/R04))

- **Type:** Planned not implemented / partial. **Source:** AUD-002; VIS-002, VIS-003.
- **Evidence / risk:** Robot Logic logic.cpp:27–49 supports real mode only; fixture Mission/identity checks, no durable production Mission/point membership. §21 and D02.B remain governing.
- **Scope / corrective direction:** Robot Logic owns Mission and Capture Point membership/completeness, Storage durable IDs/attempt/frame/metadata, SCH commands. R04 diagnostic explicitly non-mission; no fake START/FINISH. R05 minimal multiple diagnostic selection independent of production mission; qualify completeness before operational inspection.
- **Acceptance:** AT02/06/18: partial required members INCOMPLETE, repeat new attempt, restore identity, no auto motion/replay after restart, FINISH only on confirmed stop and durable closure.

### TD-16 — Protective and emergency path (P0; Before M1/any drive)

- **Type:** Planned/physical qualification. **Source:** AUD-004.
- **Evidence / risk:** SCH service.cpp:360–366 LOGICAL_ONLY; protective latch in RAM; §16/19 independent local safeguards, actual DJI loss-of-CAN response not proven.
- **Scope / corrective direction:** Keep no physical traction permission. Separate software protection lane, durable/restart-safe inhibit, explicit reset/fresh command, actual executor effect confirmation, assess local hardware watchdog/stop limits with physical safety review. No safety-certification claim or promise of stop merely from CAN ACK.
- **Acceptance:** Isolated protected bench only by owner; loss of Pi/CAN, E-STOP, restart/inhibit, stale command, no unintended resume. Define numerical physical bounds only after design/stand assessment.

### TD-04 — Data Registry semantics / permissions (P1; G2)

- **Type:** Deviation + approved policy to review. **Source:** AUD-021, AUD-041.
- **Evidence / risk:** Registry 7: 41 PERIODIC, 1 ON_CHANGE. identity.model, memory.total, swap.total, storage.total, network.interfaces/profile are static/discrete; permissions.py:33 gates Observer by PERIODIC, not explicit role scope. Network profile 1000/3000 ms was approved in Rev4.
- **Scope / corrective direction:** Review all 42 IDs end to end using canonical Data Registry and normative references; separate acquisition, SDH publication, HUD delivery, freshness. INIT/snapshot + change for persistent/discrete values, periodic measurements per requirements; dynamic capacities not assumed immutable. Explicit role group allowlist, not update-mode check. Do not duplicate registry. Observer Program visibility requires owner scope decision.
- **Acceptance:** Contract tests enumerate 42 IDs and future additions, only approved policies; initial snapshot immediately, unchanged state no semantic deltas, source loss and same-value restart remain visible, role matrix includes three Observers + Inspector + Developer. Network change decision separately reviewed.
- **Owner decision, 26 December 2026:** Approved seven discrete Data IDs in the §3.1 audit snapshot (Safety, model, RAM/swap/storage total, network interfaces and network profile) transitioning to INIT + ON_CHANGE; keep Program ON_CHANGE, other 34 PERIODIC policies unchanged, preserve current acquisition/independent freshness bounds and 24 unbound IDs. Observer retains current read-only Safety/Computing/Storage/Network visibility (17 LIVE IDs); Program remains Inspector/Developer only. The canonical Registry 8 contract and precise group/producer/delivery comparison are not yet implemented. No new data IDs, synthetic LIVE or role expansion.
- **R02.G.2.B staged:** explicit approved 17-ID Observer scope independent of grouping/cadence; groups admitted only with exact LIVE membership within that scope. HUD selects authorized groups and cadence by demanded Data IDs from the existing Registry response. Registry 7 is unchanged; no operational Web exchange. This decouples consumers before coordinated Registry 8; role and policy target regression pending.

- **Disposition, R02.G.2.C.3:** Registry 8 current 42-ID policy/role scope accepted in isolated and actual HTTPS/WSS tests; explicit 17-LIVE-ID Observer visibility preserved and Program forbidden to Observers. Current TD-04 policy/permissions scope CLOSED; future bindings and independent event timing/network acceptance remain in their corresponding TDs.

### TD-05 — Network profile authority / duplicate polling (P1; G2)

- **Type:** Deviation. **Source:** AUD-023.
- **Evidence / risk:** data_gateway.py:159–173 bypasses SDH via status file; NetworkProfilePanel.tsx:38–61 polls REST every second. Existing profile rollback is a separate transaction.
- **Scope / corrective direction:** Publish network profile/transaction state from existing authoritative owner through SDH; subscribe existing State path; no second source or periodic REST status loop. Acquisition may remain bounded if source lacks notifications. Keep one-shot details reads only if needed. No modification to rollback without separate approval.
- **Acceptance:** One valid owner; event delivery incl. transition/confirm/rollback/failure; zero periodic REST on open panel; Inspector read-only; exact existing network protection and isolation remain.
- **Owner decision, 26 December 2026:** root Network Transaction remains single profile/rollback authority. The existing System Monitor shall read its current root-owned status view, publish through SDH as separate `network.management.profile` producer within the current process/group; no new service/rights/Data ID. Developer details remain protected and fetched once on source `status_revision` change (initial acquisition included); countdown displayed locally, no periodic REST reads. Expose only the non-sensitive revision alongside existing public profile status; never infer verified profile during transition or fabricate producer health. Preserve root transaction, authorization, confirmation and rollback. Integration deferred to coordinated Registry 8 source block; G2.B does not yet remove legacy root-view Web read/panel polling.
- **R02.G.2.C.1 staged:** qualify native bounded root-status parser and Python details revision agreement first, using existing Protobuf JSON utility and root-owned file identity; no binding/parallel runtime source or root engine change. Owner approved TRANSITION with active=null during unverified profile transitions. Validation: actual same boot, fixed root path/UID, bounded read, no symlink or writable parent/file, reject replacement during read; configured identities, valid endpoint and phase/deadline. Public projection only active/confirmed/phase/status_revision. Tests cover transition, expiry, recovery, loss, malformed source, owner and file defenses, and cross-language token parity. Python 45 focused tests PASS, native target build/parity pending (no local Protobuf/CMake). Registry 7 and all existing runtime behavior unchanged unless installed; no installation in this isolated stage. After native qualification integrate profile producer and Registry 8 end-to-end; TD-05 remains OPEN.
- **R02.G.2.C.1 target follow-up:** Pi native build and CTest 3/3 PASS at `34d3df3`; Python test suite halted with 3 failures/2 errors. Exact signature reproduced locally with umask 0002 (test-created file 0664 correctly rejected). Python test/acceptance fixtures corrected to match root publisher's explicit 0644; no production relaxation. Preserve CTest evidence, rerun target Python/Monitor access/native-Python parity before Registry 8 integration.

- **R02.G.2.C.1 target acceptance:** Pi target follow-up at `d73740c`: actual umask 0002 confirmed. Python focused regression 45/45 PASS (13.632 s); native parity build PASS, Monitor UID read access PASS, `NETWORK_PROFILE_CPP_PYTHON_REVISION_PASS` and `NETWORK_PROFILE_EXISTING_ROOT_VIEW_READ_ONLY_PASS`; the previous native CTest 3/3 at `34d3df3` remains valid. All six existing services active; no hardware commands or persistent configuration change. ERR-009 closed by matching target evidence. R02.G.2.C.1 isolated acceptance PASS; no operational deployment.
- **R02.G.2.C.2 staged:** canonical Registry 8 implements the approved seven ON_CHANGE policies. Native Monitor/SDH and supervisor add the fourth independent profile epoch under the existing principal; SSM coverage remains 15 OS IDs. Web all-LIVE SDH projection, six ON_CHANGE groups (including Program) and two periodic groups. Developer details correlated to source revision without polling, TRANSITION active=null, root Network Transaction untouched. Observer 17 unchanged. Local source verification only; target build/isolated integration, then coordinated installation and actual operational evidence required. TD-04/05 remain OPEN.

- **R02.G.2.C.2 partial target acceptance, 27 December 2026:** Pi result at `98427e1` (target log received 27 December 2026): all native binaries built and CTest 9/9 PASS (Monitor 3, SSM 2, SCH 2, Logic 2); Registry/supervisor 17/17 PASS. Both Python runtimes passed real Monitor → SDH root-profile publication, independent acquisition/freshness, stale-generation/loss fences, SSM isolated observation, seven SDH authority checks, SSM/SDH/SCH integration and Robot Logic LIVE IPC. SSM grant retirement to status 22.959 ms (system Python) / 23.267 ms (Web venv). No hardware commands, persistent configuration change or physical execution. Native five-peer Web integration then halted at `five State peers`; backend/frontend full regression, production build and final installed-service check did not run. The native acceptance harness subscribed the Inspector to seven groups but omitted the mandatory Program group; other peers only subscribed Computing. The unchanged server correctly requires an initial snapshot or eligible source error for every group in the role's Registry before Control can bind. Fix the test only: use authorized Registry metadata, verify ACK and complete initial snapshot for every group per peer (8 groups Inspector/Developer, 7 each Observer), then require all five streams synchronized. No change to production readiness, scopes, authority or binaries. A local five-peer ASGI regression proves incomplete bootstrap cannot synchronize and complete authorized bootstrap does; State/Control/role suites 55/55 PASS. Preserve accepted native build/evidence; rerun native Web integration using the existing immutable build directory, full Web regression, frontend build and final service check. No deployment until isolated acceptance PASS. [ERR-010](../ENGINEERING_HISTORY.md#err-010--native-web-acceptance-omitted-the-mandatory-program-group-27-december-2026).

- **R02.G.2.C.2 target acceptance, 27 December 2026:** Pi follow-up at `d05d920`: native SDH/Web five-peer gateway (LIVE, deliberate source loss, empty generation, recovery, browser contract and independent Control heartbeat) PASS; backend 326/326 (48.585 s), frontend 200/200, production TypeScript/Vite build PASS; all six existing services active. This completes the retained native evidence at `98427e1` with no production changes in the harness correction. R02.G.2.C.2 isolated acceptance PASS; ERR-010 closed. No installed release exchange, physical execution, real profile switching/rollback or operational timing qualification. TD-03/04/05/06 remain open pending operational evidence and remaining G2 scope.

- **R02.G.2.C.3 staged, 27 December 2026:** Owner approved the coordinated R02.G.2.C.3 Data Registry 7 -> 8 deployment, retaining Command Registry 4. New fixed nine-entry updater stages and checks candidate/installed inventories, exact Registry policy delta, known installed binary revisions and retained SCH/client/wire/runtime/unit/network artifacts. All six units temporarily fenced/stopped, complete release and layouts verified before startup; no automatic rollback, no network/credential/permission/unit configuration or physical command changes. Post-start requires four Monitor epochs, VALID root profile, matching SDH/SCH generations, SSM restriction ACK and IDLE Logic with no physical authority. Operational HTTPS/WSS acceptance now also correlates each peer's public LIVE SDH profile and Developer protected details by status_revision. Local deployment regression 30/30 (9 new), supervisor 11/11, Registry generator 6/6, exact Git Registry 7 -> 8 delta and Python syntax PASS. Existing Pi accepted build retained; native candidate hashes were not printed in isolated acceptance, so preflight records current artifact digests and rejects changes during staging. Actual Pi install and operational acceptance pending; no cold boot/network profile switch or remaining G2 closure.

- **R02.G.2.C.3 acceptance harness correction:** Owner operational run at `47cbd9e` first returned HTTP 409 during Inspector admission (existing role/session conflict; no evidence of incorrect PIN). After Web restart, HTTPS acceptance raised `RuntimeError: coroutine raised StopIteration`; the supplied trace begins after the original failing frame. Source review confirms a deterministic harness defect: initial Computing REST snapshot is asked for system.safety.status, which Registry 8 delivers only in the separate Safety group. Correct only the acceptance client: request Computing and Safety independently inside the existing bounded startup check, validate revision and shared Web generation, preserve all LIVE validity/restriction/ACK criteria, and report missing or duplicated records explicitly instead of StopIteration. No installed subsystem, Registry or authority changes. Five focused harness regressions and deployment regression 30/30 PASS locally. Target acceptance still pending; reset Web sessions only before retrying HTTPS/lifecycle acceptance, not the Registry migration. [ERR-011](../ENGINEERING_HISTORY.md#err-011--operational-acceptance-used-the-previous-computingsafety-grouping-27-december-2026).

- **R02.G.2.C.3 target acceptance, 27 December 2026:** Owner Pi console at `f73d968`: `SCH_OPERATIONAL_HTTPS_PASS`. Registry 8 checked by actual HTTPS/WSS; native SSM restriction, Inspector mode roundtrip, Program ON_CHANGE (64.491 and 46.609 ms; six freshness events, maximum gap 1033.955 ms), non-owner/Observer denials, root-profile read-only projection and exact SDH/protected Developer revision match PASS. Five concurrent authenticated peers (Inspector, Developer, three Observers), takeover/release, browser contract, identity/DAC and Polkit denial PASS. Web SIGKILL and manual restart, Logic SIGKILL, SCH SIGKILL and ordered restart with fresh SSM/Logic generations PASS. Boot ID `567025df-4251-4493-98d6-4f8ce1638340` unchanged; cold boot not tested, no hardware commands, physical execution disabled. R02.G.2.C.3 operational acceptance PASS; ERR-011 closed. Owner supplied the final acceptance log, not the preceding updater digest/fence transcript; a fresh installed inventory can be recorded with the next target gate, without repeating migration. Actual network profile switch/confirmation/rollback, measured Safety WSS transition under load, remaining TD-06 non-owner Control delivery and TD-27 age/measurement work remain open; no new permissions/physical qualification inferred.


- **TD-05.1 actual root rollback worker acceptance (27 December 2026):** owner approved physical-access, root-only testing of the existing bounded systemd workers, without a new module, service, authority or production change. Target journal: Development → Standalone worker start 22926.984281 s, awaiting_confirmation 22934.129950 s, worker finished 22934.275965 s (7.292 s); automatic rollback worker start 23227.574937 s (300.591 s after switch worker start), finish 23237.728576 s (10.154 s). Installed timer OnActiveSec=300s, AccuracySec=1us; live IPv4/IPv6 wlan0 forward-drop guard VERIFIED; all six Core services active after rollback, owner reports HUD working. Root worker and independent timeout behavior PASS; exact final redacted confirmed/pending/recovery and endpoint output not supplied, nor a native SDH trace during transition. Successful worker return is not proof against Recovery AP fallback. No cold boot or routed packet-level isolation qualification.
- **TD-05 residual explicitly deferred by owner:** Developer Apply/Confirm intentionally disabled at current SCH cutover (backend command_enabled=false; POST action 403; both UI buttons disabled; existing acceptance requires read-only). Preserve this protection. Combine actual explicit confirmation and return to confirmed Development with future approved SCH Maintenance Admission acceptance, including exact root journal/endpoint, SDH/WSS transitions and protected details revision, role denial and zero periodic REST reads. Source review also shows root status publication is via worker ExecStopPost/boot ExecStartPost; during switching, the existing root view can retain the prior profile until publication. Native transition evidence (including truthful active=null while unverified) must be checked and any proven gap corrected under the same authoritative root owner, not by a competing source or UI override. TD-05 remains OPEN / residual deferred, not a full PASS. Owner approved proceeding within G2; no new module or temporary workaround.
- **TD-05 owner-approved implementation (27 December 2026):** Command Registry 7 adds only `network.profile` SWITCH/CONFIRM via native SCH. Current Developer lease, IDLE, current root status revision and settled Storage/operations required. Exact existing root worker start, no Web OS privilege, no new Data IDs or services; independent rollback unchanged. Local registry/core and static Polkit checks passed; target compilation, installed scope and live confirmation/return acceptance pending. Root transition publication timing not changed. TD-05 remains OPEN until evidence is received. Pi build attempt: native yorik_sch linked, but SCH IPC probe picked SDH service.hpp via a PUBLIC include path (missing sdh_state_v1.pb.h). Corrected the SDH profile reader to an implementation-only dependency and kept its include paths PRIVATE; standalone C++ header syntax and registry tests pass locally. Target rebuild pending; installation was not reached. Follow-up: owner trace reaches coordinated installation after native build and isolated gates; preflight stops before mutation because the historical Web Network Polkit rule is absent. Accept only absence or exact historical rule before exchange, verify the newly installed rule strictly afterward. Three focused installer tests PASS locally. Live scope and switch/confirmation still pending.


### TD-06 — State and Control delivery (P1; G2)

- **Type:** Deviation / efficiency. **Source:** AUD-024, AUD-025.
- **Evidence / risk:** state.py/subscriptions.py/data_gateway.py: per-subscriber timers, drift and global SDH version in sample key; controlChannel.ts/control.py status polling without lease. Full group snapshots are approved; heartbeat 500 ms remains mandatory.
- **Scope / corrective direction:** Use group evidence keys, correct wake/deadline scheduling and ownership-change notifications; reuse snapshots and encode per permitted role only if measurements justify. Preserve State/Control independence and approved heartbeats; no global wait-all and no weakening source freshness.
- **Acceptance:** Five sessions, unchanged group not falsely updated; ownership changes promptly (proposed ≤200 ms); initial snapshot, reconnect, lease/revocation/reservation non-regression; measured cadence p99 and CPU, no unnecessary status polling.
- **R02.G.2.B staged:** group sequence keys now use group-local producer generation/sequence, value, quality and evidence times, not unrelated SDH version/publication; periodic deadlines remain anchored, missed ticks skipped, no catch-up burst. ON_CHANGE can convey partial genuine receipt renewal in metadata-only events; unchanged IDs' local freshness deadlines cannot be renewed, and unavailable values remain unavailable. Existing initial snapshot/resync and role boundaries retained. Registry 7 isolated target regression at `605773b`: full backend 324/324, Node 200/200, TypeScript/Vite build and six existing services active. Source prerequisite PASS, no runtime exchange; Control non-owner status polling, actual five-session delivery/cadence/CPU measurements remain OPEN.

- **R02.G.2.C.3:** actual five-session State/Control bind, logical takeover/release, denial rules and restart-generation non-regression PASS; Program on-change 64.491/46.609 ms and independent freshness verified. Existing non-owner control.status polling at 500 ms remains; timing of all State groups, Safety transitions, Ownership changes, resource metrics and removal of redundant non-owner polling remain OPEN.

- **R02.G.2.D.1 staged:** owner approved replacing non-owner status polling with SCH-owned semantic revision notices over existing YCL PUB/SUB and correlated OwnershipQuery snapshots. Native `ownership.sock` shares the existing Web capability, with generation/adapter/namespace, sequence and monotonic timestamp; compact 1 s announcement, 3 s receiver freshness, no lease/session payload or authority grant. Normal HELD renewals do not change the semantic revision; warning, expiry, reservation, grant/retirement and protection do. Local strict C++ ownership (10 groups) and SCH Core (12 groups), supervisor 9/9 and registry generator 6/6 PASS; native wire/DAC/timing test added, target evidence pending. D.2 must bind the existing Control WSS and remove non-owner polling, with initial/gap recovery, local countdown and five-peer timing/resource acceptance. Existing lease algorithm, registries, installed release and hardware authority unchanged. TD-06 stays OPEN.

- **R02.G.2.D.1 target acceptance PASS:** owner console at `40e6854`, build `yorik-r02g2d1.sLZxLW`: CTest 2/2, registry 6/6, supervisor 9/9, client 14/14 and seven SCH plus nine Ownership native IPC groups in both Python runtimes. Grant notification 4.264/4.310 ms, autonomous warning 1001.503/1001.025 ms, reservation 2000.746/2001.962 ms after last heartbeat; PAUSE p99 2.131/2.118 ms (100 samples each). Stable announcement, late subscriber resync, UID/GID, recovery and protection fences PASS. Six existing services active, no persistent changes or hardware commands.
- **R02.G.2.D.2 source staged:** single Web YCL SUB replaces the 1 s watch query; confirmed snapshot only on initial, semantic revision change or gap. Per-bound Control WSS current view or compact source liveness, independent from correlated `control.snapshot` ACKs and the 500 ms owner heartbeat. No `control.status` client/server path; single eligible Inspector SYNCHRONIZE per new potentially vacant revision, native grant decision only. Reservation seconds projected locally against monotonic time; no grant on zero. Native/source silence retires existing adapter, no replay. No new service, Data ID, rights, Registry or native algorithm. Local focused backend 26/26 and frontend regression 204/204 PASS. Target isolated five-session ASGI/native acceptance, full regression/build, coordinated deployment and actual HTTPS/WSS measurements pending. TD-06 stays OPEN.

- **R02.G.2.D.2 target isolated acceptance PASS:** owner console for the `176a1ff` integrated source, build `yorik-r02g2d2.QmwTPQ` (D.1 accepted native probe reused). Native Ownership + actual isolated Web ASGI 14/14 groups, full backend 334/334 (51.120 s), frontend 204/204, TypeScript/Vite production build PASS. Five synchronized State peers (Inspector, Developer, three Observers), two Control peers: 3.001 s stable window, zero OwnershipQuery RPC, six owner events, native anchor max gap 1001.085 ms, take push 11.801 ms, handback push 6.826 ms. Web process CPU 0.793% of one core over this short isolated window, peak RSS 62032 KiB; not a controlled before/after or operational resource comparison. Native grant notice 4.273 ms, warning 1000.402 ms, reservation 2000.688 ms after last heartbeat. Role rotation, old lease denial, State loss/reservation/new pair, no local fallback on native loss PASS. All six installed services active, no persistent changes or hardware commands. Ready for separately approved coordinated D.3 release exchange and operational HTTPS/WSS acceptance; TD-06 stayed OPEN until operational and remaining gates. At D.2 no actual TLS, physical authority, real profile switching, cold boot or full operational resource qualification inferred.

- **R02.G.2.D.3 deployment staged (owner approved):** fixed six replacements only (SCH binary, launcher, client and generated additive binding; Web app and production bundle). Compare accepted D.1/D.2 build paths, source inventory, regenerated binding parity and inspected installation; stage and verify all digests before exchanging while Web, Logic, SSM and SCH are fenced/stopped. Preserve SDH/Monitor PIDs and generations, Registry 8/Command Registry 4, core artifacts, active network dependencies and confirmed network journal. No automatic software rollback, new permissions or hardware commands. Local deployment regression 39/39 PASS including nine D.3 checks; proc counter sample/identity check PASS. Actual target preflight, cutover and HTTPS/WSS acceptance pending. Operational test adds a read-only Web CPU/RSS sample over the full HTTPS scenario (including five peers), not a controlled idle/before-after comparison. TD-06 remains OPEN.

- **R02.G.2.D.3 operational acceptance PASS (2026-12-27):** owner supplied the final `SCH_OPERATIONAL_HTTPS_PASS` log following the `df0f3d6` deployment instructions. Five concurrent authenticated peers, actual HTTPS identity/DAC and Polkit denial, LIVE SSM projection, Inspector SCH/SDH Mode roundtrip, non-owner/Observer denials, root-profile read-only projection and exact protected details/SDH revision match, browser contract PASS. Program change 48.909/32.567 ms; six freshness events, maximum gap 1035.301 ms. Standby Control source liveness maximum gap 1001.756 ms; takeover/handback push 11.110/7.287 ms. Web SIGKILL/manual restart, Logic SIGKILL and SCH SIGKILL/ordered restart with fresh SSM/Logic generations PASS. Existing acceptance checks unchanged unrelated service states/PIDs across the scenario and network engine check; no cold boot or hardware commands, physical execution disabled; boot ID `567025df-4251-4493-98d6-4f8ce1638340` unchanged. Complete HTTPS scenario (including five peers, login/state/control and denial checks) 12.994 s, Web CPU 10.004% of one core, RSS start/end 69952/70304 KiB, lifetime peak 75136 KiB. This is not a controlled idle/before-after resource comparison or a long-duration memory test. D.2 isolated five-peer zero stable OwnershipQuery evidence and D.3 real event delivery close the targeted non-owner Control polling correction; TD-06 remains OPEN for remaining State group cadence/p99 and broader measurement gates. The owner supplied operational acceptance, not the preflight/exchange inventory transcript. The subsequent TD-03 target run supplied read-only actual installed six-artifact digests (recorded in Engineering History); original maintenance fence/exchange transcript remains unavailable, no repeat deployment required.

- **TD-06/27 combined measurement staged (owner-approved single Pi run):** existing TD-03 acceptance harness adds optional diagnostic-only cadence mode, with no production deployment or service actions. Actual Registry 8 role metadata and effective group ACKs, 15 s owner-cleared idle baseline then equal 60 s one-/five-session windows, owner heartbeat and passive Developer, original role fences. Report per-peer/group sample counts, observed gaps and descriptive nearest-rank p99/max, periodic jitter, genuine per-ID receipt gaps, semantic duplicates and client receipt age (same-Pi UTC estimate with clock-offset-change check), current native/WSS measurement-age availability, six service CPU/RSS/thread/main-thread context-switch samples. Flag missed/freshness/invalid/duplicate evidence for review; do not infer long-run p99, React profiler, capture load or physical qualification. Preserve installed artifacts/authority identities/Network journal and test-session cleanup. No new modules or production changes; no repeat of prior fault/restart gates. Local 14 focused acceptance rules, 10 subscription rules and isolated registry-driven synchronization rule PASS; actual target run pending.

- **TD-06/27 owner single target run halted (27 December 2026):** at `c0ac45c`, target reached IDLE_BASELINE_END; first Inspector initial Safety WSS snapshot rejected by the new test's assertion that measurement_time and age_ms must be both present or both absent. Source proof: SSM service publishes measurement_monotonic_ns without measurement_utc_ns; SDH computes age_ms from same-host monotonic time while UTC remains independently optional (wire contract Sample/Record); Web faithfully projects these fields. Logic uses the same legitimate monotonic-only form. ERR-013 is a test defect, not evidence of a Core fault. Correct assertion only; locally qualify all four combinations and reject invalid age. No runtime changes. No one-/five-peer windows, idle resource numbers, or final preservation check were returned, so no new timing/resource PASS. Preflight and native 18-LIVE-source snapshot gate precede the idle markers and ran, but detailed native ages not printed. Owner authorized one target run only and explicitly directed onward development; defer residual cadence/resource/measurement-age qualification, retain previous TD-03/04/06 Control and lifecycle acceptance. No repeat target run in this session.

### TD-07 — IPC fault isolation and progress watchdog (P1; G3)

- **Type:** Risk / missing qualification. **Source:** AUD-007, AUD-008.
- **Evidence / risk:** System Monitor/main.cpp:123,151–155; SSM/service.cpp:126; Robot Logic and Web fail on RPC loss; systemd rate limits can stop restart; live hung worker not detected.
- **Scope / corrective direction:** Classify read/publication, mutation, authority loss, hang, shutdown. Reauthorize producers via trusted supervisor/new grants where generation changes; read recoveries and DEGRADED/STALE not fake valid; unknown mutation reconciles, never replay. Watchdog reflects actual progress, bounded restart/rate limits and visible terminal fault; no endless restart storm or relaxed interlocks.
- **Acceptance:** Fault injection SIGSTOP/timeout, SCH/SDH interruption and restart, monitor hang; no stale lease, no wrong generation, no repeated mutation; recovery without Web session loss when safe, bounded failure/diagnostics otherwise; actual cold boot in G4.

### TD-09 — Controlled deployment and manual restoration (P1; G0/G4; R07 remaining)

- **Type:** Deployment gap / narrowed owner scope. **Source:** AUD-010, AUD-037, AUD-035; VIS-042.
- **Evidence / risk:** install_runtime.sh lacks current six-service clean install; registry5/6/7 scripts interdependent; update_registry7.py:121–155 exchanges installed release but no automatic rollback. unit hardening varies; old polkit/drop-ins may be installed (UNKNOWN).
- **Scope / corrective direction:** Git pinned baseline and owner-attended maintenance only; document tested manual re-install/restoration, preserve data/config/credentials and start fence; no automatic A/B, repository release directory or generalized code rollback mandated. Before R03, inventory actual units/paths, start fence, baseline and recovery instructions. R07 reproducible current clean install/manual restore and simplify migrations once justified. Network transaction confirmation/automatic rollback remains distinct mandatory behavior. Review service hardening by actual privilege/device access; delete only obsolete policy after inventory.
- **Acceptance:** G0 read-only installed inventory, known-good revision, safe recovery prerequisites; G4 compatible six-service cold boot and, if required, safe manual restore on spare/controlled system; R07 clean install + repair. Separate network failure/confirm/timeout rollback test; no loss of current connectivity, no secret or media overwrite (AT19).

### TD-11 — CAM01 native ownership and bounded lifecycle (P1; R03.B)

- **Type:** Defect / risk. **Source:** AUD-011, AUD-017; VIS-008, VIS-010, VIS-012, VIS-015, VIS-016.
- **Evidence / risk:** provider _claims process-local; manager._restore_preview/AF_FAILED; worker cleanup may wait indefinitely; snapshot refreshes observed_ns apart from actual device observations.
- **Scope / corrective direction:** Verified binding and exclusive ownership across processes/probes; separate AF operation failure from unknown driver; bounded shutdown/supervisor escalation with no unsafe re-entry; real observation timestamp vs IPC health; restore preview after proven settlement. Distinguish readiness from capability.
- **Acceptance:** AT03/07: second provider denied, missing/duplicate binding, repeated AF failures (20 proposed), hung job, SIGTERM, restart and late reply; actual camera state not refreshed by query, no duplicate capture.

### TD-13 — Operational Vision preview and actual iPad (P1; R04.A)

- **Type:** Defect / hypothesis / gap. **Source:** AUD-015, AUD-019; VIS-013, VIS-034, VIS-038, VIS-039, VIS-040, VIS-043, VIS-044.
- **Evidence / risk:** LivePreview.tsx:53–92 exact Content-Type/boundary/geometry and generic STALE catch; runtime.py cleans BENCH env, no Vision unit; five-viewer evidence was BENCH, iPad failure unlocalized.
- **Scope / corrective direction:** Supervised configured CAM01 service with explicit root/sockets/peer identity, validated actual camera status via SDH, existing Vision diagnostic modal only; instrument HTTP/header/body/parser/decode/render/age, first compare real Safari with reference. No pre-approved MIME correction or new streaming stack. Separate source freshness and browser render, capture pause accurately, single status. CAM05 only MainHUD.
- **Acceptance:** AT11/12: actual iPad sustained live view (30 min proposed), desktop reference, sleep/reconnect/revoke/slow reader, five sessions, no stale-as-live. No CAM01 substitution for CAM05. Actual network/render evidence, not HTTP 200.

### TD-14 — Durable diagnostic photo / final archive (P1; R04.B/C; R06 remainder)

- **Type:** Gap. **Source:** AUD-018; VIS-025, VIS-045.
- **Evidence / risk:** Storage contract §03 V05.A; current WORKING TIFF/JSON and ArchiveFixture; no final archive/manifest/retention. R04 diagnostic not production Mission.
- **Scope / corrective direction:** Actual native DNG + contemporaneous metadata, immutable committed receipt; real segregated diagnostic root in one catalogue, no fabricated Mission. Existing MediaViewer by actual Media ID, qualified JPEG/AVIF derivative full 4608×2592, 1:1 zoom/pan, original retained. R06 final immutable archive/manifest, sync, verification and retention; no blanket RAW+derivative permanent policy.
- **Acceptance:** AT13 on actual tablet: Photo→real native capture→durable receipt→viewable original-dimension result, reload/restart, hash/provenance, failure truthful; derivative failure preserves DNG. AT18 final server verify before authorized cleanup.
- **R03.C acceptance update (27 Dec):** R03.C verified actual durable diagnostic DNG+JSON, native format signature and independent hashes, TEST material, no Mission; R04.B/C native-size decoded derivative and actual tablet viewer, R06 archive remain open. [Evidence](../ENGINEERING_HISTORY.md#r03c--real-diagnostic-cam01-acceptance-27-december-2026).

### TD-17 — HUD LIVE validity and fixtures (P1; Before corresponding LIVE source; R04 for Vision)

- **Type:** Latent defect / partial. **Source:** AUD-016, AUD-045; VIS-041.
- **Evidence / risk:** testPresentation.ts only accepts TEST/FIXTURE; 24 future LIVE IDs would show —. Core synthetic telemetry removed; course/Archive/other UI drafts remain.
- **Scope / corrective direction:** Real/unknown/stale source distinction per data; support LIVE for each assigned ID; no simulated operational values, placeholders clearly absent/unconnected, preserve designs and isolated test fixtures, no fabricated archive. Remove obsolete runtime fixtures only once replacement approved.
- **Acceptance:** Parameterized LIVE VALID/STALE/UNINITIALIZED for future IDs; no unsupported operation enabled. Observer read-only; real active Vision/media prior to archive cleanup.

### TD-18 — Multi-camera binding and remote time/ownership (P1; R05 (R03.B binding slice))

- **Type:** Planned not implemented. **Source:** AUD-014; VIS-007, VIS-019.
- **Evidence / risk:** worker.py fixed CAM01 and BENCH root; per-host monotonic permits not portable to Pi Zero; §05/06 real CAM05 independent.
- **Scope / corrective direction:** Stable logical CAM01–05 bindings and verified capabilities, distinct generation/boot/node identity, receiver-local deadlines and time uncertainty; shared Storage, bounded per-camera operation, no independent copy of SCH. R05 selected/all diagnostic set, absent target explicitly unavailable, partial results retained, single selected preview.
- **Acceptance:** AT14/15: two native then remote/USB, duplicate/missing/restart faults isolated, actual partial outcomes, five cameras/terminals and resource budget; no invented cross-host synchronization.

### TD-19 — Exposure, quality and timestamps (P1; R04 minimum; R05 qualification)

- **Type:** Planned gap / risk. **Source:** VIS-009, VIS-011, VIS-014.
- **Evidence / risk:** Fixed BENCH exposure/gain/WB, AF flag ≠ useful detail, metadata not necessarily exposure-synchronous. Old estimates not qualification.
- **Scope / corrective direction:** Preserve first R04 native size/exposure/focus evidence; R05 qualified adaptive/manual profiles, distance/light/colour/defect detail and retake limits; acquisition/sensor/host mapping and time uncertainty; requested vs observed telemetry explicit. No fake pose or undocumented AE/AWB.
- **Acceptance:** AT09/10/13: actual source timestamp and validity, native-size decode and representative detail, controlled distances/light and measured failure/retake criteria; real scene test by owner.
- **R03.C acceptance update (27 Dec):** R03.C sidecar L09_DIAGNOSTIC@1 and actual AF-focused evidence verified; native dimension decode and representative scene detail/quality not yet qualified. R04/R05 remain open. [Evidence](../ENGINEERING_HISTORY.md#r03c--real-diagnostic-cam01-acceptance-27-december-2026).

### TD-21 — Processing scheduler lifecycle and throughput (P1; R03 status/scratch; R06 processing)

- **Type:** Defect / risk / measurement. **Source:** AUD-013; VIS-021, VIS-022, VIS-024, VIS-030.
- **Evidence / risk:** MAX_RECORDS 4096 incl terminal; MAX_PENDING 1024; one failure aborts batch; status invokes reconcile; orphan scratch before marker. Old benchmark 10.67 s/frame, after FINISH policy means throughput inadequacy not established.
- **Scope / corrective direction:** Bound pending rather than lifetime history; preserve durable completed provenance, isolate per-job failure (halt on actual unsafe global fault), read-only status, bounded scratch recovery. R03 reconcile minimum; R06 workload/recipe throughput and retention limits based on measurements.
- **Acceptance:** AT16/17: repeated representative 680-original workloads (external suggests 10 missions), one bad image doesn't block unrelated valid jobs, 2720 only if approved workload; profile post-FINISH duration and disk/thermal; no deletion of evidence.

### TD-23 — Durable event log (P1; Before real Mission (R06))

- **Type:** Planned not implemented. **Source:** AUD-020.
- **Evidence / risk:** §19.J, SCH operation results RAM; journald not equivalent to mission reconstruction.
- **Scope / corrective direction:** Use existing logging/events first; bounded durable command/lease/safety/mission decision records with correlation, loss accounting, retention; no blocking protection or logging every setpoint; separately justify process/DB.
- **Acceptance:** Reconstruct actual mission command chronology after restart, bounded resource cost and visible dropped records.

### TD-29 — Requirement-based acceptance and drift prevention (P1; G0 rules; every release)

- **Type:** Verification gap. **Source:** AUD-039.
- **Evidence / risk:** Test bounded_ledger expects permanent BUSY; missing independent PAUSE, 42 policy matrix, LIVE-validity tests. Existing regressions not sufficient proof; no CI noted.
- **Scope / corrective direction:** Use mandatory architecture conformance/change gate linked to current plan and real contracts; independent negative tests against approved requirement before implementation, cross-layer evidence after. Preserve useful isolated fixtures/tests; add smallest automated regression checks; no new CI system until warranted.
- **Acceptance:** Every block records exact requirement/code/contract/gate, forbidden behaviors and evidence. Test fails on intentionally wrong behavior before fix; review actual diff and end-to-end pass; no closure on build alone.

### TD-08 — SDH client / ZeroMQ context (P2; G3)

- **Type:** Optimization / evidence needed. **Source:** AUD-027.
- **Evidence / risk:** SDH consumer rejects useful full snapshot then resyncs; repeated context/RPC initialization reported. No cost measured.
- **Scope / corrective direction:** Audit identity/sequence/snapshot validation first, reuse already validated full snapshot where safe, reuse context per process and owner thread socket rules. Only optimize measured avoidable work; do not remove fencing.
- **Acceptance:** Measure resyncs, latency p99 and threads before/after; corrupted/mismatched snapshots denied; recovery/epoch regression.

### TD-20 — Motion/clearance sampling and HUD refresh (P2; Before M1/navigation binding)

- **Type:** Candidate mismatch. **Source:** AUD-022.
- **Evidence / risk:** Registry rates 10 Hz velocity, 5 Hz clearance/blade station vs §19.F.4 candidates 20–50 / 10–20 Hz. Not confirmed safety bounds.
- **Scope / corrective direction:** Define actual control, acquisition, SDH and display budgets separately before attaching relevant hardware. Keep control independent of HUD; no arbitrary target from candidate alone.
- **Acceptance:** Approved rate/latency/freshness contract, source characteristics and measured target loads; fake/absent data stays unavailable.

### TD-22 — Storage and processing I/O / integrity (P2; R03 critical API; R06 measured optimization)

- **Type:** Defect / risk / hypothesis. **Source:** AUD-033; VIS-026, VIS-027, VIS-028, VIS-029, VIS-031, VIS-032, VIS-033, VIS-047.
- **Evidence / risk:** manager.py repeated in-RAM digest; image_processing.py duplicate source copy/package queries; reader per request SQLite/schema check, scheduler cat._db. Recipe key/toolchain identity; VERIFIED/size not continuous integrity; overlapping indexes unmeasured.
- **Scope / corrective direction:** Narrow public writer/read API, connection lifetime; cache toolchain version per qualified process, bind recipe identity, remove only truly duplicate hash/copy. Preserve independent post-write/pre-ACK fsync/hash, verification age and pre-export/cleanup verification. Query plan before index change; no blanket rehash every UI read.
- **Acceptance:** AT04/05/17/18, real query plan and benchmark (e.g. 50 frames); immutable source, no altered provenance/retention; equal-size corruption tests; only change indexes with proof.

### TD-24 — Session availability and reconnect (P2; G3 test; fix if confirmed)

- **Type:** Risk / hypothesis. **Source:** AUD-036, AUD-040.
- **Evidence / risk:** Role-wide PIN lockout after 5 attempts/15 min; state.py second connection same cookie rejected 1013; stale TCP hypothesis.
- **Scope / corrective direction:** Test bounded role lockout DoS and same-session half-open reconnect; retain rate limit/brute-force protection, no weakening auth. If needed, explicit per-client/global admission policy and fenced replacement of old authenticated connection, no duplicate Control Ownership.
- **Acceptance:** Unauthorized attempts remain blocked, healthy valid sessions recover; blackhole TCP then reconnect and record first state. No security regression or IP-only bypass.

### TD-25 — Command contract, transport and obsolete paths (P2; R04.B + R07 cleanup)

- **Type:** Deviation / disabled legacy. **Source:** AUD-031, AUD-032, AUD-034, AUD-042; VIS-035.
- **Evidence / risk:** MAN/AUTO currently through authenticated REST 202+actual SDH; docs require Control WSS. Missing commands catalogue endpoint and repeated pinned revisions; disabled CaptureGateway, unused DataTransport/developmentStatus, development names.
- **Scope / corrective direction:** Before first new camera command align approved Control WSS route/lookup; generate canonical registry representation where useful, preserve revision/fencing checks. Remove old REST/capture paths only after successor verified, tests/types migrated, no duplicate command registry. Do not rename incidental names unless reduces confusion; distinguish physical traction vs actual diagnostic camera execution.
- **Acceptance:** One authoritative admission path; role/lease/unknown outcomes preserved; Command Registry/compatibility mismatch fail closed; source/type/build/dependency checks before removal.
- **R03.C acceptance update (27 Dec):** R03.C actual authenticated Control WSS admission and stable exact status-only lookup PASS. Event-driven operator completion and R07 obsolete-path cleanup remain open. [Evidence](../ENGINEERING_HISTORY.md#r03c--real-diagnostic-cam01-acceptance-27-december-2026).

### TD-26 — Demand-aware preview and scheduling (P2; R04/R05 measured optimization)

- **Type:** Efficiency. **Source:** AUD-029; VIS-037.
- **Evidence / risk:** Camera preview encoded without viewers; cascaded 100 ms gateway and 25 ms per viewer polling; estimated additional delay up to 125 ms.
- **Scope / corrective direction:** One bounded last-frame source and shared encode; use notification/new-frame wake where justified, demand-aware idle suppression when no other consumer needs frames. Keep independent navigation/course feed where required.
- **Acceptance:** AT12/15, compare acquisition-to-render median/p95, CPU and dropped/backlog across zero/one/five viewers; source health remains available; changes after actual iPad baseline.

### TD-27 — Measurement age and avoidable scheduling/render work (P2; G2 semantic correctness; measure before tuning)

- **Type:** Deviation / efficiency. **Source:** AUD-030, AUD-026, AUD-028.
- **Evidence / risk:** Monitor rejects populated measurement timestamp; native idle loops (estimated SCH 500/s, SDH 100/s, Robot Logic 20/s); React store compares age/time, Control context refresh.
- **Scope / corrective direction:** Record actual local measurement/read time where known, never substitute IPC time; unsupported unknown. Keep deadline/heartbeat timers. Measure idle CPU/wakeups, use bounded event waiting where beneficial; separate UI value/validity from age, avoid redundant renders, retain stale signal transitions.
- **Acceptance:** Telemetry timestamps validated; actual CPU/RSS/context switch/React profiler baseline at idle and workload; optimize only measured costs; no deadline/freshness regressions.

### TD-28 — Documentation and architecture control (P2; G0 + subsequent scoped corrections)

- **Type:** Deviation / partially addressed. **Source:** AUD-038; VIS-046.
- **Evidence / risk:** Root README/Logic status and Registry 7 acceptance now updated at a3c42ec; stale EN/RU banners and old §§03/21 JPEG vs DNG wording, status duplication remain; 31 mirrored chapters compared by structure/numbers only.
- **Scope / corrective direction:** Single active audit/plan; old audit deleted from working tree, immutable prior Git version; prior RemediationPlan is a redirect to this plan and immutable historical evidence. Resolve architecture/documentation contradictions by exact requirement and owner approval; distinguish design, implemented, tested. V05.A DNG source + approved final archival format; fix bad §03 link label. No wholesale rewrite or duplicate progress logs.
- **Acceptance:** All current handovers point to canonical plan; historical links pinned, EN/RU semantic consistency for affected clauses; no pending claim treated as PASS. Verify per-change architecture gate in §3.

### TD-32 — Authorization consistency across media (P2; R04 role/stream; G2 permission slice)

- **Type:** Risk / partial. **Source:** VIS-036.
- **Evidence / risk:** Web permission projection centralized for current Core but Vision/media paths and Observer scope unfinished; repeated checks can drift.
- **Scope / corrective direction:** Explicit canonical role/action scope at authorization boundary, reuse policy with necessary endpoint and stream revalidation, no role permission inferred from periodic policy, Observer sees approved current inspection media only; no historical archive/control writes.
- **Acceptance:** AT01/12: role matrix, revoke/logout mid-stream, namespace/identity mismatch, future media scope, no duplicate authority or privilege expansion.
- **Disposition:** G2 existing Core policy slice PASS (17-LIVE-ID Observer read-only scope, Program/Control denial and five-session operational role/restart fences at `f73d968`); Vision/media authorization remains OPEN in R04.
- **R03.C acceptance update (27 Dec):** R03.C Inspector ownership and Observer capture-status read denial PASS; this is not full mutation authorization, revocation or media-role qualification. [Evidence](../ENGINEERING_HISTORY.md#r03c--real-diagnostic-cam01-acceptance-27-december-2026).

### TD-30 — Repository hygiene and duplicated assets (P3; R07 scoped housekeeping)

- **Type:** Hygiene. **Source:** AUD-043, AUD-044.
- **Evidence / risk:** No .gitignore; personal .vscode/settings.json; external audit SHA256: 53 duplicate groups, 15 .gitkeep in nonempty dirs, root/assets duplicates and 52 Design_Reference SVGs, seven variants not identical.
- **Scope / corrective direction:** Add targeted ignore; remove tracked personal setting only with owner agreement, retain local copy; review dependencies and hashes, preserve design originals and evidence, no blanket SVG deletion. Remove genuinely unused .gitkeep and candidates in external audit list only after verification.
- **Acceptance:** SHA256/reference/asset diff and build checks; no files outside approved scope, no secret/media deletion or loss of screenshots.

### TD-31 — SRM and Configuration Manager (P3; Before five cameras / before settings Apply, separately)

- **Type:** Planned gap. **Source:** AUD-046.
- **Evidence / risk:** No implemented SRM/config transactions; §19.K planned distinct system scope.
- **Scope / corrective direction:** Measure/update resource budget and configuration ownership before related expansion; do not add a framework merely for completeness. Keep workbook sole purchases/time record; CSV technical BOM/resource maps not alternate spending ledger (clarify if required).
- **Acceptance:** Approved target resource budget and transactional config/readiness design only when relevant; no mismatch with source-of-truth rules.

## 5. Execution sequence and stop/review checkpoints

No implementation has been approved merely by publishing this plan. Each block needs concrete affected files/contracts, invariants, measured/approved acceptance criteria and explicit owner approval. No new hardware integration while applicable correction gates are open. P0 for future Mission or propulsion does not mean prematurely implementing that entire subsystem ahead of diagnostic R04.

**Owner sequencing decision (27 Dec 2026, following plan `410b53b`):** start isolated R03.A source development and sacrificial-root software verification now; combine applicable outstanding Core verification with later pre-operational Vision acceptance. This is a scoped timing deferral, not G3/G4 PASS, general gate waiver, permission to change installed services or enable camera/motion commands. Any applicable unresolved blocker must be addressed before operational deployment. Preserve previously accepted evidence and the existing network policy. R03.A.1 diagnostic path support remains staged until the combined target acceptance.

| Block | Work packages and scope | Gate before moving on |
|---|---|---|
| G0 — baseline & review | TD-28/29, current documentation, read-only Pi inventory, TD-09 manual restoration boundary. Preserve known baseline, no automatic code rollback system. | Owner approves concrete first block; evidence and installed baseline can be correlated; no unresolved current authority/config contradiction. |
| R02.G.1 — SCH | TD-01, TD-02, command/target contract and bounded ledger, related TD-25 contract changes only as necessary. | Independent target execution, PAUSE under active/Uncertain capture, ledger/replay/expiry tests; existing lease/roles and protective separation regression. |
| R02.G.2 — Data and authority visibility | TD-03/04/05/06 and TD-27 measurement-age semantics; TD-32 relevant role slice. Coordinated revision change only after approved per-ID and role decisions; keep first tick and valid freshness. | All current 42 policies traced/tested, role coverage, immediate events without duplicate polling, independent freshness, network rollback non-regression. Five sessions; actual timing measured. |
| R02.G.3 — operational lifecycle | TD-07, TD-08 validated client recovery, TD-24 targeted fault/security tests (fix only proven gap), TD-27 baseline/avoidable polling if justified. | Fault injection and bounded recovery without stale grant/lease or replay, truthful degraded state. Optimizations conditional on evidence and not expanding critical scope. |
| R02.G.4 — completion / Pi | TD-09 minimum manual restore procedure, TD-29 complete risk-based regression, coordinated compatible deployment, owner cold-boot/recovery and actual tablet acceptance with logs. | Cold boot of six services, measured ON_CHANGE/freshness/role/controller recovery, approved scope accepted. No need for advanced release/rollback structure. All G-stage blockers closed or explicit validated residual deferrals. |
| R03.A/B — Storage / CAM01 | TD-10, TD-11, R03 portions TD-21/22; binding/root/namespace, timestamp/quality metadata foundations TD-18/19. | AT03–08, no false receipts, exclusive owner and bounded recovery, safe preview when Storage unavailable, actual documented target readiness. |
| R03.C — camera command | TD-12, TD-02 receipt reconciliation, applicable TD-25 command/transport and TD-32 authorization. | Actual relevant SCH/SSM/camera capability; no legacy authority, no motion enable. AT01/06, isolated fault/replay. |
| R04.A — diagnostics and preview | TD-13, relevant TD-17/26/32; no unapproved transport fix. Actual selected CAM01 in Vision diagnostic modal. | AT11/12 actual Safari sustained and recovery plus Firefox, user session, render freshness, no stale-as-live; separate source and UI status. |
| R04.B/C — diagnostic photograph + viewer | TD-14 restricted slice, TD-12, TD-19 minimum quality and TD-25/32 relevant scope. | AT13 real operator photo → durable exact receipt + native DNG and metadata → real native-dimension derivative opened in existing MediaViewer with tablet 1:1 zoom/pan; reload/restart/read-only roles; no production Mission or CAM05 substitution. |
| R04 combined source checkpoint | Owner-approved combined R04.A–C source; no new services/registries/Mission or repeated R03.C acceptance. | Local focused checks PASS; target build, read-only hardware proof, actual operator Photo/viewer and outstanding AT11/12/13 cases remain open. See central history. |
| STOP and owner review | No automatic progression. All R04 blockers resolved; unresolved P2/P3 and future gaps explicitly scheduled and accepted. | Owner decides subsequent work. |
| Before M1/any traction | TD-16, TD-17 relevant LIVE, TD-20 acquisition/control budgets, TD-09 operational health as applicable. | Physical safety qualification and real DJI behavior on protected stand separately approved. |
| R05 — scale cameras | TD-18/19/26, TD-31 resource budget, TD-15 minimal point integration only with approval; keep diagnostic explicit selected/all distinct. | AT09/10/14/15 independent devices and failures, measured load; no unapproved production Mission. |
| R06 — Mission, processing, archive | TD-15/14 final, TD-21/22/23, TD-32 actual media scopes. | AT02/16–18 durable mission/point/manifest and batch/failure/retention evidence before inspection. |
| R07 — deploy/hygiene | TD-09 clean install/manual restore and consolidation, TD-25 legacy paths, TD-28 EN/RU consistency, TD-30 scoped cleanup, remaining verified TD-27 optimizations. | AT19/20 clean deployment and controlled recovery, full regression, no broken refs, preserve design evidence/configuration/data. |

### Acceptance matrix retained from VIS

All original AT01–AT20 survive in the mapped packages; this table provides the gate navigation, not a duplicated test suite.

| Test | Scope / packages |
|---|---|
| AT01 | Shared authority, lease/inhibit/revocation, denied Observer/unauthorized IPC: TD-01/12/16/32 |
| AT02 | Mission/point completeness, attempts, required/optional members: TD-15 |
| AT03 | Exclusive verified hardware ownership and maintenance: TD-11/18 |
| AT04 | Single writer, bounded admissions, durable receipt, replay: TD-02/10/22 |
| AT05 | Failure at admission/stage/rename/fsync/commit/ACK, preserved evidence: TD-10/22 |
| AT06 | Lost reply/restart/duplicate ID, no repeated physical exposure: TD-02/10/12/15 |
| AT07 | AF/native hang/cancellation/release, bounded safe preview recovery: TD-07/11 |
| AT08 | Disk reserve/full/corruption/unsettled operation, independent preview: TD-10/22 |
| AT09 | Sensor/host/remote timestamps and uncertainty, telemetry validity: TD-18/19 |
| AT10 | Exposure/focus/WB/representative detail and retake threshold: TD-19 |
| AT11 | Real tablet Safari phases and freshness, reference browser, recovery: TD-13 |
| AT12 | Five authenticated terminals, slow reader, capture pause, revoke: TD-13/26/32 |
| AT13 | Real native-resolution photo→durable diagnostic archive→tablet 1:1 view: TD-12/14/19 |
| AT14 | Two native then remote/USB camera ownership/independent failures: TD-18 |
| AT15 | Five cameras/terminals, measured CPU/RAM/temp/ISP/CSI/USB/NVMe/network/latency: TD-18/26/31 |
| AT16 | Representative repeated mission processing, queue/record lifecycle, workload/duration measured: TD-21 |
| AT17 | Deterministic processing provenance, toolchain identity, scratch/corruption/failure isolation: TD-21/22 |
| AT18 | Immutable archive/manifest, sync verification and authorized retention: TD-14/15/22 |
| AT19 | Reproducible deployment/manual restore and protected network rollback, config/namespace and boot/shutdown: TD-09 |
| AT20 | Full risk-based regression, cross-layer acceptance, recorded residual debt: TD-29/28 |

### Information hygiene and optimization candidates — retained, not automatic deletion authority

- Retire after replacement/dependency checks: disabled `capture_gateway.py` (migrate CaptureView/tests), dead legacy `dataTransport.ts` (type/tests still used), `developmentStatus.ts`, legacy REST snapshot/registry routes only after acceptance clients migrate; `tests/test_sch_cutover.py` tests current endpoint_env, not disposable just because name stale; revision 6 migration imported by rev7; preserve until current install path substitutes. Retired SCH qualification removal only after target inventory. `vision/bench_capture.py`, `probe.py`, `preview_probe.py`, `capture_priority_probe.py` remain useful; never delete probe/bench dependencies blindly. Old 49/50 polkit and 51/60 drop-ins, network window updater may be obsolete but target state must be checked. Never remove live networking, secrets, certificates, PIN files, database, media, receipts or recovery material.
- Assets: root 25 identical copies proposed by auditor, identical hud_final_review.png at two paths, seven differing SVG variants (20B_03/07/11, 20D_01/02/03, 20E_01), 52 Design_Reference copies, .gitkeep in nonempty dirs; check reference graph, evidence status, visual differences, hashes first. Do not redraw approved assets. Add ignore rules without accidentally hiding needed source.
- Resource optimizations in TD-06/08/21/22/26/27: record baseline over identical workload, one vs five terminals, idle and actual capture, per-core CPU/RSS/thread/wakes, NVMe IO, temperature/throttling and latency percentiles/maxima; decide whether benefit justifies maintenance. Do not optimize away verified fences, fsync, integrity checks, liveness, independent roles or safety path. Old candidate numerical benchmarks (100 ms safety/PAUSE, 200 ms ownership, 1.1 s periodic cadence p99, ~2% one-core idle threshold, preview latency targets) are **proposals**, not accepted limits.
- On Pi only with owner approval, read-only inventory of effective units/drop-ins/restart count and active PIDs, installed binary/config roots, polkit paths (no secret content), repository tracked/ignored status and old Vision BENCH data directories; compare with recorded revision. No deletion/remount/restart/installation in this documentation step. No requirement to build a new automatic rollback framework.

## 6. Open decisions and immediate next action

- **Now:** G0 and R02.G.1 logical Core accepted. Data Registry 8 / Command Registry 4 retained; R02.G.2.C.3 and D.3 actual HTTPS/WSS/lifecycle PASS, D.1/D.2 isolated target acceptance PASS. TD-03 Safety WSS actual coverage loss/recovery PASS and CLOSED for current Core; ERR-009/010/011/012 closed. TD-04 current policy/role scope and TD-32 Core role slice accepted. TD-06 non-owner Control polling correction accepted. TD-05 actual unconfirmed switch/independent rollback worker PASS; exact final profile evidence and confirmed switch/return, transition projection and Developer admission acceptance remain OPEN, explicitly deferred by owner to combined Maintenance Admission qualification. TD-06 State cadence/p99 and relevant TD-27 measurement-age semantics remain OPEN. Cold boot and hardware actions not tested in this G2 checkpoint. See §4 TD-03/05/06 for evidence; actual installed D.3 inventory recorded in Engineering History, original exchange/fence transcript not supplied.
- **Next:** Owner limited this session to one combined TD-06/27 target test and directed onward development prioritizing working cameras; the run halted at startup (ERR-013 test contract error, locally corrected, not target-retested). Residual G2 measurement qualification is explicitly deferred, not closed or evidence of Core failure; no further target run in this session. Proceed with planned lifecycle/deployment gate review (G3/G4) and R03 camera/Storage design and isolated development as applicable, without skipping safety/authority/operational gates or re-enabling direct Web dispatch. Agree exact affected scope and any further sequencing/deferral with owner before production implementation. TD-05 residual remains deferred to approved SCH Maintenance Admission acceptance. Retain Registry 8/Command Registry 4, sole SCH authority, 500 ms owner heartbeat, independent warning/expiry/reservation, explicit role scope and State/Control separation. No new services, Data IDs, authority or hardware changes without owner approval.
- Before G3: approve relevant process-level recovery/restart and fresh-grant design, preserve fail-closed behavior, no infinite restart storm or automatic command replay.
- Before R03: select minimal Storage failure-domain design after examining existing provider/catalogue and fault behavior; separate supervised writer is preferred if evidenced, not prescribed simply because it is a component. Reconcile DNG source/legacy JPEG documentation in approved scope and agree exact diagnostic namespace/quality/receipt.
- Before M1/R05/R06: separately approve physical safety, actual motion rates, camera set and resource budget, Mission lifecycle, processing duration/format/retention, Logger and config/SRM scopes. AUTO can remain logically selectable with START blocked while navigation/Mission unqualified; any different selection logic needs owner approval.
- A change of architecture is a documented decision, not a local implementation convenience. Implement, verify and close only with evidence, not merely a green test count.

## 7. Traceability index

Every VIS-001…047 and AUD-001…046 has one primary TD mapping in the active register. Initial automated check at consolidation: 47/47 VIS, 46/46 AUD, no duplicated primary IDs or missing IDs. Keep this table to make the prior audit deletion reversible in reasoning even without its original file in the working tree; historical details remain in Git and owner's external original report. Not all source severity labels are carried unchanged; the package's gate determines actual implementation priority.

| VIS source IDs | Consolidated work |
|---|---|
| VIS-020 | TD-02 |
| VIS-042 | TD-09 |
| VIS-001, VIS-005, VIS-006, VIS-017, VIS-023 | TD-10 |
| VIS-008, VIS-010, VIS-012, VIS-015, VIS-016 | TD-11 |
| VIS-004, VIS-018 | TD-12 |
| VIS-013, VIS-034, VIS-038, VIS-039, VIS-040, VIS-043, VIS-044 | TD-13 |
| VIS-025, VIS-045 | TD-14 |
| VIS-002, VIS-003 | TD-15 |
| VIS-041 | TD-17 |
| VIS-007, VIS-019 | TD-18 |
| VIS-009, VIS-011, VIS-014 | TD-19 |
| VIS-021, VIS-022, VIS-024, VIS-030 | TD-21 |
| VIS-026, VIS-027, VIS-028, VIS-029, VIS-031, VIS-032, VIS-033, VIS-047 | TD-22 |
| VIS-035 | TD-25 |
| VIS-037 | TD-26 |
| VIS-046 | TD-28 |
| VIS-036 | TD-32 |

| AUD source IDs | Consolidated work |
|---|---|
| AUD-005 | TD-01 |
| AUD-006 | TD-02 |
| AUD-009 | TD-03 |
| AUD-021, AUD-041 | TD-04 |
| AUD-023 | TD-05 |
| AUD-024, AUD-025 | TD-06 |
| AUD-007, AUD-008 | TD-07 |
| AUD-027 | TD-08 |
| AUD-010, AUD-037, AUD-035 | TD-09 |
| AUD-001, AUD-012 | TD-10 |
| AUD-011, AUD-017 | TD-11 |
| AUD-003 | TD-12 |
| AUD-015, AUD-019 | TD-13 |
| AUD-018 | TD-14 |
| AUD-002 | TD-15 |
| AUD-004 | TD-16 |
| AUD-016, AUD-045 | TD-17 |
| AUD-014 | TD-18 |
| AUD-022 | TD-20 |
| AUD-013 | TD-21 |
| AUD-033 | TD-22 |
| AUD-020 | TD-23 |
| AUD-036, AUD-040 | TD-24 |
| AUD-031, AUD-032, AUD-034, AUD-042 | TD-25 |
| AUD-029 | TD-26 |
| AUD-030, AUD-026, AUD-028 | TD-27 |
| AUD-038 | TD-28 |
| AUD-039 | TD-29 |
| AUD-043, AUD-044 | TD-30 |
| AUD-046 | TD-31 |
