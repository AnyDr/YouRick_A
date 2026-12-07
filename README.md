# InspektoCrawler «Yorik» — YORIK-A

> Ревизия 0.1 · 2026-12-07 · Предзакупочная документация. Не инструкция по сборке. APPROVED = решение пользователя; VERIFIED = подтверждение конкретным доказательством. Непроверенные номиналы не считать гарантированными.

## Назначение
Учебно-экспериментальная мобильная платформа для фотоинспекции внутренней полости лопасти ветрогенератора. Движение по доступной внутренней поверхности, независимый курсовой обзор, распределённая инспекционная съёмка с автофокусом, локальная запись оригиналов и метаданных, пространственная навигация. Работа без интернета. Цель: воспроизводимая, ремонтопригодная архитектура, а не окончательно квалифицированное промышленное изделие.

## Функциональные требования
- MANUAL и AUTO, возможность безопасного перехода между режимами.
- AUTO: движение вдоль поверхности, остановки по расстоянию/времени, съёмка, возврат при сужении прохода; конкретные алгоритмы OPEN.
- Оператор управляет курс-камерой и наблюдает состояние робота; независимая связь и исключительное владение управлением.
- Локализация по LiDAR, IMU, одометрии; целевой ориентир ошибки 1 м/100 м, допустимый ориентир 2 м/100 м (раннее обсуждение, испытания OPEN).
- Максимум 25 минут на типовой проход по сообщению пользователя; аварийный запас и возвращение требуют отдельного бюджета.

## Архитектурная граница
APPROVED: текущий YORIK-A использует DJI RoboMaster S1 с сохранением штатной тяги. Ранее утверждённые goBILDA Strafer 7.0 / 4×5203 / RoboClaw относятся к более ранней архитектурной линии, не добавлять в текущий BOM. Возможность возвращения к ней не равна текущему решению.

```mermaid
flowchart TD
  T[Web HMI] <-->|Wi-Fi| P[Pi 5 / NVMe]
  P <-->|Isolated CAN| D[DJI Motion Controller]
  D --> M[4 motors / ESC]
  B1[DJI battery] --> D
  P <-->|Ethernet| L[Livox]
  P <-->|CSI / USB| C[Cameras]
  P <-->|UART| S[Pan-Tilt]
  P <-->|Interface OPEN| E[ESP32-S3]
  E --> F[Lighting / sensors]
  B2[Aux batteries / Hot-Swap OPEN] --> W[Power distribution]
  W --> P & L & C & S & E & F
```

## Документы
- [01_Mobility.md](01_Mobility.md)
- [02_Main_Computer.md](02_Main_Computer.md)
- [03_Storage.md](03_Storage.md)
- [04_Communication_Buses.md](04_Communication_Buses.md)
- [05_Inspection_Cameras.md](05_Inspection_Cameras.md)
- [06_Course_and_Zoom_Camera.md](06_Course_and_Zoom_Camera.md)
- [07_Pan_Tilt.md](07_Pan_Tilt.md)
- [08_Inspection_Lighting.md](08_Inspection_Lighting.md)
- [09_LiDAR.md](09_LiDAR.md)
- [10_IMU_and_Odometry.md](10_IMU_and_Odometry.md)
- [11_Wireless_Communication.md](11_Wireless_Communication.md)
- [12_Operator_Terminal.md](12_Operator_Terminal.md)
- [13_Peripheral_Controller.md](13_Peripheral_Controller.md)
- [14_Power_System.md](14_Power_System.md)
- [15_Mechanical_Integration.md](15_Mechanical_Integration.md)
- [16_Safety_and_Diagnostics.md](16_Safety_and_Diagnostics.md)
- [17_System_Integration.md](17_System_Integration.md)
- [18_Software_Architecture.md](18_Software_Architecture.md)
- [19_Robot_Logic.md](19_Robot_Logic.md)
