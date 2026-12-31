# 19 — Software Architecture

> V05.A — приоритет над прежними правилами экспорта. Только актуальное подтверждение сервера по [§03](03_Storage.md) и явная команда разрешают очистку архива. HDD — только транспорт. Рабочие исходники регулируются отдельно по §03.

> **Статус реализации (31.12.2026, сверка Motion):** существующий код и [актуальные handover](../Build_Development/EngineeringAudit.md) определяют фактическую реализацию. SCH/SSM и рабочий ручной Motion dispatch установлены; владелец принял управление на вывешенном шасси, но не полный физический STOP/E-STOP, Mission/AUTO или штатное выключение всего робота. Остальные проектные положения описывают целевое поведение, а не доказательство реализации.

Русский · [English](../en/19_Software_Architecture.md)

> YORIK-A · Rev. 1.0 · 08.12.2026 · Программная архитектура. Описывает проектную реализацию; конкретные параметры и совместимость оборудования проверяются при интеграции.

## 1. Назначение, границы и терминология

Программная платформа YORIK-A обеспечивает ручное и впоследствии автоматизированное управление мобильной платформой для инспекции внутренних поверхностей лопасти, управление светом и камерами, сбор и хранение телеметрии и полноразмерных оригиналов, диагностику и независимый от терминала локальный Web HUD. Сшивка инспекционных изображений выполняется вне робота. Детальная логика миссии описывается отдельно.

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

**SCH — System Command Hub.** SSH — Secure Shell. Наличие отдельного логического модуля не требует отдельного процесса Linux.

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

Штатные действия идут через SCH, фактическое состояние публикует его владелец через SDH. Локальные watchdog и независимые аппаратные защиты имеют право выполнить защитное действие без ожидания хабов. SSM на Pi не является независимой сертифицированной системой безопасности. Независимый аппаратный запрет тяги не предусмотрен; фактическая реакция DJI при отказе Pi/CAN подлежит проверке. См. [16_Safety_and_Diagnostics.md](16_Safety_and_Diagnostics.md).

**Принцип проекта: KISS — Keep It Simple, Stupid, and reliable where it does not require too much effort.** При перекрестном аудите оценить необходимость каждого компонента, процесса, абстракции и интерфейса, трудоемкость реализации и сопровождения одним разработчиком, возможность использовать штатные средства и отложить необязательные функции до измеренной необходимости. Упростить где возможно без потери необходимых защит движения и сохранности инспекционных данных. Не превращать кандидаты в обязательные реализации без обоснования.

## 19.A — Operating System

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

Выбор Full обусловлен удобством разработки, поддержкой камерного стека Raspberry Pi и наличием стандартных Linux-интерфейсов. ROS 2 не определяет выбор основной ОС. Не вводить обязательную контейнеризацию нативных сервисов.

Квалификация: boot NVMe/recovery, Active Cooler, CAN/SocketCAN, два CSI и AF, UVC, USB gadget, GPIO/UART, ALSA/audio overlay, Wi-Fi AP, shutdown, одновременная нагрузка и восстановление. Совместимость конкретных плат, overlays, версий kernel/libcamera и физические результаты OPEN. Версии образов и пакетов фиксируются после испытаний; обновления контролируемые.

## 19.B — Navigation Architecture

### B.1. Зависимости и границы

Ни одному выбранному аппаратному компоненту ROS 2 не нужен для принципиального доступа на уровне соответствующего протокола или SDK. DJI использует SocketCAN и известный прикладной протокол, ESP32 — собственный UART-протокол, камеры — libcamera/Picamera2/V4L2, PTZ — последовательный протокол, питание — собственные интерфейсы, LiDAR — Livox SDK2. Польза ROS 2 сосредоточена в SubS03: готовые инструменты, алгоритмы локализации, sensor fusion, навигации и визуализации. ROS сам по себе не вычисляет позу и не гарантирует обнаружение препятствий.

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
 C[Odometry / DJI IMU / configured geometry] -->|YCL adapter| N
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

Pi 5 имеет 4 физических CPU-ядра. По умолчанию ядра не закрепляются за отдельными процессами. На этапе SubS03 (предпоследний) собрать реальный профиль нагрузки уже интегрированных систем, затем выбрать affinity, CPU budget, RAM, очереди. При необходимости использовать Docker cpuset/cpus/shares, systemd/cgroups и штатный планировщик. Допустимо динамическое изменение разрешенного набора CPU и бюджета после испытаний; ротация ядер ради износа не требуется. Shared cache/RAM/thermal budget не изолированы. Жесткая квота может вызвать throttling и ухудшение latency. CPU affinity контейнера не резервирует ядро исключительно за ним и не ограничивает автоматически сетевые IRQ.

Пример (не рабочая конфигурация): `cpuset: "1-3"`, `cpus: 1.0` дает суммарный бюджет примерно одного ядра в разрешенном наборе, а не выделенное ядро. Начать со статического измеренного профиля, не с динамической автоматики.

SRM — общесистемный модуль, не замена Linux scheduler. Мониторит CPU по ядрам, per-service CPU, RAM, температуру, частоты, throttling, очереди/латентность; поддерживает проверенные профили ресурсов и управляемое ограничение некритичных потоков. Профили-кандидаты: STANDBY, MANUAL, AUTO DRIVE, INSPECTION CAPTURE, DATA EXPORT, SERVICE, DEGRADED. Это примеры профилей нагрузки, не глобальные состояния робота. Динамические переходы — только при доказанной пользе, с гистерезисом, ограничениями частоты, безопасными пределами и журналом. SRM не отменяет запреты SSM и не разрешает движение.

Контроль SubS03: входные/обработанные points/s, UDP losses, очередь, p95/p99/max latency, возраст данных, качество локализации, CPU/RAM/thermal. Сначала ограничивать диагностический поток, не терять критичные измерения молча. При stale или signal lost — ограничения зависимых действий; при потере навигации запрет автономного движения. Нет новых точек ≠ нет препятствий.

Предварительный максимум скорости 0,8 m/s (не проверенный безопасный лимит): при 10 Hz перемещение 80 mm, при 20 Hz 40 mm; 200 ms задержки = 160 mm до начала торможения. Частоты 10–20 Hz clearance, 5–10 Hz geometry/localization, 20 Hz output, 2–5 Hz debug — только кандидаты, определяются по полному времени реакции и тормозному пути. Не прореживать данные защиты без валидации минимального обнаруживаемого препятствия.

Проверка: сборка и совместимость SDK/driver с Mid-360L, реальные UDP/IMU, bridge, отказ контейнера, права доступа, нагрузка всей системы при интеграции датчика, длительный thermal test, сравнение одного/нескольких CPU.

## 19.C — Native Middleware & YCL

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

### C.3. Проверки при интеграции

При подключении сервисов проверяются: обмен C++/Python; one producer/multiple readers; одновременные команды; аварийный приоритет; переполнение; медленный подписчик; перезапуск исполнителя; потеря SCH; snapshot resync; задержки под нагрузкой; контейнер/host bridge; устаревшие/повторные команды; неавторизованный источник. Конкретные лимиты, pattern каждого канала, стратегия надежных событий и wire contracts OPEN.

## 19.D — Programming Languages & Development Environment

| Компонент | Язык / инструменты |
|---|---|
| SCH, SDH, SSM, SRM, YCL, Robot Logic | C++17 |
| Motion, Kinematics, Peripheral, YBMS, Navigation Adapter, System Monitor, YAS | C++17 |
| Camera Manager / Pi Zero nodes | Python + Picamera2 |
| Image Analysis, tools, export | Python; OpenCV/NumPy кандидаты |
| Web Backend | Python, FastAPI, Uvicorn, Pydantic; один процесс/worker начально |
| ESP32-S3 firmware | C преимущественно, C++ при необходимости, ESP-IDF / FreeRTOS |
| YBMS MCU | C/C++ предполагается; конкретный MCU и SDK OPEN |
| Operator HUD | TypeScript, HTML, CSS, SVG; компоновка в исходниках |

C++17 базовый стандарт, не жесткое ограничение для внешних библиотек. GCC/G++, CMake, Ninja, GDB, GoogleTest, clang-format, clang-tidy, ASan/UBSan/TSan в подходящих отдельных сборках; не обещать поддержку каждого sanitizer на каждой архитектуре без проверки. Debug / Sanitizer / Test / Release, CMake Presets, host/hardware/integration/regression tests. ESP-IDF version pinned при начале прошивки. Системные Picamera2/libcamera из согласованного окружения, Python venv с доступом к системным библиотекам при необходимости. Контролируемые версии SDK/компиляторов/runtime/зависимостей; лицензии и provenance фиксировать.

VS Code на Windows — единая IDE; Remote SSH для Pi 5 и Pi Zero (совместимость VS Code Server с выбранными образами проверить), сборка целевых Linux-бинарников на соответствующем окружении, ESP-IDF на Windows / USB, ROS сборка в контейнере. Отдельные окна по удаленным хостам. Графические инструменты: GDB/VS Code, Git Graph, RViz2, PlotJuggler, Wireshark, SavvyCAN (кандидат), Browser DevTools, GParted, System Monitor, Markdown/Mermaid. Не все обязаны работать на Pi одновременно; GUI не требуется для эксплуатационных сервисов.

HUD: TypeScript/React/Vite, HTML/CSS/SVG, Lucide и собственные SVG; ECharts по необходимости. Компоновка поддерживается в исходниках, без runtime editor. Один Store, один Backend, без прямого управления оборудованием. Совместимость iPad mini 5 / Galaxy Tab Active / desktop проверяется. [Рабочий документ Web](../../web/Developing.md).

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
  tests/            # Unit / integration (по необходимости)
  tools/            # Developer tools
  deployment/       # systemd / install / update
```

Один Git-репозиторий с независимыми сборками, общий каталог контрактов и генерация interfaces C++/Python из схем. Не хранить фото, видео, point clouds, большие logs и OS images в Git. Разделы/пути рабочие, точные версии и структура процессов OPEN.

### D.2. Разработка, Git и установка

Разработка ведется в VS Code. Исходный код, документация, контракты, эталонные конфигурации и необходимые скрипты находятся в одном Git-репозитории YORIK-A с удаленным репозиторием на GitHub. Раздельные сборки Pi 5, Pi Zero, ESP32-S3, навигации и Web HUD остаются в пределах этого репозитория.

Для Web HUD сборка, установка зависимостей и запуск выполняются непосредственно на Raspberry Pi 5 через существующий VS Code Remote SSH. Windows — рабочий терминал и браузер, отдельные Node.js/npm/Python на Windows для HUD не требуются. Python-окружение Web изолировано, зависимости Frontend локальные и фиксируются lockfile; системные библиотеки других подсистем не заменять. Node.js/npm нужны для сборки, не для штатной эксплуатации.

Рабочий цикл: изменить необходимый код → собрать средствами выбранного SDK → проверить измененную функцию и ранее работающие зависимые функции → сделать commit с понятным описанием → push на GitHub. Перед существенными изменениями сохранять работоспособную контрольную версию commit/tag. Для воспроизведения сборки фиксировать версии SDK, компиляторов, зависимостей, схем и конфигураций. Установка и запуск на Pi выполняются через Remote SSH и штатные средства Linux/systemd; прошивки MCU загружаются обычными средствами ESP-IDF или соответствующего SDK. При отказе возвращаются к известному работоспособному commit и совместимым конфигурациям/прошивкам. Отдельная система автоматического развертывания и CI/CD не являются требованиями проекта.

В Git не включаются секреты, рабочие журналы, изображения и данные инспекций, содержимое SQLite, образы дисков и воспроизводимые каталоги сборки. Инспекционные данные и рабочие резервные копии хранятся отдельно согласно разделу J.

### D.3. Проверки в ходе разработки

Испытания выполняются по существующим планам аппаратных глав и последовательности интеграции из главы 18. Программные проверки в соответствующих разделах этой главы уточняют, что требуется проверить при подключении реальной подсистемы, а не образуют самостоятельный проект испытательной инфраструктуры. Обычная сборка, ручные проверки на стенде и небольшие целевые тесты по необходимости достаточны для начала разработки. Отдельная среда симуляции, цифровой двойник, универсальные эмуляторы устройств и обязательный replay не разрабатываются. Отсутствующее оборудование отмечается как недоступное; функциональность, требующая его наличия, не считается проверенной. Приоритет — последовательная интеграция, проверка безопасного поведения и отсутствие регрессий в уже работающих функциях.

## 19.E — Hardware Abstraction Layer & Device Services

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
| Power Service | 02 | YPS diagnostics, no automatic AUX switch, C++ |
| Battery Service | 02 | YBMS diagnostics via ESP32 UART gateway, C++ |
| Navigation Service | 03 | Livox SDK2/ROS adapter, Ethernet/IPC |
| Peripheral Service | 04 | UART ESP32-S3, собственный протокол C++ / firmware |
| PTZ Service | 04 | UART / STS3032-C036 / Waveshare SDK, C++ |
| Camera Service | 05 | CSI/libcamera/Picamera2 + 2 remote nodes, Python |
| Course Camera Service | 05 | UVC/V4L2 IADIY, language OPEN |
| Video Service | 05/06 | Separate pipeline, implementation OPEN |
| Operator Gateway | 06 | Web API / Wi-Fi, Python candidate |
| System Monitor | 07 | Linux thermal/hwmon/processes, C++ |
| Audio Service | 07/YAS | ALSA, C++ |
| Storage Service | 07 | NVMe/filesystem, language OPEN |
| Hardware Control Service | 07 | GPIO/Power interfaces, C++ |

14 логических модулей ≠ 14 процессов. Проверить реально доступные поля DJI/servo/YBMS; стандартный интерфейс не доказывает наличие конкретных измерений. E-STOP — один NC-вход Pi, shutdown — HUD или штатная кнопка Pi. Независимые аппаратные электрические защиты сохраняются согласно главе 16.

### E.2. Hardware Capability Registry / Hardware Profile

Каждый адаптер описывает доступные функции и ограничения. Раздельно: Supported (физически поддерживается), Available (технически доступна сейчас), Permitted (SCH разрешает при текущих ограничениях). HUD отображает эти признаки, но SCH сам проверяет разрешения. Неподдерживаемая функция не имитирует успех.

Versioned Hardware Profile хранит конкретную аппаратную конфигурацию, ID адаптеров, геометрию, wheel profile, камеры, зоны света, интерфейсы. Пример YORIK-A: 4 CM3 (2 CSI + 2 remote), 8 CCT zones, DJI S1 adapter, isolated ROS navigation, ALSA mono. После физической замены колес оператор выбирает проверенный профиль через HUD, пересчитываются кинематика/одометрия/диаметр, lateral movement для не-Меканикум запрещен SCH и исполнительным контуром. Изменение профиля не должно происходить во время движения; конкретная транзакция изменения профиля определяется при реализации. Не предполагать неизменность логики безопасности при смене оборудования: повторная квалификация обязательна.

Единицы SI: m, m/s, rad/s, A, V, °C, s/ms/ns по контракту. Оси, знаки, coordinate frames и допустимые диапазоны определяются явно; команды не содержат аппаратно-зависимые CAN/PWM поля без нужды. Управляющий профиль и фактически примененный профиль различать.

### E.3. Lifecycle, diagnostics and identity

Lifecycle-кандидаты: UNINITIALIZED, INITIALIZING, READY, ACTIVE, DEGRADED, FAULT, SHUTTING_DOWN, OFFLINE. Это состояние устройства/сервиса, не глобальная state machine робота. Точные переходы OPEN. Общий контракт: Initialize, Identify, GetCapabilities, SelfTest, ApplyCommand, GetState, GetHealth, EnterSafeState, Recover, Shutdown — рабочие названия, не готовые API.

Общая диагностика: Device/Adapter ID, service/firmware version, lifecycle, connection, last update, validity, errors/timeouts/restarts, latency, restrictions. Специфические параметры каждой подсистемы публикуются если реально доступны. Неизвестное не заменяется нулем.

Стабильная идентификация: USB serial/VID/PID/topology, libcamera ID + CSI port, Pi Zero Node ID, CAN interface mapping, UART physical port/stable name, servo ID, Livox serial/network, SSD UUID/PARTUUID, ESP/YBMS device ID и protocol version. Не полагаться на случайный `/dev/video0`. Неизвестное исполнительное устройство не получает автоматического разрешения.

Отдельные режимы SIMULATED/REPLAY, виртуальная модель робота и специальная среда симуляции не требуются. При отладке использовать штатные инструменты, обычные тестовые данные при необходимости и реальное оборудование на защищенном стенде. Тестовые данные не публикуются как реальные измерения и не разрешают физическое движение.

Отказ/перезапуск: идентификация, проверка версии, получение фактического состояния, readiness, новые команды только после разрешения. Нет автоматического восстановления прежнего движения. Потеря камеры ограничивает съемку, потеря LiDAR — зависимую навигацию, потеря DJI — защитную реакцию; точная физическая возможность остановки OPEN. YAS failure не является причиной запрета тяги сам по себе.

### E.4. Принцип реализации

HAL развивается по порядку SubS01 → SubS07+YAS → SubS06 → SubS05 → SubS04 → SubS03 → SubS02. Не проектировать универсальные адаптеры ко всему возможному оборудованию до запуска первого двигателя. Конкретные интерфейсы, процессы, форматы и безопасные переходы определяются при реализации.

## 19.F — System Data Hub (SDH)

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

Указывать происхождение данных (источник измерения или расчета). Тестовые значения не выдаются за реальные. Внутренние признаки могут сосуществовать (например, потеря связи и stale last-known), точная схема OPEN. Срок актуальности проверяется автоматически по времени даже без новых сообщений; heartbeat связи не делает устаревшие измерения свежими. При потере связи операторский текст **SIGNAL LOST**, не STALE / UNKNOWN; индикация цветом пиктограммы в HUD обязательна, цвета/мигание/last-known display согласовать в разделе 20. Не смешивать статус отдельного устройства с глобальным GREEN/YELLOW/RED/GREY SSM (раздел 16).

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

**Действующий Motion Registry 11:** группы колёс/скорости/IMU/encoder pose публикуются с 10 Hz (freshness 300 ms); батарея DJI и диагностический status с 1 Hz (freshness 3 s). Таблица выше — проектные ориентиры, не действующая частота Motion. Диагностический status обеспечивает свежие наблюдения SSM; отдельную ON_CHANGE-проекцию дискретных состояний рассмотреть по TD-06/27 без ослабления deadline ввода или защиты.

Получение, внутренний контроль, публикация SDH и refresh HUD могут иметь разные частоты. Критичные изменения немедленно публикуются и отдельно регистрируются; аварийный защитный путь не зависит от обычной периодической очереди. Числа не подтверждены датчиками или испытанием.

Snapshot Request + ZeroMQ PUB/SUB: subscribe → запрос полного снимка → snapshot с версией/поколением → применение более новых обновлений → обнаружение gap/смены поколения/просрочки → resync. Протокол должен учитывать сообщения, пришедшие во время синхронизации; не считать подписку мгновенной. Медленный подписчик не блокирует SDH; bounded queues, latest-state policy, регистрация drops. Для критических событий отдельная контролируемая доставка/регистрация; ACK и persistence policy OPEN.

### F.5. Разделение оперативного состояния и хранения

| Уровень | Место / владелец |
|---|---|
| Live State | RAM / SDH |
| Telemetry History | NVMe / Logger |
| Mission Data | NVMe / Storage Service |

Никаких оригиналов фото, видеокадров, полных облаков, архивов, команд и аварийных запросов через SDH. SDH не ждет дисковой записи; медленная запись отражается в диагностике. Файловая схема, history DB, retention и политика критичных событий описаны в разделе J. Активный safety state и автономные электрические защиты не зависят от журналирования.

### F.6. Отказ и мониторинг

Некорректный snapshot отклонить, отсутствие источника — invalid/stale/signal lost согласно фактам, перегрузка — ограничение некритичных потоков, restart SDH — запрос свежих snapshots. Не восстанавливать разрешения из сохраненной истории. Потеря SDH ограничивает зависимые операции; локальный watchdog Motion Service и аппаратная защита не должны ждать SDH. Внешний observer проверяет доступность самого SDH.

Диагностика: зарегистрированные группы, active publishers/subscribers, messages/s, kB/s, invalid/sequence gaps/stale/overflows, latency (µs/ms), snapshot generation time, RAM MB, uptime s, restarts. Отдельная метрика потерь критичных данных. Точные counters и thresholds OPEN.

SDH Data Explorer — read-only графический инструмент просмотра Data ID, владельца, значения, единицы, возраста, validity, provenance. Search/filter, диагностика без создания индивидуального UI для каждого поля. Data Registry используется переиспользуемыми HUD-компонентами в исходниках. Право чтения не означает право записи.

## 19.G — System Command Hub & Command Arbitration

### G.1. Назначение

SCH — единственная программная точка принятия/авторизации штатных управляющих команд. Используется самостоятельный C++17 логический сервис с единым владельцем изменяемого управляющего состояния. Robot Logic определяет желаемую последовательность миссии, SSM — защитные ограничения, SDH — актуальные факты, SCH — разрешенные target/commands, Device Service — исполнение и локальный watchdog. SCH не формирует аппаратные пакеты, не занимается вычислениями LiDAR/съемкой, не блокируется на дисковой записи или ожидании долгой операции. Независимые hardware/local protections не должны ждать SCH.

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

| Класс | Назначение |
|---|---|
| P0 Emergency | Аварийный запрос, latched protective inhibit |
| P1 Protective | STOP, потеря связи, ограничения скорости |
| P2 Operational | Штатные команды, одинаковый ранг внутри класса |
| P3 Background | Некритичные экспорт/сервисные операции |

P0/P1 не ждут обычную FIFO и не зависят от её заполненности. Внутри P2 права по режиму/lease, конфликт ресурсов, очередность; не фиксированный приоритет каждого источника. STOP не должен сниматься следующей старой командой. Защита имеет приоритет и при перегрузке. Точная таблица classes/source permissions, preemption, deadlines и реакции OPEN; P3 не означает, что завершение критичной записи фото можно бросить.

### G.3. Типы команд и обработка

**Реализованный контракт ручного Motion (31 декабря 2026):** существующий Control WSS и доверенный Web adapter передают один нормированный latest vector через typed SCH CMD единственному Motion executor. Номинальный период ввода 40 ms; каждый проверенный Pi monotonic credit имеет неизменный срок 100 ms. Свежий ввод, native admission, передача задания и измеренный результат различны; подтверждение не продлевает свежесть, отозванный жест не воспроизводится. SCH владеет boot-local revisioned пользовательским выбором скорости; Motion — кинематикой и локальной обработкой expiry/STOP; SSM deny-only обеспечивает независимую свежесть наблюдений, а не готовность устройства. Различать обычное expiry (защитный ноль, исправный транспорт сохраняется, новый жест), деградацию измерений (диагностика/validity для MAN), реальный отказ транспорта/управления (latched, явный авторизованный reset с доказательством передачи защитного задания). Независимые критерии обслуживания, программы и физической защиты сохраняются. См. [актуальную разработку привода](../Build_Development/03_Propulsion/Developing.md).

| Тип | Политика |
|---|---|
| Continuous motion setpoint | Latest valid value, sequence, short expiry, no replay after reconnect |
| Setpoint lighting/PTZ | Latest authorized target, coalescing только если допустимо контрактом |
| Discrete action (capture) | Bounded FIFO, unique operation ID; не объединять разные действия |
| Long operation (mission) | Async execution, progress/result, controlled cancellation |
| Configuration | Validate, apply, confirm, publish revision; подтверждение затронутых сервисов |
| STOP / emergency | Отдельный protective path, активное удерживаемое ограничение; не разовое PUB/SUB |

Обычная FIFO не блокирует поток арбитража при переполнении: reject/busy и диагностика. Команды проверяются при поступлении и непосредственно перед исполнением, в том числе действительность lease, эпохи и срок. Исполнители отвергают просроченные/отозванные полномочия и локально соблюдают защитные пределы. Не выдавать накопленные команды после reconnect. При отмене/таймауте не считать физическое действие отмененным без подтверждения. Точная механика приоритетного канала OPEN.

### G.4. Command Registry и интерфейс HUD

Аналог Data Registry для действий. Поля-кандидаты: Command ID, target, typed params/units/ranges, allowed sources/modes, required capabilities, preconditions, priority class, execution policy, timeout, confirmation policy, schema version. Рабочие примеры: motion.set_velocity, motion.stop, motion.set_wheel_profile, lighting.set_zone, camera.capture, ptz.set_position, mission.start, system.shutdown. Имена не готовый API.

Command Registry предоставляет разрешённый каталог действий HUD-компонентам в исходниках. Data Registry — каталог отображаемых параметров. У элемента HUD отдельные command binding и data binding, например кнопка света с фактическим PWM, а не с локальной переменной нажатия. Backend и SCH всегда проверяют права/типы/режим, UI не защитный контур. Доступность обязательных органов проверяется в HUD из исходников.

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

A06.1: Control Reservation (180 с) независим от короткого Control Lease, сохраняет только приоритет той же действующей сессии, не право исполнения. Автоматический безопасный возврат Inspector и новый Lease после свежей синхронизации по [CommandControl §03](../Build_Development/01_Operator_HUD/CommandControl.ru.md). Независимые защиты и новый ввод обязательны.

### G.6. Control Lease, конфликты и блокировки

В каждый момент один владелец штатного управления тягой. Кандидаты: STANDBY — никто; MANUAL — авторизованная сессия; AUTO — Robot Logic; SERVICE — авторизованный service tool; EMERGENCY — никто. Это не окончательные названия состояний. Lease ограничен по времени, renew/revoke, generation, новая команда после смены режима/владельца. Safety requests от уполномоченных источников не требуют обычного lease. Потеря терминала в MANUAL — прекращение разрешения и проверенная защитная реакция; AUTO-политика при потере терминала OPEN, до определения политики не продолжать миссию автоматически. Transfer: revoke old owner → stop/confirm safe condition → authorize new owner → fresh command. Приоритет STOP и hardware constraints не отменяются передачей lease.

Разные независимые ресурсы (свет и PTZ, например) могут исполнять разрешенные операции параллельно, но операции одного конфликтующего ресурса координируются. Для capture sequence Robot Logic запрашивает взаимозависимые действия через SCH; неподвижность, свет/AF, запись и подтверждение перед продолжением определяются в Robot Logic. Не удерживать mutex во время ожидания устройства. Захват ресурсов и отмена/timeout должны иметь четкие границы; точные locks/operation reservations OPEN.

### G.7. Защита, отказ, перезапуск

При активации защиты SCH немедленно запрещает затронутые команды, аннулирует конфликтующие разрешения и выдает защитные команды по приоритетному пути. SSM предоставляет ограничения и причины, SCH их не снимает самостоятельно. Защиты могут дополнительно действовать локально без связи с SCH. При E-STOP сохранять доступные камеры, телеметрию, журнал и настраиваемый минимальный свет только если это безопасно согласно разделу 16; прекращать движение/PTZ/инспекцию. Сброс E-STOP не возобновляет движение. Проверить physical state/readiness, явный reset, новый lease/команда. При потере SCH исполнительные watchdog должны переводить устройства в установленное безопасное состояние. Реакция DJI и независимый физический stop path OPEN: нельзя обещать остановку только фактом отправки CAN STOP.

При старте SCH — fail-closed для опасных действий, новая generation, без автоматического восстановления старых целей движения. Проверить свежие SDH snapshots, состояние SSM, оборудование, capabilities и необходимые разрешения. Потеря SDH/SSM — запрет зависимых действий; точные реакции по функциям. Доступность SCH проверяется извне. POWER short software event через SCH, если доступен; hardware cold-start и аварийный long-press не зависят от SCH. Штатное выключение завершает Linux; AUX остается запитанным до ручного отключения оператором. Автоматический AUX cutoff и аппаратный Shutdown ACK исключены (см. L.2–L.3).

### G.8. Проверки и диагностика

SCH публикует counters requests/authorized/rejected/expired/timeouts, queue fill/overflow, processing latency, execution latency, active operations, active lease, protective inhibit and reasons, restart/generation, last accepted command. Ограничивать объем журнала setpoint updates, не терять критичные события молча. При интеграции проверяются: конфликт MANUAL/AUTO, переполнение FIFO и P0/P1, просроченный setpoint, потеря/дубликат ACK, timeout capture без повторного исполнения, cancellation, смена wheel profile, потеря SCH/SDH/SSM, reconnect, reboot/no motion, отказ неавторизованной команды, hardware E-STOP and watchdog на стенде. Параллельная нагрузка видео/записи/навигации. Измерять end-to-end delay, worst observed latency и физическую реакцию, не только ACK.

## 19.H — Processes, Threads & Services

### H.1. Границы процессов

Гибридная многопроцессная архитектура: выделять отдельные адресные пространства для критичных, ресурсоемких и независимо восстанавливаемых компонентов; объединять небольшие тесно связанные модули только без ухудшения fault containment, владения и прав доступа. Логический модуль не обязательно процесс; Linux service может управлять группой процессов, контейнер использует host kernel. Ошибка Vision/Web не должна завершать Motion/SCH/SSM. Раздельные процессы не гарантируют изоляцию от общей нехватки RAM, CPU, I/O, kernel failure, электропитания и зависимостей.

| Рабочее имя | Состав | Граница |
|---|---|---|
| yorik-sch | SCH | отдельный процесс C++17 |
| yorik-sdh | SDH | отдельный процесс C++17 |
| yorik-ssm | SSM | отдельный процесс C++17 |
| yorik-motion | DJI, кинематика, одометрия | отдельный процесс C++17 |
| yorik-logic | Robot Logic | отдельный процесс C++17 |
| yorik-system | System Monitor, системная телеметрия | отдельный процесс |
| yorik-srm | SRM, управление ресурсами | отдельный процесс, ограниченные полномочия |
| yorik-peripheral | ESP32-S3, свет | отдельный процесс |
| yorik-ptz | STS3032-C036 | отдельный процесс, кандидат |
| yorik-vision | Инспекционные камеры | независимая группа, Python/Picamera2 |
| yorik-video | Курсовая камера/видеопоток | независимая группа |
| yorik-storage | Запись/экспорт материалов | независимая группа, экспорт ограничен отдельно |
| yorik-logger | История/события | отдельный процесс |
| yorik-web | Web Backend | отдельный процесс |
| yorik-yas | Audio | отдельный процесс |
| yorik-power | YPS/YBMS | независимая группа |
| yorik-navigation | Livox/ROS 2/алгоритмы | отдельный Docker container (Plan A) |

Два Pi Zero 2 W имеют собственные камерные сервисы; их локальные отказ/перезапуск не равнозначны restart Pi 5. Общие YCL/Protobuf contracts, отдельные raw data pipelines. Реализовать постепенно по SubS, не создавать пустые процессы заранее. Имена и количество не нормативны.

```mermaid
flowchart TD
  OS[systemd / cgroups / Linux scheduler] --> CTRL[SCH / SSM / Motion / Robot Logic]
  OS --> INFO[SDH / Monitor / SRM / Power]
  OS --> APP[Web / Vision / Video / Logger / Storage / YAS / Peripheral / PTZ]
  OS --> NAV[Docker: Navigation]
  CTRL <-->|YCL| INFO
  APP <-->|YCL| CTRL
  APP <-->|YCL| INFO
  NAV <-->|Navigation Adapter / YCL| INFO
  NAV -->|Requests via YCL| CTRL
  SAFE[Local watchdog / electrical protection] --> HW[Actuators]
  CTRL --> HW
```

### H.2. Потоки и владение

SCH: receiver, arbitration loop (единственный владелец управляющего состояния), dispatcher, result handler, diagnostics. SSM имеет собственный контур оценки здоровья и независимый наблюдатель. Motion: CAN RX, control/kinematics, CAN TX, local watchdog, telemetry; один ответственный владелец TX, программные защитные реакции координируются с ним; автономные электрические защиты сохраняются, независимый аппаратный запрет тяги не предусмотрен. SDH: receiver, state store, publisher, request handler, diagnostics. Это функциональные контуры, не предписание отдельного потока для каждой функции. Для периферии и камер аналогичные bounded event loops/worker pools по мере реализации.

Правила: single writer, immutable snapshots, bounded queues, blocking I/O isolation, no busy waiting, controlled shutdown/join, explicit ownership, ограниченные worker pools, минимум критических секций, не удерживать locks при ожидании I/O. Контекст ZeroMQ может быть общим для потоков; обычные ROUTER/DEALER/PUB/SUB и другие не thread-safe sockets — один владелец-поток, YCL не предполагает универсальную потокобезопасность сокетов. Внутренние очереди и синхронизация C++17 выбираются по контракту. Не использовать SHM без обоснованного потока и протокола ownership/lifetime.

### H.3. Системные службы и наблюдение

Нативные процессы под systemd, общий рабочий target (имя-кандидат yorik.target); Docker lifecycle контролируется одной согласованной системой, не создавать конкурирующие бесконечные restart loops systemd и Docker. GUI/login не требуются. Кандидаты Type=notify, READY=1, WatchdogSec, Restart=on-failure, StartLimitIntervalSec/StartLimitBurst, TimeoutStartSec/TimeoutStopSec. Реальные параметры и зависимости boot/shutdown — отдельный блок 19.L. Readiness процесса не означает readiness hardware и не дает разрешения движения. After задает порядок, не заменяет проверку функциональной готовности. Heartbeat отражает реальный progress критичного контура, не просто живой вспомогательный поток. systemd restart — восстановление доступности, не safety guarantee. Local actuator watchdog обязателен в пределах реально доступных возможностей; независимый аппаратный traction STOP не предусмотрен. Проверить фактическую реакцию тяги при отказе Pi/CAN на защищённом стенде. При crash/restart новая generation, invalidation of data/lease, safe initial state, readiness/resync и явная авторизация; не восстанавливать движение, сброшенные protections или старые операции автоматически. При повторных сбоях ограничить рестарты, зафиксировать fault и оставить зависимые функции запрещенными.

### H.4. CPU/RAM/I/O и SRM

По умолчанию Linux scheduler, без обязательной жесткой affinity и realtime policy. Классы нагрузки (не классы команд P0–P3): control/SSM/motion, information/system, mission/peripherals, bulk/vision/navigation/export, debug. Приоритетные контуры должны сохранять подтвержденные timing budgets под полной нагрузкой. SDH необходим управляющим контурам, не классифицировать как некритичный. SRM применяет только измеренные проверенные профили; systemd slices/cgroups v2 и Docker resource controls. CPUWeight — относительная доля при конкуренции, AllowedCPUs — допустимые ядра, CPUQuota — лимит времени с возможным throttling. MemoryHigh — порог давления/reclaim, MemoryMax — жесткий предел с риском OOM; I/O limits и TasksMax по необходимости. Не применять произвольные лимиты к управляющим процессам или безопасной записи. Профили не заменяют измерения end-to-end delays. Не включать SCHED_FIFO/RR или PREEMPT_RT без необходимости, анализа приоритетов и проверки. Локальная защитная реакция не гарантируется Linux scheduling.

На каждом этапе SubS записать baseline, CPU per-core/per-process, RAM/RSS, cgroup memory, IO latency/throughput, CPU throttling, pressure/queue, temperature/frequency, latency percentiles and maxima, watchdog errors. Перед SubS03 измерить работающую систему, выбрать ресурсы контейнера; сравнить normal scheduler, CPU affinity и budgets на одинаковых сценариях. При перегрузке сначала ограничить debug, экспорт и некритичные потоки; не бросать обязательную запись инспекционных фото; при недоступности требуемых данных запретить зависимые действия. Динамические изменения только после испытаний, с гистерезисом/rollback и журналом, первоначально при безопасной остановке. SRM не отменяет SCH/SSM restrictions.

### H.5. Права и fault containment

Отдельные системные учетные записи/группы по границам доступа, минимум прав, не запускать все процессы root. Устройства открывает только назначенный владелец; Unix socket permissions, peer identity/ACL, ограниченные каталоги и права записи. Web/Navigation/Logger не должны напрямую передавать actuator commands. Host networking не гарантирует запрет SocketCAN; отдельный механизм enforcement OPEN и проверяется негативными тестами. SRM не получает неограниченный Docker socket/root по умолчанию, привилегированные операции через ограниченный интерфейс/политику (реализация OPEN). Systemd sandbox options подбираются по фактическим требованиям SDK; запрет доступа не должен ломать камеры/ALSA/CAN. Тестировать фактические права, не только конфигурацию.

### H.6. Испытания и наблюдаемость

При интеграции проверяются:

- Независимый запуск без GUI и пользовательской сессии.
- Crash/kill/hang Vision/Web: управляющие процессы сохраняют работоспособность.
- Потеря SCH/SDH/SSM: dependent operations inhibited; локальная защита.
- Restart/lease generation/resync: нет автоматического движения.
- Переполнение очередей, медленный consumer, stuck worker, bounded memory.
- CPU/RAM/I/O saturation, timing under video/capture/export/navigation load.
- Restart loop/rate limit, watchdog detects lack of actual progress.
- Проверка прав: неавторизованный процесс не управляет тягой.
- Controlled shutdown/join, сохранение подтвержденных результатов.
- Baseline and comparison of resource profiles, no regression.

Собирать process uptime/restarts, CPU/RAM, thread count, queues, deadlines, health/freshness, observed latency and reasons, cgroup/thermal/IO metrics. Испытания с тягой только согласно защитным условиям разделов 16/18. Численные допуски, точный process/thread layout, affinity, priorities, systemd units, sandbox, watchdog intervals и политика запуска остаются OPEN.

## 19.I — Communication Protocols & API

### I.1. Карта интерфейсов и владельцев

| Связь | Физический/системный транспорт | Прикладной протокол / владелец |
|---|---|---|
| Pi 5 ↔ DJI Motion Controller | CAN / SocketCAN | DJI protocol / Motion Service |
| Pi 5 ↔ ESP32-S3 | UART | Собственный бинарный протокол / Peripheral Service |
| Pi 5 ↔ STS3032-C036 | UART через Bus Servo Adapter A | Штатный servo protocol / PTZ Service |
| Matek ↔ YBMS MCU | CAN | DroneCAN / YBMS MCU |
| Makita ↔ YBMS MCU | DATA / ENABLE | Диагностический протокол Makita / YBMS MCU |
| YBMS ↔ ESP32-S3 ↔ Pi | UART2 3,3 V / existing UART | Диагностический протокол YBMS, CRC; Battery Service |
| Pi 5 ↔ 2 локальные CM3 | CSI | libcamera/Picamera2 / Camera Service |
| Pi 5 ↔ 2 Pi Zero 2 W | USB Gadget Ethernet | Camera Node API / Camera Service и соответствующий node |
| Pi 5 ↔ IADIY PTZ camera | USB / UVC | V4L2 / Course Camera Service |
| Livox ↔ SubS03 | Ethernet / UDP | Livox SDK2 / ROS Driver 2 / Navigation |
| SubS03 ↔ host | Local IPC | Navigation Adapter / YCL / Protobuf |
| Native services | Unix Domain Sockets | ZeroMQ / Protobuf / YCL |
| Pi 5 ↔ HUD | Wi-Fi | HTTPS / WSS + JSON, кандидаты API ниже |
| Pi 5 ↔ HUD video | Wi-Fi | Отдельный browser-compatible video transport, выбор OPEN |
| Pi 5 ↔ PC / Server | USB3 Hub → Gigabit Ethernet | Export Service; локальный rsync кандидат, сервер HTTPS API |
| Pi 5 ↔ внешний накопитель | USB3 Hub → SSD | Резервный экспорт файлов и manifest |
| E-STOP / POWER | Аппаратные контакты / GPIO / Pi power interface | Защита и доступные программные события; не сетевой протокол |

Не заменять протоколы изготовителей унифицированным пакетом YCL. Device Adapter переводит физический wire format в канонический прикладной контракт. Для диагностики сохранять raw codes и происхождение; не дублировать владельцев. Точные CAN bitrates/IDs, UART pins/baud, network addresses, кадры YBMS UART и электрические схемы TBD; не менять аппаратную архитектуру.

```mermaid
flowchart LR
  HUD[Operator HUD] <-->|HTTPS / WSS JSON| WEB[Web Backend]
  HUD <-->|Video separately| VID[Video Service]
  WEB <-->|YCL| CORE[SCH / SDH / SSM / Logic]
  CORE <-->|YCL| DEV[Device Services / HAL]
  DEV <-->|SocketCAN / DJI| DJI[DJI]
  DEV <-->|UART / own protocol| ESP[ESP32-S3]
  DEV <-->|UART / servo protocol| PTZ[STS3032-C036]
  DEV <-->|USB Ethernet / Camera API| CAM[Pi Zero nodes]
  ESP <-->|UART2 3.3 V| BAT[YBMS MCU]
  DEV <-->|YCL / compact results| NAV[Navigation container]
  LIDAR[Livox] -->|Ethernet UDP| NAV
  CAM -->|Original images separately| SSD[Storage Service / NVMe]
```

### I.2. YCL endpoints and contracts

| Канал | Pattern-кандидат | Семантика |
|---|---|---|
| CMD | ROUTER/DEALER | Асинхронный запрос SCH и корреляция результата |
| EXEC | ROUTER/DEALER | Авторизованная команда владельцу ресурса, ACK и фактический результат |
| STATE | PUB/SUB + snapshot request | Последние валидные snapshots, resync после gap/restart |
| EVENT | PUB/SUB; отдельно подтверждаемый путь критических событий | Обычные уведомления best effort; критические события устойчиво зарегистрировать, повторять контролируемо |
| CONFIG | Request/reply | Проверить revision, применить/отклонить, подтвердить фактическую конфигурацию |
| HEALTH | Heartbeat / snapshots | Freshness, progress, signal loss |
| EMERGENCY | Отдельный endpoint/queue | Приоритетный программный путь защитных запросов к SCH; не замена аппаратной остановки |

Рабочий envelope: protocol/schema version, message type, source/target (where applicable), source generation/session, sequence, request/operation ID, timestamp + clock domain, validity/deadline/TTL where applicable, typed payload. Source ID в payload не является аутентификацией. Не все поля нужны всем типам; обязательность определяется контрактом. Protobuf message boundaries обеспечиваются ZeroMQ; дополнительное framing для локального IPC не требуется. Размер сообщения и очередь ограничены на уровне YCL/transport; HWM не является точной гарантией лимита байтов, нужен отдельный бюджет памяти. Отдельные каналы/сокеты и контроль backpressure; отправка в socket не равна доставке. Не полагаться на PUB/SUB для единственного аварийного сообщения. Аварийный inhibit удерживается и имеет независимую проверку.

Рабочее размещение IPC endpoints: ограниченный каталог runtime (например /run/yorik), owner/service accounts, filesystem permissions и проверка peer/authorization по выбранному механизму. Для контейнера предоставляется только необходимый IPC endpoint/directory, без общего доступа к actuator endpoints. Host networking не ограничивает SocketCAN автоматически; реальное enforcement OPEN. Имена endpoint, patterns и точные размеры очередей уточняются тестированием.

### I.3. Семантика команд, подтверждений и reconnect

Различать транспортный прием, авторизацию SCH, прием исполнителем, APPLIED/COMPLETED и MEASURED (если имеется обратная связь). REJECTED/FAILED/TIMEOUT/CANCELLED — разные результаты. Timeout не доказывает отсутствие действия. Дискретная операция имеет operation ID, дедупликацию в пределах определенного окна/поколения, запрос результата при неопределенности. При рестарте проверить фактический результат по журналу/устройству, не обещать exactly-once для физического действия без подтвержденной реализации. Идемпотентные set-команды можно повторять лишь с актуальной авторизацией. Motion latest-value, deadline, lease/generation, не replay старых setpoints. При переполнении FIFO — явный отказ; при STATE — latest valid snapshot; видео — drop старых кадров; инспекционные оригиналы — явная ошибка, не silent drop. При потере связи — SIGNAL_LOST, раздельно от STALE/UNKNOWN. Reconnect: идентификация, проверка версии, новый generation/lease, snapshot resync, явное разрешение работы; никакого автоматического движения. Монотонные таймеры локальны, TTL/age с удаленного устройства требует установленной временной модели; получение нового пакета не делает старое измерение свежим.

### I.4. UART Pi 5 ↔ ESP32-S3

Предлагается компактный собственный framed binary protocol, не обязательный ZeroMQ/Protobuf на MCU. Возможные поля: protocol version, message type, sequence/request ID, payload length, payload, CRC; candidate framing COBS + 0x00 delimiter, CRC-32C с точным набором параметров и golden vectors при реализации. Проверка max length до выделения памяти, byte order/units/scaling явно заданы, parser с bounded buffers, resync после обрыва/битого кадра; неизвестный тип/версия отклоняются. Не отправлять native C struct с padding напрямую. CRC защищает от случайных ошибок, не обеспечивает аутентификацию. Драйвер UART ESP-IDF регистрирует frame/parity/buffer errors. Оба конца контролируют timeout/heartbeat и sequence; команды и applied state раздельно. При потере Pi периферия переходит в согласованное безопасное состояние; не предполагать, что все освещение обязательно выключается (см. аварийный свет).

Электрика: 3.3 V logic TX/RX, перекрест TX/RX, общий reference GND; не подключать 5 V TTL, RS-232 или силовые напряжения к GPIO, проверить pinmux, back-powering и помехи. Для длинного/шумного соединения оценить дифференциальный интерфейс как отдельное аппаратное решение, не вводить его сейчас. 8N1 кандидат, baud rate OPEN. Расчет для 8N1: 115200 baud / 10 = 11520 B/s теоретически; 460800 / 10 = 46080 B/s; framing/CRC/служебные данные снижают полезный поток. Частоты, максимальный кадр, ACK, timeout, CRC/framing окончательно определяются после бюджета трафика и bench tests. YBMS использует отдельный двунаправленный UART2 ESP32-S3 (GPIO47/48 кандидаты, 3,3 V, 115200 bit/s 8N1 и CRC предварительно); формат кадров и таймауты определяются при реализации, можно переиспользовать формат при совместимости.

### I.5. CAN, PTZ и manufacturer protocols

DJI: штатный прикладной протокол поверх CAN, известные команды/телеметрия проверяются по reference и стенду; CAN FD HAT не означает применение FD frames на штатной шине DJI. SocketCAN filters/error frames/bus-off counters, один управляющий TX owner. Bitrate, IDs, periods, watchdog response и возможность гарантированной физической остановки OPEN. ACK CAN не равен исполнению устройством. DroneCAN внутри YBMS использует проверенную реализацию многокадровых transfers; не смешивать CAN-пакеты DJI и DroneCAN без проверки топологии шины. STS3032-C036: штатные servo IDs, baud, framing/checksum и ответы SDK; один bus owner, timeout, проверка фактического положения; не заменять vendor protocol своим. LiDAR: UDP непосредственно в Navigation container, host kernel, без передачи raw через YCL/SDH; счетчики потерь/задержек; только компактный навигационный результат в SDH, запросы к SCH, контекст одометрии/IMU в SubS03. Не заявлять, что все точки доставлены или отсутствие точек означает отсутствие препятствий.

### I.6. Camera Node API

Два Pi Zero 2 W являются самостоятельными сетевыми узлами с уникальными node/camera IDs и generation. Кандидат: TCP через USB Gadget Ethernet, управляющий API HTTP(S)/JSON (простой доступ Python, возможна YCL/Protobuf альтернатива), отдельный файловый transfer через HTTP(S) или другой проверенный транспорт. Выбрать единый вариант для обоих узлов после измерений, не устанавливать ROS. Camera Service на Pi 5 остается единственным штатным владельцем запросов к узлам, принимает команды SCH. Операции: identify/capabilities/health, configure, AF + capture, status/result, retrieve file, acknowledgement of verified storage. Capture ID + camera ID + metadata; long-running capture асинхронна. AF перед каждым инспекционным кадром согласно требованиям; отсутствие подтвержденного результата AF не трактуется как успех. Original files transfer separately, temporary file on Pi 5, size/hash verification (SHA-256 candidate), atomic publish/rename within same filesystem; успешная запись подтверждается только после выбранного уровня durability (fsync policy OPEN). До подтвержденного сохранения оригинал не удалять на узле; bounded local spool, явная ошибка при заполнении, reconcile after restart, no duplicate silent capture. Не передавать оригиналы через SDH. Remote clocks separate: измеренный capture timestamp, offset/uncertainty/clock sync strategy OPEN, привязка Inspection Snapshot к кадру.

### I.7. Operator Web API and video

Предлагается HTTPS + JSON REST-style API для discovery/capabilities/config/mission requests/status; WSS (WebSocket) для live telemetry/events/control requests; отдельная видеосессия. Web Backend проверяет сессию, role/lease, допустимый размер и схему, направляет действия в SCH, получает результаты и SDH snapshots. Команды движения latest-value, monotonic expiry на Pi 5, новые sessions/lease при reconnect, deadman/heartbeat на уровне приложения; браузерное закрытие/отключение не является надежным сигналом остановки. Не отправлять joystick setpoints как очередь HTTP requests. Separate bounded control and telemetry paths (separate sockets if justified), telemetry coalescing, rate limits, explicit resync. Browser WebSocket не предоставляет полноценный receive backpressure: ограничивать и агрегировать на сервере. Рабочие endpoints-кандидаты: GET /api/v1/capabilities, GET /api/v1/data, GET /api/v1/commands, POST /api/v1/requests, GET /api/v1/requests/{id}, WSS /ws/v1/state и /ws/v1/control. Это не готовый API. Действия не через GET. HTTP 2xx/WS delivery не означает физическое выполнение. Сессии и исключительное право управления, локальная аутентификация без интернета; HTTPS/WSS и offline certificate trust на iPad/Android/desktop проверить, не отключать проверку сертификатов как штатное решение. Wi-Fi WPA2/WPA3 по совместимости, ACL/firewall, no public exposure, local IP plan OPEN. Видео отдельно: WebRTC кандидат для низкой задержки, MJPEG кандидат для простого dev fallback, codec/UVC output/browser compatibility/CPU/latency tests OPEN. Данные видеокадров не через JSON/SDH; снижение качества/частоты или отключение debug stream при нагрузке не должно блокировать control.

### I.8. Версионирование, контроль и испытания

Единый Communication Interface Register / ICD: interface ID, endpoints/device owners, transport, electrical levels or network settings, message schema/versions, units/coordinate frames/clock domain, direction, expected/max traffic, max frame/queue, update rate/deadline/timeout/retry, authorization, error response, readiness/recovery and test reference. Документировать в contracts/ и соответствующих firmware/device documents; не смешивать version protocol и firmware/build. Protobuf: не переиспользовать номера удаленных полей/enum; reserved numbers/names, optional presence where needed, unknown enum/command fail closed, additive evolution and compatibility tests; breaking change requires new contract version and explicit migration. Не заменять отсутствующие измерения нулями. Wire format compatible не означает semantic compatibility. Проверить C++/Python/container builds and runtime versions; browser JSON large integer IDs use strings where necessary. Никаких секретов/ключей в исходниках или logs. Network isolation/authorization enforcement OPEN; тестировать отрицательные сценарии.

При интеграции проверяются:

- C++/Python/ROS adapter schema roundtrip, versions, unknown fields/enums.
- UART golden vectors, corruption, split/merged frames, oversize, resync, baud/EMI.
- CAN IDs/bitrate, bus-off, response loss and local safe behavior on protected stand.
- Duplicate, expired, reordered command; lost ACK; reconciliation; no automatic motion.
- Queue saturation, telemetry/video load, emergency path latency, bounded memory.
- Restart/disconnect/reconnect of MCU/node/host; new generation, lease and snapshots.
- Camera capture ID, AF, transfer interruption, hash/size mismatch, disk full, storage confirmation.
- Web session/lease, non-owner/unauthorized commands, malformed input, TLS offline.
- iPad/Android/desktop video and telemetry compatibility, end-to-end delay under load.
- Navigation container raw stream remains separate; compact IPC; forbidden actuator access.
- Remote clock/reset/wrap and stale samples; capture metadata alignment.
- Interface traffic/error counters and recovery, regression per SubS.

## 19.J — Storage, Logging & Mission Data

Применяется §03 V05.A. Рабочий DNG, AF перед каждой экспозицией, телеметрия на момент кадра, сшивка на сервере. Проверить запись, восстановление и потерю питания на целевом SSD.

### J.1. Назначение и структура накопителя

NVMe 1 TB TLC — основной носитель ОС, приложений и эксплуатационных данных. microSD Pi 5 — recovery, не штатный архив миссий. Номинальный 1 TB = 10^12 B ≈ 931.3 GiB до разметки и накладных расходов. Штатный boot-раздел образа Raspberry Pi OS, отдельные ext4 root и data; ориентир root 100 GB, остальное data после boot/служебных расходов; окончательная разметка после измерения размера ОС Full, Docker layers/images, SDK, сборок и сверки 03_Storage.md. Не форматировать/переразмечать существующий SSD без резервной копии и отдельного решения. Разделы на одном SSD не являются независимыми носителями или резервной копией. Data mount по UUID, проверка ожидаемого mount/доступности записи до запуска storage; отсутствие mount не допускает незаметной записи миссии в root. Отдельные квоты/лимиты для журналов, Docker, временных файлов и отладки. Контролировать root и data независимо.

| Категория | Хранение / политика |
|---|---|
| OS / runtime / Docker | Root, воспроизводимые версии, контролируемая очистка |
| Application / config | Установленный release и версия конфигурации, не исходники эксплуатационных данных в Git |
| Live state | RAM / SDH; не переносить каждый snapshot на диск |
| Mission originals / metadata | Data, неизменяемые исходные файлы после commit; запрет автоматического удаления |
| Mission history / events | Data, история конкретной миссии и ссылки на снимки |
| System logs / critical events | journald и отдельный структурированный журнал событий; ограничение объема, явное состояние потерь |
| Debug streams | Опциональные, ограниченные по времени/размеру; выключены по умолчанию для сырого LiDAR/записи видео |
| Temporary / export staging | Ограниченный буфер, recovery-aware cleanup; не удалять единственный неподтвержденный оригинал |

Пример логической структуры (пути не API):

```text
/etc/yorik/                       # конфигурация / отдельные секреты с ACL
/opt/yorik/                       # установленные версии
/var/lib/yorik/                   # служебное состояние, ограниченный объем
/var/log/journal/                 # системные журналы (лимит)
/srv/yorik-data/                   # отдельный data mount
  catalogue.sqlite3    # каталог миссий
  missions/<mission_id>/
    mission.json                  # версия схемы, объект/сессия/платформа
    captures/<point_id>/<camera_id>/<readable_filename>.jpg
    captures/<point_id>/<camera_id>/<readable_filename>.json
    history/telemetry.sqlite3      # кандидат формата
    manifest.json                 # финальный или явно промежуточный manifest
  diagnostics/
  staging/
  exports/
```

Пути генерируются из проверенных ID, а не произвольных путей пользователя. ID уникальны независимо от UTC/сброса часов, читаемые имена могут дополнять ID. Разделять логические роли Storage Service, Logger, Export Service и локальные буферы камер; физическая карта процессов по 19.H. Storage Service — владелец commit оригиналов, индекса/manifest и удаления; Logger — владелец истории; SDH не блокируется на дисковых операциях. Передавать через YCL ссылки/статус, а не содержимое фотографий.

### J.2. Модель инспекционных материалов

Hierarchy: Inspection/Mission ID → Capture Point ID → Camera ID → Frame ID; Capture/Operation ID для дедупликации, attempt ID для повторной фактической съемки. Для штатной точки сохранять DNG четырёх CM3 согласно §03 V05.A, PTZ still/video по выбранному режиму. Не считать, что UVC имеет подтвержденный still/RAW API. Планируемый набор камер задается профилем; неполный набор — явно INCOMPLETE, не успешная точка. Не переписывать существующий оригинал при повторной съемке; выбор кадра и причина повторения отдельно. Производные thumbnails/панорамы не заменяют оригинал. Сшивка вне робота. Не считать номер точки координатой; хранить реальную доступную телеметрию.

| Metadata | Содержание |
|---|---|
| Identity | Mission/point/camera/frame/operation IDs, attempt, schema |
| Time | Actual capture time, source clock, UTC if valid, host monotonic mapping/uncertainty |
| Position | Odometry, pose/orientation if valid, frames/units, timestamp and validity |
| Camera | AF result, exposure, gain, white balance, lens position when available; calibration ID |
| Light | Applied CCT/brightness/PWM for relevant zones, validity; not measured light power unless sensor exists |
| System | Relevant health/restrictions, application/firmware/hardware/config versions, wheel profile |
| File | Relative path, encoding, byte count, SHA-256, commit status |

Capture-time snapshots/history must correspond to exposure, not transfer/SSD write. Preserve original camera metadata/EXIF where available; JSON sidecar portable to external server and readable without DB. Missing data marked UNAVAILABLE/STALE etc; no fabricated pose. Mission manifest contains expected and actual frame set, statuses, paths, checksums, relevant metadata/schema references, completeness, end reason. Preserve explicit partial/interrupted missions, don't relabel them completed. Active mission index can change; final manifest versioned on explicit changes, originals immutable.

### J.3. Reliable commit, local camera spool and recovery

```mermaid
flowchart TD
  C[Capture with unique ID and metadata] --> S[Camera local pending copy]
  S --> T[Transfer / write to staging on target filesystem]
  T --> V[Verify size and SHA-256]
  V --> F[Sync files and publish without overwriting]
  F --> D[Sync directories and commit index]
  D --> A[Durable storage ACK]
  A --> R[Remote spool cleanup permitted]
  V -->|Mismatch / interruption| X[Keep source; retry same ID]
  F -->|I/O error| X
  D -->|Crash / uncertainty| Q[Reconcile files, metadata and catalog]
```

Storage ACK only after image AND associated metadata verified and committed: staged files on same target FS, checked writes/close/fsync, publish via atomic rename or equivalent no-clobber method, fsync affected directories, commit durable catalog transaction. Atomic rename is not durable commit by itself; individual file and DB operations are not one atomic transaction. Use explicit pending/committed states and recovery reconciliation; interrupted steps never return success. On duplicate same ID and matching bytes/metadata return verified existing result, conflict quarantine/error instead of overwrite. Hash computed from source and checked against received bytes, not just generated after receipt. Local CSI uses same commit contract, without unnecessary IPC. No guaranteed exactly-once capture or lossless storage if power fails before commit. SSD flush semantics, filesystem/mount options, controller and device power-loss behavior must be qualified; consumer TLC is not assumed to have PLP. Ext4 journal protects consistency, not all unsynced data.

Remote Pi Zero: Plan A candidate persistent bounded spool on its existing microSD (prefer suitable endurance and measure writes), Plan B RAM spool only if explicitly acceptable risk of lost pending image on node reset/power loss. Keep original and metadata until Pi 5 Storage ACK, including after link interruption; recover pending items after boot for persistent spool. No silent overwrite on full spool; backpressure and stop further captures. Do not remove pending data until acknowledged. Actual medium/capacity/write rate still OPEN per 05; local spool not backup after its cleanup. On startup scan incomplete files, verify hashes/index and reconcile orphan files/missing references, keep uncertain items for operator review; no automatic deletion of unconfirmed originals. Fault tests on sacrificial storage/bench, not live mission data.

### J.4. Catalog and telemetry history

SQLite serves as embedded local catalog and structured mission/event history; no separate database server. Originals remain files, not BLOBs by default. Storage/index writer and Logger have clear ownership, separate DBs/queues where justified. WAL candidate for concurrent reads on local filesystem; synchronous=FULL candidate for important commits, batch lower-priority sampled history as allowed by loss budget. WAL NORMAL may lose last commits after power failure; WAL files are part of database state, use SQLite backup API/consistent snapshot for export and backup, not copy live main file alone. Checkpoint/rotation and DB integrity/recovery test; do not hold long reader transactions causing unbounded WAL. Exact schema, versions, retention, batches, timing, power-loss guarantee OPEN. Portable mission exports include JSON manifest/metadata and machine-readable telemetry (CSV/JSONL or SQLite, final format agreed with server); preserve units/schema/validity and sequence/clock domain.
Оригиналы TABLET (идентификационные фото) регистрируются вместе с CAM01–CAM05. Стабильный asset ID, source/category, SHA-256, draft→mission link; общие фото турбины могут ссылаться на несколько миссий без дублирования. Хранение Wind Farm → Turbine → Blade → Mission; SQLite сохраняет связи. В manifest явно отмечать недостающие данные. Единый экспорт всех источников через Ethernet/SSD/Wi-Fi; повторный экспорт передаёт отсутствующие/новые материалы с проверкой SHA-256 и комплектности. Удаление только по отдельной явной команде после SERVER_VERIFIED текущего manifest; общие фото защищены от удаления при наличии невыгруженных зависимых миссий. Метаданные/SQLite/история/receipts сохраняются на протяжении срока службы робота.

| Stream | Policy |
|---|---|
| SDH live snapshots | Latest only; no disk dependency |
| Mission telemetry | Selected groups at appropriate rate and on changes; sufficient for capture-time association; bounded time history |
| Critical events | Separate structured record + confirmation/retry, dedup event ID; active faults remain in runtime state; no blocking STOP on disk |
| Operational events | Command IDs, source, decisions, outcome, mode/lease changes, configuration revisions and mission events |
| System diagnostics | journald service stdout/stderr with size/rate/retention limits; avoid verbose logs in normal operation |
| Debug | On demand, time/size-limited; explicit lost samples/overflow |

Logger queues bounded; critical events separate from bulk telemetry, preallocated/reserved capacity considered, loss counters and degraded log state. If disk unavailable, no false durable ACK, retain bounded RAM where possible; actual protection does not depend on logging. Record source, boot/session ID, UTC if valid, monotonic timestamp, event ID/severity/code, context; secrets excluded. Critical events are not guaranteed durable through SSD failure or abrupt power loss before commit. Retention for system logs/debug independent of mission originals; auto-delete only expendable data permitted by retention policy, not unexported mission materials. Diagnostic recording of continuous video/raw cloud off by default; operator enables bounded capture if needed.

D02.A.07 разделяет опрос, публикацию SDH, передачу на HUD и запись по Data ID. Сочетать период, изменение, порог и событие с минимальным и максимальным интервалами либо отключать обычную историю. Движение записывать с частотой 1 Гц плюс остановки. Отдельно фиксировать конечные положения сервоприводов, изменения достоверности, сбои и метаданные на момент съёмки. Частота истории не ограничивает управление, навигацию и защиту. Отдельная высокочастотная запись инцидентов отложена; сохранять обычные ограниченные логи и события. См. [лимиты и испытания](../Build_Development/01_Operator_HUD/Overview.ru.md).

### J.5. Capacity, free space and load policy

Capacity estimate in decimal units: 4 cameras × stops × mean bytes/frame, add optional RAW/video/cloud, metadata/history, staging/exports and filesystem overhead. Example 100 stops × 4 × 6 MB = 2.4 GB JPEG; 4 × 25 MB RAW × 100 = 10 GB additional if enabled. For 25 min, video 8 Mbit/s ≈1.5 GB; diagnostic cloud at 100k points/s × 32 B ≈4.8 GB. All assumed sizes/bitrates not measurements or camera format guarantees. Measure real size distribution and peak write/transfer/sync latency under combined load; estimate remaining capture sets from free usable bytes less reserve, expected worst-case set size and temporary overhead. Do not impose fixed shooting spacing/mission length here. SSD health, temperature, wear indicators, available capacity, write errors/latency, mount read-only state, root/data free bytes/inodes, spool/queue sizes monitored; SMART/NVMe health through tools where supported, not invented telemetry.

Storage status levels: NORMAL / LOW_SPACE / STORAGE_CRITICAL / STORAGE_FAULT (names and thresholds TBD). Before new mission check capacity; before each capture reserve budget for full set+metadata, pending transfers, index/journal and safe stop. Use free bytes available to service, not nominal capacity. On low space notify operator, restrict optional debug/export staging; on insufficient budget refuse new captures/mission continuation, preserve pending files and safe return/recovery functions according to Robot Logic; no automatic original deletion. Separate root safety headroom, log limits, monitoring; prevent storage overload starving motion/SSM. Candidate threshold 10% data free as early warning only, hard admission by actual reserve and workload; exact thresholds OPEN. No automatic shutdown or movement solely on this proposal. Trim/SSD maintenance and thermal/wear policy validated; avoid discarding mission data to extend SSD life.

### J.6. Export, backup and deletion

Export only explicit operator request / authorized policy through SCH and Storage/Export Service, no internet dependency; target external PC or company server (not operator tablet mandatory). Provide mission manifest, full originals + sidecars, calibration references, mission history and completeness/errors; preserve folder hierarchy. Package format directory or archive (ZIP/other candidate), avoid needless JPEG recompression and full-size duplicate staging if streaming export possible. Per-file size/hash verification and resumable/idempotent transfer, bounded resources under SRM. Export is COMPLETE/VERIFIED only with confirmed receiver-side manifest/hash verification and completion of agreed durable save, not merely HTTP success or local archive creation. Retain originals on robot. Delete local original files (retain archive/index/metadata per J.8) only explicit authorized operator action after verified export, with confirmation and audit; no overwrite/auto purge of originals; incomplete export cannot authorize deletion. Exact receiving API, server workflow, backup retention and deletion confirmation OPEN. A second partition/SSD cache or microSD recovery image is not independent backup of mission files. Recovery media and offline application/config/OS backup stored externally, restore tested. Backup/export of SQLite via consistent snapshot; no copying live database alone.

### J.7. Diagnostics and qualification

Storage/Logger publish compact SDH snapshots: root/data free bytes/inodes, mission/spool/staging bytes, estimated remaining capture sets, last write/export/commit, pending items, CRC/hash failures, IO/ENOSPC/read-only errors, write/fsync and export latency, log drop counts and event persistence state, SSD health/temperature when exposed. HUD can show capacity and mission progress, export verification and SIGNAL LOST/STALE for unavailable sources; final layout deferred. Storage fault restrictions issued by SSM/SCH; never gate safety response on logger.

Проверки при интеграции: Mount identity and failure; root cannot receive mission writes when data absent; Complete 4-camera set and capture-time metadata, missing/incomplete set reported; Interrupted remote transfer, duplicate/conflicting IDs, no loss/re-capture on lost ACK; Hash mismatch, disk full, short write, failed sync, read-only filesystem; Kill/restart at each commit stage; orphan/missing index reconciliation; Controlled power-cut qualification with sacrificial media; committed/pending result classification; Persistent spool recovery, capacity/backpressure, no unconfirmed deletion; Logger overload, journal rotation, critical event persistence/loss counters; Concurrent capture/video/navigation/SSD writes, worst-case latency and control deadlines; Interrupted export, receiver hash verification, no deletion before explicit authorization; External backup/restore and SQLite consistent export, mission integrity; Capacity estimates, reserved headroom, SMART availability and storage restrictions.

### J.8. Inspection Completion, persistent Inspection Archive and High-Speed Data Export

#### J.8.1. Inspection Completion

Manifest используется не только сервером, но и локальной логикой/HUD для определения недостающих, поврежденных и отклоненных по качеству кадров. Отдельно различать отсутствие файла, неуспешный AF, отклонение качества и неполную передачу: при наличии оригинала в remote spool сначала восстановить его, а не выполнять повторную съемку. Для ожидаемого места/камеры сохранять плановую привязку даже при отсутствии файла. Оператор может вернуться к заданному участку, проверить положение/ориентацию и вручную выполнить съемку нужной камерой через SCH, сохранив Mission ID / Capture Point ID; новый Frame ID / Operation ID и фактические capture-time metadata. Никакой перезаписи прежнего кадра. История попыток и причина повторения сохраняются; комплектность считается по ожидаемым слотам и принятым валидным кадрам, а не числу файлов. После durable commit и проверки качества обновить manifest с новой ревизией; предыдущая верификация экспорта не распространяется на новые кадры. Если миссия ранее экспортирована, передать новые материалы и обновленную опись, не удалять новые оригиналы до отдельного VERIFIED. Возможность дозавершения одной миссии несколькими проходами/сессиями, включая повторную привязку к исходной системе координат. Одометрия не гарантирует возвращение в то же место; учитывать slip, wheel profile, direction/reference point, pose and quality/uncertainty, подтверждение оператора. Автоматический возврат только как будущая функция при подтвержденной точности и безопасности. Правила качества, tolerances и интерфейс HUD — OPEN (20/Robot Logic).

#### J.8.2. Persistent Inspection Archive

Сохраняем SQLite на Pi 5: локальный компактный индекс без обязательного PostgreSQL-сервера и без BLOB оригиналов. PostgreSQL допустим на внешнем сервере для многопользовательского/многороботного каталога, не выбран как бортовая зависимость. Используется `catalogue.sqlite3`, сохранять идентификацию объектов/миссий/точек/кадров, manifest revisions, export receipts и выбранную историю движения; независимое долговременное хранение от локального наличия JPEG/RAW. После VERIFIED и отдельной разрешенной команды удаляются только указанные тяжелые файлы, не история инспекции, индекс, необходимые метаданные или доказательство экспорта. Не удалять автоматически архивные записи; хранение на протяжении службы робота, внешние резервные копии/согласованные SQLite snapshots; политику длительного хранения детальной телеметрии определить отдельно.

| Группа | Архивные поля (кандидаты) |
|---|---|
| Object | Wind farm/site ID, turbine ID, blade ID, inspection region and stable reference frame |
| Mission | Mission ID, session/pass IDs, dates, status/completeness, hardware/software/config revisions |
| Point | Expected and actual longitudinal distance (m), odometry, direction/reference origin, pose and orientation, time, validity and uncertainty |
| Frame | Frame ID, operation ID, point/camera ID, original filename, relative path, exposure time, camera mounting/optical orientation and calibration ID, applied settings/light, size, SHA-256, quality and attempt status |
| Export | Destination/archive ID, receiver path or stable object locator, manifest revision/hash, verified timestamp/receipt, local file present/deleted status |
| History | Selected timestamped odometry/pose/events with coordinate frame, provenance and validity; no raw point cloud/video by default |

Поиск по site/turbine/blade, датам, дистанции с допуском, камере и угловой привязке, включая предыдущие инспекции; индексы по ключам и расстоянию, диапазонные запросы. Имя файла сохраняется, но идентификатор Frame ID и SHA-256 позволяют идентифицировать оригинал даже при переименовании (если сервер сохраняет индекс/хеш). Угловая привязка требует определенных осей, единиц, extrinsics и общей точки отсчета; не обещать точное сопоставление разных миссий только по одометрии. HUD archive read-only search/export of references; разрешённое редактирование пометок изменяет только метаданные; не показывать отсутствующий локальный оригинал как доступный. Точный schema/index и retention OPEN.

Оценка, не измерение: 400 кадров × 6 MB = 2.4 GB JPEG на миссию, при условном бюджете 2 kB на индексированную запись кадра = 0.8 MB каталога. 1000 миссий = 800 MB каталога против 2.4 TB изображений. История движения 1 Hz × 1500 s движения × 100 B = 0.15 MB/миссию без событий полезных данных, плюс SQL overhead; размеры уточнить реальными записями. Никакого непрерывного хранения массивных потоков ради компактного архива.

Media Annotation (HUD-04): существующие метаданные/каталог связывают Annotation ID, стабильный Media/Frame ID, тип, нормированную геометрию исходного изображения, время от начала видео при применимости, комментарий, автора и даты создания/изменения. Оригиналы неизменны, без отдельной БД и копий с нанесённой графикой. Разрешённое редактирование обновляет ревизию экспортируемых метаданных; прежний подтверждённый receipt не подтверждает новые изменения. Хранить пометки/историю метаданных после разрешённого удаления локального файла. Просмотр медиа в Inspections через Storage Service показывает имеющиеся медиа разрешённой области материалов, read-only, без произвольного доступа к путям Linux. Воспроизведение выбранного видео напрямую с Pi, без обязательной записи. Схема/контракты в D02.C, детализация просмотра медиа в HUD-06.

#### J.8.3. High-Speed Data Export

Plan A — USB 3.0 → Gigabit Ethernet adapter через USB3 Hub (или напрямую на начальном стенде); сервисный RJ45 для прямого подключения к ноутбуку или разрешенной сети компании. Встроенный Ethernet выделен для Livox, Wi-Fi — для управления/HUD. Физическое распределение USB приведено в J.9.2. Модель адаптера определяется при закупке по совместимости ARM64, питанию и скорости. Не соединять USB-A host с USB-A host обычным кабелем. Выделенная адресация/маршрутизация, ACL/firewall, без непреднамеренного bridge/forward между сетями LiDAR, оператора и компании; управление и SDH недоступны неавторизованным клиентам.

Резервный вариант Plan B — внешний USB 3.0 SSD, особенно если сеть компании недоступна на месте; безопасное монтирование/отключение, подтверждение хешей и долговременной записи, независимое хранение, не считать переносной диск автоматически подтверждением приема сервером. Wi-Fi 2.4 GHz — резерв для небольших файлов/каталога или при достаточном времени, без обязанности поднимать 5 GHz. Решение о режиме экспорта — через SCH; по умолчанию тяжелая выгрузка после завершения движения/съемки, SRM ограничивает ресурсы, HUD продолжает показывать прогресс и диагностические данные. Параллельная работа сети не гарантирует отсутствие конкуренции за CPU/RAM/NVMe/USB.

Кандидат транспорта локального Linux-экспорта: rsync over SSH с partial/resume либо SFTP после проверки получателя. Серверная синхронизация — утверждённый подход HTTPS REST API по J.8.4. Передача directory tree + manifest; JPEG не перекодировать, избегать дублирующих архивов. Принимающая сторона проверяет SHA-256, комплектность текущей ревизии и подтверждает согласованный durable save; успешное завершение rsync само по себе не VERIFIED. Retain originals until verified and explicit delete. При прерывании возобновлять по IDs/хешам. Сохранять export receipt и локальный архив до удаления; никакого транзита оригиналов через планшет, SCH/SDH/YCL.

Пример 2.4 GB / 5 MB/s = 480 s (8 min), /15 MB/s = 160 s, /80 MB/s = 30 s. 1 GbE = 125 MB/s theoretical line rate, не гарантированная скорость файлов; проверять end-to-end transfer with hashes, encryption, server disk and concurrent workloads. Числа условные. Контроль transfer rate, bytes/files verified, ETA, failures and receiver identity via SDH. При интеграции проверяются повторная съемка, актуальность manifest и комплектность; архив после удаления оригиналов, поиск и восстановление; проводная скорость, изоляция сетей, прерывание передачи и влияние USB/ALFA на управление. Открыто: точный export interface/adapter, external server workflow, physical service port, network plan and receipt semantics.

#### J.8.4. Прямая синхронизация с сервером

19.12.2026 · Утверждённый сценарий; точный API, реализацию транспорта и радиоканалы предстоит проверить. После возвращения робота в зону устойчивого приёма настроенной сети Wi-Fi с интернетом уполномоченный Operator нажимает **Sync to Server** в [Archive → Export](20D_Inspection_Archive.md). Появление сети само по себе выгрузку не запускает. После завершения движения и съёмки Pi 5 подключается к заданному серверу и передаёт необходимые объекты и метаданные напрямую с NVMe. Предусмотреть выгрузку всех ожидающих инспекций с указанием состава, объёма и получателя до запуска. Планшет только передаёт запрос и показывает ход операции. Фоновое зеркалирование на планшет и транзит через него исключены.

Использовать Export Service из J.8.3, в том числе через сервисный USB3→GbE на базе. Доступность и подлинность сервера проверять отдельно от уровня сигнала Wi-Fi. После обрыва догружать недостающие объекты по ID и хешам. Для каждой инспекции показывать отправленный и проверенный объём, а также ошибки. VERIFIED требует подтверждения сервером надёжного сохранения полного комплекта текущей ревизии манифеста. Оригиналы сохранять до отдельного разрешённого удаления. При переподключении HUD состояние задания сохраняется на Pi.

Сохранять точку доступа оператора и изоляцию сетей по [§11](11_Wireless_Communication.md). Кандидат для Wi-Fi — отдельный клиентский интерфейс на втором радиомодуле. В существующем интеграционном прогоне экспорта проверить совместную работу радиоканалов, потерю внешней сети, докачку, подтверждение сервера и отзывчивость HUD. Автоматически роли радиомодулей не менять.

**20.12.2026 — утверждённый контракт синхронизации и хранения.** Один Export Service; авторизованный HTTPS REST API прямой синхронизации. Логические операции Identify, Sync Plan, Upload, Verify/Commit, Receipt, не спецификация endpoints. Pi и получатель хранят долговременные каталоги передач отдельно от физического хранения. Robot ID, Mission ID, стабильный Media ID (связь с Frame ID), имя, размер, SHA-256, ревизия метаданных. Pi сообщает ожидающие объекты/изменения метаданных; получатель проверяет подтверждённую историю и запрашивает только недостающие/неподтверждённые версии, не все отсутствующие старые оригиналы. Физическая доступность отдельно от verified delivery; штатно архивированные/удалённые оригиналы автоматически не пересылаются. Неожиданная потеря или конфликт ID/хеша — расхождение, не штатное хранение.

Получатель принимает временно, самостоятельно проверяет размер и SHA-256, долговременно записывает оригинал и регистрирует commit в каталоге до выдачи receipt объекта. Receipt ID, Server ID, Media ID, hash, size, verified timestamp, storage reference; Mission receipt покрывает текущую ревизию/хеш manifest и подтверждённое покрытие. Успех транспорта/HTTP сам не VERIFIED. Потерянный receipt повторно выдаётся по сохранённой записи без дубля. Частичная передача возобновляется или повторяется по транспорту. Изменённые метаданные/новые кадры требуют проверки текущей ревизии; старый receipt — свидетельство прошлой передачи, не текущей доступности/backup. Штатное удаление не означает текущую полноту доступных оригиналов. Долговременно сохранять ID получателя и receipt на Pi до допуска удаления. Политика серверного хранения, авторизованный API, JSON и устойчивые к прерыванию транзакции — техническая спецификация. Сохранять job state при перезапуске Pi; появление сети само не запускает.

Локальная очистка HUD-06 требует отдельного авторизованного подтверждения, VERIFIED текущей ревизии и подтверждённой сохранности внешней копии; исключить активную Mission, unverified/partial, невыгруженные зависимости и единственные копии. Сохранить каталог, метаданные, аннотации, receipts и backup. При неизвестной доступности не считать удаление безопасным. Без автоудаления оригиналов. См. [детальное проектирование HUD-06](../Build_Development/01_Operator_HUD/InspectionArchive.ru.md).

### J.9. Readable image naming and USB expansion


**21.12.2026 — согласованное дополнение (не реализовано).** Центральный сервер является источником истины Turbine Catalogue. Pi хранит версионированную локальную offline-копию, отдельную по назначению от mission index; стабильные ID объектов и revision каталога фиксируются для каждой Mission. Загрузка Catalogue и синхронизация Mission metadata образуют единую лёгкую операцию, независимую от передачи и верификации оригиналов. Раздельные состояния и receipts не должны означать подтверждение оригиналов при одной лишь синхронизации metadata. Существующие явный запуск, protective guards, аутентифицированный получатель, durable receipts и ограничения удаления сохраняются. См. [Inspection Setup](20A_Inspection_Setup.md) и [Inspection Archive](20D_Inspection_Archive.md). Точная схема Catalogue, update/conflict/resume и API открыты.

#### J.9.1. Image Filename Convention

Нормативная структура: `20261208_ARKONA_WTG014_BL-SN782341_CAM02_A090_D23-5m_F000184.jpg`. Восемь групп разделены `_`: дата съемки YYYYMMDD без времени, название парка, номер турбины, реальный серийный номер лопасти, камера, угол в градусах, дистанция в метрах и номер кадра. Дистанция 23,5 m записывается как `D23-5m`; `/` не используется, поскольку является разделителем пути. Десятичный разделитель внутри группы — дефис, единица ASCII `m`; точное правило округления и кодирования отрицательных/неизвестных значений OPEN. Время и точные физические величины сохраняются в metadata; имя не претендует на точность одометрии. Сохранить исходные строки объекта в метаданных; нормализованный токен не содержит `_` внутри группы, опасных символов и зарезервированных имен. Проверить длину и коллизии на Linux/Windows. Номер F000184 — человекочитаемый последовательный номер (предлагается долговечный сквозной счетчик SQLite, минимум шесть цифр, не сбрасывать при перезапуске; атомарное выделение и проверка конфликтов); внутренний Frame ID остается уникальным и не зависит от имени, например UUID. При восстановлении старой базы не допускать повторного использования идентификаторов/перезаписи. Повторный кадр получает новые идентификаторы; JPEG/RAW/JSON одного кадра имеют одинаковое базовое имя и разные расширения. После commit оригинальное имя не меняется автоматически. Часы и угловая система, правила неизвестных измерений, precision и механизм уникальности при восстановлении — OPEN. Не выдумывать дату, позицию или идентификатор.

При отсутствии серийного номера использовать неизменяемый Blade Record ID в четвёртой группе вместо серийника. В метаданных явно различать эти идентификаторы. Исправление карточки не переименовывает сохранённые файлы.

**Mission registration.** Создать Mission ID при подтверждении, связать запись с Manifest и архивом. Повторный проход сохраняет Mission ID. Применять §20A при неполной документации. Без действующей записи и готовности хранения старт инспекции запрещён. Неизменяемый Blade Record ID связывает материалы даже при неизвестном серийнике. Инспектор в форме и авторизованная сессия учитываются отдельно. Дополнение данных доступно и после первого кадра. Исправление заполненного значения требует отдельного подтверждения и журнала старого и нового значения. Не менять ID, исходные файлы и фактические данные съёмки. Автоматически сохранять проверенное время кадра, камеру, угол, номер, Start Offset, Blade Station и путь по §21 с учётом доступности.

#### J.9.2. USB port allocation and expansion

IADIY ZCM8M30M33QX10 использует UVC USB 2.0. Pi 5 имеет два USB2 и два USB3 (до 5 Gbit/s каждый). Два Pi Zero подключаются непосредственно к USB2, IADIY — непосредственно к USB3 №1 (USB2 link), активный USB3 Hub — к USB3 №2. К хабу подключаются Gigabit Ethernet Adapter, ALFA (при необходимости), внешний USB SSD и сервисные устройства. На начальном стенде допускается подключение Ethernet напрямую без хаба. ALFA backup Wi-Fi и USB DAC backup используют доступные порты хаба при необходимости.

В комплект SubS07 включен официальный Raspberry Pi USB 3 Hub (1 шт.): 4 downstream USB3, upstream до 5 Gbit/s aggregate, optional 5 V / 3 A external input. Не гарантируется 5 Gbit/s на каждом downstream одновременно. Отказ hub затрагивает все его downstream, включая ALFA при использовании в качестве управляющей связи; протестировать watchdog/lease, отсутствие деградации управления при экспорте, отключение/reconnect, power transients. Питание hub от периферийной 5 V шины YPS при подтвержденном токовом бюджете, защитах и исключении back-powering; не подавать на hub 12/18 V. Pi5 USB current budget по документации 600 mA либо 1.6 A при соответствующем high-current configuration (shared with fan); при отдельном Pi5 DC/DC проверить фактическую настройку и доступный ток, не считать 5 A converter гарантией 1.6 A USB. Изолировать VBUS при отдельно запитанных Pi Zero согласно проверенной USB gadget схеме; не соединять два USB host кабелем. В комплект центрального компьютера включить 1 × Raspberry Pi USB 3 Hub и 1 × USB3–Gigabit Ethernet adapter (точная модель адаптера OPEN); закупка по Stage BOM после проверки. Основная конфигурация с hub, прямое подключение без hub допустимо для начального стенда. Проверки: `lsusb -t`, negotiated link speeds, simultaneous cameras/video/export, USB power measurements, hot-plug and fault recovery, operator latency. Не использовать один физический порт одновременно для несовместимых подключений без hub/switching policy. Комплектность и токовый бюджет учитываются в документации центрального компьютера, Master BOM, Resource Map и Power Budget. Проверка 5 V питания, физической интеграции и нагрузки OPEN.

## 19.K — Configuration Management

Цель: менять эксплуатационные настройки без перекомпиляции, не ослабляя аппаратные защиты и не допуская незаметной рассинхронизации. Конкретные схемы, полномочия и диапазоны определяются при реализации.

### K.1. Configuration domains and ownership

| Domain | Содержание | Владелец / доступ |
|---|---|---|
| Factory / Hardware Profile | GPIO, устройство, wiring, допустимые физические пределы, идентификаторы | Developer / квалифицированный сервис, не обычный HUD |
| Calibration | Кинематика, колеса, camera geometry, sensor offsets | Сервис, контролируемая калибровка и версия |
| Safety Policy | Watchdog, ограничения движения, зависимости, пороги защиты | Разработчик/авторизованный сервис; без обхода защит; проверка изменений на стенде |
| Operational Profile | Скорость в пределах разрешенного, шаг съемки, свет, параметры камер | Оператор в разрешенных пределах и состояниях |
| Mission Profile | Object identity, capture plan, примененные ревизии | Robot Logic / оператор до старта, immutable snapshot для миссии |
| HUD / Terminal settings | Компоновка в исходниках и поддерживаемые параметры вида/ввода | Зарегистрированные параметры по ролям; без произвольного импорта макетов |
| Resource / System | SRM, сеть, logging, export, storage policies | Авторизованный сервис; SRM изменяет только проверенные профили |
| Credentials | Пароли, ключи, сертификаты | Отдельное защищенное хранилище, не обычный JSON экспорта, не Git/SDH |

Роли HUD — Operator, Observer и Developer. Service обозначает обслуживание, отдельной роли входа нет. Сервисные операции требуют явных прав Developer. При ошибке билда управление заблокировано; восстановление штатным развёртыванием. См. [§20F](20F_Developer_Console.md).

Предлагается единый Configuration Manager (логический модуль; отдельный процесс не обязателен) для управления ревизиями и транзакциями. Доменные валидаторы и применение остаются за владельцами. Штатные запросы изменений через SCH, конфигурационные сообщения по CONFIG/YCL; Config Manager не становится вторым арбитром. SDH публикует requested/active revision, applied status и диагностические сведения, но не хранит секреты. Аппаратные ограничения, встроенные в MCU/защиту, не отменяются конфигом Pi.

### K.2. Registry, files and precedence

Используется JSON для человекочитаемых конфигураций, JSON Schema (draft 2020-12 кандидат) для структуры/типов, плюс проверка семантики, межполей, аппаратных capabilities и safety policy. Configuration Registry описывает ID, тип, units, range/enum, default, owner, role, apply policy, dependencies, schema version и persistence. Не все параметры доступны через HUD. Не принимать неизвестные поля/enum без явно определенной совместимости. Не подменять отсутствующие критические значения безопасностью, которую не проверили. Defaults поставляются с конкретной версией ПО; рабочие профили в `/etc/yorik/`, state/revisions в `/var/lib/yorik/` (пути кандидаты); зарегистрированные настройки терминала и mission snapshots отдельно; секреты отдельно. Git хранит схемы, эталонные конфиги и миграции, не рабочие пароли/inspection data. Приоритеты: квалифицированные аппаратные и защитные пределы обязательны; заводской baseline → валидированный hardware/calibration profile → рабочие настройки → разрешенные mission overrides. Нижний уровень не отменяет ограничения верхнего. Временная runtime команда не меняет persistent config без отдельного запроса сохранения. Повторный старт восстанавливает настройки, но не старые команды движения/опасные applied outputs.

### K.3. Apply classes and conditions

| Class | Примеры | Условие |
|---|---|---|
| LIVE | Громкость, разрешенные параметры интерфейса | Безопасное применение с ACK |
| HUD source build | Изменения в исходниках, проверка и развёртывание рабочего билда в неподвижности | Без runtime layout editing |
| IDLE_ONLY | Wheel profile, camera setup, шаг новой инспекции | Остановлено; проверка active mission и ресурса, SCH разрешает |
| SERVICE_RESTART | Baud rate, network/service configuration | Управляемая остановка зависимых функций, повторная readiness/lease |
| REBOOT / HARDWARE | Kernel overlay, pinmux, hardware revision | Сервисный режим, backup, перезагрузка/проверка |

Точная классификация каждой настройки OPEN. Изменение калибровки/кинематики не переписывает старую одометрию: новая ревизия, новая привязка или явный переход; активную инспекцию не изменять незаметно. Некоторые настройки требуют остановки и ручного подтверждения, даже если API допускает live update. Параметры safety не доступны как обычные sliders оператора.

### K.4. Transaction and applied revision

1. Запрос через SCH с expected revision, source/role, request ID и предлагаемыми изменениями.
2. Config Manager собирает полный candidate snapshot, проверяет schema, единицы, диапазоны, зависимости, возможности аппаратуры, состояние робота и права. Доменные владельцы предварительно подтверждают возможность применения без side effects.
3. Сохраняет candidate и transaction journal как pending, сохраняет last-known-good. При необходимости SCH удерживает запрет зависимых действий до завершения.
4. Владельцы применяют разрешенную конфигурацию в согласованной последовательности, подтверждают фактическую ревизию/доступное readback, ошибки и состояние. Одно подтверждение доставки не означает применение.
5. Только при подтверждении всех обязательных участников активная ревизия коммитится и публикуется в SDH; при ошибке — контролируемый rollback или safe inhibited state с диагностикой. Не заявлять распределенную атомарность: часть устройств могла применить настройки до отказа. Сверить реальные состояния; при невозможности rollback блокировать зависимые функции до явного восстановления.
6. Для JSON: запись временного файла в том же filesystem, fsync файла, atomic rename, fsync каталога; retained revisions и журнал транзакций для восстановления. SQLite при использовании — отдельные транзакции; общей атомарности с файловой системой/MCU нет. После сбоя reconciliation по фактическим версиям и pending records, не слепое повторение команд. Конкретный механизм commit/recovery и тесты power loss OPEN.

### K.5. Defaults, backup, migration and HUD

Factory defaults — поставляемый версионируемый baseline конкретной аппаратной/программной ревизии, не безусловно безопасный для другой комплектации. Last-known-good — конфиг, подтвержденный для данной системы и зависимостей. Restore/Factory reset — отдельный авторизованный запрос с preview scope, проверкой совместимости и повторной готовностью; не удаляет mission archive, originals или учетные записи автоматически. Backup config с версиями, checksum и timestamp; секреты резервировать отдельно защищенным способом. Импорт сначала staging+validate, не запускать непроверенные команды. При несовместимой схеме — явно версионируемая миграция с backup и validation; неизвестная новая версия не загружается молча. Не сбрасывать конфигурацию на defaults при любой ошибке; аварийное состояние и восстановление по валидной ревизии. HUD показывает только разрешенные настройки, текущее/примененное значение, pending/restart required, units/range, причины отказа. Параметр из Mission Profile не изменяется после начала без отдельной аудируемой процедуры. Изменение настроек журналируется (кто, когда, что, old/new revision, результат, причина; без секретов).

### K.6. Испытания и открытые вопросы

При интеграции проверяются:

- Некорректные типы, диапазоны, неизвестные поля, несовместимая schema.
- Межпараметрические зависимости и аппаратные ограничения.
- Оператор не может менять safety/hardware settings.
- Два конкурентных запроса с одной expected revision.
- Live, idle-only, restart/reboot и блокировка при движении.
- Частичное применение, timeout, rollback, отсутствие readback.
- Прерывание питания на этапах commit/recovery.
- Backup/restore, factory reset без удаления инспекций.
- Совместимость и миграция версий; неправильный hardware profile.
- HUD bindings, mission snapshot, аудит и отсутствие утечек секретов.

Точные схемы Registry/JSON, размещение Config Manager, форматы версий, уровни доступа, диапазоны, группы rollback, хранилище секретов и сроки retention OPEN. Реализация нарастает по SubS. Аппаратные и программные испытания не проводились.

### K.7. Дополнение Settings (D02.B.10)

[Детальное проектирование HUD-07](../Build_Development/01_Operator_HUD/Settings.ru.md) определяет логические Hardware, Calibration, Safety, Operational, Mission, Terminal, HUD и System profiles, не обязательно отдельные файлы. Общие Apply/Discard, черновик между вкладками, Applied/Draft/Pending/Restart Required/Error, readback владельца и действующие проверки ревизий/допуска. Factory Default, Active Configuration, Last Known Good и ограниченная история. Версионированный JSON без секретов; восстановление группы/допустимого набора с сохранением архива/аккаунтов/истории и квалифицированных пределов. Import preview и проверка до Apply, безопасное согласование при отказе, без обещания межустройственной атомарности. PIN/сессия Developer, роль/Lease, TAKE CONTROL/RELEASE CONTROL и Logout по §20B/20C; штатный shutdown §19.L без изменений (без автоматического обесточивания). Forget внешней сети касается только выбранной сохранённой сети; сохранять Operator AP и предыдущую рабочую конфигурацию для Recovery. Контракты/диапазоны/retention в D02.C.

## 19.L — Boot, Shutdown & Watchdogs

### L.1. Power lifecycle and startup

Различать POWER_OFF (AUX отключен, тяговый домен может быть запитан), POWER_ON, OS_BOOT, SYSTEM_INIT, DEVICE_INIT, SELF_TEST, STANDBY, OPERATIONAL, SHUTTING_DOWN, HALTED (Linux завершил работу, питание еще присутствует). Это рабочие имена фаз питания/загрузки, не окончательная FSM Robot Logic; faults, severity, restrictions, operating modes — отдельные признаки. После любого cold boot, reboot, watchdog reset и reconnect штатное движение запрещено, старые lease/setpoints не восстанавливаются. Физические safe defaults должны действовать до запуска Linux/MCU и во время reset, не полагаться на GPIO initialization. Проверить порядок появления/исчезновения обоих доменов, brownout, подтяжки и back-powering. YPS AUX и DJI traction имеют отдельные силовые цепи, раздельные GND_DJI и GND_AUX; выключение YPS не отключает тягу. YBMS автономные защиты работают независимо от MCU диагностики и его питания 5 V.

```mermaid
flowchart TD
  P["Power applied / safe defaults"] --> OS["Linux boot / NVMe"]
  OS --> CORE["Core init: SDH / SCH / SSM / CM / Monitor"]
  CORE --> DEV["Device init / identity / protocol"]
  DEV --> CHECK["Self-test / recovery / config readback"]
  CHECK --> READY["SSM assessment / readiness matrix"]
  READY --> ST["STANDBY / motion inhibited"]
  ST -->|"New authorized request only"| OP["Permitted operation"]
  OP -->|"Stop / fault / shutdown"| ST
```

Systemd запускает native services и согласованно управляет контейнером, независимо от GUI и login. `After=` задает порядок, `Requires=`/`Wants=` зависимости; `Type=notify`, `READY=1`, `TimeoutStartSec`, `Restart=on-failure` кандидаты. Process Ready не равно Hardware Ready и Operation Permitted. Инициализацию независимых ресурсов выполнять параллельно с ограничениями и таймаутами, не бесконечно блокировать boot. HUD и диагностика доступны по возможности при отказе некритичных устройств. Readiness matrix зависит от активного hardware/stage profile, capabilities, свежих данных, примененных конфигураций, safety inhibits. Отсутствующий на данном этапе компонент не является неисправностью, но зависимая функция недоступна; Тестовые данные не разрешают опасные действия физической платформы. Отдельно проверять E-STOP, storage mount/recovery, identity, протоколы, health/heartbeat, реальные feedback. Только SCH авторизует операции. Boot Report: Boot ID, время/источник, известная причина reset (иначе UNKNOWN), версии/конфиги, hardware discovery, длительность/результаты этапов, состояние storage/recovery, safety/readiness, ресурсы. Сохранять историю запуска, прерванные миссии и незавершенные транзакции; не возобновлять движение автоматически.

### L.2. POWER and E-STOP

Штатная кнопка Raspberry Pi 5 и HUD Shutdown Robot — единственные штатные операторские способы выключения. Внешний J2, подсветка, дополнительный силовой контроллер, GPIO poweroff, аппаратный Shutdown ACK, самоподхват и автоматическое снятие AUX не проектируются. Проверить штатную маршрутизацию события кнопки и EEPROM; принудительное длительное выключение Pi не является безопасным shutdown и может терять данные. При отсутствии питания AUX оператор подаёт питание вручную.

E-STOP: механическая фиксация, один NC-вход GPIO Pi 5, логика 3,3 V, входная защита и BCM TBD. P0 удерживаемый программный запрет, stop motion, остановить инспекцию/PTZ, безопасный свет при допустимости, сохранить видео/телеметрию по возможности. Электрическая защита имеет приоритет. E-STOP не равен poweroff. Освобождение кнопки не снимает все запреты: повторная проверка + явное восстановление + новая команда. Независимый traction inhibit не проектируется; STOP при отказе Pi/CAN не гарантирован. До проверки реакции DJI и условий извлечения — только защищённый стенд.

### L.3. Normal shutdown

Два штатных операторских интерфейса: HUD Shutdown Robot и короткое нажатие штатная кнопка Pi. Оба должны инициировать одну последовательность безопасного завершения сервисов, используя штатные механизмы systemd и SCH, без отдельного аппаратного контроллера. При низком энергетическом резерве предупреждать оператора и применять ограничения движения; штатный shutdown запрашивает оператор. Не требуется отдельный процесс Shutdown Coordinator: достаточно логики последовательности в существующем сервисе и systemd. Запретить новые операции, отозвать motion lease, остановить миссию и движение, проверить доступную обратную связь и защитное состояние тяги. Не считать отправку STOP доказательством остановки. Прекратить новые captures, завершить или зафиксировать pending operations, сохранить originals/metadata/manifest, SQLite и критические события. Неподтвержденные удаленные файлы сохранить в persistent spool либо отметить неопределенность. Перевести свет/PTZ/ESP32 в согласованное безопасное состояние; штатно завершить работу Pi Zero и Pi5. При сбое сообщить оператору, удерживать защитные запреты, не объявлять неподтвержденное завершение успешным. Использовать стандартный Linux poweroff; не вызывать привилегированную команду напрямую из браузера. После HALTED питание AUX остается включенным; оператор самостоятельно отключает его при необходимости. При ручном отключении убедиться в завершении работы компьютеров доступным проверенным способом; отдельные аппаратные линии ACK не проектируются. Потеря сети сама по себе не доказывает завершение Linux. Независимые электрические защиты могут сработать немедленно, а тяговая безопасность не зависит от выключения AUX.

```mermaid
flowchart TD
  HUD["HUD Shutdown"] --> I["Inhibit motion / stop mission"]
  PB["Native Pi 5 power button"] --> I
  I --> D["Save / reconcile inspection data"]
  D --> P["Peripheral safe state / Pi Zero shutdown"]
  P --> H["Pi5 Linux poweroff"]
  H --> S["HALTED / AUX remains powered"]
  S --> M["Manual power removal when needed"]
```

Shutdown status публикуется до завершения связи. Сохранить резерв энергии для штатного завершения Linux по измерениям; hot swap не является shutdown при стабильном питании. Потеря HUD сама по себе не инициирует shutdown: отозвать ручной lease и применить защитную политику. E-STOP, reboot, forced Pi off и независимая электрическая защита — отдельные функции.

**Стендовый scope (утверждённый R04 follow-up C):** до квалификации движения и периферии Inspector или Developer с действующим Control Ownership может запросить Shutdown/Reboot Pi 5 через `system.power` в Command Registry 5 и существующий Control WSS. Единственный владелец допуска — SCH: подтверждённый логический IDLE, отсутствие незавершённых команд, актуальное подтверждение Storage settled; после допуска ограждение новых операций и новое фактическое наблюдение Storage перед штатным запросом systemd/login1. Без нового сервиса, привилегий Web и прямого REST dispatch. Boot-scoped fence допуска/неопределённости сохраняется при перезапуске процесса; без автоматического повторения/снятия при отказе, локальная проверка и новый boot. Принятие запроса OS не означает физический HALTED. Полное выключение робота и маршрутизация штатной кнопки Pi выше остаются до квалификации.

### L.4. Watchdog hierarchy and recovery

| Layer | Responsibility / action |
|---|---|
| Command expiry / Control Lease | SCH and local executor reject expired/old-generation commands, stop authorized motion on lease loss; local software watchdog, subject to verified DJI failure behavior |
| Device link watchdog | Motion/Peripheral/PTZ etc. assess monotonic age, local safe behavior; MCU UART watchdog independent of Pi; DJI hardware watchdog availability OPEN |
| Service progress watchdog | `WatchdogSec=` + `sd_notify(WATCHDOG=1)` where implemented; verify actual critical-loop progress, not heartbeat thread alone; bounded restart/backoff and fault latch |
| System watchdog | Linux `/dev/watchdog*`, systemd `RuntimeWatchdogSec=` candidate after verifying Pi5 hardware/driver; reset OS on missed servicing, not guaranteed actuator stop |
| MCU watchdog | ESP-IDF IWDT/TWDT, reset/panic policy qualified; output safe during reset and boot, no replay of stale outputs; YBMS protection independent of diagnostics |
| Independent hardware protection | No independent traction inhibit; YPS/YBMS autonomous electrical protections not delayed by software |

Watchdog thresholds are distinct from freshness limits, command deadlines, heartbeat periods and start/stop timeouts. Derive motion timing from hazard assessment and measured worst-case end-to-end delays, braking and clearance; e.g. travel before braking = v × latency; at 0.8 m/s, 250 ms means 0.20 m before actual braking (illustration only, not a threshold). Numeric thresholds are determined from measurements. Validate load, scheduler, UART/CAN queue, network, startup and recovery; timeout must not be blindly enlarged to hide problems. Systemd service watchdog can restart failed service; hardware watchdog resets Pi only if supported/configured and cannot guarantee traction stop. Never feed watchdog merely from a timer thread when essential work is stuck. Local watchdog independence of SCH/SDH/SSM matters; watchdog cannot operate if its own process/MCU is dead, so lower independent layers required. Recovery: detect → inhibit/protect → log known cause → bounded restart → identify/reconcile actual state → readiness + explicit authorization; no old lease/movement, no automatic rearm from E-STOP or critical latch. Reboot loops stop repeated service restarts and expose failure; policy for repeated full-system reset OPEN. During intended shutdown/reboot explicitly coordinate watchdog servicing/disable policy; never mask motion safety. Debug/JTAG behavior and watchdog configuration tested in production profile separately.

### L.5. Diagnostic and qualification plan

Проверки при интеграции: Cold boot, AUX/DJI different order, missing components and stage profile; Safe output states during boot/reset/brownout, no unexpected motion; Core readiness, optional failure, boot timeout and Boot Report; HUD / штатная кнопка Pi short request, repeated request, shutdown while active mission; Stop confirmation failure and actual DJI response under CAN/Pi loss; Pi Zero spool, database/file commit, normal Linux shutdown; Stuck service/critical loop despite helper heartbeat, bounded restart; Pi OS hardware watchdog and ESP32 IWDT/TWDT on protected stand; Lease expiration, lost data/link, stale commands after recovery; E-STOP open wire, release without auto motion, safe light; Low energy warning, hot swap and urgent electrical fault; Poweroff/reboot cycles, manual power removal, backfeed, recovery of interrupted data.

Before mobile test verify actual stop, electrical protection and extraction; initial test with wheels lifted/secured and safe power cutoff. Measure maximum boot/shutdown times, reset causes, progress heartbeats, queue age, watchdog activations, restart counters, applied safe states, shutdown results and rail state where available. Use external observation for process/OS health; a failed node cannot reliably report own failure.

Открытые вопросы: маршрутизация штатной кнопки Pi, `/dev/watchdog`, EEPROM, выключение Pi Zero/Pi5, фактический DJI stop on CAN/Pi loss, safe PTZ/light state, timeouts, power budget и зависимости shutdown.

## 2. Параметры, определяемые при интеграции

Критические вопросы: фактическое поведение DJI при отказе CAN/Pi 5, безопасные состояния выходов, интеграция штатной кнопки Pi с Linux shutdown. Независимая аппаратная остановка тяги не предусмотрена. До проверки безопасной реакции тяги и условий извлечения — только защищённый стенд. Аппаратные и нагрузочные испытания пока не выполнены.

При подключении подсистем уточняются версии ПО, аппаратная совместимость CAN/CSI/USB/audio, GPIO и overlays, форматы и параметры протоколов, сетевые ограничения, время актуальности данных, правила clock sync, очереди, настройки навигации и ресурсы, параметры хранилища и экспорт, совместимость терминалов. Не трактовать отсутствие данных как отсутствие неисправности или препятствий. Конкретные таймауты и схемы интерфейсов фиксируются по результатам измерений.

Порядок интеграции и стендовые ограничения — [18_System_Integration.md](18_System_Integration.md). SubS01 → SubS07+YAS → SubS06 → SubS05 → SubS04 → SubS03 → SubS02. До автономного питания AUX используется лабораторный источник, тяга питается от отдельной DJI battery.

KISS: функциональные границы SCH/SDH/SSM/SRM/YCL/HAL/Robot Logic/YAS сохраняются; физические процессы и потоки разделяются по измеренной нагрузке и необходимости локализации отказов. Native systemd, изолированный ROS 2 Navigation container, SQLite. Без отдельной симуляционной среды, digital twin, обязательного CI/CD или дополнительных сервисов без необходимости. Диагностика использует SDH/SSM/HUD, с источником, timestamp, unit, validity, N/A для неподдерживаемых параметров, ограниченными журналами. Детальная Robot Logic разрабатывается отдельно.

## 3. Источники и связанные документы

Документация используемых технологий и библиотек. Точные версии зависимостей фиксируются при интеграции соответствующей подсистемы.

- [Raspberry Pi OS](https://www.raspberrypi.com/software/operating-systems/), [Raspberry Pi camera software](https://www.raspberrypi.com/documentation/accessories/camera-software.html), [Picamera2](https://github.com/raspberrypi/picamera2)
- [Linux SocketCAN](https://docs.kernel.org/networking/can.html), [GPIO character device](https://docs.kernel.org/userspace-api/gpio/chardev.html), [clock_gettime](https://man7.org/linux/man-pages/man3/clock_gettime.3.html)
- [ROS 2 Jazzy](https://docs.ros.org/en/jazzy/), [ROS 2 on Raspberry Pi](https://docs.ros.org/en/jazzy/How-To-Guides/Installing-on-Raspberry-Pi.html), [REP-2000](https://reps.openrobotics.org/rep-2000/), [Nav2](https://docs.nav2.org/)
- [Livox Mid-360L specs](https://www.livoxtech.com/mid-360l/specs), [Livox SDK2](https://github.com/Livox-SDK/Livox-SDK2), [Livox ROS Driver 2](https://github.com/Livox-SDK/livox_ros_driver2)
- [PCL](https://pointclouds.org/), [KISS-ICP](https://github.com/PRBonn/kiss-icp), [small_gicp](https://github.com/koide3/small_gicp), [FAST-LIO CXX](https://github.com/CU-Robotics/FAST_LIO_CXX)
- [Docker resource constraints](https://docs.docker.com/engine/containers/resource_constraints/), [host networking](https://docs.docker.com/engine/network/drivers/host/), [docker update](https://docs.docker.com/reference/cli/docker/container/update/)
- [ZeroMQ Guide](https://zguide.zeromq.org/), [Advanced Pub-Sub](https://zguide.zeromq.org/docs/chapter5/), [Protocol Buffers](https://protobuf.dev/), [GStreamer shared memory](https://gstreamer.freedesktop.org/documentation/shm/)
- [VS Code Remote SSH](https://code.visualstudio.com/docs/remote/ssh), [ESP-IDF](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/), [Waveshare Bus Servo Adapter](https://www.waveshare.com/wiki/Bus_Servo_Adapter_%28A%29)

- [systemd.service](https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html), [systemd.resource-control](https://www.freedesktop.org/software/systemd/man/latest/systemd.resource-control.html), [sd_notify](https://www.freedesktop.org/software/systemd/man/latest/sd_notify.html), [ZeroMQ context/thread safety](https://zeromq.github.io/libzmq/zmq.html), [ZeroMQ sockets](https://libzmq.readthedocs.io/en/latest/zmq_socket.html)

- [Protobuf language guide](https://protobuf.dev/programming-guides/proto3/), [Protobuf best practices](https://protobuf.dev/programming-guides/dos-donts/), [ESP-IDF UART ESP32-S3](https://docs.espressif.com/projects/esp-idf/en/release-v5.5/esp32s3/api-reference/peripherals/uart.html), [MDN WebSocket](https://developer.mozilla.org/en-US/docs/Web/API/WebSocket)

- [SQLite WAL](https://www.sqlite.org/wal.html), [SQLite PRAGMA synchronous](https://www.sqlite.org/pragma.html#pragma_synchronous), [Linux ext4 journaling](https://docs.kernel.org/filesystems/ext4/journal.html), [fsync](https://man7.org/linux/man-pages/man2/fsync.2.html), [journald.conf](https://www.freedesktop.org/software/systemd/man/latest/journald.conf.html)

- [SQLite query planner / indexes](https://www.sqlite.org/queryplanner.html), [PostgreSQL architecture](https://www.postgresql.org/docs/current/tutorial-arch.html), [Raspberry Pi 5 interfaces](https://www.raspberrypi.com/documentation/computers/sbcs.html), [rsync manual](https://rsync.samba.org/ftp/rsync/rsync.1.html)

- [IADIY ZCM8M30M33QX10 — USB 2.0](https://www.iadiy.com/8M-Zoom-camera-module-ZCM8M30M33QX10), [Raspberry Pi USB Hub](https://www.raspberrypi.com/documentation/accessories/usb.html), [Raspberry Pi power requirements](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html), [Windows file naming](https://learn.microsoft.com/en-us/windows/win32/fileio/naming-a-file)

- [JSON Schema 2020-12](https://json-schema.org/draft/2020-12), [Linux rename(2)](https://man7.org/linux/man-pages/man2/rename.2.html), [Linux fsync(2)](https://man7.org/linux/man-pages/man2/fsync.2.html)

- [Raspberry Pi power button / J2](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html#power-button), [systemd system configuration / hardware watchdog](https://www.freedesktop.org/software/systemd/man/latest/systemd-system.conf.html), [Raspberry Pi overlays](https://github.com/raspberrypi/firmware/blob/master/boot/overlays/README), [ESP-IDF ESP32-S3 watchdogs](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-reference/system/wdts.html)

Связанные проектные документы: [05_Inspection_Cameras.md](05_Inspection_Cameras.md), [14_Power_System.md](14_Power_System.md), [15_Battery_Management_System.md](15_Battery_Management_System.md), [16_Safety_and_Diagnostics.md](16_Safety_and_Diagnostics.md), [17_Audio_System.md](17_Audio_System.md), [18_System_Integration.md](18_System_Integration.md). Детальная архитектура HUD и Robot Logic описывается в отдельных главах. Точный DJI CAN reference и его версия определяются при реализации SubS01. Fully Kiosk Browser — кандидат для терминала.

[Mission Lifecycle](../Build_Development/01_Operator_HUD/MissionLifecycle.ru.md) — итоговая логика D02.B имеет приоритет.
