# M1 · End-to-end control

## Current checkpoint — 26 December 2026

Owner approved the original architecture as the governing implementation baseline and the ordered R02.A–F sequence in the [Vision audit](../05_Vision/Audit.md) and [remediation plan](../05_Vision/RemediationPlan.md). R02.A authorized: C++17 toolchain and native C++ ↔ Python interoperability for existing YCL local IPC, without changing Python behavior or adding device/command dispatch. Next blocks require separate approval. Keep the §18 M1 integration criteria.

**R02.A accepted:** [native C++17 YCL](../../../libraries/ycl/Developing.md), target baseline 49f8a77. Owner confirmed full C++ build and both Python-environment acceptance/regression block completed successfully; Web venv supplied six PASS, 57/57 regression in 1.063 s, active Web service. System Python success owner-confirmed; raw first-iteration/build logs not supplied. No device/command dispatch or production service installed. Next R02.B: agree concrete SDH contract and minimal C++ implementation against §19.F and current Data Registry; preserve existing Web behavior until replacement is verified.

**R02.B.1 accepted:** [SDH core handover](../../../core/sdh/Developing.md), independent C++17 registry/state/snapshot library, canonical Data Registry generated at build, explicit bindings and LIVE/TEST isolation. Executor generator 6/6 and C++ syntax-only PASS; Pi target CTest 1/1 (seven native groups), generator 6/6, Web registry 10/10 and state 16/16 PASS, Web active; owner accepted source 51636dc. No new service, IPC, producer acquisition or change to Web. R02.B.2 (isolated receiver/snapshot/PUB-SUB and recovery) approved and staged; see below.

**R02.B.2 accepted:** [SDH handover](../../../core/sdh/Developing.md), typed local YCL receiver, snapshot RPC, PUB/SUB, generation/version and expiry/resync, bounded aggregate snapshot, isolated probe and reference consumer. Existing core and Web runtime unchanged. Target source 2341138: native build, CTest 1/1, SDH IPC 8/8 and native YCL 6/6 in both Python runtimes, YCL 57/57 each, generator 6/6, Web registry 10/10 and state 16/16, Web active. Cooperative same-UID boundary only; producer lifecycle/peer authorization and Web migration remain open. Owner approved R02.B.3 C++17 System Monitor for 15 existing Linux OS IDs, isolated real producer trials; Network Management keeps profile ownership.

**R02.B.3 implementation staged:** [System Monitor handover](../../../core/system_monitor/Developing.md). Independent C++17 collector for 15 pre-existing Data IDs (Computing 11, root Storage 3, interfaces 1) publishes complete groups through existing SDH/YCL. Network Management retains profile ownership. Isolated real Linux acceptance only; Web continues its previous source until B.4, no installed service. Shared SDH Value encoder and generated wire target reused; no schema/StateStore change. Executor collector/core syntax, generator 6/6, Web registry 10/10, state 16/16 and gateway unit 14/14 PASS; Pi native build and five real-source acceptance checks per Python environment pending; B.4 requires separate approval.

## Next development dependency — 26 December 2026 (R01 historical review)

The accepted [Vision audit](../05_Vision/Audit.md) identifies missing shared command authority, state ownership and failure boundaries as blockers to further peripheral expansion. Start [R01](../05_Vision/RemediationPlan.md#r01--shared-architecture-and-contract-review-p0-design-gate) with Robot Logic: review and agree SCH, SSM, SDH, command/authority lifecycle, owner/source/validity of state, durable outcome reconciliation, and trust boundaries across existing YCL/Web/Storage. Specify a minimal reusable R02 core before returning to CAM01. M1 physical motion/stop qualification remains separate and open; no implementation or motion admission authorized by this checkpoint.

**Progress** — M1 open. Remote SSH is available for development. Operator control has not been tested.

**Next** — Define the first command and feedback path, including lease loss and stop confirmation.

[§11](../../en/11_Wireless_Communication.md) · [§16](../../en/16_Safety_and_Diagnostics.md) · [§18](../../en/18_System_Integration.md) · [§19](../../en/19_Software_Architecture.md) · [§20](../../en/20_Operator_HUD.md)
