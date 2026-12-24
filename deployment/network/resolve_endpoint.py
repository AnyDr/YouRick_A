"""N04: resolve the exact HTTPS endpoint of an active, provisioned Wi-Fi profile."""
import argparse
import ipaddress
import json
from pathlib import Path
import subprocess
import sys
import uuid

from prepare_profiles import AP_ADDRESS, DEVICE, MANIFEST, active_uuid

PORT = 8000
PRIVATE = tuple(ipaddress.IPv4Network(n) for n in
                ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))


def assigned_address():
    result = subprocess.run(
        ["/usr/sbin/ip", "-j", "-4", "address", "show", "dev", DEVICE],
        check=True, capture_output=True, text=True, timeout=5,
    )
    devices = json.loads(result.stdout)
    if len(devices) != 1 or devices[0]["ifname"] != DEVICE:
        raise ValueError("Expected the configured operator interface")
    addresses = [a for a in devices[0]["addr_info"]
                 if a["family"] == "inet" and a["scope"] == "global"]
    if len(addresses) != 1:
        raise ValueError("Expected exactly one global IPv4 address on the operator interface")
    info = addresses[0]
    if any(info.get(flag) or flag in info.get("flags", ())
           for flag in ("tentative", "dadfailed", "deprecated")):
        raise ValueError("Operator address is not ready")
    address = ipaddress.IPv4Interface(f'{info["local"]}/{info["prefixlen"]}')
    if (not any(address.network.subnet_of(private) for private in PRIVATE)
            or address.ip in (address.network.network_address, address.network.broadcast_address)
            or address.network.prefixlen > 30):
        raise ValueError("Expected an RFC1918 host and usable operator subnet")
    return address


def profile_name(manifest, current):
    if set(manifest) != {"interface", "development", "standalone", "office"} or manifest["interface"] != DEVICE:
        raise ValueError("Unexpected local profile manifest")
    ids = {name: str(uuid.UUID(manifest[name])) for name in ("development", "standalone")}
    if manifest["office"] is not None:
        ids["office"] = str(uuid.UUID(manifest["office"]))
    if len(set(ids.values())) != len(ids):
        raise ValueError("Duplicate profile UUID")
    for name, profile in ids.items():
        if profile == current:
            return name
    raise ValueError("Active Wi-Fi profile is not provisioned")


def verify_certificate(certificate, ca, address):
    subprocess.run(
        ["/usr/bin/openssl", "verify", "-x509_strict", "-CAfile", str(ca),
         "-no-CApath", "-no-CAstore", "-purpose", "sslserver",
         "-verify_ip", str(address), str(certificate)],
        check=True, capture_output=True, text=True, timeout=10,
    )


def resolve(manifest, certificate, ca):
    current = active_uuid()
    name = profile_name(manifest, current)
    address = assigned_address()
    if name == "standalone" and address != ipaddress.IPv4Interface(AP_ADDRESS):
        raise ValueError("Standalone address differs from the provisioned AP")
    verify_certificate(certificate, ca, address.ip)
    if active_uuid() != current or assigned_address() != address:
        raise ValueError("Operator link changed during resolution")
    return {
        "profile": name,
        "uuid": current,
        "YORIK_PREVIEW_HOST": str(address.ip),
        "YORIK_PREVIEW_ORIGIN": f"https://{address.ip}:{PORT}",
        "YORIK_PREVIEW_NETWORK": str(address.network),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--certificate", type=Path, required=True)
    parser.add_argument("--ca", type=Path, required=True)
    args = parser.parse_args()
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    print(json.dumps(resolve(manifest, args.certificate, args.ca), indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as exc:
        print(f"Endpoint unavailable: {exc if isinstance(exc, ValueError) else type(exc).__name__}",
              file=sys.stderr)
        sys.exit(1)
