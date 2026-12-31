# SubS07 · Computing

**Progress (28 Dec 2026)** — Pi boot from NVMe, native System Monitor → SDH → HUD Computing/Storage/Network telemetry and freshness accepted in documented scope. Bench Pi power reboot and reconnect accepted; autonomous power and full M1 remain open. See [bench results](../00_Development_Environment/Developing.md) and [Monitor handover](../../../core/system_monitor/Developing.md).

**RTC/NTP (28 Dec 2026)** — Owner target: Pi system/RTC agreed, NTP active/synchronized, UTC RTC, timezone Europe/Berlin. Original rechargeable RTC battery temporarily disconnected; charge disabled, install/retention test deferred to final board mounting. Existing OS NTP on reachable Wi-Fi, no connection-dependent robot startup. UTC Logger candidate and offline/reconnect acceptance: [Logger handover](../../../logger/Developing.md).

**Core KISS review — accepted (31 Dec 2026)** — Source base `5d5909e`, runtime artifact source `5cbc552`: preserve ownership, modularity, Registry 11 and wire contracts. Only SDH conditional announcement materialization and Web redundant session checks changed. No Motion/SCH, SSM, Robot Logic, Monitor, Vision, Storage or Logger runtime changes. SDH evaluates expiry before deciding whether to copy/encode; Web stops periodic GET while authenticated WSS is READY and reconfirms role on a replacement stream. [SDH](../../../core/sdh/Developing.md) / [Web](../../../web/Developing.md).

Owner-reported healthy stationary 60 s samples (host CPU /proc/stat; service CPU % of one core, baseline host and cgroups sampled separately):

| Metric | Before | After | Change (percentage points) |
|---|---:|---:|---:|
| Host CPU | 11.39% | 9.81% | −1.58 |
| SCH | 3.23% | 3.03% | −0.20 |
| SDH | 8.18% | 7.29% | −0.89 |
| SSM | 2.85% | 2.86% | +0.01 |
| Robot Logic | 1.80% | 1.77% | −0.03 |
| Motion | 3.03% | 2.85% | −0.18 |
| Monitor | 0.22% | 0.21% | −0.01 |
| Web | 9.79% | 9.51% | −0.28 |
| Vision | 1.96% | 1.86% | −0.10 |
| Storage | 0.50% | 0.46% | −0.04 |
| Logger | 0.62% | 0.61% | −0.01 |

Host CPU relative reduction 13.9%; SDH 10.9%; Web 2.9%. These are individual samples, not controlled causal attribution, a load benchmark or a guarantee of savings. Earlier fault-state 300 s figures are not matched A/B evidence. Healthy authenticated HTTP session requests: **0 in 60 s**, against the former scheduled 2 s GET.

**Verification and deployment** — Local SDH core 10/10, Web session 24/24, filtered Node 264 reported PASS; Python-backed browser integration excluded locally. Negative tests reject the former redundant paths. Owner target `CORE KISS QUALIFICATION COMPLETE` (isolated native SDH IPC and existing Web regression/build wrapper, Vite build 341 ms). Initial stage refusal identified unrelated CAM01 presence as an inherited release gate; installer-only correction `d87bb69` retains strict storage/vision evidence and permits unchanged pre-existing DEVICE_NOT_FOUND only. One unified release `core-kiss-optimization` staged and applied READY (SDH binary + Web dist only; fresh CONTROL, 24/24 Motion IDs VALID, actuation_qualified=false); camera absent was an explicit diagnostic, not camera functional acceptance. Owner confirmed the final reconnect check; no new all-role physical, loaded Motion, capture or multi-peer cadence qualification claimed. Freeze this scoped optimization.

**Next** — Existing [§17 YAS](../../en/17_Audio_System.md) design and read-only hardware/OS verification first (actual overlay, GPIO12/13 pinmux, amplifier and speaker identification); agree a safe bench circuit and acceptance before wiring/configuration or software changes. Then SubS06 Operator Interface. Do not reopen Motion or expand optimization scope without evidence. RTC final mounting/retention, S01 Logger-only outage/recovery, TD-06/27 broader State cadence and TD-09 clean commissioning/restore remain separate gates; full M1 remains unqualified. [Canonical audit](../EngineeringAudit.md).

[§02](../../en/02_Main_Computer.md) · [§03](../../en/03_Storage.md) · [§17](../../en/17_Audio_System.md) · [§19](../../en/19_Software_Architecture.md)
