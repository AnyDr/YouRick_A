#!/usr/bin/env bash
# Build the complete Registry 11 candidate without touching installed services/CAN.
set -euo pipefail
cd "$(dirname "$0")/../.."
[[ $(id -u) != 0 && $# == 1 && -d "$1" && $(git branch --show-current) == main ]] || {
    echo "Use an empty build directory as the normal user on main" >&2; exit 1;
}
git diff --quiet HEAD -- .
WORK=$(realpath -e "$1")
[[ -z $(ls -A "$WORK") ]] || { echo "Build directory must be empty" >&2; exit 1; }
HEAD=$(git rev-parse HEAD)
while IFS= read -r name; do
    case "$name" in YORIK_*) echo "Unset deployment variable $name" >&2; exit 2;; esac
done < <(compgen -e)
export PATH="$HOME/.local/opt/node-v24.24.0-linux-arm64/bin:$PATH"
PY="$HOME/.local/venvs/yorik-web/bin/python"
[[ -x "$PY" ]] || { echo "Web venv Python missing" >&2; exit 1; }
/usr/bin/python3 -B -c 'import json; assert json.load(open("contracts/data_registry.json"))["registry_revision"] == 11'
echo "REGISTRY11 BUILD HEAD: $HEAD"
echo "BUILD DIRECTORY: $WORK"
# Existing native Motion/SCH/SDH tests and receipt; no historical staging.
bash deployment/motion/build.sh "$WORK"
cmake -S core/system_monitor -B "$WORK/monitor" -DYORIK_SDH_WITH_YCL=ON
cmake --build "$WORK/monitor" -j2 --target yorik_system_monitor system_monitor_tests network_profile_tests
cmake -S core/ssm -B "$WORK/ssm" -DYORIK_SDH_WITH_YCL=ON
cmake --build "$WORK/ssm" -j2 --target yorik_ssm ssm_tests
cmake -S core/robot_logic -B "$WORK/logic" -DYORIK_SDH_WITH_YCL=ON -DYORIK_LOGIC_WITH_YCL=ON
cmake --build "$WORK/logic" -j2 --target robot_logic_probe robot_logic_tests
"$WORK/monitor/system_monitor_tests"
"$WORK/monitor/network_profile_tests"
"$WORK/ssm/ssm_tests"
"$WORK/logic/robot_logic_tests"
for suite in ssm peripheral; do
    /usr/bin/python3 -B -m unittest discover -s tests -p "test_${suite}_runtime.py"
done
/usr/bin/python3 -B -m unittest discover -s tests -p test_registry11_inventory.py

mkdir "$WORK/web-generated"
includes=()
protos=()
for family in ycl sdh sch vision storage logger motion; do
    includes+=("-Icontracts/$family/v1")
    for path in contracts/"$family"/v1/*.proto; do protos+=("$path"); done
done
protoc "${includes[@]}" --python_out="$WORK/web-generated" "${protos[@]}"
bash web/tests/run_regression.sh "$PY" "$WORK/web-generated" all
npm --prefix web/frontend run build -- --outDir "$WORK/dist"
# Only tracked application files enter the candidate Web runtime.
git archive "$HEAD" web/backend/app | tar -xf - -C "$WORK"
[[ $(git rev-parse HEAD) == "$HEAD" ]]
git diff --quiet HEAD -- .
/usr/bin/python3 -I -B deployment/motion/registry11_inventory.py receipt --build "$WORK"
