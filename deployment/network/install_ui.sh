#!/usr/bin/env bash
# Add the narrow UI integration to the already verified N05 installation.
set -euo pipefail
[[ $(id -u) == 0 ]] || { echo "Run locally with sudo"; exit 1; }
source_dir="$(cd "$(dirname "$0")" && pwd)"
units_dir="$source_dir/../systemd"
runtime=/usr/local/libexec/yorik-network
for service in yorik-network-boot.service yorik-web.service yorik-operator-isolation.service; do
    systemctl is-active --quiet "$service"
done
systemctl is-enabled --quiet yorik-network-boot.service
/usr/bin/python3 -E -B "$runtime/network_transaction.py" check
/usr/bin/python3 -E -B - <<'PY_CHECK'
import json
from pathlib import Path
state = json.loads(Path("/var/lib/yorik-network/state.json").read_text())
if state["pending"] is not None or state.get("recovery") is not None:
    raise SystemExit("Network transaction or recovery present; stop")
PY_CHECK
install_once() {
    local src="$1" dst="$2"
    if [[ -e "$dst" || -L "$dst" ]]; then
        [[ ! -L "$dst" && -f "$dst" ]] && cmp -s "$src" "$dst" || {
            echo "Existing different file: $dst; stop"; exit 1;
        }
    fi
    install -o root -g root -m 0644 "$src" "$dst"
}
install_once "$source_dir/publish_status.py" "$runtime/publish_status.py"
for unit in yorik-network-switch@.service yorik-network-confirm@.service yorik-network-rollback.service; do
    dir="/etc/systemd/system/$unit.d"
    [[ ! -L "$dir" ]]
    install -d -o root -g root -m 0755 "$dir"
    install_once "$units_dir/51-yorik-network-status-worker.conf" "$dir/51-yorik-network-status.conf"
done
for unit in yorik-network-boot.service yorik-web.service; do
    dir="/etc/systemd/system/$unit.d"
    [[ ! -L "$dir" ]]
    install -d -o root -g root -m 0755 "$dir"
    if [[ "$unit" == yorik-network-boot.service ]]; then
        install_once "$units_dir/51-yorik-network-status-boot.conf" "$dir/51-yorik-network-status.conf"
    else
        install_once "$units_dir/51-yorik-network-ui.conf" "$dir/51-yorik-network-ui.conf"
    fi
done
# Snapshot before granting the narrow start permission. Existing root worker and
# private state files are not changed. No service restart here.
/usr/bin/python3 -E -B "$runtime/publish_status.py"
runuser -u yorick -- test -r /run/yorik-network-ui/status.json
systemd-analyze verify yorik-network-boot.service yorik-network-switch@standalone.service yorik-network-confirm@00000000-0000-0000-0000-000000000000.service yorik-network-rollback.service yorik-web.service
install_once "$source_dir/../polkit/50-yorik-network.rules" /etc/polkit-1/rules.d/50-yorik-network.rules
systemctl daemon-reload
echo "Network UI integration installed; build Frontend and restart HUD when ready."
