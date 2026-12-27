# Network Profiles — N03/N04/N05

**Current status (24 Dec 2026):** Development/Standalone switching, manual terminal connection, Developer confirmation and 300 s countdown accepted by owner. Office optional/unprovisioned. See [current checkpoint](../../web/Developing.md). Existing code and installed root runtime are authoritative. Sections N03–N05 describe fresh installation and historical gates; do not rerun them on the accepted target. Any 120 s reference records the superseded initial window; current deadline/timer is 300 s. Cold boot, Recovery AP and routed packet qualification remain open.

| Profile | NetworkManager connection | Mode | IPv4 | Initial state |
|---|---|---|---|---|
| Development | Existing active station on wlan0 (UUID captured locally) | STA | Existing configuration | Unchanged |
| Standalone | yorik-standalone / YORIK-A | AP, 2.4 GHz, channel 6, 20 MHz | 192.168.10.1/24, DHCP | Inactive, autoconnect off |
| Office | yorik-office / locally supplied SSID | STA, private WPA2-Personal | DHCP | Unconfigured until provisioned; inactive |

Channel 6 is an initial choice, not a radio survey result. Both new profiles use
wpa-psk, RSN and CCMP. Standalone permits NetworkManager's default PMF and
WPA2/WPA3 transition behavior; WPS is explicitly disabled. Office is unchanged.
NetworkManager 1.52 on Debian 13 supports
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
and is not echoed; the original Standalone passphrase is stored in the root-only
NetworkManager keyfile (0600), escaped for the GLib parser. It is never passed
as a command argument or printed. Office retains its derived WPA2 PSK. Both
are secrets and must not be shared. No PIN
changes, package installation, service restart, or Frontend build involved.

The script uses nmcli offline validation, writes only the new profile with
autoconnect disabled, loads only that file, checks unchanged Development UUID,
and creates the root-only local manifest
`/etc/yorik-web/network-profiles.json` (interface and profile UUIDs, no credentials).
It refuses to overwrite an existing profile or manifest. The N05 runtime uses
this manifest to resolve fixed profile UUIDs. Development stays under its existing configuration.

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

## N05.A — Operator network routed isolation

Target inventory confirmed nft available at /usr/sbin/nft, no tables listed,
IPv4 forwarding initially 0 and yorik-web.service enabled. NM shared IPv4 AP
will enable forwarding; do not rely on the current sysctl or never-default.
Use one dedicated inet table for IPv4/IPv6 with a forward base chain at
priority -10, drop and count traffic entering or leaving wlan0. No INPUT,
OUTPUT, NAT, sysctl, global ruleset or interface changes. This prevents routed
operator access to internal links/uplinks; locally terminated SSH, HTTPS/WSS,
DHCP and DNS remain outside these two rules. It is not a general host firewall
or layer-2/client isolation. No operator bridge, software/hardware flow
offload bypass or unreviewed ruleset reload; N05.B must check interface/route
separation and verify the actual table before activation. N05.C must check the
guard before boot recovery AP activation. The existing HUD/app stays unchanged.

Install from Development SSH while Preview IDLE. Check syntax before any
deployment; do not proceed if this check fails.

```bash
cd "$HOME/YouRick_A"
sudo nft --check --file deployment/network/operator-isolation.nft &&
sudo install -o root -g root -m 0644 deployment/network/operator-isolation.nft /etc/yorik-web/operator-isolation.nft &&
sudo install -o root -g root -m 0644 deployment/systemd/yorik-operator-isolation.service /etc/systemd/system/yorik-operator-isolation.service &&
sudo systemd-analyze verify /etc/systemd/system/yorik-operator-isolation.service &&
sudo systemctl daemon-reload &&
sudo systemctl enable --now yorik-operator-isolation.service
```

The root-owned unit applies only its named table atomically, is ordered after
nftables.service and before NetworkManager/HUD when queued at boot; it has no
ExecStop removal. Do not edit global nftables configuration or enable/reload
nftables.service just for this. A failed isolation unit does not intentionally
block access to the existing Development network; future switch/boot recovery
must explicitly refuse activation unless guard is verified (active systemd
unit alone is insufficient). No reboot or HUD restart is requested in N05.A.

```bash
sudo python3 deployment/network/verify_isolation.py
sudo nft list table inet yorik_operator_isolation
systemctl is-active yorik-operator-isolation.service yorik-web.service
systemctl is-enabled yorik-operator-isolation.service
nmcli -f NAME,TYPE,DEVICE,AUTOCONNECT connection show
```

Expect exact live guard verified, two drop rules with counters, both services
active, isolation enabled, Development still on wlan0 and Standalone inactive.
Confirm existing terminal and SSH remain functional. Packet-level forwarding
test and actual cold boot remain pending; live rules inspection is not proof of
traffic performance. Do not activate Standalone before N05.B/C rollback and
boot recovery gates. References: [Debian nftables](https://manpages.debian.org/trixie/nftables/nft.8.en.html),
[atomic replacement](https://wiki.nftables.org/wiki-nftables/index.php/Atomic_rule_replacement).

## N05.B — Transaction and independent rollback (historical preparation)

Owner target output verified the N05.A live table, both drop rules, zero
counters, active guard/HUD services and enabled guard. This proves loaded
policy, not packet-level isolation or cold boot.

The root-local transaction kernel is separate from Web Backend. It accepts
only the provisioned profile UUIDs, checks the live nft guard, profile
properties, no operator bridge/overlapping IPv4 addresses/routes or flowtables,
and resolves the exact N04 HTTPS endpoint. It reads the public Preview
`/api/v1/info` over verified TLS (no proxy, same Boot ID, DEVELOPMENT,
hardware_dispatch false). This is a local service check, not terminal
authentication, operational readiness or control authority.

One exclusive file lock serializes mutation. Private atomic durable state in
`/var/lib/yorik-network/state.json` contains last confirmed profile and one
pending transaction (ID, boot ID, monotonic deadline, source/target UUIDs,
previous complete EnvironmentFile, phase). State directory 0700, files 0600;
never dump the journal, which may contain local settings. Verify existing
`preview.env` matches current endpoint before switching, preserve all other
settings/line endings, refuse duplicate keys or ambiguous/unsupported quoted
or multiline env syntax. Save journal before arming watchdog; no link/HUD
mutation if timer fails to arm. Stop old HUD, activate fixed NM UUID on wlan0,
resolve/verify target, atomically update only HOST/ORIGIN/NETWORK, start HUD,
verify local health and recheck target/environment. New profile remains
unconfirmed until matching transaction ID is confirmed before deadline.

The prepared systemd units are root-only fixed workers (switch 100 s,
confirm 30 s, rollback 180 s) using root-installed code under
`/usr/local/libexec/yorik-network`, not the editable Git working tree.
The dedicated one-shot timer starts before link change, independently of
Backend/SSH, deadline 300 s; date/time changes do not renew it.
Worker failure requests immediate rollback; if scheduling fails or worker is
killed, the already-armed timer remains. Watchdog waits for the bounded worker
lock; stale/early timer delivery is a no-op. Rollback restores the previous UUID
and saved environment with revalidated IPv4/Origin/subnet, then restarts and
checks HUD. If guard disappeared, it attempts reloading the existing guard;
if that cannot be restored, disconnect known Standalone AP rather than allow
unisolated forwarding. If rollback cannot complete, retain rollback_failed
journal; N05.C must handle Recovery AP/boot recovery, including interrupted
transactions, without evicting last confirmed profile. Deadline is time to
start rollback, not a guarantee of reconnect in exactly 300 seconds.
One systemd watchdog owns the complete rollback; no competing NM checkpoint
timer. No arbitrary commands, new dependencies or web privilege grant.

### N05.B target read-only check only

The production mutation entrypoint is deliberately gated until N05.C.
Do NOT install/start switch or timer units, set activation gate, call
`nmcli up`, change autoconnect or test a live switch at N05.B.

```bash
cd "$HOME/YouRick_A"
sudo python3 -B deployment/network/network_transaction.py check
systemctl is-active yorik-web.service yorik-operator-isolation.service
nmcli -f NAME,TYPE,DEVICE,AUTOCONNECT connection show
```

Expected: exact Development endpoint JSON, both services active, Development
still connected, Standalone inactive. No journal written or network/HUD change.
If the check fails, stop and inspect the specific constraint, not the secrets.
N05.C integrates and installs boot recovery plus root-owned units before first
real rollback test. N06/N07 will authorize transaction actions via Developer;
N05.B does not expose a Web endpoint or grant privileges to yorik-web.

Reference: [systemd timer](https://www.freedesktop.org/software/systemd/man/latest/systemd.timer.html),
[NetworkManager 1.52 nmcli](https://networkmanager.dev/docs/api/1.52.0/nmcli.html).


## N05.C — Boot recovery and guarded runtime installation

N05.B target check initially failed on Python 3.13 strict TLS: curl succeeded,
but the leaf lacked Authority Key Identifier. The original leaf passed strict
verification. Reissue using the same CA and server public key, preserving all
original extensions except SAN (replace with both planned IP addresses).
Keep CA private key on its established host; transfer only the leaf. Verify
the resulting chain with `openssl verify -x509_strict -purpose sslserver`
for both IP SANs before installation. Owner reported successful subsequent
transaction check. Resolver and health now require strict X.509 validation;
local issuance includes SKI and AKI. Never disable verification.

The boot owner runs before HUD, restores the confirmed profile and resolves
its actual endpoint, or activates a guarded temporary Standalone Recovery AP
if the confirmed profile is unavailable. An interrupted transaction is not
committed on reboot. Recovery uses its own state identity without replacing
the last confirmed preference; explicit confirmation is needed to promote
it. Both candidates failing leaves the journal intact and blocks HUD.
Runtime rollback tries the previous source then one guarded AP fallback;
the current 300-second rollback trigger supersedes the original 120 seconds, with a 240-second worker
bound to allow recovery. The boot unit does not start HUD itself. Startup
health is checked by HUD/terminal following boot; boot owner verifies
endpoint, TLS material, guard and environment before releasing the HUD
dependency.

### Install on the currently working Development profile

N05.C supersedes the earlier N05.B installation prohibition. Do not manually
activate profiles. Install from the verified checkout, as root:

```bash
cd "$HOME/YouRick_A" &&
sudo bash deployment/network/install_runtime.sh
```

The installer validates the existing live HUD and AP prerequisites, refuses
a pending transaction or differing pre-existing managed files, installs
root-owned code and units, initializes the boot owner while HUD is active,
then attaches its required dependency and enables boot recovery. The existing
HUD unit, maintenance drop-ins, service settings and active connection are
preserved. There is no network activation, HUD restart or reboot in this
installation. If any step fails, stop and inspect the output; do not activate
a profile manually.

```bash
systemctl is-active yorik-network-boot.service yorik-web.service yorik-operator-isolation.service
systemctl is-enabled yorik-network-boot.service
sudo python3 -E -B /usr/local/libexec/yorik-network/network_transaction.py status
nmcli -f NAME,TYPE,DEVICE,AUTOCONNECT connection show
```

Expect all three active, boot owner enabled, confirmed Development, recovery
null, pending null, Development connected and Standalone inactive. Check
current terminal and Windows SSH remain usable. Do not reboot or switch before
this gate is accepted.

### First live test (after installation acceptance)

With the Pi isolated from physical control, retain Windows on its Internet
network and have the tablet available for direct Standalone access. Use only
the root-local bounded switch unit, not raw nmcli. First intentionally do
not confirm the switch: verify the independent timer returns the previous
Development profile and exact HTTPS HUD environment after the 300-second
window plus restoration time. Verify SSH/HUD and redacted journal after
return. Subsequent separate tests cover explicit confirmation, cold boot,
interrupted transaction and Recovery AP. No Developer API or UI control
until N06/N07. Live Standalone switch and unconfirmed rollback were verified
in N05.D. Confirmed switch, cold boot, Recovery AP and packet-level isolation
remain pending.

## N05.D.1 — Standalone provisioning compatibility

The owner reported successful Windows and iPad direct Wi-Fi after disabling
WPS and changing the password through nmtui. The original password matched
its derived PSK; the cause was not isolated because the password and storage
representation changed together. Target read-only check verified wpa-psk,
RSN, CCMP, default PMF, WPS disabled, Development HTTPS and no pending/recovery.

New Standalone provisioning now explicitly disables WPS and stores the original
12–63 printable ASCII passphrase, escaped as a GLib keyfile string, in the
private system profile. NetworkManager can use it for SAE as well as PSK;
PMF, channel, addressing, isolation and Office provisioning remain unchanged.
See [GLib key files](https://docs.gtk.org/glib/struct.KeyFile.html). The private
file is atomically installed without overwriting existing profiles. No actual
credential is passed in command arguments or recorded in logs or Git.

Existing working profiles must NOT be recreated. Synchronizing this commit
alone is sufficient; do not rerun prepare_profiles or install_runtime, restart
NetworkManager/HUD or modify the root-installed runtime. Existing runtime imports
only unchanged profile lookup helpers. First live target acceptance of a newly
provisioned Standalone profile is not yet performed; 79 network tests and 100
actual GLib string round-trips passed in the executor (no native nmcli available).

## N06/N07 — Developer Console network profiles

On the existing working Development installation only, from the Pi shell:

```bash
cd ~/YouRick_A &&
git pull --ff-only origin main &&
(cd web/frontend && npm run build) &&
sudo bash deployment/network/install_ui.sh &&
sudo systemctl restart yorik-web.service
```

The UI installer preflights the existing confirmed profile, installs only the
status publisher, systemd drop-ins and exact polkit unit-start policy. It does
not rerun provisioning, install_runtime, or change the current connection.
The existing independent timer and durable journal remain authoritative.
Do not install while a transaction or temporary recovery is active.

Open Developer Console → Configuration → Network Profile. Verify Development
is active and confirmed; Office is unavailable until configured. Select
Standalone, Apply, manually join YORIK-A Wi-Fi, open
https://192.168.10.1:8000, authenticate as Developer and confirm from the same
panel before the 300 s deadline. Verify Standalone is active and confirmed.
Return to Development using the same workflow and the existing development
Wi-Fi and HUD address. Windows may stay on its internet-connected development
network while the tablet tests the robot AP. A lost HTTP response is not a
successful switch or confirmation; follow the transaction status, never
automatically repeat the request. Without timely confirmation, the existing
independent rollback restores the previous profile.

Owner consolidated the remaining confirmed-switch test into this UI acceptance.
Existing verified rollback and client association are not a separate gate.
Cold boot, recovery AP qualification and full routed packet isolation remain
deferred. Physical control remains disabled.

### N06/N07 confirmation window update (migration from historical 120 s only)

Owner reported the expected unconfirmed rollback after both terminals joined
Standalone; no confirmation was submitted. The approved window is now **300 s**
from transaction creation, including link transition, replacing 120 s.
For an already installed N06/N07 system with no pending transaction or recovery,
update the installed root runtime and timer together:

```bash
cd ~/YouRick_A &&
git pull --ff-only origin main &&
(cd web/frontend && npm run build) &&
sudo bash deployment/network/update_window.sh
```

The updater accepts only the expected old or new runtime and timer, holds the
transaction lock, refuses active recovery/timer, installs the longer watchdog
before the new journal deadline, reloads systemd and restarts the HUD. It does
not change profiles, TLS or credentials. After choosing the new network and
reauthenticating as Developer, return to Configuration and explicitly select
Confirm Network Profile. Both Active and Confirmed must show the new profile.

The Configuration panel keeps Apply and Confirm in the same fixed action row.
The rollback clock is server-derived (MM:SS), unavailable when no transaction
status can be verified; Confirm is highlighted only while an eligible transaction
is pending. If status is unavailable or the button remains disabled after target
reconnection, inspect switch/confirm/rollback worker and HUD journals rather
than bypassing confirmation.

## TD-05 — SCH maintenance admission (Command Registry 7)

Supersedes historical direct Web unit admission and read-only cutover. Developer
with current Control Ownership may request Apply/Confirm only through SCH,
with current root status revision, IDLE program, settled Storage and no unsettled
operations. SCH starts one of the existing fixed root units asynchronously.
Its acknowledgement is admission, not a confirmed network change. The root
journal and independent 300 s rollback remain authoritative. The Polkit rule
permits only SCH, not Web, to start the exact switch/confirm workers. No new
service or Data ID. A boot-scoped private SCH marker fences ordinary admissions
until root status establishes a settled revision; protection stays independent.
If admission is uncertain, inspect the root journal and SCH/worker logs; do
not repeat a request automatically or clear a fence blindly.

Release requires the coordinated Registry 7 exchange, actual Polkit scope check
(no network request), then owner-attended switch to Standalone, re-login as
Developer (Take Control if needed), confirm, verify active and confirmed profile,
then return to Development and confirm. Existing root publisher timing remains
unchanged; intermediate TRANSITION visibility must still be verified. No full
TD-05 PASS until the physical acceptance is supplied.


## N06 — Fixed operator hostname (limited target acceptance)

Owner confirmed Development → Standalone switching and explicit confirmation after
re-acquiring Developer Control Ownership. The network transaction, independent
300 s rollback, SCH-only worker permission, numeric EnvironmentFile endpoint and
SDH source remain unchanged. The owner target reported Avahi 0.8 already active,
the two existing IP SANs, CA key absent on Pi, and an idle confirmed Development
profile. The earlier reminder-only Web build succeeded but its baseline check
refused installation.

The new operator address is `https://yorik-a.local:8000`. Avahi announces it on
wlan0 only, IPv4 only; the OS hostname and NetworkManager profiles are unchanged.
Web admits exactly the configured numeric Host or the fixed operational DNS
Host, with strictly matching Origin for each POST and both WebSockets; the
preview video gateway uses the same host-specific origin check. No wildcard,
additional Web authority, change to session/role/lease policy, or DNS polling
is introduced. Numeric addresses remain a verified fallback. Office remains
unprovisioned and must still satisfy existing subnet and IP certificate
qualification before activation; a foreign network blocking multicast may require
the numeric fallback.

Use the existing CA on its Windows signing host (`sign_hostname.ps1`) to issue
a leaf with the existing server public key, DNS and both qualified IP SANs.
The Pi verifies the candidate against the installed CA and server key before
stopping Web. `deployment/sch/update_hostname.py` exchanges the verified Web
release, leaf and Avahi settings during an idle network transaction, preserves
all unrelated services, checks the numeric endpoint and local mDNS/TLS/session
health, and retains the old release for explicit rollback. No CA or PIN change.
Owner reported YORIK_HOSTNAME_READY and endpoint access from phone and iPad. On Windows, 27 December: `ping -4 -n 1 yorik-a.local` and `Test-NetConnection yorik-a.local -Port 8000` failed name resolution; numeric `192.168.178.88:8000` TCP succeeded from `192.168.178.22` on Wi-Fi. This is a Windows/LAN resolution observation, not evidence of a Firefox TLS failure. Exact mDNS cause unconfirmed. Keep numeric fallback, do not hardcode a fixed hosts entry or weaken TLS/firewall. Windows mDNS diagnosis, cross-profile alias/rollback and reconnect remain TD-24 qualification.
