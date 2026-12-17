# Pi 5 and development environment

**Progress** — Pi 5 boots from NVMe. Windows VS Code Remote SSH reconnects with a key. Headless boot verified.

**Next** — Confirm the working copy on the Pi (origin, main, clean status) before D02. Local Codex is optional.

**Bench note** — 2026-12-18: fan tachometer available, 0 RPM at 46.1 °C. Rotation under load has not been measured.

[§02](../../docs/en/02_Main_Computer.md) · [§03](../../docs/en/03_Storage.md) · [§19](../../docs/en/19_Software_Architecture.md)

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
