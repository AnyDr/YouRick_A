# 19 — Software Architecture

> YORIK-A · Rev. 0.1 · 08.12.2026 · Контрольная точка архитектурного проектирования. **19.A–19.F APPROVED**, 19.G **PROPOSED** (ожидает согласования). APPROVED означает принятое архитектурное решение, не подтверждение сборкой или испытаниями. VERIFIED здесь не присваивается ни одной непроверенной интеграции. Не является инструкцией по эксплуатации или готовой спецификацией безопасности.

## 1. Назначение, границы и терминология

Программная платформа YORIK-A обеспечивает ручное и впоследствии автоматизированное управление мобильной платформой для инспекции внутренних поверхностей лопасти, управление светом и камерами, сбор и хранение телеметрии и полноразмерных оригиналов, диагностику и независимый от терминала локальный Web HUD. Сшивка инспекционных изображений выполняется вне робота. Детальная логика миссии не утверждается этим документом.

Основной вычислитель — Raspberry Pi 5 8 GB с Active Cooler и NVMe SSD 1 TB, microSD для recovery. DJI RoboMaster S1 сохраняет штатные Motion Controller, тяговые двигатели и батарею; ESP32-S3 управляет периферией, два Pi Zero 2 W обслуживают удалённые CM3. ROS 2 не является общей инфраструктурой робота.

| Термин | Ответственность |
|---|---|
| SDH — System Data Hub | Единый каталог и актуальное фактическое состояние |
| SCH — System Command Hub | Единый программный арбитр и авторизация команд |
| SSM — System Safety Monitor | Оценка неисправностей, ограничения и защитные запросы |
| SRM — System Resource Manager | Контроль и распределение вычислительных ресурсов |
| YCL — YORIK Communication Library | Обмен сообщениями и общие контракты |
| HAL — Hardware Abstraction Layer | Абстракция конкретного оборудования |
| Robot Logic | План и последовательность действий миссии |
| YAS | Аудиосистема, локальные звуковые уведомления |
| YPS / YBMS | Питание и аккумуляторный модуль |

**Нормативное название SCH заменяет прежние System State Hub / State Hub / Command Arbiter в отношении единого программного арбитра.** Старые документы не изменены настоящим файлом. SSH означает Secure Shell. Наличие отдельного логического модуля не требует отдельного процесса Linux.

```mermaid
flowchart TD
  HUD[Operator HUD] <-->|Web API / video separately| WEB[Web Backend]
  WEB -->|Requests| SCH[System Command Hub]
  LOGIC[Robot Logic] --> SCH
  SSM[System Safety Monitor] -->|Restrictions / protective requests| SCH
  SCH -->|Authorized commands| DEV[Device Services / HAL]
  DEV -->|Applied state / telemetry| SDH[System Data Hub]
  SCH -->|Authorized targets / results| SDH
  SDH --> WEB
  SDH --> LOGIC
  SDH --> SSM
  SDH --> SRM[System Resource Manager]
  SDH --> HIST[Logger / YAS]
  DEV <--> NAV[SubS03 isolated navigation]
  DEV <--> OS[Raspberry Pi OS / Linux drivers]
  OS <--> HW[Hardware]
  PROT[Independent protection / local watchdog] -->|Protective action| HW
```

Штатные действия идут через SCH, фактическое состояние публикует его владелец через SDH. Локальные watchdog и независимые аппаратные защиты имеют право выполнить защитное действие без ожидания хабов. SSM на Pi не является независимой сертифицированной системой безопасности. Реальная аппаратная независимость остановки тяги ещё OPEN. См. [16_Safety_and_Diagnostics.md](16_Safety_and_Diagnostics.md).

## 19.A — Operating System (APPROVED)

| Параметр | Решение |
|---|---|
| ОС главного компьютера | Raspberry Pi OS Full 64-bit, Debian Trixie как выбранная базовая линия |
| Рабочий стол | Доступен для разработки, обслуживания и графической диагностики |
| Разработка | Windows + VS Code Remote SSH; локальные HDMI/клавиатура/мышь при необходимости; VNC как возможный вспомогательный вариант |
| Рабочие сервисы | Запуск через systemd, независимо от пользовательского входа и GUI |
| Эксплуатация | Возможен boot в CLI без переустановки после измерений, не обязательный headless-only режим |
| Основное хранилище | NVMe 1 TB, ОС и данные; recovery на microSD |
| Камерные узлы | Независимые Raspberry Pi OS / Picamera2 окружения на Pi Zero 2 W; точный образ и пакетные версии OPEN |
| Сеть | Локальная работа без обязательного интернета; AP Pi 5, резервный внешний адаптер согласно аппаратной архитектуре |

Выбор Full обусловлен удобством разработки, поддержкой камерного стека Raspberry Pi и наличием стандартных Linux-интерфейсов. ROS 2 не определяет выбор основной ОС. Ubuntu Desktop с нативным ROS ранее рассматривалась, но не выбрана. Не вводить обязательную контейнеризацию нативных сервисов.

Квалификация: boot NVMe/recovery, Active Cooler, CAN/SocketCAN, два CSI и AF, UVC, USB gadget, GPIO/UART, ALSA/audio overlay, Wi-Fi AP, shutdown, одновременная нагрузка и восстановление. Совместимость конкретных плат, overlays, версий kernel/libcamera и физические результаты OPEN. Версии образов и пакетов фиксируются после испытаний; обновления контролируемые.

## 19.B — Navigation Architecture (APPROVED)

### B.1. Зависимости и границы

Ни одному выбранному аппаратному компоненту ROS 2 не нужен для принципиального доступа на уровне соответствующего протокола или SDK. Это не утверждение, что вся аппаратура уже проверена. DJI использует SocketCAN и известный прикладной протокол, ESP32 — собственный UART-протокол, камеры — libcamera/Picamera2/V4L2, PTZ — последовательный протокол, питание — собственные интерфейсы, LiDAR — Livox SDK2. Польза ROS 2 сосредоточена в SubS03: готовые инструменты, алгоритмы локализации, sensor fusion, навигации и визуализации. ROS сам по себе не вычисляет позу и не гарантирует обнаружение препятствий.

| Приоритет | Реализация |
|---|---|
| Plan A | Isolated ROS Navigation: Docker, Ubuntu 24.04 ARM64 userspace, ROS 2 Jazzy LTS, Livox ROS Driver 2 и выбранные алгоритмы |
| Plan B | Native Navigation: Livox SDK2 + PCL/Eigen; независимые алгоритмы по необходимости |
| Вариант расширения | Больше вычислительных ресурсов той же реализации по результатам измерений; не отдельный обязательный стек |

Кандидаты Plan B: KISS-ICP, small_gicp, FAST-LIO CXX. Nav2, TF2, RViz2, rosbag2 и PlotJuggler — инструменты/кандидаты в ROS-окружении, не обязательные зависимости. Точный алгоритм выбирается по требованиям и результатам работы внутри лопасти; однородная геометрия может ухудшить продольную локализацию, колесная одометрия подвержена проскальзыванию. Высокодетальная 3D-карта не требуется в базовой версии.

### B.2. Потоки данных

```mermaid
flowchart LR
 L[Livox Mid-360L] -->|Ethernet UDP / host kernel| N[Navigation container / SDK2 / ROS algorithms]
 C[Odometry / DJI IMU / approved geometry] -->|YCL adapter| N
 N -->|Compact navigation snapshot| D[SDH]
 N -->|Motion request| S[SCH]
 N -->|Optional bounded diagnostic stream| V[Debug / storage / visualization]
```

Livox — выбранный Mid-360L, номинально 100 000 points/s. Прямой вход UDP в SubS03 без ретрансляции через SDH/SCH. Plan A предусматривает host networking для упрощения UDP; фактическая сеть, адреса, discovery, DDS и доступы проверяются. Host networking разделяет сетевое пространство хоста, в том числе потенциальный SocketCAN; не считать это изоляцией прав доступа. До эксплуатации проверить и обеспечить невозможность неавторизованной передачи на тяговый интерфейс, минимальные права, запрет privileged и доступа к Docker socket для навигации; конкретная техническая схема OPEN.

| Канал | Содержание |
|---|---|
| Navigation Input | LiDAR points / IMU, внутри SubS03 |
| Navigation Context | Одометрия, DJI IMU, профиль колес, геометрия, согласованная конфигурация |
| Navigation Output | Clearance, pose, orientation, velocity, quality, timestamps, validity, health; запрос движения только SCH |
| Navigation Debug | Отдельный ограниченный поток облаков, карт, диагностики по необходимости |

Контейнер не управляет тягой напрямую. SCH и SDH не зависят от ROS API. Смена Plan A/B не меняет внешний контракт. Размеры сообщений иллюстративно: 100 000 × 32 B = 3,2 MB/s программных точек; 256 B × 20 Hz = 5,12 kB/s телеметрии. Это оценка, не измерение UDP и не установленный формат.

### B.3. Ресурсы, SRM и нагрузка

Pi 5 имеет 4 физических CPU-ядра. Фиксированное выделение одного ядра не утверждено. На этапе SubS03 (предпоследний) собрать реальный профиль нагрузки уже интегрированных систем, затем выбрать affinity, CPU budget, RAM, очереди. При необходимости использовать Docker cpuset/cpus/shares, systemd/cgroups и штатный планировщик. Допустимо динамическое изменение разрешенного набора CPU и бюджета после испытаний; ротация ядер ради износа не требуется. Shared cache/RAM/thermal budget не изолированы. Жесткая квота может вызвать throttling и ухудшение latency. CPU affinity контейнера не резервирует ядро исключительно за ним и не ограничивает автоматически сетевые IRQ.

Пример (не рабочая конфигурация): `cpuset: "1-3"`, `cpus: 1.0` дает суммарный бюджет примерно одного ядра в разрешенном наборе, а не выделенное ядро. Начать со статического измеренного профиля, не с динамической автоматики.

SRM — утвержденный общесистемный модуль, не замена Linux scheduler. Мониторит CPU по ядрам, per-service CPU, RAM, температуру, частоты, throttling, очереди/латентность; поддерживает проверенные профили ресурсов и управляемое ограничение некритичных потоков. Профили-кандидаты: STANDBY, MANUAL, AUTO DRIVE, INSPECTION CAPTURE, DATA EXPORT, SERVICE, DEGRADED. Это не утвержденный список глобальных состояний робота. Динамические переходы — только при доказанной пользе, с гистерезисом, ограничениями частоты, безопасными пределами и журналом. SRM не отменяет запреты SSM и не разрешает движение.

Контроль SubS03: входные/обработанные points/s, UDP losses, очередь, p95/p99/max latency, возраст данных, качество локализации, CPU/RAM/thermal. Сначала ограничивать диагностический поток, не терять критичные измерения молча. При stale или signal lost — ограничения зависимых действий; при потере навигации запрет автономного движения. Нет новых точек ≠ нет препятствий.

Предварительный максимум скорости 0,8 m/s (не утвержденный безопасный лимит): при 10 Hz перемещение 80 mm, при 20 Hz 40 mm; 200 ms задержки = 160 mm до начала торможения. Частоты 10–20 Hz clearance, 5–10 Hz geometry/localization, 20 Hz output, 2–5 Hz debug — только кандидаты, определяются по полному времени реакции и тормозному пути. Не прореживать данные защиты без валидации минимального обнаруживаемого препятствия.

### B.4. Реестр решений SW01–SW12

| ID | APPROVED |
|---|---|
| SW01 | Raspberry Pi OS Full 64-bit |
| SW02 | ROS 2 только внутри SubS03 |
| SW03 | Isolated ROS Navigation — Plan A |
| SW04 | Native Navigation — Plan B |
| SW05 | Прямой вход LiDAR в SubS03 |
| SW06 | Стандартизированный выход навигации |
| SW07 | Распределение CPU по фактической нагрузке |
| SW08 | Возможность динамической настройки CPU affinity |
| SW09 | Отдельный ограниченный диагностический поток |
| SW10 | System Resource Manager |
| SW11 | Профили вычислительной нагрузки |
| SW12 | Ограничение CPU, RAM, очередей контейнера |

Идентификаторы рабочие. Проверка: сборка и совместимость SDK/driver с Mid-360L, реальные UDP/IMU, bridge, отказ контейнера, права доступа, нагрузка всей системы (сначала имитация, затем датчик), длительный thermal test, сравнение одного/нескольких CPU.

## 19.C — Native Middleware & YCL (APPROVED)

### C.1. Стек и контракты

| Решение | Применение |
|---|---|
| ZeroMQ | Основной middleware нативных программ |
| Unix Domain Sockets | Основной локальный транспорт ZeroMQ (`ipc://`) |
| Protocol Buffers | Внутренние типизированные версии сообщений |
| JSON | Web API, настройки, человекочитаемая диагностика |
| YCL | Общий слой коммуникации, не арбитр и не отдельная обязательная служба |
| Shared Memory | Только обоснованные локальные высокоскоростные межпроцессные потоки |

Пакеты-кандидаты установки: libzmq3-dev, cppzmq-dev, python3-zmq, protobuf-compiler и соответствующие runtime. Проверить на выбранном образе и в контейнере; не смешивать C++ ABI разных дистрибутивов, совместимость на уровне схем/протокола. Внешние узлы Pi Zero — USB Ethernet, не IPC/SHM через компьютеры. Сетевая транспортная схема и протоколы MCU согласуются отдельно.

YCL стандартизирует API сообщений, сериализацию, валидацию форматов, идентификацию, таймауты, bounded queues, heartbeat, reconnect, статистику, версионирование. Идентификатор источника в payload не является аутентификацией; права соединений проверяются. Не дает разрешений на физические действия.

| Канал | Семантика |
|---|---|
| CMD | Запрос действий в SCH |
| EXEC | Авторизованные команды владельцу ресурса |
| STATE | Latest valid snapshots / обновления |
| EVENT | Системные события и контролируемая регистрация критичных событий |
| CONFIG | Версионируемая конфигурация и подтверждение применения |
| HEALTH | Heartbeat и диагностика |

Отдельный приоритетный программный аварийный путь не зависит от заполненности обычной очереди. Не путать с независимой аппаратной защитой. PUB/SUB для телеметрии; ROUTER/DEALER и REQ/REP — кандидаты для запросов/ответов. ZeroMQ не гарантирует каждую доставку PUB/SUB; требуется полный снимок при подключении, последовательности, resync, контролируемая потеря/переполнение. Доставка/ACK приема не означает исполнение. Защитное состояние должно быть устойчивым, не одноразовым сообщением. При отказе SCH локальные исполнительные узлы реагируют безопасно согласно проверенным watchdog.

### C.2. Shared Memory и большие данные

| Поток | Политика |
|---|---|
| Облака LiDAR | Внутри SubS03; сначала штатный ROS transport/intra-process, SHM если обосновано |
| Инспекционные фото | Нативные буферы; при обмене между процессами SHM возможно; непосредственная запись в файл допустима |
| Курсовое видео | Нативный pipeline, возможные GStreamer shmsink/shmsrc между локальными процессами, если нужно |
| NVMe | Файловая система Linux, не Shared Memory как транспорт на диск |
| Pi Zero / планшет | USB Ethernet / Wi-Fi сетевые протоколы, не Shared Memory между компьютерами |

Один владелец буфера, ограниченная память, синхронизация и срок жизни, целостность, актуальность, освобождение при отказе, независимость критичного управления от блокировок. Старые видеокадры допустимо отбросить; потерю инспекционного оригинала регистрировать как ошибку. Не делать SHM вторым общим middleware.

### C.3. Утвержденные пункты и тесты

Утверждены все 11 пунктов: ZeroMQ; Unix Domain Sockets; Protobuf; JSON; шесть каналов CMD/EXEC/STATE/EVENT/CONFIG/HEALTH; YCL; условный SHM; queues/timeouts/freshness; подтверждение фактического исполнения; отдельный приоритетный аварийный путь; ROS только внутри SubS03.

IPC01–13: обмен C++/Python; one producer/multiple readers; одновременные команды; аварийный приоритет; переполнение; медленный подписчик; перезапуск исполнителя; потеря SCH; snapshot resync; задержки под нагрузкой; контейнер/host bridge; устаревшие/повторные команды; неавторизованный источник. Конкретные лимиты, pattern каждого канала, стратегия надежных событий и wire contracts OPEN.

## 19.D — Programming Languages & Development Environment (APPROVED)

| Компонент | Язык / инструменты |
|---|---|
| SCH, SDH, SSM, SRM, YCL, Robot Logic | C++17 |
| Motion, Kinematics, Peripheral, YBMS, Navigation Adapter, System Monitor, YAS | C++17 |
| Camera Manager / Pi Zero nodes | Python + Picamera2 |
| Image Analysis, simulators, tools, export | Python; OpenCV/NumPy кандидаты |
| Web Backend | Python; FastAPI кандидат |
| ESP32-S3 firmware | C преимущественно, C++ при необходимости, ESP-IDF / FreeRTOS |
| YBMS MCU | C/C++ предполагается; конкретный MCU и SDK OPEN |
| Operator HUD | TypeScript, HTML, CSS, SVG; возможность собственного визуального редактора |

C++17 базовый стандарт, не жесткое ограничение для внешних библиотек. GCC/G++, CMake, Ninja, GDB, GoogleTest, clang-format, clang-tidy, ASan/UBSan/TSan в подходящих отдельных сборках; не обещать поддержку каждого sanitizer на каждой архитектуре без проверки. Debug / Sanitizer / Test / Release, CMake Presets, host/hardware/integration/regression tests. ESP-IDF version pinned при начале прошивки. Системные Picamera2/libcamera из согласованного окружения, Python venv с доступом к системным библиотекам при необходимости. Контролируемые версии SDK/компиляторов/runtime/зависимостей; лицензии и provenance фиксировать.

VS Code на Windows — единая IDE; Remote SSH для Pi 5 и Pi Zero (совместимость VS Code Server с выбранными образами проверить), сборка целевых Linux-бинарников на соответствующем окружении, ESP-IDF на Windows / USB, ROS сборка в контейнере. Отдельные окна по удаленным хостам. Графические инструменты: GDB/VS Code, Git Graph, RViz2, PlotJuggler, Wireshark, SavvyCAN (кандидат), Browser DevTools, GParted, System Monitor, Markdown/Mermaid. Не все обязаны работать на Pi одновременно; GUI не требуется для эксплуатационных сервисов.

HUD — собственное browser-based приложение с настраиваемыми элементами, размещением, размером, внешним видом и назначением зарегистрированных действий. React/Vue, GridStack.js, Lucide, ECharts, Three.js — кандидаты, не выбранные обязательные зависимости. Клиент не управляет оборудованием напрямую. Совместимость iPad mini 5 / Samsung Galaxy Tab Active / desktop browser проверяется в главе HUD.

### D.1. Git monorepo (предварительная структура)

```text
YORIK-A/
  docs/             # Architecture / requirements
  contracts/        # Protobuf / commands / state / events
  core/             # Main C++ application
  libraries/        # YCL / reusable modules
  services/         # Device and application services
  firmware/         # ESP32-S3 / YBMS
  camera_nodes/     # Pi Zero
  navigation/       # Docker / ROS / adapter
  web/              # Backend / HUD
  config/           # Versioned profiles
  tests/            # Unit / integration
  simulation/      # Mock / replay
  tools/            # Developer tools
  deployment/       # systemd / install / update
```

Один Git-репозиторий с независимыми сборками, общий каталог контрактов и генерация interfaces C++/Python из схем. Не хранить фото, видео, point clouds, большие logs и OS images в Git. Разделы/пути рабочие, точные версии и структура процессов OPEN.

Утверждены все 13 положений 19.D: C++17; Python; C/C++ ESP-IDF; TypeScript/HTML/CSS/SVG; визуальный редактор HUD; VS Code; Remote SSH; CMake/Ninja/GCC/GDB; monorepo; contracts; Debug/Sanitizer/Test/Release; графические инструменты; pinning версий.

## 19.E — Hardware Abstraction Layer & Device Services (APPROVED)

### E.1. Четыре уровня

| Уровень | Ответственность |
|---|---|
| OS Driver | Системный интерфейс к физическому оборудованию |
| Device Adapter | Протокол конкретного устройства, форматы, units, timing |
| HAL Interface | Стабильный контракт функций и результатов |
| Device Service | Lifecycle, readiness, authorized commands, telemetry, recovery |

Не разрабатывать kernel driver без необходимости. Не делать гигантский общий класс для всех устройств. Общий lifecycle и диагностика, специализированные интерфейсы для функций. Один владелец каждого управляемого ресурса; чтение сторонним наблюдателем допустимо, если безопасно. Штатные команды только через SCH, локальные защитные реакции независимы.

| Сервис (рабочие имена) | SubS | Интерфейс / реализация |
|---|---|---|
| Motion Service | 01 | SocketCAN/MCP251xFD, DJI adapter, C++ |
| Power Service | 02 | YPS control, interface OPEN, C++ |
| Battery Service | 02 | YBMS API / DroneCAN and diagnostic adapters, C++ |
| Navigation Service | 03 | Livox SDK2/ROS adapter, Ethernet/IPC |
| Peripheral Service | 04 | UART ESP32-S3, собственный протокол C++ / firmware |
| PTZ Service | 04 | UART / ST3215 / Waveshare SDK, C++ |
| Camera Service | 05 | CSI/libcamera/Picamera2 + 2 remote nodes, Python |
| Course Camera Service | 05 | UVC/V4L2 IADIY, language OPEN |
| Video Service | 05/06 | Separate pipeline, implementation OPEN |
| Operator Gateway | 06 | Web API / Wi-Fi, Python candidate |
| System Monitor | 07 | Linux thermal/hwmon/processes, C++ |
| Audio Service | 07/YAS | ALSA, C++ |
| Storage Service | 07 | NVMe/filesystem, language OPEN |
| Hardware Control Service | 07 | GPIO/Power interfaces, C++ |

14 логических модулей ≠ 14 процессов. Проверить реально доступные поля DJI/servo/YBMS; стандартный интерфейс не доказывает наличие конкретных измерений. Для POWER и E-STOP сохраняются особые независимые аппаратные пути согласно разделу 16.

### E.2. Hardware Capability Registry / Hardware Profile

Каждый адаптер описывает доступные функции и ограничения. Раздельно: Supported (физически поддерживается), Available (технически доступна сейчас), Permitted (SCH разрешает при текущих ограничениях). HUD отображает эти признаки, но SCH сам проверяет разрешения. Неподдерживаемая функция не имитирует успех.

Versioned Hardware Profile хранит конкретную аппаратную конфигурацию, ID адаптеров, геометрию, wheel profile, камеры, зоны света, интерфейсы. Пример YORIK-A: 4 CM3 (2 CSI + 2 remote), 8 CCT zones, DJI S1 adapter, isolated ROS navigation, ALSA mono. После физической замены колес оператор выбирает проверенный профиль через HUD, пересчитываются кинематика/одометрия/диаметр, lateral movement для не-Меканикум запрещен SCH и исполнительным контуром. Изменение профиля не должно происходить во время движения; конкретная транзакция согласования OPEN. Не предполагать неизменность логики безопасности при смене оборудования: повторная квалификация обязательна.

Единицы SI: m, m/s, rad/s, A, V, °C, s/ms/ns по контракту. Оси, знаки, coordinate frames и допустимые диапазоны определяются явно; команды не содержат аппаратно-зависимые CAN/PWM поля без нужды. Управляющий профиль и фактически примененный профиль различать.

### E.3. Lifecycle, diagnostics, identity, simulation

Lifecycle-кандидаты: UNINITIALIZED, INITIALIZING, READY, ACTIVE, DEGRADED, FAULT, SHUTTING_DOWN, OFFLINE. Это состояние устройства/сервиса, не глобальная state machine робота. Точные переходы OPEN. Общий контракт: Initialize, Identify, GetCapabilities, SelfTest, ApplyCommand, GetState, GetHealth, EnterSafeState, Recover, Shutdown — рабочие названия, не готовые API.

Общая диагностика: Device/Adapter ID, service/firmware version, lifecycle, connection, last update, validity, errors/timeouts/restarts, latency, restrictions. Специфические параметры каждой подсистемы публикуются если реально доступны. Неизвестное не заменяется нулем.

Стабильная идентификация: USB serial/VID/PID/topology, libcamera ID + CSI port, Pi Zero Node ID, CAN interface mapping, UART physical port/stable name, servo ID, Livox serial/network, SSD UUID/PARTUUID, ESP/YBMS device ID и protocol version. Не полагаться на случайный `/dev/video0`. Неизвестное исполнительное устройство не получает автоматического разрешения.

REAL / SIMULATED / REPLAY — режимы адаптеров; fault injection для проверки SSM, HUD, YAS, журналов и восстановления. Явная provenance; simulated/replay не считаются реальным доказательством безопасности физической тяги. Не смешивать тестовый контур с боевым без явной изоляции. Не каждый адаптер обязан реализовать все режимы.

Отказ/перезапуск: идентификация, проверка версии, получение фактического состояния, readiness, новые команды только после разрешения. Нет автоматического восстановления прежнего движения. Потеря камеры ограничивает съемку, потеря LiDAR — зависимую навигацию, потеря DJI — защитную реакцию; точная физическая возможность остановки OPEN. YAS failure не является причиной запрета тяги сам по себе.

### E.4. Принцип реализации

HAL развивается по порядку SubS01 → SubS07+YAS → SubS06 → SubS05 → SubS04 → SubS03 → SubS02. Не проектировать универсальные адаптеры ко всему возможному оборудованию до запуска первого двигателя. Все 15 пунктов 19.E утверждены: HAL, 4 уровня, штатные SDK, single owner, units, capabilities, 3 признака доступности, versioned profile, lifecycle, diagnostics, simulation/replay/fault injection, маркировка provenance, identity, recovery, staged implementation. Конкретные интерфейсы, процессы, форматы и безопасные переходы OPEN.

## 19.F — System Data Hub (SDH) (APPROVED)

### F.1. Назначение и структура

Самостоятельный сервис C++17, оперативное состояние в RAM. Единый ответственный производитель каждой группы данных, много потребителей. Не вычисляет кинематику, позу, качество изображения, безопасность или разрешения. Data Receiver → Registry/Validator → State Store → Snapshot Manager → Data Publisher. Получает измерения, результаты вычислений, device/system state, health, applied configuration, events. События отличаются от периодически публикуемого состояния. Активный fault не существует только в одном событии.

Data Registry: Data ID, namespace, owner, datatype, unit, update policy, freshness limit, validity semantics, access policy, schema version. Имена вроде `motion.velocity.x`, `navigation.clearance.front`, `system.cpu.temperature`, `safety.global.severity` — примеры. Источники независимых IMU и odometry разделяются; fused pose имеет собственного производителя. Нельзя молча подменять навигационную позу колесной одометрией, только явно обозначенный резервный режим с достоверностью.

| SubS | Предварительные группы данных |
|---|---|
| 01 Propulsion | Requested/authorized/applied/measured speed, motor telemetry, encoders, DJI battery, DJI IMU, odometry, CAN health, wheel profile |
| 02 Autonomous Power | Battery A/B V/I/SoC/temp, YBMS channels/protections, YPS rails при наличии, power budget, estimated runtime, hot-swap |
| 03 Navigation | Clearance, pose, orientation, velocity, localization quality, LiDAR/processing health, readiness |
| 04 Peripheral Systems | 8 CCT zones, WW/CW PWM, ESP32 health, PTZ position/servo health, PTZ lighting |
| 05 Inspection & Vision | Camera state/settings, AF, capture status, image quality/metadata, video health, storage result |
| 06 Operator Interface | Connection, session, control lease, network health, HUD profile |
| 07 Central Computing + YAS | CPU/RAM/thermal/fan/NVMe, process health, SSM/SRM/YAS, robot state, E-STOP/POWER inputs |

Не считать каждое поле физически доступным до проверки. Не заменять недоступное значение нулем. Источник состояния имеет собственное право записи; другие потребители только читают, SCH публикует только свои target/authorization fields.

### F.2. Snapshots и версии

Неизменяемые логически согласованные снимки, полностью сформировать и проверить до публикации. Внутренний механизм C++ синхронизации OPEN; межпроцессные snapshots самостоятельные Protobuf-сообщения. Device / Subsystem / Robot / Inspection Snapshots. Robot Snapshot не означает одновременное измерение всех физических величин; каждое поле/группа сохраняет собственную метку, validity и provenance. При необходимой синхронизации задать допустимый skew, не считать произвольное объединение синхронным.

| Тип | Владелец |
|---|---|
| Requested | Источник запроса |
| Authorized Target | SCH |
| Applied | Исполнитель |
| Measured | Ответственный источник обратной связи |

Например, подтвержденный PWM 75% не является измеренной световой мощностью. Последнее известное значение после потери связи не является текущим подтвержденным состоянием. Смена поколения производителя/SDH и sequence numbers позволяют выявлять перезапуски и пропуски; не переносить validity через перезапуск автоматически.

### F.3. Достоверность, время и SIGNAL LOST

| Статус | Семантика |
|---|---|
| VALID | Актуальные данные, прошли проверку |
| STALE | Превышен допустимый возраст |
| SIGNAL_LOST | Установлена потеря связи с источником |
| UNKNOWN | Фактическое состояние неизвестно |
| INVALID | Данные не прошли проверку |
| UNAVAILABLE | Параметр/функция недоступны |
| UNINITIALIZED | Первое измерение еще не получено |

Отдельно provenance REAL / SIMULATED / REPLAY. Внутренние признаки могут сосуществовать (например, потеря связи и stale last-known), точная схема OPEN. Срок актуальности проверяется автоматически по времени даже без новых сообщений; heartbeat связи не делает устаревшие измерения свежими. При потере связи операторский текст **SIGNAL LOST**, не STALE / UNKNOWN; индикация цветом пиктограммы в HUD обязательна, цвета/мигание/last-known display согласовать в разделе 20. Не смешивать статус отдельного устройства с глобальным GREEN/YELLOW/RED/GREY SSM (раздел 16).

Временные метки: Measurement Time, Receive Time, Publication Time, UTC для календарных журналов, monotonic для timeout/age на Pi 5. Не вычитать часы разных устройств без синхронизации; учитывать transport delay и uncertainty. `CLOCK_MONOTONIC` — базовый кандидат для интервалов на одном хосте; точные clock domain, epoch/session и clock sync OPEN. Системное изменение даты не влияет на таймауты. При неизвестном возрасте физического измерения не выдавать его за известный возраст с момента приема.

Inspection Snapshot привязан к фактическому получению изображения, не моменту окончания записи. Capture ID, Camera ID, capture time, robot pose/odometry, applied lighting, camera settings, validity, источники. Для привязки потребуются временная история/буферы либо согласованный capture context; способ, точность и политика неполных метаданных OPEN.

### F.4. Публикация и начальная синхронизация

| Данные | Частота-кандидат SDH, не спецификация |
|---|---|
| Motion/odometry | 20–50 Hz |
| Navigation | 10–20 Hz |
| PTZ position | 5–10 Hz |
| Lighting | По изменению + 1–10 Hz |
| Battery | 1–5 Hz |
| CPU/RAM/thermal | 1 Hz |
| Storage health | 0,1–0,2 Hz |

Получение, внутренний контроль, публикация SDH и refresh HUD могут иметь разные частоты. Критичные изменения немедленно публикуются и отдельно регистрируются; аварийный защитный путь не зависит от обычной периодической очереди. Числа не подтверждены датчиками или испытанием.

Snapshot Request + ZeroMQ PUB/SUB: subscribe → запрос полного снимка → snapshot с версией/поколением → применение более новых обновлений → обнаружение gap/смены поколения/просрочки → resync. Протокол должен учитывать сообщения, пришедшие во время синхронизации; не считать подписку мгновенной. Медленный подписчик не блокирует SDH; bounded queues, latest-state policy, регистрация drops. Для критических событий отдельная контролируемая доставка/регистрация; ACK и persistence policy OPEN.

### F.5. Разделение оперативного состояния и хранения

| Уровень | Место / владелец |
|---|---|
| Live State | RAM / SDH |
| Telemetry History | NVMe / Logger |
| Mission Data | NVMe / Storage Service |

Никаких оригиналов фото, видеокадров, полных облаков, архивов, команд и аварийных запросов через SDH. SDH не ждет дисковой записи; медленная запись отражается в диагностике. Файловая схема, history DB, retention и политика критичных событий обсуждаются позднее. Активный safety state и независимая остановка не зависят от журналирования.

### F.6. Отказ и мониторинг

Некорректный snapshot отклонить, отсутствие источника — invalid/stale/signal lost согласно фактам, перегрузка — ограничение некритичных потоков, restart SDH — запрос свежих snapshots. Не восстанавливать разрешения из сохраненной истории. Потеря SDH ограничивает зависимые операции; локальный watchdog Motion Service и аппаратная защита не должны ждать SDH. Внешний observer проверяет доступность самого SDH.

Диагностика: зарегистрированные группы, active publishers/subscribers, messages/s, kB/s, invalid/sequence gaps/stale/overflows, latency (µs/ms), snapshot generation time, RAM MB, uptime s, restarts. Отдельная метрика потерь критичных данных. Точные counters и thresholds OPEN.

SDH Data Explorer — утвержденный read-only графический инструмент просмотра Data ID, владельца, значения, единицы, возраста, validity, provenance. Search/filter, диагностика без создания индивидуального UI для каждого поля. Data Registry используется в визуальном редакторе HUD как каталог доступных источников. Право чтения не означает право записи.

### F.7. Статус решений

Все 17 пунктов 19.F утверждены с корректировками названия SCH и SIGNAL LOST: C++17 service; RAM; registry; single producer; immutable versioned snapshots; четыре типа snapshot; requested/authorized/applied/measured; freshness/validity; timestamps; индивидуальные частоты; snapshot request/PUB-SUB; три уровня хранения; исключение объемных потоков и команд; recovery; диагностика; Data Explorer; registry для HUD. Открыты схемы, лимиты, частоты, clock sync, durable event recording.

## 19.G — System Command Hub & Command Arbitration (PROPOSED)

> Новый блок для согласования. Ранее утвержденные инварианты (один программный арбитр, независимые защиты, авторизация, separate emergency path, подтверждение исполнения, no auto motion) сохраняются независимо от статуса новых предложений. Названия классов/параметры ниже рабочие, не готовый протокол или утвержденная Robot Logic.

### G.1. Назначение

SCH — единственная программная точка принятия/авторизации штатных управляющих команд. Предлагается самостоятельный C++17 логический сервис с единым владельцем изменяемого управляющего состояния. Robot Logic определяет желаемую последовательность миссии, SSM — защитные ограничения, SDH — актуальные факты, SCH — разрешенные target/commands, Device Service — исполнение и локальный watchdog. SCH не формирует аппаратные пакеты, не занимается вычислениями LiDAR/съемкой, не блокируется на дисковой записи или ожидании долгой операции. Независимые hardware/local protections не должны ждать SCH.

### G.2. Источники, полномочия и приоритет

| Источник | Допустимая область (кандидат) |
|---|---|
| Operator HUD / Web Backend | Действия авторизованного оператора |
| Robot Logic | Запросы выполнения миссии |
| Navigation | Предложения движения / остановки по результатам навигации |
| SSM | Защитные запреты, лимиты, emergency request |
| SRM | Запросы изменения профиля нагрузки |
| Power Management | Запрос контролируемого shutdown |
| Hardware Input | Программно доступные POWER/E-STOP события |
| Service Tools | Диагностика по разрешению сервисного режима |

Источник не выбирает произвольно свой приоритет; проверяются идентификация и права, текущий режим, lease, hardware capabilities, свежесть обязательных данных и активные ограничения. Оператор не может отменить SSM обычной командой. Навигация не имеет прямого доступа к тяге. E-STOP hardware/local reaction имеет приоритет вне SCH.

| Класс-кандидат | Назначение |
|---|---|
| P0 Emergency | Аварийный запрос, latched protective inhibit |
| P1 Protective | STOP, потеря связи, ограничения скорости |
| P2 Operational | Штатные команды, одинаковый ранг внутри класса |
| P3 Background | Некритичные экспорт/сервисные операции |

P0/P1 не ждут обычную FIFO и не зависят от её заполненности. Внутри P2 права по режиму/lease, конфликт ресурсов, очередность; не фиксированный приоритет каждого источника. STOP не должен сниматься следующей старой командой. Защита имеет приоритет и при перегрузке. Точная таблица classes/source permissions, preemption, deadlines и реакции OPEN; P3 не означает, что завершение критичной записи фото можно бросить.

### G.3. Типы команд и обработка

| Тип | Политика |
|---|---|
| Continuous motion setpoint | Latest valid value, sequence, short expiry, no replay after reconnect |
| Setpoint lighting/PTZ | Latest authorized target, coalescing только если допустимо контрактом |
| Discrete action (capture) | Bounded FIFO, unique operation ID; не объединять разные действия |
| Long operation (mission) | Async execution, progress/result, controlled cancellation |
| Configuration | Validate, apply, confirm, publish revision; согласование затронутых сервисов |
| STOP / emergency | Отдельный protective path, активное удерживаемое ограничение; не разовое PUB/SUB |

Обычная FIFO не блокирует поток арбитража при переполнении: reject/busy и диагностика. Команды проверяются при поступлении и непосредственно перед исполнением, в том числе действительность lease, эпохи и срок. Исполнители отвергают просроченные/отозванные полномочия и локально соблюдают защитные пределы. Не выдавать накопленные команды после reconnect. При отмене/таймауте не считать физическое действие отмененным без подтверждения. Точная механика приоритетного канала OPEN.

### G.4. Command Registry и интерфейс HUD

Аналог Data Registry для действий. Поля-кандидаты: Command ID, target, typed params/units/ranges, allowed sources/modes, required capabilities, preconditions, priority class, execution policy, timeout, confirmation policy, schema version. Рабочие примеры: motion.set_velocity, motion.stop, motion.set_wheel_profile, lighting.set_zone, camera.capture, ptz.set_position, mission.start, system.shutdown. Имена не готовый API.

Command Registry предоставляет разрешенный каталог действий визуальному HUD editor. Data Registry — каталог отображаемых параметров. У элемента HUD отдельные command binding и data binding, например кнопка света с фактическим PWM, а не с локальной переменной нажатия. Backend и SCH всегда проверяют права/типы/режим, UI не защитный контур. Ограничения на доступность критичных органов управления в редакторе обсуждаются в HUD.

### G.5. Lifecycle, ACK и фактическое исполнение

```mermaid
flowchart TD
  R[RECEIVED] --> V[VALIDATING]
  V -->|denied| RJ[REJECTED]
  V -->|allowed| A[AUTHORIZED]
  A --> D[DISPATCHED]
  D --> X[EXECUTING]
  X --> C[COMPLETED]
  D --> T[TIMEOUT / outcome uncertain]
  X --> T
  X --> F[FAILED]
  X --> K[CANCELLED after confirmation]
```

Received/authorized/dispatched/accepted не равны выполнено. Completion по контракту: applied output либо verified measurement, различать. Status, reason code, operation ID, progress, timestamps, requested/authorized/applied/measured публикуются через соответствующих владельцев SDH. Timeout может означать неопределенный исход: команда выполнена, ответ потерян. Не повторять неидемпотентную операцию вслепую; сверка по operation ID. Cancellation requested ≠ physically cancelled. Непрерывные setpoints отслеживаются по последовательности/актуальности, без долговременного транзакционного журнала каждого пакета.

Предлагаемый envelope: schema version, request ID, operation ID при необходимости, authenticated source/session, boot/generation, target, type, typed params, sequence, timestamp/expiry в определенном clock domain, optional correlation ID. Priority derives server-side. Конкретный Protobuf OPEN.

### G.6. Control Lease, конфликты и блокировки

В каждый момент один владелец штатного управления тягой. Кандидаты: STANDBY — никто; MANUAL — авторизованная сессия; AUTO — Robot Logic; SERVICE — авторизованный service tool; EMERGENCY — никто. Это не окончательные названия состояний. Lease ограничен по времени, renew/revoke, generation, новая команда после смены режима/владельца. Safety requests от уполномоченных источников не требуют обычного lease. Потеря терминала в MANUAL — прекращение разрешения и проверенная защитная реакция; AUTO-политика при потере терминала OPEN, не утверждать продолжение миссии. Transfer: revoke old owner → stop/confirm safe condition → authorize new owner → fresh command. Приоритет STOP и hardware constraints не отменяются передачей lease.

Разные независимые ресурсы (свет и PTZ, например) могут исполнять разрешенные операции параллельно, но операции одного конфликтующего ресурса координируются. Для capture sequence Robot Logic запрашивает взаимозависимые действия через SCH; неподвижность, свет/AF, запись и подтверждение перед продолжением определяются в Robot Logic. Не удерживать mutex во время ожидания устройства. Захват ресурсов и отмена/timeout должны иметь четкие границы; точные locks/operation reservations OPEN.

### G.7. Защита, отказ, перезапуск

При активации защиты SCH немедленно запрещает затронутые команды, аннулирует конфликтующие разрешения и выдает защитные команды по приоритетному пути. SSM предоставляет ограничения и причины, SCH их не снимает самостоятельно. Защиты могут дополнительно действовать локально без связи с SCH. При E-STOP сохранять доступные камеры, телеметрию, журнал и настраиваемый минимальный свет только если это безопасно согласно разделу 16; прекращать движение/PTZ/инспекцию. Сброс E-STOP не возобновляет движение. Проверить physical state/readiness, явный reset, новый lease/команда. При потере SCH исполнительные watchdog должны переводить устройства в установленное безопасное состояние. Реакция DJI и независимый физический stop path OPEN: нельзя обещать остановку только фактом отправки CAN STOP.

При старте SCH — fail-closed для опасных действий, новая generation, без автоматического восстановления старых целей движения. Проверить свежие SDH snapshots, состояние SSM, оборудование, capabilities и необходимые разрешения. Потеря SDH/SSM — запрет зависимых действий; точные реакции по функциям. Доступность SCH проверяется извне. POWER short software event через SCH, если доступен; hardware cold-start и аварийный long-press не зависят от SCH. Контролируемый AUX cutoff и shutdown ACK еще OPEN.

### G.8. Проверки и диагностика

SCH публикует counters requests/authorized/rejected/expired/timeouts, queue fill/overflow, processing latency, execution latency, active operations, active lease, protective inhibit and reasons, restart/generation, last accepted command. Ограничивать объем журнала setpoint updates, не терять критичные события молча. Обязательные tests-кандидаты: конфликт MANUAL/AUTO, переполнение FIFO и P0/P1, просроченный setpoint, потеря/дубликат ACK, timeout capture без повторного исполнения, cancellation, смена wheel profile, потеря SCH/SDH/SSM, reconnect, reboot/no motion, отказ неавторизованной команды, hardware E-STOP and watchdog на стенде. Параллельная нагрузка видео/записи/навигации. Измерять end-to-end delay, worst observed latency и физическую реакцию, не только ACK.

### G.9. Пункты для согласования

1. SCH — единый C++17 арбитр, не исполнитель и не SSM.
2. Регистрация источников и полномочий, server-side priority.
3. Четыре класса P0/P1/P2/P3; равный ранг обычных команд, право по режиму/lease.
4. Раздельные bounded FIFO, latest-valid setpoint и защитный канал.
5. Command Registry с typed params, preconditions, timeout, policy.
6. Каталог действий для редактора HUD, независимый data binding SDH.
7. Отслеживание lifecycle, correlation IDs, actual completion.
8. Защита от stale/replay/дубликатов, сверка неопределенного результата.
9. Один владелец управления тягой; контролируемая передача и отзыв lease.
10. Координация конфликтующих ресурсов, async long operations/cancellation.
11. Удерживаемые protective inhibits и явное восстановление без автоматического движения.
12. Независимые локальные watchdog/аппаратные защиты, fail-closed restart.
13. Диагностика, журналирование и fault/load tests.

Все новые пункты G требуют согласования; ни один числовой таймаут, приоритет конкретного device command, окончательная state machine или глобальный режим не утвержден этим документом.

## 2. Продолжение разработки / открытые блоки

| Блок | Статус на контрольной точке |
|---|---|
| 19.A Operating System | APPROVED |
| 19.B Navigation Architecture | APPROVED |
| 19.C Middleware | APPROVED |
| 19.D Languages / Development | APPROVED |
| 19.E HAL / Device Services | APPROVED |
| 19.F SDH | APPROVED с переименованием SCH и SIGNAL LOST |
| 19.G SCH / Command Arbitration | PROPOSED |
| 19.H и далее | OPEN: process/thread architecture, services/resources, protocols/API, storage/logging, settings, watchdog/boot/shutdown, simulation/tests, deployment/versioning; точная очередность и буквы рабочих блоков уточняются |
| 20 Operator HUD | Отдельный будущий раздел, предложенный номер |
| Cross-document audit | После завершения архитектуры и HUD |
| Robot Logic | Детальная логика после аудита; предложенный номер 21 |

Критические открытые вопросы: независимый traction STOP и response DJI на CAN/Pi failure; точный API доступных DJI данных; электрическая схема POWER/AUX cutoff; реальный образ и pinmux/overlays; физическая совместимость CAN/CSI/USB/audio; безопасность network namespace; Livox driver и навигационные алгоритмы в реальной лопасти; load/resource profiles; freshness/time sync; Protobuf, ACL, queues, deadlines, logging/storage; совместимость терминалов. Не трактовать отсутствующие данные как отсутствие неисправности или препятствий.

Порядок интеграции и стендовые ограничения — [18_System_Integration.md](18_System_Integration.md). SubS01 → SubS07+YAS → SubS06 → SubS05 → SubS04 → SubS03 → SubS02. До автономного питания AUX лабораторный источник, тяга отдельная DJI battery. Без подтвержденной остановки испытания тяги только на защищенном стенде.

## 3. Источники и связанные документы

Ниже — технические ссылки, использованные в архитектурном обсуждении или сохраненные как справочники; точные версии/commit/tag и актуальность проверяются при квалификации. В рамках создания этой контрольной точки новые сетевые или аппаратные испытания не выполнялись.

- [Raspberry Pi OS](https://www.raspberrypi.com/software/operating-systems/), [Raspberry Pi camera software](https://www.raspberrypi.com/documentation/accessories/camera-software.html), [Picamera2](https://github.com/raspberrypi/picamera2)
- [Linux SocketCAN](https://docs.kernel.org/networking/can.html), [GPIO character device](https://docs.kernel.org/userspace-api/gpio/chardev.html), [clock_gettime](https://man7.org/linux/man-pages/man3/clock_gettime.3.html)
- [ROS 2 Jazzy](https://docs.ros.org/en/jazzy/), [ROS 2 on Raspberry Pi](https://docs.ros.org/en/jazzy/How-To-Guides/Installing-on-Raspberry-Pi.html), [REP-2000](https://reps.openrobotics.org/rep-2000/), [Nav2](https://docs.nav2.org/)
- [Livox Mid-360L specs](https://www.livoxtech.com/mid-360l/specs), [Livox SDK2](https://github.com/Livox-SDK/Livox-SDK2), [Livox ROS Driver 2](https://github.com/Livox-SDK/livox_ros_driver2)
- [PCL](https://pointclouds.org/), [KISS-ICP](https://github.com/PRBonn/kiss-icp), [small_gicp](https://github.com/koide3/small_gicp), [FAST-LIO CXX](https://github.com/CU-Robotics/FAST_LIO_CXX)
- [Docker resource constraints](https://docs.docker.com/engine/containers/resource_constraints/), [host networking](https://docs.docker.com/engine/network/drivers/host/), [docker update](https://docs.docker.com/reference/cli/docker/container/update/)
- [ZeroMQ Guide](https://zguide.zeromq.org/), [Advanced Pub-Sub](https://zguide.zeromq.org/docs/chapter5/), [Protocol Buffers](https://protobuf.dev/), [GStreamer shared memory](https://gstreamer.freedesktop.org/documentation/shm/)
- [VS Code Remote SSH](https://code.visualstudio.com/docs/remote/ssh), [ESP-IDF](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/), [Waveshare Bus Servo Adapter](https://www.waveshare.com/wiki/Bus_Servo_Adapter_%28A%29)

Связанные проектные документы (использовать актуальные ревизии при общем аудите): [14_Power_System.md](14_Power_System.md), [15_Battery_Management_System.md](15_Battery_Management_System.md), [16_Safety_and_Diagnostics.md](16_Safety_and_Diagnostics.md), [17_Audio_System.md](17_Audio_System.md), [18_System_Integration.md](18_System_Integration.md). Раздел 05 — Inspection Cameras (текущий загруженный экземпляр имеет суффикс `(5)`). Старый `18_Software_Architecture.md` Rev.0.1 от 07.12.2026 сохраняется как исторический черновик, не актуальная архитектура. Старый `19_Robot_Logic.md` остается неизмененным черновиком логики, не подменяется новым файлом; перенос на предложенный номер 21 при общем аудите. URL/version стороннего DJI reference `robomaster_can_controller` OPEN. OpenAMRobot UI / Vizanti — только прежние референсы, не выбранный HUD; Fully Kiosk Browser остается кандидатом.

## 4. Контрольная точка

Содержимое собрано из обсуждения 19.A–19.G и сверено по границам с доступными текущими файлами 05, 16, 18 и старыми черновиками. Не является полным перекрестным аудитом всего комплекта. Ни один ранее загруженный документ не изменен. Следующее действие: согласовать 19.G, обновить статус и только затем продолжить архитектуру процессов/потоков и оставшиеся блоки. Новые уточнения по безопасности и согласованности в 19.G являются предложениями, а не ретроспективно утвержденными деталями.
