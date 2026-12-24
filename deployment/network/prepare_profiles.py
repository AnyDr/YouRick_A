"""N03: provision inactive NetworkManager profiles; never activate or change a link."""
import argparse
import configparser
import getpass
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import uuid

DEVICE = "wlan0"
PROFILE_DIR = Path("/etc/NetworkManager/system-connections")
MANIFEST = Path("/etc/yorik-web/network-profiles.json")
AP_SSID = "YORIK-A"
AP_ADDRESS = "192.168.10.1/24"
NAMES = {"standalone": "yorik-standalone", "office": "yorik-office"}
# A throwaway placeholder for offline validation, never installed or used on air.
PLACEHOLDER = "0" * 64


def nmcli(*args):
    # No actual credentials are passed to nmcli or included in its argv/errors.
    result = subprocess.run(
        ["/usr/bin/nmcli", *args], capture_output=True, text=True,
        env={**os.environ, "LC_ALL": "C"}, timeout=30, check=True,
    )
    return result.stdout.strip()


def active_uuid():
    rows = nmcli("-t", "-f", "UUID,DEVICE", "connection", "show", "--active")
    matches = [line.split(":", 1)[0] for line in rows.splitlines()
               if line.endswith(":" + DEVICE)]
    if len(matches) != 1:
        raise ValueError(f"Expected one active connection on {DEVICE}")
    return str(uuid.UUID(matches[0]))


def property_value(profile, name):
    return nmcli("-g", name, "connection", "show", "uuid", profile)


def verify_development(profile):
    if (property_value(profile, "connection.type") not in ("802-11-wireless", "wifi")
            or property_value(profile, "802-11-wireless.mode") not in ("", "--", "infrastructure")):
        raise ValueError("Current link is not a Wi-Fi station profile")
    if property_value(profile, "connection.id") in NAMES.values():
        raise ValueError("Run provisioning from the original Development network")


def read_password(ssid, minimum):
    if not sys.stdin.isatty():
        raise ValueError("Use an interactive terminal for the Wi-Fi passphrase")
    password = getpass.getpass(f"Wi-Fi passphrase for {ssid}: ")
    if not minimum <= len(password) <= 63 or any(not 32 <= ord(ch) <= 126 for ch in password):
        raise ValueError(f"Use {minimum}–63 printable ASCII characters")
    if getpass.getpass("Repeat passphrase: ") != password:
        raise ValueError("Passphrases do not match")
    return password


def offline_profile(kind, ssid, password, profile):
    if kind not in NAMES:
        raise ValueError("Unknown profile")
    if not 1 <= len(ssid.encode("utf-8")) <= 32 or any(ord(ch) < 32 or ord(ch) == 127 for ch in ssid):
        raise ValueError("SSID must have 1–32 UTF-8 bytes and no control characters")
    if kind == "standalone" and (not 12 <= len(password) <= 63
                                 or any(not 32 <= ord(ch) <= 126 for ch in password)):
        raise ValueError("Use 12–63 printable ASCII characters")
    args = [
        "--offline", "connection", "add",
        "type", "wifi", "ifname", DEVICE, "con-name", NAMES[kind],
        "connection.uuid", profile, "connection.autoconnect", "no",
        "ssid", ssid, "wifi-sec.key-mgmt", "wpa-psk",
        "wifi-sec.proto", "rsn", "wifi-sec.pairwise", "ccmp",
        "wifi-sec.group", "ccmp", "wifi-sec.psk", PLACEHOLDER,
        "ipv6.method", "disabled",
    ]
    if kind == "standalone":
        args += ["wifi.mode", "ap", "wifi.band", "bg", "wifi.channel", "6",
                 "wifi.channel-width", "20", "wifi-sec.wps-method", "disabled",
                 "ipv4.method", "shared",
                 "ipv4.addresses", AP_ADDRESS, "ipv4.never-default", "yes"]
    else:
        args += ["wifi.mode", "infrastructure", "ipv4.method", "auto"]
    keyfile = nmcli(*args)
    config = configparser.ConfigParser(interpolation=None)
    config.read_string(keyfile)
    if (config["connection"].get("autoconnect") != "false"
            or config["connection"].get("uuid") != profile
            or config["wifi-security"].get("psk") != PLACEHOLDER
            or keyfile.splitlines().count("psk=" + PLACEHOLDER) != 1
            or (kind == "standalone" and config["wifi-security"].get("wps-method") != "1")):
        raise ValueError("Unexpected offline keyfile; not installing anything")
    if kind == "standalone":
        # NM may offer SAE with wpa-psk; a raw WPA2 PSK cannot supply its passphrase.
        # Preserve the actual password in the private GLib keyfile, not in argv.
        # Printable ASCII is enforced above; escape backslashes before spaces.
        psk = password.replace("\\", "\\\\").replace(" ", "\\s")
    else:
        # Preserve the existing Office WPA2 station provisioning contract.
        psk = hashlib.pbkdf2_hmac("sha1", password.encode("ascii"), ssid.encode("utf-8"), 4096, 32).hex()
    lines = keyfile.splitlines()
    lines[lines.index("psk=" + PLACEHOLDER)] = "psk=" + psk
    return "\n".join(lines) + "\n"


def atomic_write(path, contents, *, replace=False):
    # The temporary file is private from creation; never overwrite a profile.
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     prefix=".yorik-n03-", delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(contents)
            f.flush()
            os.fsync(f.fileno())
            if replace:
                os.replace(temp, path)
            else:
                os.link(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def provision(kind, ssid, development):
    path = PROFILE_DIR / (NAMES[kind] + ".nmconnection")
    names = nmcli("-t", "-f", "NAME", "connection", "show").splitlines()
    if path.exists() or path.is_symlink() or NAMES[kind] in names:
        raise ValueError(f"{NAMES[kind]} already exists; no overwrite")
    if ssid == property_value(development, "802-11-wireless.ssid"):
        raise ValueError("New profile must not use the Development SSID")
    profile = str(uuid.uuid4())
    data = offline_profile(kind, ssid, read_password(ssid, 12 if kind == "standalone" else 8), profile)
    if active_uuid() != development:
        raise ValueError("Development link changed; not installing profile")
    atomic_write(path, data)
    # Loading exactly one inactive profile does not activate or disconnect a device.
    nmcli("connection", "load", str(path))
    if (property_value(profile, "connection.autoconnect") != "no"
            or active_uuid() != development):
        raise ValueError("Unexpected state after load; stop and inspect before proceeding")
    return profile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--office", action="store_true",
                        help="add a private WPA2 Office profile after initial setup")
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise ValueError("Run locally with sudo")
    development = active_uuid()
    verify_development(development)
    if not MANIFEST.parent.is_dir():
        raise ValueError("Existing /etc/yorik-web deployment directory is required")
    if args.office:
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        if (manifest["interface"] != DEVICE or manifest["development"] != development
                or not manifest["standalone"] or manifest["office"] is not None):
            raise ValueError("Expected initial manifest and unchanged Development connection")
        ssid = input("Office SSID (private WPA2 network): ")
        if ssid == AP_SSID:
            raise ValueError("Office SSID must differ from Standalone")
        manifest["office"] = provision("office", ssid, development)
        atomic_write(MANIFEST, json.dumps(manifest, indent=2) + "\n", replace=True)
        print("Office profile prepared (inactive).")
    else:
        if MANIFEST.exists() or MANIFEST.is_symlink():
            raise ValueError("Profile manifest already exists; no overwrite")
        standalone = provision("standalone", AP_SSID, development)
        manifest = {"interface": DEVICE, "development": development,
                    "standalone": standalone, "office": None}
        atomic_write(MANIFEST, json.dumps(manifest, indent=2) + "\n")
        print("Development preserved; Standalone prepared (inactive); Office not configured.")
    print("No network switch performed. Do not activate profiles before N04/N05.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, subprocess.SubprocessError, configparser.Error) as exc:
        # Never dump keyfile contents, subprocess output, or credential-bearing values.
        if isinstance(exc, ValueError):
            print(f"Stopped: {exc}", file=sys.stderr)
        else:
            print(f"Stopped: {type(exc).__name__}; inspect inactive profiles before retrying.", file=sys.stderr)
        sys.exit(1)
