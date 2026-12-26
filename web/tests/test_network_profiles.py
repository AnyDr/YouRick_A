"""N03 tests: no live NetworkManager, filesystem changes isolated to temp dirs."""
import configparser
from contextlib import redirect_stdout
from io import StringIO
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[2] / "deployment/network/prepare_profiles.py"
SPEC = importlib.util.spec_from_file_location("prepare_profiles", SCRIPT)
profiles = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(profiles)

HOME = "f1a8da74-1dbe-4b89-a384-bd720da3bcf6"
NEW = "e8c75403-3f53-42e5-8308-e76e7e18c9fe"
PASSWORD = "example-test-passphrase"


def fake_offline(*args):
    # Represent the relevant output of nmcli --offline, not a live NM parser.
    return ("[connection]\nuuid=" + args[args.index("connection.uuid") + 1]
            + "\nautoconnect=false\n[wifi-security]\npsk=" + profiles.PLACEHOLDER
            + ("\nwps-method=1" if "wifi-sec.wps-method" in args else ""))


class NetworkProfilesTests(unittest.TestCase):
    def test_offline_ap_contract_and_no_secret_in_arguments(self):
        with patch.object(profiles, "nmcli", side_effect=fake_offline) as nm:
            keyfile = profiles.offline_profile("standalone", profiles.AP_SSID, PASSWORD, NEW)
        args = nm.call_args.args
        self.assertEqual(args[:3], ("--offline", "connection", "add"))
        for key, value in {
            "ifname": "wlan0", "connection.autoconnect": "no", "wifi.mode": "ap",
            "wifi.band": "bg", "wifi.channel": "6", "wifi.channel-width": "20",
            "wifi-sec.key-mgmt": "wpa-psk", "wifi-sec.proto": "rsn",
            "wifi-sec.pairwise": "ccmp", "wifi-sec.group": "ccmp",
            "wifi-sec.wps-method": "disabled",
            "ipv4.method": "shared", "ipv4.addresses": "192.168.10.1/24",
            "ipv4.never-default": "yes", "ipv6.method": "disabled",
        }.items():
            self.assertEqual(args[args.index(key) + 1], value)
        self.assertNotIn(PASSWORD, args)
        self.assertNotIn(profiles.PLACEHOLDER, keyfile)
        config = configparser.ConfigParser()
        config.read_string(keyfile)
        self.assertEqual(config["wifi-security"]["psk"], PASSWORD)
        self.assertEqual(config["wifi-security"]["wps-method"], "1")
        self.assertNotIn("wifi-sec.pmf", args)

    def test_standalone_keyfile_escaping(self):
        password = r' test\pass;#=%[]" '
        with patch.object(profiles, "nmcli", side_effect=fake_offline) as nm:
            keyfile = profiles.offline_profile("standalone", profiles.AP_SSID, password, NEW)
        self.assertNotIn(password, nm.call_args.args)
        self.assertIn(r'psk=\stest\\pass;#=%[]"\s', keyfile.splitlines())

    def test_standalone_invalid_passphrase_rejected_before_nmcli(self):
        for password in ("short", "x" * 64, "x" * 12 + "\n", "x" * 12 + "é"):
            with self.subTest(password=password), patch.object(profiles, "nmcli") as nm:
                with self.assertRaises(ValueError):
                    profiles.offline_profile("standalone", profiles.AP_SSID, password, NEW)
                nm.assert_not_called()

    def test_standalone_requires_serialized_wps_disable(self):
        for wps in ("", "\nwps-method=0"):
            value = ("[connection]\nuuid=" + NEW + "\nautoconnect=false\n[wifi-security]\npsk="
                     + profiles.PLACEHOLDER + wps)
            with patch.object(profiles, "nmcli", return_value=value):
                with self.assertRaises(ValueError):
                    profiles.offline_profile("standalone", profiles.AP_SSID, PASSWORD, NEW)

    def test_office_is_inactive_dhcp_station(self):
        with patch.object(profiles, "nmcli", side_effect=fake_offline) as nm:
            profiles.offline_profile("office", "Office network", PASSWORD, NEW)
        args = nm.call_args.args
        self.assertEqual(args[args.index("wifi.mode") + 1], "infrastructure")
        self.assertEqual(args[args.index("ipv4.method") + 1], "auto")
        self.assertEqual(args[args.index("connection.autoconnect") + 1], "no")
        self.assertNotIn("wifi-sec.wps-method", args)
        self.assertNotIn("wifi.channel", args)
        self.assertNotIn("ipv4.addresses", args)

    def test_unexpected_keyfile_rejected(self):
        for bad in ("autoconnect=true", "autoconnect=false"):
            with patch.object(profiles, "nmcli", return_value="[connection]\nuuid=" + NEW
                              + "\n" + bad + "\n[wifi-security]\npsk=unexpected"):
                with self.assertRaises(ValueError):
                    profiles.offline_profile("standalone", profiles.AP_SSID, PASSWORD, NEW)

    def test_invalid_ssid_rejected_before_nmcli(self):
        with patch.object(profiles, "nmcli") as nm:
            with self.assertRaises(ValueError):
                profiles.offline_profile("office", "x" * 33, PASSWORD, NEW)
            nm.assert_not_called()

    def test_active_uuid_only_on_wlan0(self):
        with patch.object(profiles, "nmcli", return_value=f"{NEW}:lo\n{HOME}:wlan0"):
            self.assertEqual(profiles.active_uuid(), HOME)
        with patch.object(profiles, "nmcli", return_value=f"{NEW}:lo"):
            with self.assertRaises(ValueError):
                profiles.active_uuid()

    def test_private_atomic_write_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "profile"
            profiles.atomic_write(path, "first")
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(FileExistsError):
                profiles.atomic_write(path, "second")
            self.assertEqual(path.read_text(), "first")
            profiles.atomic_write(path, "third", replace=True)
            self.assertEqual(path.read_text(), "third")

    def test_provision_only_loads_one_inactive_profile(self):
        with tempfile.TemporaryDirectory() as d, \
                patch.object(profiles, "PROFILE_DIR", Path(d)), \
                patch.object(profiles, "active_uuid", return_value=HOME), \
                patch.object(profiles, "property_value", side_effect=["Home", "no"]), \
                patch.object(profiles, "read_password", return_value=PASSWORD), \
                patch.object(profiles, "offline_profile", return_value="keyfile"), \
                patch.object(profiles, "nmcli", return_value="") as nm:
            profiles.provision("standalone", profiles.AP_SSID, HOME)
            self.assertEqual(nm.call_args_list[0].args, ("-t", "-f", "NAME", "connection", "show"))
            self.assertEqual(nm.call_args_list[1].args,
                             ("connection", "load", str(Path(d) / "yorik-standalone.nmconnection")))
            self.assertEqual(nm.call_count, 2)
            self.assertEqual((Path(d) / "yorik-standalone.nmconnection").stat().st_mode & 0o777, 0o600)

    def test_changed_development_link_stops_before_writing(self):
        with tempfile.TemporaryDirectory() as d, \
                patch.object(profiles, "PROFILE_DIR", Path(d)), \
                patch.object(profiles, "active_uuid", return_value=NEW), \
                patch.object(profiles, "property_value", return_value="Home"), \
                patch.object(profiles, "read_password", return_value=PASSWORD), \
                patch.object(profiles, "offline_profile", return_value="keyfile"), \
                patch.object(profiles, "nmcli", return_value="") as nm:
            with self.assertRaises(ValueError):
                profiles.provision("standalone", profiles.AP_SSID, HOME)
            self.assertEqual(list(Path(d).iterdir()), [])
            self.assertEqual(nm.call_count, 1)

    def test_existing_profile_refused_without_secret_prompt(self):
        with tempfile.TemporaryDirectory() as d, \
                patch.object(profiles, "PROFILE_DIR", Path(d)), \
                patch.object(profiles, "nmcli", return_value="yorik-standalone"), \
                patch.object(profiles, "read_password") as password:
            with self.assertRaises(ValueError):
                profiles.provision("standalone", profiles.AP_SSID, HOME)
            password.assert_not_called()
            self.assertEqual(list(Path(d).iterdir()), [])

    def test_standard_wpa2_psk_derivation_vector(self):
        with patch.object(profiles, "nmcli", side_effect=fake_offline):
            keyfile = profiles.offline_profile("office", "IEEE", "password", NEW)
        self.assertIn("psk=f42c6fc52df0ebef9ebb4b90b38a5f902e83fe1b135a70e23aed762e9710a12e",
                      keyfile)

    def test_office_add_preserves_initial_manifest_mapping(self):
        with tempfile.TemporaryDirectory() as d, \
                patch.object(profiles, "MANIFEST", Path(d) / "manifest.json"), \
                patch.object(profiles.os, "geteuid", return_value=0), \
                patch.object(profiles, "active_uuid", return_value=HOME), \
                patch.object(profiles, "verify_development"), \
                patch.object(profiles, "provision", return_value="office-uuid") as provision, \
                patch("builtins.input", return_value="Office SSID"), \
                patch("sys.argv", ["prepare_profiles.py", "--office"]):
            before = {"interface": "wlan0", "development": HOME,
                      "standalone": NEW, "office": None}
            profiles.atomic_write(profiles.MANIFEST, json.dumps(before))
            with redirect_stdout(StringIO()) as output:
                profiles.main()
            self.assertEqual(output.getvalue(), "Office profile prepared (inactive).\n"
                             "No network switch performed. Do not activate profiles before N04/N05.\n")
            provision.assert_called_once_with("office", "Office SSID", HOME)
            self.assertEqual(json.loads(profiles.MANIFEST.read_text()),
                             {**before, "office": "office-uuid"})
            self.assertEqual(profiles.MANIFEST.stat().st_mode & 0o777, 0o600)

    def test_initial_manifest_office_unconfigured(self):
        with tempfile.TemporaryDirectory() as d, \
                patch.object(profiles, "MANIFEST", Path(d) / "manifest.json"), \
                patch.object(profiles.os, "geteuid", return_value=0), \
                patch.object(profiles, "active_uuid", return_value=HOME), \
                patch.object(profiles, "verify_development"), \
                patch.object(profiles, "provision", return_value=NEW), \
                patch("sys.argv", ["prepare_profiles.py"]):
            with redirect_stdout(StringIO()) as output:
                profiles.main()
            self.assertEqual(output.getvalue(), "Development preserved; Standalone prepared (inactive); Office not configured.\n"
                             "No network switch performed. Do not activate profiles before N04/N05.\n")
            cfg = json.loads(profiles.MANIFEST.read_text())
            self.assertEqual(cfg, {"interface": "wlan0", "development": HOME,
                                  "standalone": NEW, "office": None})


if __name__ == "__main__":
    unittest.main()
