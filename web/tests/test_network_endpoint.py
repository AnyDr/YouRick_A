"""N04 focused tests: mocked link state, real OpenSSL with disposable keys."""
import ipaddress
import json
from pathlib import Path
import subprocess
import socket
import ssl
import threading
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "deployment/network"))
import resolve_endpoint as endpoint
import prepare_tls as tls

HOME = "f1a8da74-1dbe-4b89-a384-bd720da3bcf6"
AP = "e8c75403-3f53-42e5-8308-e76e7e18c9fe"
OFFICE = "9c2c18f0-36f0-4dcc-ae4c-c86befc5d305"
MANIFEST = {"interface": "wlan0", "development": HOME, "standalone": AP, "office": None}
HOME_IP = ipaddress.IPv4Address("192.168.178.88")
AP_IP = ipaddress.IPv4Address("192.168.10.1")


class EndpointTests(unittest.TestCase):
    def address_result(self, *addresses):
        entries = [{"family": "inet", "scope": "global", "local": ip, "prefixlen": prefix}
                   for ip, prefix in addresses]
        return subprocess.CompletedProcess([], 0, stdout=json.dumps(
            [{"ifname": "wlan0", "addr_info": entries}]))

    def test_address_with_exact_subnet(self):
        with patch.object(endpoint.subprocess, "run",
                          return_value=self.address_result(("192.168.178.88", 24))):
            self.assertEqual(str(endpoint.assigned_address()), "192.168.178.88/24")

    def test_reject_ambiguous_public_and_nonhost_addresses(self):
        examples = [(), (("192.168.1.1", 24), ("192.168.1.2", 24)),
                    (("8.8.8.8", 24),), (("192.168.0.0", 24),),
                    (("192.168.1.1", 8),), (("192.168.1.1", 32),)]
        for addresses in examples:
            with self.subTest(addresses=addresses), patch.object(
                    endpoint.subprocess, "run", return_value=self.address_result(*addresses)):
                with self.assertRaises(ValueError):
                    endpoint.assigned_address()

    def test_unknown_and_duplicate_profile_rejected(self):
        for manifest, active in ((MANIFEST, OFFICE), ({**MANIFEST, "office": HOME}, HOME)):
            with self.assertRaises(ValueError):
                endpoint.profile_name(manifest, active)

    def test_exact_endpoint_per_profile(self):
        for name, connection, cidr, manifest in (
                ("development", HOME, "192.168.178.88/24", MANIFEST),
                ("standalone", AP, "192.168.10.1/24", MANIFEST),
                ("office", OFFICE, "10.10.4.7/23", {**MANIFEST, "office": OFFICE})):
            address = ipaddress.IPv4Interface(cidr)
            with self.subTest(name=name), patch.object(endpoint, "active_uuid", return_value=connection), \
                    patch.object(endpoint, "assigned_address", return_value=address), \
                    patch.object(endpoint, "verify_certificate") as verify:
                result = endpoint.resolve(manifest, "cert", "ca")
                self.assertEqual(result["profile"], name)
                self.assertEqual(result["YORIK_PREVIEW_HOST"], str(address.ip))
                self.assertEqual(result["YORIK_PREVIEW_NETWORK"], str(address.network))
                self.assertEqual(result["YORIK_PREVIEW_ORIGIN"], f"https://{address.ip}:8000")
                verify.assert_called_once_with("cert", "ca", address.ip)

    def test_wrong_ap_address_rejected(self):
        with patch.object(endpoint, "active_uuid", return_value=AP), \
                patch.object(endpoint, "assigned_address", return_value=ipaddress.IPv4Interface("192.168.10.2/24")), \
                patch.object(endpoint, "verify_certificate") as verify:
            with self.assertRaises(ValueError):
                endpoint.resolve(MANIFEST, "cert", "ca")
            verify.assert_not_called()

    def test_link_change_refuses_resolution(self):
        with patch.object(endpoint, "active_uuid", side_effect=[HOME, AP]), \
                patch.object(endpoint, "assigned_address", return_value=ipaddress.IPv4Interface("192.168.178.88/24")), \
                patch.object(endpoint, "verify_certificate"):
            with self.assertRaises(ValueError):
                endpoint.resolve(MANIFEST, "cert", "ca")

    def test_certificate_failure_fails_closed(self):
        with patch.object(endpoint, "active_uuid", return_value=HOME), \
                patch.object(endpoint, "assigned_address", return_value=ipaddress.IPv4Interface("192.168.178.88/24")), \
                patch.object(endpoint, "verify_certificate", side_effect=subprocess.CalledProcessError(2, "verify")):
            with self.assertRaises(subprocess.CalledProcessError):
                endpoint.resolve(MANIFEST, "cert", "ca")


def quiet_openssl_run(*args, **kwargs):
    """Run the actual command, retaining failure output and unexpected diagnostics."""
    captured_stdout = kwargs.get("stdout") == subprocess.PIPE
    kwargs.update(stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        result = subprocess.run(*args, **kwargs)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        for output in (error.stdout, error.stderr):
            if output:
                print(output.decode(errors="replace"), file=sys.stderr, end="")
        raise
    for output, stream in ((None if captured_stdout else result.stdout, sys.stdout),
                           (result.stderr, sys.stderr)):
        for line in (output or b"").decode(errors="replace").splitlines():
            if line not in {"Certificate request self-signature ok", "subject=CN=YORIK-A",
                            "Certificate will not expire"}:
                print(line, file=stream)
    return result


class CertificateTests(unittest.TestCase):
    def setUp(self):
        # Only the disposable TLS helper uses this subprocess facade.
        patcher = patch.object(tls, "subprocess", SimpleNamespace(
            run=quiet_openssl_run, PIPE=subprocess.PIPE, SubprocessError=subprocess.SubprocessError))
        patcher.start()
        self.addCleanup(patcher.stop)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.pki = Path(temp.name)
        self.ca, self.ca_key = self.pki / "ca.pem", self.pki / "ca.key"
        self.key, self.server = self.pki / "server.key", self.pki / "server.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "ec",
                        "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-days", "365",
                        "-subj", "/CN=Disposable N04 Test CA", "-keyout", str(self.ca_key),
                        "-out", str(self.ca), "-addext", "basicConstraints=critical,CA:TRUE",
                        "-addext", "keyUsage=critical,keyCertSign,cRLSign",
                        "-addext", "subjectKeyIdentifier=hash"],
                       check=True, capture_output=True)
        subprocess.run(["openssl", "genpkey", "-algorithm", "EC", "-pkeyopt",
                        "ec_paramgen_curve:prime256v1", "-out", str(self.key)],
                       check=True, capture_output=True)
        tls.sign(self.ca, self.ca_key, self.key, (HOME_IP,), self.server, self.pki)
        self.original = self.server.read_bytes()
        self.original_key = self.key.read_bytes()
        self.original_ca = self.ca.read_bytes()

    def test_dual_san_and_original_key_ca_preserved(self):
        path = tls.prepare(self.pki, self.ca, self.ca_key, HOME_IP, install=True)
        self.assertEqual(path, self.server)
        for ip in (HOME_IP, AP_IP):
            endpoint.verify_certificate(path, self.ca, ip)
        with self.assertRaises(subprocess.CalledProcessError):
            endpoint.verify_certificate(path, self.ca, "192.168.10.2")
        self.assertEqual((self.pki / "server.pre-n04.pem").read_bytes(), self.original)
        self.assertEqual(self.ca.read_bytes(), self.original_ca)
        self.assertEqual(self.key.read_bytes(), self.original_key)
        self.assertEqual(self.server.stat().st_mode & 0o777, 0o600)
        with self.assertRaises(ValueError):
            tls.prepare(self.pki, self.ca, self.ca_key, HOME_IP, install=True)

    def test_missing_ca_key_does_not_replace_server(self):
        self.ca_key.unlink()
        with self.assertRaises(ValueError):
            tls.prepare(self.pki, self.ca, self.ca_key, HOME_IP, install=True)
        self.assertEqual(self.server.read_bytes(), self.original)
        self.assertFalse((self.pki / "server.pre-n04.pem").exists())

    def test_wrong_development_address_does_not_replace_server(self):
        with self.assertRaises(subprocess.CalledProcessError):
            tls.prepare(self.pki, self.ca, self.ca_key, AP_IP + 1, install=True)
        self.assertEqual(self.server.read_bytes(), self.original)

    def test_real_tls_handshakes_for_both_ip_identities(self):
        leaf = tls.prepare(self.pki, self.ca, self.ca_key, HOME_IP)
        server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        server.load_cert_chain(leaf, self.key)
        client = ssl.create_default_context(cafile=str(self.ca))
        client.verify_flags |= ssl.VERIFY_X509_STRICT
        for address in (HOME_IP, AP_IP):
            errors = []
            left, right = socket.socketpair()
            left.settimeout(3)
            right.settimeout(3)

            def accept():
                try:
                    with server.wrap_socket(left, server_side=True) as conn:
                        conn.sendall(b"ok")
                except Exception as exc:
                    errors.append(exc)
                finally:
                    left.close()

            thread = threading.Thread(target=accept)
            thread.start()
            try:
                with client.wrap_socket(right, server_hostname=str(address)) as conn:
                    self.assertEqual(conn.recv(2), b"ok")
            finally:
                right.close()
                thread.join(4)
            self.assertFalse(thread.is_alive())
            self.assertEqual(errors, [])

    def test_mismatched_server_key_does_not_replace_server(self):
        subprocess.run(["openssl", "genpkey", "-algorithm", "EC", "-pkeyopt",
                        "ec_paramgen_curve:prime256v1", "-out", str(self.key)],
                       check=True, capture_output=True)
        with self.assertRaises(ValueError):
            tls.prepare(self.pki, self.ca, self.ca_key, HOME_IP, install=True)
        self.assertEqual(self.server.read_bytes(), self.original)
        self.assertFalse((self.pki / "server.pre-n04.pem").exists())

    def test_missing_aki_rejected_during_offline_preflight(self):
        csr = self.pki / "missing-aki.csr"
        leaf = self.pki / "missing-aki.pem"
        extension = self.pki / "missing-aki.ext"
        extension.write_text("[server]\nbasicConstraints=critical,CA:FALSE\n"
                             "keyUsage=critical,digitalSignature\nextendedKeyUsage=serverAuth\n"
                             "subjectKeyIdentifier=hash\nauthorityKeyIdentifier=none\n"
                             "subjectAltName=IP:192.168.178.88\n")
        tls.openssl("req", "-new", "-key", self.key, "-subj", "/CN=YORIK-A", "-out", csr)
        tls.openssl("x509", "-req", "-in", csr, "-CA", self.ca, "-CAkey", self.ca_key,
                    "-set_serial", "123", "-days", "5", "-sha256",
                    "-extfile", extension, "-extensions", "server", "-out", leaf)
        subprocess.run(["openssl", "verify", "-CAfile", str(self.ca), "-verify_ip",
                        str(HOME_IP), str(leaf)], check=True, capture_output=True)
        with self.assertRaises(subprocess.CalledProcessError):
            endpoint.verify_certificate(leaf, self.ca, HOME_IP)

    def test_candidate_only_leaves_original_unchanged(self):
        path = tls.prepare(self.pki, self.ca, self.ca_key, HOME_IP)
        endpoint.verify_certificate(path, self.ca, AP_IP)
        self.assertEqual(self.server.read_bytes(), self.original)


if __name__ == "__main__":
    unittest.main()
