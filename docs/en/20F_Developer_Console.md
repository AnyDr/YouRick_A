# 20F — Developer Console (HUD-08)

> **Implementation status (24 Dec 2026):** existing code is authoritative for Preview behavior. [Current checkpoint](../../web/Developing.md). The remaining design describes the intended complete system, not evidence of implementation or qualification.

[Русский](../ru/20F_Developer_Console.md) · English

Developer-only compact Control, Services, Configuration, System view. [Detailed approved design](../Build_Development/01_Operator_HUD/DeveloperConsole.md). Reuse existing control authorization, Configuration Manager, System Status, Logger and service recovery. Static JSON TEST fixtures via developer access; no simulator, dedicated editor, profiler, overlay or incident recording obligations. Former runtime visual editor rejected; HUD-08 now designates Developer Console; [historical concept](../Design_Development/Operator_HUD/HUD_Editor.md). Layout maintained directly in source/build with Git. Visual preview implemented; operational integration and hardware tests pending.

[SVG · Developer Console](../assets/20F_HUD_assets/20F_01_Developer_Console.svg)



A06.1 implementation: role authorization, logical lease/reservation and two held Console actions only; server-confirmed results. See [CommandControl](../Build_Development/01_Operator_HUD/CommandControl.md). No physical device dispatch; screenshots below predate this integration.

## Current visual reference

> **Implemented visual reference · 0.1.11-dev · 21 December 2026.** Owner-provided iPad screenshots. TEST fixtures are not real robot measurements or operational permission. OS values, where marked LIVE · OS, were observed at capture time. Screenshots do not qualify hardware, control, transport, persistence or safety. Earlier SVG drawings below are historical design references, not current screenshots.

![Developer authorization](../assets/HUD/Screenshots/IMG_2290.png)

![Control](../assets/HUD/Screenshots/IMG_2291.png)

![Services](../assets/HUD/Screenshots/IMG_2292.png)

Network Profile Management (Development, Standalone, Office) is available under Configuration to Developer only. Unprovisioned profiles are disabled. Apply starts the existing guarded network transaction; the terminal joins the selected Wi-Fi manually, opens its HTTPS HUD and authenticates as Developer to confirm within 300 seconds (5 minutes). Without confirmation the independent root-owned rollback restores the previous profile; the screen distinguishes active and confirmed profiles. Apply and Confirm remain visible next to the profile selector, with a server-derived MM:SS rollback countdown; confirmation is highlighted and enabled only for a verified pending transaction. No general network editing, credentials, or Linux administration is exposed. Hardware dispatch remains disabled in Preview. Target network UI accepted by owner on 24 December 2026; screenshots below predate this panel.

![Configuration](../assets/HUD/Screenshots/IMG_2293.png)

![Configuration — TEST data](../assets/HUD/Screenshots/IMG_2294.png)

![System](../assets/HUD/Screenshots/IMG_2295.png)

**Historical screenshot boundary:** At 0.1.11-dev, read-only TEST entry; separate Developer authorization unavailable, no role or lease granted. Privileged actions, registry, recovery, PIN and service control disabled; OS reachability not service health.

Detailed approved design and outstanding contracts: [DeveloperConsole](../Build_Development/01_Operator_HUD/DeveloperConsole.md).
