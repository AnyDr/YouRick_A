# 20B — System Status (HUD-05) & Navigation

> **Статус реализации (24.12.2026):** существующий код — единственный источник истины о поведении Preview. [Актуальный checkpoint](../../web/Developing.md). Ниже — проектные требования к полной системе, не доказательство реализации или квалификации.


Утверждённое детальное проектирование: [HUD-05](../Build_Development/01_Operator_HUD/SystemStatus.ru.md). Макет подробной диагностики: [SVG](../Build_Development/01_Operator_HUD/HUD-05_Parameter_Details.svg).

Русский · [English](../en/20B_System_Status.md)

> YORIK-A · Rev. 1.0 · Диагностика, выбор профиля колёс и общая навигация Operator HUD. Все значения на SVG являются демонстрационными; макеты не подтверждают наличие аппаратной телеметрии.



## Актуальный визуальный референс

> **Визуальная реализация · 0.1.11-dev · 21.12.2026.** Скриншоты iPad предоставлены владельцем. TEST fixtures не являются измерениями робота или разрешением управления. Значения LIVE · OS относятся к моменту снимка. Скриншоты не подтверждают работоспособность оборудования, управления, транспорта, хранения или safety. Прежние SVG ниже — исторические проектные референсы, не актуальные скриншоты.

![Overview](../assets/HUD/Screenshots/IMG_2264.png)

![Power — AUX](../assets/HUD/Screenshots/IMG_2265.png)

![Power — traction / terminal](../assets/HUD/Screenshots/IMG_2266.png)

![Computing](../assets/HUD/Screenshots/IMG_2267.png)

![Computing — services](../assets/HUD/Screenshots/IMG_2268.png)

![Motion](../assets/HUD/Screenshots/IMG_2269.png)

![Motion — controller](../assets/HUD/Screenshots/IMG_2270.png)

![Vision](../assets/HUD/Screenshots/IMG_2271.png)

![Vision — capture](../assets/HUD/Screenshots/IMG_2272.png)

![Navigation](../assets/HUD/Screenshots/IMG_2273.png)

![Peripherals](../assets/HUD/Screenshots/IMG_2274.png)

![Peripherals — lighting](../assets/HUD/Screenshots/IMG_2275.png)

![Network](../assets/HUD/Screenshots/IMG_2276.png)

![Events](../assets/HUD/Screenshots/IMG_2277.png)

**Граница реализации:** Девять вкладок; принятые границы Core, Computing/Network и диагностики CAM01 см. в актуальном Web handover. Events History у Inspector читает LIVE Logger; Active Only использует текущее состояние SSM, целевой релиз UTC прошёл приёмку (см. Logger handover). Observer не имеет доступа. Расширенные RTC/SMART, диагностика/Data Explorer, wheel transaction, ACK/export и данные Remote battery ещё не реализованы.

Детальные согласованные требования и открытые контракты: [SystemStatus](../Build_Development/01_Operator_HUD/SystemStatus.ru.md).

## 20B.1. Общая навигация

[SVG · Navigation Drawer](../assets/20B_HUD_assets/20B_11_Navigation_Drawer.svg)

React SPA использует общую оболочку AppShell, StatusTray, NavigationDrawer, ScreenManager, OverlayManager и shared state. Переход между страницами не перезагружает приложение и не требует пересоздания WebSocket. Источник фактических данных — SDH; команды через Web Backend и SCH. В базовой реализации достаточно состояния текущего экрана и истории переходов, отдельная библиотека маршрутизации не обязательна. Контекст миссии и состояние соединения принадлежат общей оболочке, не отдельному экрану.

| Элемент | Действие / изменение |
|---|---|
| Уровень доступа | Слева от меню при его наличии показывать подтверждённую роль OBSERVER / INSPECTOR / DEVELOPER (Inspector — UI имя Operator). Обновлять при смене роли. Права Developer сами по себе не подтверждают наличие Control Lease. |
| Menu (три полосы справа в Status Tray) | Открывает правую полупрозрачную выдвижную панель шириной около трети экрана; при открытии иконка меняется на × |
| Main HUD | Возврат к FPV |
| Lighting Control | HUD-09, полноэкранное управление инспекционным и поисковым светом по §20.C.8 |
| Inspection Setup | Регистрация/выбор объекта |
| System Status | Диагностика, по умолчанию Overview |
| Inspection Archive | Архив и выгрузка |
| Settings | Настройки |
| Developer Console | Всегда виден, заблокирован до авторизации; нажатие открывает PIN, успех открывает Console. |
| Logout | Завершение сессии, владелец безопасно освобождает Lease; возврат HUD-00 |
| Power (Preview) | Restart/Shutdown изолированного Pi; синхронизированный Inspector/Developer с действующим Lease; полный halt §19.L не реализован |
| Help | Простая локальная инструкция оператора; без отдельного приложения |
| Back | Предыдущая страница/контекст; закрытие верхнего overlay прежде перехода |
| Home | Непосредственно Main HUD |
| Текущий пункт меню | Подсвечен; не меняет режим программы |
| Status Tray | Safety открывает активные Events, карточки устройств ведут к их вкладкам. Пункт меню System Status открывает Overview |
| Вкладки | Меняют содержимое одной страницы, выделение активной вкладки |

HUD-00 открывается при запуске/восстановлении, отсутствует в меню. HUD-03 открывается через INSPECT, HUD-04 через CAPTURE, просмотр фото HUD-01 или Archive Inspections/Files; закрытие возвращает в вызывающее представление. Видимость трея в Media Viewer определяется §20.F. Всплывающие окна параметров не отдельные страницы; HUD-09 — самостоятельный экран. Не использовать свайп по рабочему экрану для навигации. Сторона, ширина, прозрачность, порядок пунктов и оформление меню настраиваются в пределах допустимого; доступ к Main HUD и критическим функциям не скрывается.

Меню и внутренняя навигация сбрасывают ручные жесты и обнуляют MAN. Переход не выдаёт STOP программы. Разрешённый AUTO продолжается на допустимых вспомогательных экранах при сохранении контроля и рабочих условий. Перекрытые элементы неактивны. Сохранять контекст без повтора заданий. Ненужное видео клиента можно приостановить без прерывания съёмки. При выходе запросить подтверждение сброса черновика или отмены незавершённой операции, дождаться результата и завершить защищённые записи.

Mission Control Bar появляется под треем только на вспомогательных экранах в RUN/PAUSE с исключением для полноэкранного фото (§20.F). Смещать содержимое только при показе панели. Сохранять доступ к PAUSE/FINISH. Каждую страницу проверять с тестовыми состояниями сборки без выдачи прав управления.

При сворачивании приложения управляющего терминала, его блокировке или потере управления остановку обеспечивает робот с резервированием через watchdog. Активная программа переходит в PAUSE, иначе IDLE. Неподвижность и удержание подтверждаются отдельно. Потеря данных не подтверждает остановку, возврат связи не запускает движение. Независимая защита тяги рассматривается в §§16/19.

## 20B.2. Диагностическая оболочка

System Status — один экран с девятью вкладками Overview, Power, Computing, Motion, Vision, Navigation, Peripherals, Network, Events. Общий верхний Status Tray, Back, Home, Menu. Тёмный читаемый фон, прокрутка содержимого, активная вкладка выделена голубым. Operator и Observer видят разрешённые базовые живые данные. Подробные Parameter Table, TimeSeriesChart и Data Explorer только в UI Developer; компактные пассивные графики могут сохраняться. Сохраняются действующие ограничения Backend на чтение по ролям; Events недоступен Observer. Действующие проверки команд сохраняются. Auto-refresh без Refresh. Преимущественно read-only; ограниченные исключения — авторизованная транзакция Wheel Profile и авторизованная диагностическая Test Capture для Inspector/Developer. Подтверждение прочтения события и экспорт не снимают защиту.

### 20B.3. Overview

[SVG · Overview](../assets/20B_HUD_assets/20B_01_Overview.svg)

| Элемент | Функция |
|---|---|
| SSM overall | NORMAL/NOTICE зелёный, WARNING/DEGRADED жёлтый, CRITICAL красный; UNKNOWN/OFFLINE серый при отсутствии достоверного статуса SSM |
| Active warning | Причина, функциональное влияние, View event → Events с фильтром |
| Propulsion | 4 мотора, готовность → Motion |
| Autonomous Power | A/B, резервирование → Power |
| Computing | CPU, температура, доступная RAM → Computing |
| Storage | Заполнение реальных разделов и статус записи → Computing |
| Vision | Камеры и доступность → Vision |
| Navigation | LiDAR, IMU, одометрия → Navigation |
| Peripherals | ESP32, PTZ, свет → Peripherals |
| YAS Audio | Аудиосервис и статус → Peripherals |
| Network | Качество связи/RTT → Network |
| Operation Permissions | MANUAL/AUTO/INSPECT/PTZ/LIGHT/EXPORT; разрешение, ограничение, запрет или неизвестно, по нажатию причина ограничения; не переключатель разрешения |
| E-STOP / Control owner | Состояние NC-входа Pi и текущий владелец lease; не доказательство независимой остановки |
| Uptime / Data age | Время работы и возраст актуального снимка |

### 20B.4. Power

[SVG · Power](../assets/20B_HUD_assets/20B_02_Power.svg)

Основной блок Power содержит четыре отдельно обозначенные батареи: Makita A и B (AUX/YBMS), DJI (тяговая) и Remote (терминал оператора). Ниже — объединённая диагностика управления и распределения питания YBMS/YPS; шины без датчиков не являются отдельными измеряемыми системами. Не объединять остатки энергии независимых доменов. Developer может открыть все доступные параметры, включая историю числовых измерений. Индикация заряда в трее и Power: зелёный при валидных 40–100%, оранжевый при 20–<40%, красный при 0–<20%, серый при отсутствующих, невалидных или устаревших LIVE-данных. TEST-значения не подтверждают фактический заряд.

| Устройство | Полный перечень целевых данных |
|---|---|
| Makita A/B | Presence, Slot ID, ROM ID/serial, model, nominal Ah, cycle count, Health Raw/Charge Raw, SoC/SoH только при валидированном алгоритме, terminal V, pack V, signed current A, power W, consumed energy Wh, internal °C, C1…C5 V, max cell imbalance mV, overload/overdischarge counters, Protect+ fault/available signals, diagnostic status, timestamp/validity/errors |
| YBMS | Channel A/B available/discharging, diagnostic MCU, link, protection events, hot-swap readiness, estimated runtime при достоверной модели |
| YPS | VBAT, 5.1 V Pi, 5 V peripheral, 12 V; actual voltage/current/temperature/protection/undervoltage only if measured, total source current and power |
| DJI | SoC, voltage V, current A, temperature °C, protection/diagnostic data, CAN and controller readiness if exposed |

P=V×I (W), Wh интегрируется по времени в часах; суммарная мощность источников не равна точно мощности на выходе YBMS. Напряжение одной батареи не подменяет измерение VBAT. Слот и идентификатор батареи различаются, при замене история не смешивается. Hot-swap READY/NOT READY/UNKNOWN определяется по квалифицированным критериям доступности оставшегося источника под нагрузкой, не по наличию двух батарей. Отсутствие диагностического обмена не означает отсутствие батареи. Шины без датчиков показывают только номинал с явной пометкой либо N/A, не выдуманное измерение.

### 20B.5. Computing

[SVG · Computing](../assets/20B_HUD_assets/20B_03_Computing.svg)

| Группа | Параметры |
|---|---|
| Raspberry Pi 5 | Общий CPU и per-core %, frequency MHz, CPU °C, thermal throttling, undervoltage/current and historical flags, RAM used/available MB/GB, swap MB, cooler RPM, uptime, OS/kernel/build/Git revision, last reboot reason при наличии, system clock validity |
| NVMe | System/data partition total/free/used GB/%; mount; filesystem state; temperature °C; SMART health, percentage used, data read/written GB/TB, media errors, unsafe shutdowns, write rate MB/s, queue, latency ms, last successful save timestamp, pending export count/GB |
| Service Monitor | Состояние, версия, uptime, heartbeat age, CPU/RAM, threads, restart count, queues, timeouts, last error каждого фактического сервиса/процесса; нормализация CPU должна быть явно определена |
| SDH | Messages/s, bytes/s, publishers/subscribers, stale datasets, validation errors |
| SCH | Received/authorized/rejected/timeout commands, queue lengths, active operations, latency and applied status |
| SSM | Safety events, functional inhibits, state validity |
| SRM | Applied resource profile, CPU/RAM limits, pressure/throttling |
| Data Explorer (Developer UI) | Поиск по Data ID/названию/источнику; value, units, owner, timestamp, age, validity, schema revision. Только чтение, никаких произвольных команд |

Подробные графики и раскрытие параметров сервисов доступны после Developer Authorization. Дата/время, RTC, достоверность и источник синхронизации. Отдельная индикация реальной ёмкости системного и data-раздела. Не считать низкий процент RAM либо отсутствие ошибок SMART гарантией здоровья. Не отображать логические сервисы как независимые процессы, если фактическая реализация объединена.

Состав ёмкости системной файловой системы: занято — приглушённый красный, зарезервировано/недоступно — приглушённый жёлтый, доступно — приглушённый зелёный; числа и подписи сохраняются. Это состав ёмкости, а не уровни severity или резерв RAM.

### 20B.6. Motion

**Реализованная вкладка Motion:** только штатный DJI Mecanum; четыре RPM/направления по энкодерам, поддерживаемые реальные ESC, скорость, IMU и Motion status из Registry 11, недоступные поля обозначены явно. Под схемой шасси кнопка Reset Fault: зелёная No faults, красная Reset, серая недоступность и анимация ожидания; допуск авторизованного запроса не подтверждает сброс ошибки. Состояние кнопки определяется текущим native fault и готовностью транспорта/STOP. Выбор альтернативного профиля, ток/температура каждого мотора или фактический путь не являются квалифицированными LIVE-функциями.

[SVG · Motion](../assets/20B_HUD_assets/20B_04_Motion.svg)

Схема сверху с четырьмя колёсами FL/FR/RL/RR; каждое колесо открывает карточку двигателя. Направление корпуса и знак скоростей должны соответствовать реальной системе координат.

| Группа | Параметры |
|---|---|
| Motor/ESC FL FR RL RR | State, requested/actual RPM, direction, current A если подтверждена единица, temperature °C, encoder ticks/counts, speed error RPM, telemetry age ms, errors/timeouts |
| Kinematics | Applied wheel profile/revision, diameter mm, requested/actual vx/vy m/s, yaw rate °/s, Blade Station and Start Offset m, Travelled Distance if implemented, effective max speed m/s, lateral permission, motion watchdog |
| DJI MC / CAN | Controller readiness, nodes, bitrate, message rate, RX/TX errors, bus-off, timeouts, feedback age, stop request/ACK/result/actual stationary evidence |

#### Wheel Profile — контекстный селектор

[SVG · Wheel Profile](../assets/20B_HUD_assets/20B_10_Wheel_Profile.svg)

Активный профиль виден постоянно. Change profile раскрывает выпадающий список с хорошо узнаваемой миниатюрой каждого установленного в каталог типа колёс, названием и поддерживаемыми осями. Четыре физических профиля: DJI Mecanum, goBILDA GripForce Mecanum, GripForce Gecko и All-Terrain. Две кинематические модели Mecanum и Skid Steering. В сохранённом SVG показаны две иллюстративные категории, а не исчерпывающий список комплектов. Миниатюры в исходном SVG условные; реальные изображения комплектов используются при реализации UI после выбора механики; исходный макет сохранён. Дополнительные типы добавляются данными профиля, без изменения компонента. Cancel не меняет ничего; Apply подтверждает физическую замену. При незавершённой программе, движении, отсутствии прав либо невалидной конфигурации Apply запрещён. После остановки и проверки ожидаемой ревизии запрос через SCH/Config Manager, Motion Service применяет проверенный профиль диаметра, кинематики и одометрии; только подтверждённая активная ревизия отображается в HUD и сохраняется. При ошибке — прежний подтверждённый профиль или блокировка движения до reconciliation, не смешивать параметры. Для conventional Slide скрыт на HUD-02/03, lateral запрещён в SCH и исполнительном уровне. Старая одометрия/метаданные не пересчитываются. Изменение требует новой привязки при необходимости. Оператор подтверждает соответствие физического комплекта; HUD не заявляет автоматическое распознавание колеса. Диаметры, коэффициенты и допустимые скорости берутся из валидированных hardware/calibration profiles. Настройки Motion в HUD-07 ведут сюда, второго независимого селектора нет.

### 20B.7. Vision

[SVG · Vision](../assets/20B_HUD_assets/20B_05_Vision.svg)

| Группа | Параметры |
|---|---|
| CAM01/02 | Pi 5 CSI, Camera Module 3 |
| CAM03/04 | Pi Zero 2 W по USB gadget Ethernet, Camera Module 3 |
| CAM05 | IADIY UVC, курс/PTZ; live stream and optical zoom |
| Каждая камера | ID/model/link, availability, capture state (idle/focusing/capturing/error), AF mode/result, lens position if supported, resolution px, exposure µs/ms, analogue/digital gain, white balance/gains, last capture duration ms, counts and failed captures, last saved Frame ID, transfer/save result, capture timestamp, validity/age; CAM05 actual optical zoom if supported, FPS and stream age |
| Каждый Pi Zero | Heartbeat, CPU %, °C, RAM MB, temporary storage MB, spool/pending count, transfer MB/s, retries, last transfer timestamp, service state, time sync validity/offset if measured |
| Capture statistics | Expected/accepted/saved/failed/missing slots, last cycle duration, pending transfer; distinguished from test captures |

Один компактный интерактивный горизонтальный ряд: CAM05 (курс/PTZ) слева, CAM01–04 (инспекция) справа, с визуальным разделением и утверждёнными цветами доступности. Нажатие на камеру открывает окно выбранного источника (только Photo и Close); живое видео при наличии, иначе явный статус источника. Photo использует иконку Main HUD, но не команду панорамы. Единый компактный формат параметров пяти камер с размещением на одном экране планшета в штатной ориентации. Расширенные параметры доступны Developer. Каждая тестовая фотография и актуальные метаданные сохраняются через общий Storage в отдельной диагностической TEST-папке вне архива и статистики миссии. CAM05 остаётся единственным источником видео Main HUD. Не запускать пять непрерывных диагностических потоков. AF ready, сохранение и наличие камеры — разные признаки. Не обещать доступность UVC AF/result/optical zoom readback до проверки.

Уточнение владельца, 27.12.2026: объединить неизменные аппаратные сведения/возможности и наблюдаемую диагностику в одну выровненную карточку каждой камеры, отдельно от версионированного пресета съёмки в панели селекции камер. Выбор сразу отправляет изменение конфигурации через SCH, без второго подтверждения. Configuration Manager (§19.K, IDLE_ONLY) сохраняет одну общую активную ревизию на Pi/NVMe; Vision подтверждает применимость, SDH передаёт подтверждённый выбор по изменению с начальной синхронизацией и freshness. Отсутствующая или некорректная сохранённая ревизия не подменяется настройкой браузера. Три постоянных версионированных рецепта: Auto (L05, автоматический WB при фиксированных выдержке/gain), Fast (L09, одиночный кадр при референсном 4500 K) и Quality (L09B, референс RAW-обработки при 6500 K); Fast — при первичном вводе в эксплуатацию. Названия обозначают назначение, а не измеренный выигрыш в скорости или разрешении; все три исходно используют одиночный кадр с выдержкой 50 мс, для каждого нужна эксплуатационная приёмка. Назначение диагностического материала TEST не зависит от рецепта. При допуске съёмки фиксируются подтверждённые ID и ревизия рецепта; не переносить автоматически исторические BENCH-идентичности и не выдавать заданные параметры за измеренные. Блок результатов можно закрыть без удаления медиа. В диагностическую селекцию входят все пять камер, включая CAM05, независимо от последующего состава панорамы Mission. Одна команда фиксирует набор; отдельные допуск/результат каждой камеры, без неявного исключения или повтора. Измерять монотонное время терминала от команды Photo до первого коррелированного подтверждения durable Storage commit по каждой камере и по полному набору; ошибки/неизвестный результат не считать сохранением, время Viewer исключить. Это диагностический TEST, а не панорама Mission, склейка или гарантия синхронного затвора.

Test Capture разрешена Inspector или Developer с действующим Control Ownership через SCH с применимыми ограничениями SSM; Observer не снимает. Приоритет у инспекции, TEST исключён из статистики Mission. По умолчанию выбрана открытая камера. При масштабировании — компактный выбор камер и Select All по принципу Lighting Control, отдельно от цветов доступности; один источник видео и только Photo/Close как кнопки действий. Один запрос фиксирует набор камер; недоступные камеры не исключаются молча, автоматического повтора экспозиции нет. Результат по каждой камере и общий ID запроса; фактическая параллельность требует проверки, синхронность экспозиции не предполагается.

### 20B.8. Navigation

[SVG · Navigation](../assets/20B_HUD_assets/20B_06_Navigation.svg)

| Группа | Параметры |
|---|---|
| Livox Mid-360L | Link, point rate pts/s, update Hz, age ms, invalid points/lost packets count/%, temperature if available, front/left/right/rear clearance m только в достоверно наблюдаемых направлениях, obstacle state, processing latency ms, SDK/driver version |
| IMU LiDAR и DJI MC | Отдельные acceleration XYZ m/s², angular velocity XYZ °/s, derived roll/pitch/yaw ° where valid, update Hz, calibration, age, validity/source |
| Localization / odometry | Pose XYZ m / orientation °, longitudinal distance m, velocity, localization validity/uncertainty, active source, frame/reference, discrepancy between estimates |
| Navigation Processing | ROS container/native service, applied resource profile, CPU/RAM, calculation frequency, latency, errors |

Clearance diagram отображает известные направления, неизвестный сектор не считается свободным. Искусственный горизонт использует валидную оценку ориентации, не необработанные ускорения. Нет обязательного 3D-визуализатора; инструменты ROS/SDK применяются отдельно при разработке. Данные и геометрия требуют фактической квалификации.

### 20B.9. Peripherals

[SVG · Peripherals](../assets/20B_HUD_assets/20B_07_Peripherals.svg)

| Группа | Параметры |
|---|---|
| ESP32-S3 | Firmware, UART link, uptime, core 0/1 load %, chip temperature °C (не ambient), internal SRAM/PSRAM, min free heap/largest block KB, stack high-water bytes (единица подтверждается SDK), watchdog, reset reason, UART RX/TX bytes/s, CRC/frame errors, queue count/capacity, PWM status |
| Inspection Light Z1…Z8 | Requested/applied brightness %, CCT K, WW/CW duty %, driver state if available, measured current/temp only if instrumented |
| PTZ MID / FAR | Две логические группы фиксированной CCT, on/off, requested/applied brightness %, driver state/current/temp if available |
| STS3032-C036 PAN/TILT | Axis/ID, target/actual angle °, error °, rate °/s, voltage V, current/load with supported units, temperature °C, mechanical limits °, link, positioning errors |
| YAS | Audio service/device, library integrity, volume %, mute, playback status, queue depth, dropped events, errors, last played event |

Read-only схема повторяет HUD-09: перед Z1–4, зад Z5–8, пары Z1/Z5–Z4/Z8; зоны расширены в SVG, финальные размеры при реализации. Developer может раскрыть детали зоны/серво. PWM и CCT являются применёнными setpoints/расчётными величинами, не измеренной световой отдачей; отсутствие акустической обратной связи не позволяет подтвердить физический звук. Управление светом остаётся в рабочих окнах, не дублируется в диагностике.

### 20B.10. Network

[SVG · Network](../assets/20B_HUD_assets/20B_08_Network.svg)

| Группа | Параметры |
|---|---|
| Wireless | SSID, adapter, IP, band/channel/width, RSSI dBm, normalized link quality %, negotiated PHY rate Mbps vs actual throughput, packet loss if measured |
| Application connection | WebSocket, RTT ms, heartbeat age, command latency, telemetry age, reconnect count, message drops, video age/FPS/bitrate, lease state, control owner/session ID, clients |
| Internal interfaces | DJI CAN, ESP32 UART, PTZ UART, Pi Zero 01/02 USB Ethernet, Livox Ethernet, YBMS host interface; link/rate/errors/age if supported; click opens related diagnostics |
| Terminal | Device/browser/version, HUD build, viewport, profile, supported features, battery only if browser exposes it |

Процент качества и цвет в Status Tray получают один показатель из подтверждённого источника с валидированным преобразованием RSSI/quality; не трактовать 100% как гарантию надёжной связи. Internet не нужен. Wi-Fi AP и сервисная выгрузка не объединяют изолированные сети без согласованного решения.

Лимиты подключений: 1 Operator, 3 Observer, 1 Developer; идентификаторы сессий в UI Developer.

Network Profile — read-only LIVE строка в External · Wi-Fi для Observer, Inspector и Developer. Подтверждённые Development/Office синие, Standalone зелёный, ожидающий подтверждения переход/recovery жёлтый, недоступное или устаревшее значение серое. Использовать текущую группу Network State; менять профиль только в Developer Console. Без учётных данных и идентификаторов транзакций в общей телеметрии.

### 20B.11. Events

[SVG · Events](../assets/20B_HUD_assets/20B_09_Events.svg)

Метка UTC необязательна, фиксируется источником в момент наблюдения; отображать календарное время в локальной зоне терминала, а записи без UTC явно обозначать временем от загрузки. Не подставлять время последующей доставки вместо отсутствующей UTC. Порядок истории — ledger sequence; фильтры по периоду исключают записи без UTC. Monotonic time источника отделено от календарного.

Журнал прикладных событий, а не весь stdout Linux. Фильтры: source/subsystem, severity, time interval, active/history/acknowledged, поиск по тексту/ID. Карточка события раскрывается; Copy/Export формирует отфильтрованный диагностический файл, без секретов. Автообновление сохраняет позицию просмотра; активные критические события доступны с Overview.

Поля: Event ID, source/device, timestamp, severity (NORMAL/NOTICE/WARNING/DEGRADED/CRITICAL где применимо), description, parameter/value/unit, threshold, functional impact, requested system reaction, confirmed result, active/resolved/acknowledged, occurrence count. Подтверждение прочтения не удаляет запись, не устраняет неисправность и не снимает latch. Отсутствие результата защитного действия отображается как unknown/pending, не successful.

Новые первыми; Safety открывает Active Only, не перезаписывая обычные фильтры. Группировать повторы одной причины с первым/последним временем и количеством, не скрывать независимые критические события. Показывать количество новых без смещения прокрутки. Без Clear Log. Исключить критические и аварийные события из группового ACK. Observer не имеет доступа к Events, включая чтение, ACK, Copy и Export. Backend проверяет роль Inspector/Developer для доступа к событиям. Индикация описана в §20.

## 20B.12. Общие правила отображения и реализации

| Элемент | Функция / состояние |
|---|---|
| Card / status dot | Выбор устройства или вкладки; green normal/notice, yellow warning/degraded, red critical, grey unknown/offline, blue selection |
| Parameter row | Value + units, timestamp/source/details; подробный график только Developer при наличии истории |
| VALID | Актуальное значение |
| STALE | Последнее значение с явной отметкой и возрастом; не использовать как текущее |
| SIGNAL LOST | Потеря связи, серый и текст |
| UNAVAILABLE / UNSUPPORTED | — / N/A |
| INVALID / UNINITIALIZED | Invalid / Waiting for data |
| Progress bar | CPU/RAM/storage/battery, only valid quantities |
| Time Series Chart | 60 s / 5 min / 15 min / 1 h, min/avg/max, unit and time axis; actual retained samples, point inspection, same-unit comparable signals, gaps marked; no invented history |
| Close / Back / Home | Закрыть детали, предыдущая страница, Main HUD |
| Export | Диагностический файл через штатный Logger/Storage; не управляет аппаратурой |

Общий набор переиспользуемых компонентов DeviceCard, ParameterTable, StatusIndicator, BatteryWidget, ProgressBar, TimeSeriesChart, EventList, DeviceSchematic, DataExplorer. Data Registry позволяет формировать стандартные строки и фильтровать по доступности. История — существующий Logger/Storage с ограниченной retention; отдельной БД HUD нет. Частоты обновления выбираются по физическому сигналу и нагрузке; не перегружать управление. Перечни — целевая спецификация интерфейса, неподдерживаемые возможности не требуют покупки датчика только ради заполнения поля. Аппаратные ограничения, доступность протоколов DJI/Makita/STS3032-C036/UVC, сенсоры шин, точные пороги, частоты и глубина истории квалифицируются по соответствующим главам при интеграции. Не вводить новые safety predicates на стороне браузера.

Связанные документы: [20 — Operator HUD](20_Operator_HUD.md), [20A — Inspection Setup](20A_Inspection_Setup.md), главы 14–19. Механизмы остановки/восстановления, идентификация профилей и схема API определяются соответствующими владельцами подсистем; макеты не являются работоспособным HUD.

Дополнение навигации: Developer Console, Logout и Shutdown Robot внизу меню. Без роли/меню на чистых представлениях без трея/меню. Роль и Lease независимы; прежний Inspector после подтверждённого перехвата получает CONTROL OVERRIDDEN, постоянный статус перехвата и живое видео. См. [настройки](../Build_Development/01_Operator_HUD/Settings.ru.md) и §20C.

[Mission Lifecycle](../Build_Development/01_Operator_HUD/MissionLifecycle.ru.md) — итоговая логика D02.B имеет приоритет.

**Наблюдения по скриншотам:** Network сообщает iPad, viewport 1024 × 736 CSS px, пять touch points и один HTTP request 36 ms; это не command/video latency и не тест multitouch. Computing в момент снимка: 0% load, 48.5 °C, 2309 RPM, RAM 0.95/7.87 GiB. Перед интерпретацией 1% filesystem проверить определение показателя с учётом free/total и reserved blocks.
