# M1 · End-to-end control

## Current checkpoint — 26 December 2026

Owner approved the original architecture as the governing implementation baseline and the ordered R02.A–F sequence in the [Vision audit](../05_Vision/Audit.md) and [remediation plan](../05_Vision/RemediationPlan.md). R02.A authorized: C++17 toolchain and native C++ ↔ Python interoperability for existing YCL local IPC, without changing Python behavior or adding device/command dispatch. Next blocks require separate approval. Keep the §18 M1 integration criteria.

**R02.A implementation staged:** [native C++17 YCL](../../../libraries/ycl/Developing.md); unchanged wire/Python runtime, isolated interoperability probe and acceptance. Executor header and Python syntax checks only; actual target build, C++ ↔ Python acceptance in system Python/Web venv and YCL regressions pending. No new service, no command dispatch. R02.B remains gated on owner target acceptance.

## Next development dependency — 26 December 2026 (R01 historical review)

The accepted [Vision audit](../05_Vision/Audit.md) identifies missing shared command authority, state ownership and failure boundaries as blockers to further peripheral expansion. Start [R01](../05_Vision/RemediationPlan.md#r01--shared-architecture-and-contract-review-p0-design-gate) with Robot Logic: review and agree SCH, SSM, SDH, command/authority lifecycle, owner/source/validity of state, durable outcome reconciliation, and trust boundaries across existing YCL/Web/Storage. Specify a minimal reusable R02 core before returning to CAM01. M1 physical motion/stop qualification remains separate and open; no implementation or motion admission authorized by this checkpoint.

**Progress** — M1 open. Remote SSH is available for development. Operator control has not been tested.

**Next** — Define the first command and feedback path, including lease loss and stop confirmation.

[§11](../../en/11_Wireless_Communication.md) · [§16](../../en/16_Safety_and_Diagnostics.md) · [§18](../../en/18_System_Integration.md) · [§19](../../en/19_Software_Architecture.md) · [§20](../../en/20_Operator_HUD.md)
