# System Safety Monitor — Developing

## Current operational checkpoint — 27 December 2026

28 December 2026 — C.2.1–2.2 optional Logger Sink in SSM restriction-cause and SCH receipt change adapter (no heartbeat, no physical clearance). Default launcher passes null; owner adapter fixture, native service build and isolated Logger IPC PASS at `cfc921f`; no operational binding or physical qualification. See [Logger handover](../../logger/Developing.md).

Actual TD-03 coverage-loss/recovery over five WSS peers PASS; Registry 9 diagnostic camera/Storage source accepted in actual R03.C, scoped settled Storage used for accepted bench Power. Do not equate restriction status with full robot safety; actual chassis protections and target progress watchdog/measurement age remain open. [Canonical plan](../../docs/Build_Development/EngineeringAudit.md).

Earlier checkpoints below are historical evidence; follow the current canonical plan for new work.

**Historical checkpoint — 26 December 2026:** Installed six-service logical Core at `ef4f113` (Data Registry 7, Command Registry 4), operational acceptance [PASS](https://github.com/AnyDr/YouRick_A/blob/0a4ded999bfb43556d39f00191ff37e8218f31ed/core/sch/Developing.md#r02g1--installed-target-acceptance-pass-26-december-2026). R02.G.2.A native event assessment staged below; no installation yet. [Active corrective plan](../../docs/Build_Development/EngineeringAudit.md). No physical execution qualification.

## R02.E.1 — observation foundation (staged)

Original authority: [Safety and Diagnostics](../../docs/en/16_Safety_and_Diagnostics.md), [Software Architecture](../../docs/en/19_Software_Architecture.md). Independent C++17 assessment; no Web dependency, no second state registry, no hardware command path. Uses the existing System Monitor group definitions and canonical SDH freshness limits. Only correlated LIVE snapshots on the private YCL reader are eligible. Missing, invalid, stale, future, foreign-producer and fixture evidence cannot establish current coverage. Receipt freshness is not a physical measurement age; absent measurement age is counted separately. `CURRENT` describes coverage of the existing OS observation groups only, never robot readiness. All physical execution remains denied.

One-shot isolated `yorik_ssm_probe` has no writing capability, no persistent session, and no restart replay. It is not the final SSM service. No normative safety limits, protective command executor, SDH SSM publisher, SCH restriction contract or operational deployment are added here. These remain subject to the original architecture, qualified evidence and separate acceptance. No certified emergency-stop function is claimed.

Local strict C++17 compile and assessment tests PASS. Native YCL/Protobuf build and isolated real SDH/Monitor/SSM acceptance (cold start, live evidence, expiry, link loss, new generation) pending on Pi. No hardware commands or system configuration changes.

### R02.E.1 — target acceptance (26 December 2026)

Pi `80c46fe`: native C++17/YCL/Protobuf builds PASS, CTest SSM and SDH Core 2/2 PASS after explicitly building `sdh_core_tests` (see ERR-007 in Engineering History). Native isolated observation acceptance 5/5 PASS: cold start/no authority, LIVE/no physical authority, expiry after producer silence, SDH loss fail-closed, and new-generation empty state. Monitor and both SDH instances cleanly stopped. No operational SSM service, physical authority, or safety hardware qualification. R02.E.1 target gate passed; R02.E remains open for approved restrictions, trusted SCH interface, SDH publication and service lifecycle qualification.


## R02.E.2 — independent deny-only SSM integration (staged)

Native `yorik_ssm` is a distinct nonroot process: read-only SDH snapshot, dedicated SDH `safety` publisher (one `system.safety.status` object), distinct SCH restriction capability. Registry revision 5, 41 IDs. The 1 s publication / 3 s freshness is diagnostic only, not a physical watchdog. SCH accepts strictly fresh increasing restrictions fenced by generation, instance and Linux group; no allow/clear message exists. Physical execution remains false independently of the restriction ACK and OS coverage; the existing TEST-only fixtures remain explicitly isolated. SDH loss, SCH loss or expiry never establishes authority. A lost SDH publication ACK terminates the producer; no old-epoch retry. The current isolated launcher uses a fixed supervisor-configured SCH SSM instance and therefore requires a fresh coordinated grant/launch for restart. No operational SSM systemd unit or coordinated registry rollout yet.

Local strict C++17 SDH (8 groups), SCH (8 groups), Ownership (9 groups), SSM assessment, focused Python (109 run, 2 skipped), and full Node.js regression (195/195) passed; native Protobuf/YCL build and real-identity `accept_ssm_integration.py` on Pi pending. Physical thresholds, protective executor, operational grant recovery, target HUD verification and hardware readiness remain open. No Vision audit finding closed.


### R02.E.2 — target isolated acceptance (26 December 2026)

Pi `7374a68`: native SSM/SDH, SCH and Monitor builds PASS, CTest 2/2 in each build. Real-identity SSM/SDH/SCH integration PASS (cold start/capability fences, LIVE publication/restriction ACK, silence expiry/no authority). SSM, Monitor, SCH and SDH clean stop. SDH accepted 13 publications, zero rejected, uncorrelatable, skipped or unavailable replies; no rebind failures. SCH IPC regression 6/6 PASS; Web backend 318/318, frontend 195/195, production build PASS. Existing four operational services active. No hardware commands, persistent configuration changes or physical execution. R02.E.2 isolated target gate passed; operational lifecycle, coordinated Registry 5 rollout, restart/recovery and actual HUD remain open. No qualified physical protection or Vision finding closure.

### R02.E.3.A — lifecycle protocol (staged)

SSM now starts with an explicit SCH generation and supervisor-issued instance, never adopts a replacement generation, and exits nonzero after publishing an unconfirmed restriction ACK (if SDH is reachable). No mutating request retry. Extended isolated acceptance to check grant rotation, stale retirement, immediate restriction invalidation, old generation rejection and process failure on SCH loss. Python syntax checked; native IPC and systemd recovery pending. No operational installation in this slice.

### R02.E.3.A — isolated target acceptance (26 December 2026)

Pi `b8fa159`: native SSM/SDH/SCH/Monitor builds PASS, CTest 2/2 in each of the three build trees. Both Python environments returned `SSM_SDH_SCH_INTEGRATION_PASS`: cold start and capability fences, LIVE publication and restriction ACK, silence expiry without authority, grant rotation and SCH loss. `SSM_SCH_RESTRICTION_UNCONFIRMED` after deliberate SCH stop is the expected fail-closed exit. SDH clean stop with 14 and 18 accepted publications respectively; zero rejected, uncorrelatable, skipped, unavailable replies or rebind failures. Four existing services active. Operational installation and automatic service recovery remain unverified; no physical execution qualified.

### R02.E.3.B — operational lifecycle and registry migration (staged)

Dedicated `yorik-ssm.service`, UID and two separate writer capabilities (SDH `yorik-sdh-safety`, SCH `yorik-sch-safety`), with SDH read only via unit supplementary group. Finite root hooks acquire both fenced grants only after confirming prior SSM UID has no process. Independent retirement; status-only reconciliation; no old instance or epoch reuse, no automatic authority. Native worker gets exact generations, readiness checks current LIVE restriction ACK and `physical_execution_allowed=false`. Ordered dependency stop/restart and bounded systemd restart on failure. Installed acceptance includes DAC, deliberate SSM/SDH loss, SCH failure via operational Web acceptance, cold boot and authenticated Rev.5 projection. Local deployment/registry tests 51/51 and four Core systemd unit static verification PASS. Full unit graph local verification blocked by absent `/usr/sbin/nft` in executor; target systemd checks still required. No operational target installation, recovery or physical qualification inferred.

### R02.E.3.B — target acceptance, 26 December 2026

Pi `44204f9`: coordinated Registry 5 migration READY; installed identity/DAC, SSM stop/start and SIGKILL, SDH SIGKILL and ordered restart PASS. Operational HTTP/WSS SSM projection and SCH recovery with fresh SSM grants PASS on repeat HTTPS acceptance; all five services active. Owner confirms boot/HUD behavior as requested (raw boot-check output and new boot ID not supplied). SSM remains UNKNOWN/HARDWARE_UNQUALIFIED, restriction ACK true, physical execution false. Operational logical foundation accepted; physical safety, independent traction response and Vision remain unqualified.


### R02.G.2.A — immediate relevant-observation assessment (staged, 26 December 2026)

Owner approved the G2 discrete Data ID and Observer policies; this is the P0 TD-03 native prerequisite, not the Registry 8 rollout. Under §19.F (SDH subscribe/snapshot, freshness) and §19.G (independent protective authority), SSM retains ownership of its existing deny-only assessment and SDH safety publication. The existing read-group capability now also consumes full snapshot announcements on `read/state.sock` through the C++ YCL SUB transport. Subscribe before the first correlated snapshot RPC. Derive relevant observation membership from the same System Monitor groups as assessment, compare record identity/epoch/sequence/validity/evidence excluding derived ages, ignore older versions/unrelated groups/own publication; relevant changes trigger a fresh correlated generation-fenced RPC. PUB is a best-effort wake only, never permission or a sole protective message. Unchanged assessment does not generate an extra SCH/SDH publication; independent 1 s evaluation/restriction/receipt heartbeat and respective 3 s freshness fences remain. Changed assessment/cause is sent to SCH and SDH immediately, including loss and recovery; failed restrictions/publication or invalid announcement terminate without replay or generation adoption. No hardware commands, authority, ownership or safety threshold changes.

Registry 7, installed services and Web/WSS are unchanged in this source-only stage. All 42 ID policies remain unchanged until the coordinated Registry 8 source/installation qualification. Local strict C++17 SSM assessment and SDH 8/8, generator 6/6 and Python syntax PASS; native YCL/Protobuf unavailable locally. Target: native builds, isolated private C++ SUB interoperability and existing real-UID SSM integration in both Python runtimes; new test retires Monitor grant after a fresh SSM heartbeat, measures grant retirement to changed SSM status within 600 ms (test discriminator against the previous 1 s cycle, not an accepted operational or physical safety latency threshold), no self-trigger, unchanged heartbeat, fresh source restart, capability/loss/generation fences. Previous one-shot observation and YCL regressions also required. No operational installation in this step. TD-03 remains OPEN until target evidence and coordinated ON_CHANGE HUD delivery/freshness with actual five-session measurement. Next: verify this native prerequisite, then approved Registry 8 policies, role projection and downstream delivery per consolidated audit.


### R02.G.2.A — isolated target acceptance PASS (26 December 2026)

Owner Pi output at `11d775c`: SSM/Monitor/SCH build trees CTest 2/2 each; generator 6/6; SSM isolated observation and SSM_SDH_SCH_INTEGRATION_PASS in both runtimes. Relevant Monitor grant retirement to changed SSM state 22.814 ms (system Python), 23.146 ms (Web Python); independent heartbeat, grant rotation, silence expiry, cold start and capability fences PASS. Deliberate SCH loss produced `SSM_SCH_RESTRICTION_UNCONFIRMED` as expected, not a spontaneous failure. Six existing units active. No hardware commands, physical execution, installed changes or cold-boot evidence; this closes the isolated native prerequisite only. TD-03 remains open until Registry 8 delivery and coordinated operational acceptance.

### R02.G.2.C.2 — Registry 8 compatibility (staged)

Safety status delivery is ON_CHANGE, null interval, unchanged 3 s freshness; SSM independent 1 s assessment/restriction/receipt heartbeat remains. New Monitor profile producer is explicitly excluded from the existing 15-ID OS observation coverage; no positive physical authority, safety thresholds or SCH command policy change. Pure native SSM coverage test includes profile loss isolation and passes locally. Real SDH/SSM/SCH and generation/freshness checks must pass on Pi in both Python runtimes before coordinated installation.

Registry 8 isolated target integration PASS at `98427e1` in both Python runtimes; relevant grant retirement to status 22.959 / 23.267 ms, profile excluded from unchanged 15-ID OS observation coverage. R02.G.2.C.2 completed at `d05d920`; Registry 7 remains installed, TD-03 operational evidence pending. See [consolidated audit](../../docs/Build_Development/EngineeringAudit.md).

R02.G.2.C.3 operational Registry 8 SSM HTTP/WSS restriction projection and SCH generation recovery PASS at `f73d968`; physical execution disabled. TD-03 Safety WSS change timing under concurrent traffic remains OPEN. [Consolidated audit](../../docs/Build_Development/EngineeringAudit.md#td-05--network-profile-authority--duplicate-polling-p1-g2).

### R03.C.2 — scoped diagnostic evidence source (staged, 27 December 2026)

Existing SSM keeps its 15-ID OS observation coverage and global deny-only status unchanged. Add only CAM01 and Storage status to relevant snapshot wake membership; the trusted generation-fenced SDH snapshot must contain current LIVE observations from vision.camera.cam01 and storage.service.status, actual measurement and receipt ages, owned READY camera without error and READY writable writer without error. Capture readiness is not preview status or physical standstill; Storage admit still checks actual reservation, capacity and volume. Evidence deadline is the earlier of the two source freshness deadlines, conservatively rounded down for millisecond age granularity, transported on the existing restriction heartbeat. Zero/missing/invalid/stale evidence cannot permit diagnostic exposure; SCH also retains its independent restriction freshness fence. Existing SSM heartbeat and event-driven wake remain; no new service, Data ID, global authority or polling. Local strict C++17 SSM assessment PASS (wrong producer, absent measurement, invalid state, stale age, duplicate and unchanged global restriction tests); actual native SDH/SSM/SCH and camera/Storage lifecycle integration not yet run. This source requires coordinated matching SCH/Logic/Protobuf release, not standalone installation.

### R04 follow-up C — Storage settled evidence (27 December 2026)

Owner-approved bench Power uses the existing SSM restriction heartbeat; no new producer, Data ID, global safety coverage or physical permission. READY writer, explicit integer unresolved_count=0 and absent error from current LIVE Storage status; both observation ages required. Conservative lower bound and expiry independently preserve source freshness; SCH requires an observation after power admission. Local C++ assessment PASS; native generated transport and installed observation pending. Full robot shutdown remains unqualified.


28 December 2026 — C.2.3 source candidate: approved optional LIVE client and specific Linux capability group, enabled only by coordinated installed launcher/drop-in configuration. Source offer remains nonblocking; no Logger readiness dependency or source authority change. Prior C.2.1–2.2 acceptance above is historical. New service build and capability IPC qualification pending on Pi; no installed binary, service configuration or operational event qualification changed. [Logger current gate](../../logger/Developing.md).
