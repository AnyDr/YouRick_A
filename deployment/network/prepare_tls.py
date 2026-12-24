"""N04: reissue only the server leaf under the existing Development CA."""
import argparse
import ipaddress
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile

from prepare_profiles import AP_ADDRESS, atomic_write
from resolve_endpoint import assigned_address, verify_certificate

DAYS = 180


def openssl(*args, capture=False):
    return subprocess.run(
        ["/usr/bin/openssl", *map(str, args)], check=True,
        stdout=subprocess.PIPE if capture else None,
        # Keep the terminal for an encrypted existing CA key; never put passwords in argv.
        timeout=120,
    ).stdout


def verify_key(certificate, key):
    cert_pub = openssl("x509", "-in", certificate, "-pubkey", "-noout", capture=True)
    key_pub = openssl("pkey", "-in", key, "-pubout", capture=True)
    if cert_pub != key_pub:
        raise ValueError("Existing server certificate and key do not match")


def sign(ca, ca_key, server_key, addresses, target, work):
    csr = work / "server.csr"
    extensions = work / "server.ext"
    extensions.write_text(
        "[server]\nbasicConstraints=critical,CA:FALSE\n"
        "keyUsage=critical,digitalSignature\nextendedKeyUsage=serverAuth\n"
        "subjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid:always,issuer\n"
        "subjectAltName=" + ",".join(f"IP:{ipaddress.IPv4Address(ip)}" for ip in addresses) + "\n",
        encoding="ascii",
    )
    openssl("req", "-new", "-key", server_key, "-subj", "/CN=YORIK-A", "-out", csr)
    openssl("x509", "-req", "-in", csr, "-CA", ca, "-CAkey", ca_key,
            "-set_serial", "0x" + secrets.token_hex(16), "-days", DAYS,
            "-sha256", "-extfile", extensions, "-extensions", "server", "-out", target)


def prepare(pki, ca, ca_key, development, *, install=False):
    server = pki / "server.pem"
    key = pki / "server.key"
    candidate = pki / "server-n04.pem"
    backup = pki / "server.pre-n04.pem"
    if candidate.exists() or candidate.is_symlink() or backup.exists() or backup.is_symlink():
        raise ValueError("N04 candidate or backup already exists; inspect before retrying")
    if not all(path.is_file() for path in (server, key, ca, ca_key)):
        raise ValueError("Existing server certificate/key and CA certificate/private key are required; no new CA created")
    standalone = ipaddress.IPv4Interface(AP_ADDRESS).ip
    if development == standalone:
        raise ValueError("Development and Standalone addresses must differ")
    verify_certificate(server, ca, development)
    verify_key(server, key)
    # Do not issue a leaf which outlives the trusted CA.
    openssl("x509", "-in", ca, "-checkend", DAYS * 86400, "-noout")
    with tempfile.TemporaryDirectory(prefix=".yorik-n04-", dir=pki) as directory:
        work = Path(directory)
        leaf = work / "server.pem"
        sign(ca, ca_key, key, (development, standalone), leaf, work)
        for address in (development, standalone):
            verify_certificate(leaf, ca, address)
        verify_key(leaf, key)
        contents = leaf.read_text(encoding="ascii")
        if install:
            # One immutable original backup, then atomic leaf-only replacement.
            atomic_write(backup, server.read_text(encoding="ascii"))
            atomic_write(server, contents, replace=True)
        else:
            atomic_write(candidate, contents)
    return server if install else candidate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--development-ip", type=ipaddress.IPv4Address, required=True)
    parser.add_argument("--pki-dir", type=Path, default=Path.home() / ".local/share/yorik-pki")
    parser.add_argument("--ca", type=Path, help="existing trusted CA certificate (default: PKI/ca.pem)")
    parser.add_argument("--ca-key", type=Path, help="existing CA private key (default: PKI/ca.key)")
    parser.add_argument("--install", action="store_true", help="back up and replace server.pem; never restart the service")
    args = parser.parse_args()
    if os.geteuid() == 0:
        raise ValueError("Run as the existing PKI owner, not sudo")
    if assigned_address().ip != args.development_ip:
        raise ValueError("The requested Development IPv4 is not the active operator address")
    path = prepare(args.pki_dir, args.ca or args.pki_dir / "ca.pem",
                   args.ca_key or args.pki_dir / "ca.key", args.development_ip,
                   install=args.install)
    print(f"Verified server certificate: {path}")
    print("Both IPv4 SANs verified. CA, server key, network and running service unchanged.")
    if args.install:
        print("Original leaf retained as server.pre-n04.pem. Restart the HUD service only during Preview IDLE.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        print(f"Stopped: {exc if isinstance(exc, ValueError) else type(exc).__name__}",
              file=sys.stderr)
        sys.exit(1)
