# YORIK-A · Разработка

[English](README.md)

Темы можно вести параллельно там, где позволяют их зависимости. Условия приёмки определяет [глава 18](../ru/18_System_Integration.md).

**Текущая зависимость (26.12.2026):** логическое ядро принято на `57401b7`. Разработка на паузе для рассмотрения независимого аудита. [Актуальный checkpoint](05_Vision/RemediationPlan.md#current-handover--development-paused-26-december-2026): проверить выводы и блокеры, затем согласовать R03 Storage/Camera Manager и R04 диагностическую съёмку/просмотр; масштабирование отдельно. Полная квалификация M1, Mission и физического исполнения остаётся открытой.

- В каждой папке один англоязычный `Developing.md`. Обновлять краткий итог, следующий шаг, актуальный техдолг, идеи и практические замечания по мере работы. Пустые разделы не нужны.
- Если реализация соответствует проекту, технические главы не менять. Согласованные и проверенные отклонения отражать в исходных главах RU/EN и затронутых [реестрах](../registers/). В рабочей заметке оставлять ссылку.
- Закрытые рабочие вопросы убирать, подтверждения испытаний сохранять. История изменений доступна в Git. Общие идеи — в [Design Development](../Design_Development/README.ru.md).

- [00 · D01 · Pi 5 и рабочая среда](00_Development_Environment/Developing.md)
- [01 · D02 · Интерфейс оператора](01_Operator_HUD/Developing.md)
- [02 · SubS07 · Вычислительный блок](02_Computing/Developing.md)
- [03 · SubS01 · Тяга](03_Propulsion/Developing.md)
- [04 · M1 · Сквозное управление](04_Core_Integration/Developing.md)
- [05 · SubS05 · Камеры и данные](05_Vision/Developing.md)
- [06 · SubS04 · Периферия](06_Peripherals/Developing.md)
- [07 · SubS03 · Навигация и M2](07_Navigation/Developing.md)
- [08 · Логика инспекции](08_Robot_Logic/Developing.md)
- [09 · SubS02 · Автономное питание и M3](09_Autonomous_Power/Developing.md)
- [10 · Комплексные испытания](10_System_Validation/Developing.md)
