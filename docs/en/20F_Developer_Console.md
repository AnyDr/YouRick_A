# 20F — Developer Console

[Русский](../ru/20F_Developer_Console.md) · English

Developer-only compact Control, Services, Configuration, System view. [Detailed approved design](../Build_Development/01_Operator_HUD/DeveloperConsole.md). Reuse existing control authorization, Configuration Manager, System Status, Logger and service recovery. Static JSON TEST fixtures via developer access; no simulator, dedicated editor, profiler, overlay or incident recording obligations. HUD-08 visual editor rejected; [historical concept](../Design_Development/Operator_HUD/HUD_Editor.md). Layout maintained directly in source/build with Git. All implementation and hardware tests pending.

![Developer Console](../assets/20F_HUD_assets/20F_01_Developer_Console.svg)
