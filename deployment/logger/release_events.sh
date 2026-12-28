#!/usr/bin/env bash
# One target build/check/install for the approved C.2.3 fix + C.3 HUD.
set -euo pipefail
cd "$(dirname "$0")/../.."
[[ $# == 1 && $(id -u) != 0 && $(git branch --show-current) == main ]]
FIX="$(realpath -e "$1")"
[[ -x "$FIX/sch/yorik_sch" && -x "$FIX/sch/sch_ownership_probe" ]]
git diff --quiet 25da1683b6c18432aa54c4bc821aa0ab98ba0b56 HEAD -- core/sch logger/cpp
git diff --quiet HEAD -- .
while IFS= read -r name; do
  case "$name" in YORIK_TEST_PYTHON) ;; YORIK_*) echo "Unset deployment variable $name" >&2; exit 2;; esac
done < <(compgen -e)
WORK="$(mktemp -d -t yorik-events-web-XXXXXX)"
trap 'rm -rf -- "$WORK"' EXIT
includes=()
protos=()
for family in ycl logger sch sdh storage vision; do
  includes+=("-Icontracts/$family/v1")
  protos+=(contracts/"$family"/v1/*.proto)
done
protoc "${includes[@]}" --python_out="$WORK" "${protos[@]}"
export PYTHONPATH="$WORK:$PWD:$PWD/web/backend:$PWD/web/tests:$PWD/tests"
WEBPY="$HOME/.local/venvs/yorik-web/bin/python"
export YORIK_TEST_PYTHON="$WEBPY"
"$WEBPY" -B -m unittest -v test_logger_gateway \
  test_role_sessions.RoleSessionTests.test_actual_session_routes_and_legacy_power_gate
/usr/bin/python3 -B -m unittest discover -s tests -p test_logger_deployment.py
export PATH="$HOME/.local/opt/node-v24.24.0-linux-arm64/bin:$PATH"
npm --prefix web/frontend run build
echo '=== EVENTS SOURCE CHECKS COMPLETE ==='
sudo /usr/bin/python3 -I -B deployment/logger/update_events.py apply "$FIX"
