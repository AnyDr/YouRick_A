# Communication Buses

> Ревизия 0.1 · 2026-12-07 · Предзакупочная документация. Не инструкция по сборке. APPROVED = решение пользователя; VERIFIED = подтверждение конкретным доказательством. Непроверенные номиналы не считать гарантированными.

| Связь | Интерфейс | Статус |
|---|---|---|
| Pi ↔ DJI | Изолированный CAN | APPROVED |
| Pi ↔ Livox | Gigabit Ethernet | APPROVED как выделенный порт |
| Pi ↔ 2 локальные камеры | CSI | CANDIDATE mapping |
| Pi ↔ 2 Zero 2 W | USB 2.0 gadget Ethernet | CANDIDATE mapping |
| Pi ↔ курс/zoom | USB UVC | CANDIDATE, проверить модель |
| Pi ↔ ST3215 adapter | UART | APPROVED |
| Pi ↔ ESP32-S3 | OPEN | OPEN |
| Pi ↔ NVMe | PCIe | APPROVED |

CAN-модуль: Waveshare 2-CH CAN FD HAT (MCP2518FD) ранее кандидат; выбор между 1- и 2-канальным отложен в позднем обсуждении. Не считать покупку утверждённой. Проверить SPI, IRQ, GPIO, termination, classic CAN compatibility, разъёмы DJI, питание и изоляцию.

Ранний ориентир Mode A двухканального HAT — 10 GPIO; точная карта pinmux зависит от ревизии. UART и I2C не назначены окончательно. Не использовать один GPIO для нескольких функций. Составить таблицу pin-by-pin после выбора платы. Без USB-хабов/внутреннего Ethernet switch в текущей концепции камер; проверить питание USB VBUS и back-powering.
