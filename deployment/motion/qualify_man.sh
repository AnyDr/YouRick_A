#!/usr/bin/env bash
# Disposable generated-wire MAN qualification; never start services or CAN.
set -euo pipefail
cd "$(dirname "$0")/../.."
[[ $(id -u) != 0 && $# == 0 && $(git branch --show-current) == main ]] || {
    echo "Run on main as the normal user" >&2; exit 1;
}
git diff --quiet HEAD -- .
HEAD=$(git rev-parse HEAD)
PYTHON="$HOME/.local/venvs/yorik-web/bin/python"
[[ -x "$PYTHON" ]] || { echo "Web venv Python missing" >&2; exit 1; }
WORK=$(mktemp -d /tmp/yorik-man-qual.XXXXXX)
echo "MAN QUALIFICATION HEAD: $HEAD"
echo "BUILD DIRECTORY: $WORK"
mkdir "$WORK/generated"
protoc -I contracts/ycl/v1 -I contracts/sch/v1 --python_out="$WORK/generated" \
    contracts/ycl/v1/ycl_transport_v1.proto contracts/sch/v1/sch_command_v1.proto
cmake -S core/sch -B "$WORK/sch" -DYORIK_SCH_WITH_YCL=ON -DYORIK_SCH_WITH_MOTION_IPC=OFF
cmake --build "$WORK/sch" -j2 --target sch_motion_ingress_probe
[[ $(git rev-parse HEAD) == "$HEAD" ]]
git diff --quiet HEAD -- .
sudo env PYTHONPATH="$PWD:$WORK/generated" "$PYTHON" -B tests/accept_sch_ownership.py \
    --probe "$WORK/sch/sch_motion_ingress_probe" --web-integration --motion-only
