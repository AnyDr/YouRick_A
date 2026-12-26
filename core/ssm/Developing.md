# System Safety Monitor — Developing

## R02.E.1 — observation foundation (staged)

Original authority: [Safety and Diagnostics](../../docs/en/16_Safety_and_Diagnostics.md), [Software Architecture](../../docs/en/19_Software_Architecture.md). Independent C++17 assessment; no Web dependency, no second state registry, no hardware command path. Uses the existing System Monitor group definitions and canonical SDH freshness limits. Only correlated LIVE snapshots on the private YCL reader are eligible. Missing, invalid, stale, future, foreign-producer and fixture evidence cannot establish current coverage. Receipt freshness is not a physical measurement age; absent measurement age is counted separately. `CURRENT` describes coverage of the existing OS observation groups only, never robot readiness. All physical execution remains denied.

One-shot isolated `yorik_ssm_probe` has no writing capability, no persistent session, and no restart replay. It is not the final SSM service. No normative safety limits, protective command executor, SDH SSM publisher, SCH restriction contract or operational deployment are added here. These remain subject to the original architecture, qualified evidence and separate acceptance. No certified emergency-stop function is claimed.

Local strict C++17 compile and assessment tests PASS. Native YCL/Protobuf build and isolated real SDH/Monitor/SSM acceptance (cold start, live evidence, expiry, link loss, new generation) pending on Pi. No hardware commands or system configuration changes.

### R02.E.1 — target acceptance (26 December 2026)

Pi `80c46fe`: native C++17/YCL/Protobuf builds PASS, CTest SSM and SDH Core 2/2 PASS after explicitly building `sdh_core_tests` (see ERR-007 in Engineering History). Native isolated observation acceptance 5/5 PASS: cold start/no authority, LIVE/no physical authority, expiry after producer silence, SDH loss fail-closed, and new-generation empty state. Monitor and both SDH instances cleanly stopped. No operational SSM service, physical authority, or safety hardware qualification. R02.E.1 target gate passed; R02.E remains open for approved restrictions, trusted SCH interface, SDH publication and service lifecycle qualification.


## R02.E.2 — independent deny-only SSM integration (staged)

Native `yorik_ssm` is a distinct nonroot process: read-only SDH snapshot, dedicated SDH `safety` publisher (one `system.safety.status` object), distinct SCH restriction capability. Registry revision 5, 41 IDs. The 1 s publication / 3 s freshness is diagnostic only, not a physical watchdog. SCH accepts strictly fresh increasing restrictions fenced by generation, instance and Linux group; no allow/clear message exists. Physical execution remains false independently of the restriction ACK and OS coverage; the existing TEST-only fixtures remain explicitly isolated. SDH loss, SCH loss or expiry never establishes authority. A lost SDH publication ACK terminates the producer; no old-epoch retry. The current isolated launcher uses a fixed supervisor-configured SCH SSM instance and therefore requires a fresh coordinated grant/launch for restart. No operational SSM systemd unit or coordinated registry rollout yet.

Local strict C++17 SDH (8 groups), SCH (8 groups), Ownership (9 groups), SSM assessment, focused Python (109 run, 2 skipped), and full Node.js regression (195/195) passed; native Protobuf/YCL build and real-identity `accept_ssm_integration.py` on Pi pending. Physical thresholds, protective executor, operational grant recovery, target HUD verification and hardware readiness remain open. No Vision audit finding closed.

