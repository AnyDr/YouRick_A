# 04 — Communication Buses

## 1. Назначение и архитектура

Коммуникационная инфраструктура YORIK-A связывает Raspberry Pi 5 с тяговой системой, камерами, навигацией, исполнительными механизмами и контроллером периферии. Для каждой подсистемы выделяется собственный интерфейс; подключение осуществляется без внутренних USB-хабов, Ethernet-коммутаторов, PCIe-коммутаторов и CSI-мультиплексоров.

| Подсистема | Интерфейс Raspberry Pi 5 | Назначение |
|---|---|---|
| DJI Motion Controller | Изолированный CAN через SPI | Команды движения, телеметрия |
| Livox Mid-360L | Ethernet | Пространственные данные |
| Инспекционные камеры №1–2 | MIPI CSI | Локальная съёмка |
| Камерные узлы №3–4 | USB 2.0 Gadget Ethernet | Управление и передача кадров |
| Course / Zoom Camera | USB 3.0 UVC | Видео и управление камерой |
| Pan-Tilt | UART0 | Управление сервоприводами |
| ESP32-S3 | UART2 | Команды и телеметрия периферии |
| NVMe SSD | PCIe 2.0 ×1 | Хранение данных |
| Operator Terminal | Wi-Fi | Web HMI |
| ALFA AWUS036AXM | USB 3.0 (Plan B) | Альтернативный Wi-Fi |
| Локальная диагностика | I²C (резерв) | Возможное расширение |

```mermaid
flowchart LR
    PI["Raspberry Pi 5"]
    PI <-->|SPI| HAT["Isolated CAN FD HAT"]
    HAT <-->|Classical CAN| DJI["DJI Motion Controller"]
    PI <-->|Ethernet| L["Livox Mid-360L"]
    PI <-->|CSI 0 / 1| CAM["2 × IMX708"]
    PI <-->|USB 2.0 × 2| Z["2 × Pi Zero 2 W"]
    Z <-->|CSI| ZC["2 × IMX708"]
    PI <-->|USB 3.0| U["Course / Zoom Camera"]
    PI <-->|UART0| S["Bus Servo Adapter A"]
    PI <-->|UART2| E["ESP32-S3"]
    PI <-->|PCIe| N["NVMe SSD"]
    PI <-->|Wi-Fi| T["Operator Terminal"]
    PI -.- W["USB Wi-Fi Plan B"]
    PI -.- I["I²C reserve"]
```

Схема показывает функциональные связи, а не электрическую распиновку.

## 2. CAN — тяговая система

**Plan A:** Waveshare 2-CH CAN FD HAT (MCP2518FD, два изолированных CAN-канала).

**Plan B:** более компактный CAN-интерфейс с гальванической развязкой, если компоновка потребует уменьшения габаритов. Конкретная модель Plan B не выбрана.

| Параметр | Конфигурация YORIK |
|---|---|
| CAN 0 (физический канал HAT) | DJI Motion Controller |
| CAN 1 (физический канал HAT) | Резерв, без обязательной нагрузки |
| Протокол DJI | Classical CAN, без CAN FD |
| Скорость DJI | 1 Mbit/s — предварительный ориентир для интеграции |
| Интерфейс Linux | SocketCAN |
| Развязка | Обязательная, между доменами GND_DJI и GND_AUX |
| Режим платы | Mode A: раздельные SPI0 и SPI1 |
| Программный референс | [robomaster_can_controller](https://github.com/iml130/robomaster_can_controller), MIT |

Названия `can0` и `can1` в Linux необходимо сопоставить с физическими каналами HAT. Согласование CAN, распиновку разъёма DJI, скорость и поведение при потере связи уточняем при интеграции. Не добавлять терминаторы автоматически: учитывать уже существующее согласование шины. При необходимости опорная земля CAN подключается только к изолированной стороне трансивера. Не объединять GND_DJI и GND_AUX через проводку, экраны, крепления или внешние устройства.

Подробное описание тяговой системы: [01_Chassis.md](01_Chassis.md).

## 3. Распределение GPIO

Карта для Plan A, Waveshare 2-CH CAN FD HAT в штатном Mode A. Нумерация GPIO — BCM, Pin — номер контакта 40-pin разъёма Raspberry Pi 5.

| Подсистема | Сигнал | GPIO BCM | Pin |
|---|---|---:|---:|
| CAN 0 / SPI0 | MOSI | 10 | 19 |
| CAN 0 / SPI0 | MISO | 9 | 21 |
| CAN 0 / SPI0 | SCLK | 11 | 23 |
| CAN 0 / SPI0 | CE0 | 8 | 24 |
| CAN 0 | IRQ | 25 | 22 |
| CAN 1 / SPI1 | MOSI | 20 | 38 |
| CAN 1 / SPI1 | MISO | 19 | 35 |
| CAN 1 / SPI1 | SCLK | 21 | 40 |
| CAN 1 / SPI1 | CE0 | 18 | 12 |
| CAN 1 | IRQ | 24 | 18 |
| Pan-Tilt / UART0 | TX | 14 | 8 |
| Pan-Tilt / UART0 | RX | 15 | 10 |
| ESP32-S3 / UART2 | TX | 4 | 7 |
| ESP32-S3 / UART2 | RX | 5 | 29 |
| I²C (резерв) | SDA | 2 | 3 |
| I²C (резерв) | SCL | 3 | 5 |

Из 26 обычных GPIO распределены или зарезервированы 16; остаются 10 потенциально свободных: GPIO6, 7, 12, 13, 16, 17, 22, 23, 26, 27. GPIO0/1 (ID_SD/ID_SC) не включаются в этот резерв. Device Tree, дополнительные SPI Chip Select и особенности ревизии платы могут уменьшить доступный ресурс.

Для Pi 5 предусмотрены overlays `uart0-pi5` и `uart2-pi5`; аппаратный flow control не используется. При выборе ОС проверяем наличие overlays, конфигурацию SPI/CAN и отсутствие назначения одного контакта нескольким функциям. Сервисную консоль не направляем на UART0 или UART2.

Необходим физический доступ к свободным GPIO после монтажа HAT (подходящий проходной разъём или breakout). Окончательная монтажная карта зависит от фактической ревизии платы и конфигурации Linux.

## 4. UART0 — Pan-Tilt

**Plan A:** Waveshare Bus Servo Adapter (A), два адресуемых сервопривода ST3215 (Pan и Tilt). Адаптер используется в режиме UART, с перемычкой в положении A.

| Raspberry Pi 5 | Bus Servo Adapter (A) |
|---|---|
| GPIO14 / TX, Pin 8 | TX по маркировке адаптера |
| GPIO15 / RX, Pin 10 | RX по маркировке адаптера |
| GND, например Pin 6 | GND |

Для данного адаптера производитель указывает соединение одноимённых контактов TX–TX и RX–RX. Это не универсальное правило для UART. Перед подключением проверяем маркировку, ревизию и совместимость уровней 3,3 V на стороне Pi; при необходимости предусматриваем согласование уровней. Питание приводов — отдельная ветвь 12 V, не GPIO Raspberry Pi. Не соединять силовые выходы питания адаптера с шиной 5 V Pi без отдельного согласования схемы.

```mermaid
flowchart LR
    P["Raspberry Pi 5 / UART0"] <-->|"TX, RX, GND"| A["Bus Servo Adapter A"]
    A <-->|"Servo Bus"| S1["ST3215 Pan"]
    S1 <--> S2["ST3215 Tilt"]
    V["12 V actuator branch"] --> A
```

Сервоприводы получают уникальные адреса. Настройки шины, команды и ограничения движения описываются в [07_Pan_Tilt.md](07_Pan_Tilt.md).

## 5. UART2 — Peripheral Controller

ESP32-S3-WROOM-1-N16R8 используется на готовой development board со штатным стабилизатором и предусмотренным производителем входом питания **5 V DC**. Голый модуль с внешней подачей 3,3 V не является выбранной конфигурацией. Точная модель DevKit и её выводы определяются в разделе периферийного контроллера.

| Raspberry Pi 5 | ESP32-S3 DevKit |
|---|---|
| GPIO4 / TX, Pin 7 | RX выбранного аппаратного UART |
| GPIO5 / RX, Pin 29 | TX выбранного аппаратного UART |
| GND (например Pin 39) | GND |
| Не подключается к питанию ESP через UART | 5 V от защищённой ветви периферии |

**Питание платы 5 V не означает UART 5 V.** Сигнальные уровни между Pi и ESP32-S3 — 3,3 V. Контроллеры принадлежат одному вспомогательному электрическому домену. Исключить обратную подпитку через сигнальные линии при отключении одного из узлов; питание DevKit организовать по документации конкретной платы, включая режим USB-программирования.

```mermaid
flowchart LR
    P["Pi 5 / UART2"] -->|"TX GPIO4 → RX, 3.3 V"| E["ESP32-S3 DevKit"]
    E -->|"TX → RX GPIO5, 3.3 V"| P
    P ---|"Common GND_AUX"| E
    V["5 V peripheral supply"] --> E
    E --> L["Lighting / sensors / peripheral I/O"]
```

Протокол обмена должен поддерживать двусторонние команды и телеметрию, проверку целостности, heartbeat, подтверждение критических команд, восстановление соединения и безопасное состояние периферии при потере связи. Скорость, формат сообщений, назначение выводов ESP и таймауты определяются в [13_Peripheral_Controller.md](13_Peripheral_Controller.md) и [18_Software_Architecture.md](18_Software_Architecture.md).

## 6. USB — камерные узлы и резерв связи

| Порт | Устройство | Назначение |
|---|---|---|
| USB 2.0 №1 | Raspberry Pi Zero 2 W №1 | Gadget Ethernet, камера №3 |
| USB 2.0 №2 | Raspberry Pi Zero 2 W №2 | Gadget Ethernet, камера №4 |
| USB 3.0 №1 | Course / Zoom Camera | UVC |
| USB 3.0 №2 | ALFA AWUS036AXM | Wi-Fi Plan B; свободен в Plan A |

Камерные узлы имеют уникальные постоянные идентификаторы и отдельные сетевые подключения. Порядок перечисления устройств не должен влиять на их идентификацию. Предусматривается автоматическое восстановление соединения.

Питание USB-устройств должно учитывать общий токовый бюджет Pi 5. При независимом питании камерных узлов исключить обратную подпитку через VBUS с сохранением работоспособности USB-соединения. При Wi-Fi Plan B все четыре USB-порта заняты. USB-хабы в текущей архитектуре не предусматриваются.

См. [05_Inspection_Cameras.md](05_Inspection_Cameras.md), [06_Course_and_Zoom_Camera.md](06_Course_and_Zoom_Camera.md), [11_Wireless_Communication.md](11_Wireless_Communication.md) и [14_Power_System.md](14_Power_System.md).

## 7. Ethernet и адресация

Штатный Gigabit Ethernet Raspberry Pi 5 выделяется под прямое подключение Livox Mid-360L. Внутренний Ethernet-коммутатор не требуется. Gigabit обозначает интерфейс Pi, а не обязательную скорость линка самого LiDAR.

| Логическая сеть | Назначение |
|---|---|
| ETH | LiDAR; статическая адресация |
| USB ETH 1 | Camera Node 1 |
| USB ETH 2 | Camera Node 2 |
| WLAN | Operator Terminal / Web HMI |

Используются непересекающиеся IP-подсети. Маршрутизация и доступ к сервисам контролируются главным компьютером; не создавать случайный общий bridge между интерфейсами. Конкретная адресация и сетевые настройки относятся к программной архитектуре.

## 8. MIPI CSI, PCIe и I²C

| Интерфейс | Назначение |
|---|---|
| CAM/DISP 0 | IMX708 №1 |
| CAM/DISP 1 | IMX708 №2 |
| PCIe 2.0 ×1 | Pimoroni NVMe Base PIM699 / SSD 1 TB |
| I²C, GPIO2/3 (Pin 3/5) | Резерв для локальной диагностики |

Оба MIPI-интерфейса и внешний PCIe полностью выделены указанным подсистемам. Встроенный дисплей не предусмотрен. I²C оставляем доступным, без обязательных устройств; основную периферию обслуживает ESP32-S3. При подключении I²C соблюдать уровни 3,3 V и проверять подтяжки. FFC-кабели фиксируются с учётом допустимого радиуса изгиба и вибраций.

## 9. Ресурсы, надёжность и диагностика

| Ресурс | Используется / доступно |
|---|---|
| MIPI CSI | 2 / 2 |
| USB 2.0 | 2 / 2 |
| USB 3.0 | 1 / 2 в Plan A; 2 / 2 в Wi-Fi Plan B |
| Ethernet | 1 / 1 |
| External PCIe | 1 / 1 |
| GPIO | 16 / 26 распределено или зарезервировано (до учёта pinmux) |

Разделять силовую и сигнальную проводку, обеспечивать механическую фиксацию разъёмов и сохранять электрическую изоляцию тягового домена. При вводе в эксплуатацию проверяем одновременную работу CAN, UART0, UART2, камер, LiDAR и NVMe, доступность GPIO, отсутствие обратной подпитки, поведение при обрыве связи и восстановление интерфейсов.

В Web HMI и системные журналы передаются состояние CAN (включая Bus-Off), ошибки передачи, состояние UART и heartbeat ESP32, доступность камерных узлов и LiDAR, сетевые ошибки. Отказ некритичного устройства не должен автоматически вызывать перезапуск всей системы. Потеря связи с тяговой системой обрабатывается согласно [16_Safety_and_Diagnostics.md](16_Safety_and_Diagnostics.md) и [19_Robot_Logic.md](19_Robot_Logic.md).

## 10. Комплектация и технические источники

| Компонент | Количество | Назначение |
|---|---:|---|
| Waveshare 2-CH CAN FD HAT | 1 | CAN Plan A |
| Waveshare Bus Servo Adapter (A) | 1 | Pan-Tilt Plan A |
| ESP32-S3-WROOM-1-N16R8 DevKit с входом 5 V | См. раздел 13 | Peripheral Controller |
| CAN, UART, USB, Ethernet и FFC-кабели | По компоновке | Межсистемные соединения |
| Проходной GPIO-разъём / breakout | По компоновке | Доступ к свободным контактам |

Комплектующие, принадлежащие другим подсистемам, не являются дополнительными позициями к их BOM.

- [Waveshare 2-CH CAN FD HAT — продукт](https://www.waveshare.com/product/raspberry-pi/hats/2-ch-can-fd-hat.htm) и [руководство](https://www.waveshare.com/wiki/2-CH_CAN_FD_HAT).
- [Waveshare Bus Servo Adapter (A) — руководство](https://docs.waveshare.com/Bus_Servo_Adapter_A) и [подключение](https://docs.waveshare.com/Bus_Servo_Adapter_A/Product-Wiring-Example).
- [Raspberry Pi — конфигурация интерфейсов](https://www.raspberrypi.com/documentation/computers/configuration.html).
- [Raspberry Pi — Device Tree overlays](https://github.com/raspberrypi/firmware/blob/master/boot/overlays/README).
- [robomaster_can_controller — GitHub, MIT](https://github.com/iml130/robomaster_can_controller).
