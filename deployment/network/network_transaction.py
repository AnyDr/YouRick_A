"""N05.B/C: root-owned profile transaction, rollback and boot recovery."""
import argparse
import contextlib
import fcntl
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import ssl
import subprocess
import sys
import tempfile
import time
import uuid

from prepare_profiles import AP_ADDRESS, DEVICE, MANIFEST, active_uuid, nmcli, property_value
from resolve_endpoint import profile_name, resolve, verify_certificate
from verify_isolation import verify_live

PROFILES = ("development", "standalone", "office")
ENV_KEYS = ("YORIK_PREVIEW_HOST", "YORIK_PREVIEW_ORIGIN", "YORIK_PREVIEW_NETWORK")
ENV_FILE = Path("/etc/yorik-web/preview.env")
PKI = Path("/home/yorick/.local/share/yorik-pki")
STATE_DIR = Path("/var/lib/yorik-network")
TIMER = "yorik-network-rollback.timer"
ROLLBACK = "yorik-network-rollback.service"
HUD = "yorik-web.service"
ISOLATION = "yorik-operator-isolation.service"
BOOT = "yorik-network-boot.service"
WINDOW = 120


def command(*args, timeout=10):
    return subprocess.run(list(args), capture_output=True, text=True, check=True,
                          timeout=timeout, env={**os.environ, "LC_ALL": "C"}).stdout


def systemctl(*args, timeout=10):
    return command("/usr/bin/systemctl", *args, timeout=timeout)


def boot_id():
    return str(uuid.UUID(Path("/proc/sys/kernel/random/boot_id").read_text().strip()))


def target_uuid(manifest, name):
    if name not in PROFILES or not manifest.get(name):
        raise ValueError("Requested profile is not provisioned")
    target = str(uuid.UUID(manifest[name]))
    if profile_name(manifest, target) != name:
        raise ValueError("Invalid profile mapping")
    return target


def check_subnet(network, links, addresses, routes):
    """No bridged operator interface or conflicting IPv4 networks on other links."""
    if len(links) != 1 or links[0].get("ifname") != DEVICE or links[0].get("master"):
        raise ValueError("Operator interface must not be a bridge port")
    for item in addresses:
        if item.get("ifname") == DEVICE:
            continue
        for address in item.get("addr_info", []):
            if address.get("family") == "inet":
                other = ipaddress.IPv4Interface(f'{address["local"]}/{address["prefixlen"]}').network
                if network.overlaps(other):
                    raise ValueError("Operator subnet overlaps another interface")
    for route in routes:
        destination = route.get("dst", "default")
        if destination in ("default", "0.0.0.0/0") or route.get("dev") == DEVICE:
            continue
        # Reject explicit competing routes, including multipath routes, not default routes.
        if network.overlaps(ipaddress.IPv4Network(destination, strict=False)):
            raise ValueError("Operator subnet overlaps another route")


def env_update(text, endpoint, *, require_match=False):
    """Only replace three plain EnvironmentFile keys; preserve every other byte.

    The deployed env uses simple one-line KEY=value settings. Refuse ambiguous
    quoting, backslash continuations, duplicates or multiline values rather
    than interpreting systemd's more general EnvironmentFile grammar.
    """
    lines = text.splitlines(keepends=True)
    found = set()
    for i, line in enumerate(lines):
        body = line.rstrip("\r\n")
        ending = line[len(body):]
        if not body.strip() or body.lstrip().startswith(("#", ";")):
            continue
        match = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_]*)=([^\\\"'\r\n]*)", body)
        if not match:
            raise ValueError("Unsupported Preview EnvironmentFile syntax; no change")
        key, value = match.groups()
        if key in found:
            raise ValueError("Duplicate Preview EnvironmentFile key")
        found.add(key)
        if key in ENV_KEYS:
            if require_match and value != endpoint[key]:
                raise ValueError("Preview environment differs from active verified endpoint")
            lines[i] = key + "=" + endpoint[key] + ending
    if not set(ENV_KEYS).issubset(found):
        raise ValueError("Incomplete Preview environment")
    return "".join(lines)


def atomic_replace(path, text):
    # Journal and EnvironmentFile are private, root-owned, and atomically replaced.
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="",
                                     dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
            os.replace(temporary, path)
            descriptor = os.open(path.parent, os.O_DIRECTORY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
        finally:
            temporary.unlink(missing_ok=True)


class Store:
    def __init__(self, directory=STATE_DIR):
        self.directory = directory

    @contextlib.contextmanager
    def lock(self, *, blocking=False):
        # Only the root-installed systemd units create the private StateDirectory.
        with (self.directory / "lock").open("a") as file:
            fcntl.flock(file, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
            yield

    def read(self):
        path = self.directory / "state.json"
        if not path.exists():
            return {"confirmed": None, "pending": None}
        state = json.loads(path.read_text(encoding="utf-8"))
        if set(state) not in ({"confirmed", "pending"}, {"confirmed", "pending", "recovery"}):
            raise ValueError("Invalid transaction journal")
        return state

    def write(self, state):
        atomic_replace(self.directory / "state.json", json.dumps(state, indent=2) + "\n")


class System:
    def __init__(self):
        self.manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))

    def configured(self, name):
        return target_uuid(self.manifest, name)

    def verify_profile(self, name):
        uid = self.configured(name)
        kind = property_value(uid, "connection.type")
        mode = property_value(uid, "802-11-wireless.mode")
        interface = property_value(uid, "connection.interface-name")
        if kind not in ("wifi", "802-11-wireless") or interface not in ("", "--", DEVICE):
            raise ValueError("Unexpected operator profile type/interface")
        if name == "standalone":
            expected = {
                "802-11-wireless.mode": "ap",
                "802-11-wireless.ssid": "YORIK-A",
                "802-11-wireless-security.key-mgmt": "wpa-psk",
                "802-11-wireless-security.proto": "rsn",
                "802-11-wireless-security.pairwise": "ccmp",
                "802-11-wireless-security.group": "ccmp",
                "ipv4.method": "shared", "ipv4.addresses": AP_ADDRESS,
                "ipv4.never-default": "yes",
                "connection.autoconnect": "no", "ipv6.method": "disabled",
            }
            if any(property_value(uid, key) != value for key, value in expected.items()):
                raise ValueError("Standalone profile differs from provisioned configuration")
            self.separation(ipaddress.IPv4Interface(AP_ADDRESS).network)
            verify_certificate(PKI / "server.pem", PKI / "ca.pem",
                               ipaddress.IPv4Interface(AP_ADDRESS).ip)
        elif mode not in ("", "--", "infrastructure"):
            raise ValueError("Expected a Wi-Fi station profile")
        elif name == "office":
            expected = {"connection.autoconnect": "no", "ipv4.method": "auto",
                        "ipv6.method": "disabled", "802-11-wireless-security.key-mgmt": "wpa-psk",
                        "802-11-wireless-security.proto": "rsn",
                        "802-11-wireless-security.pairwise": "ccmp",
                        "802-11-wireless-security.group": "ccmp"}
            if any(property_value(uid, key) != value for key, value in expected.items()):
                raise ValueError("Office profile differs from provisioned configuration")

    def separation(self, network):
        def ip(*args):
            return json.loads(command("/usr/sbin/ip", "-j", *args, timeout=5))
        check_subnet(network, ip("link", "show", "dev", DEVICE),
                     ip("-4", "address", "show"), ip("-4", "route", "show", "table", "all"))
        rules = json.loads(command("/usr/sbin/nft", "--json", "list", "ruleset", timeout=5))
        if any("flowtable" in item for item in rules["nftables"]):
            raise ValueError("Flow offload not qualified for operator isolation")

    def endpoint(self):
        verify_live()
        result = resolve(self.manifest, PKI / "server.pem", PKI / "ca.pem")
        self.separation(ipaddress.IPv4Network(result["YORIK_PREVIEW_NETWORK"]))
        return result

    def read_env(self):
        return ENV_FILE.read_bytes().decode("utf-8")

    def write_env(self, text):
        atomic_replace(ENV_FILE, text)

    def arm(self):
        systemctl("stop", TIMER)
        systemctl("start", TIMER)
        systemctl("is-active", "--quiet", TIMER)

    def disarm(self):
        systemctl("stop", TIMER)

    def request_rollback(self):
        systemctl("start", "--no-block", ROLLBACK)

    def hud_active(self):
        return systemctl("show", "-p", "ActiveState", "--value", HUD).strip() in ("active", "reloading")

    def stop_hud(self):
        systemctl("stop", HUD, timeout=35)
        # Do not switch a running Backend; failed/inactive status returns nonzero.
        state = systemctl("show", "-p", "ActiveState", "--value", HUD).strip()
        if state not in ("inactive", "failed"):
            raise ValueError("HUD did not stop")

    def restore_guard(self):
        # If the guard vanished during a switch, reload its root-owned unit before
        # trying to restore a profile. Failed guard restoration must not leave the
        # known Standalone AP forwarding traffic.
        try:
            verify_live()
        except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError):
            try:
                systemctl("restart", ISOLATION)
                verify_live()
            except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError):
                if active_uuid() == self.configured("standalone"):
                    nmcli("--wait", "10", "connection", "down", "uuid", self.configured("standalone"))
                raise

    def activate(self, name):
        self.verify_profile(name)
        verify_live()
        nmcli("--wait", "25", "connection", "up", "uuid", self.configured(name), "ifname", DEVICE)

    def start_hud(self):
        systemctl("start", HUD, timeout=15)

    def health(self, endpoint):
        """Local verified TLS + public Preview info only, not terminal authority."""
        context = ssl.create_default_context(cafile=str(PKI / "ca.pem"))
        context.verify_flags |= ssl.VERIFY_X509_STRICT
        limit = time.monotonic() + 10
        while time.monotonic() < limit:
            conn = http.client.HTTPSConnection(endpoint["YORIK_PREVIEW_HOST"], 8000,
                                               timeout=2, context=context)
            try:
                conn.request("GET", "/api/v1/info")
                response = conn.getresponse()
                if response.status == 200:
                    raw = response.read(8193)
                    if len(raw) > 8192:
                        raise ValueError("Oversized health response")
                    data = json.loads(raw)
                    payload = data.get("payload", {})
                    if (data.get("type") == "rest.info" and payload.get("mode") == "DEVELOPMENT"
                            and payload.get("hardware_dispatch") is False
                            and payload.get("boot_id") == boot_id()):
                        return
                    raise ValueError("Unexpected Preview health response")
            except ssl.SSLCertVerificationError as exc:
                raise ValueError(f"Strict TLS verification failed: {exc.verify_message}") from exc
            except (OSError, http.client.HTTPException):
                pass
            finally:
                conn.close()
            time.sleep(0.25)
        raise ValueError("Verified Preview HTTPS health check failed")


def identity(endpoint):
    return {"profile": endpoint["profile"], "uuid": endpoint["uuid"]}


def stable_state(confirmed, recovery=None, pending=None):
    state = {"confirmed": confirmed, "pending": pending}
    if recovery is not None:
        state["recovery"] = recovery
    return state


class Transaction:
    def __init__(self, ops, store, clock=time.monotonic, boot=boot_id):
        self.ops, self.store, self.clock, self.boot = ops, store, clock, boot

    def check(self):
        endpoint = self.ops.endpoint()
        env_update(self.ops.read_env(), endpoint, require_match=True)
        self.ops.verify_profile("standalone")
        self.ops.health(endpoint)
        return endpoint

    def _deadline(self, pending):
        if pending["boot"] != self.boot() or self.clock() >= pending["deadline"]:
            raise ValueError("Confirmation window expired")

    def _target(self, name):
        result = self.ops.endpoint()
        if identity(result) != {"profile": name, "uuid": self.ops.configured(name)}:
            raise ValueError("Active profile is not the requested target")
        return result

    def switch(self, target):
        with self.store.lock():
            state = self.store.read()
            if state["pending"] is not None:
                raise ValueError("Another network transaction is pending")
            source = self.check()
            current = identity(source)
            recovery = state.get("recovery")
            if state["confirmed"] not in (None, current) and recovery != current:
                raise ValueError("Active profile differs from last confirmed or Recovery AP")
            if recovery is not None and recovery != current:
                raise ValueError("Active profile differs from recorded Recovery AP")
            promote_recovery = target == current["profile"] and recovery == current
            if target == current["profile"] and not promote_recovery:
                raise ValueError("Requested profile is already active")
            self.ops.verify_profile(target)
            destination = {"profile": target, "uuid": self.ops.configured(target)}
            old_env = self.ops.read_env()
            env_update(old_env, source, require_match=True)
            pending = {"id": str(uuid.uuid4()), "boot": self.boot(), "deadline": self.clock() + WINDOW,
                       "source": current, "target": destination, "previous_env": old_env,
                       "phase": "switching"}
            confirmed = state["confirmed"] if recovery is not None else (state["confirmed"] or current)
            state = stable_state(confirmed, recovery, pending)
            self.store.write(state)
            # No link or HUD mutation unless the independent timer is armed.
            try:
                self.ops.arm()
            except Exception:
                self.store.write(stable_state(confirmed, recovery))
                raise
            try:
                self._deadline(pending)
                if promote_recovery:
                    # Explicitly confirm an already-running temporary AP without
                    # interrupting the terminal or silently persisting the mode.
                    result = self._target(target)
                else:
                    self.ops.stop_hud()
                    self._deadline(pending)
                    self.ops.activate(target)
                    result = self._target(target)
                    self._deadline(pending)
                    if self.ops.read_env() != old_env:
                        raise ValueError("Preview environment changed during switch")
                    self.ops.write_env(env_update(old_env, result))
                    self.ops.start_hud()
                self.ops.health(result)
                if self._target(target) != result:
                    raise ValueError("Endpoint changed during health check")
                env_update(self.ops.read_env(), result, require_match=True)
                self._deadline(pending)
                pending["phase"] = "awaiting_confirmation"
                self.store.write(state)
                return {"id": pending["id"], "target": result, "phase": pending["phase"]}
            except Exception:
                # The timer remains armed even if immediate rollback scheduling fails.
                pending["phase"] = "rollback_requested"
                self.store.write(state)
                self.ops.request_rollback()
                raise

    def confirm(self, transaction_id):
        with self.store.lock():
            state = self.store.read()
            pending = state["pending"]
            if not pending or pending["id"] != transaction_id or pending["phase"] != "awaiting_confirmation":
                raise ValueError("No matching transaction awaiting confirmation")
            self._deadline(pending)
            result = self._target(pending["target"]["profile"])
            if identity(result) != pending["target"]:
                raise ValueError("Target UUID changed")
            env_update(self.ops.read_env(), result, require_match=True)
            self.ops.health(result)
            if self._target(pending["target"]["profile"]) != result:
                raise ValueError("Endpoint changed during confirmation")
            env_update(self.ops.read_env(), result, require_match=True)
            self._deadline(pending)
            # One durable commit point; a delayed timer sees no pending change.
            self.store.write({"confirmed": pending["target"], "pending": None})
            self._cleanup_timer()

    def status(self):
        # A redacted atomic snapshot; never expose the previous EnvironmentFile.
        state = self.store.read()
        pending = state["pending"]
        visible = {"confirmed": state["confirmed"], "recovery": state.get("recovery"), "pending": None}
        if pending:
            visible["pending"] = {key: pending[key] for key in ("id", "source", "target", "phase")}
            visible["pending"]["remaining_seconds"] = max(0, int(pending["deadline"] - self.clock())) if pending["boot"] == self.boot() else 0
        return visible

    def _boot_candidate(self, name, expected):
        if self.ops.configured(name) != expected:
            raise ValueError("Boot profile mapping changed")
        self.ops.verify_profile(name)
        try:
            return self._target(name)
        except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError):
            self.ops.activate(name)
            return self._target(name)

    def recover_boot(self):
        """Before HUD startup: choose confirmed profile, or temporary Recovery AP.

        An initial installation with HUD already running may only seed/verify the
        existing connection. Never stop/start HUD from a boot dependency unit.
        """
        with self.store.lock():
            state = self.store.read()
            confirmed = state["confirmed"]
            pending = state["pending"]
            recovery = state.get("recovery")
            if self.ops.hud_active():
                if pending:
                    raise ValueError("Cannot initialize boot owner during a pending switch")
                result = self.check()
                current = identity(result)
                if confirmed is None and recovery is None:
                    if current["profile"] != "development":
                        raise ValueError("Initial installation requires verified Development")
                    self.store.write(stable_state(current))
                elif current != (recovery or confirmed):
                    raise ValueError("Running HUD profile differs from saved state")
                return {"endpoint": result, "recovery": recovery is not None}
            # HUD is not running. Preserve unrelated settings even across power loss.
            base_env = pending["previous_env"] if pending else self.ops.read_env()
            env_update(base_env, {key: "" for key in ENV_KEYS})
            desired = confirmed or {"profile": "development", "uuid": self.ops.configured("development")}
            self.ops.restore_guard()
            candidates = [desired]
            if desired["profile"] != "standalone":
                candidates.append({"profile": "standalone", "uuid": self.ops.configured("standalone")})
            for index, candidate in enumerate(candidates):
                try:
                    result = self._boot_candidate(candidate["profile"], candidate["uuid"])
                    self.ops.write_env(env_update(base_env, result))
                    if self._target(candidate["profile"]) != result:
                        raise ValueError("Boot endpoint changed")
                    env_update(self.ops.read_env(), result, require_match=True)
                    # Only the previous confirmed/default choice may be retained.
                    if index == 0:
                        self.store.write(stable_state(confirmed or desired))
                    else:
                        self.store.write(stable_state(confirmed, identity(result)))
                    self._cleanup_timer()
                    return {"endpoint": result, "recovery": index != 0}
                except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError):
                    continue
            # Failed boot remains visible and blocks HUD startup. Preserve journal.
            self.ops.write_env(base_env)
            # If a concurrent guard failure occurred after AP activation, reapply
            # or disconnect the known AP before leaving recovery blocked.
            self.ops.restore_guard()
            raise ValueError("Neither confirmed profile nor guarded Recovery AP is ready")

    def _restore_runtime(self, profile, expected_uuid, base_env):
        if self.ops.configured(profile) != expected_uuid:
            raise ValueError("Previous profile mapping changed")
        self.ops.restore_guard()
        self.ops.stop_hud()
        self.ops.activate(profile)
        result = self._target(profile)
        self.ops.write_env(env_update(base_env, result))
        self.ops.start_hud()
        self.ops.health(result)
        if self._target(profile) != result:
            raise ValueError("Endpoint changed during rollback")
        env_update(self.ops.read_env(), result, require_match=True)
        return result

    def _cleanup_timer(self):
        try:
            self.ops.disarm()
        except (OSError, ValueError, subprocess.SubprocessError):
            # Durable commit already removed pending; a delayed timer is a no-op.
            print("Network transaction committed; timer cleanup unconfirmed", file=sys.stderr)

    def rollback(self):
        # Watchdog must not lose the rollback to a racing confirmation/worker.
        with self.store.lock(blocking=True):
            state = self.store.read()
            pending = state["pending"]
            if not pending:
                return False
            if (pending["boot"] == self.boot() and self.clock() < pending["deadline"]
                    and pending["phase"] != "rollback_requested"):
                return False  # stale/early timer delivery
            pending["phase"] = "rolling_back"
            self.store.write(state)
            source = pending["source"]
            confirmed = state["confirmed"]
            try:
                if source == pending["target"]:
                    try:
                        result = self._target(source["profile"])
                        env_update(self.ops.read_env(), result, require_match=True)
                        self.ops.health(result)
                    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError):
                        result = self._restore_runtime(source["profile"], source["uuid"], pending["previous_env"])
                else:
                    result = self._restore_runtime(source["profile"], source["uuid"], pending["previous_env"])
                recovery = identity(result) if identity(result) != confirmed else None
                self.store.write(stable_state(confirmed, recovery))
            except Exception:
                # A failed source recovery may still leave a guarded AP reachable.
                # Never turn that temporary recovery into a confirmed selection.
                if source["profile"] != "standalone":
                    try:
                        ap = self._restore_runtime("standalone", self.ops.configured("standalone"),
                                                   pending["previous_env"])
                        self.store.write(stable_state(confirmed, identity(ap) if identity(ap) != confirmed else None))
                        self._cleanup_timer()
                        return True
                    except Exception:
                        pass
                pending["phase"] = "rollback_failed"
                self.store.write(state)
                try:
                    self.ops.restore_guard()
                finally:
                    self.ops.stop_hud()
                raise
            self._cleanup_timer()
            return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("check", help="read-only active endpoint, AP configuration and local TLS health")
    sub.add_parser("status", help="redacted transaction state")
    sub.add_parser("boot", help="systemd boot recovery owner")
    switch = sub.add_parser("switch")
    switch.add_argument("profile", choices=PROFILES)
    confirm = sub.add_parser("confirm")
    confirm.add_argument("transaction_id")
    sub.add_parser("rollback")
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise ValueError("Root-local operation only")
    if args.action not in ("check", "status"):
        if not os.environ.get("INVOCATION_ID"):
            raise ValueError("Mutating operations require the bounded systemd worker")
        if args.action in ("switch", "confirm"):
            systemctl("is-active", "--quiet", BOOT)
            systemctl("is-enabled", "--quiet", BOOT)
    transaction = Transaction(System(), Store())
    if args.action == "check":
        print(json.dumps(transaction.check(), indent=2))
    elif args.action == "status":
        print(json.dumps(transaction.status(), indent=2))
    elif args.action == "boot":
        print(json.dumps(transaction.recover_boot(), indent=2))
    elif args.action == "switch":
        print(json.dumps(transaction.switch(args.profile), indent=2))
    elif args.action == "confirm":
        transaction.confirm(args.transaction_id)
    elif args.action == "rollback":
        transaction.rollback()


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as exc:
        # Never log EnvironmentFile content, credentials, subprocess output or raw state.
        print(f"Network transaction stopped: {exc if type(exc) is ValueError else type(exc).__name__}",
              file=sys.stderr)
        sys.exit(1)
