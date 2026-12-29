#!/usr/bin/env bash
# Build and qualify Web as the normal user; only the final exchange uses sudo.
set -euo pipefail
cd "$(dirname "$0")/../.."
[[ $(id -u) != 0 && $(git branch --show-current) == main ]]
git diff --quiet HEAD -- .
HEAD=$(git rev-parse HEAD)
while IFS= read -r name; do
    case "$name" in YORIK_*) echo "Unset deployment variable $name" >&2; exit 2;; esac
done < <(compgen -e)
export PATH="$HOME/.local/opt/node-v24.24.0-linux-arm64/bin:$PATH"
PY="$HOME/.local/venvs/yorik-web/bin/python"
WORK=$(mktemp -d -t yorik-motion-web.XXXXXX)
trap 'rm -rf -- "$WORK"' EXIT
mkdir "$WORK/generated"
includes=()
protos=()
for family in ycl sdh sch vision storage logger motion; do
    includes+=("-Icontracts/$family/v1")
    for path in contracts/"$family"/v1/*.proto; do protos+=("$path"); done
done
protoc "${includes[@]}" --python_out="$WORK/generated" "${protos[@]}"
bash web/tests/run_regression.sh "$PY" "$WORK/generated" all
/usr/bin/python3 -B -m unittest discover -s tests -p test_motion_web_release.py
npm --prefix web/frontend run build -- --outDir "$WORK/dist"
[[ $(git rev-parse HEAD) == "$HEAD" ]]
git diff --quiet HEAD -- .
echo '=== MOTION WEB SOURCE CHECKS COMPLETE ==='
sudo /usr/bin/python3 -I -B deployment/motion/web_release.py apply --head "$HEAD" --dist "$WORK/dist"
