# Network Profiles — N03/N04

Owner-approved preparation only. Do not activate either new profile until N04
(TLS/addressing) and N05 (rollback, boot recovery and network isolation) are ready.
The current Development connection and Web HUD stay running.

| Profile | NetworkManager connection | Mode | IPv4 | Initial state |
|---|---|---|---|---|
| Development | Existing active station on wlan0 (UUID captured locally) | STA | Existing configuration | Unchanged |
| Standalone | yorik-standalone / YORIK-A | AP, 2.4 GHz, channel 6, 20 MHz | 192.168.10.1/24, DHCP | Inactive, autoconnect off |
| Office | yorik-office / locally supplied SSID | STA, private WPA2-Personal | DHCP | Unconfigured until provisioned; inactive |

Channel 6 is an initial choice, not a radio survey result. WPA2/RSN with CCMP
is used for the two new profiles. NetworkManager 1.52 on Debian 13 supports
the offline keyfile generation used here. Confirm regulatory domain and
non-overlapping subnets before activation. In particular,
`ipv4.method=shared` starts DHCP/DNS and **also enables forwarding/NAT**;
N05 must enforce isolation from LiDAR, camera links and any uplink before the
AP is activated. `never-default` does not provide that isolation.

## N03 — initial provisioning on the Pi

From the existing Development SSH connection, with the robot in Preview IDLE:

```bash
cd "$HOME/YouRick_A"
sudo python3 deployment/network/prepare_profiles.py
nmcli -f NAME,TYPE,DEVICE,AUTOCONNECT connection show
systemctl is-active yorik-web.service
```

Choose and repeat a strong local Wi-Fi passphrase (12–63 printable ASCII
characters) for YORIK-A when prompted. The passphrase is not a shell argument
and is not echoed; a derived WPA2 PSK is stored in the root-only NetworkManager
keyfile. It is an equivalent credential and must not be shared. No PIN
changes, package installation, service restart, or Frontend build involved.

The script uses nmcli offline validation, writes only the new profile with
autoconnect disabled, loads only that file, checks unchanged Development UUID,
and creates the root-only local manifest
`/etc/yorik-web/network-profiles.json` (interface and profile UUIDs, no credentials).
It refuses to overwrite an existing profile or manifest. Nothing reads this
manifest at runtime yet. Development stays under its existing configuration.

Expected: original Development connection remains on wlan0, Standalone has
DEVICE `--` and AUTOCONNECT `no`, systemd service remains active, existing
terminal HTTPS/WSS and Windows SSH continue to work. Office is null in the
manifest. Do not use `nmcli connection up` or change autoconnect.

## Optional Office preparation

When the actual approved private WPA2-Personal network is known, while still
connected to Development:

```bash
sudo python3 deployment/network/prepare_profiles.py --office
nmcli -f NAME,TYPE,DEVICE,AUTOCONNECT connection show
```

Enter its actual SSID and existing passphrase (8–63 printable ASCII characters)
locally. No office credentials or particular IP/subnet are assumed. WPA3-only,
enterprise or captive portal networks are outside this provisioner. N04/N05
must validate address/subnet and reachability before confirming Office.
The original and Standalone profiles are not modified.

If a provision attempt stops after file creation, leave the inactive profile
untouched and inspect the exact state before continuing. Do not delete the
Development connection, change routes, restart NetworkManager or attempt
activation as a troubleshooting step. No secret/keyfile dumps in chat or Git.

References: [nmcli 1.52](https://networkmanager.dev/docs/api/1.52.0/nmcli.html),
[Wi-Fi settings 1.52](https://networkmanager.dev/docs/api/1.52.0/settings-802-11-wireless.html),
[IPv4 settings 1.52](https://networkmanager.dev/docs/api/1.52.0/settings-ipv4.html).


## N04 — TLS and exact endpoint resolution

N03 owner target output confirmed the original Development profile active and
`yorik-standalone` loaded, inactive, autoconnect off. The existing CA and server
key remain authoritative. Extend only the server leaf to the actual Development
IPv4 and 192.168.10.1 (Standalone). Office is not yet provisioned/qualified;
its actual address must be covered by the same trusted CA before activation.

From the Development SSH session, with Preview IDLE, as the normal PKI owner
(not sudo):

```bash
cd "$HOME/YouRick_A"
python3 deployment/network/prepare_tls.py --development-ip 192.168.178.88 --install
openssl x509 -in "$HOME/.local/share/yorik-pki/server.pem" -noout -ext subjectAltName
sudo python3 deployment/network/resolve_endpoint.py \
  --certificate "$HOME/.local/share/yorik-pki/server.pem" \
  --ca "$HOME/.local/share/yorik-pki/ca.pem"
```

The TLS helper requires the existing CA PEM/private key (default PKI/ca.pem and
PKI/ca.key; use `--ca` / `--ca-key` for their actual existing paths). If the CA
private key is not available on the Pi, stop and use the CA's existing signing
host; do not generate a replacement CA or copy/disclose a private key merely
to satisfy this script. The old leaf must validate for the active Development
IP and existing key. It issues a 180-day leaf with serverAuth and both IP SANs,
checks both against the existing CA, checks the server key, and retains the
original as `server.pre-n04.pem` before atomic replacement. No CA or server key
changes, no network commands altering link state. Do not rerun with an existing
candidate/backup. Without `--install` the utility only creates a verified
`server-n04.pem` candidate; the normal target procedure above uses install directly.

The resolver reads the local mapped active UUID and actual single non-ambiguous
RFC1918 IPv4/prefix on wlan0, verifies TLS for that IP, and rechecks the link.
It emits the exact existing Preview host/origin/network triplet for use by
N05. It does not write preview.env, restart the service, choose a profile or
bind an arbitrary interface; unknown UUID, unknown Office, unexpected AP
address, invalid certificate, ambiguous addresses and link changes fail closed.
Keep the current systemd unit and environment. The N05 transaction must apply
the resolved triplet together with rollback; no runtime automatic switching yet.

For target acceptance, the Development resolution must match the existing
settings:

```bash
sudo grep -E '^YORIK_PREVIEW_(HOST|ORIGIN|NETWORK)=' /etc/yorik-web/preview.env
sudo systemctl restart yorik-web.service
systemctl is-active yorik-web.service
```

Restart only if the SANs and resolver match and Preview is IDLE; a fresh login
may be required. Confirm current iPad HTTPS and both State/Control WSS without
TLS warnings. No Frontend build needed. If the certificate change causes a
problem, restore just the old leaf as the PKI owner during Preview IDLE, then
restart the service:

```bash
PKI="$HOME/.local/share/yorik-pki"
install -m 600 "$PKI/server.pre-n04.pem" "$PKI/server.restore.pem" && \
  mv -f "$PKI/server.restore.pem" "$PKI/server.pem" && \
  sudo systemctl restart yorik-web.service
```

No Wi-Fi switch in N04. Actual Standalone/Office HTTPS and network isolation
require N05 and target testing. References: [OpenSSL x509](https://docs.openssl.org/master/man1/openssl-x509/),
[OpenSSL verify](https://docs.openssl.org/master/man1/openssl-verify/).

### Existing CA held on Windows — actual target path

The target CA private key was correctly absent on Pi. The existing CA and
original YORIK-A server certificate are available in the Windows certificate
store. Use their verified thumbprints/identities locally (do not commit keys
or local thumbprints). Use .NET CertificateRequest with the original server
RSA public key, SHA-256/PKCS#1 CA signing, basicConstraints CA=false,
serverAuth EKU, both IPv4 SANs, 180-day validity and a random serial. Export
only the public DER leaf and transfer as PKI/server-n04.cer. This preserves
server.key and the established trusted CA. Never export the CA private key.

On Pi, as PKI owner, convert DER to PEM, verify both IP identities under the
existing CA and compare the candidate public key to the current server.key.
Only after all checks pass, preserve the old leaf (server.pre-n04.pem) and
atomically replace server.pem with the verified candidate at mode 0600.
Restart only the existing HUD service during Preview IDLE and confirm normal
HTTPS/WSS. The actual owner reported apparently normal operation; individual
final command outputs not provided. No new CA, private-key transfer or Wi-Fi
switch performed. Standalone handshake still requires N05.
