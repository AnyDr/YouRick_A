# D01 · Pi 5 и рабочая среда

[English](README.md) · [План](../README.ru.md)

Проверить наличие рабочей копии на Pi и инструменты для первого блока. При отсутствии копии клонировать main. Отдельно решить, где запускать Codex.

**Проверка** — VS Code открывает папку проекта на Pi. Проверены путь, origin, main и состояние рабочей копии.

[§02](../../docs/ru/02_Main_Computer.md) · [§03](../../docs/ru/03_Storage.md) · [§19](../../docs/ru/19_Software_Architecture.md)

## Стенд Pi 5 · 17.12.2026

Debian 13.8 Trixie · aarch64 · Linux 6.18.65+rpt-rpi-2712 · Git 2.47.3. NVMe: `/boot/firmware` → `nvme0n1p1`, `/` → `nvme0n1p2`. VS Code Remote SSH (Windows → Pi), вход по ключу подтверждён. Обновлено 16 пакетов, удалено 0.

```text
systemctl get-default             multi-user.target
systemctl is-active display-manager  inactive
RAM used / available              1.1 / 6.7 GiB
Swap used                         0 B
SoC                               49.4 °C
throttled                         0x0
systemd-analyze                   10.748 s total (kernel + userspace)
multi-user.target                 3.232 s into userspace
```

Один замер после перезагрузки. С Desktop занято 1,1 GiB, доступно 6,8 GiB. Экономия RAM не подтверждена. Время готовности SSH не измеряли.

## Управление локальным Desktop из терминала Pi

Включить графический вход на мониторе Pi до перезагрузки

```bash
sudo systemctl start display-manager
```

Вернуть автозапуск Desktop со следующей загрузки

```bash
sudo systemctl set-default graphical.target
```

Вернуть загрузку без Desktop со следующего запуска

```bash
sudo systemctl set-default multi-user.target
```

Выбрать один режим. Проверить через `systemctl get-default`. Когда перезагрузка допустима, выполнить `sudo reboot`. SSH отключится. Проверена только загрузка без Desktop.
