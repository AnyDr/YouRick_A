# Pi 5 and development environment

**Progress** — Pi 5 boots from NVMe. Windows VS Code Remote SSH reconnects with a key. Headless boot verified.

**Current checkpoint / next (28 Dec 2026)** — Development environment and Web toolchain in use; current reviewed source `2cc1be7`, eight operational services accepted within documented scopes. Repository status is not proof of the Pi working copy or installed inventory. S01.A: read-only target journald/storage/supervision inventory, then agree bounded persistent journal settings. No changes, restart or forced reboot for inventory. Current clean installation/repair remains TD-09. [Core handover](../04_Core_Integration/Developing.md) · [Canonical audit](../EngineeringAudit.md). Historical bench/toolchain records below.

**Bench note** — 2026-12-18: fan tachometer available, 0 RPM at 46.1 °C. Rotation under load has not been measured.

[§02](../../en/02_Main_Computer.md) · [§03](../../en/03_Storage.md) · [§19](../../en/19_Software_Architecture.md)

## Pi 5 bench record · 2026-12-17

Debian 13.8 Trixie · aarch64 · Linux 6.18.65+rpt-rpi-2712 · Git 2.47.3. NVMe: `/boot/firmware` → `nvme0n1p1`, `/` → `nvme0n1p2`. VS Code Remote SSH (Windows → Pi), key login confirmed. 16 packages upgraded, none removed.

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

Single post-reboot sample. Desktop sample: 1.1 GiB used, 6.8 GiB available. No demonstrated RAM saving. SSH readiness time was not measured.

## Local Desktop via the Pi terminal

Start the local display manager for this boot only

```bash
sudo systemctl start display-manager
```

Restore graphical startup from the next boot

```bash
sudo systemctl set-default graphical.target
```

Restore headless startup from the next boot

```bash
sudo systemctl set-default multi-user.target
```

Choose one default. Check with `systemctl get-default`. Reboot with `sudo reboot` when safe. SSH will disconnect. Only headless startup was tested.

## Web toolchain · 2026-12-21

Owner terminal inventory: Debian 13.8 / ARM64; Git 2.47.3; Python 3.13.5; Node.js 24.24.0 and npm 11.21.3 in owner-local installation. Python Web venv `~/.local/venvs/yorik-web`, pip 25.1.1. Repository `~/YouRick_A`, clean main at c4d3aa8. Backend 15 pinned binary packages installed; pip check and import test PASS. [Requirements](../../../web/backend/requirements.txt). Frontend: 25 packages installed; all eight pinned direct dependencies present, Vite 8.4.4 (linux-arm64, Node 24.24.0) and TypeScript 7.1.2 executable version checks PASS. npm reported 0 vulnerabilities at installation. [Manifest](../../../web/frontend/package.json) and [lockfile](../../../web/frontend/package-lock.json); owner push b059d4f, clean main. First local commit needed repository-local Git author identity, configured successfully. Application build, clean npm ci, browser/runtime and hardware tests pending.
