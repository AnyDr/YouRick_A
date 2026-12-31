# SubS07 · Computing

**Progress (28 Dec 2026)** — Pi boot from NVMe, native System Monitor → SDH → HUD Computing/Storage/Network telemetry and freshness accepted in documented scope. Bench Pi power reboot and reconnect accepted; autonomous power and full M1 remain open. See [bench results](../00_Development_Environment/Developing.md) and [Monitor handover](../../../core/system_monitor/Developing.md).

**RTC/NTP (28 Dec 2026)** — Owner target: Pi system/RTC agreed, NTP active/synchronized, UTC RTC, timezone Europe/Berlin. Original rechargeable RTC battery temporarily disconnected; charge disabled, install/retention test deferred to final board mounting. Existing OS NTP on reachable Wi-Fi, no connection-dependent robot startup. UTC Logger candidate and offline/reconnect acceptance: [Logger handover](../../../logger/Developing.md).

**Core KISS review (31 Dec 2026)** — Source base `5d5909e`, owner-approved scope: retain service ownership and modularity; optimize only SDH conditional announcement materialization and Web redundant session checks. No change to Motion, SCH, SSM, Robot Logic, Monitor, Vision, Storage, Logger, Registry, wire contracts or installer.

Owner healthy stationary measurements: /proc/stat host CPU 11.39% (60 s); separate 60 s cgroup sample below (% of one core). Earlier fault-state 300 s figures are not matched A/B evidence.

| SCH | SDH | SSM | Logic | Motion | Monitor | Web | Vision | Storage | Logger |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 3.23 | 8.18 | 2.85 | 1.80 | 3.03 | 0.22 | 9.79 | 1.96 | 0.50 | 0.62 |

SDH checks expiry at the existing cadence before deciding whether to copy/encode a publication; Web stops periodic GET while authenticated WSS is READY and reconfirms role on a replacement stream. [SDH](../../../core/sdh/Developing.md) / [Web](../../../web/Developing.md). Local SDH core 10/10, Web session 24/24, selected Node checks 264 reported PASS; Python-backed browser integration checks excluded locally (target dependencies unavailable), generated native SDH/IPC and full frontend build not run here. Negative checks reject the former redundant paths. No CPU reduction or hardware qualification asserted.

**Next** — Pi isolated SDH IPC, complete existing Web regression/build, one unified installer transaction (`sdh`, `web`), target READY; test all roles/reconnect, no background GET in healthy authenticated session, unchanged regular state delivery and same-condition cgroup CPU. If accepted, freeze this Core optimization and move to existing §17 YAS design/bench verification. Do not reopen Motion or expand scope. RTC final mounting/retention, S01 Logger-only outage/recovery, TD-06/27 broader State cadence and TD-09 clean commissioning/restore remain separate gates. [Canonical audit](../EngineeringAudit.md).

[§02](../../en/02_Main_Computer.md) · [§03](../../en/03_Storage.md) · [§17](../../en/17_Audio_System.md) · [§19](../../en/19_Software_Architecture.md)
