#!/usr/bin/env bash
# One UTC release, one source/HUD exchange. No network profile or RTC mutation.
set -euo pipefail
cd "$(dirname "$0")/../.."
[[ $(id -u) != 0 && $(git branch --show-current) == main ]]
git diff --quiet HEAD -- .
while IFS= read -r name; do
  case "$name" in YORIK_*) echo "Unset deployment variable $name" >&2; exit 2;; esac
done < <(compgen -e)
systemctl is-active --quiet systemd-timesyncd.service || { echo "Existing systemd-timesyncd not active; inspect NTP provider before continuing" >&2; exit 2; }
if [[ $(systemctl is-enabled systemd-timesyncd.service) != enabled ]]; then
  sudo systemctl enable systemd-timesyncd.service
fi
[[ $(timedatectl show -p NTPSynchronized --value) == yes ]] || { echo "Wait for NTP synchronization on an Internet-connected Wi-Fi network" >&2; exit 2; }
echo "=== SYSTEM CLOCK ==="
timedatectl status
timedatectl timesync-status
WORK="$(mktemp -d -t yorik-utc-XXXXXX)"
trap 'rm -rf -- "$WORK"' EXIT
bash deployment/logger/build.sh "$WORK"
cmake -S logger/cpp -B "$WORK/logger"
cmake --build "$WORK/logger" -j2 --target logger_owner_tests logger_client_probe
"$WORK/logger/logger_owner_tests"
PYTHONPATH="$PWD:$WORK/generated" /usr/bin/python3 -B tests/accept_logger_client.py --probe "$WORK/logger/logger_client_probe"
/usr/bin/python3 -B -m unittest discover -s tests -p test_logger_deployment.py
export PATH="$HOME/.local/opt/node-v24.24.0-linux-arm64/bin:$PATH"
npm --prefix web/frontend run build
echo '=== LOGGER UTC SOURCE CHECKS COMPLETE ==='
sudo /usr/bin/python3 -I -B deployment/logger/update_utc.py apply "$WORK"
