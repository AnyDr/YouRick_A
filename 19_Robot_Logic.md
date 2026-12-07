# Robot Logic

> Ревизия 0.1 · 2026-12-07 · Предзакупочная документация. Не инструкция по сборке. APPROVED = решение пользователя; VERIFIED = подтверждение конкретным доказательством. Непроверенные номиналы не считать гарантированными.

## Утверждённый функциональный замысел
MANUAL: оператор управляет движением. AUTO: следование вдоль поверхности, периодические остановки для снимков по времени/расстоянию, возврат при сужении прохода. Курс-камера доступна оператору в AUTO; возможность перейти в MANUAL и вернуться в AUTO. Каждому инспекционному снимку предшествует автофокус. Сохранять оригиналы и телеметрию.

## Предлагаемая структура состояний (не утверждена)
```mermaid
stateDiagram-v2
 [*] --> BOOT
 BOOT --> SELF_TEST
 SELF_TEST --> READY: checks pass
 SELF_TEST --> FAULT: checks fail
 READY --> MANUAL: operator lease
 READY --> AUTO: mission accepted
 MANUAL --> AUTO: explicit command
 AUTO --> MANUAL: explicit command
 AUTO --> CAPTURE: inspection trigger
 CAPTURE --> AUTO: capture complete
 AUTO --> RETURN: validated return condition
 RETURN --> READY: mission complete
 MANUAL --> FAULT: safety fault
 AUTO --> FAULT: safety fault
 CAPTURE --> FAULT: safety fault
 RETURN --> FAULT: safety fault
 FAULT --> READY: explicit reset and checks
```

Это эскиз для обсуждения, не алгоритм безопасности. Условия переходов, приоритет STOP, потеря связи, поведение при сбое локализации, питание и аварийный возврат OPEN. Автоматический возврат не считать безопасным без проверки доступного пути, оценки позы и тягового ресурса.

## Capture sequence (proposal)
Остановить движение → подтвердить неподвижность → настроить свет → дождаться стабилизации → autofocus → capture → проверить результат/метаданные → записать оригиналы → продолжить только при разрешённых условиях.

## Открытые параметры
Шаг/период фото, скорость, ограничения движения, минимальный зазор, стратегия wall following, операторский lease, таймауты, retry policy, поведение при заполнении SSD, low-battery и fault recovery. Обсуждать и утверждать по одному блоку до написания ПО.
