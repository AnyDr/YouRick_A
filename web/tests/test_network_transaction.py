"""N05.B: deterministic transaction, deadline and failure/rollback tests."""
from copy import deepcopy
from contextlib import contextmanager, redirect_stderr
from io import StringIO
import ipaddress
import json
import subprocess
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "deployment/network"))
import network_transaction as net

HOME = "f1a8da74-1dbe-4b89-a384-bd720da3bcf6"
AP = "e8c75403-3f53-42e5-8308-e76e7e18c9fe"
ENDPOINTS = {
    "development": {"profile": "development", "uuid": HOME,
                    "YORIK_PREVIEW_HOST": "192.168.178.88",
                    "YORIK_PREVIEW_ORIGIN": "https://192.168.178.88:8000",
                    "YORIK_PREVIEW_NETWORK": "192.168.178.0/24"},
    "standalone": {"profile": "standalone", "uuid": AP,
                   "YORIK_PREVIEW_HOST": "192.168.10.1",
                   "YORIK_PREVIEW_ORIGIN": "https://192.168.10.1:8000",
                   "YORIK_PREVIEW_NETWORK": "192.168.10.0/24"},
}
ENV = ("# keep this comment\nYORIK_PREVIEW_HOST=192.168.178.88\n"
       "YORIK_PREVIEW_ORIGIN=https://192.168.178.88:8000\n"
       "YORIK_PREVIEW_NETWORK=192.168.178.0/24\nYORIK_PREVIEW_ISOLATED_POWER=1\n")


class FakeStore:
    def __init__(self):
        self.state = {"confirmed": None, "pending": None}
        self.events = []
        self.blocking = []
        self.held = False

    @contextmanager
    def lock(self, *, blocking=False):
        self.blocking.append(blocking)
        if self.held:
            raise BlockingIOError()
        self.held = True
        try:
            yield
        finally:
            self.held = False

    def read(self):
        return deepcopy(self.state)

    def write(self, state):
        self.state = deepcopy(state)
        self.events.append(deepcopy(state))


class FakeSystem:
    def __init__(self, store):
        self.store = store
        self.current = "development"
        self.env = ENV
        self.actions = []
        self.fail = None
        self.running = True
        self.armed = False
        self.hook = None

    def event(self, name):
        self.actions.append(name)
        if self.hook:
            self.hook(name)
        if self.fail == name:
            raise ValueError(f"simulated {name}")

    def configured(self, name):
        if name not in ENDPOINTS:
            raise ValueError("unconfigured")
        return ENDPOINTS[name]["uuid"]

    def verify_profile(self, name):
        self.configured(name)
        self.event("verify_" + name)

    def endpoint(self):
        self.event("resolve_" + self.current)
        return deepcopy(ENDPOINTS[self.current])

    def read_env(self):
        return self.env

    def write_env(self, text):
        self.event("write_env")
        self.env = text

    def arm(self):
        self.event("arm")
        assert self.store.state["pending"]
        self.armed = True

    def disarm(self):
        self.event("disarm")
        self.armed = False

    def request_rollback(self):
        self.event("request_rollback")

    def hud_active(self):
        return self.running

    def stop_hud(self):
        self.event("stop")
        self.running = False

    def restore_guard(self):
        self.event("restore_guard")

    def activate(self, name):
        self.event("activate_" + name)
        self.current = name

    def start_hud(self):
        self.event("start")
        self.running = True

    def health(self, endpoint):
        self.event("health_" + endpoint["profile"])
        assert self.running


class TransactionTests(unittest.TestCase):
    def setUp(self):
        self.store = FakeStore()
        self.ops = FakeSystem(self.store)
        self.now = 10
        self.boot = "test-boot"
        self.tx = net.Transaction(self.ops, self.store, lambda: self.now, lambda: self.boot)

    def switch(self):
        return self.tx.switch("standalone")

    def test_check_read_only(self):
        self.assertEqual(self.tx.check(), ENDPOINTS["development"])
        self.assertEqual(self.store.events, [])
        self.assertNotIn("arm", self.ops.actions)
        self.assertNotIn("stop", self.ops.actions)
        self.assertEqual(self.ops.env, ENV)

    def test_switch_persists_old_env_before_timer_and_link(self):
        change = self.switch()
        pending = self.store.state["pending"]
        self.assertEqual(change["id"], pending["id"])
        self.assertEqual(pending["previous_env"], ENV)
        self.assertEqual(pending["deadline"], 310)
        self.assertEqual(pending["phase"], "awaiting_confirmation")
        self.assertEqual(self.store.state["confirmed"]["profile"], "development")
        self.assertLess(self.ops.actions.index("arm"), self.ops.actions.index("stop"))
        self.assertLess(self.ops.actions.index("stop"), self.ops.actions.index("activate_standalone"))
        self.assertEqual(self.ops.env, net.env_update(ENV, ENDPOINTS["standalone"]))
        self.assertTrue(self.ops.armed)

    def test_confirm_new_profile_and_stale_timer_noop(self):
        change = self.switch()
        self.now = 309
        self.tx.confirm(change["id"])
        self.assertEqual(self.store.state, {"confirmed": net.identity(ENDPOINTS["standalone"]), "pending": None})
        self.assertFalse(self.ops.armed)
        self.now = 320
        self.assertFalse(self.tx.rollback())
        self.assertEqual(self.ops.current, "standalone")

    def test_timeout_and_early_timer_noop(self):
        self.switch()
        self.now = 130
        self.assertFalse(self.tx.rollback())  # old two-minute deadline no longer applies
        self.now = 309.999
        self.assertFalse(self.tx.rollback())
        self.now = 310
        self.assertTrue(self.tx.rollback())
        self.assertEqual(self.ops.current, "development")
        self.assertEqual(self.ops.env, ENV)
        self.assertTrue(self.ops.running)
        self.assertFalse(self.ops.armed)
        self.assertIsNone(self.store.state["pending"])
        self.assertTrue(self.store.blocking[-1])

    def test_exact_deadline_confirmation_denied(self):
        change = self.switch()
        self.now = 310
        with self.assertRaises(ValueError):
            self.tx.confirm(change["id"])
        self.assertIsNotNone(self.store.state["pending"])

    def test_deadline_rechecked_after_health(self):
        change = self.switch()
        self.now = 309
        self.ops.hook = lambda name: setattr(self, "now", 311) if name == "health_standalone" else None
        with self.assertRaises(ValueError):
            self.tx.confirm(change["id"])
        self.assertIsNotNone(self.store.state["pending"])

    def test_wrong_id_and_second_switch_denied(self):
        self.switch()
        with self.assertRaises(ValueError):
            self.tx.confirm("stale")
        with self.assertRaises(ValueError):
            self.switch()

    def test_unconfigured_office_never_arms(self):
        with self.assertRaises(ValueError):
            self.tx.switch("office")
        self.assertNotIn("arm", self.ops.actions)
        self.assertNotIn("stop", self.ops.actions)

    def test_guard_failure_prevents_any_mutation(self):
        self.ops.fail = "resolve_development"
        with self.assertRaises(ValueError):
            self.switch()
        self.assertEqual(self.store.events, [])
        self.assertNotIn("arm", self.ops.actions)

    def test_timer_failure_prevents_stop_or_switch(self):
        self.ops.fail = "arm"
        with self.assertRaises(ValueError):
            self.switch()
        self.assertNotIn("stop", self.ops.actions)
        self.assertIsNone(self.store.state["pending"])
        self.assertEqual(self.ops.env, ENV)

    def test_backend_or_tls_failure_requests_immediate_rollback(self):
        for failure in ("stop", "activate_standalone", "resolve_standalone", "write_env", "start", "health_standalone"):
            with self.subTest(failure=failure):
                self.setUp()
                self.ops.fail = failure
                with self.assertRaises(ValueError):
                    self.switch()
                self.assertEqual(self.store.state["pending"]["phase"], "rollback_requested")
                self.assertIn("request_rollback", self.ops.actions)
                self.assertTrue(self.ops.armed)
                self.ops.fail = None
                self.assertTrue(self.tx.rollback())
                self.assertEqual(self.ops.env, ENV)
                self.assertEqual(self.ops.current, "development")

    def test_rollback_request_failure_timer_still_armed(self):
        def fail_rollback(name):
            if name in ("activate_standalone", "request_rollback"):
                raise ValueError("simulated failure")
        self.ops.hook = fail_rollback
        with self.assertRaises(ValueError):
            self.switch()
        self.assertEqual(self.store.state["pending"]["phase"], "rollback_requested")
        self.assertTrue(self.ops.armed)
        self.ops.hook = None
        self.assertTrue(self.tx.rollback())

    def test_process_crash_leaves_journal_for_independent_watchdog(self):
        def crash(name):
            if name == "health_standalone":
                raise SystemExit(1)
        self.ops.hook = crash
        with self.assertRaises(SystemExit):
            self.switch()
        self.assertEqual(self.store.state["pending"]["phase"], "switching")
        self.assertTrue(self.ops.armed)
        self.ops.hook = None
        self.now = 310
        self.assertTrue(self.tx.rollback())
        self.assertEqual(self.ops.current, "development")

    def test_rollback_failed_journal_preserved(self):
        self.switch()
        self.now = 310
        def fail_both(name):
            if name in ("activate_development", "activate_standalone"):
                raise ValueError("unavailable")
        self.ops.hook = fail_both
        with self.assertRaises(ValueError):
            self.tx.rollback()
        self.assertEqual(self.store.state["pending"]["phase"], "rollback_failed")
        self.assertEqual(self.store.state["confirmed"]["profile"], "development")
        self.assertFalse(self.ops.running)

    def test_rollback_restores_guard_before_previous_profile(self):
        self.switch()
        self.now = 310
        self.assertTrue(self.tx.rollback())
        self.assertLess(self.ops.actions.index("restore_guard"), self.ops.actions.index("activate_development"))

    def test_failed_timer_cleanup_does_not_reverse_durable_confirmation(self):
        change = self.switch()
        self.ops.fail = "disarm"
        with redirect_stderr(StringIO()) as output:
            self.tx.confirm(change["id"])
        self.assertEqual(output.getvalue(), "Network transaction committed; timer cleanup unconfirmed\n")
        self.assertIsNone(self.store.state["pending"])
        self.assertEqual(self.store.state["confirmed"]["profile"], "standalone")
        self.assertFalse(self.tx.rollback())

    def test_changed_boot_rejects_confirmation(self):
        change = self.switch()
        self.boot = "other-boot"
        with self.assertRaises(ValueError):
            self.tx.confirm(change["id"])

    def test_confirm_rejects_changed_environment(self):
        change = self.switch()
        self.ops.env = ENV
        with self.assertRaises(ValueError):
            self.tx.confirm(change["id"])
        self.assertIsNotNone(self.store.state["pending"])

    def test_initial_boot_owner_only_seeds_live_development(self):
        result = self.tx.recover_boot()
        self.assertEqual(result["endpoint"], ENDPOINTS["development"])
        self.assertFalse(result["recovery"])
        self.assertEqual(self.store.state, {"confirmed": net.identity(ENDPOINTS["development"]), "pending": None})
        self.assertNotIn("stop", self.ops.actions)
        self.assertNotIn("start", self.ops.actions)
        self.assertNotIn("activate_standalone", self.ops.actions)
        self.assertNotIn("write_env", self.ops.actions)

    def test_cold_boot_confirmed_standalone(self):
        self.store.state["confirmed"] = net.identity(ENDPOINTS["standalone"])
        self.ops.running = False
        result = self.tx.recover_boot()
        self.assertEqual(result["endpoint"], ENDPOINTS["standalone"])
        self.assertFalse(result["recovery"])
        self.assertEqual(self.ops.env, net.env_update(ENV, ENDPOINTS["standalone"]))
        self.assertFalse(self.ops.running)
        self.assertNotIn("start", self.ops.actions)

    def test_boot_fallback_is_temporary_and_next_boot_retries_confirmed(self):
        self.store.state["confirmed"] = net.identity(ENDPOINTS["development"])
        self.ops.running = False
        self.ops.current = "standalone"
        self.ops.fail = "activate_development"
        result = self.tx.recover_boot()
        self.assertTrue(result["recovery"])
        self.assertEqual(self.store.state["confirmed"], net.identity(ENDPOINTS["development"]))
        self.assertEqual(self.store.state["recovery"], net.identity(ENDPOINTS["standalone"]))
        self.ops.fail = None
        result = self.tx.recover_boot()
        self.assertFalse(result["recovery"])
        self.assertEqual(self.ops.current, "development")
        self.assertNotIn("recovery", self.store.state)
        self.assertEqual(self.ops.env, ENV)

    def test_reboot_during_pending_restores_confirmed_not_target(self):
        self.switch()
        self.boot = "new-boot"
        self.ops.running = False
        result = self.tx.recover_boot()
        self.assertEqual(result["endpoint"], ENDPOINTS["development"])
        self.assertEqual(self.ops.env, ENV)
        self.assertIsNone(self.store.state["pending"])
        self.assertNotIn("recovery", self.store.state)

    def test_boot_both_profiles_unavailable_preserves_state_and_blocks_hud(self):
        self.switch()
        old_state = deepcopy(self.store.state)
        self.boot = "new-boot"
        self.ops.running = False
        def fail_both(name):
            if name in ("resolve_standalone", "activate_standalone", "activate_development"):
                raise ValueError("unavailable")
        self.ops.hook = fail_both
        with self.assertRaises(ValueError):
            self.tx.recover_boot()
        self.assertEqual(self.store.state, old_state)
        self.assertFalse(self.ops.running)
        self.assertEqual(self.ops.env, ENV)

    def test_boot_missing_guard_refuses_ap(self):
        self.ops.running = False
        self.ops.fail = "restore_guard"
        with self.assertRaises(ValueError):
            self.tx.recover_boot()
        self.assertNotIn("activate_standalone", self.ops.actions)
        self.assertFalse(self.ops.running)

    def test_failed_runtime_rollback_uses_recovery_ap_without_confirming_it(self):
        self.switch()
        self.now = 310
        self.ops.fail = "activate_development"
        self.assertTrue(self.tx.rollback())
        self.assertEqual(self.store.state["confirmed"], net.identity(ENDPOINTS["development"]))
        self.assertEqual(self.store.state["recovery"], net.identity(ENDPOINTS["standalone"]))
        self.assertIsNone(self.store.state["pending"])
        self.assertEqual(self.ops.current, "standalone")

    def test_switch_from_recovery_rollback_preserves_confirmed_preference(self):
        self.store.state = net.stable_state(net.identity(ENDPOINTS["development"]),
                                            net.identity(ENDPOINTS["standalone"]))
        self.ops.current = "standalone"
        self.ops.env = net.env_update(ENV, ENDPOINTS["standalone"])
        result = self.tx.switch("development")
        self.assertEqual(self.store.state["confirmed"], net.identity(ENDPOINTS["development"]))
        self.assertEqual(result["target"]["profile"], "development")
        self.now = 310
        self.assertTrue(self.tx.rollback())
        self.assertEqual(self.store.state["confirmed"], net.identity(ENDPOINTS["development"]))
        self.assertEqual(self.store.state["recovery"], net.identity(ENDPOINTS["standalone"]))
        self.assertEqual(self.ops.current, "standalone")

    def test_promote_recovery_ap_requires_confirmation_without_switch(self):
        self.store.state = net.stable_state(net.identity(ENDPOINTS["development"]),
                                            net.identity(ENDPOINTS["standalone"]))
        self.ops.current = "standalone"
        self.ops.env = net.env_update(ENV, ENDPOINTS["standalone"])
        result = self.tx.switch("standalone")
        self.assertEqual(self.store.state["confirmed"], net.identity(ENDPOINTS["development"]))
        self.assertNotIn("stop", self.ops.actions)
        self.assertNotIn("activate_standalone", self.ops.actions)
        self.tx.confirm(result["id"])
        self.assertEqual(self.store.state["confirmed"], net.identity(ENDPOINTS["standalone"]))
        self.assertNotIn("recovery", self.store.state)

    def test_unconfirmed_recovery_promotion_timeout_keeps_temporary_ap(self):
        self.store.state = net.stable_state(net.identity(ENDPOINTS["development"]),
                                            net.identity(ENDPOINTS["standalone"]))
        self.ops.current = "standalone"
        self.ops.env = net.env_update(ENV, ENDPOINTS["standalone"])
        self.tx.switch("standalone")
        self.now = 310
        self.assertTrue(self.tx.rollback())
        self.assertEqual(self.store.state["confirmed"], net.identity(ENDPOINTS["development"]))
        self.assertEqual(self.store.state["recovery"], net.identity(ENDPOINTS["standalone"]))
        self.assertNotIn("stop", self.ops.actions)

    def test_status_is_redacted_and_reports_pending_deadline(self):
        result = self.switch()
        self.now = 20
        visible = self.tx.status()
        self.assertEqual(visible["pending"]["id"], result["id"])
        self.assertEqual(visible["pending"]["remaining_seconds"], 290)
        self.assertNotIn("previous_env", visible["pending"])
        self.assertNotIn("YORIK_PREVIEW", repr(visible))

    def test_previous_confirmed_profile_must_match(self):
        self.store.state["confirmed"] = net.identity(ENDPOINTS["standalone"])
        with self.assertRaises(ValueError):
            self.switch()
        self.assertNotIn("arm", self.ops.actions)


class ContractTests(unittest.TestCase):
    def test_env_only_replaces_three_keys_preserves_crlf_and_other_values(self):
        text = ENV.replace("\n", "\r\n")
        expected = text.replace("192.168.178.88", "192.168.10.1").replace("192.168.178.0/24", "192.168.10.0/24")
        self.assertEqual(net.env_update(text, ENDPOINTS["standalone"]), expected)

    def test_ambiguous_environment_and_mismatch_refused(self):
        for env in (ENV + "YORIK_PREVIEW_HOST=1.2.3.4\n", ENV.replace("YORIK_PREVIEW_HOST=", "#YORIK_PREVIEW_HOST="),
                    ENV + 'OTHER="multiline\nvalue"\n', ENV + "OTHER=x\\\nNEXT=y\n"):
            with self.assertRaises(ValueError):
                net.env_update(env, ENDPOINTS["development"])
        with self.assertRaises(ValueError):
            net.env_update(ENV, ENDPOINTS["standalone"], require_match=True)

    def test_subnet_overlap_and_bridge_port_refused(self):
        ip = ipaddress.IPv4Network("192.168.10.0/24")
        links = [{"ifname": "wlan0"}]
        safe = [{"ifname": "eth0", "addr_info": [{"family": "inet", "local": "192.168.1.50", "prefixlen": 24}]}]
        net.check_subnet(ip, links, safe, [{"dst": "default", "dev": "eth0"}])
        for bad_links, bad_addresses, routes in (
                ([{"ifname": "wlan0", "master": "br0"}], safe, []),
                (links, [{"ifname": "eth0", "addr_info": [{"family": "inet", "local": "192.168.10.4", "prefixlen": 24}]}], []),
                (links, safe, [{"dst": "192.168.10.0/24", "dev": "eth0"}])):
            with self.assertRaises(ValueError):
                net.check_subnet(ip, bad_links, bad_addresses, routes)

    def test_atomic_private_journal_roundtrip_and_nonblocking_lock(self):
        with tempfile.TemporaryDirectory() as d:
            store = net.Store(Path(d))
            with store.lock():
                with self.assertRaises(BlockingIOError):
                    with store.lock():
                        pass
                state = {"confirmed": net.identity(ENDPOINTS["development"]), "pending": None}
                store.write(state)
                self.assertEqual(store.read(), state)
                self.assertEqual((Path(d) / "state.json").stat().st_mode & 0o777, 0o600)

    def test_mutation_requires_bounded_systemd_worker(self):
        with patch.object(net.os, "geteuid", return_value=0), patch.dict(net.os.environ, {}, clear=True), patch("sys.argv", ["network_transaction.py", "switch", "standalone"]), patch.object(net, "System") as ops:
            with self.assertRaises(ValueError):
                net.main()
            ops.assert_not_called()

    def test_restore_guard_reapplies_only_root_installed_unit(self):
        ops = net.System.__new__(net.System)
        with patch.object(net, "verify_live", side_effect=[ValueError("missing"), None]), \
                patch.object(net, "systemctl") as ctl:
            ops.restore_guard()
            ctl.assert_called_once_with("restart", net.ISOLATION)

    def test_failed_guard_restore_disconnects_known_standalone(self):
        ops = net.System.__new__(net.System)
        ops.manifest = {"interface": "wlan0", "development": HOME, "standalone": AP, "office": None}
        with patch.object(net, "verify_live", side_effect=ValueError("missing")), \
                patch.object(net, "systemctl"), patch.object(net, "active_uuid", return_value=AP), \
                patch.object(net, "nmcli") as nm:
            with self.assertRaises(ValueError):
                ops.restore_guard()
            nm.assert_called_once_with("--wait", "10", "connection", "down", "uuid", AP)

    def test_local_https_probe_checks_preview_and_hardware_dispatch(self):
        ops = net.System.__new__(net.System)
        good = {"type": "rest.info", "payload": {"mode": "DEVELOPMENT", "hardware_dispatch": False, "boot_id": "test"}}
        with patch.object(net.ssl, "create_default_context") as context, \
                patch.object(net.http.client, "HTTPSConnection") as https, patch.object(net, "boot_id", return_value="test"):
            conn = https.return_value
            conn.getresponse.return_value.status = 200
            conn.getresponse.return_value.read.return_value = json.dumps(good).encode()
            ops.health(ENDPOINTS["development"])
            context.assert_called_once_with(cafile=str(net.PKI / "ca.pem"))
            conn.request.assert_called_once_with("GET", "/api/v1/info")
            good["payload"]["hardware_dispatch"] = True
            conn.getresponse.return_value.read.return_value = json.dumps(good).encode()
            with self.assertRaises(ValueError):
                ops.health(ENDPOINTS["development"])

    def test_switch_requires_active_and_enabled_boot_owner(self):
        with patch.object(net.os, "geteuid", return_value=0), \
                patch.dict(net.os.environ, {"INVOCATION_ID": "test"}, clear=True), \
                patch("sys.argv", ["network_transaction.py", "switch", "standalone"]), \
                patch.object(net, "systemctl", side_effect=subprocess.CalledProcessError(1, "systemctl")), \
                patch.object(net, "System") as ops:
            with self.assertRaises(subprocess.CalledProcessError):
                net.main()
            ops.assert_not_called()

    def test_boot_dependency_does_not_restart_hud_or_chain_stop_guard(self):
        units = ROOT / "deployment/systemd"
        boot = (units / "yorik-network-boot.service").read_text()
        dropin = (units / "50-yorik-network-boot.conf").read_text()
        self.assertIn("Wants=NetworkManager.service yorik-operator-isolation.service", boot)
        self.assertIn("Before=yorik-web.service", boot)
        self.assertIn("RemainAfterExit=yes", boot)
        self.assertNotIn("Requires=yorik-operator-isolation.service", boot)
        self.assertIn("Requires=yorik-network-boot.service", dropin)
        self.assertIn("After=yorik-network-boot.service", dropin)
        installer = (ROOT / "deployment/network/install_runtime.sh").read_text()
        self.assertLess(installer.index('systemctl start "$boot"'), installer.index('install_once "$units_dir/50-yorik-network-boot.conf"'))
        self.assertNotIn("systemctl restart yorik-web", installer)

    def test_static_timer_and_units_no_user_writable_exec(self):
        units = ROOT / "deployment/systemd"
        timer = (units / "yorik-network-rollback.timer").read_text()
        self.assertIn("OnActiveSec=300s", timer)
        self.assertIn("Unit=yorik-network-rollback.service", timer)
        self.assertNotIn("[Install]", timer)
        for file in ("yorik-network-switch@.service", "yorik-network-confirm@.service", "yorik-network-rollback.service"):
            text = (units / file).read_text()
            self.assertIn("/usr/local/libexec/yorik-network/network_transaction.py", text)
            self.assertNotIn("/home/yorick/YouRick_A", text)
            self.assertIn("StateDirectoryMode=0700", text)


if __name__ == "__main__":
    unittest.main()
