# 20J — Lighting Control (HUD-09)

[RU](../ru/20J_Lighting_Control.md) · [HUD index](20_Operator_HUD.md)


## Current visual reference

> **Implemented visual reference · 0.1.11-dev · 21 December 2026.** Owner-provided iPad screenshots. TEST fixtures are not real robot measurements or operational permission. OS values, where marked LIVE · OS, were observed at capture time. Screenshots do not qualify hardware, control, transport, persistence or safety. Earlier SVG drawings below are historical design references, not current screenshots.

![Lighting Control](../assets/HUD/Screenshots/IMG_2262.png)

![Lighting Control — scroll](../assets/HUD/Screenshots/IMG_2263.png)

**Implementation boundary:** Eight-zone TEST selection and MID/FAR draft controls; actual/applied setpoints, calibrated data, exposure lock, command rate limit, valid release, partial failures and protective access pending.

Detailed approved design and outstanding contracts: [MainHUD](../Build_Development/01_Operator_HUD/MainHUD.md).

### C.8. Lighting Control (HUD-09)

[SVG · Lighting Control full-screen reference](../Build_Development/01_Operator_HUD/HUD-09_Lighting_Control.svg)

**Fig. 20.7.** Approved reference layout, illustrative MAN RUN at standstill. The [earlier popup sketch](../assets/20_HUD_assets/20_06_Light_Control.svg) is historical, including its zone numbering. See [B.05.06](../Build_Development/01_Operator_HUD/MainHUD.md#06--lighting-control-hud-09--approved-77) for detailed design.

Dedicated auxiliary screen, accessible by LIGHT from HUD-02 and common menu; LIGHT in HUD-03 uses the same screen. Back returns to caller. Cancel manual chassis/PTZ inputs and neutralize MAN; no implicit Program STOP. Authorized AUTO continues only with valid supervision and operating conditions. Keep applicable Mission Control Bar, PAUSE/FINISH and critical state visible. Require new manual gestures after return. No separate application or new hardware interface.

Left: functional top-view schematic, front Z1–Z4, rear Z5–Z8, CAM01–04 between; pairs follow §08. Right: shared absolute Brightness 0–100% and CCT, and separate MID/FAR ON/OFF and brightness. Checkmarks select zones, not power. Select All/Clear Selection, select all initially then preserve selection in session/robot. Mixed values show MIXED separately; no selection disables shared sliders. Changes affect only selected zones and only the adjusted parameter; no hidden ON when changing CCT on an off zone. Lock selection during gestures; rate-limit intermediate commands, valid release sends final value, no APPLY. Hardware Profile supplies calibrated limits (initial 5% and 2700–6500 K / 100 K). HUD shows applied not measured light. Confirmed MAN permits manual inspection brightness/CCT; confirmed AUTO hands pair brightness to Adaptive Lighting Manager, applies §08 FIXED/ADAPTIVE CCT policy, and locks manual inspection adjustment. No separate lighting-mode switch. On return to MAN retain applied values. MID/FAR manually available in both modes, except capture lock/protection; share state with HUD-03 and retain both values and ON/OFF across screens.

Freeze light affecting capture before final AF and through all exposures; no deferred manual commands. Commands through SCH/Peripheral Service; distinguish requested/applied/measured and validity via SDH. Indicate affected zone/group and reason using existing Design System/YAS/System Status. Partial failure may leave qualified groups operational; UART loss state unknown. Recovery reads fresh state; no old commands replay. AUTO adaptation continues only with valid fresh measurements and program admission. Verification in existing G2/G3 and §08 bench groups.
