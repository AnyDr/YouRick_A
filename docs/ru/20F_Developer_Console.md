# 20F — Developer Console (HUD-08)

> **Статус реализации (24.12.2026):** существующий код — единственный источник истины о поведении Preview. [Актуальный checkpoint](../../web/Developing.md). Ниже — проектные требования к полной системе, не доказательство реализации или квалификации.

Русский · [English](../en/20F_Developer_Console.md)

Компактный экран только Developer: Control, Services, Configuration, System. [Утверждённое детальное проектирование](../Build_Development/01_Operator_HUD/DeveloperConsole.ru.md). Использовать существующие права управления, Configuration Manager, System Status, Logger и восстановление сервисов. Статические TEST JSON через доступ разработчика; без симулятора, отдельного редактора, Profiler, Overlay и обязательного Incident Recorder. Прежний runtime visual editor отклонён; HUD-08 теперь обозначает Developer Console; [историческая концепция](../Design_Development/Operator_HUD/HUD_Editor.ru.md). Компоновка меняется в исходниках/билде с Git. Визуальный preview реализован; интеграция и аппаратные проверки ожидаются.

[SVG · Developer Console](../assets/20F_HUD_assets/20F_01_Developer_Console.svg)



Реализация A06.1: авторизация ролей, логические Lease/Reservation и только две кнопки удержания Console с результатом Backend. См. [CommandControl](../Build_Development/01_Operator_HUD/CommandControl.ru.md). Физических команд нет; снимки ниже предшествуют интеграции.

## Актуальный визуальный референс

> **Визуальная реализация · 0.1.11-dev · 21.12.2026.** Скриншоты iPad предоставлены владельцем. TEST fixtures не являются измерениями робота или разрешением управления. Значения LIVE · OS относятся к моменту снимка. Скриншоты не подтверждают работоспособность оборудования, управления, транспорта, хранения или safety. Прежние SVG ниже — исторические проектные референсы, не актуальные скриншоты.

![Developer authorization](../assets/HUD/Screenshots/IMG_2290.png)

![Control](../assets/HUD/Screenshots/IMG_2291.png)

![Services](../assets/HUD/Screenshots/IMG_2292.png)

В Configuration доступна только Developer панель Network Profile Management (Development, Standalone, Office). Ненастроенные профили недоступны. Apply запускает существующую защищённую сетевую транзакцию; терминал вручную подключается к выбранной Wi-Fi, открывает HTTPS HUD и авторизуется как Developer для подтверждения за 300 секунд (5 минут). Без подтверждения независимый root-owned rollback восстанавливает прежний профиль; интерфейс различает активный и подтверждённый профили. Apply и Confirm постоянно видны рядом с выбором профиля; таймер rollback в формате MM:SS берётся с сервера. Подтверждение выделено и доступно только для проверенной ожидающей транзакции. Редактирование произвольных сетей, учётные данные и Linux-администрирование недоступны. Hardware dispatch выключен в Preview. Приёмка сетевого UI подтверждена владельцем 24 декабря 2026; скриншоты сделаны до добавления панели.

![Configuration](../assets/HUD/Screenshots/IMG_2293.png)

![Configuration — TEST data](../assets/HUD/Screenshots/IMG_2294.png)

![System](../assets/HUD/Screenshots/IMG_2295.png)

**Граница исторических снимков:** Read-only TEST entry; отдельная Developer authorization недоступна, роли/lease не выдаются. Privileged actions, registry, recovery, PIN и service control выключены; достижимость OS endpoint не равна здоровью сервиса.

Детальные согласованные требования и открытые контракты: [DeveloperConsole](../Build_Development/01_Operator_HUD/DeveloperConsole.ru.md).
