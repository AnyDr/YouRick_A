# D02.C.06 — Storage / Mission / Server Sync

> V05.A supersedes earlier export rules. Archive cleanup requires current server verification under [§03](../../en/03_Storage.md) and explicit approval. HDD is transport only. Working sources follow the separate §03 policy.

[Русский](StorageMissionSync.ru.md) · Approved 21 December 2026 (6/6). Design only; implementation and verification pending.

## 01 · Storage and catalogue

Pi 5 owns data on the installed NVMe. Keep system and inspection storage logically separated, without repartitioning the current installation. Use isolated development directories on NVMe or the installed Pi 5 SD card after checking its actual mount, capacity and purpose; never format or modify boot/recovery data for tests. Originals are ordinary files, SQLite is the local transactional catalogue, not a media BLOB store. Stable IDs are independent of paths and display names. Preserve Wind Farm / Turbine / Campaign / Blade / Chamber / Mission / Point / Media hierarchy and relations, including shared media references; avoid duplicate originals. Local presence, capture/completeness, processing, delivery and retention are independent states.

## 02 · Durable acquisition and recovery

Write to staging on the target filesystem, calculate size/SHA-256 and associate capture metadata; flush file, publish atomically without overwriting an existing original, flush directory and commit catalogue transaction before acknowledging durable acquisition. An existing ID with differing bytes is a discrepancy. Filesystem publication and SQLite commit are separate operations: reconcile incomplete transactions, staged and orphan files on restart; never silently accept corrupt data or delete the only copy. Acknowledgment is distinct from camera capture success. Pi Zero camera nodes prefer a bounded persistent SD spool until durable Pi 5 ACK; RAM-only spool only by explicit configuration, with loss risk visible. Repeated transfer is idempotent. Capacity admission and backpressure precede capture; missing evidence remains explicit.

## 03 · Mission manifest and completeness

Versioned Manifest records Mission ID, hierarchy, planned/actual capture points and camera matrix, media IDs, relative paths, size, SHA-256, metadata revision, capture status and associated data. Original bytes and hash immutable; metadata/annotations evolve by revision. Preserve prior manifest/receipt references. Completion of a Mission is distinct from capture completeness, local availability and current verified export. Closing a Mission commits current manifest; interrupted or incomplete captures remain visible, never fabricated. Current presence and intentional retention/deletion are distinct from historical delivery.

## 04 · Direct Server Sync

Operator explicitly initiates asynchronous incremental HTTPS synchronization to an authenticated, identified receiver. Candidate versioned routes: GET /sync/v1/identity; POST /sync/v1/plans; POST /sync/v1/uploads; PUT /sync/v1/uploads/{id}; POST /sync/v1/uploads/{id}/commit; GET /sync/v1/receipts/{id}. Exact wire schema/authentication details remain implementation items. Plan compares stable IDs, immutable hash, revisions and receiver catalogue; upload missing/uncommitted material and changed metadata, resume by confirmed object/segment progress. Receiver independently verifies size/hash and durably commits catalogue and object before per-object receipt; mission receipt covers a specified manifest revision/hash and verified coverage. Lost receipts are reissued; Pi persists receipts before eligibility for cleanup. Historical delivery is not proof of current presence. Intentional receiver retirement and unexpected loss are separate, with discrepancies visible. No blind resend of intentionally retired objects; no silent claim of recoverability.

## 05 · External drive export

Pi detects attached drive, identifies it and checks usable filesystem/mount, write access and capacity. No automatic formatting, partition creation or overwrite of existing content. Operator selects scope and target and explicitly starts export. Create a uniquely named export directory, preserving relative source folder hierarchy and originals, metadata, logs, manifests and associated files. Verify destination size/SHA-256 independently, persist export receipt/manifest and flush writes; only report safe removal after completion and safe detach. On disconnect retain job state and resume only against the same identified destination and verified partial progress; never assume a new drive at the same path is identical. Incomplete export remains unverified. Bulk transfer constrained by capture/control resource arbitration; no tablet relay. Exact filesystem compatibility and media throughput require testing.

## 06 · Capacity, retention and acceptance

Initial adjustable 80% warning and 90% critical thresholds plus absolute free space and reserved capacity; admit writes against remaining reserve and prioritize mandatory inspection photo over optional CAM05 mission recording. Never auto-delete originals. Explicit confirmed cleanup only for current verified revision with server presence reconfirmed; exclude active Missions, unverified objects, outstanding dependent inspections and sole copies. Retain catalogue, metadata, annotations and historical receipts; derivatives/temporary data bounded separately. Verify in G1–G3: capture/manifest consistency, interruption/power-loss recovery, duplicate and corrupt objects, metadata revision, lost receipt, receiver retirement vs loss, disk removal/reconnection, insufficient space, eligibility and concurrent load. Use isolated test data on NVMe/SD/external disk; no production data or boot/recovery modifications. No runtime, filesystem durability, server or hardware qualification claimed.



## Current approved follow-up

[Inspection Archive](../../en/20D_Inspection_Archive.md#approved-follow-up--direct-viewer-and-separate-synchronization). See the new requirement; previous contracts remain valid unless explicitly superseded. No implementation.
