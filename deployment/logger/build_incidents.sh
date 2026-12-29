#!/usr/bin/env bash
# Target source qualification only. No installed service changes or CAN.
set -euo pipefail
cd "$(dirname "$0")/../.."
[[ $(id -u) != 0 && $# == 1 && -d "$1" && $(git branch --show-current) == main ]]
git diff --quiet HEAD -- .
WORK="$(realpath -e "$1")"
[[ -z "$(ls -A "$WORK")" ]] || { echo "Build directory must be empty" >&2; exit 1; }
HEAD="$(git rev-parse HEAD)"
mkdir "$WORK/generated"
protoc -I contracts/ycl/v1 -I contracts/logger/v1 --python_out="$WORK/generated" \
    contracts/ycl/v1/ycl_transport_v1.proto contracts/logger/v1/logger_event_v1.proto
cmake -S core/motion -B "$WORK/motion" -DYORIK_MOTION_WITH_YCL=ON -DYORIK_MOTION_WITH_SDH=ON -DBUILD_TESTING=ON
cmake --build "$WORK/motion" -j2 --target yorik_motion yorik_motion_log_tests
"$WORK/motion/yorik_motion_log_tests"
cmake -S logger/cpp -B "$WORK/logger"
cmake --build "$WORK/logger" -j2 --target logger_owner_tests logger_client_probe
"$WORK/logger/logger_owner_tests"
PYTHONPATH="$PWD:$WORK/generated" /usr/bin/python3 -B tests/accept_logger_ipc.py
PYTHONPATH="$PWD:$WORK/generated" /usr/bin/python3 -B tests/accept_logger_client.py --probe "$WORK/logger/logger_client_probe"
for suite in logger_store logger_live logger_deployment logger_incidents_stage motion_runtime sch_runtime; do
    PYTHONPATH="$PWD:$WORK/generated" /usr/bin/python3 -B -m unittest discover -s tests -p "test_${suite}.py"
done
WEBPY="$HOME/.local/venvs/yorik-web/bin/python"
PYTHONPATH="$PWD:$PWD/web/backend:$PWD/web/tests:$WORK/generated" "$WEBPY" -B -m unittest test_logger_events test_control_connection test_logger_gateway
[[ $(git rev-parse HEAD) == "$HEAD" ]]
git diff --quiet HEAD -- .
printf '%s\n' "$HEAD" > "$WORK/source-head"
/usr/bin/python3 -B - "$WORK" <<'PYBUILD'
import hashlib, json, sys
from pathlib import Path
root = Path(sys.argv[1])
names = ("motion/yorik_motion", "generated/ycl_transport_v1_pb2.py", "generated/logger_event_v1_pb2.py")
with (root / "incident-build.json").open("x") as out:
    json.dump({name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in names}, out)
PYBUILD
echo "LOGGER_INCIDENTS_SOURCE_CHECKS_COMPLETE (no CAN; target staging still required)"
