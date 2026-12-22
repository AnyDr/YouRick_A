#!/usr/bin/env bash
# Manual, isolated Preview acceptance. Never restarts the running HUD.
set -euo pipefail

MODE="${1:-}"
IP="${2:-}"
if [[ "$MODE" != single && "$MODE" != load ]] || [[ -z "$IP" ]]; then
    echo "Usage: bash web/tests/run_state_acceptance.sh single|load PRIVATE_IPV4 [CA_PEM]"
    exit 2
fi
cd "$(dirname "$0")/../.."
PY="$HOME/.local/venvs/yorik-web/bin/python"
PKI="$HOME/.local/share/yorik-pki"
CA="${3:-$PKI/ca.pem}"
ORIGIN="https://$IP:8001"

# Reject non-private/ambiguous addresses before binding or prompting for credentials.
PYTHONPATH=web/backend:web/tests "$PY" -B - "$ORIGIN" <<'PY'
import sys
from accept_state_wss import valid_origin
if not valid_origin(sys.argv[1]):
    raise SystemExit("ERROR: private IPv4 address required")
PY

if ! ip -4 -o addr show | awk '{split($4,a,"/"); print a[1]}' | grep -Fx "$IP" >/dev/null; then
    echo "ERROR: requested IPv4 address is not assigned to this Pi"
    exit 1
fi
if [[ ! -r "$CA" ]]; then
    ls -1 "$PKI"
    read -r -p "CA certificate path: " CA
fi
openssl verify -CAfile "$CA" -verify_ip "$IP" "$PKI/server.pem"
if [[ -n "$(ss -H -ltn 'sport = :8001')" ]]; then
    echo "ERROR: port 8001 already occupied; stop the previous test instance first"
    exit 1
fi

LOG="$(mktemp /tmp/yorik-wss-acceptance.XXXXXX.log)"
echo "=== STARTING ISOLATED TEST BACKEND ==="
echo "Server log: $LOG"
YORIK_PREVIEW_ORIGIN="$ORIGIN" YORIK_PREVIEW_NETWORK="$IP/32" PYTHONPATH=web/backend \
"$PY" -B -m uvicorn app.main:app \
    --host "$IP" --port 8001 \
    --ssl-certfile "$PKI/server.pem" --ssl-keyfile "$PKI/server.key" \
    --no-proxy-headers --workers 1 --ws auto --ws-max-size 4096 \
    --ws-per-message-deflate false --limit-concurrency 32 >"$LOG" 2>&1 &
PID=$!
cleanup() {
    kill "$PID" 2>/dev/null || true
    wait "$PID" 2>/dev/null || true
    echo "=== TEST BACKEND STOPPED ==="
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
READY=0
for _ in $(seq 1 50); do
    if ! kill -0 "$PID" 2>/dev/null; then
        cat "$LOG"
        exit 1
    fi
    if grep -q "Uvicorn running on" "$LOG"; then
        READY=1
        break
    fi
    sleep .2
done
cat "$LOG"
if [[ "$READY" -ne 1 ]]; then
    echo "ERROR: Backend startup timeout"
    exit 1
fi

echo "=== RUNNING WSS ACCEPTANCE ($MODE) ==="
if [[ "$MODE" == load ]]; then
    PYTHONPATH=web/backend "$PY" -B web/tests/accept_state_load.py \
        --origin "$ORIGIN" --ca "$CA" --pid "$PID"
else
    PYTHONPATH=web/backend "$PY" -B web/tests/accept_state_wss.py \
        --origin "$ORIGIN" --ca "$CA"
fi
echo "=== TEST COMPLETED ==="
