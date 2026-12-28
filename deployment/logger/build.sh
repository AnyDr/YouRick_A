#!/usr/bin/env bash
# Unprivileged rebuild of the target-qualified source, no installed changes.
set -euo pipefail
cd "$(dirname "$0")/../.."
[[ $(id -u) != 0 && $# == 1 && -d "$1" ]] || { echo "Use an empty build directory as the normal user" >&2; exit 1; }
WORK="$(realpath -e "$1")"
[[ -z "$(ls -A "$WORK")" ]] || { echo "Build directory must be empty" >&2; exit 1; }
mkdir "$WORK/generated"
protoc -I contracts/ycl/v1 -I contracts/logger/v1 --python_out="$WORK/generated" \
    contracts/ycl/v1/ycl_transport_v1.proto contracts/logger/v1/logger_event_v1.proto
for source in sch ssm robot_logic; do
    cmake -S "core/$source" -B "$WORK/$source"
    if [[ "$source" == robot_logic ]]; then target=robot_logic_probe; else target="yorik_$source"; fi
    cmake --build "$WORK/$source" -j2 --target "$target"
done
echo "LOGGER_C23_DEPLOY_BUILD_COMPLETE"
