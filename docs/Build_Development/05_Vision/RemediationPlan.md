# SubS05 — Audit remediation and development sequence

Date: 26 December 2026 · Audit baseline: [723d682](https://github.com/AnyDr/YouRick_A/commit/723d682eaab9f7d2ab92ef1285d74b5406189b52)  
Status: audit accepted; owner requested this plan and a return to the shared system core before further peripheral expansion. **Planning only; each implementation block, contract change and physical test requires separate approval.**  
Sources: [accepted audit](Audit.md), [§03 Storage](../../en/03_Storage.md), [§16 Safety and Diagnostics](../../en/16_Safety_and_Diagnostics.md), [§19 Software Architecture](../../en/19_Software_Architecture.md), [§21 Robot Logic](../../en/21_Robot_Logic.md), [approved Mission Lifecycle](../01_Operator_HUD/MissionLifecycle.md). This plan governs future sequencing; [previous ImplementationPlan](ImplementationPlan.md) remains the evidence/history of earlier steps. It does not replace approved runtime/design contracts.

## 1. Decision and scope

Freeze multi-camera expansion and supplementary Vision features at the current stop point. The foundational robot command, state and mission model was not completed before peripheral implementation. Correct dependency order, not the entire codebase. Existing Web authentication, role/lease, Control Channel, YCL, durability, Media and native provider implementations remain reusable where verified. Do not copy CAM01 BENCH orchestration across five cameras or add provisional frontend/gateway authority.

The first useful **limited CAM01 milestone** (R04) is:
1. Show actual CAM01 live video in MainHUD on the tablet with valid source/health and independent Control Channel.
2. Authorized operator presses the real camera button, receives a truthful final capture outcome and durable storage acknowledgement.
3. Full native-resolution photograph and metadata survive restart, are visible as a real archived photo and can be opened on the tablet at original image dimensions with 1:1 zoom/pan, not a thumbnail or preview frame.

This milestone is bounded by the core and shared storage foundations below. It does not require the other four cameras, AUTO, navigation or motion dispatch, full multi-camera panorama, production Mission Video, final server sync or optimization of the entire processing pipeline. Without real position/lighting telemetry, use the approved TEST/Development distinction and mark fields unavailable; never present the test as a completed operational inspection. The owner-visible archive entry must be real and durable, visibly segregated as TEST; production archive and manifest acceptance remain R06. No hardware movement or lighting control enabled as part of this milestone.

## 2. Target responsibility boundaries (R01)

Owner approved strict adherence to the original §§18/19/21 architecture and the ordered R02 sub-blocks below (see [Audit — owner decision](Audit.md#owner-decision--architecture-precedence-and-development-order-26-december-2026)). This is not authorization for subsequent implementation blocks or for deviations from the original architecture. Preserve the §18 integration milestones; R04 is an independent restricted CAM01 bench check, not M1 or operational Vision integration.

Do not add another independently authoritative registry or a camera-specific state machine that duplicates general Robot Logic. Names below refer to existing intended components under §19/§21, not new service mandates.

| Component | Authority / owned state | Must not own |
|---|---|---|
| Robot Logic | Mission identity/context, independent Mission OPEN/CLOSED and Program IDLE/RUN/PAUSE lifecycles, Capture Point membership and completeness, planned/additional/recapture semantics, FINISH coordination. | Native handles, Web role management, storage commit implementation, physical safety decisions. |
| SCH / command path | Canonical command catalogue/dispatch, admission result and correlation, active intent/authority context, cancellation/timeout/reconciliation; one authoritative interpretation of command and lease policy. Existing Web authentication supplies verified identity/lease facts. | Invented physical confirmation, private mission copy, independent role rules in every gateway. |
| SSM | Safety/inhibit state and permission for relevant physical action, priority of protective stops, distinction of unsupported/not yet qualified inputs. No positive assumption from missing data. | UI rendering, automatic recovery authorization, media file transactions. |
| SDH / Data Registry | Shared state projection and data contracts: source, unit, value, sample timestamp, validity, revision and freshness; first tick after session/link establishment; change publication, independent health per resource. Owners produce observations; SDH distributes authoritative facts. | Acting as a second writer of provider, mission or command state; using TEST as a substitute for unavailable LIVE. |
| Vision / Camera Manager / Provider | Logical binding/capabilities, exclusive device ownership, per-camera lifecycle/native calls, bounded latest-frame preview, per-attempt execution observations, raw acquisition and confirmed release. | Acting as mission coordinator or system authorization owner, direct Web state or shared database ownership. |
| Storage Service / Catalogue | Admission/reservations, durable operations, original/metadata records and receipt lookup, reconciliation, immutable archive/manifest and later sync/retention. One writer boundary per authoritative catalogue. | Native camera control or deciding whether a robot command is permitted. |
| Image Processing | Bounded work execution, deterministic recipe identity, output/quality evidence; storage publication through defined interface. | Separate authoritative archive or duplicate source retention rules. |
| Web Backend / HUD | Authenticate users, submit intents through shared gate, subscribe/read state, mediate authorized streams/media, render presentation and user inputs; retain existing control UX. | Turning an HTTP or UI state into physical authorization, shadow mission/command lifecycle, false live telemetry. |

Process/thread layout follows fault isolation, native library constraints and measured cost; logical boundaries do not require a separate daemon for every box. Use one canonical state representation per owner, shared command contract with stable request ID, operation/attempt IDs and generation. Define the command lifecycle explicitly: receipt of intent, admission/denial, queued/executing where applicable, durable completion/failure, cancelled/unknown and reconciliation. Exact states, transitions, timeouts, ownership of clocks, persistence, API and safety preconditions are R01 deliverables, not new final contract in this plan. Acknowledgement of admission never implies exposure or durable commit. No automatic replay of physical actions on restart; reconcile original identity before retry. Safety-related motion dispatch remains unavailable until its own qualification under M1.

## 3. Prioritized implementation blocks

Blocks are dependent gates, not parallel code authorization. P0 findings are addressed before scaling; P1/P2 items needed for those gates are resolved with them. Lower priority items that affect acceptance are pulled forward; cosmetic/optimization debt stays behind the critical path. No code change without the usual scope, affected files, risk and acceptance review.

### R00 — Baseline and stop-work checkpoint (documentation only)

- Preserve audit and evidence at audited revision; distinguish current remote HEAD from unverified Pi deployment. Record all 47 findings as open.
- Read-only inventory of actual Pi services, environment roots/sockets and previous D.4 final rollback status before any new interactive session; compare actual repository revision and service processes. Do not replace unrelated existing Media root or remove files blindly.
- Stop V06.B.1 before unapproved MIME fix and remaining camera scale. Do not reopen passed tests gratuitously; use them as non-regression baseline.
- Deliverable: audit and remediation plan linked by the relevant subsystem and project handovers. R00 acceptance is documentation publication only, not hardware readiness.

### R01 — Shared architecture and contract review (P0; design gate)

Owner checkpoints: [M1 Core Integration](../04_Core_Integration/Developing.md), [Robot Logic](../08_Robot_Logic/Developing.md), with Storage, Vision and Web affected. Start here for next engineering session.

- Inventory actual current state owners, existing Web control ownership/permission data, Data Registry, YCL message envelope/transports and Storage schema. Mark implemented vs. target, local-only vs. remote and transitional BENCH mechanisms. Map every command producer and intended consumer; include motion, light, navigation, maintenance and future camera nodes without implementing their handlers.
- Specify common command/state boundaries in §19/§21/approved Mission Lifecycle: SCH, SSM, SDH, Robot Logic, Storage; create a minimal cross-component state/command contract with exact ownership and precedence, no hidden duplicate authority and no generic framework detached from real use cases.
- Define scope, allowed operations, role/lease/inhibit/revocation, missing input policy, deadline/cancellation/restart/uncertain-outcome semantics. Define operation IDs and idempotent admission versus physical execution versus durable ACK. Review YCL/Protobuf reuse; compare simpler alternatives only against documented requirements and failure modes.
- Specify authoritative Mission → Capture Point → attempt/frame/media identities and per-member completeness, with approved lifecycle (including TEST when unregistered MAN, not invented production missions). RESUME, FINISH and stop semantics must remain consistent with D02.B. Reconcile §21 older capture JPEG wording with V05.A; this is a design discrepancy, not license to change policy. Clarify 680 frames vs stations, expected latency, quality, capture frequency and acceptable processing duration with owner.
- Define per-component failure domains, independent observation/readiness and local/remote time domains. Specify actual telemetry source/validity and limits for shared-state changes; state projection shall not refresh measured timestamps on query.
- Deliverable: approved ownership/command/state/mission/storage contract and dependency diagram, exact proposed changes and non-regression gates. Update authoritative design chapters in EN/RU only for specifically approved deviations. No physical handlers or new service layout assumed.
- Primary P0 design: VIS-001–006; related VIS-014, 016–020, 035, 036, 040, 041. Later stages implement and verify them. Exit only after approval of R01, including minimal R02 implementation scope.

### R02 — Implement minimum common command/state/mission core (P0)

R01 direction approved by owner on 26 December 2026: original architecture is authoritative. Sub-blocks, in order (see current checkpoint below; each subsequent implementation requires owner approval):

| Sub-block | Scope |
|---|---|
| R02.A | C++17 build/toolchain and minimal bounded native YCL transport with actual C++ ↔ Python interoperability on Pi. Existing schema and Python behavior unchanged; no operational commands. |
| R02.B | SDH using existing Data Registry, one owner per source, coherent snapshots and freshness. |
| R02.C | Command Registry and SCH, bounded command admission and dispatch according to §19.G. |
| R02.D | Move the existing Control Ownership/Lease authority into SCH without a secondary authoritative copy; preserve the approved Web UX. |
| R02.E | Independent SSM restrictions and verified readiness semantics; no assumption of physical safety. |
| R02.F | Basic Robot Logic, mission/program/point identity and authoritative transitions according to §21/D02.B. |

Scope is a reusable system-level vertical slice, not all robot functions. Preserve working Web auth/leases/Control Channel, network management and isolated maintenance; bring the relevant admission/state ownership into shared contracts rather than cloning those mechanisms. Explicitly document where physical safety cannot yet be verified.

- Implement canonical state/command routing with authoritative SCH admission and SSM restrictions, stable IDs, bounded lifecycle and failure/restart reporting. Authentication and operator lease are inputs, not replacements for SCH decision. Provisional capture fence remains until the successor is verified; fail closed during migration. No untested motion enable or physical stop claim.
- Implement minimal Robot Logic state and identity required by manual camera use, TEST/Mission segregation and Capture Point/attempt model. Real registered Mission/Program transitions implemented only to approved scope; production multi-camera sequencing and FINISH completeness cannot be marked closed by a one-camera test.
- SDH authoritative projection with source/validity/time/health, distinguish unsupported, unavailable, stale and TEST; project command facts and camera health through existing Data Registry/transport. Initial full-state sync; Web/HUD consume, not own, system state.
- Introduce stable command lookup/reconciliation interface; durable completion receipts still belong to Storage (R03). Define endpoint identity/trust and authorized control separate from read-only observations. Observer can watch video/current permitted inspection media, never trigger capture. Full historical archive access remains existing approved role policy.
- Tests: unauthorized/missing permits, lease revoke and epoch/restart, explicit unknown transitions, duplicate identifiers, no physical action on restart, single authority, coherent initial sync and Control Channel non-regression. Fake executor/isolated test only until R03.
- Primary VIS-002, 003, 004, 016, 018, 020, 035, 036, 040, 041. VIS-002/003/020 remain partially open until durable multi-member/mission integration in R03/R05/R06. AT01, AT02 (core semantics), AT06 (core portion). Acceptance: approved core actually used by exercise path, not two competing implementations.

### R03 — Shared Storage boundary and CAM01 execution readiness (P0/P1)

Requires R02 minimum contracts. Keep existing catalogue/publication durability where justified; migration must preserve evidence, IDs, SHA-256, immutable results and working sources. Establish one writable storage owner, separate camera owner/fault domain. Decide whether existing processes can be separated by a narrow in-process boundary or require a supervised process; choose the smallest sufficient solution. No independent storage database per camera.

- Implement bounded admission, reservations, immutable result publication and durable receipt lookup through Storage. Read-only queries must never require native owner or startup mutation. Enforce namespace/root, request idempotency, durable replay and no false ACK. Respect disk reserve, return usable pressure/readiness diagnostics.
- Define recovery for admitted/sealed/unsettled operations, file/DB mismatch, crash before/after commit and lost response; no abandonment of unresolved evidence. Provide explicit operator reconciliation, bounded automatic recovery and safe independent diagnostic/preview operation when possible. R02/SCH owns ambiguous command state; never retry an uncertain exposure as if known unstarted.
- Keep one physical CAM01 owner, enforce verified binding/exclusivity (including probes), explicit readiness and health; bound native acquisition/cancel/cleanup/restart. Distinguish settled AF failure from uncertain native owner; allow preview recovery only on confirmed safe settlement. Maintain generation fencing and actual acquisition/sample time.
- Fix status/read path and remove necessary private storage access in affected critical path. Distinguish true sensor observation from IPC response. Diagnostic query and media read remain separate from admission.
- Minimal reproducible isolated service/config lifecycle for R04: correct system Python/provider and Web venv, validated roots, endpoint permissions, process readiness, bounded stop and exact rollback. Existing deployment/maintenance fault boundary preserved. Full install/autostart/remote hardware deployment is R07.
- Primary VIS-001, 005, 006, 008, 010, 012, 015, 017, 023, 030, 033, 034; jointly close VIS-020. Subsequent R05 tests validate the broader failure-domain claim. AT03, AT04, AT05, AT06, AT07, AT08. Exit: proven bounded single-camera/Storage lifecycle with fake and target isolated tests, no pending unsafe ambiguity and documented cleanup. Do not mark unrelated production capabilities accepted.

### R04 — CAM01 diagnostic preview, manual photo and full-resolution test result (restricted milestone)

Requires sufficient R02/R03 authority, isolation, durable capture and read path acceptance. Resolve current iPad integration only after these foundations; do not resume broader V06.B.1 or camera scaling automatically.

Owner correction (26 December 2026): HUD-02 reserves its only video surface for CAM05 (course/PTZ), as originally specified in §20G. No inspection-camera selector, and never substitute CAM01 for CAM05. The existing illustrative background is explicitly TEST until CAM05 is integrated; a real operational loss must be reported, not masked by the illustration. All individual-camera diagnostic video and test capture belong to the existing HUD-05 Vision tab. One compact horizontal topology row: CAM05 left and CAM01–04 right, visually separated; interactive per-camera indicators with approved validity/status colors. Each opens a modal for only the selected source, with the established camera/photo icon and Close as its two buttons. No live data is invented for absent cameras. The remaining five camera status cards use a common compact layout and field semantics; fit the agreed tablet viewport in normal orientation, with responsive fallback and no inaccessible controls. Keep the existing MainHUD panorama action unchanged and disabled until actual authorized panorama capture. The old MainHUD-specific B.1 acceptance script is superseded and must not run against the operational runtime.

**R04.A — diagnose and restore video**

- On the same verified deployment and session in the new Vision diagnostic modal, determine whether the previously reported iPad SIGNAL LOST persists alongside the Firefox reference. Instrument status/auth, HTTP response/header, body/chunk arrival, frame boundary parsing, JPEG decoding, canvas rendering, timing and visibility/abort/retry. Distinguish no frame, stale generation, protocol, decoder and permission failure. Keep logs bounded and free of credentials/media contents.
- Determine actual browser behavior before choosing transport or altering Content-Type. Current multipart parser and exact header/geometry are candidate failure points, not established cause. Prefer the simplest standards-compatible path that passes real Safari and desktop tests while maintaining freshness/authorization/slow-reader bounds. Compare alternatives only if evidence requires; no blanket switch to a different streaming stack.
- Use authoritative camera health and separate local rendering health, accurate capture pause, signal loss and reconnect. Keep one selected stream per viewer and one shared encode source. Existing Control Channel and roles must remain functional; no fake motion telemetry or false LIVE badge. Test Firefox, real iPad Safari and later Chromium/Android WebView as target devices become available.
- Primary VIS-013, 038, 039, 043, 044; integrates VIS-040/041 and VIS-037 demand policy as appropriate to the one-camera scenario. AT11, AT12 (single camera). Exit: real iPad sustained live view and recoverable interruption, measured source/render age plus no stale-as-live. If not achieved, milestone remains open.

**R04.B — per-camera diagnostic photo and full-resolution result**

- Use the existing MainHUD photo button visual in the selected-camera Vision diagnostic modal, not the MainHUD panorama command. R04 qualifies one explicitly selected camera in non-mission TEST context, never a completed Capture Point. Owner revised the original Developer-only rule: Inspector and Developer holding required Control Ownership may request diagnostic capture; Observer remains read-only. Require SCH admission and applicable SSM restrictions with working inspection priority; separately approve visibility/access of the diagnostic panel for read-only roles. R05 extends the diagnostic intent to a selected camera set or all five without introducing a second command authority. Inspection/production controls not yet supported remain disabled.
- Authorized Inspector or Developer holding required control authority issues one diagnostic intent; verify both roles and denial for Observer and non-owner. Show admission, focus/acquisition/saving and actual terminal outcome. Confirm AF/quality status, native RAW 4608 × 2592 capture, metadata/telemetry validity (unavailable when not measured), Storage commit/ACK and source IDs. Show failed/unknown outcome truthfully; repeated request ID returns existing result without repeat exposure. Review capture failure and camera preview resume.
- Record original DNG and contemporaneous metadata durably in an isolated diagnostic TEST root with a distinct directory per capture and camera identity, using the single Storage authority/shared catalogue. Do not mix these results with working mission archives or counters, do not introduce a second catalogue or independent HUD filesystem writer. Directory naming, manifest and receipt contract belong to R03 design. Expose the committed diagnostic result by authorized Media ID, with provenance and a visible TEST label, through the existing full-resolution read/MediaViewer path (not an additional button in the two-control diagnostic modal). A viewable result must be a durable, immutable, decodable full-resolution derivative linked to source; use the approved V05.A photo format choice (JPEG or AVIF) after qualification. Prefer the simplest browser-compatible full-native-dimension render from the retained DNG; no thumbnail upscaling. Agree actual quality/codec settings, color processing and whether additional lossless viewing is required; do not imply RAW can be displayed without rendering or JPEG is lossless. Keep DNG untouched for maximum source quality; derive at full 4608 × 2592. R04 may render one image on demand/within bounded post-capture work; use existing qualified code as a starting point, not automatic TIFF archive policy. If final derivative fails, preserve original, report pending/error; do not label archive ready. No server-confirmation/cleanup shortcut and no new destructive retention rule.
- On actual iPad, open the real captured file by authorized Media ID, display full native dimensions, permit zoom/pan at 1:1 source pixels, verify visible detail (tablet physical display need not show all pixels simultaneously), hash/source linkage, correct orientation/color and no fallback to test SVG. Use thumbnails only for listing. Verify reload/restart and repeated query return the same result. Observers permitted current inspection media only as approved, no historical rights expanded.
- Minimum prototype quality check: native dimensions, successful decode, exposure/focus observation, visible representative detail; not proof of final inspection quality. Full quality thresholds and workload qualification remain R05/R06. No need to run an hour of automatic inspection or finish processing all 680 images in R04.
- Primary VIS-045; initial VIS-011 and VIS-025 archive slice, VIS-009 profile/quality constraints and VIS-014 metadata validity. AT13, plus durable/replay/read-only portions of AT04–08. Owner acceptance on real tablet: successful photo button → correct durable isolated diagnostic result → full-native-resolution viewing, independently of live stream and without unauthorized physical action.

**Stop and review at R04.** Deliver evidence, identify remaining restrictions and obtain decision on starting multi-camera work. V06.B.1 only closes if its actual agreed test conditions are met, not because R04.B succeeds. R04 is a maximum immediate scope, not approval of R05–R07 implementations.

### R05 — Camera scale and multi-camera execution (P0/P1)

After restricted CAM01 milestone and P0 boundaries verified at single-camera scope, and only after owner approves hardware/scale scope.

- Stable CAM01–CAM05 logical bindings and capability/health registry; qualify actual mapping for two CSI/remote/USB candidates against approved hardware. Do not assume identical provider controls. Confirm each device owner, independent course camera requirements and network/USB bandwidth; no fixed per-client limit inherited from two-viewer prototype. Implement selection/subscription against shared state, one encode per required source where supported.
- Remote node contract: unique node/boot identity, authenticated endpoint as required, receiver-local deadlines and clock synchronization with uncertainty, generation/capture IDs, bounded spooling and transfer reconciliation, safe independent restart. No cross-host direct monotonic comparison. Verify actual sensor time mapping and exposure-time metadata.
- Extend diagnostic Test Capture selection: opened camera selected by default, compact independent camera toggles and Select All per Lighting Control interaction, distinct selection/availability indicators; one preview source and only Photo/Close action buttons. Freeze explicit target set on admission; Select All means all five configured cameras, with unavailable targets explicitly reported rather than silently omitted. Check readiness before exposure, retain individual durable successful captures if execution partially fails, report per-camera outcomes under one request ID, and do not replay uncertain exposures. Qualify actual concurrency and measured exposure timing against resource limits; no implied hardware synchronization. This is diagnostic TEST, separate from operational panorama semantics.
- Extend shared Capture Point coordinator to required four inspection cameras when approved; CAM05 course/video independent, preserve partial point state, retries and provenance. Coordinate stopped capture/confirmed telemetry and lighting via Robot Logic and SSM, never claim actual motion or pose when unavailable. Test failure of one camera without loss of other independent streams/storage/control.
- Qualify bounded adaptive/manual exposure, AF, WB and capture quality on actual blade-representative targets, distances/lighting and motion/stop conditions; define criteria and operator retake logic. Avoid a new adaptive lighting controller in Vision.
- Measure one/two/five cameras progressively, one selected source per each of up to five terminals (1 Inspector, 1 Developer, 3 Observers); additional simultaneous subscriptions only if approved. Include simultaneous read/preview/capture, slow clients and Control Channel load, source drops/latency/gap, CPU/RAM/NVMe/USB/CSI/ISP/network/temp/throttle. Establish thresholds before test, compare to no-video baseline. Qualified limits constrain scheduling.
- Primary VIS-007, 009, 011, 014, 019, 037; broader closure VIS-002, 003, 006, 008, 010, 012, 013, 015, 016, 018, 039, 040. AT02, AT03, AT09, AT10, AT12, AT14, AT15. Exit: qualified hardware and fault isolation at agreed scale, no false mission completeness. Additional camera/remote-node availability remains owner-dependent.

### R06 — Processing, complete mission archive, sync and resource efficiency (P1/P2)

Design and isolated benchmarks may be prepared earlier without changing admitted runtime behavior; operational processing scheduling follows shared ownership, actual capture workload and owner-approved priorities. Do not block R04 on full production processing.

- Confirm real mission throughput/duration target: ~680 originals/60 min means ~5.29 s/frame equivalent, measured current processing ~10.67 s/frame. Agree acceptable post-FINISH duration. V05.A currently specifies batch after FINISH; any background processing during inspection requires explicit tradeoff and qualification that capture/control/thermal/resource gates are met. No automatic scheduling change based on estimates alone.
- Reuse LibRaw/ImageMagick only if measured quality, provenance and throughput justify them. Benchmark alternate recipes/format/compression and limited workers with matching quality tests; avoid gratuitous dependencies, TIFF intermediate copies and repeated native package queries. Measure CPU, peak RSS, disk writes/space, thermal behavior and failures. Consider one verified staging copy, preserve independent durable verification. Keep VM/process/library replacement targeted.
- Bind toolchain version to recipe identity/compatibility; persistent workspace ownership before expensive work; explicit incomplete scratch recovery. Implement scalable bounded queue including repeated mission job lifecycle, per-item retry/failure, safe continuation of independent tasks, global failure stop, read-only status. Do not drop historical provenance to bypass cap.
- Implement complete §03 V05.A pipeline: final immutable format, qualified quality checks and real Mission/Point metadata+manifest, provenance and retention; final result failure preserves originals. Server independently verifies current revision, IDs, sizes, digests and metadata before authorization for cleanup. HDD transfer alone cannot authorize deletion. Verify archive reader integrity age/identity and same-size corruption, without full rehash at every ordinary UI read.
- Simplify read access/API, hashing/copies and query plans after measuring; remove duplicate abstractions only with scoped approval and regression coverage. Migration and recovery preserve originals, receipts and stable media IDs.
- Primary VIS-021, 022, 024, 025, 026, 027, 028, 029, 031, 032, 047; jointly close remaining VIS-003, 011, 023, 030 and 033. AT16, AT17, AT18, plus mixed-load AT15/AT20. Exit: actual representative mission-scale job and storage tests meet agreed durability/quality/performance/resource budget; final archive and sync/retention policy validated. No claim of production archive from single TEST photo.

### R07 — Deployment, integration and final audit closure (P1/P2/P3)

- Complete repeatable configuration and supervised service deployment, readiness, shutdown, restart and rollback. Validate correct Python environments, system package versions, separate BENCH/Development/Production roots and access control, no leftovers or manual config ambiguity. Exercise failure injection and clean/unclean recovery while protecting operational data.
- Verify mixed load: all qualified sources, five terminals under role policy, representative inspection capture and storage, processing/recording only in approved combinations, critical control and safety paths. Browser matrix: Firefox, Chromium, actual Safari/iPad, target Android WebView; document any absent hardware or environment. Baselines for CPU/RAM, NVMe, temperature, FPS/frame age, control RTT/heartbeats, storage/recovery duration and resource pressure. No physical movement without relevant M1/SSM acceptance.
- Consolidate handovers into current pointers, keep audit IDs and test evidence in canonical documents, mark superseded BENCH code/config and remove only after approved replacement and non-regression. For debt not required by the accepted scope, record reason, actual risk, owner, mitigation and revisit trigger. No blanket closure based on PASS counts or implementation alone.
- Primary VIS-042, 046; retest remaining deployment and mixed-load P0/P1. AT19, AT20 and unresolved AT01–18. Re-audit contracts/source and actual target results independently; check all 47 unique IDs and reconcile severity changes with owner. Owner accepts closure/deferrals and separately decides production readiness.

## 4. Finding-to-work-package traceability

Each finding has one primary implementation work package for tracking; some need multiple gates. R01 defines P0 design first; R04 intentionally implements only a slice of final archive and quality. All findings OPEN at publication.

| ID | Priority | Primary | Closure evidence / disposition |
|---|---|---|---|
| VIS-001 | P0 | R03 | Single storage authority, independent camera producer; AT04/05/08/15. |
| VIS-002 | P0 | R02 | Core point/attempt model then R05 required-member orchestration; AT02/14/15. |
| VIS-003 | P0 | R02 | Authoritative identity/state then R03 durable linkage and R06 mission archive; AT02/05/18. |
| VIS-004 | P0 | R02 | Shared SCH/SSM admission and no shadow Web authority; AT01/06/20. |
| VIS-005 | P0 | R03 | Restart/reconciliation with preserved unresolved evidence; AT05/06/08. |
| VIS-006 | P0 | R03 | Independent host fault domains then R05 multi-camera proof; AT07/08/14/15. |
| VIS-007 | P1 | R05 | Dynamic verified binding and health; AT03/14. |
| VIS-008 | P1 | R03 | Exclusive local owner, R05 remote supervision; AT03/07/14. |
| VIS-009 | P1 | R05 | Qualified focus/exposure/WB profiles; AT10. |
| VIS-010 | P1 | R03 | Safe preview restore after settled AF failure; AT07. |
| VIS-011 | P1 | R05 | Quality/retake criteria after R04 minimum decode/detail; AT10/13/17. |
| VIS-012 | P1 | R03 | Bounded driver timeout/settlement/escalation; AT07/19. |
| VIS-013 | P1 | R04 | Accurate pause/age and course independence at scale; AT11/12/15. |
| VIS-014 | P1 | R05 | Exposure-time metadata and uncertainty, R04 validity; AT09/10/13. |
| VIS-015 | P1 | R03 | Bounded shutdown/restart, verified in R07; AT07/19. |
| VIS-016 | P1 | R02 | Observation timestamps distinct from query; AT09/11. |
| VIS-017 | P1 | R03 | Receipt/status separate from camera slot; AT04/06. |
| VIS-018 | P1 | R02 | Approved local identity/authority, deploy and remote test; AT01/14/19. |
| VIS-019 | P1 | R05 | Remote clock/epoch/deadline contract; AT09/14. |
| VIS-020 | P1 | R02 | Persistent authoritative outcome integrated with R03; AT05/06. |
| VIS-021 | P1 | R06 | Bounded workload and repeated mission records; AT16. |
| VIS-022 | P1 | R06 | Item failure isolation and explicit global stop; AT16/17. |
| VIS-023 | P1 | R03 | Pure read-only diagnostics independent of owner; R06 scheduler status; AT04/16. |
| VIS-024 | P1 | R06 | Agreed measured throughput/resource budget; AT15/16/17. |
| VIS-025 | P1 | R06 | Full archive/manifest/verified retention; R04 isolated archive slice; AT13/18. |
| VIS-026 | P2 | R06 | Measured digest reduction preserving verification; AT05/16/17. |
| VIS-027 | P2 | R06 | Reduced redundant staging I/O with safe identity; AT16/17. |
| VIS-028 | P2 | R06 | Verified cached native identity; AT16/17. |
| VIS-029 | P2 | R06 | Reproducible recipe and version identity; AT17. |
| VIS-030 | P2 | R03 | Durable ownership/scratch recovery contract; R06 native job tests; AT05/17. |
| VIS-031 | P2 | R06 | Supported common read API, no unnecessary reopen; AT04/16/18. |
| VIS-032 | P2 | R06 | Integrity age/identity and verification policy; AT08/18. |
| VIS-033 | P2 | R03 | Replace private Storage boundary access in critical path; finish processing in R06; AT04/17. |
| VIS-034 | P2 | R03 | Validated isolated configuration, full R07 deployment; AT19. |
| VIS-035 | P2 | R02 | Separate BENCH and operational dispatch state; AT01/20. |
| VIS-036 | P2 | R02 | One shared permissions decision, endpoint enforcement; AT01/12. |
| VIS-037 | P2 | R05 | Demand-aware resources respecting course/other live requirements; AT12/15. |
| VIS-038 | P2 | R04 | Typed tablet stage diagnostics; AT11. |
| VIS-039 | P2 | R04 | Source/generation freshness and bounded delayed frames; AT11/12/15. |
| VIS-040 | P2 | R02 | SDH camera state authority, UI projection R04/R05; AT11/15. |
| VIS-041 | P2 | R02 | Explicit namespace, no TEST as LIVE; R04/05 integration; AT01/13/20. |
| VIS-042 | P2 | R07 | Repeatable deployment/rollback and boot; AT19. |
| VIS-043 | P3 | R04 | One useful video status and classified error; AT11. |
| VIS-044 | P3 | R04 | Evidence-driven protocol/geometry compatibility; AT11. |
| VIS-045 | P3 | R04 | Actual authorized full-resolution media, explicit empty/error; AT13. |
| VIS-046 | P3 | R07 | Canonical current checkpoints and preserved evidence; documentation review. |
| VIS-047 | P3 | R06 | Query-plan/workload evidence, approved safe index migration or documented non-removal; AT16/18. |

## 5. Acceptance and debt policy

- A finding can be closed only when its required implementation boundary, relevant fault-injection/physical evidence and affected regressions have passed. Proposed thresholds must be approved prior to tests. State explicitly if verification is unavailable. Use existing regression suites and targeted additional cases rather than duplicating tests.
- R04 is a deliberately bounded usable subsystem demonstration, not production admission. R05–R07 remain mandatory to qualify five-camera operational use. Production safety and data-integrity P0 findings cannot be deferred as ordinary technical debt.
- Consider deferring measured noncritical optimizations (e.g. VIS-026–028, VIS-047), fixture cleanup outside live paths and broader handover deduplication (VIS-046) only with explicit owner disposition, evidence and revisit trigger. Never remove verified durability, auth, freshness or integrity checks for a benchmark alone.
- Record results against audit IDs and AT01–20 with revision, environment, commands, conditions, measured result, failures, dependencies, and remaining restrictions. No claim of implementation merely because a plan is written. Do not update old PASS statements to inflate scope.

**Current checkpoint:** R02.A accepted; R02.B native SDH/System Monitor, YCL cross-language/identity boundaries and deployed Web SDH cutover verified. Duplicate Web OS acquisition removed by owner approval; final cleanup target automated acceptance at `58a75cd` passed (335/335 Web, 184/184 Node, native SDH/Web loss/recovery, production build; all three services active). R02.B accepted for continued core development by owner; deployed HUD visual check remains open. See [Core Integration](../04_Core_Integration/Developing.md) and [Web](../../../web/Developing.md). R02.C Command Registry/SCH is the next design/implementation dependency, followed by R02.D–F and R03; each requires approved contracts and scope. No Vision audit finding is closed solely by systemic infrastructure. Return to camera code only when the necessary core and storage gates allow R04.

**R02.C implementation checkpoint:** Owner authorized the combined isolated Command Registry/SCH Core/CMD/EXEC/Protective integration slice; implemented in [core/sch](../../../core/sch/Developing.md). Native target build and acceptance at `48b4129` passed: seven Core groups, six SCH IPC and six YCL interoperability groups per Python runtime, YCL 60/60 each, both registry generators 6/6 and core runtime 11/11; all three deployed services active. R02.C target criteria passed; next R02.D Control Ownership migration. All results and authority in this slice are TEST only. No Web ownership migration, physical permission or audit finding closure. R02.D–F and R03 remain prerequisites to return to CAM01.

**R02.D.1 staged:** Owner authorized R02.D.1 isolated native Control Ownership, before Web cutover. Native SCH owns the bounded session references/lease/reservation/transfer state when the native TEST launcher is selected. No Web code or deployed services changed. R02.D.1 target IPC/build acceptance pending; R02.D.2 (actual Web adapter, trusted process activation, migration and removal of old ownership writer) requires separate approval. No Vision audit finding closed or physical permission granted. See [SCH native ownership](../../../core/sch/Developing.md#r02d1--native-control-ownership-staged). R02.E/F, R03 and R04 remain gated.

**R02.D.1 target evidence:** Pi `1cc8d61`: confirmed `/run` mounted `noexec` and `/var/tmp` on exec-enabled root filesystem; harness correction resolved native extension loading without changing mounts. Native build and CTest 2/2 (seven SCH Core and six Ownership groups) previously passed at `6249afc`, unchanged native code. Actual cross-UID/GID ownership IPC 4/4, SCH IPC 6/6 and C++/Python YCL interoperability 6/6 in each system Python and Web venv; YCL regression 60/60 each (1.069 s / 1.066 s); SCH and SDH registry generators 6/6 each, core runtime 11/11. All isolated SCH processes reported READY/CLEAN_STOP, both environments reported no hardware commands or persistent configuration changes; deployed SDH, Monitor and Web services active. Native logical ownership target criteria passed for isolated TEST scope. No operational authority migration, SSM/hardware readiness, physical command or audit finding closure. R02.D.2 separately gated; deployed HUD visual check remains open. R02.E/F, R03 and R04 remain gated.

**R02.D.2 approved / A staged:** [SCH supervised logical authority transport](../../../core/sch/Developing.md#r02d2a--supervised-logical-authority-transport-staged) adds supervisor-only adapter activation/retirement, fresh native instance and logical-only bounded async client; no physical or TEST command dispatch in the supervised mode. Pi preflight confirms private home dependencies require a dedicated Web deployment design, not widened permissions. Actual backend session/Control integration, policy/identity migration, cutover and legacy writer removal remain open. Local Core/Ownership 7+6, registry 6+6, runtime 11 and Python AST passed; target native/wire/client acceptance pending. R02.D.2, R02.E/F, R03 and R04 remain gated. No findings closed by this checkpoint.

**R02.D.2.A target acceptance:** Pi `d4ef040`: native GNU 14.2.0 / Protobuf 3.21.12 / libzmq 4.3.5 Release build PASS; CTest 2/2 (seven Core and six Ownership groups). Both system Python 3.13.5 (pyzmq 26.4.0, libzmq 4.3.5, Protobuf 4.21.12/cpp) and Web venv (pyzmq 27.3.0, libzmq 4.3.5, Protobuf 7.37.1/upb): SCH client 6/6 (0.034 / 0.031 s), supervised/native Ownership IPC 8/8, ordinary SCH IPC 6/6, C++/Python YCL interoperability 6/6 and YCL regression 60/60 (1.069 / 1.067 s). All isolated processes READY/CLEAN_STOP; no hardware commands or persistent configuration changes; deployed SDH, Monitor and Web active. R02.D.2.A target criteria met for the isolated logical-only mode, not actual Web session migration or operational authority. No Vision audit finding closed; R02.D.2 overall remains open. See [SCH handover](../../../core/sch/Developing.md#r02d2a--supervised-logical-authority-transport-staged).

**R02.D.2.B staged:** Owner-approved native Web session/Control integration; Observer → Developer does not displace Inspector or auto-take control. Direct BENCH capture/Power/Network dispatch excluded from the native mode. Preserve Network Transaction Engine and autonomous rollback, migrate its command admission to SCH under Developer-only verified safe maintenance state; remove isolated direct Web Power at cutover and implement original coordinated shutdown later. [Scope and verification](../../../core/sch/Developing.md#r02d2b--actual-web-adapter-staged). Target native Web acceptance and deployment remain open; R02.E/F, R03/R04 gated. No findings closed.

**R02.D.2.B isolated target gate:** Pi `a9b55a6` passed 344/344 Python Web, 185/185 Node and 12/12 isolated native Ownership/Web; all installed services active. [Details](../../../web/Developing.md#r02d2b--regression-infrastructure-target-evidence). Dedicated deployment/policy, actual Web cutover and legacy writer removal remain prerequisites before R02.E/F. No Vision audit findings closed; R03/R04 still gated.


**R02.D.2.C.1 staged:** owner approved progression from B. Real native logical-only SCH service, dedicated Web qualification identity, trusted supervisor and tested-boundary deployment tooling. Actual Pi HTTPS/WSS, capability and restart acceptance pending; no operational Web change, no Vision command or media migration, no hardware dispatch. Existing writer removal only after verified operational successor (C.2). See [SCH handover](../../../core/sch/Developing.md#r02d2c1--installed-logical-sch-and-dedicated-web-qualification-staged). R02.E/F and R03/R04 remain gated; no findings closed.

**R02.D.2.C.1 target evidence:** Pi `c5e8a9f` native build, CTest 2/2, Runtime 9/9, frontend build and installed HTTPS/WSS, dedicated capabilities, takeover/denial and fresh-grant restart tests PASS. Existing services unchanged/active; no hardware commands or physical execution. [Evidence](../../../core/sch/Developing.md#r02d2c1-target-evidence). C.2 operational cutover, actual terminal tests, automatic recovery, legacy writer removal remain open; R02.E/F and R03/R04 gated. No Vision audit findings closed.


**R02.D.2.C.2 staged:** Operational logical SCH/Web integration approved and staged; dedicated UID/root credentials, no legacy runtime fallback, direct Web Power/Network/BENCH capture disabled at cutover. Existing Network rollback preserved, current profile readable; no physical executor. [Cutover and target acceptance](../../../core/sch/Developing.md#r02d2c2--operational-logical-sch-cutover-staged). Local focused verification PASS; Pi actual operator endpoint/recovery/cold boot/HUD acceptance and legacy code removal remain open. R02.E/F and R03/R04 remain gated; no Vision audit finding closed.


**R02.D.2.C.2 target attempt:** Pi preflight/migration and native SCH startup passed, operational Web failed on valid systemd credential mode (ERR-005). Root cause confirmed by dedicated-UID probe; focused approved fix locally verified, target service/HTTPS/recovery/boot/HUD still unverified. [SCH handover](../../../core/sch/Developing.md#r02d2c2--target-cutover-attempt--err-005-correction). All subsequent gates remain closed.


**R02.D.2.C.2 operational acceptance PASS:** Pi `9579955` backend 355/355 and actual `SCH_OPERATIONAL_HTTPS_PASS` including read-only Network and automatic Web/SCH restart/recovery; all four services active, physical execution disabled. ERR-005 closed. Boot/HUD acceptance and legacy code cleanup remain prerequisites to R02.D closure. No Vision audit finding closed; R02.E/F and R03/R04 remain gated.

**R02.D.2.C.2 reboot startup acceptance PASS:** Pi `994e7e1` distinct boot ID, operational boot-check and all four services active. Actual desktop/iPad HUD and legacy cleanup remain R02.D gates; no Vision finding closure or physical authority.


**R02.D.2.C.2 compatibility correction staged (ERR-006):** HUD Control LOST and State initial/empty sync defects reproduced through production browser parsers; focused boundary fixes, diagnostics, Power capability fence, cross-layer acceptance and installed Web update procedure implemented. Native core contracts unchanged. Pi build/regression, real HTTPS/WSS and browser rendering checks remain required; no physical authority enabled. R02.D and subsequent R02.E/F, R03/R04 remain gated.

**R02.D.2.C.2 compatibility target evidence:** Pi `de235bc` full Web regressions (prior `4311e8d`), updater, native SDH loss/empty/recovery with browser parser, production build, atomic release and operational HTTPS/restart all PASS. Manual Control role and return timing confirmed. Final terminal-specific telemetry/disabled Power presentation and approved legacy cleanup remain R02.D gates. No physical commands or Vision finding closure.

**R02.D.2.C.2 HUD presentation follow-up staged:** owner accepted HUD-01–07 from iPad screenshots; corrected the existing diagnostic projection only, with segmented root capacity, evidence-scoped MEM/Service Monitor, partial validity and network-source distinction. Local frontend 193/193 PASS; target build, installed release and actual tablet verification pending. [Web Developing](../../../web/Developing.md#r02d2c2--hud-diagnostic-presentation-correction). No changes to Camera Providers, Vision Worker, Storage Service or physical dispatch. Camera-specific revision remains separately gated; no audit finding closure.


**Owner HUD checkpoint:** local frontend regression 194/194 PASS (six video/placement checks); actual production build, installed update and visual course-placeholder verification pending. Owner reports the `2b13e61` HUD presentation update generally works; full visual audit deferred until camera integration. Finish R02.D reviewed obsolete-path cleanup, then R02.E/F, R03 and R04 as above. MainHUD BENCH selection removed now; actual diagnostic panel/capture waits for R04. No new camera, Storage or executor integration authorized by the HUD-only correction.

**Owner diagnostic capture revision:** R04 single-camera and R05 selected/all-camera diagnostic capture authorized as requirements for Inspector and Developer with Control Ownership. Observer remains read-only; existing SCH/SSM gates and TEST isolation remain. Pi target frontend log for course-only restoration: 194/194 PASS, production build and controlled update PASS, four services active. Actual tablet visual verification remains deferred; next R02.D reviewed obsolete-path cleanup, then R02.E/F, R03 and R04. No new physical execution authorized.

**R02.D.3.A staged:** direct Web Power, Network switch/confirm and BENCH capture execution removed; compatibility endpoints deny and status remains read-only. Stale opt-ins cannot reactivate command paths. Local 44 focused tests PASS, native target regression/acceptance and bounded Web deployment pending. No change to root Network transaction engine or hardware authority. R02.D.3.B must remove the remaining Python ownership fallback, migrate dependent acceptance to native SCH and review obsolete qualification artifacts before R02.D closure. R02.E/F, R03/R04 remain gated; no Vision finding closed.

**R02.D.3.A target evidence:** Pi `6a56a8c` backend 342/342 PASS, native SCH build and Ownership/Web IPC 12/12 PASS, controlled Web update and actual operational HTTPS/browser-contract/role/recovery acceptance PASS; SCH/SDH/Monitor/Web active. Physical execution disabled, cold boot not repeated. R02.D.3.A target gate passed; R02.D.3.B Python ownership and obsolete-artifact cleanup remains open. R02.E/F, R03/R04 remain gated; no Vision finding closed.

**R02.D.3.B.1 staged:** migrated five-peer combined SDH recovery and Control acceptance to actual supervised native SCH, including per-phase heartbeat ACK and unchanged authority across SDH generations; explicit `--sch` binary required. Local AST/CLI/native-session tests 5/5 PASS. Target combined acceptance pending; no runtime, hardware or audit closure. Remaining Python authority deletion and obsolete artifact cleanup still gated.


**R02.D.3.B.1 target evidence:** Pi `1095ac3` combined native SDH/SCH/Web acceptance PASS; five State peers, native SCH heartbeat during SDH loss/recovery, browser contract and clean temporary service shutdown. Four installed services active, no persistent changes or hardware commands.

**R02.D.3.B.2 staged:** Removed legacy Python logical authority and local authenticated HTTPS fallback. Retained read-only loopback only; actual SCH exclusively owns Control. Migrated coverage to native C++ (nine groups) and real native Web acceptance, including Control-only loss/reservation and invalid old leases. Retired superseded standalone HTTPS/preview launchers; shared helper review remains. Local affected 137 Python and 67 Node tests PASS; target full regression, native acceptance and controlled installed Web update pending. R02.D still open for target verification and qualification/deployment dependency review; R02.E/F, R03/R04 remain gated, no audit finding closure or physical authority granted.
