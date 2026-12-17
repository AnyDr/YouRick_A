# YORIK-A · План разработки

[English](README.md)

17.12.2026 · D01: загрузка без GUI подтверждена. Далее — проверка рабочей копии на Pi и D02 HUD Overview. План не разрешает реализацию без согласования.

Папки группируют работы. Приёмка по главе 18: SubS01 → SubS07 + YAS → SubS06 (M1) → SubS05 → SubS04 → SubS03 (M2) → SubS02 (M3). Проектирование HUD, настройка Pi и отдельные проверки камеры допустимы раньше. IDEAS.md содержит только исследовательские идеи.

- [00 · D01 · Pi 5 и рабочая среда](00_Development_Environment/README.ru.md)
- [01 · D02 · Интерфейс оператора](01_Operator_HUD/README.ru.md)
- [02 · SubS07 · Вычислительный блок](02_Computing/README.ru.md)
- [03 · SubS01 · Тяга](03_Propulsion/README.ru.md)
- [04 · M1 · Сквозное управление](04_Core_Integration/README.ru.md)
- [05 · SubS05 · Камеры и данные](05_Vision/README.ru.md)
- [06 · SubS04 · Периферия](06_Peripherals/README.ru.md)
- [07 · SubS03 · Навигация и M2](07_Navigation/README.ru.md)
- [08 · Логика инспекции](08_Robot_Logic/README.ru.md)
- [09 · SubS02 · Автономное питание и M3](09_Autonomous_Power/README.ru.md)
- [10 · Комплексные испытания](10_System_Validation/README.ru.md)

Для каждого блока: Overview → Detailed Design → Implementation Design → согласование → реализация → проверка. Использовать Stage BOM и checklist главы 18, действующие [реестры](../docs/registers/) и замеры нагрузки Pi и планшета до и после интеграции. Код размещать по главе 19.D.
