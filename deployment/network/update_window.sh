#!/usr/bin/env bash
# Upgrade only the installed transaction deadline and associated timer.
set -euo pipefail
[[ $(id -u) == 0 ]] || { echo "Run locally with sudo"; exit 1; }
source_dir="$(cd "$(dirname "$0")" && pwd)"
runtime=/usr/local/libexec/yorik-network/network_transaction.py
timer=/etc/systemd/system/yorik-network-rollback.timer
new_runtime="$source_dir/network_transaction.py"
new_timer="$source_dir/../systemd/yorik-network-rollback.timer"
for path in "$runtime" "$timer"; do
    [[ -f "$path" && ! -L "$path" && $(stat -c %u "$path") == 0 ]]
done
# Refuse unrelated local changes and allow an identical or partially completed upgrade.
cmp -s "$runtime" "$new_runtime" ||
    cmp -s "$runtime" <(sed 's/^WINDOW = 300$/WINDOW = 120/' "$new_runtime") ||
    { echo "Unexpected installed network runtime; stop"; exit 1; }
cmp -s "$timer" "$new_timer" ||
    cmp -s "$timer" <(sed 's/^OnActiveSec=300s$/OnActiveSec=120s/' "$new_timer") ||
    { echo "Unexpected installed rollback timer; stop"; exit 1; }
for service in yorik-network-boot.service yorik-operator-isolation.service yorik-web.service; do
    systemctl is-active --quiet "$service"
done
# Hold the same lock as the root workers until both installed values and HUD agree.
exec 9>/var/lib/yorik-network/lock
flock -n 9 || { echo "Network transaction in progress; stop"; exit 1; }
python3 -E -B - <<'PY_CHECK'
import json
from pathlib import Path
state = json.loads(Path("/var/lib/yorik-network/state.json").read_text())
if state["pending"] is not None or state.get("recovery") is not None or not state["confirmed"]:
    raise SystemExit("Network transaction or recovery present; stop")
PY_CHECK
[[ "$(systemctl show -p ActiveState --value yorik-network-rollback.timer)" == inactive ]]
atomic_install() {
    local src="$1" dst="$2" tmp
    tmp="$(mktemp "$(dirname "$dst")/.yorik-window.XXXXXX")"
    if ! install -o root -g root -m 0644 "$src" "$tmp" || ! mv -fT "$tmp" "$dst"; then
        rm -f "$tmp"
        return 1
    fi
}
# Lengthen the independent watchdog first. A partial upgrade cannot leave a
# 300-second journal with a shorter timer that fires early and misses rollback.
atomic_install "$new_timer" "$timer"
systemctl daemon-reload
atomic_install "$new_runtime" "$runtime"
systemctl restart yorik-web.service
systemctl is-active --quiet yorik-web.service
echo "Network confirmation window: 300 seconds"
