# Network Profiles — N03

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

## Initial provisioning on the Pi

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
