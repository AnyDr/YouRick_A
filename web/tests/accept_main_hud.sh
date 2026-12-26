#!/usr/bin/env bash
# B.1 interactive Pi/Wi-Fi acceptance, temporary runtime systemd override only.
set -euo pipefail

[[ -t 0 ]] || { echo "Run interactively on Pi"; exit 1; }
[[ $# == 1 ]] || { echo "Usage: bash web/tests/accept_main_hud.sh /absolute/generated-proto-directory"; exit 1; }
REPO=$(pwd -P)
GEN=$(realpath -e "$1")
[[ -f "$GEN/vision_worker_v1_pb2.py" && -f "$GEN/ycl_transport_v1_pb2.py" && -f "$REPO/web/frontend/dist/index.html" ]]
# Restrict interpolation into the runtime systemd file.
[[ "$REPO" =~ ^/[a-zA-Z0-9_./-]+$ && "$GEN" =~ ^/[a-zA-Z0-9_./-]+$ ]]
SERVICE=yorik-web.service
DROP=/run/systemd/system/$SERVICE.d/90-vision-b1-bench.conf
CONFIG=/etc/yorik-web/preview.env
DEVICE=/base/axi/pcie@1000120000/rp1/i2c@80000/imx708@1a
systemctl is-active --quiet "$SERVICE"
if pgrep -af '[p]ython.*-m vision.worker'; then echo "STOP: another Vision Worker is active"; exit 1; fi
sudo -v
sudo test ! -e "$DROP"
BEFORE=$(sudo sha256sum "$CONFIG")
BASEPID=$(systemctl show -p MainPID --value "$SERVICE")
# Existing D.2.3 read-only fixture is an accepted baseline, not a live Worker.
# Snapshot only the variables affected by this test; preserve absent vs empty.
service_config(){
    /usr/bin/python3 - "$1" "${2:-}" <<'PY'
import json,os,sys
env=dict(x.split(b"=",1) for x in open(f"/proc/{int(sys.argv[1])}/environ","rb").read().split(b"\0") if b"=" in x)
names=(b"YORIK_PREVIEW_SOCKET",b"YORIK_VISION_SOCKET",b"YORIK_MEDIA_ROOT",
       b"PYTHONPATH",b"YORIK_PREVIEW_ISOLATED_POWER",b"YORIK_PREVIEW_NETWORK_MANAGEMENT")
if sys.argv[2]=="preflight":
    if any(env.get(k) for k in names[:2]):
        raise SystemExit("STOP: existing Vision/Preview endpoint; resolve prior deployment first")
    fixture=os.fsencode(os.path.join(os.path.realpath(os.environ["HOME"]),"yorik-cam01-JY9LkB"))
    if env.get(b"YORIK_MEDIA_ROOT") not in (None,b"",fixture):
        raise SystemExit("STOP: unexpected Media Root; resolve prior deployment first")
print(json.dumps({os.fsdecode(k):os.fsdecode(env[k]) if k in env else None for k in names},
                 sort_keys=True))
PY
}
export REPO GEN
BASE_ENV=$(service_config "$BASEPID" preflight)
ROOT=$(mktemp -d "$HOME/yorik-vision-hud-XXXXXX")
[[ "$ROOT" =~ ^/[a-zA-Z0-9_./-]+$ ]]
export ROOT PYTHONPATH="$REPO:$REPO/web/backend:$REPO/tests:$GEN"
PID=""
INSTALLED=0
CYCLE=0
stop_worker(){
    if [[ -n "$PID" ]]; then
        local worker_rc=0
        if jobs -pr | grep -Fxq "$PID"; then kill -TERM "$PID" || worker_rc=1; fi
        wait "$PID" || worker_rc=1
        PID=""
        grep -q '^VISION_WORKER_CLEAN_STOP$' "$ROOT.cycle$CYCLE.log" || worker_rc=1
        [[ ! -e "$ROOT/worker.sock" && ! -e "$ROOT/preview.sock" ]] || worker_rc=1
        return "$worker_rc"
    fi
}
cleanup(){
    local rc=$? bad=0
    trap - EXIT INT TERM
    set +e
    # Restore the exact previous service configuration even on interrupted tests.
    stop_worker || bad=1
    if (( INSTALLED )); then
        sudo rm -- "$DROP" && sudo systemctl daemon-reload && sudo systemctl restart "$SERVICE" || bad=1
    fi
    systemctl is-active "$SERVICE" || bad=1
    [[ "$(sudo sha256sum "$CONFIG")" == "$BEFORE" ]] || bad=1
    sudo test ! -e "$DROP" || bad=1
    if (( ! bad )); then
        [[ "$(service_config "$(systemctl show -p MainPID --value "$SERVICE")")" == "$BASE_ENV" ]] || bad=1
    fi
    if (( bad )); then echo "BENCH_HUD_CLEANUP_UNCONFIRMED; inspect service and logs: $ROOT"; exit 1; fi
    echo "BENCH_HUD_CONFIG_RESTORED"
    exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
start_worker(){
    CYCLE=$((CYCLE+1))
    /usr/bin/python3 -B -m vision.worker --root "$ROOT" --device-id "$DEVICE" --bench-preview >"$ROOT.cycle$CYCLE.log" 2>&1 &
    PID=$!
    for _ in $(seq 1 100); do
        if [[ -S "$ROOT/worker.sock" && -S "$ROOT/preview.sock" ]]; then return; fi
        kill -0 "$PID"
        sleep .1
    done
    echo "Worker endpoints not ready"; exit 1
}
start_worker
sudo install -d -m 0755 "$(dirname "$DROP")"
# No persistent changes. Mask historical media and power/network mutations only during this bench.
TEMP=$(mktemp)
printf '[Service]\nEnvironment="PYTHONPATH=%s" "YORIK_PREVIEW_SOCKET=%s/preview.sock"\nUnsetEnvironment=YORIK_MEDIA_ROOT YORIK_PREVIEW_ISOLATED_POWER YORIK_PREVIEW_NETWORK_MANAGEMENT\n' "$PYTHONPATH" "$ROOT" > "$TEMP"
# Refuse an existing file rather than replacing another test's configuration.
sudo test ! -e "$DROP"
sudo install -m 0644 "$TEMP" "$DROP"
INSTALLED=1
rm "$TEMP"
sudo systemctl daemon-reload
sudo systemctl restart "$SERVICE"
systemctl is-active "$SERVICE"
/usr/bin/python3 - "$(systemctl show -p MainPID --value "$SERVICE")" <<'PY'
import os,sys
env=dict(x.split(b"=",1) for x in open(f"/proc/{int(sys.argv[1])}/environ","rb").read().split(b"\0") if b"=" in x)
assert env.get(b"YORIK_PREVIEW_SOCKET")==os.fsencode(os.environ["ROOT"]+"/preview.sock")
assert env.get(b"PYTHONPATH")==os.fsencode(os.environ["PYTHONPATH"])
assert not env.get(b"YORIK_VISION_SOCKET")
assert all(k not in env for k in (b"YORIK_MEDIA_ROOT",b"YORIK_PREVIEW_ISOLATED_POWER",b"YORIK_PREVIEW_NETWORK_MANAGEMENT"))
PY
echo "ROOT=$ROOT"
echo "Use the existing HTTPS HUD on Wi-Fi. Authenticate again after service restart."
echo "Check CAM01 live in Inspector/Developer/Observer; CAM02–05 unavailable; independent selection, no Observer control."
echo "Capture, power and network mutations are not part of this test."
read -r -p "Type OK after checking live video and camera selection: " answer
[[ "$answer" == OK ]]
stop_worker
echo "Worker stopped: verify CAM01 clears the last frame and reports loss."
read -r -p "Type OK after checking loss: " answer
[[ "$answer" == OK ]]
start_worker
echo "Worker restarted: verify CAM01 reconnects with fresh video, control and other viewers unaffected."
read -r -p "Type OK after checking recovery: " answer
[[ "$answer" == OK ]]
echo "BENCH_MAIN_HUD_OWNER_CONFIRMED"
