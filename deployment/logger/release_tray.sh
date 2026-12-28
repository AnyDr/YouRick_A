#!/usr/bin/env bash
# HUD-only update; independent services keep running. Refresh HUD after success.
set -euo pipefail
cd "$(dirname "$0")/../.."
[[ $(id -u) != 0 && $(git branch --show-current) == main ]]
git diff --quiet HEAD -- .
while IFS= read -r name; do
  case "$name" in YORIK_*) echo "Unset deployment variable $name" >&2; exit 2;; esac
done < <(compgen -e)
export PATH="$HOME/.local/opt/node-v24.24.0-linux-arm64/bin:$PATH"
node --test web/tests/test_live_presentation.mjs web/tests/test_test_presentation.mjs web/tests/test_startup_status.mjs
/usr/bin/python3 -B -m unittest discover -s tests -p test_logger_deployment.py
npm --prefix web/frontend run build
echo '=== HUD TRAY SOURCE CHECKS COMPLETE ==='
sudo /usr/bin/python3 -I -B deployment/logger/update_tray.py apply
