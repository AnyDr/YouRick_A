# D02.C.03 — Communication / API / WebSocket

21 декабря 2026 · Блоки 01–05 утверждены. [English](Communication.md) · [Data Model](DataModel.ru.md) · [Application Shell](ApplicationShell.ru.md) · [§19.I](../../ru/19_Software_Architecture.md). Спецификация коммуникации, не доказательство реализации или испытаний. Авторизация и тайминг команд — D02.C.04; медиа и архив — .05/.06.

## 01 · Communication Architecture

Один Pi-native Web Backend (FastAPI/Uvicorn, один процесс/worker): локальный HTTPS REST, WSS State, отдельный WSS Control и независимый видеотранспорт. Native Services связаны через ZeroMQ/Protobuf/YCL. Без прямого Browser-доступа к оборудованию. State и Control имеют отдельные очереди и состояние подключения; разделение снижает конкуренцию, не гарантирует задержки сети и не заменяет независимую защиту. Observer использует разрешённый REST, WSS State и видеопоток; обычному просмотру Control socket не нужен.

## 02 · Message Structure & Versioning

JSON Envelope: `version` (MAJOR.MINOR), `type`, `payload`; `stream_id`, `seq` и другие поля только когда необходимы. Пример State: `{"version":"1.0","type":"state.delta","stream_id":"stream-01","seq":1428,"payload":{"id":"system.cpu.temperature","value":46.5,"validity":"VALID","source":"LIVE"}}` (иллюстрация). Строковые Robot ID, Boot ID, Stream ID, Session ID, Request ID, Operation ID, Data ID различают идентичность, поколения, контекст авторизации и корреляцию. ID внутри Payload не является аутентификацией. Sequence отдельный для потока; глобального счётчика нет. Пропуск — Resync. Нумеровать отправляемые сообщения после фильтрации/объединения. Перезапуск Backend меняет поколение потока, перезапуск Pi — Boot ID. JSON-целые без потери точности, при необходимости строки.

Раздельно Application Version, Protocol Version, Schema Version, Registry Revision, Configuration Revision. MINOR — совместимые расширения, MAJOR — несовместимые изменения требуют проверки совместимости и миграции. Неизвестные совместимые необязательные поля игнорируются; неизвестные критические состояния/команды не интерпретируются произвольно. Время измерения, приёма, публикации, UTC для журналов и Monotonic Time для таймаутов/возраста; возраст передавать только если известен, без предположения о синхронизации часов устройств. Backend преобразует JSON ↔ Protobuf без дублирования смысловой модели. Native-версии и номера полей по §19.I.8.

### C02.01 · Контракт Envelope (реализован, изолированно)

- [Backend codec](../../../web/backend/app/protocol.py) формирует версию `1.0`; принимает канонические версии MAJOR.MINOR того же MAJOR для известных типов сообщений, сохраняет необязательные поля, которые совместимый получатель может игнорировать. Неизвестные типы/MAJOR отклоняются. Валидация Envelope не означает проверку схемы Payload или предоставление прав.
- Начальные типы успешных REST-ответов: `rest.info`, `rest.registry`; Payload — объект, поля потока отсутствуют. REST errors сохраняют описанную форму `{"error":{"code":...,"message":...,"request_id":...}}`; Request ID опускается, если недоступен. Этот же объект — Payload `state.error`. Стабильные коды и фиксированные сообщения без чувствительных данных определены в codec.
- Server State messages (включая hello, heartbeat и error) требуют Stream ID и положительный safe-integer `seq`. Нумеруются фактически отправляемые сообщения, начиная с 1 для нового потока; порядок обеспечивает вызывающий код. Client subscribe/unsubscribe/resync требуют текущий Stream ID без серверного seq; получатель явно ограничивает направление/типы. Начальный heartbeat — от сервера клиенту; возможный client probe/echo и модель времени уточняются с State transport. Control messages не допускаются.
- Отклоняются дубли ключей JSON, некорректный текст, Payload не-объект, непредставимые целые числа, неконечные числа (NaN/Infinity), некорректный UTF-8/Unicode и неподходящие ID. Непрозрачные ID Envelope — непустой печатный ASCII до 128 символов; это не credentials. Предварительный лимит сообщения 512 KiB, Delta 64 KiB, в байтах UTF-8 вместе с Envelope. В C03 добавляются входные ограничения транспорта, проверка Payload, rate/queue bounds, контекст, непрерывность Sequence и авторизация до обработки.
- Boot ID читается из Linux `/proc/sys/kernel/random/boot_id`; недоступное/некорректное значение — null, без подстановки сгенерированного ID. Существующее поколение Gateway и Sample Sequence группы независимы от WSS Stream ID и seq. Идентификатор робота, права и readiness не выдумываются.
- [Contract tests](../../../web/tests/test_protocol.py); C02.01 не подключает endpoints и sockets. C02.02 определяет конкретный Metadata Payload и подключает REST endpoints; C03/C04 реализуют State transport и интеграцию Frontend.

## 03 · HTTPS REST API

Префикс `/api/v1`.

| Method и Path | Назначение |
|---|---|
| GET /info | Минимальная идентификация робота, Boot ID, версии; до авторизации только необходимая информация |
| POST /session | Создать сессию |
| GET /session | Подтверждённое состояние сессии/роли |
| DELETE /session | Logout |
| POST /session/developer | Developer Authorization |
| GET /capabilities | Разрешённые возможности |
| GET /registry | Разрешённый Data Registry |
| GET /commands | Разрешённый Command Registry |
| GET /configuration | Разрешённая конфигурация |
| POST /requests | Разовые неоперативные действия (Apply Configuration, Export и др.) |
| GET /requests/{id} | Чтение/сверка состояния запроса |

D02.C.04 подтверждает отсутствие отдельного Developer Downgrade/Exit; общий Logout. Control Freshness Window — [CommandControl](CommandControl.ru.md).

Группы `/missions`, `/media`, `/archive` детализируются в .05/.06. Оперативные Motion/PTZ/Inspection-запросы через Control, не дублировать REST-маршрутом. Без постоянного REST polling телеметрии.

HTTP: 200 обработано, 201 создано, 202 принято на обработку (не выполнено), 400 некорректный запрос, 401 нет авторизации, 403 запрещено, 404 не найдено, 409 конфликт/ревизия, 422 некорректные данные, 429 лимит запросов, 503 недоступно. Пример ошибки `{"error":{"code":"CONFIG_REVISION_MISMATCH","message":"Configuration has changed","request_id":"req-001"}}`; стабильный Code для логики, Message для человека. Длительные задачи асинхронно: ID запроса, прогресс через State, сверка GET при неопределённости; без автоматического дублирования операции. GET только чтение; PIN и Session Credentials не в URL; проверка прав каждого запроса Backend; без произвольного Shell/файлового/аппаратного доступа.

### C02.02 · Read-only Preview REST Metadata (реализовано)

- `GET /api/v1/info`: Envelope `rest.info`, объект Payload: `robot_id` (null до конфигурации), `boot_id` (фактический Linux Boot ID или null), `backend_version`, `mode: DEVELOPMENT`, `hardware_dispatch: false`. Минимальные сведения до авторизации, независимо от доступности Gateway. Transport guard сохраняется.
- `GET /api/v1/registry`: Envelope `rest.registry` вокруг неизменённого канонического Registry Payload Gateway (поколение, метаданные/ревизия Registry, назначения источников и группы). Тот же экземпляр Gateway и существующая Preview Session Cookie; отсутствующая, истёкшая или отозванная LAN-сессия получает 401. Существующий явный loopback Preview доступен без PIN. Новых Role или Lease нет.
- Новые точные маршруты только GET; запрещённый транспорт/метод 403, отсутствие действующей Preview Session 401, недоступный или не кодируемый Registry 503, стабильный Error Body из codec без credentials или внутренних подробностей. Оба ответа no-store. Legacy Status/Session/Data endpoints и форматы ошибок сохранены; без изменения polling или Frontend.
- [Реализация](../../../web/backend/app/main.py) и [HTTP tests](../../../web/tests/test_data_gateway.py). Без реального WSS, dispatch и эксплуатационной квалификации.

## 04 · WSS State, Subscriptions & Synchronization

`/ws/v1/state` — постоянное соединение на активную сессию между экранами. Типы: state.hello, state.subscribe, state.unsubscribe, state.subscription (подтверждение), state.snapshot, state.delta, state.event, state.heartbeat, state.resync, state.error. После авторизации: соединение → Hello/версия → Core Subscription → полный разрешённый Snapshot → более новые Delta → Synchronized. Подписка и Snapshot согласованы с обновлениями во время синхронизации. Обязательные начальные данные: разрешённые Robot, Safety, Subsystem, Mission, Session/Lease, активные события/ограничения; явный UNKNOWN присутствует, но не разрешает движение; пропуск обязательного поля означает неполную синхронизацию.

Snapshot — полное актуальное состояние запрошенных групп; Delta — изменения, связанные поля обновляются согласованно. Одна общая подписка на группу, подтверждение её фактических параметров на основе прав, возможностей, реестра и разрешённой частоты. Не произвольная частота клиента. Sequence назначать реальным исходящим сообщениям после фильтрации/объединения. При пропуске, переподключении, изменении Boot/Stream ID, несогласованности или изменении прав: новый полный Snapshot активных групп, без повторной доставки каждого исторического пакета. Последнее известное — явно STALE/UNKNOWN до Resync; критические активные состояния из авторитетных источников, не только истории событий.

Начальные кандидаты State Heartbeat Interval 1 s (при отсутствии иных подходящих сообщений) и Connection Timeout 3 s для G1/G3; не защитные таймауты и не Control Heartbeat. Heartbeat подтверждает только связь с Backend, не актуальность измерений и не физическую реакцию.

### C03.01 · Preview WSS State Admission & Lifecycle (реализовано)

- `/ws/v1/state` выполняет upgrade только после проверки транспорта (WSS, заданная приватная сеть и точный Host), точного единственного Origin и существующей Preview Session Cookie. HTTP middleware не используется как защита WebSocket. Явный локальный Preview допускает WS только с loopback, буквальным локальным Host и соответствующим HTTP Origin; обход LAN-прав отсутствует. Session Token не передаётся в JSON и не логируется.
- Один активный State socket на Preview Session (один для локального Preview), всего пять в одном Backend worker. Дубликат/превышение лимита отклоняются до upgrade, без вытеснения. Admission синхронный в event loop; освобождение при disconnect, отказе, отмене, отзыве и истечении Session. Интервал проверки idle Session 1 с, accept/send/close timeout 3 с (предварительные программные параметры, не safety bound). Некорректный транспорт/авторизация отклоняются до upgrade; после принятия потеря Session или неподдерживаемые входящие сообщения приводят к закрытию с policy violation (1008). В C03.01 входящие State и Control messages не принимаются.
- `state.hello` — первое серверное сообщение (seq 1) нового Stream ID; Payload: robot_id (null), boot_id (фактический или null), preview_generation, registry_revision, mode DEVELOPMENT, hardware_dispatch false. Используется существующий Gateway, без сбора LIVE Data. Hello подтверждает только подключение, не завершение синхронизации или readiness. Подписок, Delta, прикладного Heartbeat и Resync пока нет.
- [Admission & Lifecycle](../../../web/backend/app/sessions/state.py), общий [PreviewAccess](../../../web/backend/app/sessions/preview.py), [route](../../../web/backend/app/main.py). ASGI tests и реальный loopback Uvicorn WebSocket; позитивный LAN WSS/TLS и Browser ещё не проверены. Сохраняется Uvicorn auto, один worker; перед целевым включением WSS требуются настроенные frame/message limits (512 KiB по протоколу; фактическое ограничение очередей/backpressure зависит от реализации Uvicorn и проверяется в C03.04). Существующие HTTP Preview endpoints и Frontend не изменены.

### C03.02 · State Subscription & ACK (реализовано, без публикации данных)

- Client `state.subscribe` Payload: `{"group":"computing","interval_ms":100,"request_id":"r1"}`; `state.unsubscribe`: `{"group":"computing","request_id":"r2"}`. Envelope требует текущий Stream ID без client seq. Request ID необязательный, проверяемая непрозрачная строка; возвращается только корректный ID. Subscribe требует явно заданный interval; у unsubscribe поле interval отсутствует.
- Server `state.subscription` Payload: `{"group":"computing","active":true,"mode":"PERIODIC","interval_ms":1000,"request_id":"r1"}`. Фактическая политика определяется каноническими метаданными групп Gateway. PERIODIC interval — положительное целое число миллисекунд (до существующего лимита Browser timer 2^31−1), ограничивается минимумом Registry; STATIC требует null. Unsubscribe ACK содержит active false и null interval. Подтверждаются Group ID, mode и разрешённый interval; состав определён Registry.
- Одна активная запись на разрешённую группу в локальном для соединения [SubscriptionPlan](../../../web/backend/app/sessions/subscriptions.py), ограниченном четырьмя зарегистрированными группами; идемпотентные update/release. Неизвестная группа или некорректный typed request → `state.error`, прежний план не меняется. Некорректный Envelope, неподдерживаемый тип или неверный Stream ID → ошибка и policy close, без действий. Control/resync пока не допускаются. Единственный sender нумерует ACK/error после hello; Session повторно проверяется после receive и до send, отозванный контекст не обрабатывает новые запросы. При завершении соединения его план уничтожается; без Acquisition или Scheduler.
- [State handler](../../../web/backend/app/sessions/state.py), [plan tests](../../../web/tests/test_state_subscription.py), [ASGI tests](../../../web/tests/test_state_connection.py), [loopback WS tests](../../../web/tests/test_data_gateway.py). ACK не равен Snapshot, измерению, правам управления или readiness. C03.03 определяет фактическую публикацию Snapshot/Delta; транспортные ограничения и Resync — C03.04.

### C03.03 · State Snapshot & Delta (реализовано)

- После успешного ACK подписки первый доступный образец группы отправляется как `state.snapshot`, последующие — как `state.delta`, только при строго большем sample_sequence относительно последнего опубликованного значения этой подписки. Оба содержат полную согласованную группу в существующем формате Gateway: preview_generation, registry_revision, group, sample_sequence и records. Stream seq нумерует все отправленные сообщения независимо от sample_sequence. Без поэлементного diff и отдельного State Cache.
- У каждой активной группы один cursor публикации и монотонный срок следующей попытки. PERIODIC следует effective interval (computing/network не менее 1000 ms, storage 5000 ms); STATIC test — одна попытка на активацию. Повторный subscribe не сбрасывает cursor; unsubscribe удаляет запись, новая активация начинается со Snapshot. Без сбора данных вне спроса. После ACK unsubscribe запрещена публикация удалённой подписки, включая старое незавершённое чтение.
- Используются те же DataGateway и общий кэш последних образцов, что и REST. Один незавершённый вызов Gateway на зарегистрированную группу для всех State connections (максимум четыре); одно ожидаемое чтение на соединение, без очереди истории. Чтение вне event loop; соединение ожидает не более предварительных 2,5 с, затем признаёт попытку недоступной, не отменяя и не замещая общее незавершённое чтение. Остальные группы после этого продолжают работу; медленное чтение может задержать другие группы этого соединения на этот срок. Это не физический и не hard real-time deadline.
- Групповой `state.error` содержит group и существующий error object; одинаковые ошибки не повторяются до нового успешного образца. Остальные группы сохраняют подписки. Recovery требует нового образца; без подмены TEST. Проверки Session и единственный упорядоченный sender сохранены.
- См. [State handler](../../../web/backend/app/sessions/state.py), [SubscriptionPlan](../../../web/backend/app/sessions/subscriptions.py), [ASGI checks](../../../web/tests/test_state_connection.py), [loopback WS](../../../web/tests/test_data_gateway.py). Прикладной Heartbeat, Resync и фактические транспортные лимиты — C03.04. Frontend, LAN WSS activation и Control dispatch не изменены.

### C03.04.01 · State Heartbeat (реализовано)

- Серверный `state.heartbeat` содержит обычные version, текущий stream_id, следующий seq и пустой объект payload. Отправляется после 1 с без успешной отправки State сообщения (hello, ACK, snapshot, delta, error или heartbeat). Приоритет у готовых ACK/data/error; используется существующий deadline ожидания в event loop и единственный упорядоченный sender, в том числе при незавершённом чтении Gateway. Без нового sender, периодического acquisition и истории.
- Перед отправкой проверяется Session; действуют прежние send timeout и cleanup. Интервал 1 с — предварительный программный параметр, не гарантия доставки. Heartbeat указывает только активность связи с Backend, не обновляет sample_sequence, timestamps/validity/freshness записей и не подтверждает синхронизацию или права управления. Browser-side State connection timeout 3 с — C04. Resync и транспортные ограничения — C03.04.02/.03.

## 05 · WSS Control, Reliability & Transport Limits

`/ws/v1/control`; типы control.hello, control.request, control.setpoint, control.heartbeat, control.receipt, control.error. Receipt — только получение, не авторизация SCH и не исполнение. Подтверждённые результаты/значения через WSS State. Дискретные действия START/PAUSE/FINISH/CAPTURE/PTZ HOME отслеживаются по Request ID и итоговому результату, при неопределённости сверка вместо повторения. Непрерывное Motion/Slide/PTZ — Latest Valid Value Wins, ограниченные объединяемые ожидающие значения, согласованный Motion Vector. TTL, права, тайминги и Lifecycle в .04.

Начальные верхние пределы размера JSON: Continuous Setpoint 4 KiB, Discrete Command 16 KiB, State Delta 64 KiB, State Snapshot 512 KiB. Проверять до обработки; уточнить после измерения размеров, избыточные Snapshot разделять по согласованным группам, не увеличивать лимит бесконтрольно. Без видео/оригиналов в этих каналах. Ограниченные очереди по клиенту/классу: объединять телеметрию, ограничивать второстепенный трафик медленного клиента, не блокировать остальных, отказывать при переполнении дискретной очереди, отбрасывать просроченный Setpoint, Resync при несогласованности. Потеря Control Channel аннулирует старые данные управления и вызывает предусмотренную защитную реакцию, не предполагаем физический STOP. Network, State, Control, Video и Session контролируются отдельно. Приоритетные пути P0/P1 и локальная/аппаратная защита независимы от UI; наличие WebSocket не гарантирует безопасность.

Reconnect: Robot/Boot ID, сессия, State Resync, свежая проверка прав/Lease, сверка незавершённых операций, только новые осознанные действия. Без повторения старых команд/жестов/Setpoints. G1–G3 и физические тесты NOT TESTED; существующие групповые проверки без дополнительных инструментов.
