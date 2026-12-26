#!/usr/bin/env bash
# Full isolated Web regression, with one explicit interpreter for both runners.
set -euo pipefail

if [[ $# -lt 1 || $# -gt 3 ]]; then
    echo "Usage: bash web/tests/run_regression.sh /absolute/web/python [generated-protobuf-dir] [all|backend|frontend]" >&2
    exit 2
fi
WEBPY=$1
GEN=${2:-}
MODE=${3:-all}
case "$MODE" in all|backend|frontend) ;; *) echo "Invalid mode: $MODE" >&2; exit 2;; esac
[[ "$WEBPY" = /* && -f "$WEBPY" && -x "$WEBPY" ]] || { echo "Explicit executable Web Python required" >&2; exit 2; }
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
cd "$ROOT"
# Refuse inherited deployment configuration rather than probing real sockets/services.
while IFS= read -r name; do
    case "$name" in YORIK_TEST_PYTHON) ;; YORIK_*)
        echo "Unset deployment variable $name before isolated regression" >&2; exit 2;;
    esac
done < <(compgen -e)
export PYTHONNOUSERSITE=1
export YORIK_TEST_PYTHON="$WEBPY"
export PYTHONPATH="$ROOT:$ROOT/web/backend:$ROOT/web/tests:$ROOT/tests"
if [[ "$MODE" != frontend ]]; then
    [[ "$GEN" = /* && -d "$GEN" ]] || { echo "Explicit generated Protobuf directory required for backend regression" >&2; exit 2; }
    export PYTHONPATH="$GEN:$PYTHONPATH"
fi
"$WEBPY" -B -c 'import fastapi, uvicorn, websockets, sys; print("Web Python:", sys.executable)'
if [[ "$MODE" != backend ]]; then
    node -e 'if(typeof require("node:module").registerHooks!=="function") throw Error("Node registerHooks required")'
fi
if [[ "$MODE" != frontend ]]; then
    "$WEBPY" -B -c 'import zmq, google.protobuf, sdh_state_v1_pb2, sch_command_v1_pb2, vision_worker_v1_pb2, ycl_transport_v1_pb2'
    echo "=== BACKEND REGRESSION ==="
    "$WEBPY" -B - <<'PY'
import sys
import unittest
suite = unittest.defaultTestLoader.discover("web/tests", pattern="test_*.py")
result = unittest.TextTestRunner(verbosity=0).run(suite)
if result.skipped:
    print("Unexpected skipped checks:", result.skipped, file=sys.stderr)
sys.exit(0 if result.wasSuccessful() and not result.skipped else 1)
PY
fi
if [[ "$MODE" != backend ]]; then
    echo "=== FRONTEND REGRESSION ==="
    node --test web/tests/test_*.mjs
fi
