#!/usr/bin/env bash
# Target qualification of the source release, no service installation/activation.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$PWD"
WORK="$(mktemp -d -t yorik-logger-c23-XXXXXX)"
trap 'rm -rf -- "$WORK"' EXIT
GEN="$WORK/generated"
mkdir "$GEN"
echo '=== LOGGER C.2.3 SOURCE ==='
git rev-parse HEAD
protoc -I contracts/ycl/v1 -I contracts/logger/v1 --python_out="$GEN" \
  contracts/ycl/v1/ycl_transport_v1.proto contracts/logger/v1/logger_event_v1.proto
cmake -S logger/cpp -B "$WORK/logger"
cmake --build "$WORK/logger" -j2 --target logger_owner_tests logger_client_probe sch_core_tests sch_ownership_tests robot_logic_tests
for binary in logger_owner_tests sch/sch_core_tests sch/sch_ownership_tests logic/robot_logic_tests; do
  "$WORK/logger/$binary"
done
for PY in /usr/bin/python3 "$HOME/.local/venvs/yorik-web/bin/python"; do
  "$PY" --version
  PYTHONPATH="$ROOT:$GEN" "$PY" -B -m unittest discover -s tests -p 'test_logger*.py' -v
  PYTHONPATH="$ROOT:$GEN" "$PY" -B tests/accept_logger_ipc.py
  PYTHONPATH="$ROOT:$GEN" "$PY" -B tests/accept_logger_client.py --probe "$WORK/logger/logger_client_probe"
done
for source in sch ssm robot_logic; do
  cmake -S "core/$source" -B "$WORK/$source"
  if [[ "$source" == robot_logic ]]; then target=robot_logic_probe; else target="yorik_$source"; fi
  cmake --build "$WORK/$source" -j2 --target "$target"
done
systemd-analyze verify --man=no deployment/logger/yorik-logger.service
echo '=== LOGGER C.2.3 CROSS-UID QUALIFICATION (sudo, isolated /run fixture only) ==='
sudo env PYTHONPATH="$ROOT:$GEN" /usr/bin/python3 -B tests/accept_logger_capabilities.py --generated "$GEN"
echo '=== S01.C.2.3 SOURCE CHECKS COMPLETE ==='
