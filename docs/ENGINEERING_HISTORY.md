# YORIK-A — looking inside a wind turbine blade

## 7–8 December 2026 · Start with the inspection

The operator needs to find a defect again after the crawler has moved. That made storage, camera coverage and position part of the same problem. We started with the RoboMaster chassis and Raspberry Pi 5, then worked through storage, communications, cameras, pan and tilt, lighting, LiDAR and power (2170cd6 through e369d0b).

## 17–19 December · Get a working computer first

The owner checked that the Pi was running from the NVMe drive and that remote development over SSH worked with the desktop disabled. The fan reported zero RPM at 46.1 °C. That single reading gave us a baseline for comparison under load. It did not establish a cooling fault.

### DEC-001 — Let the operator screen come first

Waiting for all cameras and motors would have delayed basic usability work. We agreed to use known test values for recognised signals whose hardware was still missing. A small generator could exercise warnings and graphs. Test values must remain distinguishable from observations on the crawler.

### DEC-002 — Keep a useful record without repeating everything

We chose a one-second baseline for periodic screen updates. A photograph, a change of alarm state and the end of a servo movement each have their own useful moment to record. Logging them when they happen lets us reconstruct the inspection without writing a full snapshot every second.

### DEC-003 — Give a pause a precise meaning

A pause during a photo sequence could otherwise leave an incomplete station. For the agreed program case we finish the current series, including CAM04, save it and pause before moving on (55c1c8d). That is an operating rule for a normal pause. Emergency stopping remains separate.

## 20 December · Where did the operator see the defect?

### DEC-004 — Remember the inspection context

The operator may notice a defect before the crawler stops. We kept the requested position and actual stop position separate. The detailed inspection also needs a way back to the previous camera, lighting and motion settings (7676494).

### OPT-001 — Keep turning separate from driving

We moved the joystick centre to the first point of contact and gave Drive and Turn independent dead zones (03aafc0, 8270fc2). These are design decisions. We still need to see how they feel with bare fingers and thin touchscreen gloves. The [HUD development record](Build_Development/01_Operator_HUD/Developing.md) tracks that work.

---

The initial review on 20 December 2026 covers the evidence available so far. Earlier costs and hours remain incomplete.

### DEC-005 — Tune fine control without delaying input

20 December 2026 · A linear response leaves little thumb travel for small corrections. We chose a tunable blend of linear and cubic response for each axis. This keeps full throw available and leaves acceleration and braking to Motion Control. The [initial settings](Build_Development/01_Operator_HUD/MainHUD.md) still need tablet and chassis checks.

### DEC-006 — Use familiar steering in reverse

20 December 2026 · The operator preferred automotive steering to direct yaw. In reverse, steering right moves the rear to the right. We also retained pivot turns, so the transition with Turn held needs a separate check. Radial normalization follows the axis dead zones to keep small lateral thumb drift from reducing full Drive. See the [HUD-02 design](Build_Development/01_Operator_HUD/MainHUD.md).

### DEC-007 — Scale lateral speed with Max Speed

20 December 2026 · Slide is mainly for positioning, with limited side visibility from the course camera. We chose a separate fraction for each Mecanum profile so the operator can lower both speed limits with one control. The initial 50% needs physical verification. Check the change in longitudinal speed when Slide is released during combined motion. See [HUD-02](Build_Development/01_Operator_HUD/MainHUD.md).

### DEC-008 — Keep touch ownership independent

20 December 2026 · Slide and PTZ share the right side of the screen. A thumb crossing from one to the other must never take over a new control. We kept each gesture with its original contact and allowed lighting adjustments while driving. The [HUD-02 design](Build_Development/01_Operator_HUD/MainHUD.md) targets five contacts. Verify that system gestures do not compromise access to STOP, particularly when three controls are occupied.

### DEC-009 — Require fresh input after an interrupted gesture

20 December 2026 · Repeated panorama stops during MAN inspections may make fresh touches tiring, but we kept the explicit new gesture after each series. On camera loss, cancel current chassis input once and still allow an authorized new gesture for direct-sight recovery. The watchdog and protective response remain independent of UI animation. The [HUD design](Build_Development/01_Operator_HUD/MainHUD.md) records initial timings and grouped checks; physical stopping performance is still unverified.

### DEC-010 — Show input without pretending it is movement

20 December 2026 · Approved the final Motion Controls design block (8/8): grip tracks finger displacement, status borders reuse existing colors, and saturation and renewed admission use brief perimeter feedback. The cyan indication never restarts motion. Tablet and protected bench checks remain pending.

### OPT-002 — Separate research, build notes and resource tracking

20 December 2026 · Consolidated documentation under `docs/`, retained the bilingual baseline and moved the two dated research candidates into thematic Design Development notes. The owner confirmed all screenshot items purchased and in stock and estimated 210 hours of robot development before today's session. The resource workbook records the aggregate estimate and provisional listed purchase prices, not invoice totals. Daily historic time and actual charge dates are unavailable; current session hours remain open.

20 December 2026 · Owner follow-up: replaced the resource workbook with the approved simplified layout and owner-corrected values (215 estimated prior hours plus 3 hours for 20 December; 724.26 EUR in listed unit prices, shipping excluded). The workbook is the current record; subsequent maintenance is limited to data rows.

### DEC-011 — Keep PTZ and chassis speed independent

20 December 2026 · Completed Course PTZ Control design (7/7). We kept rate-based input, independent axes, zoom-dependent precision, direction-specific soft limits, interruptible HOME and measured position feedback. The owner rejected an additional chassis speed cap derived solely from camera angle; the existing Max Speed, separate detailed-inspection limit and independent protections remain. The desired roughly 220° Pan range is deferred to mechanical review, not approved as a hardware range. UART-loss behavior, stopping/holding and calibrated limits remain unverified. See [HUD-02](Build_Development/01_Operator_HUD/MainHUD.md#05--course-ptz-control--approved-77).

### DEC-012 — Give lighting its own screen and one owner

20 December 2026 · Lighting Control (7/7) moves from a crowded FPV popup to a dedicated auxiliary screen. MAN cancels manual gestures without silently ending a program; authorized AUTO may continue under existing supervision, with STOP available. The mode of inspection now determines inspection-light ownership: manual in MAN, adaptive brightness in AUTO with CCT unchanged, MID/FAR always shared and manually controlled when permitted. The owner preferred this to competing manual/automatic lighting modes. [HUD-09 reference](Build_Development/01_Operator_HUD/HUD-09_Lighting_Control.svg) corrects the front/rear zone pairing and records the reviewed static layout; terminal and optical/electrical tests remain pending.

### DEC-013 — Close Main HUD design; tune on real terminals

20 December 2026 · B.05.07 (5/5) completes D02.B.05. Reuse adjustable profiles and grouped G1–G3 rather than separate test campaigns. Automotive steering inhibits held Turn if a Drive transition would reverse yaw, until Turn returns to neutral. Timing and geometry are starting candidates; calibration, implementation and physical acceptance remain pending. See [Main HUD tuning](Build_Development/01_Operator_HUD/MainHUD.md#07--tuning--verification--approved-55).

### DEC-014 — Keep Detailed Inspection focused on the image

20 December 2026 · D02.B.06 (7/7) hides tray, program controls and routine messages, retaining background protection and critical warnings. Reuse Motion/PTZ/Slide and one Lighting Control; retire the compact PTZ popup. Detailed speed is relative to ordinary settings, not a fixed number. Preserve one Pi context, explicit exit without resume, confirmed capture and durable storage before viewing. [Static SVG](Build_Development/01_Operator_HUD/HUD-03_Detailed_Inspection.svg) reviewed; runtime and hardware tests pending.

### DEC-015 — One media viewer and non-destructive annotations

20 December 2026 · D02.B.07 (5/5) retains HUD-04 and extends photo viewer to video. HUD-06 gains a read-only Files tab within the inspection media root; keep catalogue and file views distinct. Operator annotations bind to stable original identity and video time, separately from immutable files, and follow metadata revision/export. Reuse viewer across HUD-01, HUD-03 and Archive contexts. Static photo/annotation layouts reviewed; codec, persistence and G1–G3 checks pending. See [Media Viewer](Build_Development/01_Operator_HUD/MediaViewer.md).

### DEC-016 — Keep detailed diagnostics out of the operator workflow

20 December 2026 · D02.B.08 (12/12) retains nine System Status tabs and basic operator cards. Detailed tables, charts and Data Explorer are visible only after Developer Authorization; no additional Backend gate for read-only metrics, existing protected-command authorization remains. Updated lighting zones and navigation reference; remaining Archive Files, Settings/authorization and Developer Console/HUD Editor require detailed design. [System Status](Build_Development/01_Operator_HUD/SystemStatus.md). Static design only; G1–G3 and physical integration pending.

### DEC-017 — Keep delivery evidence after originals leave the robot

20 December 2026 · D02.B.09 (7/7) separates catalogue Inspections, Completeness, read-only Files and Export/Storage Management. We agreed on direct authenticated HTTPS server synchronization, stable media identity and SHA-256, durable receiver object/manifest receipts and permanent delivery history independent of file retention. A lost receipt is reissued rather than uploading again; intentional retention deletion differs from unexpected loss. Historical proof of delivery alone does not establish an available external copy for safe cleanup. The operator explicitly deletes only eligible verified originals; catalogue, metadata and annotations remain. Five updated/new static SVGs and [design](Build_Development/01_Operator_HUD/InspectionArchive.md); API contracts, server, G1–G3 and physical tests pending.

### DEC-018 — Separate developer identity from possession of the controls

20 December 2026 · D02.B.10 (10/10) keeps six Settings tabs and one Configuration Manager. The owner put the locked Developer Console at the bottom of Navigation Drawer, using a six-digit PIN; role remains visible near menu and survives screen changes, independent of Control Lease. Takeover inside Console requires verified stop and warns the old Inspector; release requires explicit new control. Logout and Shutdown Robot added to navigation. The owner clarified that shutdown is standard software halt followed by manual battery removal, not a new electrical cutoff. External Wi-Fi Forget and bounded config recovery approved. [Settings design](Build_Development/01_Operator_HUD/Settings.md); static mockups only, G1–G3 and physical tests pending.

### DEC-019 — Build the inspection robot, not a second development platform

21 December 2026 · During B.11 the owner questioned the growing cost of custom testing and UI editing. Removed HUD-08 runtime editor: maintain React/CSS/SVG directly with Git; supported runtime settings and failure-safe recovery remain. Archived the [rejected editor concept](Design_Development/Operator_HUD/HUD_Editor.md). Reduced [Developer Console](Build_Development/01_Operator_HUD/DeveloperConsole.md) to control authority, registered necessary service restart, simple configuration and PIN/system functions. Known static TEST JSON and existing status/logging replace custom generator/editor, profiler and overlay; high-frequency incident recorder deferred until real need. Existing inspection, authorization, safety, storage and grouped tests unchanged; implementation pending.

21 December 2026 · Mission Lifecycle (5/5) and D02.B detailed design closed.

Completion date — 2026-12-21

 Previous turbine/blade warning even across campaigns, explicit position confirmation, FINISH 3000 ms replaces operator Program STOP; internal safety paths unchanged. Three panorama triggers share one cycle. Reopen, incomplete closure, durable recovery and AUTO recapture requirement agreed. Post-FINISH Navigation strategy pending. [Design](Build_Development/01_Operator_HUD/MissionLifecycle.md). No code or runtime/hardware tests.

21 December 2026 · D02.C.01 blocks 1–4 approved: React/TypeScript/Vite, FastAPI/Uvicorn/Pydantic, one frontend store and one Web Backend worker, existing ZeroMQ/Protobuf contracts and storage. Owner requests source tree and a durable handover per active subsystem to avoid decision loss when switching topics. [Web handover](../web/Developing.md) records the current checkpoint; no code or build yet. Next block 5.

21 December 2026 · D02.C.01 block 5 approved. Owner corrected unnecessary local Windows Web toolchain: VS Code Remote SSH already works; pull/build/develop directly on Pi 5. Prepare dependencies after read-only inventory, avoid system-wide changes and keep future subsystem boundaries with shared contracts. No app implementation, build or actual package installation yet. [Handover](../web/Developing.md). Next D02.C.02 and environment preparation.

21 December 2026 · Pi-native Web environment inventory and Backend dependency setup completed. Owner confirmed clean main at c4d3aa8, local Node.js/npm and isolated Python venv; binary-only resolution and installation avoided compilation or changes to system Python. Fifteen exact Backend dependency versions recorded in [requirements.txt](../web/backend/requirements.txt). Owner terminal: pip check reported no broken requirements; four direct imports passed. Application runtime and browser compatibility remain untested. Next: Frontend tooling preparation, then D02.C.02.

21 December 2026 · Frontend tooling preparation completed on Pi 5. Pinned React/TypeScript/Vite, React plugin/types and Lucide in [manifest](../web/frontend/package.json); owner installed 25 packages, eight direct dependencies matched, Vite 8.4.4 and TypeScript 7.1.2 executable versions verified, npm reported zero vulnerabilities at installation. First Pi commit failed because Git author identity was unset; repository-local identity corrected the failure. Owner published the generated [lockfile](../web/frontend/package-lock.json) at [b059d4f](https://github.com/AnyDr/YouRick_A/commit/b059d4f1f056f564d6f2057f57ba7f6ecf981aaa), clean synchronized main confirmed. Check local status before subsequent remote commits; do not overwrite local work or generated lockfile. No application code, application build, browser compatibility or physical tests yet. Environment tooling preparation complete; next D02.C.02 Data Model & State Management.

21 December 2026 · D02.C.02 Data Model & State Management approved (5/5). We retained SDH/SCH/Robot Logic/SSM ownership rather than duplicating robot business logic in Web. Registry metadata, changing Live Data and coherent Domain Objects are separate; requested/authorized/applied/measured independent. Explicit source/validity/freshness, no automatic TEST fallback; one selective Frontend Store and shared subscriptions, independent acquisition/delivery/rendering, 1 Hz baseline with individual overrides and immediate critical changes. [Detailed design](Build_Development/01_Operator_HUD/DataModel.md). No code, application runtime or physical test. Next D02.C.03 communication/API/WebSocket; exact wire formats pending.

21 December 2026 · D02.C.03 Communication / API / WebSocket approved (5/5). Chose distinct WSS State and Control paths in one Backend rather than sharing a potentially congested outgoing queue; video independent, REST for non-operational requests. Agreed protocol envelope/versioning, per-stream sequences, REST codes/async queries, snapshot/delta and current-state resync rather than replaying obsolete telemetry. State heartbeat/timeout (1/3 s) and size caps are provisional, not protective timing. [Detailed contract](Build_Development/01_Operator_HUD/Communication.md). No server code or runtime/hardware tests yet. D02.C.04 next: command authorization, control ownership, timing and Developer exit semantics against B.10.

21 December 2026 · D02.C.04 Commands / Authorization / Control Ownership approved (6/6). Owner reconfirmed common Logout only; removed conflicting Developer exit REST endpoint. Server-managed sessions, SCH registry, lease separate from execution owner, atomic safe handover, discrete request/operation tracking and no blind repeat. Retained existing timing candidates and introduced a Pi-issued short freshness window to reject delayed buffered control commands without cross-device clock assumptions (250 ms lifetime, 100 ms renewal; both initial software/bench settings). Protection independent of ordinary queue/transport, explicit recovery and fresh gesture. [Detailed contract](Build_Development/01_Operator_HUD/CommandControl.md). No actual execution or safety/physical stop qualification; next D02.C.05 Video & Media Pipeline.

21 December 2026 · D02.C.05 Video & Media Pipeline approved (5/5). Chose WebRTC/H.264 primary candidate and MJPEG diagnostic fallback with local-only direct connectivity. Owner proposed automatic highest-available-quality CAM05 recording from authorized MAN/AUTO START to confirmed FINISH, independent reduced live stream. Added Record Mission Video (default OFF, fixed at START, PAUSE and Detailed Inspection continue), native streamcopy if verified, segments with explicit completion/gaps and priority for primary photos. 720p30 NORMAL, 360p15 LOW, 1080p30 HIGH, custom. [Detailed contract](Build_Development/01_Operator_HUD/VideoMedia.md) and mirrored baseline/Settings/Mission updates. Actual 4K30 source, simultaneous record/live/inspection/navigation workload, codec, latency and G1–G3 unverified. Next D02.C.06.

21 December 2026 · D02.C.06 Storage / Mission / Server Sync approved (6/6). Owner confirmed Pi 5 SD card as additional isolated test medium and automatic external drive detection with unique export directory and original hierarchy preservation. Agreed durable acquisition, SQLite catalogue, versioned Manifest, direct incremental HTTPS sync, verified receipts and export, capacity reserve and explicit cleanup only with an available verified external copy. [Detailed contract](Build_Development/01_Operator_HUD/StorageMissionSync.md). No runtime or hardware verification. Next D02.C.07.

21 December 2026 · D02.C.07–08 approved; owner noted redundant repetition of earlier design. Consolidated terminal/offline/network/deployment and reaffirmed A.08 roadmap instead of adding new conceptual stages. D02.C complete; D02.D authorized. First HUD-00 startup preview source added with approved provisional robot illustration, ten UNKNOWN indicators and explicitly development-only Backend status; loopback read-only, no physical commands. Auxiliary backend smoke passed (not target versions); Pi frontend build, runtime, browser and all G1–G3 still unverified. Next Pi idle reference and first preview launch.

21 December 2026 · Initial HUD-00 target build stopped at TypeScript TS2882 for the CSS side-effect import. Cause: initial declarations covered SVG only, not Vite client asset types. Replaced the custom declaration with the standard vite/client reference. No dependency change. Rebuild on Pi required; correction not yet verified.

21 December 2026 · Owner confirmed corrected Pi build and first HUD-00 desktop preview launch with screenshot: development Backend reachable, robot state unknown and subsystem icons UNKNOWN. TS2882 fix confirmed. Owner rejected temporary robot illustration and requested humorous construction placeholder; replaced with OPENING SOON / Some assembly required, leaving approved source layout/artwork in documentation. Replacement build and tablet checks still pending; no G1–G3 or physical verification.

21 December 2026 · Owner confirmed temporary HUD-00 sign works and asked to continue. Added first HUD-05 Computing preview with actual Linux CPU counters, RAM/swap, uptime/load, optional fan/temperature and root filesystem storage. Temporary read-only navigation from HUD-00; remaining tabs disabled. No simulated readiness or commands. Auxiliary backend smoke passed for OS snapshot, existing endpoint/static root and loopback restriction; target build, sensor readings and browser checks pending. Not full D.08 or G1–G3 validation.

21 December 2026 · Session close. Owner confirmed HUD-05 Computing rendered with real Pi 5 Model B Rev 1.1 OS data (screenshot at 03:47 local): CPU 1%, 47.4 °C, fan 2215 RPM, RAM 1.07/7.87 GiB, swap 0/2 GiB and root free 871.15/916.54 GiB. First attempt to restart Uvicorn failed with address already in use because the previous development process still occupied 8000; stopped prior process and successfully launched the updated version. These are desktop preview observations, not controlled load/thermal benchmarks or G1–G3 qualification. Target first frontend build TS2882 corrected and verified; both HUD-00 Opening Soon and HUD-05 Computing confirmed. D02.C complete; D02.D started. Next: authenticated connection/shell and common data contracts, then remaining roadmap. Owner confirmed nine human hours total for 21 December, one Worklog row, project aggregate 227 h; no new purchases reported. Ended with clean shutdown requested.

21 December 2026 · Resumed D02.D to view as many HUD screens as possible on iPad. The existing loopback restriction prevented direct tablet access. Owner established a Windows CA with its private key nonexportable, signed a short-lived server leaf for the development LAN address, transferred server material to Pi outside Git, and verified chain, SSL server purpose, IP SAN and key-pair match with OpenSSL. Owner confirmed installing the public CA on iPad. Approved HTTPS read-only development access, password login/logout, server sessions and API guard (APPLY). Added opt-in LAN mode and retained default loopback mode; no hardware dispatch or operational authority. Auxiliary negative and session tests plus actual local Uvicorn TLS smoke passed using disposable credentials. Target build, authenticated Safari access and G1–G3 remain pending. See [handover](../web/Developing.md).

21 December 2026 · Owner supplied Pi 0.0.2-dev iPad login, startup and connection dialog screenshots. Safari initially warned of invalid certificate; owner later reported resolution, exact remedy not supplied. Kept shared home LAN for development; future robot AP remains Communication work. Owner wants an operational six-digit PIN; discussed pairing and attempt restrictions, no change to existing preview password. Proceeded to HUD-05 nine-tab layout using approved reference graphics and diagnostic contracts: existing live OS computing, new protected Linux network interface data, overview links and explicit unknown hardware/event state, no invented TEST values or dispatch. Auxiliary backend endpoint/read-only/auth/logout regression checks passed; target frontend build, tablet layout/interaction and actual network values pending. See [handover](../web/Developing.md).

21 December 2026 · Owner reported HUD-05 nine-tab preview working without issues. Added HUD-02 Main HUD and HUD-09 Lighting Control source previews based on approved artwork/layout, explicit local TEST holds, gestures, mission state and lighting draft, retaining unknown measured values and authenticated read-only Backend. No physical dispatch, camera stream or actual mission; capture and detailed inspection unavailable. SVG parsed and source scope reviewed; target build, tablet review and G1–G3 pending. See [handover](../web/Developing.md).

21 December 2026 · Owner confirmed 0.0.4-dev build; requested Main HUD refinement before new screens. Approved smaller icon-based Status Tray including terminal battery TERM for eventual fullscreen terminal operation, compact transparent program controls and readings, equal joystick grips without moving anchors, matching Slide grip, and local Max Speed/Start Offset popups. Implemented the visual changes in HUD-02 only; terminal battery acquisition remains open. Test speed wheel uses five reference values, no operational limit or hardware dispatch; actual position/speed remain unknown. Build and visual/interaction review on iPad pending. [Handover](../web/Developing.md).

21 December 2026 · Owner reported 0.0.5-dev visual improvement. Requested clearer transparent outline actions, capture left, INSPECT/LIGHT/HOME right and PAN/TILT readings above HOME. Static reference image showed narrow side bands; its 4:3 aspect ratio with CSS Contain explains the possible bands in a wider viewport. Changed only TEST artwork to Cover, retaining future live video Contain. No physical commands, actual orientation data or target test evidence. [Handover](../web/Developing.md).

21 December 2026 · Owner reported 0.0.6-dev visual improvement and requested revised reach geometry: Object ID below left joystick, enlarged INSPECT upper left and Capture upper right, HOME/PTZ indication closer to right edge and beyond the resting PTZ ring area, unfilled outlined Max Speed popup. INSPECT placement encourages releasing manual input; confirmed standstill and authorized transfer remain mandatory independent of UI reach. Source only, no target visual or physical checks. [Handover](../web/Developing.md).

21 December 2026 · Owner described 0.0.7-dev as almost ideal. Approved same-size mirrored INSPECT/Capture nearer respective edges, lower shared vertical position, larger LIGHT upper right, HOME/PTZ slightly lower and a return from transparent speed popup to the common opaque parameter-panel style. No changes to parameter semantics or operational control. Target build and tablet verification pending. [Handover](../web/Developing.md).

21 December 2026 · Owner reported 0.0.8-dev excellent and requested final Main HUD visual alignment. Aligned HOME with Capture/LIGHT, lowered LIGHT slightly, and replaced unequal font arrow glyphs with identical rotated outline arrows on both joystick grips. No changes to gesture logic or physical dispatch. Target review pending. [Handover](../web/Developing.md).

21 December 2026 · Owner accepted HUD-02 visual layout with no comments, prioritized normal entry flow and explicitly requested graphical six-digit PIN now. Reworked HUD-00 to render before sign-in, masked keypad and confirmed logout, menu ordering HUD-00/HUD-01/HUD-02. Retained existing private LAN TLS and session guard. Separate owner-provisioned PIN verifier and global five-failure/15-minute lock; old password verifier retained outside Git but no fallback. Lower PIN entropy accepted for read-only development only; operational enrollment, roles and lease remain pending. Auxiliary auth regression including simulated lock expiry passed, target build/provisioning/iPad not yet verified. [Handover](../web/Developing.md).

21 December 2026 · Owner accepted 0.1.0-dev PIN UI and restricted HUD-00 to Login/Logout plus minimal connection indication, removing Connection Settings and work navigation. Reviewed B.03 implementation gaps; operational synchronization, roles, profile provisioning and PWA remain open. Added HUD-01 local two-column TEST form, matrix, unknown progress/photos, two-step critical omission acknowledgement and local identity handoff to HUD-02. Confirmed session auto-enters Setup; no real registration, storage/media or physical dispatch. Target build and iPad review pending. [Handover](../web/Developing.md).

21 December 2026 · Owner reported the HUD-01 layout satisfactory but photo actions unavailable (intentional until import/storage). Found a HUD-00 navigation dead end after opening it with a valid session: Login remained disabled after shortcut removal. Corrected Login to recheck the session and restore previous working view without requesting the PIN; an invalid session requires fresh PIN and Setup entry. No change to Backend policy or photo implementation. Target regression pending. [Handover](../web/Developing.md).

21 December 2026 · Owner confirmed HUD-00 authenticated re-entry and approved returning to Main HUD from its startup visit. Requested navigation drawer styling and separate horizontal inspection/search lighting groups, with the mission bar removed from HUD-09. Refined icons/current-page/close control and compact symmetric lighting layout; preserved local draft and ownership semantics. Preview-only deviation from operational design: status indication does not replace PAUSE/protective stop access, which must be resolved before real AUTO/control. Target build and iPad review pending. [Handover](../web/Developing.md).

21 December 2026 · Owner accepted the drawer and HUD-09 layout. Added four passive forward-facing CAM05 search lamp glyphs (mirrored MID/FAR), with matching brightness-dependent transition on the lower beam diagrams, and moved Back to the upper-right. TEST indication retained below; no new light channels or physical feedback. Target build and iPad visual review pending. [Handover](../web/Developing.md).

21 December 2026 · Owner accepted CAM05 indication and requested next screen. Added HUD-03 based on approved Detail design: 400 ms INSPECT hold, local RUN→PAUSE, reusable gestures, Contain test artwork, SLOW DRIVE, vertical TEST zoom request and unknown actual/AF, disabled shutter, shared Lighting return and local zone restoration without reverting MID/FAR. No actual stop, speed enforcement, camera/AF/HOME or storage confirmation; G1–G3 and target verification pending. [Handover](../web/Developing.md).

21 December 2026 · Owner reported excellent adaptation on iPad A16 and identified inactive Detailed Inspection menu item and blue INSPECT contour at rest. Removed menu item to preserve approved hold-only entry; explicitly hid idle progress SVG (suspected closed-path dash seam), moved zoom left and increased shutter size. Compared accepted screens with design and recorded missing operational and UI requirements in [handover](../web/Developing.md). No additional functionality claimed or changed. Revised target tablet checks pending.

21 December 2026 · Owner accepted HUD-03 corrections and approved HUD-05 refinement plus HUD-04 preview; requested independent terminal battery TERM. Unified working tray and diagnostic menu, removed standalone Back/Logout, preserved Setup confirmation and Detail lighting context, restyled nine tabs and added read-only illustrative wheel selector. Added explicit TEST photo viewer entry, Fit/1:1, pinch/pan, context controls and in-memory annotations; no claim of captured/saved media. No new operational data sources or command authority. Source/asset review only; target build, touch and navigation checks pending. [Handover](../web/Developing.md).


21 December 2026 · Owner deferred internal Viewer refinements and reported residual desktop INSPECT progress rendering issue; requested lower tray labels, separated groups, audio slider and refined Lighting Back. Replaced only INSPECT progress rendering with independent CSS edge animation (cause not confirmed); grouped common 48 px tray, labelled terminal battery Remote, added session-local TEST volume and preserved diagnostics/TEST PAUSE. No hardware audio, new telemetry or command authority. Safari toolbar hiding / Home Screen web app suggested for target review. Source review only; target build and interaction acceptance pending. [Handover](../web/Developing.md).


21 December 2026 · Owner accepted visual refinements in 0.1.8-dev and requested next screens, with Viewer internal refinements deferred. Added HUD-06 five-layout preview from approved design: sample catalogue/tree, slot-derived completeness, read-only virtual files, filtered HUD-04 navigation and return, Export and Storage Management with no real transfer or deletion. Shared tray/drawer and Setup confirmation guards retained; Archive entry does not change TEST mission, PAUSE available in RUN and clean Viewer only in IDLE/PAUSE. Fixture-only invariant check passed (6 points, 23 expected slots, 20 accepted, 3 complete). No actual records, file operations or hardware qualification. Target build/layout/interaction review pending. [Handover](../web/Developing.md).


21 December 2026 · Owner accepted HUD-06 visually and requested continuation. Added HUD-07 six-tab preview from approved Settings design: draft/snapshot, TEST-only Apply/Discard, unsaved leave confirmation, Record Mission Video default OFF, per-camera MIXED/group edits, startup lighting separate from runtime and shared local volume. Reused wheel picker, preserved Setup/Detail guards and prevented auxiliary Back cycles. Actual hardware, network, appearance, config and privileged actions remain unimplemented; no new authority. Fixture helper checks passed; target layout/interaction review pending. [Handover](../web/Developing.md).


21 December 2026 · Owner accepted HUD-07 visually and requested Developer Console plus System Status Back. Implemented reduced four-tab Console as explicit read-only TEST layout behind locked authorization screen; no PIN collection or elevation, actual authority unknown, privileged actions disabled. Reused Computing service monitor, retained TEST PAUSE and existing access/mission guards. Restored System Status Back with immediate-caller return and detachment of prior incoming link when revisiting an ancestor; six isolated source-helper path checks passed. Target UI/build and operational qualification pending. All planned visual screens now present; Viewer refinements and runtime integration remain open. [Handover](../web/Developing.md).



## 2026-12-21 — Operator HUD documentation refresh

Owner supplied 41 iPad screenshots of 0.1.11-dev visual preview. Chapter 20 reorganized by HUD-00–09, previous SVG artwork retained, current TEST/OS distinctions and remaining work documented. Approved follow-ups: offline Turbine Catalogue, lightweight metadata/catalogue synchronization separate from original media transfer, direct thumbnail Viewer entry with existing guards. No runtime source, hardware or safety changes; no new tests or operational acceptance.

21 December 2026 · Resumed D02.D with a read-only audit of main at f7789bf. Owner approved building the data foundation before transport, roles and command integration. Introduced a single shared JSON registry and isolated Python reader/validator; no frontend copy, no temporary SDH and no runtime wiring. Initial 15 OS-oriented Data IDs use provisional 1 Hz / 3 s metadata. Explicit null and six logical types retained; authorization metadata grants no permissions. Ten isolated unit checks passed on the development executor; target and G1–G3 remain NOT TESTED. Existing UI and APIs are unchanged. Next: validity, provenance and freshness, then registered static TEST values and the shared store. See [handover](../web/Developing.md).

21 December 2026 · Owner reported 10 registry tests passed on Pi 5 (0.018 s), closing block D02.D.02. Owner approved validity, source, provenance and freshness contracts. Added isolated data-state module with seven validity states, source/provenance checks, per-ID monotonic freshness and separate measurement vs receipt age. Explicit source-loss replacement stays SIGNAL_LOST until replaced by a new sample; future transport must reject replay and handle generation changes. Static TEST records do not expire or imply a physical measurement. Sixteen new tests plus ten registry tests passed on development executor; Pi and actual integration remain pending. No API, HUD, dispatch, polling or dependency changes. Next agree TEST values/assignment and implement the fixture loader. See [handover](../web/Developing.md).

21 December 2026 · Owner reported 26 tests passed on Pi 5 (0.024 s), closing block D02.D.03. Approved 24 static illustrative values for Power, Motion, Navigation, Peripherals and Wi-Fi RSSI. Registry revision 2 contains 39 registered IDs, retaining all initial 15; canonical fixture on Pi and isolated loader require the complete assigned LIVE set independently of reachability and reject conflicts, unknown IDs, duplicate keys and invalid values before exposing a mapping. All fixture records are TEST/FIXTURE, no physical measurement time or readiness, authority, mission or capture claims. Ten new fixture tests and all 26 preceding tests passed on development executor; prior registry test revision expectation updated for the intentional revision increment. Actual source assignment, routing and UI integration, target tests and G1–G3 remain pending. See [handover](../web/Developing.md).

21 December 2026 · Owner reported 36 fixture/contract tests passed on Pi 5 (0.053 s), closing block D02.D.04. Approved isolated shared Web State Store foundation using standard React useSyncExternalStore. Implemented Registry/Telemetry only, immutable cached snapshots and source assignments, selective subscriptions, atomic validated batches, bounded latest-state cache, full synchronization invalidation and reset; no global singleton or changes to existing UI/drafts. Fifteen Node tests passed on executor Node 24.24.0, including a repeated 500-update case, 36 Python tests passed again. React provider is not mounted, target TypeScript/build and runtime integration remain untested. Future gateway must supply authoritative source assignments and admit fresh generation/sequence, no stale replay. No new dependencies, source selection, role/lease, API or hardware control. Next subscription/update policy. See [handover](../web/Developing.md).
