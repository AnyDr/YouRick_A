#!/usr/bin/env bash
# Explicit target-only installation. No repository code is imported by a
# privileged runtime service; the installed tree is root-owned.
set -euo pipefail
[[ $(id -u) == 0 ]] || { echo "Run locally with sudo"; exit 1; }
here="$(cd "$(dirname "$0")" && pwd -P)"
repo="$(cd "$here/../.." && pwd -P)"
runtime=/usr/local/libexec/yorik-core
unit_dir=/etc/systemd/system
sysusers=/etc/sysusers.d/yorik-core.conf
tmpfiles=/etc/tmpfiles.d/yorik-core.conf
dropin="$unit_dir/yorik-web.service.d"
web_env=/etc/yorik-web/sdh.env
hook=(/usr/bin/python3 -I -B "$runtime/core_runtime.py")
fail() { echo "STOP: $*" >&2; exit 1; }

# Do not follow symlinks or silently accept non-root writable ancestors.
trusted_chain() {
    local path="$1" bits
    while [[ "$path" != / ]]; do
        [[ ! -L "$path" && -d "$path" ]] || fail "unexpected directory $path"
        [[ $(stat -c %u "$path") == 0 ]] || fail "untrusted owner $path"
        bits=$(stat -c %a "$path")
        (( (8#$bits & 022) == 0 )) || fail "writable ancestor $path"
        path=$(dirname "$path")
    done
}
root_dir() {
    local dst="$1"
    if [[ -e "$dst" || -L "$dst" ]]; then
        [[ ! -L "$dst" && -d "$dst" && $(stat -c '%u:%g:%a' "$dst") == 0:0:755 ]] ||
            fail "unexpected installed directory $dst"
    else
        trusted_chain "$(dirname "$dst")"
        install -d -o root -g root -m 0755 "$dst"
    fi
}
ensure_dir() {
    if [[ -e "$1" || -L "$1" ]]; then
        trusted_chain "$1"
    else
        root_dir "$1"
    fi
}
install_once() {
    local src="$1" dst="$2" mode="$3"
    [[ -f "$src" ]] || fail "missing source $src"
    trusted_chain "$(dirname "$dst")"
    if [[ -e "$dst" || -L "$dst" ]]; then
        [[ ! -L "$dst" && -f "$dst" && $(stat -c '%u:%g:%a' "$dst") == "0:0:$mode" ]] &&
            cmp -s "$src" "$dst" || fail "different existing file $dst"
    else
        install -o root -g root -m "$mode" "$src" "$dst"
    fi
}

install_core() {
    [[ $# == 2 ]] || fail "core requires BUILD_DIR GENERATED_DIR"
    local build gen file
    build=$(realpath -e "$1")
    gen=$(realpath -e "$2")
    systemctl is-active --quiet yorik-web.service || fail "Web not active"
    for file in yorik-sdh.service yorik-system-monitor.service; do
        if systemctl is-active --quiet "$file"; then
            fail "running $file; explicit maintenance required for reinstall"
        fi
    done
    [[ -x "$build/sdh/yorik_sdh" && -x "$build/yorik_system_monitor" ]] ||
        fail "missing accepted native binaries"
    for file in sdh_state_v1_pb2.py ycl_transport_v1_pb2.py vision_worker_v1_pb2.py; do
        [[ -f "$gen/$file" ]] || fail "missing generated contract $file"
    done
    if [[ ! -e "$sysusers" ]]; then
        [[ ! -e /run/yorik-core && ! -L /run/yorik-core ]] || fail "existing runtime path"
        for file in yorik-sdh yorik-sdh-read yorik-sdh-admin yorik-sdh-system; do
            if getent group "$file" >/dev/null; then fail "existing unrelated group $file"; fi
        done
        for file in yorik-sdh yorik-monitor; do
            if getent passwd "$file" >/dev/null; then fail "existing unrelated user $file"; fi
        done
    fi
    ensure_dir /usr/local/libexec
    ensure_dir /etc/sysusers.d
    ensure_dir /etc/tmpfiles.d
    root_dir "$runtime"
    root_dir "$runtime/bin"
    root_dir "$runtime/generated"
    root_dir "$runtime/libraries"
    root_dir "$runtime/libraries/ycl"
    root_dir "$runtime/libraries/sdh"
    install_once "$here/core_runtime.py" "$runtime/core_runtime.py" 644
    install_once "$repo/contracts/data_registry.json" "$runtime/data_registry.json" 644
    install_once "$build/sdh/yorik_sdh" "$runtime/bin/yorik_sdh" 755
    install_once "$build/yorik_system_monitor" "$runtime/bin/yorik_system_monitor" 755
    for file in sdh_state_v1_pb2.py ycl_transport_v1_pb2.py vision_worker_v1_pb2.py; do
        install_once "$gen/$file" "$runtime/generated/$file" 644
    done
    for file in ycl/__init__.py ycl/protocol.py ycl/transport.py sdh/client.py sdh/lifecycle.py; do
        install_once "$repo/libraries/$file" "$runtime/libraries/$file" 644
    done
    install_once "$here/yorik-core.sysusers" "$sysusers" 644
    install_once "$here/yorik-core.tmpfiles" "$tmpfiles" 644
    for file in yorik-sdh.service yorik-system-monitor.service; do
        install_once "$repo/deployment/systemd/$file" "$unit_dir/$file" 644
    done
    systemd-sysusers "$sysusers"
    if [[ -e /run/yorik-core || -L /run/yorik-core ]]; then
        "${hook[@]}" check-layout
    else
        systemd-tmpfiles --create "$tmpfiles"
        "${hook[@]}" check-layout
    fi
    systemd-analyze verify "$unit_dir/yorik-sdh.service" "$unit_dir/yorik-system-monitor.service"
    systemctl daemon-reload
    systemctl enable --now yorik-sdh.service
    systemctl start yorik-system-monitor.service
    for file in yorik-sdh.service yorik-system-monitor.service yorik-web.service; do
        systemctl is-active --quiet "$file"
    done
    "${hook[@]}" monitor-ready
    echo "CORE_INSTALLED_WEB_UNCHANGED"
}

connect_web() {
    [[ $# == 0 ]] || fail "web takes no arguments"
    local pid group uid unit
    for unit in yorik-sdh.service yorik-system-monitor.service yorik-web.service; do
        systemctl is-active --quiet "$unit" || fail "$unit not active"
    done
    "${hook[@]}" monitor-ready
    [[ $(systemctl show -p User --value yorik-web.service) == yorick &&
       $(systemctl show -p WorkingDirectory --value yorik-web.service) == "$repo" ]] ||
        fail "unexpected Web service identity or checkout"
    pid=$(systemctl show -p MainPID --value yorik-web.service)
    [[ "$pid" =~ ^[1-9][0-9]*$ ]] || fail "Web PID unavailable"
    uid=$(id -u yorik-sdh)
    group=$(getent group yorik-sdh-read | cut -d: -f3)
    ensure_dir /etc/yorik-web
    ensure_dir "$dropin"
    local temp
    temp=$(mktemp)
    trap 'rm -f -- "$temp"' EXIT
    # Inspect only relevant values; never print credentials or other environment.
    /usr/bin/python3 -I -B - "$pid" "$repo" "$runtime" "$uid" "$group" "$temp" <<'PY'
import json
from pathlib import Path
import re
import sys
pid, repo, runtime, uid, group, output = sys.argv[1:]
env = dict(entry.split(b"=", 1) for entry in Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
           if b"=" in entry)
def value(key):
    return env.get(key.encode(), b"").decode()
if value("YORIK_DATA_SOURCE") not in ("", "LEGACY"):
    raise SystemExit("STOP: existing non-legacy data source; inspect current deployment")
if any(value(key) for key in ("YORIK_SDH_ROOT", "YORIK_SDH_UID", "YORIK_SDH_READ_GID",
                             "YORIK_VISION_SOCKET", "YORIK_PREVIEW_SOCKET")):
    raise SystemExit("STOP: existing SDH or active Vision endpoint; resolve first")
state = Path("/var/lib/yorik-network/state.json")
if state.exists():
    if json.loads(state.read_text())["pending"] is not None:
        raise SystemExit("STOP: pending network transaction")
elif value("YORIK_PREVIEW_NETWORK_MANAGEMENT") == "1":
    raise SystemExit("STOP: Network Management state unavailable")
original = value("PYTHONPATH")
path = ":".join(dict.fromkeys([runtime+"/generated", repo+"/web/backend", repo]
                             + [p for p in original.split(":") if p]))
if not re.fullmatch(r"[a-zA-Z0-9._:/-]+", path):
    raise SystemExit("STOP: unexpected PYTHONPATH")
Path(output).write_text(f"YORIK_DATA_SOURCE=SDH\nYORIK_SDH_ROOT=/run/yorik-core/ipc\n"
                        f"YORIK_SDH_UID={uid}\nYORIK_SDH_READ_GID={group}\nPYTHONPATH={path}\n")
PY
    install_once "$temp" "$web_env" 644
    install_once "$repo/deployment/systemd/60-yorik-sdh.conf" "$dropin/60-yorik-sdh.conf" 644
    rm -f -- "$temp"
    trap - EXIT
    systemctl daemon-reload
    # Operator invokes this only while idle; Web restart replaces sessions.
    systemctl restart yorik-web.service
    systemctl is-active --quiet yorik-web.service
    local next
    next=$(systemctl show -p MainPID --value yorik-web.service)
    [[ "$next" =~ ^[1-9][0-9]*$ && "$next" != "$pid" ]] || fail "Web process not replaced"
    /usr/bin/python3 -I -B - "$next" "$uid" "$group" "$runtime" <<'PY'
import grp
from pathlib import Path
import sys
pid, uid, gid, runtime = sys.argv[1:]
env = dict(entry.split(b"=", 1) for entry in Path(f"/proc/{pid}/environ").read_bytes().split(b"\0") if b"=" in entry)
expected = {b"YORIK_DATA_SOURCE": b"SDH", b"YORIK_SDH_ROOT": b"/run/yorik-core/ipc",
            b"YORIK_SDH_UID": uid.encode(), b"YORIK_SDH_READ_GID": gid.encode()}
if any(env.get(k) != v for k,v in expected.items()) or not env.get(b"PYTHONPATH", b"").startswith((runtime+"/generated:").encode()):
    raise SystemExit("STOP: Web source configuration not applied")
status = dict(line.split(":",1) for line in Path(f"/proc/{pid}/status").read_text().splitlines() if ":" in line)
groups = {int(x) for x in (status["Groups"]+" "+status["Gid"]).split()}
forbidden = {grp.getgrnam(name).gr_gid for name in ("yorik-sdh-admin","yorik-sdh-system","yorik-sdh")}
if int(gid) not in groups or groups & forbidden or 0 in map(int,status["Uid"].split()):
    raise SystemExit("STOP: invalid Web IPC group permissions")
PY
    echo "WEB_SDH_CONFIG_APPLIED — verify HUD and authenticated State/Control"
}

case "${1:-}" in
    core) shift; install_core "$@" ;;
    web) shift; connect_web "$@" ;;
    *) fail "usage: $0 core BUILD_DIR GENERATED_DIR | web" ;;
esac
