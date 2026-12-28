# System Command Hub — development handover

## Current operational checkpoint — 27 December 2026

28 December 2026 — C.2.1–2.2 optional Logger Sink at SCH ledger admission/rejection/outcome and ownership view, service Network admission/uncertainty/rejection; no deployment. Existing launchers pass null. Local and target SCH Core and Ownership regressions PASS; target service build and isolated Logger IPC PASS at `cfc921f`. No operational binding. See [Logger handover](../../logger/Developing.md).

R02.G.1 and G.2.D accepted. Actual CAM01 R03.C and R04.C bench Power installed and owner confirmed UI reboot. Registry 6 preset and Registry 7 Network Admission installed; PIDFD scope passed for Network. Source baseline `2cc1be7`; no qualified motion. Retain one admission authority/lifecycle; remaining uncertainty/restart reconciliation, actual protect/driver response and new command-role verification follow [canonical plan](../../docs/Build_Development/EngineeringAudit.md).

## Current authority and interfaces

- [§19](../../docs/en/19_Software_Architecture.md), [§16](../../docs/en/16_Safety_and_Diagnostics.md), [Command Control](../../docs/Build_Development/01_Operator_HUD/CommandControl.md), [Command Registry](../../contracts/command_registry.json). SCH sole command arbiter, explicit Request ID/generation/deadline and bounded result ledger, external operation identity separate, no replay. Authority and confirmed results distinct; status-only reconciliation if response lost. Independent per-resource queues, protective priority independent of normal saturation; no global target-count assumption.
- Native dedicated Control Ownership, lease and reservation deadlines autonomous; owner heartbeat and initial/on-change notice/snapshot, no periodic nonowner control.status. One current owner, Developer transfer/handback rules unchanged. SSM deny-only restrictions, executor fresh capability and Begin, no cross-resource bypass. Web adapter has no physical credentials or direct executor path.
- Current commands: camera.capture, motion.stop, program.transition, system.power, vision.preset.select, network.profile. Registration does not mean actual physical readiness. Bench-only power admission requires explicit authority and settled work, scoped systemd/Polkit (not ignore-inhibit); root Network Transaction owns profile/300 s rollback; SCH authorizes permitted worker starts only. No Web grant and no unrelated hardware inhibition.
- R02.G.1 Pi isolated and operational PASS (PAUSE admission-to-dispatch p99 about 2.1 ms, not physical stop); R02.G.2.D ownership on-change and five-peer HTTPS accepted. R03.C durable actual CAM01 result; R04.C real UI reboot; R04.E/Registry 6 config and Registry 7 Network authorization installed. For exact logs and limits, current [audit](../../docs/Build_Development/EngineeringAudit.md) and pinned evidence below.

## Remaining work

TD-07/09/24 S01 actual availability, full current deployment/recovery. S02 Mission lifecycle through Robot Logic, no silent resume; TD-10/12/25/32 lost ACK and uncertain operation recovery, role/capability fences and test remaining obsolete paths before removal. H01 TD-16/20 safe actual chassis stop/feedback/independent protective response before movement; no physical motion qualification from current logical gates. S04 new resources/commands only via approved registry, capabilities and measured limits. Do not duplicate admission or introduce speculative services.

## Evidence and history

[Full pre-cleanup handover](https://github.com/AnyDr/YouRick_A/blob/0a4ded999bfb43556d39f00191ff37e8218f31ed/core/sch/Developing.md) — exact earlier decisions, measurements, source links, test qualifications and superseded steps; not an active backlog. [Engineering history](https://github.com/AnyDr/YouRick_A/blob/0a4ded999bfb43556d39f00191ff37e8218f31ed/docs/ENGINEERING_HISTORY.md). Keep this handover current; do not copy the history back into it.


28 December 2026 — C.2.3 source candidate: approved optional LIVE client and specific Linux capability group, enabled only by coordinated installed launcher/drop-in configuration. Source offer remains nonblocking; no Logger readiness dependency or source authority change. Prior C.2.1–2.2 acceptance above is historical. New service build and capability IPC qualification pending on Pi; no installed binary, service configuration or operational event qualification changed. [Logger current gate](../../logger/Developing.md).

29 December 2026 — H01.5.1 isolated continuous Motion lane source candidate (`motion_lane.hpp`), single latest-value slot, native Authority and generation/gesture/sequence/deadline fences, scoped evidence deadline, explicit revoke and fresh same-instance post-STOP observation. Current SSM deny-only behavior unchanged; no production dispatch, credentials, Registry or YCL changes. Local strict C++17 test with actual Ownership and synthetic MotionConditions PASS; no CMake/Pi/SCH transport acceptance. See [Propulsion handover](../../docs/Build_Development/03_Propulsion/Developing.md) for accepted short target bench and planned real binding. Existing protective ledger and other resource policies remain unchanged.

29 December 2026 — H01.5.2 private Motion executor/YCL typed source contract, pinned instances and source deadline, distinct admission and fresh post-STOP evidence. Actual executor policy local tests PASS; optional generated wire build/test not available locally. SCH requires a bounded nonblocking-to-owner dispatch bridge and real supervisor/scoped SSM evidence before any binding. No runtime, Registry or authority changes. See [Propulsion handover](../../docs/Build_Development/03_Propulsion/Developing.md).
