# YORIK-A · Development

[Русский](README.ru.md)

Topics can progress independently where their dependencies permit. [Chapter 18](../en/18_System_Integration.md) defines acceptance.

**Current dependency (31 Dec 2026):** logical Core, prior diagnostic CAM01, bench power and Network Admission accepted within documented scope; LIVE Logger activation and UTC release accepted, Logger-only outage recovery remains open. Motion functional commissioning and actual Slide direction correction accepted; scoped SDH/Web Core KISS applied and verified. [Consolidated Engineering Audit & Remediation Plan](EngineeringAudit.md): next SubS07 [YAS](../en/17_Audio_System.md) hardware/OS verification, then SubS06 Operator Interface. S02/S03 Mission/Storage remain software backlog; S01.B additional watchdog qualification and active investigation of two reported connectivity incidents remain owner-deferred. Each block needs separate approval. Full M1 and Mission remain unqualified; CAM01 currently DEVICE_NOT_FOUND.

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
