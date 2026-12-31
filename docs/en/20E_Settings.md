# 20E — Settings (HUD-07)

> **Implementation status (24 Dec 2026):** existing code is authoritative for Preview behavior. [Current checkpoint](../../web/Developing.md). The remaining design describes the intended complete system, not evidence of implementation or qualification.

[Русский](../ru/20E_Settings.md) · English

> YORIK-A · Rev. 1.0 · Robot and terminal settings; functional minimum based on 19.K, 20 and 20B. The mockup does not define actual physical limits.

![Settings](../assets/20E_HUD_assets/20E_01_Settings.svg)



## Current visual reference

**Actual Motion boundary:** only the SCH boot-local Max Speed selection in Main HUD is LIVE (25/50/75/100%, default 25%). Developer controls for geometry, Expo, yaw ceiling, persistence/defaults and alternate wheels below are design/TEST until separately bound; current Drive/Turn/Slide tuning is part of the checked source, not a live adjustable setting. No separate live yaw setting.

> **Implemented visual reference · 0.1.11-dev · 21 December 2026.** Owner-provided iPad screenshots. TEST fixtures are not real robot measurements or operational permission. OS values, where marked LIVE · OS, were observed at capture time. Screenshots do not qualify hardware, control, transport, persistence or safety. Earlier SVG drawings below are historical design references, not current screenshots.

![Operation](../assets/HUD/Screenshots/IMG_2283.png)

![Vision](../assets/HUD/Screenshots/IMG_2284.png)

![Motion](../assets/HUD/Screenshots/IMG_2285.png)

![Light / Audio](../assets/HUD/Screenshots/IMG_2286(1).png)

![Light / Audio — sliders](../assets/HUD/Screenshots/IMG_2287.png)

![Network](../assets/HUD/Screenshots/IMG_2288.png)

![System](../assets/HUD/Screenshots/IMG_2289.png)

**Implementation boundary:** Session-local draft/revision, Apply TEST in IDLE only, shared volume preview. Real registry, applied configuration, role/lease, actual camera/motion/light/network/audio/appearance operations pending.

Detailed approved design and outstanding contracts: [Settings](../Build_Development/01_Operator_HUD/Settings.md).

## 20E.1. Tabs and parameters

Shared shell as specified in 20B. Settings modifies only registered permitted parameters; System Status displays actual state. Do not duplicate quick runtime controls from Main HUD/Detail or Wheel Profile. Use standard fields, toggles, selectors and numeric fields with units/ranges. Permitted values come from the Configuration Registry and active Hardware/Calibration/Safety profiles, not hardcoded mockup values.

| Tab | Available settings (subject to hardware support/permissions) |
|---|---|
| Operation | Distance capture interval, operating profile/parameters for a new inspection, Record Mission Video (default OFF, fixed at authorized START, CAM05; independent local recording until confirmed FINISH), default max speed m/s, detailed speed relative to effective Max Speed (initial 50%, Developer adjustment), permitted MAN/AUTO settings; do not silently change current mission parameters |
| Vision | All Cameras / CAM01–04 selector, MIXED, supported JPEG/RAW, original resolution/quality, mandatory AF at capture, exposure/gain/white balance/anti-flicker if supported, live stream resolution/FPS/bitrate, resource limits; do not replace originals with preview; PTZ course/detailed limits and sensitivity within qualified profiles |
| Motion | View applied wheel profile, Change profile link → 20B; adjust only permitted limits and control sensitivity; diameter/kinematics calibration is service-level |
| Light / Audio | Permitted startup CCT/brightness presets for Z1…Z8, brightness presets for fixed-CCT MID/FAR, MAN/AUTO owns inspection light automatically; no separate lighting mode, YAS volume/mute/voice/notification mode; runtime lighting and saving presets are separate operations |
| Network | Identify active AP/adapter, external Wi-Fi Scan/Select/Connect/Disconnect/Remember/Forget, Developer AP/routing and export receiver configuration, Test Connection; connection-breaking changes only with controlled stop and recovery method |
| System | Robot identity, date/time, timezone/sync, language, theme, font, crosshair, active HUD/Terminal profile, units/labels only in permitted formats, versions and configuration revision, Developer backup/import/restore; tablet hardware brightness only through OS/kiosk where supported |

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
| Logout / Power | Navigation Drawer; isolated Pi maintenance only, §19.L robot shutdown deferred |
| Back/Home/Menu | Warn about unsaved draft; motion does not resume |

LIVE (permitted UI/audio), IDLE_ONLY (wheel, new inspection interval, camera setup), SERVICE_RESTART (network/interfaces), REBOOT/HARDWARE (service) according to 19.K. Operator/Observer/Developer access enforced by backend; HUD only displays availability. After Apply show actual revision/ACK, restart required or failure. On partial failure perform rollback/reconciliation, blocking dependent functions until applied state is confirmed. Do not claim atomicity across devices. Versioned JSON configuration, existing storage and change log, no separate database. A runtime command is not automatically saved as default. Returning to the operating screen requires a new control command.

Observer has no Settings access. Developer Authorization is via the locked Developer Console entry in Navigation Drawer, not System settings. HUD layout is maintained in the source/build; no runtime editor or arbitrary layout import. Supported appearance/Terminal Profile settings remain.

Integration checks: valid/invalid ranges, permissions, active mission, revision conflict, apply failure and reconnect, safe shutdown, backup/import/restore without losing inspections. References: 19.K/L, [20](20_Operator_HUD.md), [20B](20B_System_Status.md). This document does not approve specific hardware settings.

## 20E.3. Approved detailed design and reference layouts

[Settings & Developer Authorization](../Build_Development/01_Operator_HUD/Settings.md) defines individual parameter roles, shared Apply/Discard, Factory Default/Active/Last Known Good and bounded history. Drafts persist between tabs; never equate requested and applied. Scope restore by group or permitted set without deleting archive/accounts/history. Runtime commands do not overwrite defaults. Pin entry, role display, lease ownership and Logout/Shutdown are specified in §20B/20C. Initial tuning and supported hardware ranges await testing.

[SVG · Vision](../assets/20E_HUD_assets/20E_02_Vision.svg)

[SVG · Motion](../assets/20E_HUD_assets/20E_03_Motion.svg)

[SVG · Light Audio](../assets/20E_HUD_assets/20E_04_Light_Audio.svg)

[SVG · Network](../assets/20E_HUD_assets/20E_05_Network.svg)

[SVG · System](../assets/20E_HUD_assets/20E_06_System.svg)

[SVG · Developer Authorization](../assets/20E_HUD_assets/20E_07_Developer_Authorization.svg)
