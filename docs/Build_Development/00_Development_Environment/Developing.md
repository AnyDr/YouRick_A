# Pi 5 and development environment

**Progress** — Pi 5 boots from NVMe. Windows VS Code Remote SSH reconnects with a key. Headless boot verified.

**Current checkpoint / next (28 Dec 2026)** — Development environment and Web toolchain in use; current reviewed source `2cc1be7`, eight operational services accepted within documented scopes. Repository status is not proof of the Pi working copy or installed inventory. S01.A existing bounded persistent journal verified; no changes, restart or forced reboot required. Further supervision/clean deployment qualification follows the canonical audit when required. Current clean installation/repair remains TD-09. [Core handover](../04_Core_Integration/Developing.md) · [Canonical audit](../EngineeringAudit.md). Historical bench/toolchain records below.

**Bench note** — 2026-12-18: fan tachometer available, 0 RPM at 46.1 °C. Rotation under load has not been measured.

[§02](../../en/02_Main_Computer.md) · [§03](../../en/03_Storage.md) · [§19](../../en/19_Software_Architecture.md)

## S01.A — system diagnostics baseline · 28 December 2026

Owner-reported read-only target inventory: Debian/Pi existing vendor `/usr/lib/systemd/journald.conf.d/40-rpi-volatile-storage.conf` sets volatile storage; local `/etc/systemd/journald.conf.d/60-yorik.conf` overrides it with:

```ini
[Journal]
Storage=persistent
SystemMaxUse=256M
SystemKeepFree=2G
MaxRetentionSec=7day
```

Actual `/var/log/journal` on ext4 NVMe root /dev/nvme0n1p2 (917 GiB total, 16 GiB used, 865 GiB available); journalctl disk usage 16 MiB, directory du 17 MiB, runtime journal 0. Two boot IDs listed, including previous 27 Dec 20:48–23:42 CET and current 28 Dec 15:07 CET start. Previous-boot `yorik-web.service` journal accessible through sudo; `-o cat | wc -l` returned 7344 output lines (not a count of distinct events). Vendor `syslog.conf` sets ForwardToSyslog=yes, rsyslog.service inactive; no evidence requiring forwarding changes. Eight operational services running, NRestarts=0 at sampled instant; WatchdogUSec=15s for Vision/Storage, 0 for other six. Snapshot is not a hang-recovery or long-duration reliability qualification.

**S01.A PASS within scope:** existing configuration and cross-boot persistence established; no modification, extra restart, new service, manual log rotation or injected failure. Full seven-day retention under load/rotation not tested; configured limits are not guaranteed retention duration. No claim that root-client access is available without sudo, or that either deferred incident is resolved. Preserve current local drop-in; reproducible provisioning/repair remains TD-09. Follow [canonical audit](../EngineeringAudit.md).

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

## S01.C.2 — native Logger build dependency · 28 December 2026

Target GNU C++ 14.2.0, CMake 3.31 (reported from paths), Protobuf 3.21.12, Python 3.13.5. First configure at `cfc921f` failed finding OpenSSL Crypto headers and library. APT simulation confirmed only `libssl-dev` would be installed, zero upgraded/removed; owner installed `libssl-dev:arm64` `3.5.10-1~deb13u1+rpt1` from Raspberry Pi repository (4,847 kB download, 16.9 MB reported additional disk). This is a build dependency for native Logger SHA-256 receipt verification, not a TLS configuration change. Full disposable acceptance/build wrapper subsequently completed. Retain `libssl-dev` in native Logger build prerequisites, including future reproducible provisioning (TD-09); no version-wide package upgrade or service restart ordered. [Logger acceptance](../../../logger/Developing.md).
