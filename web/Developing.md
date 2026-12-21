# Operator HUD — development handover

Start date — 2026-12-21

One working document for the Web subsystem (SubS06). Read before resuming development; update after each approved block, implementation change or verification run. Do not copy entire requirements or maintain a second chronological engineering journal. Links below point to the authoritative detailed design; this file records implementation decisions, reasons, status, unresolved issues and exact next action.

## Current checkpoint

- D02.A Overview: approved. D02.B Detailed Design: complete (Mission Lifecycle 5/5), baseline [4861718](https://github.com/AnyDr/YouRick_A/commit/4861718a114e89625bb7d17de3296f7903770e8c).
- D02.C.01 Software Stack & Application Architecture: blocks 1–5 approved on 2026-12-21. D02.C.01 complete; environment inventory/preparation authorized separately from application coding. D02.C.02 Data Model & State Management approved (5/5). D02.C.03 Communication / API / WebSocket approved (5/5). D02.C.04 Commands / Authorization / Control Ownership approved (6/6). D02.C.05 Video & Media Pipeline approved (5/5). D02.C.06 Storage / Mission / Server Sync approved (6/6). D02.C.07–08 approved. D02.C complete; D02.D started.
- Repository directory structure created by owner request. Empty Git-tracked leaf folders have .gitkeep only; delete these markers when real files are added. Initial HUD-00 preview source added in D02.D; Pi first build and desktop loopback preview confirmed by owner screenshot; broader checks pending. Pi-native tooling preparation complete; Backend and Frontend dependencies installed and preliminary tool checks passed.
- One main branch; D02.D implementation authorized; initial preview loopback only, no physical dispatch.

## Sources of truth

- [Project rules](../docs/AGENTS.md); [progress index](../docs/Build_Development/01_Operator_HUD/Developing.md); [Engineering History](../docs/ENGINEERING_HISTORY.md).
- [Software Architecture §19](../docs/en/19_Software_Architecture.md), [Operator HUD §20](../docs/en/20_Operator_HUD.md), [Robot Logic §21](../docs/en/21_Robot_Logic.md).
- [Overview](../docs/Build_Development/01_Operator_HUD/Overview.md), [Design System](../docs/Build_Development/01_Operator_HUD/DesignSystem.md), [Application Shell](../docs/Build_Development/01_Operator_HUD/ApplicationShell.md).
- [Mission Lifecycle](../docs/Build_Development/01_Operator_HUD/MissionLifecycle.md) supersedes older STOP UI and continuation descriptions.
- [Other detailed HUD documents](../docs/Build_Development/01_Operator_HUD/) and approved SVGs; design is not implementation evidence.

## D02.C.01 — approved decisions

### 01. Software Stack

- Frontend: TypeScript + React + Vite, HTML/CSS and SVG; SPA/PWA; Lucide plus original YORIK SVG. ECharts only where necessary, not a mandatory Main HUD dependency. JSON for configuration.
- Backend: Python + FastAPI + Uvicorn + Pydantic; HTTPS/WSS JSON on local Wi-Fi, separate video transport. Start with one process (yorik-web) and one worker. Scale only from measured need.
- Production Pi 5 serves compiled static frontend with the Web Backend, systemd lifecycle; Node.js/Vite/compiler not required on robot at runtime. No separate frontend server. No cloud/internet dependency for operation.
- Existing storage: SQLite catalogue and NVMe filesystem via Storage Service, not a duplicate HUD DB. Core remains C++17/Python per §19. Internal communications remain ZeroMQ over local Unix Domain Sockets, Protobuf contracts (shared root contracts/).
- Avoid Electron, Flutter, Next.js, Three.js, Tailwind, Material UI, Redux, GridStack, Redis and Docker for HUD. Existing ROS 2 Navigation container stays. No runtime HUD Editor, simulator, custom profiler, signal generator or diagnostic framework. Use standard development tools.
- Exact versions and browser target are not fixed yet; verify iPad mini 5 Safari, desktop Windows and future Samsung Galaxy Tab Active. Prefer compatible, pinned versions rather than latest for its own sake. Verify license/provenance.

### 02. Frontend Architecture

One persistent React application: Application Shell, Screens, Components, Services, Store. One shared store/subscription per data group per client, selective updates; subscribe only when needed. Preserve state between screens without reconnecting; no per-widget sockets or unnecessary whole-screen rendering. Separate locally rendered gestures/animation and video from network rate. Lazy-load heavy charts where useful.

Reuse Status Tray, Mission Control Bar, Motion/PTZ Joysticks, Slide, dialogs, menu, sliders, input fields, notifications, media viewer and graphs. Main and Detailed Inspection share controls with applicable restrictions. Design tokens and developer-maintained source/static configuration govern color/font/size/spacing/opacity/animation. No universal widget editor.

Pi owns confirmed robot facts, access/lease, mission, applied settings, original media. Browser owns UI view, local drafts/gestures, selected zones and rendering; requested state never substitutes for confirmed state. Use existing Registry for actual robot parameters, do not duplicate hardware limits in frontend. TEST JSON developer fixture is explicit and independent of LIVE; never fallback from missing LIVE to TEST, never dispatch physical commands or pollute mission data with TEST.

### 03. Web Backend Architecture

One yorik-web process, six logical responsibilities:
- Web Server: serve compiled HUD.
- Session Manager: authentication and terminal sessions.
- Telemetry Gateway: receive confirmed SDH state once, distribute permitted data; snapshot/deltas/resync.
- Command Gateway: validate input/session and forward to SCH; SCH remains sole normal software command arbiter, SSM/executor protections independent.
- Media Gateway: authorized access to existing Storage/Media services, bounded streaming, not a second archive or image processor.
- Configuration Gateway: existing Configuration Registry/Manager, validate and route requests, do not invent hardware state.

One Inspector, up to three Observers, one Developer; exclusive Control Lease remains separate from access role. Requested/accepted/applied/measured states distinct, errors and unavailable/stale values explicit. No direct CAN/UART/PWM from web. JSON browser interface, native ZeroMQ/Protobuf boundary. Slow clients and long file operations must not block other requests; bounded queues, latest-value control updates, no old setpoint accumulation. Standard Python asynchronous mechanisms; optimize based on measured load. Backend restart does not restart mission or replay motion. Use existing loss-of-control safeguards and resync on reconnect; physical reaction remains unverified.

### 04. Source organization

web/frontend/src/{app,screens,components,services,store,styles,assets,config}; frontend/public. Screens: startup, inspection_setup, main_hud, detailed_inspection, media_viewer, system_status, inspection_archive, settings, lighting_control, developer_console. Components: controls, indicators, navigation, dialogs, charts, media. web/backend/app/{api,sessions,gateways,config}; web/tests. Shared contracts remain at repo root when implemented; no duplicate data/protocol definitions.

Separate design configuration, application configuration and actual robot configuration. Keep each module focused; no unnecessary micro-files, abstractions, code duplication or dummy services. This directory tree establishes ownership only; source is not implemented. Git excludes generated builds/dependencies, secrets, operational data, original media and archives. Existing docs layout remains authoritative.

### 05. Development Environment, Build & Deployment

- Owner uses Windows VS Code Remote SSH already connected to Pi 5. Agent publishes approved changes to GitHub main; owner pulls on Pi 5, builds, installs as agreed and runs tests there. No separate Windows Node.js/npm/Python installation or transfer of build artifacts from Windows.
- Pi 5 (Raspberry Pi OS 64-bit, selected Debian Trixie baseline, actual image to verify) is both target and development/build host. Begin with read-only environment/repository inventory; only install missing, compatible tools after confirming versions and scope. No OS upgrade, package removal, firmware/kernel change, new network exposure or automatic deployment by default. Keep other subsystems and system Python/Picamera2 unaffected: isolated Web Python venv; frontend project-local packages and lockfile. Pin chosen versions after actual OS/architecture and browser compatibility checks; record versions and source.
- Development: Vite locally on Pi 5 for rapid UI iteration, optionally via existing SSH port forwarding for desktop preview; real terminal checks use Pi-served build. Development server is not production and must not expose hardware command paths. Production: Vite-generated static assets served by existing FastAPI/Uvicorn process; systemd manages service in later agreed implementation. Node/npm only for build (may remain on development Pi). Preserve known working build/config, no automated replay or unsafe service restart.
- First vertical slice after D02.C contracts: connection, shell, actual available Pi computing telemetry + explicitly marked TEST fixture for unimplemented signals, disconnected/reconnect and resync; no physical dispatch. Build Frontend against shared contracts/ and gateway boundaries defined in §§19/21, SDH/SCH/SSM/Robot Logic/Storage/Configuration are owners. Do not invent future hardware-specific APIs or fake readiness. Develop and validate reusable parts progressively; future subsystems should implement the same contract, not require UI rewrite. Changes of capability/schema are explicit and versioned.
- Practical order proposed: environment and basic React/FastAPI → connection/shell and shared components → HUD-00/01/02+09/03/04/05/06/07/Console → grouped integration. Finalized sequence and criteria in D02.C.08. Preparation only now; coding remains D02.D.

## Current HUD decisions relevant to implementation

- [HUD-00 StartupConnection](../docs/Build_Development/01_Operator_HUD/StartupConnection.md): offline PWA shell, confirmed subsystem initialization, local photo-based layered SVG when assembled; no fake readiness.
- [HUD-01 InspectionSetup](../docs/Build_Development/01_Operator_HUD/InspectionSetup.md): identity, mandatory photos, warnings, prior turbine/blade detection including historical catalogue.
- [HUD-02 MainHUD](../docs/Build_Development/01_Operator_HUD/MainHUD.md): translucent controls, signed longitudinal station, explicit START position confirmation, FINISH 3000 ms, common panorama cycle and Mission Lifecycle.
- [HUD-03 DetailedInspection](../docs/Build_Development/01_Operator_HUD/DetailedInspection.md): video first, shared lighting and limited manual controls.
- [HUD-04 MediaViewer](../docs/Build_Development/01_Operator_HUD/MediaViewer.md): shared viewer with non-destructive annotations.
- [HUD-05 SystemStatus](../docs/Build_Development/01_Operator_HUD/SystemStatus.md): nine tabs, Developer detail, existing diagnosis.
- [HUD-06 InspectionArchive](../docs/Build_Development/01_Operator_HUD/InspectionArchive.md): catalogue, completeness, files, export, durable receipts and revision-aware sync.
- [HUD-07 Settings](../docs/Build_Development/01_Operator_HUD/Settings.md): PIN/authorization, lease, Logout, normal software Shutdown, Wi-Fi Forget.
- HUD-08 editor rejected; [HUD-09 Lighting](../docs/Build_Development/01_Operator_HUD/MainHUD.md) standalone shared screen. [Developer Console](../docs/Build_Development/01_Operator_HUD/DeveloperConsole.md): four minimal tabs and existing tools only.
- Navigation-specific AUTO travel to missed capture point and post-FINISH behavior deferred to Navigation; all actual hardware capabilities, positions, joystick timing, contrast, frame quality, video and safe stop must be verified.

## Environment preparation evidence · 2026-12-21

- Owner terminal evidence: Debian 13.8 Trixie, ARM64, Git 2.47.3, Python 3.13.5; RAM 6.7 GiB available and NVMe 872 GiB free at inventory. Node.js 24.24.0 and npm 11.21.3 installed under the owner-local Node distribution, no system-wide installation. Working copy `/home/yorick/YouRick_A` clean and synchronized at c4d3aa8 before dependency installation.
- Backend: isolated `~/.local/venvs/yorik-web`, pip 25.1.1. Binary-only dry run resolved 15 packages from PyPI/piwheels. FastAPI 0.168.3, Uvicorn 0.58.0, Pydantic 2.14.4 and websockets 17.4 installed; all 15 exact versions recorded in [backend/requirements.txt](backend/requirements.txt).
- Owner terminal: `pip check` → No broken requirements found; import test for all four direct packages → PASS. Dependency integrity/import evidence only; no HTTP/WebSocket server, application runtime or hardware behavior verified. No native build needed.
- Reinstall inside the same venv: `python -m pip install --only-binary=:all: -r web/backend/requirements.txt` from repository root with the venv interpreter. Frontend: [package.json](frontend/package.json) and [package-lock.json](frontend/package-lock.json), lockfile version 3. React/React DOM 19.3.1, TypeScript 7.1.2, Vite 8.4.4, Vite React plugin 6.3.1, React types 19.3.4, React DOM types 19.3.0, Lucide React 1.94.0. Owner terminal `npm install` added 25 packages, `npm ls --depth=0` matched all eight direct versions, Vite and tsc version commands PASS, npm reported zero known vulnerabilities at install time. Lockfile generated natively on Pi and pushed at [b059d4f](https://github.com/AnyDr/YouRick_A/commit/b059d4f1f056f564d6f2057f57ba7f6ecf981aaa); manifest/lock direct versions and recorded integrity fields verified in repository. `node_modules/`, `dist/` and `.vite/` ignored. Reinstall using `npm ci` in `web/frontend` when needed; clean reinstall and application build not yet tested. No ECharts or PWA dependencies added.

## D02.C.02 — approved decisions

[Data Model & State Management](../docs/Build_Development/01_Operator_HUD/DataModel.md) · [Русский](../docs/Build_Development/01_Operator_HUD/DataModel.ru.md): five approved blocks. One authoritative owner per data parameter; separate Robot/Session/Local/Draft state. Registry metadata separate from dynamic Live Data and coherent Domain Objects; separate Requested/Authorized/Applied/Measured. Explicit value/validity/provenance/freshness; registered static TEST only, no automatic fallback or physical dispatch. One selective shared Store with local gestures and bounded caches. Core/Operational/Screen/Extended subscriptions, common 1 Hz visual baseline with registered overrides; immediate important state transitions and confirmations, independent command and video timing. G1–G3 still NOT TESTED; exact wire contracts next.

## D02.C.03 — approved decisions

[Communication / API / WebSocket](../docs/Build_Development/01_Operator_HUD/Communication.md) · [Русский](../docs/Build_Development/01_Operator_HUD/Communication.ru.md): five blocks. HTTPS REST, separate WSS State and WSS Control, independent video, one Backend worker. Versioned message envelope and per-stream sequence/generation; REST endpoints and async request status; state subscription, Snapshot/Delta and full current resync; State heartbeat 1 s/timeout 3 s and message size limits are provisional. Control receipts distinct from execution, latest setpoints vs discrete requests, bounded queues, no replay. Next .04 defines command registry/roles, lease, TTL and timing. Developer exit REST route removed under D02.C.04; common Logout only per B.10. No runtime test.

## D02.C.04 — approved decisions

[Commands / Authorization / Control Ownership](../docs/Build_Development/01_Operator_HUD/CommandControl.md) · [Русский](../docs/Build_Development/01_Operator_HUD/CommandControl.ru.md): six blocks. Server sessions/role separate from exclusive terminal Control Lease; common Logout only, no Developer downgrade. SCH Command Registry, separate Registered/Available, ownership generation and confirmed handover; distinct Request/Operation IDs, no blind duplicate operations, receipt ≠ execution. Continuous coherent chassis vector and independent PTZ, 20 Hz/250 ms/500 ms/1 s/2 s prior bench candidates, additional Pi-issued freshness window 250 ms lifetime/100 ms renewal to reject delayed buffered commands; not qualified safety timings. Independent P0/P1 protection, resource arbitration, explicit recovery and fresh gesture/no replay. G1–G3, physical stop and full typed payloads pending. 

## D02.C.05 — approved decisions

[Video & Media Pipeline](../docs/Build_Development/01_Operator_HUD/VideoMedia.md) · [Русский](../docs/Build_Development/01_Operator_HUD/VideoMedia.ru.md) — five blocks. Single acquisition per camera, separate original/preview/thumbnail and live. WebRTC/H.264 primary candidate, local connection, MJPEG diagnostic fallback; NORMAL 720p30, LOW 360p15, HIGH 1080p30, Custom, initial bitrates only. Owner requests Record Mission Video (Operation Settings, OFF by default, START/FINISH in MAN/AUTO, survives PAUSE/RESUME and tablet loss), maximum verified native CAM05 streamcopy while reduced live encoded independently. One logical segmented recording, REC only confirmed, gaps/failures explicit and optional video below primary photo priority. Media API by ID, supported Range, independent live recovery. No tested 4K concurrency, encoding/codec/container/latency/browser capability guarantee. Next .06.
 
## D02.C.06 — approved decisions

[Storage / Mission / Server Sync](../docs/Build_Development/01_Operator_HUD/StorageMissionSync.md) · [Русский](../docs/Build_Development/01_Operator_HUD/StorageMissionSync.ru.md): six blocks. NVMe and isolated SD test directories, ordinary originals plus SQLite catalogue, durable staged write and reconciliation, bounded persistent camera spool, versioned Mission Manifest, incremental HTTPS synchronization and per-object/mission receipts. External drive detection and unique export folder with preserved hierarchy, destination hash verification and safe detach. Explicit cleanup only with verified current revision and confirmed external copy; 80/90% provisional thresholds and absolute reserve, mandatory photo ahead of optional video. No runtime tests.

## D02.C.07–08 — approved decisions

[Terminal / Deployment / Roadmap](../docs/Build_Development/01_Operator_HUD/TerminalDeployment.md) · [Русский](../docs/Build_Development/01_Operator_HUD/TerminalDeployment.ru.md). Single Web app, Touch/Desktop profiles, offline shell only, trusted local CA and stable AP endpoint, explicit version activation at IDLE, Pi-native build and service lifecycle; retain known working build. Existing A.08 implementation order and G1–G3 unchanged. Owner identified repetition of earlier design; closed the specification without further duplicate review.

## D02.D — initial HUD-00 development preview

First source slice: React/Vite startup layout based on approved illustration, ten UNKNOWN subsystem icons, connection status and local preview dialog; FastAPI static serving and read-only development status endpoint. The status is backend reachability only, no authentication, control, robot readiness or TLS/PWA. No physical dispatch paths. Loopback-only preview via SSH forwarding. Interim font Arial/system; locally bundled approved font comparison pending. Backend smoke verified on auxiliary Python 3.12/FastAPI 0.141.1 only (HTTP status, static root, no POST handler, remote client rejection); this is not target verification. Pi first build failed before bundling: TS2882 missing declaration for CSS side-effect import. Added standard vite/client type reference in assets.d.ts (replaces redundant custom SVG declaration); repeat target build. Owner confirmed successful rebuild and desktop launch after correction; screenshot shows HUD-00, ten UNKNOWN subsystem icons and DEVELOPMENT BACKEND REACHABLE. This verifies initial build and preview reachability only. Owner rejected provisional robot artwork; replace it temporarily with OPENING SOON / Some assembly required sign, retaining the approved source mockup in documentation. Owner confirmed the new temporary sign builds and works. No G1–G3 PASS.

## D02.D — Computing preview (HUD-05)

Owner requested another working screen in the same session. Added temporary read-only System Status entry on HUD-00, Back navigation and Computing tab; other approved tab labels disabled. Development-only loopback endpoint reads actual Linux /proc, /sys and root filesystem information: per-core/aggregate CPU counters (browser calculates deltas), RAM/swap, uptime, load, temperature, fan if available, system capacity and timestamps. No claims of SDH telemetry, authority, configured inspection data volume, SMART, time validity or real service readiness. Poll only while Computing screen is open, approximately 1 Hz with bounded timeout and explicit STALE. This is a vertical-slice preview ahead of full shell/data contracts, not completed D.08. Auxiliary smoke passed for real OS metrics, status/static root and non-loopback rejection; Owner confirmed target build, restart and desktop Computing preview on Pi 5 Model B Rev 1.1 at fdfcb58 (screenshot, 21 Dec 2026 03:47 local). Observed one live sample: CPU 1% (cores 1/0/1/1%), CPU temperature 47.4 °C, fan 2215 RPM, RAM 1.07/7.87 GiB (14%), available 6.80 GiB, swap 0/2.00 GiB, uptime 02:18:38, load average 0.02, system free/total 871.15/916.54 GiB; data volume not configured, NVMe SMART unavailable. Snapshot is not a controlled benchmark or G1–G3 PASS. iPad, authenticated transport, stale/reconnect and full layout still pending. Initial Uvicorn restart collided with prior port 8000 instance; resolved by stopping old PID, no code change.

## D02.D — authenticated LAN development preview (0.0.2-dev)

Owner requested direct iPad access for screen development. Explicitly approved HTTPS + password login/logout, server session, API access guard and retaining read-only HUD-00/Computing; no role, lease, READY, command or hardware dispatch. Default local mode remains loopback-only. LAN mode requires a configured exact HTTPS origin, private IPv4 subnet, the matching server certificate and an owner-provisioned password verifier. Bind Uvicorn only to the development WLAN address, no proxy headers, one worker; do not expose via external uplink or forward router ports. Public static shell contains no telemetry; all other API reads require a valid session. Same-origin POST login/logout only; other mutations denied. Password verifier uses salted PBKDF2-HMAC-SHA256 (600,000 iterations), file mode 0600; never publish credentials or keys. In-memory opaque random sessions (initial max 5, fixed 8 h expiry, logout/restart revocation); Secure/HttpOnly/SameSite=Strict host-only cookie; one concurrent password check with global 2 s attempt interval, 1 KiB login body limit. These limits are development candidates, not final role/session policy. Poll session independently of the existing OS snapshot; unavailable/expired auth returns to connection/login and no command paths exist. No additional dependency.

Certificate preparation (owner terminal evidence): Windows user-store CA, nonexportable CA private key off robot, server leaf signed for the temporary LAN IP; server certificate, private key and public CA imported outside the repository. OpenSSL SSL-server purpose, IP identity, chain and key-pair checks PASS; owner confirmed CA installed/trusted on iPad. Actual Pi HTTP/TLS/browser login, network recovery and full operational role/lease/READY still NOT TESTED. Temporary network address and certificates are owner-managed, not committed. Remove temporary PFX copies after successful import; retain only required server key/cert and public CA on Pi.

Auxiliary backend checks (Python 3.12/FastAPI 0.141.1, not target): local mode, remote rejection, HTTP/Host/subnet rejection, unauthenticated API, origin/body guards, wrong password/rate limit, cookie flags, authenticated OS reads, no mutation, logout and expired/restarted session rejection, capacity and verifier permissions PASS. Real local Uvicorn TLS smoke with disposable certificate and verified client trust + login/computing/logout PASS. No frontend target build, Safari runtime, penetration test or G1–G3 PASS.

Owner launch from Pi via SSH; first build frontend with existing toolchain; provision password once from `web/backend`: `~/.local/venvs/yorik-web/bin/python -m app.sessions.preview`. Run Uvicorn from the same directory with owner-configured `YORIK_PREVIEW_ORIGIN=https://<WLAN-IP>:8000`, `YORIK_PREVIEW_NETWORK=<PRIVATE-LAN-CIDR>`, `--host <WLAN-IP> --port 8000 --ssl-certfile <server.pem> --ssl-keyfile <server.key> --no-proxy-headers --workers 1 --limit-concurrency 32`. Serve built assets; no Vite LAN server. Verify Safari trust (no override), wrong password, valid login, live Computing, reload, logout/denied access, then continue Application Shell and common Data Registry/Store. This slice is not the final authentication or local network architecture.

## D02.D — HUD-05 nine-tab layout preview (0.0.3-dev)

Owner built 0.0.2-dev on Pi and supplied iPad screenshots of login, authenticated HUD-00 and Connection Settings. Safari initially reported invalid certificate; owner subsequently confirmed the problem resolved (specific corrective step and fresh trust screenshot not supplied). Development remains on the existing home WLAN, not a robot AP. Future Operator 6-digit PIN on pre-authorized terminal discussed and accepted in principle; retain current development password until protected device enrollment and retry policy are implemented. No operational authority or new hardware dispatch.

Expanded HUD-05 based on approved §20B and D02.B.08 mockups: nine selectable tabs, shared status tray, overview card navigation, remembered tab within the session, common read-only cards and explicit unknown state. Existing Computing values retained; Overview uses the same on-demand OS sample. Network adds protected development endpoint for Linux interface name/operstate, IPv4 and wireless classification via sysfs/ioctl; frontend measures HTTP request duration (not network RTT) and reports browser viewport/platform. Bounded interface list and polling only on the relevant view; no shell subprocess or extra dependency. Other subsystems show UNKNOWN/N/A and design topology only. No TEST fixture values chosen or invented, event source unavailable, hardware actions/profile change/export disabled; no role-specific expanded diagnostics, mission bar, general navigation drawer or operational registry integration yet. Existing protected session contract unchanged.

Auxiliary backend local and authenticated endpoint smoke PASS (new network, existing computing, unauthenticated/remote denial, mutation refusal, logout); auxiliary host exposed no non-loopback interfaces, so actual Wi-Fi classification/IP still require Pi evidence. Target frontend build and tablet layout, tab navigation, live readings/age, recovery and grouped G1–G3 NOT TESTED. Next: Pi build/launch and iPad review of nine tabs; then common working HUD shell and HUD-02/HUD-09 layout. No physical commands.

## D02.D — Main HUD and Lighting layout preview (0.0.4-dev)

Owner reported the 0.0.3-dev preview works without issues on the tablet; no detailed test matrix supplied. Added HUD-02 and HUD-09 using the approved layout references. Main HUD has a static illustrative backdrop extracted from the approved artwork (not live video), shared status tray/menu, Object ID with unregistered fields, local TEST mission bar with hold feedback, separate pointer-driven Motion/PTZ/Slide visual controls and unknown speed/station readouts. Capture and Detailed Inspection remain unavailable. Local controls do not generate robot commands, implement operational motion curves, register a mission or represent real telemetry. The lighting screen uses a local draft based on the reference example: eight inspection zones, group selection, mixed values, brightness/CCT adjustments, read-only inspection lighting in AUTO and independent MID/FAR switching retaining stored brightness. Draft shared between screens, reset on login/logout; not applied, measured or persistent. TEST labels are explicit. Existing authenticated read-only transport unchanged except version; new components contain no network requests. SVG XML parse and source-scope review passed. Target frontend build, tablet geometry, gesture and hold behavior, lighting interactions and G1–G3 remain unverified. Next owner builds, launches and checks these two screens before further previews.

## Remaining work / next action

- Next: owner builds and verifies HUD-02/HUD-09 on Pi/iPad; continue remaining approved HUD previews. Common Data Registry/Store and operational session/commands remain pending; migrate preview OS readings before full integration. Capture idle reference before controlled performance comparisons. Do not redo D02.A–C.
- D02.C complete. Continue approved D02.D roadmap; no additional conceptual phase.
- Open: detailed typed payloads, native IPC/Protobuf schema and command timing, future optional package choices, video codec/transport, terminal compatibility, storage/sync transactions, concrete acceptance thresholds, test evidence. No full application/runtime or grouped verification PASS claimed. Continue grouped G1–G3 and physical verification per approved documentation, no extra test infrastructure.

## Update rule

At each pause or handover, update the checkpoint, relevant decision and rationale, current/open work, evidence/limitations and next specific action; link relevant files, tests and commit when available. Preserve rejected alternatives only where needed to prevent repeating a decision. Record actual engineering history in the shared journal. Keep this English document concise and current. Do not duplicate resource tracking.

## Session handover · 21 December 2026

D02.C complete; D02.D source and desktop Pi preview operational. HUD-00 temporary Opening Soon sign and partial HUD-05 Computing verified by owner; no physical dispatch, no qualified safety or G1–G3 result. Owner confirmed 9.0 h total today; Worklog and Analytics total 227 h (previous 218 h); no additional purchase reported. Stop development server and shut down Pi cleanly.
