# 20C — Startup & Connection (HUD-00)

[Русский](../ru/20C_Startup_Connection.md) · English

> YORIK-A · Rev. 1.0 · Local splash screen and connection recovery.

Owner decision, 21 December 2026: HUD-00 is restricted to Login, Logout and minimal connection/session indication. Owner clarification, 23 December 2026: add a fixed Retry Connection button immediately left of Login / Logout in the footer, disabled until needed. It has no direct working-screen shortcuts or Connection Settings entry. The authorized entry flow opens HUD-01 automatically; profile provisioning/settings placement remains open. This supersedes any HUD-00 Connection Settings control in earlier illustrations or text, without removing the requirement for secure robot provisioning.



## Current visual reference

> **Implemented visual reference · 0.1.11-dev · 21 December 2026.** Owner-provided iPad screenshots. TEST fixtures are not real robot measurements or operational permission. OS values, where marked LIVE · OS, were observed at capture time. Screenshots do not qualify hardware, control, transport, persistence or safety. Earlier SVG drawings below are historical design references, not current screenshots.

![Startup](../assets/HUD/Screenshots/IMG_2257.png)

**Implementation boundary:** Preview login/logout and session recheck; real identity/profile, Boot ID/capability sync, role/lease, reconnect and offline PWA pending.

Detailed approved design and outstanding contracts: [StartupConnection](../Build_Development/01_Operator_HUD/StartupConnection.md).

## 20C.1. Appearance

[SVG · Waiting for robot](../assets/20C_HUD_assets/20C_01_Waiting.svg)

[SVG · Connection established](../assets/20C_HUD_assets/20C_02_Connected.svg)

The SVGs above are historical sketches. [D02.B.03](../Build_Development/01_Operator_HUD/StartupConnection.md) defines the approved layout and animation. Use a local photograph of the assembled robot with SVG highlights and independent subsystem icons. The final photo session is pending. No external resources, video or 3D engine.

| Element | Function / state |
|---|---|
| SVG robot / logo | Static local graphic, optionally gently animated |
| Link icon | Searching, connecting, success, error; color and text reflect actual status |
| Connection text | Current connection phase, not presumed Pi boot progress |
| Activity segments | Indeterminate progress; READY only after connection is confirmed |
| Error details / retry | Initial connection: bounded 60 s automatic retry cycle, then explanation and Retry Connection for a new cycle. Operational link loss: ongoing limited-rate retry with manual Retry available after 60 s between attempts; retain working context. |

No motion controls. The splash screen does not replace authorization or display a green system readiness status from cache.

Register robots by Manual Entry only. Reconnect to the last selected profile without automatic switching. Observers enter read-only HUD-02. At three Observers offer Retry and protected Developer Login to the next viewer without evicting anyone. Normal entry offers Operator (default, password or revocable token) and Observer (always enabled, no HUD password). Backend limits Observer to live camera feeds, telemetry and sensor readings. Archive and export are denied. One Developer session per robot via the locked Developer Console item in Navigation Drawer requires a separate six-digit PIN each session. Recover invalid builds through protected local service access. [B.03.06 access rules](../Build_Development/01_Operator_HUD/StartupConnection.md).

## 20C.2. Offline startup

[B.03.09](../Build_Development/01_Operator_HUD/StartupConnection.md) defines terminal requirements and G1–G3 acceptance. Offer compatible updates from Pi 5 for operator approval. Defer activation during inspection. Verify offline launch from the installed application.

Pi 5 serves the normal HUD files, but cannot deliver them when powered off. A local shell on the terminal is mandatory to display the splash screen before the network becomes available. Primary approach: PWA/service worker. During initial installation with the robot accessible, download and cache versioned HTML/CSS/JS, SVG and the offline app shell. On subsequent startup, the splash screen is available without a connection. Service workers require a trusted secure context (HTTPS for the robot address); do not disable certificate validation. Cache only static resources, not API commands, video, current telemetry, protected photos or secrets. Do not enqueue commands for offline execution/background sync. Update the shell as a complete version; do not mix incompatible JS/HTML. If downloading is interrupted, retain the previous working version and verify server compatibility before control. The OS or user may clear the cache, so offline boot is not unconditionally guaranteed.

| Terminal | Implementation |
|---|---|
| iPad mini 5 (development) | Safari / Add to Home Screen; PWA after checking the actual iPadOS version; Guided Access if needed. Automatic launch after a full reboot is not guaranteed; the user can launch the icon manually |
| Samsung Galaxy Tab Active (operation) | Fully Kiosk Browser PLUS (approved target, qualification pending; see [§12.7](12_Operator_Terminal.md)); Launch on Boot, permitted access to local files/local startup page; automatically recover loading of the Start URL/error through supported mechanisms. Verify feature licensing, Android/WebView and OS policy |
| Desktop | Standard browser, same HUD, offline shell if supported |

Android fallback: a local startup/error HTML page in Fully Kiosk app-specific storage loads independently of Pi. When a reachable HTTPS endpoint becomes available, perform normal navigation to the robot address. Do not enable unsafe unrestricted file access to test connectivity; cross-origin requests from a local page must be explicitly verified before being relied on. The OS connects to the previously saved robot Wi-Fi AP; the browser does not manage system Wi-Fi. Configure a stable server address/name and certificate trust during initial terminal provisioning. No Internet connection is required.

## 20C.3. State machine

| State | Text | Condition/action |
|---|---|---|
| LOCAL_INIT | Starting YORIK | Local shell, preferences and target |
| WAITING | Waiting for robot | Local shell active; endpoint does not respond |
| CONNECTING | Establishing connection | Network endpoint reachable; establishing secure session |
| AUTHENTICATING | Authenticating | Verify permissions; authorize if needed |
| CHECKING | Checking compatibility | Versions, schemas, capabilities and layout |
| SYNCHRONIZING | Synchronizing systems | Boot ID, fresh snapshot, safety, role, lease status and mandatory subscriptions. Do not wait for all hardware. |
| CONNECTED | Connection established | Valid session and fresh state. First controlling Operator enters HUD-01. Enforce the assigned role before exposing actions. |
| ERROR | Connection failed | Show cause and permitted recovery actions per B.03.08. |
| RECOVERING | Restoring connection | Keep the working view during retries. On confirmed loss prompt the operator to move closer or restore line of sight. No delay to protection. |
| INCOMPATIBLE | Software version mismatch | Incompatible versions; controls unavailable, update shell/server |

A connected WebSocket does not imply readiness of all devices or permission to move. After reconnection, return to the previous screen context only after synchronization; do not repeat CAPTURE/START/RESUME or old nonzero commands. Confirm the lease and protective restrictions. On first Operator connection show HUD-01; after restart, inspection continuation may be offered. With invalid state, no control function is enabled merely because the UI has loaded successfully. Restarting the app does not automatically enable traction. If the connection is lost while viewing a photo, controls remain blocked; returning to live preview requires a new valid session.

First synchronized eligible Inspector receives a new lease when available; Developer elevation alone does not preempt or transfer. TAKE CONTROL (Developer only, held 800 ms): fence former lease/setpoints → pause/request protective stop → verified standstill/readiness → new exclusive lease → fresh input. During transfer neither can command movement. RELEASE CONTROL (Developer only, held 800 ms) and confirmed Logout release authority; a synchronized eligible Inspector automatically receives a new lease when ready. On loss, the 500 ms Control heartbeat / 1 s warning / 2 s lease expiry remain unchanged; detected transport loss may revoke earlier. A separate bounded 180 s Control Reservation retains priority of that same valid session (no lease or commands). Fresh synchronized Control contact and verified readiness restore a new lease to the reserved session; on reservation expiry or session termination, an eligible synchronized Inspector may obtain a fresh lease. No preemption during reservation, no automatic Developer takeover after expiry; Observer has no lease. All transfers/recovery invalidate former commands, pause AUTO, retain Mission and require fresh deliberate input, never automatic motion/RESUME. Protection latches and failed transfer/timer remain fail-closed; no independent Developer INHIBIT/CLEAR INHIBIT actions. A06.1 Preview uses logical synchronization readiness only, not verified standstill or physical stop. See [CommandControl §03](../Build_Development/01_Operator_HUD/CommandControl.md).

## 20C.4. Integration and references

Within existing stage SubS06, test: tablet powered before Pi, first connection, cold start with cache, cache clearing, absent AP, AP reappearance, HTTPS/authorization failure, version mismatch, PWA update, interruption of video/telemetry/control and recovery without old commands. Confirm auto-start, local HTTPS trust, cache policy, kiosk restrictions and offline operation after reboot on actual device versions. The specific Samsung model and installation method remain TBD. Do not develop a separate native app just for the splash screen.

References: [MDN Service Worker](https://developer.mozilla.org/en-US/docs/Web/API/Service_Worker_API/Using_Service_Workers), [MDN PWA caching](https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Guides/Caching), [Fully Kiosk Device Management](https://www.fully-kiosk.com/docs/en/configuration/device-management), [Web Content Settings](https://www.fully-kiosk.com/docs/en/configuration/web-content), [Local files](https://www.fully-kiosk.com/docs/en/faq/localfiles), [Apple: Web App on iPad](https://support.apple.com/guide/ipad/ipad8f1f7a29/ipados). Related: 12, 19, [20](20_Operator_HUD.md), [20A](20A_Inspection_Setup.md), [20B](20B_System_Status.md).

### Developer session follow-up (D02.B.10)

[Approved settings design](../Build_Development/01_Operator_HUD/Settings.md). Locked Console remains visible, authenticated PIN immediately opens Console; no logout on screen exit or inactivity. One Developer slot, no eviction, rate-limit failed attempts, no stored PIN or elevation. Valid short reconnect after revalidation may retain session; Logout, expiry/invalidation, robot change or backend/Pi reboot requires fresh PIN. Preserve protected local recovery and the existing full-Observer admission exception. TAKE CONTROL held within Console, confirmed standstill/readiness before exclusive lease transfer; old Inspector warned CONTROL OVERRIDDEN, role retained and control inactive. RELEASE CONTROL and confirmed Logout return to a synchronized Inspector when ready; no Inspector request button and no program resume. Already controlling elevated user retains own lease. Logout ends session and safely releases owned lease without ending Mission. Shutdown Robot is standard §19.L software halt only, manual battery removal.

Confirmed Developer elevation rotates the credential and recreates State synchronization; this intentional transition displays neutral AUTHORIZING DEVELOPER / Synchronizing session, retaining the existing work lock until readiness. Actual transport failure, synchronization failure or access revocation keeps the normal recovery/authorization presentation and existing retry policy. No change to session or Control Lease authority.
