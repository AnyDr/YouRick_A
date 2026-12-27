#!/usr/bin/env bash
# Owner-attended, no live switch/confirm, capture or power request.
set -euo pipefail
cd "$(dirname "$0")/../.."
ROOT="$PWD"
BASE=35296bc4a595cd7bdd0cb059dfe88ff4c3482bf2
[[ -z $(git status --porcelain --untracked-files=no) ]]
git merge-base --is-ancestor "$BASE" HEAD
WEBPY="$HOME/.local/venvs/yorik-web/bin/python"
if (( $# > 1 )); then
    echo "Usage: $0 [existing owner-owned network admission build]" >&2
    exit 2
fi
if (( $# == 1 )); then
    B=$(realpath -e -- "$1")
    [[ "$B" == "$(realpath -e -- "$HOME")"/yorik-network-admission.* &&
       -d "$B/sch" && -O "$B" && -f "$B/sch/CMakeCache.txt" ]]
    grep -Fxq "CMAKE_HOME_DIRECTORY:INTERNAL=$ROOT/core/sch" "$B/sch/CMakeCache.txt"
else
    B=$(mktemp -d "$HOME/yorik-network-admission.XXXXXX")
fi
echo "Build: $B"
mkdir -p "$B/py" "$B/old-py" "$B/old-proto"
trap 'echo "Build retained at $B for inspection"' EXIT
echo '=== NATIVE BUILD AND CTEST ==='
cmake -S core/sch -B "$B/sch" -DCMAKE_BUILD_TYPE=Release
cmake --build "$B/sch" -j2
ctest --test-dir "$B/sch" --output-on-failure
for proto in contracts/*/v1/*.proto; do
    protoc -I "$(dirname "$proto")" -I contracts/ycl/v1 --python_out="$B/py" "$proto"
done
git show "$BASE:contracts/sch/v1/sch_command_v1.proto" > "$B/old-proto/sch_command_v1.proto"
protoc -I "$B/old-proto" -I contracts/ycl/v1 --python_out="$B/old-py" "$B/old-proto/sch_command_v1.proto"
export PYTHONPATH="$B/py:$ROOT/web/backend:$ROOT"
echo '=== FOCUSED REGRESSION ==='
/usr/bin/python3 -B -m unittest discover -s tests -p test_sch_registry_generator.py
/usr/bin/python3 -B -m unittest discover -s tests -p test_network_admission_update.py
for py in /usr/bin/python3 "$WEBPY"; do
    "$py" -B -m unittest discover -s tests -p test_sch_client.py
done
"$WEBPY" -B -m unittest discover -s web/tests -p test_network_management.py
node --test web/tests/test_network_policy.mjs
(cd web/frontend && npm run build -- --outDir "$B/dist")
echo '=== ISOLATED WIRE ACCEPTANCE ==='
sudo env PYTHONPATH="$PYTHONPATH" /usr/bin/python3 -B tests/accept_sch_capture.py --sch "$B/sch/yorik_sch"
echo '=== COORDINATED INSTALLATION ==='
sudo /usr/bin/python3 -B deployment/core/update_network_admission.py "$B"
echo '=== NETWORK ADMISSION READY FOR OWNER ATTENDED SWITCH ==='
