# Inspection logic

## Current operational checkpoint — 27 December 2026

Real logical MAN/AUTO and authoritative Program are accepted; bench Power/Network use logical IDLE, not physical standstill proof. Real diagnostic capture has no Mission. Current Inspection Setup is local draft; no durable Mission/point/attempt/Completeness backend. Next S02 after S01 Logger/reliability design; read §21 review draft and D02.B, approve unresolved parameters and authoritative lifecycle. Isolated tests first; no AUTO traction or production mission activation until corresponding physical gate. [Canonical audit](../EngineeringAudit.md).

Earlier checkpoints below are historical evidence; follow the current canonical plan for new work.

## Historical checkpoint — 26 December 2026

R02 logical Robot Logic is deployed and accepted at `57401b7` (Registry 7 / Command Registry 3). MAN/AUTO through SCH, real SDH Program state and source freshness, explicit instance/generation fences. [Source handover and target evidence](../../../core/robot_logic/Developing.md#r02f3c--target-acceptance-and-pause-26-december-2026). Mission creation/closure, Capture Point completeness, AUTO/motion and actual camera execution are still open and must not be simulated. Follow the [consolidated corrective plan](../EngineeringAudit.md): G0/R02.G before R03/R04. Earlier dependency notes are historical.

## Historical development dependency — 26 December 2026

Review Robot Logic jointly with [M1 Core Integration](../04_Core_Integration/Developing.md) under [R01 of the accepted-audit remediation plan](https://github.com/AnyDr/YouRick_A/blob/a3c42ec2d50b3c9fcd66b2ed9be5b7b86ac83583/docs/Build_Development/05_Vision/RemediationPlan.md#r01--shared-architecture-and-contract-review-p0-design-gate). Base work on the existing [D02.B Mission Lifecycle](../01_Operator_HUD/MissionLifecycle.md) and §§19/21/03: authoritative Mission/Program state, Capture Point/attempt identities, completeness, TEST separation, command admission and durable completion/recovery. Reconcile design/implementation discrepancies and agree minimum R02 core supporting a later manual CAM01 capture/archive path. Do not start AUTO, motion, multi-camera orchestration or duplicate peripheral state/command logic. Separate approval required for contract and code changes.

**Progress** — Chapter 21 remains a review draft.

**Open** — Resolve remaining P1–P3 and P5 before implementing the affected behavior; P4 is approved in B.05.06 and P6 in D02.A.03. Start with MAN and the capture cycle.

**Ideas** — [Behavior trees](../../Design_Development/Robot_Logic/Developing.md) and [blade simulation](../../Design_Development/Navigation/Developing.md) remain research candidates.

[§21](../../en/21_Robot_Logic.md) · [§16](../../en/16_Safety_and_Diagnostics.md) · [§20A](../../en/20A_Inspection_Setup.md) · [§20D](../../en/20D_Inspection_Archive.md)
