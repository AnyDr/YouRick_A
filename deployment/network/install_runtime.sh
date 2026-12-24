#!/usr/bin/env bash
# Deploy root-owned N05.C runtime without changing the active link or restarting HUD.
set -euo pipefail

[[ $(id -u) == 0 ]] || { echo "Run locally with sudo"; exit 1; }
source_dir="$(cd "$(dirname "$0")" && pwd)"
units_dir="$source_dir/../systemd"
runtime=/usr/local/libexec/yorik-network
dropin=/etc/systemd/system/yorik-web.service.d
boot=yorik-network-boot.service

# Do not install/start the boot owner unless current Development and AP checks pass.
systemctl is-active --quiet yorik-web.service
systemctl is-active --quiet yorik-operator-isolation.service
systemctl is-enabled --quiet yorik-operator-isolation.service
/usr/bin/python3 -E -B "$source_dir/network_transaction.py" check
/usr/bin/python3 -E -B - <<'PY_CHECK'
import json
from pathlib import Path
path = Path("/var/lib/yorik-network/state.json")
if path.exists() and json.loads(path.read_text(encoding="utf-8"))["pending"] is not None:
    raise SystemExit("Pending network transaction; no runtime installation")
PY_CHECK

if [[ -L "$runtime" || ( -e "$runtime" && ! -d "$runtime" ) ]]; then
    echo "Unexpected runtime directory; stop"
    exit 1
fi
install -d -o root -g root -m 0755 "$runtime"

# Existing different files are not replaced implicitly. An identical partial
# installation can be retried without touching unrelated services or state.
install_once() {
    local src="$1" dst="$2"
    if [[ -e "$dst" || -L "$dst" ]]; then
        [[ ! -L "$dst" && -f "$dst" ]] && cmp -s "$src" "$dst" || {
            echo "Existing different file: $dst; stop"
            exit 1
        }
    fi
    install -o root -g root -m 0644 "$src" "$dst"
}

for file in network_transaction.py prepare_profiles.py resolve_endpoint.py verify_isolation.py; do
    install_once "$source_dir/$file" "$runtime/$file"
done
units=(yorik-network-boot.service yorik-network-switch@.service yorik-network-confirm@.service
       yorik-network-rollback.service yorik-network-rollback.timer)
for file in "${units[@]}"; do
    install_once "$units_dir/$file" "/etc/systemd/system/$file"
done

systemd-analyze verify "${units[@]/#//etc/systemd/system/}"
systemctl daemon-reload

# On the running Development HUD the boot owner only validates and seeds the
# confirmed profile; no stop, restart, route or network change is performed.
systemctl start "$boot"
systemctl is-active --quiet "$boot"
/usr/bin/python3 -E -B "$runtime/network_transaction.py" check
/usr/bin/python3 -E -B "$runtime/network_transaction.py" status

# Keep existing unit and drop-ins (including isolated Pi maintenance) intact.
# Attach the boot dependency only after successful live initialization.
if [[ -L "$dropin" ]]; then
    echo "Unexpected HUD drop-in directory; stop"
    exit 1
fi
if [[ ! -d "$dropin" ]]; then
    install -d -o root -g root -m 0755 "$dropin"
fi
install_once "$units_dir/50-yorik-network-boot.conf" "$dropin/50-yorik-network-boot.conf"
systemctl daemon-reload
systemctl enable "$boot"
systemctl is-enabled --quiet "$boot"
for service in "$boot" yorik-web.service yorik-operator-isolation.service; do
    systemctl is-active --quiet "$service"
done
echo "Network boot owner installed; current link and HUD were not restarted."
