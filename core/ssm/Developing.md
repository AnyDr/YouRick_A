# System Safety Monitor — Developing

**Current checkpoint — 26 December 2026:** SSM is part of the installed six-service logical Core at `57401b7` (Data Registry 7, Command Registry 3), with operational HTTPS/restart acceptance passed. [Target evidence](../robot_logic/Developing.md#r02f3c--target-acceptance-and-pause-26-december-2026). No physical execution qualification; previous staged/isolated descriptions below are historical. Development paused for independent audit disposition. [Current handover](../../docs/Build_Development/05_Vision/RemediationPlan.md#current-handover--development-paused-26-december-2026).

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
