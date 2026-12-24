"""N05.A contract tests; no live host firewall changes."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "verify_isolation", ROOT / "deployment/network/verify_isolation.py")
guard = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(guard)


def ruleset():
    objects = [{"metainfo": {"json_schema_version": 1}},
               {"table": {"family": "inet", "name": guard.TABLE, "handle": 1}},
               {"chain": {"family": "inet", "table": guard.TABLE, "name": guard.CHAIN,
                          "type": "filter", "hook": "forward", "prio": -10,
                          "policy": "accept", "handle": 2}}]
    for key in ("iifname", "oifname"):
        objects.append({"rule": {"family": "inet", "table": guard.TABLE, "chain": guard.CHAIN,
                                 "expr": [{"match": {"op": "==", "left": {"meta": {"key": key}},
                                                     "right": "wlan0"}},
                                          {"counter": {"packets": 42, "bytes": 123}},
                                          {"drop": None}]}})
    return {"nftables": objects}


class OperatorIsolationTests(unittest.TestCase):
    def test_exact_live_contract_with_nonzero_counters(self):
        self.assertTrue(guard.require_isolation(ruleset()))

    def test_missing_or_dormant_table_fails_closed(self):
        absent = ruleset()
        absent["nftables"].pop(1)
        dormant = ruleset()
        dormant["nftables"][1]["table"]["flags"] = ["dormant"]
        for document in (absent, dormant):
            with self.assertRaises(ValueError):
                guard.require_isolation(document)

    def test_wrong_hook_priority_or_policy_rejected(self):
        for key, value in (("hook", "input"), ("prio", 0), ("policy", "drop")):
            document = ruleset()
            document["nftables"][2]["chain"][key] = value
            with self.assertRaises(ValueError):
                guard.require_isolation(document)

    def test_rule_missing_or_unexpected_accept_rejected(self):
        missing = ruleset()
        missing["nftables"].pop()
        accept = ruleset()
        accept["nftables"][3]["rule"]["expr"][-1] = {"accept": None}
        extra = ruleset()
        extra["nftables"].insert(3, deepcopy(extra["nftables"][3]))
        for document in (missing, accept, extra):
            with self.assertRaises(ValueError):
                guard.require_isolation(document)

    def test_wrong_interface_or_address_family_rejected(self):
        wrong = ruleset()
        wrong["nftables"][3]["rule"]["expr"][0]["match"]["right"] = "eth0"
        family = ruleset()
        family["nftables"][1]["table"]["family"] = "ip"
        for document in (wrong, family):
            with self.assertRaises(ValueError):
                guard.require_isolation(document)

    def test_live_check_is_read_only(self):
        completed = subprocess.CompletedProcess([], 0, stdout=json.dumps(ruleset()))
        with patch.object(guard.subprocess, "run", return_value=completed) as cmd:
            guard.verify_live()
            self.assertEqual(cmd.call_args.args[0],
                             ["/usr/sbin/nft", "--json", "list", "table",
                              "inet", guard.TABLE])

    def test_nft_failure_is_not_success(self):
        with patch.object(guard.subprocess, "run",
                          side_effect=subprocess.CalledProcessError(1, "nft")):
            with self.assertRaises(subprocess.CalledProcessError):
                guard.verify_live()

    def test_deployment_rule_file_forward_only(self):
        text = (ROOT / "deployment/network/operator-isolation.nft").read_text()
        lines = [line.strip() for line in text.splitlines()
                 if line.strip() and not line.lstrip().startswith("#")]
        self.assertEqual(lines, [
            "destroy table inet yorik_operator_isolation",
            "table inet yorik_operator_isolation {",
            "chain operator_forward {",
            "type filter hook forward priority -10; policy accept;",
            'iifname "wlan0" counter drop',
            'oifname "wlan0" counter drop',
            "}", "}",
        ])

    def test_unit_only_loads_root_installed_table_before_network(self):
        text = (ROOT / "deployment/systemd/yorik-operator-isolation.service").read_text()
        self.assertIn("After=nftables.service", text)
        self.assertIn("Before=NetworkManager.service yorik-web.service", text)
        self.assertIn("ExecStart=/usr/sbin/nft --file /etc/yorik-web/operator-isolation.nft", text)
        self.assertIn("WantedBy=multi-user.target", text)
        self.assertNotIn("ExecStop=", text)
        self.assertNotIn("flush ruleset", text)


if __name__ == "__main__":
    unittest.main()
