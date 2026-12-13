# YORIK-A — Ideas / Идеи

## Purpose / Назначение

This is a non-normative register of potential improvements, experiments and research topics. An entry is not an approved requirement, architectural decision, implementation task or procurement authorization.

Это отдельный ненормативный реестр потенциальных улучшений, экспериментов и исследовательских направлений. Запись идеи не означает утверждение требования, изменение архитектуры, поручение на реализацию или разрешение на закупку.

## Maintenance rules / Правила ведения

- Append new ideas as they arise; assign stable sequential IDs (YORIK-RND-001, etc.) and record the date, status, purpose, alternatives, constraints and sources where available.
- Preserve previous entries and their decision history. Record explicit approval or rejection separately; do not silently promote a candidate.
- Approved project architecture, requirements, BOM, interfaces, code and safety boundaries remain unchanged unless the owner explicitly approves a separate change.
- Apply KISS and assess the benefit, maintenance effort and validation needs before implementation.

- Добавлять новые идеи по мере появления, присваивать постоянные последовательные идентификаторы (YORIK-RND-001 и далее), указывать дату, статус, цель, варианты, ограничения и источники при наличии.
- Сохранять предыдущие записи и историю решений. Явное одобрение или отклонение фиксировать отдельно; не переводить кандидата в утверждённые решения автоматически.
- Не изменять утверждённую архитектуру, требования, BOM, интерфейсы, код и границы безопасности без отдельного явного одобрения владельца проекта.
- Соблюдать KISS, оценивать пользу, трудоёмкость сопровождения и необходимость валидации до реализации.

## YORIK-RND-001 — Behavior Tree Navigation & Mission Logic

- Date / Дата: 2026-12-13
- Status / Статус: **Candidate for research / Кандидат на исследование**
- Origin / Источник: analysis of Jeweler Robot.

### EN

Investigate behavior trees as a way to organize autonomous navigation, inspection mission execution and recovery. Compare a finite state machine (FSM), a custom behavior tree, BehaviorTree.CPP and a hybrid FSM + BT approach. Retain the project's own navigation algorithms and the existing LiDAR, IMU, wheel odometry and sensor architecture. SCH remains the sole command arbiter; a behavior tree must not authorize physical movement or bypass safety constraints.

Assess cancellation, asynchronous actions, timeout handling, recovery, observability and testability. Revisit during Chapter 21 (Robot Logic) review and navigation development. No framework or implementation is selected.

### RU

Исследовать деревья поведения как способ организации автономной навигации, исполнения инспекционных миссий и восстановления после ошибок. Сравнить конечный автомат (FSM), собственную реализацию Behavior Tree, BehaviorTree.CPP и гибрид FSM + BT. Сохранить собственные навигационные алгоритмы проекта, LiDAR, IMU, колёсную одометрию и предусмотренные датчики. SCH остаётся единственным арбитром команд; дерево поведения не должно самостоятельно разрешать физическое движение или обходить ограничения безопасности.

Оценить отмену действий, асинхронность, тайм-ауты, восстановление, наблюдаемость и тестируемость. Вернуться к исследованию при рассмотрении главы 21 (Robot Logic) и разработке навигации. Конкретный фреймворк и реализация не выбраны.

Sources / Источники:
- [Jeweler Pi Navigator](https://github.com/Serg89spb/J_Pi_Navigator)
- [BehaviorTree.CPP](https://github.com/BehaviorTree/BehaviorTree.CPP)
- [BehaviorTree.ROS2](https://github.com/BehaviorTree/BehaviorTree.ROS2)

## YORIK-RND-002 — Virtual Blade Simulation Environment

- Date / Дата: 2026-12-13
- Status / Статус: **Candidate for research / Кандидат на исследование**
- Origin / Источник: analysis of Jeweler Robot.

### EN

Investigate a virtual test environment for navigation inside wind turbine blades, to reduce dependence on access to physical blades and enable repeatable tests. Compare Unreal Engine 5, Gazebo Harmonic (including the experimental livox_gz_sim project) and a minimal custom simulator. Neither a simulator nor a sensor model is selected.

Start with parameterized internal blade geometry, constrictions, slopes and obstacles; a kinematic robot model; virtual 3D LiDAR, IMU and wheel odometry. Consider adding traction/slip physics, cameras, lighting and fault injection only when justified. Evaluate running the real navigation stack and existing HUD on Raspberry Pi 5 while the environment runs on a separate development computer.

Preserve REAL / SIM / REPLAY boundaries, existing HAL and command arbitration. SIM must not authorize or actuate physical hardware. Verify Mid-360L compatibility, sensor timing, coordinate frames, scan patterns, resource usage and fidelity against real measurements. Simulation does not replace physical validation.

Suggested metrics: localization/orientation error, path length, mission duration, collision count, recovery time, mission success, CPU/RAM load and control latency. Evaluate development effort against time saved in testing.

### RU

Исследовать виртуальный испытательный полигон для навигации внутри лопастей ветрогенераторов, чтобы сократить зависимость от доступа к реальным лопастям и обеспечить повторяемые испытания. Сравнить Unreal Engine 5, Gazebo Harmonic (включая экспериментальный проект livox_gz_sim) и минимальный собственный симулятор. Конкретный симулятор и модель датчиков не выбраны.

Начать с параметрической внутренней геометрии лопасти, сужений, уклонов и препятствий, кинематической модели робота, виртуальных 3D-лидара, IMU и колёсной одометрии. Физику сцепления и проскальзывания, камеры, освещение и инъекцию отказов добавлять только при обоснованной необходимости. Оценить вариант исполнения реального навигационного стека и существующего HUD на Raspberry Pi 5 при моделировании среды на отдельном компьютере разработчика.

Сохранить границы REAL / SIM / REPLAY, существующий HAL и арбитраж команд. SIM не должен разрешать или приводить в движение физическое оборудование. Проверить совместимость с Mid-360L, временные характеристики датчиков, системы координат, шаблоны сканирования, использование ресурсов и достоверность относительно реальных измерений. Симуляция не заменяет физическую валидацию.

Предлагаемые метрики: ошибка локализации и ориентации, длина пути, длительность миссии, количество столкновений, время восстановления, успешность миссий, загрузка CPU/RAM и задержки управления. Сопоставить затраты на разработку с экономией времени испытаний.

Sources / Источники:
- [Jeweler Unreal Engine Simulator](https://github.com/Serg89spb/J_UE_Sim)
- [Gazebo](https://gazebosim.org/)
- [livox_gz_sim (experimental candidate)](https://github.com/mathaimp/livox_gz_sim)

