# M1 · End-to-end control

## Current operational checkpoint — 28 December 2026

Reviewed baseline `2cc1be7`: Registry 10 / Command 7. R02.G isolated and operational Core/Control/Safety acceptance recorded; R03.C real CAM01 receipt and R04 bench Power/Configuration, SCH Network Admission, hostname migration accepted within the documented scopes. Eight operational services; no full M1 or qualified traction. S01.A existing persistent system journal verified; structured Logger, bounded progress watchdog/clean deployment and State cadence remain. Reported multi-terminal outage and Windows hostname lookup failure remain open, owner-deferred until operationally material. S01.A PASS within scope; S01.B review completed, owner deferred additional watchdog and corresponding qualification, S01.C.1 isolated Logger target PASS; C.2.1–2.2 TEST native client/owner hooks staged, Pi build/IPC pending before production C.2.3 and S02 Mission; H01 passive chassis track may proceed independently. [Canonical audit & next plan](../EngineeringAudit.md).

## Source handovers and integration boundary

[SDH](../../../core/sdh/Developing.md) · [SCH](../../../core/sch/Developing.md) · [SSM](../../../core/ssm/Developing.md) · [System Monitor](../../../core/system_monitor/Developing.md) · [YCL](../../../libraries/ycl/Developing.md) · [Web](../../../web/Developing.md). [§18](../../en/18_System_Integration.md) defines physical milestones; [§19](../../en/19_Software_Architecture.md) defines authority, data freshness, lifecycle and resource ownership. No parallel runtime or second command path.

## Next action

S01.B supervision review retained existing service watchdogs; additional watchdogs/qualification deferred by owner to corresponding physical gates/S05, not hang-recovery PASS. S01.C.1 [Logger handover](../../../logger/Developing.md): isolated foundation PASS on Pi at `a1e9415` in both environments; C.2.1–2.2 staged with local C++ owner/regression PASS, Pi build/IPC pending. C.2.3 separately approved; production launchers pass no sink. S01.A [target evidence](../00_Development_Environment/Developing.md#s01a--system-diagnostics-baseline--28-december-2026) confirms existing persistent journal, no config change. No active investigation of deferred incidents, no blind reboot watchdog. No source binding, live service or Events integration before respective approval. TD-06/27 combined cadence stopped on test ERR-013 (optional UTC vs monotonic age), correction not target-qualified. H01 passive chassis work separately authorized, actual protective/feedback qualification before any physical command. No repeat of accepted R02 logical paths absent a changed dependency or evidence. Full M1 remains open; source/test evidence does not establish physical acceptance.

## Evidence and history

[Full pre-cleanup handover](https://github.com/AnyDr/YouRick_A/blob/0a4ded999bfb43556d39f00191ff37e8218f31ed/docs/Build_Development/04_Core_Integration/Developing.md) — exact earlier decisions, measurements, source links, test qualifications and superseded steps; not an active backlog. [Engineering history](https://github.com/AnyDr/YouRick_A/blob/0a4ded999bfb43556d39f00191ff37e8218f31ed/docs/ENGINEERING_HISTORY.md). Keep this handover current; do not copy the history back into it.
