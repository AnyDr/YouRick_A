#!/usr/bin/env bash
# Unprivileged target qualification; never start installed services or CAN.
set -euo pipefail
cd "$(dirname "$0")/../.."
[[ $(id -u) != 0 && $# == 1 && -d "$1" && $(git branch --show-current) == main ]] || {
    echo "Use an empty build directory as the normal user on main" >&2; exit 1;
}
git diff --quiet HEAD -- .
WORK="$(realpath -e "$1")"
[[ -z "$(ls -A "$WORK")" ]] || { echo "Build directory must be empty" >&2; exit 1; }
HEAD="$(git rev-parse HEAD)"
mkdir "$WORK/generated"
protoc -I contracts/ycl/v1 -I contracts/sdh/v1 -I contracts/motion/v1 \
    --python_out="$WORK/generated" \
    contracts/ycl/v1/ycl_transport_v1.proto \
    contracts/sdh/v1/sdh_state_v1.proto \
    contracts/motion/v1/motion_command_v1.proto
cmake -S core/motion -B "$WORK/motion" -DYORIK_MOTION_WITH_YCL=ON -DYORIK_MOTION_WITH_SDH=ON -DBUILD_TESTING=ON
cmake --build "$WORK/motion" -j2 --target yorik_motion yorik_motion_tests yorik_service_tests \
    yorik_telemetry_tests yorik_motion_wire_tests yorik_motion_bridge_wire_tests \
    robomaster_transport_tests robomaster_stream_tests robomaster_tx_tests
cmake -S core/sch -B "$WORK/sch" -DYORIK_SCH_WITH_YCL=ON -DYORIK_SCH_WITH_MOTION_IPC=ON
cmake --build "$WORK/sch" -j2 --target yorik_sch sch_core_tests sch_ownership_tests \
    sch_motion_lane_tests sch_motion_bridge_tests sch_motion_owner_tests
cmake -S core/sdh -B "$WORK/sdh" -DYORIK_SDH_WITH_YCL=ON
cmake --build "$WORK/sdh" -j2 --target yorik_sdh sdh_core_tests
for target in yorik_motion_tests yorik_service_tests yorik_telemetry_tests yorik_motion_wire_tests; do
    "$WORK/motion/$target"
done
for target in robomaster_transport_tests robomaster_stream_tests robomaster_tx_tests; do
    "$WORK/motion/vendor/$target"
done
for target in sch_core_tests sch_ownership_tests sch_motion_lane_tests sch_motion_bridge_tests sch_motion_owner_tests; do
    "$WORK/sch/$target"
done
"$WORK/sdh/sdh_core_tests"
for suite in motion core sch logic; do
    /usr/bin/python3 -B -m unittest discover -s tests -p "test_${suite}_runtime.py"
done
for suite in stage cutover idle_release stabilization_release; do
    /usr/bin/python3 -B -m unittest discover -s tests -p "test_motion_${suite}.py"
done
[[ $(git rev-parse HEAD) == "$HEAD" ]]
git diff --quiet HEAD -- .
# This marker is only a build receipt, NOT cross-principal or target readiness.
printf '%s\n' "$HEAD" > "$WORK/source-head"
/usr/bin/python3 -B - "$WORK" <<'PYBUILD'
import hashlib, json, sys
from pathlib import Path
root = Path(sys.argv[1])
names = ("motion/yorik_motion", "motion/yorik_motion_bridge_wire_tests",
         "sch/yorik_sch", "sdh/yorik_sdh",
         "generated/ycl_transport_v1_pb2.py", "generated/sdh_state_v1_pb2.py",
         "generated/motion_command_v1_pb2.py")
with (root / "build.json").open("x") as out:
    json.dump({name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in names}, out)
PYBUILD
echo "MOTION_SOURCE_CHECKS_COMPLETE (no CAN; separate-principal test still required)"
