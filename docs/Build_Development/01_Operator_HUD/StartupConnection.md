# D02.B.03 · HUD-00 Startup & Connection

[Русский](StartupConnection.ru.md) · [Application Shell](ApplicationShell.md) · [§20C](../../en/20C_Startup_Connection.md) · [Progress](Developing.md)

19 Dec 2026 · 01–09 approved. Implementation pending. G1–G3 NOT TESTED. Dimensions and timings are initial targets.

Owner refinement, 21 Dec 2026: HUD-00 interaction is limited to Login/Logout and minimum connection status. Owner clarification, 23 Dec 2026: add a fixed Retry Connection button immediately left of Login / Logout in the footer, disabled until needed (see §04). Remove direct Connection Settings and working-screen shortcuts; the placement of future profile provisioning/settings is open. Successful authorized entry opens HUD-01 automatically. This supersedes earlier HUD-00 settings controls; all operational authentication/synchronization and secure provisioning requirements remain.

## 01 · Layout and identity

One landscape screen. Use [B.01](DesignSystem.md) anchors and touch limits. Preserve artwork proportions on wide terminals. Keep the centre clear between two columns of subsystem icons. Icons work independently of the illustration. Detailed status rules belong to B.03.03.

| Area | Reference Y at 800 × 600 | Content |
|---|---|---|
| A | 24–106 | YORIK (40 px Bold), BLADE INSPECTION SYSTEM (12 px Medium) |
| B | 110–390 | Robot with subsystem icons on both sides |
| C | 398–438 | Selected robot, e.g. YORIK-A · 001 |
| D | 444–544 | Link icon (36–40 px), phase (18 px), explanation (14 px), indeterminate activity |
| E | 544–600 | Local HUD version left, Retry Connection / Login / Logout right |

Platform, Configuration and Unit Number are separate fields. Numbering is per configuration. Keep the selected identity while offline. Open Add Robot if no profiles exist and a selector icon for multiple registered robots. Switch explicitly. Use centred dialogs for selection, connection settings, role, password and error details. Accommodate the keyboard and pause decorative effects during dialogs.

A valid remembered Operator session can proceed without input. CONNECTED requires authentication and fresh synchronization. Hardware readiness and motion permission remain separate. Follow B.02 for entry and recovery. No tray, video or motion controls here. Keep link loss and unconfirmed stop visible during recovery.

## 02 · Photo-based Layered SVG

Use a local photo of the assembled robot per configuration, with optional CAD details. A complete CAD assembly and 3D engine are unnecessary. Fixed front three-quarter view, about 30–40° off axis and 20–30° above. Static SRV Scarab is a temporary mock-up reference only. Keep status graphics independent.

Layer the dark background and faint grid, ambient glow, shadow, cutout, component masks, effects and icons. Use subtle lens, light and contour highlights or a stylized LiDAR pulse only with confirmed current readiness. These cues never operate equipment or prove output. Keep wheels, PTZ and viewpoint stationary.

- Local launch · Fade in over 400 ms. Hardware starts UNKNOWN.
- Waiting · 4 s ambient pulse and link activity only.
- Initialization · Show current states immediately. Allow 300–400 ms highlight transitions for newly ready components. Never stage or replay discovery.
- Connected · Preserve individual statuses during the 200 ms crossfade. Never delay entry for artwork.

Use static artwork for Reduced Motion, load or animation failure. Fall back to the local logo if the image fails. Stop effects on exit. Keep status indications available throughout.

### Final robot photo session

**OPEN — execute at project completion after final assembly.** Lock the tripod, robot position, framing, focus, exposure and white balance for aligned layers. Capture the following from the same viewpoint.

- [ ] Robot fully powered off.
- [ ] MID alone, then FAR alone.
- [ ] Each inspection zone separately (eight exposures, zones 1–8).
- [ ] All lighting on together.
- [ ] Repeat inspection lighting at several CCT settings. Record zone and CCT per shot.

Keep originals. Replace the temporary image with the actual robot. Check alignment of masks, reflections and light spill against the base image and check the static fallback. This photo session is independent of HUD startup.

## 03 · Hardware initialization visualization

Display only. No touch targets, popups or acknowledgements on subsystem icons. Keep interaction on HUD-00 limited to connection, authentication and necessary recovery. Device details and events are available after entry in [System Status](../../en/20B_System_Status.md).

| Left · Platform | Right · Inspection |
|---|---|
| Power · YBMS, batteries, supply | Inspection Cameras · CAM01–04 |
| Computing · Pi 5, core services | Navigation Camera · CAM05, zoom, PTZ |
| Storage · NVMe, filesystem, write availability | Lighting · eight CCT zones, MID, FAR |
| Communication · network and internal links | LiDAR · Livox Mid-360L |
| Motion · DJI controller, CAN, drives | Navigation · IMU, odometry, localization |

Group ESP32 and Pi Zero nodes by function. Each column has five 48 px slots with 10 px gaps, 36 px icons and 16 px lower-right badges. No permanent labels.

- UNKNOWN grey question mark, INITIALIZING cyan rotating segment, READY green check, DEGRADED yellow exclamation, FAULT red cross, OFFLINE grey broken link, STALE grey clock. Hide groups outside the configured profile. Keep missing expected devices visible. Mark TEST separately in violet.
- Show confirmed ready count over configured total where useful (e.g. 3/4 cameras). Use a check when all are ready. Keep reported severity independent of counts. Unknown availability never implies zero.
- On successful synchronization automatically open HUD-01 for the first controlling Operator. Carry warnings and critical messages forward immediately. No wait for all devices and no extra confirmation. Preserve backend restrictions and B.02 recovery rules.

Preview, 23 December 2026: equipment outlines use informational cyan (#22D3EE); a green check (#4ADE80) denotes the confirmed implemented Preview function only, not full subsystem READY or permission. Selected controls retain blue (#60A5FA). Computing — Backend response and fresh uptime/RAM when available; Communication — confirmed HTTPS/WSS and synchronization, no inference about internal buses or RSSI; Storage — coherent current LIVE root capacity, not SSD health or inspection write readiness. After authentication, each State stream obtains the first Snapshot or explicit source-unavailable result from every authorized periodic group in the confirmed Registry, in addition to the static fixture. Newly registered subsystem groups automatically participate; no hard-coded subsystem list in bootstrap. Show admitted records while synchronizing. No waiting for physical readiness or artwork; entry follows baseline resolution. Unneeded periodic subscriptions are released after synchronization, ongoing demand remains screen/consumer driven. Before authentication, the existing HTTPS Session GET may expose only the coarse Storage availability flag (true/false/null), derived from the same current validated LIVE root capacity sample; no numeric telemetry is exposed. After authentication use only admitted WSS records. Loss of the session response clears the public indication; seven unimplemented groups remain UNKNOWN. No safety or authority change.

## 04 · Startup sequence and states

Record actual phases. Show the current phase without delaying startup to display short steps. Surface errors and required input immediately.

| State | Text | Action |
|---|---|---|
| LOCAL_INIT | Starting YORIK | Load local shell, preferences and target. Check credential availability. |
| WAITING | Waiting for robot | Wait for the selected endpoint. Keep unconfirmed hardware UNKNOWN. |
| CONNECTING | Establishing connection | Establish secure transport and verify target identity. |
| AUTHENTICATING | Authenticating | Validate credentials with Backend and check role and control availability. |
| CHECKING | Checking compatibility | Check versions, schemas, capabilities and active layout. |
| SYNCHRONIZING | Synchronizing systems | Obtain Boot ID, fresh snapshot, warnings and restrictions. Establish subscriptions and confirm role and lease status. |
| CONNECTED | Connection established | Enter automatically according to role and startup context. |

Additional states · NO_TARGET (Select robot), AUTH_REQUIRED (Authentication required), INCOMPATIBLE (Software version mismatch), ERROR (Connection failed), RECOVERING (Restoring connection). AUTH_REQUIRED indicates that user input is needed. See B.03.06 for access rules.

While initially unreachable, retry at B.02 intervals for at most 60 s. For the first 10 s show “Searching for” with the selected identity, then “Robot unavailable · Retrying”. At 60 s stop automatic attempts, show “Check robot power and Wi-Fi” once and enable the fixed Retry Connection button when no previous attempt is active. The button starts a new full 60 s cycle and becomes disabled again. Never infer Pi boot progress. Follow B.02 recovery after operational interruption.

## 05 · Robot selection and connection

Manual Entry is the sole registration method. No QR scanning or automatic discovery. Store Platform, Configuration, Unit Number, display name, connection address, credential status and last connection locally. Protect credentials separately per robot. With no profiles open Add Robot. With one connect automatically. With several use the last selected robot and require explicit switching. Never fail over to another robot.

Connection Settings · Select Robot, Add Robot, Edit Connection, Forget Credentials, Remove Robot, Retry Connection. Removing a local profile leaves robot data intact.

After synchronization an Observer enters HUD-02 with live video, telemetry and sensor readings only. Hide robot controls. At three Observers, show “Observer limit reached” to the next viewer with Retry and Developer Login. Use the separate Developer slot and PIN. Never evict clients or transfer control on login.

## 06 · Authentication and access

Normal HUD-00 sign-in offers Operator (default) and Observer. Show Password and Remember this device only for Operator. AUTH_REQUIRED appears when input is needed, including a missing or revoked Operator token. Validate remembered credentials per robot. Recheck authority after restart.

- **Operator** · One exclusive Control Lease. The first synchronized authorized Operator acquires it. When occupied, new clients enter as Observer within the session limit. No automatic promotion. Request Control requires explicit Operator authorization.
- **Observer** · Always enabled, with no HUD password or disable switch. At most three concurrent Observer sessions per robot. Backend enforces a fixed read-only allowlist of live camera feeds, telemetry and sensor readings. No archive, saved media, export, settings changes, ACK or robot commands. Local navigation and access requests remain available.
- **Developer** · One active session per robot. Operator or Observer can enter through locked Developer Console in Navigation Drawer with a separate six-digit PIN per session. Never remember elevation. Recover invalid source builds through protected local service access. Developer access alone never transfers control. Apply B.02 and §20C takeover rules.

Show the confirmed OBSERVER / INSPECTOR / DEVELOPER left of the menu where present; Inspector is the Operator UI name. Console remains visible in locked or unlocked state. G1/G2 cover login, token rejection, concurrent admission, access restrictions, role display and lease separation. Validate Observer load in G3. All pending.

G2 · Verify fourth Observer rejection, separate Developer admission and no eviction. G3 · Validate up to five concurrent sessions (1 Operator, 3 Observers, 1 Developer). NOT TESTED.

## 07 · Initialization and synchronization

Require secure transport, matching robot identity, authenticated session, confirmed role, compatibility, Boot ID, capability profile, fresh snapshot, explicit safety status, known lease status, mandatory subscriptions and a valid working layout. An explicit UNKNOWN safety status permits viewing only where authorized. It cannot grant motion. A missing safety status is incomplete synchronization. Lease status can confirm that this client has no control.

Backend filters the snapshot by role. Include permitted identity, uptime, versions, access and restrictions, hardware states, E-STOP and inhibits, mission and recovery context, motion mode, speed and standstill confirmation, power, storage and write availability, active events, configuration and layout revisions. Exclude history, photos and archive.

Show confirmed states as received. Do not wait for CAM01–05, lighting, LiDAR, IMU, localization, drives, YBMS, inspection storage, video or extended diagnostics to finish starting. Backend and SSM restrictions remain in force. If already initialized, show current states together without replay.

First controlling Operator → HUD-01. Observer → read-only HUD-02. Developer elevation from Observer preserves the view. After resync restore only a permitted context. Offer explicit recovery for unfinished inspections. Never resume motion or inspection automatically. Invalid build → control inhibited; protected redeployment.

Initial G1 timing targets from connection establishment, excluding the wait for the robot. Show normal progress for 3 s, identify the pending component from 3 s, warn from 10 s and report synchronization failure at 30 s. Apply B.02.09 to read-only initialization retries. NOT TESTED.

## 08 · Errors and recovery

HUD-00 area D shows the cause, next action, retry timing when applicable and available controls. Keep technical information in Details.

| Failure | Response |
|---|---|
| Connection | Retry automatically per 04. Keep only one attempt active. |
| Authentication | Request fresh credentials for an invalid token or incorrect password. |
| Compatibility | Explain required update and block incompatible entry. |
| Synchronization | Retry read-only initialization once automatically, then offer Retry. |
| Configuration | Use protected source-build recovery. |
| Local application | Reload local resources or restart the shell if needed. |
| Capacity | Apply 05 without evicting clients. |
| Identity | Show expected and detected IDs. Block entry and credential submission to a different robot. Offer Retry, Select Robot and Connection Settings. Never rebind automatically. |
| Security | Block connection until trust is restored. No certificate bypass. |

**Hybrid recovery during operation**

- Degraded or intermittent link · Keep the active view. Use existing link icon, events and video adaptation. Use §11 link assessment. Weak RSSI or a single video interruption alone does not establish total link loss.
- Confirmed link loss · Use existing alerts and an overlay on the current view. “Connection lost. Move closer or restore line of sight. Reconnecting…” Show elapsed outage, preserve critical alerts and last position, mark retained video FROZEN and old readings STALE. Allow time to improve the link while retrying automatically indefinitely (5 s delays after the first 60 s); manual Retry after 60 s can expedite the next attempt when idle. No forced dismissal, countdown to HUD-00 or repeated alert on each retry. Enter HUD-00 only for full shell recovery or explicit user choice.
- Protection runs independently per B.02.08. Controller loss immediately inhibits motion on detection. Keep command expiry and watchdogs active. Show UNKNOWN and STOP UNCONFIRMED until verified. Preserve Complete Current Station limits. Observer loss alone has no mission effect.
- Recheck identity, session, permissions and Boot ID. Refresh snapshot, reconcile pending operations by ID, verify lease, subscriptions, video and restrictions. After backend restart reauthenticate and resync. New boot invalidates authority. Restore only permitted context. Never replay commands or auto-resume.

Details · Error code, robot ID, HUD and Backend versions, failed stage, retry count, elapsed time, last successful connection and timestamp where available. Copy Diagnostics where supported using a sanitized report without identifiers tied to people, credentials, tokens or secrets.

## 09 · Offline startup, dedicated terminal and acceptance

Provision once per terminal with the robot reachable. Join its Wi-Fi, open the trusted HTTPS address, load the HUD, register manually, save the complete local shell, verify offline launch and add the launcher where supported. Verify the installed launch context on each platform.

Cache versioned HTML, CSS, JS, fonts, icons, artwork, animations and messages. Keep local profiles, selection and preferences separately from protected credentials. Offline access includes HUD-00, profile management, connection settings, local diagnostics and HUD version. Never cache telemetry, hardware state, video, inspection photos, commands, deferred actions or control authority for offline use.

Pi 5 supplies updates. Start normally on matching versions. Offer compatible updates explicitly. Require correction of the incompatible side before entry. Defer updates during inspection. Activate only a complete validated version. Retain the previous working version after interruption or corruption. Recover by reloading the shell, restoring the last available working version, then reinstalling from Pi if needed. Cleared storage can prevent offline PWA launch.

Use one Web HUD. Target iPad mini 5 PWA and fullscreen, optional Guided Access. Desktop offline and fullscreen where supported. Dedicated Android requires offline launch, launch on boot, fullscreen kiosk, protected exit, landscape lock, no operational sleep, OS Wi-Fi reconnect and crash recovery without Internet. Retain the independent local fallback per §20C. Owner decision, 23 December 2026: iPad for development/testing only; Android + Fully Kiosk Browser PLUS is the target operational terminal, subject to qualification. See [§12.7](../../en/12_Operator_Terminal.md) for terminal-local battery/Wi-Fi API and security requirements. No separate native HUD planned.

| Run | Acceptance within existing grouped checks |
|---|---|
| G1 | Start in either order and offline with a valid shell. Verify initial and remembered login, explicit robot selection, identity mismatch, link recovery, Backend and Pi restarts, synchronization, invalid layout, compatibility and interrupted updates. No false readiness, silent target switch or loss of the working version. |
| G2 | Check roles, drawer, denied actions, three Observers, fourth refusal and separate Developer access. Preserve context through loss without command replay. |
| G3 | Exercise prolonged waiting, reconnect cycles, animation and static fallback, five sessions and recovery after extended loss. Measure memory, CPU and traffic. No unbounded growth. |

Apply the same checks to the dedicated terminal when available, including kiosk and boot recovery. All checks NOT TESTED. Physical protection requires separate evidence.

D02.B.10 follow-up: [Developer session, PIN, lease transfer and Logout/Shutdown](Settings.md#08--developer-session-and-control) is the approved detailed contract, retaining capacity and recovery exceptions. Screen changes do not reset elevation.

[Mission Lifecycle](MissionLifecycle.md) is the final D02.B policy.
