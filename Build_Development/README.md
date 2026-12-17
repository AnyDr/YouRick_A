# YORIK-A · Development plan

[Русский](README.ru.md)

2026-12-17 · D01 headless boot confirmed. Next: verify the remote working copy and prepare D02 HUD Overview. No implementation authorized by this plan.

Folders group work. Chapter 18 governs acceptance: SubS01 → SubS07 + YAS → SubS06 (M1) → SubS05 → SubS04 → SubS03 (M2) → SubS02 (M3). HUD design, Pi setup and independent camera tests may start earlier. IDEAS.md remains research only.

- [00 · D01 · Pi 5 and development environment](00_Development_Environment/README.md)
- [01 · D02 · Operator HUD](01_Operator_HUD/README.md)
- [02 · SubS07 · Computing](02_Computing/README.md)
- [03 · SubS01 · Propulsion](03_Propulsion/README.md)
- [04 · M1 · End-to-end control](04_Core_Integration/README.md)
- [05 · SubS05 · Vision and data](05_Vision/README.md)
- [06 · SubS04 · Peripherals](06_Peripherals/README.md)
- [07 · SubS03 · Navigation and M2](07_Navigation/README.md)
- [08 · Inspection logic](08_Robot_Logic/README.md)
- [09 · SubS02 · Autonomous power and M3](09_Autonomous_Power/README.md)
- [10 · System validation](10_System_Validation/README.md)

For each block: Overview → Detailed Design → Implementation Design → approval → implementation → verification. Use chapter 18 Stage BOM and checklist, existing [registers](../docs/registers/) and measured before/after load on Pi and tablet. Keep source code in the monorepo per chapter 19.D.
