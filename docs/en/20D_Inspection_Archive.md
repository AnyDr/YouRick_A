# 20D — Inspection Archive (HUD-06)

[Русский](../ru/20D_Inspection_Archive.md) · English

> YORIK-A · Rev. 1.0 · Local catalog, completeness and export. Functional specification based on chapter 19.J and HUD-01–04; mockup values are illustrative.

## 20D.1. Inspections

![Inspection Archive](../assets/20D_HUD_assets/20D_01_Archive.svg)

A single page with Inspections, Completeness, Export and Files tabs, shared Status Tray and Back/Home/Menu according to 20B. The backend uses the existing SQLite `catalog/mission_index.sqlite3`, manifest and Storage Service; no separate HUD database is required. Hierarchy: park/site → turbine → campaign (start date + Campaign ID) → blade (Blade Record ID, serial/position) → chamber → mission/pass. Retain the catalog throughout the robot's service life and after deleting large files. Test captures are a separate category. Search by park, turbine, serial number, position, chamber, date, camera, distance with tolerance and angular reference, including previous inspections. Sort by date and state, filter local/verified/missing. Fetch paginated results, thumbnails as required and originals only on request.

| Element | Function / change |
|---|---|
| Search / Filters | Search and combined filters, reset filters |
| Object tree | Expand/collapse, select mission; does not change the active mission without confirmation |
| Mission summary | Date, identifiers, status, expected/accepted/missing/rejected slots, local bytes, verified revision, identification photo count |
| Photo list | Combined list of originals from all robot cameras and tablet; source/category, ID, filename, local state, quality, transfer state |
| Frame details | Frame ID, point, timestamp, camera, distance/angle/reference/validity, exposure/light/config, file size/hash, path, receipt; do not invent tablet pose |
| View photo | HUD-04 returns to Archive. In RUN retain tray and mission bar, clear MAN and allow supervised AUTO under §20B. Clean IDLE/PAUSE view with critical alerts |
| Completeness | Open slots for the selected mission |
| Export | Open export for the currently selected mission |

If an original has been deleted after verified export, show its retained index, receipt and external archive link/path, but do not claim that a local photo is available. Do not require an external server to browse the local catalog. Tablet ID/SN/Root photos have a separate category/storage location, but are included in the combined photo list and unified export under 20A rules. Robot filename convention per 19.J.9; separate tablet category and actual metadata, without fabricated distance/angle.

## 20D.2. Completeness

![Completeness](../assets/20D_HUD_assets/20D_02_Completeness.svg)

Completeness is calculated from expected Capture Point × Camera slots, not the number of files. Color/text: accepted, missing, failed, rejected, pending transfer, not required (N/A), unknown; accepted only after confirmed storage and quality criteria. CAM05 is included only in actually planned slots; additional PTZ images do not turn an unplanned slot into a mandatory one. Missing only filters the view. Selecting a cell reveals planned and actual coordinates, expected camera, reason and attempt history. If the original is in a remote camera spool, recover the transfer first. Select point for manual completion selects the original Mission ID/Capture Point ID for continuation and enters the workflow after operator confirmation; it is not an automatic motion command. Verify actual position/orientation, original coordinate system and odometry uncertainty. A repeat capture receives a new Frame ID/Operation ID; previous original and history are not overwritten. Update Manifest revision after durable commit; export of an older revision does not verify a new frame. Turbine progress in 20A uses the same data. Quality criteria, matching tolerances and mission completion are defined by Robot Logic.

## 20D.3. Export

![Export](../assets/20D_HUD_assets/20D_03_Export.svg)

| Element | Function / state |
|---|---|
| Selection | Select mission/object; show size, contents, manifest revision and receiver identity |
| Destination | Plan A USB3→GbE, Plan B external USB3 SSD, Wi-Fi fallback according to 19.J; check receiver identity/free space, availability and permissions |
| Export / Upload new | Start authorized transfer of only missing/new materials of current revision; retry as required without duplication |
| Sync to Server (planned) | Authorized Operator starts direct Pi → server sync for all pending inspections or selected packages. Show network, receiver, progress, resume and verified receipt per [§19.J.8.4](19_Software_Architecture.md) |
| Progress | Bytes/files sent vs verified, MB/s, ETA if measurable, status pending/transferring/verifying/verified/error |
| Cancel / pause | Request transfer termination, retain resume state if supported by transport |
| Retry / resume | Resume using IDs/hashes, without restarting motion |
| Verified receipt | Receiver confirms hashes, completeness and durable storage; destination/path/time/revision |
| Delete originals | Only explicitly selected large files after VERIFIED current revision and separate confirmation; not catalog/metadata/receipt; disabled while unverified/pending |

Originals + identification photos + manifest + metadata are transferred as one package directly from Pi 5, not through the tablet. Do not transcode originals or create redundant archives solely for transmission. rsync over SSH is a candidate, not a guarantee of VERIFIED without receiver confirmation. Retain originals if interrupted; deletion is not automatic. By default perform heavy export with the robot stationary; SCH/SRM protect control operations. An external SSD is not automatically equivalent to server confirmation. Path/transport, durable ACK semantics, safe unmount and exact quality criteria remain practical integration parameters. Do not delete the archive catalog or its backup when freeing space. Shared identification photos may be referenced by multiple inspections without duplicate originals; deletion is prohibited while dependent inspections remain unexported.

## 20D.4. Files (approved requirement; detailed design pending)

Fourth tab, read-only media browser of the approved inspection-material root on Pi NVMe, not Linux root. Folder navigation, photo/video listing, name/date/size, sort/search, open selected supported media in [HUD-04 Media Viewer](../Build_Development/01_Operator_HUD/MediaViewer.md) with folder context. No filesystem write/delete or unrestricted path access; existing roles, Storage Service validation and authorized Export deletion policy apply. Annotation edits only in existing metadata, not media files. Retain stable file identity, annotation records after deletion, export current metadata revision. Existing Inspections remains catalogue/metadata-oriented; Files shows actual present files. No mandatory continuous video recording. Old Archive mockups predate Files.

Related: 19.J, [20A](20A_Inspection_Setup.md), [20](20_Operator_HUD.md), [20B](20B_System_Status.md). Verify during existing integration stages: search and continuation, spool recovery, new frames after verified export, combined tablet and robot export, hash/receipt, interruption and recovery, removal of originals without losing the index.
