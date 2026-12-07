# Operator Terminal

> Ревизия 0.1 · 2026-12-07 · Предзакупочная документация. Не инструкция по сборке. APPROVED = решение пользователя; VERIFIED = подтверждение конкретным доказательством. Непроверенные номиналы не считать гарантированными.

APPROVED: существующий iPad mini 5 (Safari, Add to Home Screen/Guided Access как варианты) для разработки; Samsung Galaxy Tab Active для эксплуатации (точная модель DEFERRED, Fully Kiosk Browser кандидат). Desktop browser также целевой. Локальный platform-independent Web HMI размещается на Pi 5. Не разрабатывать обязательное native iOS/Android приложение. Быстрая физическая замена терминала без изменения ПО робота.

Обязательны аутентификация и исключительное право управления, контроль lease/watchdog, корректный reconnect. OpenAMRobot UI и Vizanti — кандидаты, не выбранные реализации. Проверить Safari и Android WebView, touch, video transport, HTTPS, kiosk, управление при пропадании связи.
