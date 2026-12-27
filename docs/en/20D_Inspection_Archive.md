# 20D — Inspection Archive (HUD-06)

> V05.A supersedes earlier export rules. Archive cleanup requires current server verification under [§03](03_Storage.md) and explicit approval. HDD is transport only. Working sources follow the separate §03 policy.

[Русский](../ru/20D_Inspection_Archive.md) · English

> YORIK-A · Rev. 1.0 · Local catalog, completeness and export. Functional specification based on chapter 19.J and HUD-01–04; mockup values are illustrative.



## Current visual reference

> **Implemented visual reference · 0.1.11-dev · 21 December 2026.** Owner-provided iPad screenshots. TEST fixtures are not real robot measurements or operational permission. OS values, where marked LIVE · OS, were observed at capture time. Screenshots do not qualify hardware, control, transport, persistence or safety. Earlier SVG drawings below are historical design references, not current screenshots.

![Inspections](../assets/HUD/Screenshots/IMG_2278.png)

![Completeness](../assets/HUD/Screenshots/IMG_2279.png)

![Completeness — matrix](../assets/HUD/Screenshots/IMG_2280.png)

![Files](../assets/HUD/Screenshots/IMG_2281.png)

![Export](../assets/HUD/Screenshots/IMG_2282.png)

**Implementation boundary (27 Dec 2026):** Actual read-only TEST catalogue and playback via Storage Media ID; project folder example explicitly DEMO. Completeness matrix and slot detail retain the planned UI, but no expected/accepted counts are fabricated before Mission capture-plan integration. Export/cleanup selections and progress layout restored with commands disabled; Storage Management reads actual fresh working-volume capacity via `storage.service.capacity`, not catalogue-page estimates. External receipts, classifications and reclaimable bytes remain unconfirmed.

Detailed approved design and outstanding contracts: [InspectionArchive](../Build_Development/01_Operator_HUD/InspectionArchive.md).

## 20D.1. Inspections

[SVG · Inspection Archive](../assets/20D_HUD_assets/20D_01_Archive.svg)

Operator and Developer only; Observer limited to the current Mission view. First open Inspections; restore last tab, selected folder, filters and scroll within session. A single page with Inspections, Completeness and Export tabs, shared Status Tray and Back/Home/Menu according to 20B. The backend uses the existing SQLite `catalog/mission_index.sqlite3`, manifest and Storage Service; no separate HUD database is required. Hierarchy: park/site → turbine → campaign (start date + Campaign ID) → blade (Blade Record ID, serial/position) → chamber → mission/pass. Retain the catalog throughout the robot's service life and after deleting large files. Test captures are a separate category. Search by park, turbine, serial number, position, chamber, date, camera, distance with tolerance and angular reference, including previous inspections. Sort by date and state, filter local/verified/missing. Fetch paginated results, thumbnails as required and originals only on request.

| Element | Function / change |
|---|---|
| Search / Filters | Search and combined filters, reset filters |
| Object tree | Expand/collapse, select mission; never changes the active mission by selection alone |
| Mission summary | Date, inspector, identifiers, status, capture/documentation completeness, photo/video count, expected/accepted/missing/rejected slots, local bytes, verified revision, identification photo count |
| Photo list | Grid (default) or List, annotation indicator; combined list of originals from all robot cameras and tablet; source/category, ID, filename, local state, quality, transfer state |
| Frame details | Frame ID, point, timestamp, camera, distance/angle/reference/validity, exposure/light/config, file size/hash, path, receipt; do not invent tablet pose |
| View photo | HUD-04 returns to Archive. In RUN retain tray and mission bar, clear MAN and allow supervised AUTO under §20B. Clean IDLE/PAUSE view with critical alerts |
| Completeness | Open slots for the selected mission |
| Export | Open export for the currently selected mission |

If an original has been deleted after verified server synchronization, show its retained index, receipt and external archive link/path, but do not claim that a local photo is available. Do not require an external server to browse the local catalog. Tablet ID/SN/Root photos have a separate category/storage location, but are included in the combined photo list and unified export under 20A rules. Robot filename convention per 19.J.9; separate tablet category and actual metadata, without fabricated distance/angle.

## 20D.2. Completeness

[SVG · Completeness](../assets/20D_HUD_assets/20D_02_Completeness.svg)

Completeness is calculated from expected Capture Point × Camera slots, not the number of files. Color/text: accepted green, missing yellow, failed/rejected red, pending transfer cyan, not required (N/A) and unknown gray with distinct text; accepted only after confirmed storage and quality criteria. CAM05 is included only in actually planned slots; additional PTZ images do not turn an unplanned slot into a mandatory one. Incomplete Only hides complete rows. Show accepted/expected percentage, number of planned and fully completed points, missing files and pending transfer; Documentation Completeness separately. Tap accepted opens HUD-04. Selecting a cell reveals planned and actual coordinates, expected camera, reason and attempt history. If the original is in a remote camera spool, recover the transfer first. Completeness issues no movement commands; manual continuation of the original Mission ID/Capture Point ID is defined by Mission Lifecycle. Verify actual position/orientation, original coordinate system and odometry uncertainty. A repeat capture receives a new Frame ID/Operation ID; previous original and history are not overwritten. Update Manifest revision after durable commit; export of an older revision does not verify a new frame. Turbine progress in 20A uses the same data. Quality criteria, matching tolerances and mission completion are defined by Robot Logic.

## 20D.3. Export

[SVG · Export](../assets/20D_HUD_assets/20D_03_Export.svg)

| Element | Function / state |
|---|---|
| Selection | Select Mission, Blade, Campaign, Turbine or all pending; show size, contents, manifest revision and receiver identity |
| Destination | Plan A USB3→GbE, Plan B external USB3 SSD, Wi-Fi fallback according to 19.J; check receiver identity/free space, availability and permissions |
| Export / Upload new | Start authorized transfer of only missing/new materials of current revision; retry as required without duplication |
| Sync to Server (planned) | Authorized Operator starts direct Pi → server sync for all pending inspections or selected packages. Show network, receiver, progress, resume and verified receipt per [§19.J.8.4](19_Software_Architecture.md) |
| Progress | Bytes/files sent vs verified, MB/s, ETA if measurable, Not Exported / Transferring / Verifying / Verified / Outdated / Interrupted / Failed |
| Cancel / pause | Request transfer termination, retain resume state if supported by transport |
| Retry / resume | Resume using IDs/hashes, without restarting motion |
| Verified receipt | Receiver confirms hashes, completeness and durable storage; destination/path/time/revision |
| Delete originals | See Storage Management below; current VERIFIED revision, confirmed retained external copy and separate explicit confirmation required |

Originals + identification photos + manifest + metadata are transferred as one package directly from Pi 5, not through the tablet. Do not transcode originals or create redundant archives solely for transmission. Direct authenticated HTTPS REST API is the approved server synchronization approach; rsync over SSH remains a local-export candidate, not a guarantee of VERIFIED without receiver confirmation. Apply the persistent delivery history and receipt rules in §19.J.8.4. Job state belongs to Pi across screen changes, terminal loss and restart; SRM prioritizes control/capture/storage. Retain originals if interrupted; deletion is not automatic. By default perform heavy export with the robot stationary; SCH/SRM protect control operations. An external SSD is not automatically equivalent to server confirmation. Path/transport, durable ACK semantics, safe unmount and exact quality criteria remain practical integration parameters. Do not delete the archive catalog or its backup when freeing space. Shared identification photos may be referenced by multiple inspections without duplicate originals; deletion is prohibited while dependent inspections remain unexported.

## 20D.4. Media browsing within Inspections

[Historical SVG · former Files tab](../assets/20D_HUD_assets/20D_04_Files.svg)

Read-only media browser of the approved inspection-material root on Pi NVMe, not Linux root. Folder navigation, photo/video listing, name/date/size, sort/search, open selected supported media in [HUD-04 Media Viewer](../Build_Development/01_Operator_HUD/MediaViewer.md) with folder context. No filesystem write/delete or unrestricted path access; existing roles, Storage Service validation and authorized Export deletion policy apply. Annotation edits only in existing metadata, not media files. Retain stable file identity, annotation records after deletion, export current metadata revision. Inspections combines catalogue/metadata and actual present media in one view; distinguish retained index/receipts from actual local availability. No separate Files tab. No mandatory continuous video recording. Grid default/List; newest first; folder tree, path, camera if known and annotation indicator. No rename, move, internal copy or deletion. Previous/Next follows folder sort/filter; close restores selection and scroll. No mandatory original cache on tablet.

## 20D.5. Storage Management

[SVG · Storage Management](../assets/20D_HUD_assets/20D_05_Storage_Management.svg)

Inside Export, not a new screen. Show data partition used/free/total, verified/pending data, other and reclaimable subset. Selective Cleanup or Clean All Verified; count/size and separate explicit confirmation. Exclude active missions, unverified/partial materials, dependent unexported inspections and sole remaining copies. A historical receipt alone does not establish current availability of an external original. Keep catalogue, metadata, annotations, receipts, backups and history. No automatic original deletion; bounded cleanup of derivative/temporary files must preserve sole originals. Deleted originals show Not Stored Locally. Initial adjustable Warning ≥80%, Critical ≥90%; admit capture only with sufficient reserved write capacity, complete already admitted operations where possible. Low storage alone does not inhibit authorized manual control.

Detailed approved design, SVG references and G1–G3 criteria: [HUD-06](../Build_Development/01_Operator_HUD/InspectionArchive.md). No runtime or hardware verification yet.

Related: 19.J, [20A](20A_Inspection_Setup.md), [20](20_Operator_HUD.md), [20B](20B_System_Status.md). Verify during existing integration stages: search and continuation, spool recovery, new frames after verified export, combined tablet and robot export, hash/receipt, interruption and recovery, removal of originals without losing the index.

[Mission Lifecycle](../Build_Development/01_Operator_HUD/MissionLifecycle.md) is the final D02.B policy.

## Approved follow-up — direct viewer and separate synchronization

Tap an available photo/video thumbnail or record to open HUD-04 directly; separate selection via checkbox/selection mode. Unavailable capture slots retain details rather than opening fabricated media. Existing RUN/standstill/permission guards remain. Synchronize Mission/catalogue metadata together as a lightweight operation separate from large original photo/video transfer; independently show metadata sync and media transfer/verification/receipt status, including offline. Captured or accepted does not mean server-verified original. Stable IDs and frozen catalogue revision survive sync; API, conflict handling and resume rules remain to be designed. No actual sync or new Viewer behavior implemented.

V05.A.05 — Backend checks each Media ID against the current Mission. Observer may view its photos, recordings, identification photos and metadata including prior captures until context exit/change, even after FINISH. No historical search, downloads, export or commands.
