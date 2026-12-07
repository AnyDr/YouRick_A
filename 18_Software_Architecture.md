# Software Architecture and References

> Ревизия 0.1 · 2026-12-07 · Предзакупочная документация. Не инструкция по сборке. APPROVED = решение пользователя; VERIFIED = подтверждение конкретным доказательством. Непроверенные номиналы не считать гарантированными.

| ПО / референс | Назначение | Статус |
|---|---|---|
| robomaster_can_controller | Pi ↔ DJI CAN | APPROVED reference, URL/version OPEN |
| Ubuntu 24.04 ARM64 + ROS 2 Jazzy | Main OS / robotics middleware | CANDIDATE |
| Raspberry Pi OS 64-bit | Альтернативный OS | Ранее обсуждался |
| libcamera / Picamera2 | CM3 capture/autofocus | Технологический путь; версии OPEN |
| Livox ROS 2 driver | LiDAR | Точная версия/модель OPEN |
| OpenAMRobot UI / Vizanti | Web HMI reference | CANDIDATE |
| Fully Kiosk Browser | Android kiosk | CANDIDATE |
| ESP32 SDK | Peripheral firmware | OPEN |

Обязательная локальная Web HMI, независимая от терминала. Низкоуровневый транспорт, state machine, data pipeline, API, middleware topics, commands, watchdog, logs, storage schema и version pinning ещё не разработаны. Не придумывать ссылки на GitHub репозитории без проверки.

Предлагаемое функциональное разделение: device drivers → hardware abstraction → state/command arbitration → navigation/capture → recording → Web HMI. Точные процессы, язык и ROS graph согласовать. Список источников пополнять только проверенными URL/commit/tag и лицензиями.
