# InspektoCrawler «Yorik» — YORIK-A

> **Статус реализации (28.12.2026):** логическое ядро, диагностический захват CAM01/архив TEST, общий сохраняемый пресет, стендовое питание Pi и Network Admission приняты в заявленных границах. Проверенный исходный код `2cc1be7` (Data Registry 10, Command Registry 7); локальный адрес `yorik-a.local` установлен, владелец подтвердил работу. [Единый аудит и план дальнейшей разработки ПО](docs/Build_Development/EngineeringAudit.md) · [Web handover](web/Developing.md). Mission, полный M1/движение, несколько камер, боевой архив/экспорт и остальное оборудование не квалифицированы; Safari preview, периодическая потеря связи с несколькими терминалами и разрешение hostname в Windows остаются открытыми и отложены владельцем; S01.A — существующая ограниченная системная диагностика проверена; дополнительные Watchdogs по S01.B отложены; S01.C: LIVE Logger активирован, исправление жизненного цикла Ownership проверено на Pi в изолированном тесте; Events у Inspector виден на скриншотах владельца. Релиз UTC прошёл приёмку на Pi; Safety/Computing приняты владельцем на Pi; проверка восстановления Logger при отказе ещё предстоит. [Logger handover](logger/Developing.md).
>
> **Дополнение 31.12.2026:** функциональное ручное управление Motion (Registry 11) и физическая коррекция Slide приняты; Core KISS (SDH/Web) квалифицирован, установлен и принят владельцем в проверенных границах. [Тяга](docs/Build_Development/03_Propulsion/Developing.md) · [Вычислительный блок](docs/Build_Development/02_Computing/Developing.md). Далее: проверка оборудования и ОС для YAS, затем интерфейс оператора. Полный M1/движение, фактический захват CAM01 (сейчас DEVICE_NOT_FOUND) и общие квалификационные испытания остаются открытыми.

[English](README.md) · Русский

> Мобильная роботизированная платформа для инспекции внутренних полостей лопастей ветрогенераторов.

## 1. Назначение

YORIK-A предназначен для дистанционной и автоматизированной инспекции внутренних поверхностей лопастей: визуального обследования, детальной фотосъёмки, пространственного сканирования, локализации и сохранения инспекционных данных. DJI RoboMaster S1 сохраняет штатную тягу; Raspberry Pi 5 координирует движение, обработку и запись, ESP32-S3 управляет освещением и передаёт периферийную и батарейную телеметрию. Локальный Web HMI не требует интернета.

## 2. Архитектура

| Подсистема | Конфигурация |
|---|---|
| Propulsion | DJI RoboMaster S1, четыре M3508I; четыре профиля сменных колёс, Mecanum/Skid Steering, пассивные ролики |
| Computing | Raspberry Pi 5 8 GB, Active Cooler, NVMe 1 TB, recovery microSD |
| Vision | Четыре CM3 с AF (2 CSI + 2 Pi Zero 2 W); CAM05 IADIY UVC с оптическим зумом, PTZ 5 V |
| Lighting | 8 зон CCT; MID/FAR фиксированной CCT, только яркость |
| Navigation | Livox Mid-360L, IMU, одометрия; ROS 2 изолирован в Navigation container |
| Operator | Локальный Web HMI, эксклюзивный lease, iPad mini 5 / Galaxy Tab Active |
| Power | Полная гальваническая развязка DJI/AUX; YBMS 2× Makita LXT 18 V, автономная защита и hot swap |
| Data | NVMe, SQLite, оригиналы CAM01–CAM05/TABLET, manifest, проверяемый единый экспорт |
| Diagnostics | SDH, SSM и System Status; данные с признаком достоверности, N/A для неподдерживаемых полей |

```mermaid
flowchart TD
  HMI[Operator Terminal / Web HMI] <-->|Wi-Fi| PI[Raspberry Pi 5]
  PI --- SSD[NVMe 1 TB]
  PI <-->|Isolated CAN| DJI[DJI Motion Controller]
  DJI --> MOT[4 BLDC / ESC]
  DB[DJI Battery] --> DJI
  PI <-->|CSI x2 / USB2 x2| CAM[CAM01–04]
  PI <-->|UVC USB2 link| PTZCAM[CAM05]
  PI <-->|UART| PTZ[5 V PTZ]
  PI <-->|Ethernet| NAV[Livox Mid-360L]
  PI <-->|USB3| HUB[USB3 Hub / GbE / SSD / Wi-Fi B]
  PI <-->|UART| ESP[ESP32-S3]
  ESP -->|16 PWM| INS[8 CCT zones]
  ESP -->|2–4 PWM| SEARCH[MID / FAR]
  ESP <-->|UART| YB[YBMS diagnostic MCU]
  MB[2 Makita LXT] --> PDB[YBMS / AUX distribution]
  PDB -.-> PI & CAM & PTZCAM & PTZ & NAV & HUB & ESP & INS & SEARCH
  ES[NC E-STOP] --> PI
```

Схема функциональная, не монтажная. Земли DJI и AUX не объединяются; сигнал CAN пересекает изолирующий барьер. Кнопка E-STOP подключена только к Pi и инициирует программный STOP; независимый запрет тяги не предусмотрен. Штатное выключение через HUD или штатную кнопку Pi; HALTED не означает снятие AUX.

## 3. Режимы и проектные ориентиры

MANUAL — непосредственное дистанционное управление. AUTO — автоматизированные движение, остановки, фотосъёмка и возврат при подтверждённых возможностях навигации. AF перед каждым инспекционным кадром обязателен. Цели, не измерения: до 25 мин на типовую инспекцию, не менее 85 м связи, ошибка локализации 1 м на 100 м (допустимая 2 м на 100 м), не менее 1 ч автономной работы AUX. Скорость, безопасная реакция тяги, точность, автономность и совместимость оборудования проверяются при интеграции. До проверки реакции DJI при потере Pi/CAN и условий извлечения движение только на защищённом стенде.

Принципы: KISS, модульность, ремонтопригодность, локальная работа, целостность данных, изоляция отказов и диагностика. Граница программного модуля не обязательно является отдельным процессом. Robot Logic описана в главе 21 (проект для ревью).

## 4. Основной функционал и принципы проектирования

| Функция | Назначение |
|---|---|
| Mobility | Перемещение внутри лопасти |
| Manual Control | Дистанционное управление оператором |
| Automatic Inspection | Автоматизированное движение, остановки, съёмка и возврат |
| Live Video | Передача видео оператору в реальном времени |
| Photo Inspection | Детальная фотосъёмка поверхностей с автофокусом перед каждым инспекционным снимком |
| Spatial Mapping | Пространственное сканирование внутренней полости |
| Localization | Определение положения и ориентации по LiDAR, IMU и одометрии |
| Inspection Lighting | Независимое управление зонами инспекционного освещения |
| Data Recording | Локальное сохранение оригиналов снимков, видео при включённой записи, метаданных и телеметрии |
| System Diagnostics | Мониторинг состояния оборудования |
| Power Management | Энергоснабжение и горячая замена аккумуляторов |
| Safety Management | Обработка отказов и аварийных ситуаций в пределах подтверждённых возможностей |

| Принцип | Содержание |
|---|---|
| KISS | Наиболее простая реализация, достаточная для требований |
| Modularity | Независимые функциональные подсистемы с определёнными интерфейсами |
| Serviceability | Удобная диагностика, обслуживание и замена компонентов |
| Reliability | Предсказуемое поведение оборудования и программного обеспечения |
| Local Operation | Полноценная работа без интернета |
| Platform Independence | Web HMI с совместимых планшетов и компьютеров |
| Observability | Доступность диагностических данных подсистем |
| Scalability | Возможность расширения функционала без переработки всей платформы |
| Data Integrity | Сохранение оригинальных инспекционных материалов и связанных метаданных |
| Fault Isolation | Локализация отказов и ограничение их влияния на другие подсистемы |
| Hardware Reusability | Повторное использование разработанных подсистем в других проектах |

В AUTO оператор сохраняет доступ к курсовому обзору и оборудованию. Движение вдоль поверхности, остановки по расстоянию или времени и возврат при сужении прохода — целевой замысел. Переход к ручному управлению для детальной инспекции и последующее продолжение прерванной миссии должны поддерживаться через безопасные переходы; точный порядок определяется в Robot Logic. Возобновление движения требует явной авторизации, не происходит автоматически после отказа или перезапуска.

## 5. Документация

- [Design Development](docs/Design_Development/README.ru.md) — концептуальные разработки и исследовательские предложения, не утверждённые требования.
- [Build Development](docs/Build_Development/README.ru.md) — детальное проектирование, ход реализации и испытания.
- [Web Operator HUD](web/Developing.md) — журнал разработки и точка продолжения Web-подсистемы.
- [История разработки](docs/ENGINEERING_HISTORY.md) · [Инструкции проекта (AGENTS.md)](docs/AGENTS.md) · [Учёт ресурсов](docs/YouRick_A_PROJECT_RESOURCES.xlsx). Перед работой изучать инструкции проекта.

Основная техническая документация EN/RU организована по подсистемам:

| Глава | Русская версия | English |
|---|---|---|
| 01 — Chassis | [RU](docs/ru/01_Chassis.md) | [EN](docs/en/01_Chassis.md) |
| 02 — Main Computer | [RU](docs/ru/02_Main_Computer.md) | [EN](docs/en/02_Main_Computer.md) |
| 03 — Storage | [RU](docs/ru/03_Storage.md) | [EN](docs/en/03_Storage.md) |
| 04 — Communication Buses | [RU](docs/ru/04_Communication_Buses.md) | [EN](docs/en/04_Communication_Buses.md) |
| 05 — Inspection Cameras | [RU](docs/ru/05_Inspection_Cameras.md) | [EN](docs/en/05_Inspection_Cameras.md) |
| 06 — Course & Zoom Camera | [RU](docs/ru/06_Course_and_Zoom_Camera.md) | [EN](docs/en/06_Course_and_Zoom_Camera.md) |
| 07 — Pan-Tilt | [RU](docs/ru/07_Pan_Tilt.md) | [EN](docs/en/07_Pan_Tilt.md) |
| 08 — Inspection Lighting | [RU](docs/ru/08_Inspection_Lighting.md) | [EN](docs/en/08_Inspection_Lighting.md) |
| 09 — LiDAR | [RU](docs/ru/09_LiDAR.md) | [EN](docs/en/09_LiDAR.md) |
| 10 — IMU & Odometry | [RU](docs/ru/10_IMU_and_Odometry.md) | [EN](docs/en/10_IMU_and_Odometry.md) |
| 11 — Wireless Communication | [RU](docs/ru/11_Wireless_Communication.md) | [EN](docs/en/11_Wireless_Communication.md) |
| 12 — Operator Terminal | [RU](docs/ru/12_Operator_Terminal.md) | [EN](docs/en/12_Operator_Terminal.md) |
| 13 — Peripheral Controller | [RU](docs/ru/13_Peripheral_Controller.md) | [EN](docs/en/13_Peripheral_Controller.md) |
| 14 — Power System | [RU](docs/ru/14_Power_System.md) | [EN](docs/en/14_Power_System.md) |
| 15 — Battery Management System | [RU](docs/ru/15_Battery_Management_System.md) | [EN](docs/en/15_Battery_Management_System.md) |
| 16 — Safety & Diagnostics | [RU](docs/ru/16_Safety_and_Diagnostics.md) | [EN](docs/en/16_Safety_and_Diagnostics.md) |
| 17 — Audio System | [RU](docs/ru/17_Audio_System.md) | [EN](docs/en/17_Audio_System.md) |
| 18 — System Integration | [RU](docs/ru/18_System_Integration.md) | [EN](docs/en/18_System_Integration.md) |
| 19 — Software Architecture | [RU](docs/ru/19_Software_Architecture.md) | [EN](docs/en/19_Software_Architecture.md) |
| 20 — Operator HUD | [RU](docs/ru/20_Operator_HUD.md) | [EN](docs/en/20_Operator_HUD.md) |
| 20A — Inspection Setup | [RU](docs/ru/20A_Inspection_Setup.md) | [EN](docs/en/20A_Inspection_Setup.md) |
| 20B — System Status | [RU](docs/ru/20B_System_Status.md) | [EN](docs/en/20B_System_Status.md) |
| 20C — Startup & Connection | [RU](docs/ru/20C_Startup_Connection.md) | [EN](docs/en/20C_Startup_Connection.md) |
| 20D — Inspection Archive | [RU](docs/ru/20D_Inspection_Archive.md) | [EN](docs/en/20D_Inspection_Archive.md) |
| 20E — Settings | [RU](docs/ru/20E_Settings.md) | [EN](docs/en/20E_Settings.md) |
| 20F — Developer Console | [RU](docs/ru/20F_Developer_Console.md) | [EN](docs/en/20F_Developer_Console.md) |
| 20G — Main HUD | [RU](docs/ru/20G_Main_HUD.md) | [EN](docs/en/20G_Main_HUD.md) |
| 20H — Detailed Inspection | [RU](docs/ru/20H_Detailed_Inspection.md) | [EN](docs/en/20H_Detailed_Inspection.md) |
| 20I — Media Viewer | [RU](docs/ru/20I_Media_Viewer.md) | [EN](docs/en/20I_Media_Viewer.md) |
| 20J — Lighting Control | [RU](docs/ru/20J_Lighting_Control.md) | [EN](docs/en/20J_Lighting_Control.md) |
| 21 — Robot Logic | [RU](docs/ru/21_Robot_Logic.md) | [EN](docs/en/21_Robot_Logic.md) |

## 6. Общие ресурсы

[BOM](docs/registers/BOM.csv) · [Power Budget](docs/registers/Power_Budget.csv) · [Resource Map](docs/registers/Resource_Map.csv) · [Technical references](docs/references/README.md).

Реестры ведутся только на английском. 32 исходных SVG находятся в `docs/assets/`. [Глава 21 — Robot Logic](docs/ru/21_Robot_Logic.md) — проект для ревью.

