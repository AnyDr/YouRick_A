# 20E — Settings (HUD-07)

<<<<<<< HEAD
[Русский](../ru/20E_Settings.md) · English
=======
[Русский](../ru/20E_Settings.md) · [English](../en/20E_Settings.md)
>>>>>>> 3474f91986a4a21faef329e494d88df2648f21f7

> YORIK-A · Rev. 1.0 · Robot and terminal settings; functional minimum based on 19.K, 20 and 20B. The mockup does not define actual physical limits.

![Settings](../assets/20E_HUD_assets/20E_01_Settings.svg)

## 20E.1. Tabs and parameters

Shared shell as specified in 20B. Settings modifies only registered permitted parameters; System Status displays actual state. Do not duplicate quick runtime controls from Main HUD/Detail or Wheel Profile. Use standard fields, toggles, selectors and numeric fields with units/ranges. Permitted values come from the Configuration Registry and active Hardware/Calibration/Safety profiles, not hardcoded mockup values.

| Tab | Available settings (subject to hardware support/permissions) |
|---|---|
| Operation | Distance capture interval, operating profile/parameters for a new inspection, default max speed m/s, detailed speed m/s, permitted MAN/AUTO settings; do not silently change current mission parameters |
| Vision | Camera/mode, AF policy (mandatory AF at capture remains), exposure/gain/white balance/anti-flicker if supported, live stream resolution/FPS/bitrate, resource limits; do not replace originals with preview; PTZ course/detailed limits and sensitivity within qualified profiles |
| Motion | View applied wheel profile, Change profile link → 20B; adjust only permitted limits and control sensitivity; diameter/kinematics calibration is service-level |
| Light / Audio | Permitted startup CCT/brightness presets for Z1…Z8, brightness presets for fixed-CCT MID/FAR, manual/adaptive mode per Robot Logic, YAS volume/mute/voice/notification mode; runtime lighting and saving presets are separate operations |
| Network | Identify active AP/adapter, permitted network configuration in service mode, export receiver address parameters, reauthorization; connection-breaking changes only with controlled stop and recovery method |
| System | Interface language, theme, crosshair, active HUD profile, units/labels only in permitted formats, versions and configuration revision, backup/import/restore, controlled shutdown; tablet hardware brightness only through OS/kiosk where supported |

Exact supported controls, ranges, defaults, access levels and apply classes are defined by the Configuration Registry during development. Do not expose arbitrary GPIO, power, safety thresholds or protection bypass to ordinary operators. Settings does not modify the archive/originals. Max speed is constrained by the actual qualified profile; the illustrative 15 m/s in chapter 20 is not an authorized speed.

## 20E.2. Elements and apply transaction

| Element | Action / state |
|---|---|
| Tab | Select settings group |
| Field / selector / slider | Current applied value, unit/range, draft, pending, unsupported/read-only, validation error |
| Apply | Authorized transaction with expected revision, schema/semantic validation and owner confirmation; disabled in prohibited state |
| Discard / Cancel | Discard draft without changing active configuration |
| Export config | Versioned backup with timestamp/checksum, no secrets by default |
| Import config | Staging, schema/hardware compatibility checks, scope preview, then explicit Apply; do not ignore incompatibility |
| Restore defaults | Preview and separate confirmation; qualified factory baseline/last-known-good, do not reset archive or accounts |
| Shutdown | Confirmed normal shutdown per 19.L; do not promise removal of all AUX power |
| Back/Home/Menu | Warn about unsaved draft; motion does not resume |

LIVE (permitted UI/audio), IDLE_ONLY (wheel, new inspection interval, camera setup), SERVICE_RESTART (network/interfaces), REBOOT/HARDWARE (service) according to 19.K. Operator/Service/Developer access enforced by backend; HUD only displays availability. After Apply show actual revision/ACK, restart required or failure. On partial failure perform rollback/reconciliation, blocking dependent functions until applied state is confirmed. Do not claim atomicity across devices. Versioned JSON configuration, existing storage and change log, no separate database. A runtime command is not automatically saved as default. Returning to the operating screen requires a new control command.

<<<<<<< HEAD
Integration checks: valid/invalid ranges, permissions, active mission, revision conflict, apply failure and reconnect, safe shutdown, backup/import/restore without losing inspections. References: 19.K/L, [20](20_Operator_HUD.md), [20B](20B_System_Status.md). This document does not approve specific hardware settings.
=======
Integration checks: valid/invalid ranges, permissions, active mission, revision conflict, apply failure and reconnect, safe shutdown, backup/import/restore without losing inspections. References: 19.K/L, [20](../ru/20_Operator_HUD.md), [20B](../ru/20B_System_Status.md). This document does not approve specific hardware settings.
>>>>>>> 3474f91986a4a21faef329e494d88df2648f21f7
