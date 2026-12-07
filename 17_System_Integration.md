# System Integration — BOM / Conflicts / Verification

> Ревизия 0.1 · 2026-12-07 · Предзакупочная документация. Не инструкция по сборке. APPROVED = решение пользователя; VERIFIED = подтверждение конкретным доказательством. Непроверенные номиналы не считать гарантированными.

## Предварительный BOM (не заказ)
| Компонент | Количество | Статус |
|---|---:|---|
| DJI RoboMaster S1 с штатной тягой | 1 | APPROVED, имеется |
| DJI Intelligent Battery | 7 | Имеются по сообщению пользователя |
| Pi 5 8 GB + Active Cooler | 1+1 | APPROVED |
| 27 W PSU для стенда | 1 | APPROVED |
| Pimoroni PIM699 + NVMe 1 TB | 1+1 | APPROVED, SSD model OPEN |
| Camera Module 3 | 4 | APPROVED |
| Pi Zero 2 W | 2 | Поздняя гибридная конфигурация |
| IADIY ZCM8M30M33QX10 | 1? | Требует восстановления подтверждения |
| ST3215 12 V | 2 | APPROVED |
| Bus Servo Adapter A | 1 | APPROVED |
| Livox Mid-360L | 1 | APPROVED, точный паспорт OPEN |
| ESP32-S3-WROOM-1-N16R8 DevKit | 2 | APPROVED, board variant OPEN |
| Breakout винтовой / безвинтовой | 1+1 | APPROVED, модели OPEN |
| EKM014 | 4 | Текущая конфигурация; topology CONFLICT |
| COB 12 V | 1.92 м ориентир | CANDIDATE |
| iPad mini 5 | 1 | Имеется/APPROVED |
| Galaxy Tab Active | 1 | APPROVED platform, model DEFERRED |
| ALFA AWUS036AXM | 1 | Plan B |
| CAN HAT, DC/DC, АКБ, PDB, front lighting | TBD | OPEN |

## Блокирующие вопросы
- C01: батарейная архитектура 18 V vs ранее согласованная 36→24 V.
- C02: EKM014 low-side vs предпочтение пользователя, CCT vs single-color.
- C03: Livox Mid-360L vs паспорт MID-360, проверить точную модель.
- C04: курс-камера vs zoom-камера, точное число и USB mapping.
- C05: CAN HAT 1/2-channel, pinmux UART/SPI, CAN library/version.
- C06: power budget не включает все дополнительные световые модули.
- C07: точный historical index YORIK-A 001–015 и далее восстановлен не полностью; не перенумеровывать исторические решения.
- C08: независимый power controller и схема Hot-Swap.

## Gate до закупки
Полный BOM с артикулами и даташитами; pin/interface map; электрическая и механическая совместимость; power budget включая пики и derating; safety/system logic; test plan; согласование конфликтов. Только после этого утверждать закупку.

Порядок испытаний: питание/защита → Pi/NVMe → CAN на безопасном стенде → камеры → освещение/сервоприводы → LiDAR → связь/HMI → интеграция → испытания движения/возврата/отказов.
