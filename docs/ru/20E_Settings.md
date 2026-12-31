# 20E — Settings (HUD-07)

> **Статус реализации (24.12.2026):** существующий код — единственный источник истины о поведении Preview. [Актуальный checkpoint](../../web/Developing.md). Ниже — проектные требования к полной системе, не доказательство реализации или квалификации.

Русский · [English](../en/20E_Settings.md)

> YORIK-A · Rev. 1.0 · Настройки робота и терминала; функциональный минимум на основе 19.K, 20 и 20B. Макет не задаёт реальные физические пределы.

![Settings](../assets/20E_HUD_assets/20E_01_Settings.svg)



## Актуальный визуальный референс

**Граница реализации Motion:** действует только boot-local выбор Max Speed в SCH через Main HUD (25/50/75/100%, по умолчанию 25%). Developer-настройки геометрии, Expo, углового предела, сохранения/значений по умолчанию и альтернативных колёс ниже — проектные/TEST до отдельной интеграции; текущие параметры Drive/Turn/Slide заданы в проверенных исходниках, а не действующих настройках. Отдельной LIVE-настройки yaw нет.

> **Визуальная реализация · 0.1.11-dev · 21.12.2026.** Скриншоты iPad предоставлены владельцем. TEST fixtures не являются измерениями робота или разрешением управления. Значения LIVE · OS относятся к моменту снимка. Скриншоты не подтверждают работоспособность оборудования, управления, транспорта, хранения или safety. Прежние SVG ниже — исторические проектные референсы, не актуальные скриншоты.

![Operation](../assets/HUD/Screenshots/IMG_2283.png)

![Vision](../assets/HUD/Screenshots/IMG_2284.png)

![Motion](../assets/HUD/Screenshots/IMG_2285.png)

![Light / Audio](../assets/HUD/Screenshots/IMG_2286(1).png)

![Light / Audio — sliders](../assets/HUD/Screenshots/IMG_2287.png)

![Network](../assets/HUD/Screenshots/IMG_2288.png)

![System](../assets/HUD/Screenshots/IMG_2289.png)

**Граница реализации:** Session-local draft/revision, Apply TEST только в IDLE, общий preview громкости. Реальные registry, applied configuration, role/lease, camera/motion/light/network/audio/appearance не интегрированы.

Детальные согласованные требования и открытые контракты: [Settings](../Build_Development/01_Operator_HUD/Settings.ru.md).

## 20E.1. Вкладки и параметры

Общая оболочка 20B. Settings меняет только зарегистрированные разрешённые параметры, System Status отображает фактическое состояние. Не дублировать быстрые runtime-controls Main HUD/Detail или Wheel Profile. Использовать стандартные поля, переключатели, выбор из списка и числовые поля с единицами/диапазоном. Источник допустимых значений — Configuration Registry и действующие Hardware/Calibration/Safety profiles, а не hardcode макета.

| Вкладка | Доступные настройки (по поддержке оборудования/правам) |
|---|---|
| Operation | Шаг съёмки по дистанции, рабочий профиль/параметры новой инспекции, Record Mission Video (default OFF, фиксируется при авторизованном START, CAM05; независимая запись до подтверждённого FINISH), default max speed m/s, detailed speed относительно Max Speed (начально 50%, настраивает Developer), разрешённые параметры MAN/AUTO; параметры текущей миссии не менять молча |
| Vision | All Cameras / CAM01–04, MIXED, JPEG/RAW по поддержке, разрешение/качество оригиналов, обязательный AF при съёмке, exposure/gain/white balance/anti-flicker if supported, разрешение/FPS/bitrate live stream, ограничения ресурса; оригиналы не заменять preview; PTZ course/detailed limits и sensitivity в рамках квалифицированных профилей |
| Motion | Просмотр applied wheel profile, ссылка Change profile → 20B, настройка только разрешённых ограничений и чувствительности органов управления; калибровка диаметра/кинематики — сервисный уровень |
| Light / Audio | Допустимые стартовые CCT/brightness presets Z1…Z8, brightness presets MID/FAR с фиксированной CCT, MAN/AUTO автоматически определяет владение инспекционным светом, без отдельного режима, YAS volume/mute/voice/notification mode; runtime-свет и его сохранение разные операции |
| Network | Идентификация активного AP/adapter, внешний Wi-Fi Scan/Select/Connect/Disconnect/Remember/Forget, Developer конфигурация AP/маршрутов и получателя экспорта, Test Connection; изменения, прерывающие связь, только с управляемой остановкой и способом восстановления |
| System | Идентичность робота, дата/время, timezone/sync, язык, тема, шрифт, crosshair, активный HUD/Terminal profile, единицы/подписи только в допустимом формате, версии и configuration revision, Developer backup/import/restore; аппаратная яркость планшета только средствами ОС/kiosk если поддерживается |

Точные перечни supported controls, ranges, defaults, уровни доступа и apply class задаются Configuration Registry при разработке. Не предоставлять обычному оператору произвольные GPIO, питание, safety thresholds или обход защит. Настройки не изменяют архив/оригиналы. Настройка max speed ограничивается реальным подтверждённым профилем; демонстрационные 15 m/s главы 20 не являются разрешённой скоростью.

## 20E.2. Элементы и транзакция применения

| Элемент | Действие / состояние |
|---|---|
| Tab | Выбор группы настроек |
| Field / selector / slider | Текущее applied value, unit/range, draft, pending, unsupported/read-only, validation error |
| Apply | Авторизованная транзакция с expected revision, schema/semantic validation и подтверждением владельцев; disabled при недопустимом состоянии |
| Discard / Cancel | Отбросить draft, не трогать активную конфигурацию |
| Export config | Версионируемый backup с timestamp/checksum, без секретов по умолчанию |
| Import config | Staging, проверка schema/hardware compatibility, preview scope, затем явный Apply; несовместимость не игнорируется |
| Restore defaults | Preview и отдельное подтверждение; qualified factory baseline/last-known-good, не сбрасывать архив и аккаунты |
| Logout / Power | Navigation Drawer; только изолированный Pi, полный halt §19.L отложен |
| Back/Home/Menu | Предупреждение при несохранённом draft; движение не возобновляется |

LIVE (разрешённые UI/audio), IDLE_ONLY (wheel, шаг новой инспекции, camera setup), SERVICE_RESTART (сеть/интерфейсы), REBOOT/HARDWARE (сервис) согласно 19.K. Operator/Observer/Developer с правами backend; HUD только отображает доступность. После Apply показать actual revision/ACK, restart required или failure; при частичном отказе rollback/reconciliation, зависимые функции блокируются пока applied state не подтверждён. Не заявлять атомарность между устройствами. JSON versioned configuration, существующая система хранения и журнал изменений, без отдельной БД. Runtime-команда не сохраняется автоматически как default. При возврате в рабочий экран требуется новая команда управления.

Observer не имеет доступа к Settings. Developer Authorization через заблокированный Developer Console в Navigation Drawer, не System. Компоновка HUD поддерживается в исходниках/билде, без runtime editor и произвольного импорта. Поддерживаемые настройки внешнего вида/Terminal Profile сохраняются.

Проверки в рамках интеграции: валидные/невалидные диапазоны, права, active mission, конфликт ревизии, отказ применения и reconnect, безопасный shutdown, backup/import/restore без потери инспекций. Источники: 19.K/L, [20](20_Operator_HUD.md), [20B](20B_System_Status.md). Конкретные аппаратные настройки не утверждаются этим документом.

## 20E.3. Утверждённая детализация и макеты

[Settings & Developer Authorization](../Build_Development/01_Operator_HUD/Settings.ru.md) определяет права по параметрам, общие Apply/Discard, Factory Default/Active/Last Known Good и ограниченную историю. Черновики сохраняются между вкладками; заданное не равно применённому. Восстановление группы/допустимого набора без удаления архива/аккаунтов/истории. Runtime-команды не записывают default. PIN, роль, владение Lease и Logout/Shutdown по §20B/20C. Начальные настройки и аппаратные диапазоны ожидают испытаний.

[SVG · Vision](../assets/20E_HUD_assets/20E_02_Vision.svg)

[SVG · Motion](../assets/20E_HUD_assets/20E_03_Motion.svg)

[SVG · Light Audio](../assets/20E_HUD_assets/20E_04_Light_Audio.svg)

[SVG · Network](../assets/20E_HUD_assets/20E_05_Network.svg)

[SVG · System](../assets/20E_HUD_assets/20E_06_System.svg)

[SVG · Developer Authorization](../assets/20E_HUD_assets/20E_07_Developer_Authorization.svg)
