# YORIK-A — Consolidated Engineering Audit & Remediation Plan

Date: 27 December 2026  
Status: **active, S01.A existing system journal verified (28 December 2026); S01.C.1 isolated Logger target PASS; C.2 design next, software-first, chassis-only physical development.**  
Repository: AnyDr/YouRick_A · main · reviewed source [2cc1be7](https://github.com/AnyDr/YouRick_A/commit/2cc1be72660cfd9a00e70db31f46f9d29a1b2493)  
This replaces the previous working backlog, not the approved architecture. [Immutable previous audit](https://github.com/AnyDr/YouRick_A/blob/2cc1be72660cfd9a00e70db31f46f9d29a1b2493/docs/Build_Development/EngineeringAudit.md) retains the detailed 93-source reconciliation, all historical measurements, original AT01–AT20, prior decisions and dispositions. No old audit copy in the current tree. Original external report: owner-supplied YORIK-A_Independent_Engineering_Audit_57401b7(1).md, SHA-256 3516fe9d3cf8aedca8c23a132e63a521707efb3dc21d2eddff5aeed9746b4503; original VIS audit and former remediation plan are linked in the pinned previous audit. The owner authorizes documentation reconciliation only; each new implementation block and physical test requires separate approval.

## 1. Assessment and scope

76 commits and 276 changed files compared with independent audit code baseline 57401b7 (Git compare); current tree inventory 862 entries, not truncated. Reviewed current canonical Data/Command registries, native Logic, Storage service/catalogue, processing scheduler, Web authorization/state/control/preview/archive/setup, deployment and Network endpoint sources, subsystem handovers, architectural clauses and owner-supplied target logs. This is a source/evidence reconciliation across the project, not a new independent line-by-line audit or a fresh hardware test. No current Pi shell access or independently verified installed inventory after the final hostname release; owner reports the endpoint works. No target test, network switch, capture, reboot or code change performed for this documentation review.

**Verdict:** the minimum operational logical Core and single-camera diagnostic path are now usable. The architecture has converged toward independent SDH/SCH/SSM/Logic/Monitor/Web/Vision/Storage, not a monolithic web controller. The real remaining risk is operational lifecycle/observability and the unfinished Mission/data lifecycle, not rebuilding those accepted paths. M1 end-to-end physical chassis control, M2 and M3 remain unqualified. Do not equate G2 or R04 acceptance with robot field readiness.

Current source: Data Registry 10 (50 IDs, 15 ON_CHANGE / 35 PERIODIC; registration is not binding) and Command Registry 7 (six command IDs: camera.capture, motion.stop, program.transition, system.power, vision.preset.select, network.profile). The existing authority boundaries and data freshness remain mandatory.

### Accepted scope — removed from implementation backlog

| Work | Evidence and limit |
|---|---|
| R02.G.1 / TD-01, TD-02 | Independent target queues/protective priority, bounded ledger, idempotency, expiry, generation/no replay, native dual runtime and target HTTPS PASS. PAUSE admission→dispatch isolated p99 ~2.1 ms; not physical stopping latency. Real uncertain exposure/Storage recovery remains TD-10/12. |
| R02.G.2 / TD-03, TD-04 | Current Core discrete Safety/Program/Network event/freshness policies, role projection and native integration. Actual five-session Safety coverage 15→0→15; ten matched SDH→WSS samples max 8.680 ms; maximum freshness gap 1001.687 ms. Program change 48.909/32.567 ms in D.3. No physical safety claim. New future IDs must be individually qualified, not re-audit accepted registry changes by default. |
| TD-05 / Network Admission | Root Network Transaction retains profile and timed rollback; Monitor read-only SDH projection, exact status revision, protected details GET, transition projection, no REST polling; actual unconfirmed standalone switch/rollback and later confirmed switch reported by owner after Take Control. Command Registry 7 SCH admission, PIDFD Polkit positive/negative 14 checks, Web denied; no bypass. Reminder required to obtain Control before confirmation. Office not provisioned. Existing 300 s independent rollback stays mandatory. |
| TD-06 Control slice | Non-owner periodic control.status removed; native notice + snapshot and Control WSS. Five HTTPS peers, takeover/handback push 11.110/7.287 ms, standby liveness max 1001.756 ms. Web/Logic/SCH restart and fresh generations PASS. State cadence and long-run availability remain separate. |
| R03.A/B C1–C7 / TD-10/11/18 | Registry 9, independent Storage and CAM01 services, single writer, native device ownership and preview, scoped capabilities; isolated acceptance C6.2/C7 PASS. Actual NVMe root /dev/nvme0n1p2, owner reported 865 GiB available, no repartition. No real multi-camera claim. |
| R03.C / TD-12/14 | Real Inspector HTTPS→SCH→Vision→Storage durable diagnostic capture. First request confirmed unstarted in dark conditions, second explicit request COMPLETED/STORAGE_COMMITTED, 2585.541 ms, DNG 23,888,608 B + JSON 2347 B independently hashed, TEST material and no Mission, preview restored. See [R03.C evidence](../ENGINEERING_HISTORY.md#r03c--real-diagnostic-cam01-acceptance-27-december-2026). |
| R04 and follow-ups A–D | Full native-size derivative and Viewer via bounded Storage read-only data plane; owner reports excellent photo quality, Firefox/Android functional reference. Real diagnostic TEST catalogue, date/camera tree, grouped selection separate images (not stitching), per-operation latency, individual modal, CAM count at login/tray. Owner accepted group selection/presentation; four absent devices not qualified, no claim of five real captures or Safari success. |
| R04.C bench power | Installed Registry 5 narrow SCH system.power; explicit IDLE/settled Storage, no Web grant, no ignore-inhibit, real Polkit scope PASS, owner confirmed actual UI reboot and reconnect. No full robot shutdown qualification. |
| R04.E configuration | Registry 10/Command 6 installed (R04E_RELEASE_READY, L09_FAST@1, revision 1); isolated config and capture wire PASS. Pi-owned shared revisioned persistent selection, L05_AUTO (Auto · Automatic WB), L09_FAST (Fast · 4500 K), L09B_QUALITY (Quality · 6500 K). Owner reports function works, no blanket optical or explicit multi-terminal/reboot persistence qualification. No local browser authority; do not rebuild Config Manager for this preset. |
| HUD refinements | Owner accepted final camera controls, principal Main HUD and login presentation. Mode dropdown/hold fill, logical state, local reticle preference, compact Inspection Setup, warnings, Lighting selection, device status, actual CAM counts, muted memory bar and consolidated Archive Inspections. TEST sample hierarchy, Completeness and Export visual controls restored; not actual mission/export functions. Shared visual tokens/components should be reused; no global restyle authorized. |
| Hostname | Owner reported YORIK_HOSTNAME_READY (installed app 0710732f… / dist 8208806b…) and practical endpoint works. Local mDNS + certificate for yorik-a.local, existing profile IPs retained as fallback. No claim of universal browser/office DNS, untested rollback after alias migration or arbitrary DHCP certificate compatibility. |

Evidence hierarchy: owner-reported actual target outputs and acceptance above are scope-limited; isolated tests with fake hardware prove contracts, not actual motion or new devices. Historical BENCH figures remain at [prior audit §1](https://github.com/AnyDr/YouRick_A/blob/2cc1be72660cfd9a00e70db31f46f9d29a1b2493/docs/Build_Development/EngineeringAudit.md#1-executive-decision-and-evidence): one camera, five viewers ~10 FPS, ~12.156 Mbit/s aggregate, 78 ms acquisition-to-receive, 10.67 s/frame legacy TIFF processing. No extrapolation treated as measured mission performance.

TD-01/02/03/04/05 are closed for the audited/current accepted scope; their completed work is not in the active register. TD-29 becomes the permanent conformance gate, not a recurring implementation ticket. 26 of the original 32 TD IDs retain specific residuals below; some are future integration qualifications, not defects. No completed slice requires repeat testing unless an affected dependency, measured regression or explicit qualification justifies it.

## 2. Source-of-truth and approved boundaries

[§18 Integration](../en/18_System_Integration.md) · [§19 Software Architecture](../en/19_Software_Architecture.md) · [§21 Robot Logic](../en/21_Robot_Logic.md) · [§03 Storage V05.A](../en/03_Storage.md) · [§16 Safety](../en/16_Safety_and_Diagnostics.md) · [D02.B Mission Lifecycle](01_Operator_HUD/MissionLifecycle.md). Approved architecture governs intent; code establishes actual implementation; actual test evidence qualifies behavior. Chapter 21 remains a review draft and relevant open decisions require approval before affected behavior.

Preserve sole SCH command authority, generation/lease/capability fences, deny-only SSM, producer ownership in SDH, one writable Storage authority, no fake LIVE, no duplicate control/registry/polling, no bypass of protective path. No speculative new middleware/services. MainHUD CAM05 only, CAM01 diagnostic popup; TEST and Mission separate. Selection of source presets is system configuration (not browser preference). No new prohibitions on unrelated valid actions merely because a future subsystem is unbound.

Owner constraint: only chassis physical development is currently available; existing Pi/CAM01 may be used for bounded targeted verification, not new hardware-dependent milestones. §18 explicitly permits software and independent bench tests of later subsystems in parallel. Physical milestone sequence stays unchanged (SubS01 → SubS07+YAS → SubS06 → M1 → SubS05 → SubS04 → SubS03 → M2 → SubS02 → M3). Software work does not advance physical milestone status. No blanket automatic application rollback: Git + owner-attended manual restore, with automatic rollback only for unconfirmed network transaction.

Owner decision (28 December 2026): defer active investigation of the reported multi-terminal outage and Windows `.local` lookup failure until they materially interfere with operation. Keep both residuals open; do not make reproduction or diagnosis an S01 exit condition. Bounded persistent system journald verified in S01.A; structured Logger remains planned. Preserve existing authority and no forced reboot merely to collect evidence.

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

For policy review use current registry 10 and actual consumers, not the old Registry 7 matrix. Historical [42-ID baseline](https://github.com/AnyDr/YouRick_A/blob/2cc1be72660cfd9a00e70db31f46f9d29a1b2493/docs/Build_Development/EngineeringAudit.md#31-data-id-audit-snapshot-all-42-preserved-from-independent-audit-and-verified-against-registry-7) is evidence, not a second registry. TD-29 remains mandatory for all stages.

## 4. Active residual register (only uncompleted work)

Priority is for remaining impact/dependency, not original severity. P0 blocks corresponding hazardous/production use; P1 next reliability or functional work; P2 measured qualification/cleanup; P3 hygiene. H = hardware-dependent; S = software/isolated work possible now; T = target verification available on current Pi when separately approved.

| TD | Priority / type | Remaining work and acceptance |
|---|---|---|
| <a id="td-07--ipc-fault-isolation-and-progress-watchdog-p1-g3"></a>TD-07 | P1 S/T | **Observed new multi-terminal outage** (twice, required reboot; terminal/SSH still worked in one incident). Cause unknown; no previous-boot persistent journal found. Existing SIGKILL/restart success does not prove live-hang recovery. S01.A persistent journal verified on 28 December; prior-boot Web log available. Keep journal evidence for possible future investigation. Active outage investigation owner-deferred until operationally material; if reopened, correlate timestamps/boot/generation/Web/WSS/NM/kernel and distinguish connection loss from app hang. Owner confirmed S01.B defer additional progress-watchdog implementation and risk-based qualification to the corresponding physical gate/S05; not a PASS of hang recovery. SIGSTOP/bounded restart fault injection only with approved scope and justified design/measurements. No replay or stale grant; don't solve by blind reboot timer. |
| <a id="td-23--durable-event-log-p1-before-real-mission-r06"></a>TD-23 | P1 S/T before Mission | §19.J separate structured Logger (critical & operational correlation, event IDs, boot/clock, source/authority/outcome, bounded queue/storage, loss accounting and restart reconstruction). System journald is distinct. Nonblocking protection, no logging every setpoint/SDH snapshot, no duplicate catalogue. Reconstruct after process restart and bounded retention; no fabricated events. S01.C.1 isolated bounded store and YCL contract target PASS (source `a1e9415`, Pi 11/11 store tests and isolated IPC marker in both runtimes; see Logger handover). Producer outboxes/loss accounting, authenticated source bindings, retention and restart projection remain open. Read-only Inspector/Developer Events hookup only after authoritative format and separate approval; Observer denied. |
| <a id="td-09--controlled-deployment-and-manual-restoration-p1-g0g4-r07-remaining"></a>TD-09 | P1 S/T | Reproducible **current** clean install/repair from pinned Git, inventory all eight service dependencies, permissions/drop-ins, matching generated contracts, data/config/cert preservation and maintenance fences. Multiple observed baseline/CMake/Pillow/umask/Polkit preflight failures were corrected in scoped releases, not proof of clean install. Current install_runtime.sh is historical/incremental. Build dependencies declared, exact positive/negative privilege checks, one repeatable install/upgrade verification on spare/controlled system; no general automatic rollback or overwrite live storage. Bench reboot passed; complete fresh boot/recovery audit and manual restore/hostname rollback still unqualified. |
| <a id="td-24--session-availability-and-reconnect-p2-g3-test-fix-if-confirmed"></a>TD-24 | P1 S/T | Active investigation of the reported outage and Windows hostname failure owner-deferred until operationally material. If reopened, correlate actual Web outage with same-cookie half-open State rejection (1013 in state.py) and PIN lockout risk (hypotheses, not identified cause). Blackhole/disconnect/reconnect with legitimate authenticated session, no PIN brute-force weakening or duplicate lease; multiple terminal/browser availability and actual fresh initial snapshot. Test mDNS development↔standalone after hostname change, fallback IP, exact origins; Office only when provisioned/certificate/address qualified. Do not promise .local through multicast-blocking networks. Owner Windows evidence 27 Dec: hostname lookup fails at OS level (ping and Test-NetConnection), numeric TCP 8000 succeeds on same Wi-Fi subnet; phone/iPad alias works. Specific mDNS cause unconfirmed; document client diagnostics, no Pi networking or TLS change inferred. |
| <a id="td-15--mission--capture-point-coordinator-p0-r06-minimal-identity-r03r04"></a>TD-15 | P0 S/T | Actual Robot Logic durable Mission/Capture Point/Attempt lifecycle; currently fixture-only Mission in logic.cpp and draft HUD on Web. §21 + D02.B identity, required/optional members, partial INCOMPLETE, repeat new attempt, explicit continue/confirm, capture association, FINISH after confirmed safe stop and durable closure, interrupted recovery never resumes motion. Resolve relevant §21 review parameters before code; isolated lifecycle first, no fake production Mission or AUTO. |
| <a id="td-16--protective-and-emergency-path-p0-before-m1any-drive"></a>TD-16 | P0 S/H | Independent protective and emergency path, restart-safe inhibit and fresh explicit reset; actual chassis driver effects/feedback, communication loss and E-STOP on protected bench. Read-only passive CAN first, confirm OEM loss-of-command behavior and physical limits before enabling motion; no stop inference from ACK. Full M1 gate. |
| <a id="td-10--independent-storage-owner-recovery-and-read-path-p0-r03a"></a>TD-10 | P0 S/T | Residual real failure-domain qualification only: actual Storage restart/lost ACK, unresolved reconciliation, disk-full/I/O/corruption on disposable test volume, no duplicate exposure, preview independent, bounded recovery. Preserve durable fsync/hash/SQLite behavior, exact receipt and sole writer. Storage mount/layout decision (§03/19.J vs observed root NVMe) document explicitly before production data; no reformat without backup/approval. |
| <a id="td-12--real-camera-executor-and-permissions-p0-r03cr04b"></a>TD-12 | P0 S/T | Real diagnostic execution accepted; complete actual role/lease/expiry/revoke/unknown outcome proof for new commands, lost reply/restart without duplicate capture; exact status-only reconciliation. No Web hardware authority. Combine with TD-10, avoid repeat routine exposure. |
| <a id="td-14--durable-diagnostic-photo--final-archive-p1-r04bc-r06-remainder"></a>TD-14 | P1 S/T | Production Mission archive/manifest and verified final material after FINISH, TABLET identification originals, actual Completeness and export state, explicit unsynced/server-verified, cleanup only after independent verification + authorized action; preserve existing TEST/date/CAM archive. Restore/read actual Mission after restart; never remove only original or confuse diagnostic viewer with final archival derivative. |
| <a id="td-21--processing-scheduler-lifecycle-and-throughput-p1-r03-statusscratch-r06-processing"></a>TD-21 | P1 S/T | Current processing_scheduler.py still has MAX_PENDING=1024, lifetime MAX_RECORDS=4096, private catalogue _db. Qualify bounded active backlog (not terminal history exhaustion), per-job isolation, read-only status, marked scratch/orphan recovery, explicit durable provenance and cancellation. §03 post-FINISH pipeline, no new always-on worker solely for speculative load. Measure representative workload/duration before format/retention choice (680 vs 2720 frames only after owner approves). AT16/17. |
| <a id="td-22--storage-and-processing-io--integrity-p2-r03-critical-api-r06-measured-optimization"></a>TD-22 | P2 S/T | Actual processing/reader API integrity and measured I/O optimization: separate supported writer/read/job API, cache qualified toolchain identity, verify equal-size corruption, query plans before index change, no removal of independent fsync/hash. Preserve source, recipe change and provenance; measure 50-frame reference and final workload. |
| <a id="td-11--cam01-native-ownership-and-bounded-lifecycle-p1-r03b"></a>TD-11 | P1 S/T | Native provider accepted; remaining repeated AF failure, native hang, SIGTERM and late reply/bounded cleanup on actual CAM01 as necessary. Real capture time/status ages vs IPC liveness. No unsafe device re-entry, no duplicate shot, preview resumes only after proven settlement. |
| <a id="td-13--operational-vision-preview-and-actual-ipad-p1-r04a"></a>TD-13 | P1 T (owner deferred) | Android preview works, iPad Safari SIGNAL LOST; initial R04 photo/viewer issue also reported on iPad. Later general function accepted, no explicit Safari fix. Investigate actual headers, multipart body, decode/render/age versus working reference before changing transport. Proposed 30 min tablet, suspend/reconnect/slow reader/five peer/revoke; distinguish real capture pause. Avoid bringing back CAM01 on MainHUD. |
| <a id="td-06--state-and-control-delivery-p1-g2"></a>TD-06 | P2 T | Control on-change accepted. Remaining State cadence/freshness measurement one/five peers; ERR-013 first run stopped because test wrongly coupled optional UTC measurement timestamp to monotonic age; test correction not target-qualified. No new runtime failure inferred. Combine with TD-27 only when approved, preserve previously accepted role/session/lifecycle evidence. |
| <a id="td-27--measurement-age-and-avoidable-schedulingrender-work-p2-g2-semantic-correctness-measure-before-tuning"></a>TD-27 | P2 S/T | Check actual measurement vs IPC age, independent UTC validity, native idle wakeups and React unnecessary re-render; compare equal idle/workload CPU/RSS/thread/wake/latency. Only optimize measured avoidable work, retain deadlines. No fabricated measurement stamps. |
| <a id="td-08--sdh-client--zeromq-context-p2-g3"></a>TD-08 | P2 S/T | SDH full snapshot validation/resync and ZeroMQ context cost hypothesis; measure resyncs/threads/p99; reuse correct validated snapshots/context only when supported, keep fencing and mismatch rejection. |
| <a id="td-17--hud-live-validity-and-fixtures-p1-before-corresponding-live-source-r04-for-vision"></a>TD-17 | P1 S/H | Remaining LIVE projection per future actual source, stale/unassigned states, explicit test UI/local draft vs actual Mission. Existing CAM status/count accepted; new hardware data must bind via registry not TestReadout fixture. Maintain common UI styling and checked role/uncertainty. |
| <a id="td-18--multi-camera-binding-and-remote-timeownership-p1-r05-r03b-binding-slice"></a>TD-18 | P1 S/H | CAM01 actual and stable CAM01–05 UI/IDs present. Two native CSI, Pi Zero remote ownership/boot/generation, receiver-local deadlines/time uncertainty, bounded persistent original spool until ACK, CAM05 independent UVC/PTZ planned. Software contracts/fixtures where specs settled; actual multiple camera partial outcomes and resource qualification wait hardware. |
| <a id="td-19--exposure-quality-and-timestamps-p1-r04-minimum-r05-qualification"></a>TD-19 | P1 S/H | Three operative preset definitions/configuration present. Real per-preset capture speed, AF/focus, exposure/WB, representative blade detail/lighting, retake criteria, exposure-time metadata/time uncertainty, cross-terminal and reboot preset readback. No claim L09B physically better in all conditions. |
| <a id="td-20--motionclearance-sampling-and-hud-refresh-p2-before-m1navigation-binding"></a>TD-20 | P2 S/H | Acquire/control/SDH/HUD rates specified separately before chassis/nav binding; prior Registry 10 Hz velocity/5 Hz clearance vs §19.F candidates not safety targets. Measure actual command-loss response, source rates/freshness with chassis and later navigation; no guessed safety values. |
| <a id="td-25--command-contract-transport-and-obsolete-paths-p2-r04b--r07-cleanup"></a>TD-25 | P2 S | Command/registry canonical route: current diagnostic capture WSS and notices implemented; check remaining MAN/AUTO REST aliases/catalogue, pinned revisions and dead paths. Remove only after accepted successor and dependency/role/revision tests; no duplicated registry or blanket renaming. |
| <a id="td-26--demand-aware-preview-and-scheduling-p2-r04r05-measured-optimization"></a>TD-26 | P2 T/H | Demand-aware preview encode/cascaded waits hypothesis; quantify zero/one/five viewers, first-frame/acquisition-to-render p50/p95, CPU, backlog/drop. Preserve independent course stream; optimize only measured costs after Safari/reference baseline, no unnecessary polling or queues. |
| <a id="td-28--documentation-and-architecture-control-p2-g0--subsequent-scoped-corrections"></a>TD-28 | P2 S | Current handovers and historical plan consolidation completed on 27 Dec; historical evidence pinned to pre-cleanup Git HEAD. Keep current checkpoints and stable audit mapping; affected EN/RU contracts semantic alignment (including §03/19/21 DNG vs historical JPEG examples and links); do not silently change approved design. Scope documentation and source review to affected clause, not broad rewrite. |
| <a id="td-30--repository-hygiene-and-duplicated-assets-p3-r07-scoped-housekeeping"></a>TD-30 | P3 S | Targeted ignore/local pycache, obsolete tracked settings/duplicates/legacy routes/assets only after SHA/reference/visual and build checks; owner approval to remove. Do not remove design evidence, probes, credentials, data or useful migration dependencies. |
| <a id="td-31--srm-and-configuration-manager-p3-before-five-cameras--before-settings-apply-separately"></a>TD-31 | P1 before related expansion S/H | Vision preset transactional config slice implemented. General Configuration Manager only for approved settings, SRM/resource budget/limits before multi-camera/peripheral expansion; actual target CPU/RAM/NVMe/ISP/CSI/USB/network/temp, no speculative framework. Confirm persistence/role/default behavior. |
| <a id="td-32--authorization-consistency-across-media-p2-r04-rolestream-g2-permission-slice"></a>TD-32 | P1 S/T | Current Core and read-only TEST media role boundary in permissions.py; Observer explicitly denied historical/diagnostic archive until authoritative current Mission. Qualify session revoke, slow stream, wrong namespace, current-Mission preview and role matrix, no Observer mutation or historical download. Reuse central policy. |

## 5. Execution sequence and stop/review checkpoints

Proceed in dependency slices. The plan is not authorization to implement. One approved block, focused local checks, one consolidated targeted Pi command where needed; no rerunning all tests for harmless CSS or accepted unaffected gates. Owner physically verifies hardware; don't make an equipment purchase or workload assumptions. Keep confirmed workmanship, postpone speculative optimization and unsupported hardware.

| Block | Scope, outputs and exit gate |
|---|---|
| S01 — Reliability & evidence | S01.A §19.J.4 existing bounded persistent journald on NVMe verified: configured 256 MiB/7 days, 16 MiB observed, previous-boot Web output available; no new service or change. [Target evidence](00_Development_Environment/Developing.md#s01a--system-diagnostics-baseline--28-december-2026). Full seven-day/load retention and clean provisioning remain unqualified. Retain evidence for any future outage; active investigation of the two reported incidents is deferred and not a blocking gate. S01.B supervision review completed; owner deferred additional watchdogs/qualification until corresponding physical gates/S05, residuals remain. Audit current install inventory, revise only proven failure. S01.C.1 isolated bounded Logger store and YCL contract PASS on Pi in both tested runtimes. S01.C.2 source bindings with nonblocking loss accounting; S01.C.3 attach authorized Inspector/Developer Events read-only; S01.C.4 qualification. Observer denied. TD-07/23/24/09. Acceptance: bounded journal with verified retention/access and structured event/restart trace; independent risk-based recovery checks, valid sessions recover or visible bounded fault, no authority weakening. Previously reported incidents may remain explicitly unresolved. Then progress; not an unlimited investigation. |
| S02 — Mission foundation | §21/D02.B review and approve missing parameters; authoritative Mission draft-to-ID/point/attempt/capture membership, stable versioned schema and Storage references, restart recovery, explicit END/INCOMPLETE; connect Inspection Setup/Program state to real lifecycle only after contract; TABLET photo intake/identities and completeness. TD-15/14/17/32. Tests: explicit TEST namespace, absent cameras, repeated attempts, no fake actual movement; no auto-resume, no unauthorized writes. Production START/FINISH physical conditions remain blocked until corresponding safety gate; no UI-only Mission success. |
| S03 — Storage, processing and archive | Connect current single-writer catalogue to Mission, actual Completeness, Manifest, durable material status; fix scheduler lifetime cap/error isolation/scratch/status; use existing pipeline and measured post-FINISH processing, select final format and retention with owner under §03. Connect existing archive/export UI to authorized verified local export; sync only after receiver contract/actual verification, cleanup disabled until then. TD-10/12/14/21/22/32. Acceptance: bounded disposable-volume fault test, real DNG diagnostic preserved, hashes/manifest, repeat/partial export, no delete without verified durable external copy. |
| H01 — Chassis / M1 (physical track; may run alongside S01–S03) | Start [Propulsion handover](03_Propulsion/Developing.md): HAT already installed; verify exact revision, isolation, termination, electrical/safe bench boundary and passive SocketCAN reception; establish documented DJI feedback/command-loss behavior. Approve narrow Motion driver/HAL, SCH target and SSM restrictions, actual Data IDs/units/freshness, E-STOP/inhibit/no replay before any energized movement. Test protected stand by owner, then manual HUD command→actual movement/feedback→safe loss response. Add YAS system indications when appropriate. TD-16/20/17. M1 only after SubS01/07/06 actual end-to-end verification; logical/simulated successes cannot close it. |
| S04 — Remaining software contracts / resources | §19.E/I/K and subsystem handovers: stable capability/config/diagnostics and resource contracts, existing Vision remote node interfaces, Peripheral ESP32 (light/PTZ), Navigation and Power interfaces; implement deterministic existing contracts with explicitly isolated fixtures where hardware unavailable, stop on undocumented protocol/unknown electrical behavior (no guessed driver). Reuse SCH/SDH/SSM, Configuration Manager and YCL; attach actual HUD data as each validated, no general fake subsystem. TD-17/18/19/20/31/32. Software interfaces can be ready without live device qualification. |
| S05 — Shared qualification and release hygiene | Consolidated risk-based run of remaining current Pi availability, State cadence, actual preset persistence and scoped Storage recovery, Safari only when owner investigates; one/five peer measurements with existing test harness, no physical motion by default. TD-06/08/11/13/19/25/26/27/28/30 and remaining TD-09. Correct measured bottlenecks only. Clean release/restore on controlled spare, exact scope/negative tests; no test-only permanent service. |
| H02 — Later device integration | Hardware available: SubS05 two CSI + remote nodes + CAM05, representative optical/time and resource measurements; SubS04 light/PTZ and ESP32, SubS03 navigation, M2, SubS02/YBMS and actual loads, M3. Maintain actual device qualification and protections; Mission AUTO and full robotic shutdown only once dependencies and relevant §16/21 acceptance verified. No dates promised. |

**Next exact action:** S01.A accepted within verified scope, existing config preserved. S01.B source/supervision review completed and owner confirmed deferred watchdog changes/qualification; no hang-recovery PASS. S01.C.1 isolated foundation target PASS under approved §19.J; see [Logger handover](../../logger/Developing.md) for source and qualification. Owner confirmed no Observer Events access; existing read-only camera/basic diagnostics scope unchanged. Next S01.C.2 design/conformance review and approval before implementation; nonblocking bounded producer outboxes, authenticated source bindings and explicit loss accounting. No live service or registry/UI changes. Chassis H01 can begin passive, separately approved. No current need to redo camera UI, R02.G, Network Admission or refactor architecture. Reopen accepted slices only by evidence.

### Acceptance matrix retained (scope-specific, not automatic repeats)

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

## 6. Open decisions

- §21 review parameters; actual required-camera sets, mission identity and recovery behavior, planned points and allowed post-FINISH duration. No auto progress without valid sources.
- Final storage partition/layout, exact retention, export destination/receiver protocol and verification before actual cleanup. Preserve NVMe data and OS; no destructive test on live archive.
- Scope of future physical power, protective path, localization, light and camera profiles; use authoritative hardware datasheets/current approved design, not speculative implementation.
- Existing old D.4 final rollback/cleanup evidence missing; retain as TD-09 only if relevant to live inventory. Prior legacy cleanup candidates and measured-optimization hypotheses remain traceable at [previous audit](https://github.com/AnyDr/YouRick_A/blob/2cc1be72660cfd9a00e70db31f46f9d29a1b2493/docs/Build_Development/EngineeringAudit.md#information-hygiene-and-optimization-candidates--retained-not-automatic-deletion-authority). No owner authorization to remove code/assets here.

## 7. Traceability index

All 47 VIS and 46 AUD source IDs retained exactly once in the mapping below. Closed TDs point to accepted scope in §1; residuals in §4; TD-29 in §3. Historical evidence remains in the pinned previous audit, not a second active plan.

| VIS source IDs | Consolidated work |
|---|---|
| VIS-020 | <a id="td-02--bounded-command-ledger-and-outcome-identity-p0-g1"></a>TD-02 |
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
| AUD-005 | <a id="td-01--sch-dispatchtarget-isolation-p0-g1"></a>TD-01 |
| AUD-006 | TD-02 |
| AUD-009 | <a id="td-03--safety-state-update-policy-p0-g2"></a>TD-03 |
| AUD-021, AUD-041 | <a id="td-04--data-registry-semantics--permissions-p1-g2"></a>TD-04 |
| AUD-023 | <a id="td-05--network-profile-authority--duplicate-polling-p1-g2"></a>TD-05 |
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
| AUD-039 | <a id="td-29--requirement-based-acceptance-and-drift-prevention-p1-g0-rules-every-release"></a>TD-29 |
| AUD-043, AUD-044 | TD-30 |
| AUD-046 | TD-31 |

