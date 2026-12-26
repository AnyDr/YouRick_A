# YORIK-A · Development

[Русский](README.ru.md)

Topics can progress independently where their dependencies permit. [Chapter 18](../en/18_System_Integration.md) defines acceptance.

**Current dependency (26 Dec 2026):** following the accepted [Vision audit](05_Vision/Audit.md), prioritize [M1 Core Integration](04_Core_Integration/Developing.md) and [Robot Logic](08_Robot_Logic/Developing.md) for shared command/state/mission contracts. The [remediation sequence](05_Vision/RemediationPlan.md) gates further Vision implementation: minimum core and shared Storage first, restricted CAM01 manual capture/archive/tablet milestone next, multi-camera scaling only after separate review.

- Keep one English `Developing.md` per topic. Summarize progress, next steps, active technical debt, ideas and practical notes. Omit empty sections.
- Leave technical chapters unchanged when implementation matches the design. Document approved, verified deviations in the original EN/RU chapters and affected [registers](../registers/). Link to them from the working note.
- Remove resolved work items and retain verification evidence. Git records history. Keep cross-project research ideas in [Design Development](../Design_Development/README.md).

- [00 · D01 · Pi 5 and development environment](00_Development_Environment/Developing.md)
- [01 · D02 · Operator HUD](01_Operator_HUD/Developing.md)
- [02 · SubS07 · Computing](02_Computing/Developing.md)
- [03 · SubS01 · Propulsion](03_Propulsion/Developing.md)
- [04 · M1 · End-to-end control](04_Core_Integration/Developing.md)
- [05 · SubS05 · Vision and data](05_Vision/Developing.md)
- [06 · SubS04 · Peripherals](06_Peripherals/Developing.md)
- [07 · SubS03 · Navigation and M2](07_Navigation/Developing.md)
- [08 · Inspection logic](08_Robot_Logic/Developing.md)
- [09 · SubS02 · Autonomous power and M3](09_Autonomous_Power/Developing.md)
- [10 · System validation](10_System_Validation/Developing.md)
