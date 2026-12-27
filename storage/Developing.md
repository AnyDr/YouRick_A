# Storage Service — development handover

## Current operational checkpoint — 27 December 2026

R03.C actual durable CAM01 DNG/JSON and TEST archive, R04 native-size read-only delivery and owner photo-quality acceptance. Archive TEST/date/CAM tree via actual catalogue; current source restricts diagnostic commit to TEST/no Mission. Production Mission archive, final processing/manifest, external verification/retention, actual loss/restart recovery remain S02/S03. Preserve single writer, current media, no repartition or destructive test on live data. [Plan](../docs/Build_Development/EngineeringAudit.md).

Earlier checkpoints below are historical evidence; follow the current canonical plan for new work.

## 27 December 2026 · R03.B C6.2 / bounded C7 accepted

Owner-reported combined Pi marker `=== C6.2 / C7 ACCEPTANCE PASS ===` at `dc5d2a1`. Independent supervised Storage on the verified NVMe data root, actual diagnostic status/capacity via Registry 9, read-only IPC and stop/restart independent of camera preview qualified within the prescribed acceptance. Isolated TEST wire acceptance passed in both runtimes. Operational mutation socket remained disabled; no actual new photo durable receipt or power-loss/stuck-I/O/long-run qualification. See the [historical C1–C7 sequence](https://github.com/AnyDr/YouRick_A/blob/2cc1be72660cfd9a00e70db31f46f9d29a1b2493/docs/Build_Development/05_Vision/DeferredWork.md) for limits. Next R03.C: bind the existing writer endpoint exclusively to the authorized Vision capability and verify durable real CAM01 receipt; retain same catalogue, spool and diagnostic layout.

## 27 December 2026 · R03.A.3 — Camera integration receipt and spool

The independent Camera Manager consumes the typed Storage API, never opens the Catalogue. Storage v6 schema unchanged; the isolated Protobuf receipt adds the durable frame ID and explicit original/sidecar Media IDs (with the existing sealed revisions). Build both generated contracts together; no deployed mixed-release compatibility claim. Lookup verifies the two members, frame association and sealed revisions before projecting these fields; Commit returns the matching exact receipt. Camera-owned spool writes bounded canonical sidecar first (the stable request/operation/frame/hash mapping), then original, with exclusive same-filesystem ready publication and sync. The caller retains evidence until receipt; lost reply or restart with a complete matching pair permits explicit same-ID storage-only reconciliation, never another exposure. Partials/orphans remain reserved/evidence; committed residual cleanup after abrupt process loss, production account/mount/inode constraints and resource qualification remain C6/C7. See [Vision handover](../vision/Developing.md). Local 118 Storage tests PASS; actual wire/target pending.

## 27 December 2026 · R03.A.2 — isolated independent Storage owner

Scope C2/C3 under the [canonical engineering plan](../docs/Build_Development/EngineeringAudit.md) and [Vision work sequence](https://github.com/AnyDr/YouRick_A/blob/2cc1be72660cfd9a00e70db31f46f9d29a1b2493/docs/Build_Development/05_Vision/DeferredWork.md). Source staged; target IPC, deployment and operational qualification OPEN.

- Explicit service catalogue v6 = v5 diagnostic path semantics plus immutable operation resolutions. Write only to an explicitly created compatible root; no implicit upgrade of v3/v4/v5, no second catalogue. Read-only MediaReader supports v6. ABANDONED_EVIDENCE_RETAINED keeps operation, frame, files and metadata; releases the reservation only after an explicit durable disposition. CONFIRMED_UNSTARTED requires positive matching executor generation/request evidence and absence of registered frame/media. Both freeze the request ID, exclude it from outstanding/clean-shutdown checks and reject later mutation. Abandonment is an internal owner method only, not a remote endpoint; production maintenance authority remains to be bound. Unresolved ordinary reservations remain reserved; NOT_FOUND or RESERVED does not prove no physical exposure.
- One StorageOwner, Catalogue/Publication/Recovery, one process, one synchronous writer. Separate private YCL ROUTER for Status/Lookup with bounded independent read-only WAL snapshots, not a second DB writer; write endpoint Admit/Commit/CancelUnused. Typed Protobuf v1 reuses YCL framing/version/deadline/generation/correlation; HWM 1 per peer, no service-side mutation backlog; no automatic retry/exposure. Missing reply requires explicit current-generation Lookup (historical receipt, not present file-availability proof). Query reads actual pinned data filesystem and durable reservations; writer progress monotonic times are not refreshed by query. writer_ready describes the writer loop, not guaranteed capacity or control authority. Read errors omit capacity rather than substituting zero.
- Isolated same-filesystem private 0700 data/spool/ipc; stable Media ID .part/.ready names, no caller paths/inline DNG, bounded file count and bytes, non-following confined file opens, size/hash/identity verification, canonical matching capture metadata and one original/sidecar set. Caller owns spool cleanup only after matching durable receipt. This slice uses the existing 64 MiB one-frame budget incl. 64 KiB sidecar; reserve 128 MiB per outstanding operation conservatively for temporary spool + publication overlap. Max outstanding and spool budget/reserve explicit CLI values, not agreed production limits. No garbage collection. YCL HWM is per peer, not global; service isolation is same UID only. Before LIVE: verified device/mount/inodes, distinct service accounts and capability/grant fences, bounded peer count and deadlines, actual spool producer accounting, measured capacity and load, supervision/stop policy, SDH publication and existing Web projection per C1/C6, no direct hardware authority.
- Startup targeted recovery uses existing Recovery, no full archive scan. Unfinished sealed set can complete only after bytes verify; otherwise reservation retained. Root-sync fence withholds ACK/Lookup receipt until settled. Stale IPC recovery is explicit via the existing YCL stale-endpoint reconciler after owner stops. No hard bound on native I/O/fsync or power-loss claim.
- Local software tests Python 3.12.16/SQLite 3.55: 118 Storage (111 unchanged + seven service tests including exact receipt, independent reader during writer transaction, admission bounds/scope, positive cancellation/abandonment, failed member/root-sync fence recovery, hash/symlink, explicit schema), 78 Camera, 32 Processing PASS. No camera/hardware use. New wire modules syntax-checked only: executor lacks protoc, pyzmq and Python Protobuf; real Protobuf build and process IPC acceptance deferred to combined Pi batch.

Combined target batch should generate bindings into a temporary directory, then run the test under each approved Python runtime with repository root and generated directory in PYTHONPATH. No installation, no existing media/registry/service changes:

```bash
GEN="$(mktemp -d)"
protoc -I contracts/ycl/v1 -I contracts/storage/v1 --python_out="$GEN" \
  contracts/ycl/v1/ycl_transport_v1.proto contracts/storage/v1/storage_service_v1.proto
PYTHONPATH="$PWD:$GEN" /usr/bin/python3 -B tests/accept_storage_service_ipc.py
PYTHONPATH="$PWD:$GEN" "$HOME/.local/venvs/yorik-web/bin/python" -B tests/accept_storage_service_ipc.py
```

The acceptance is isolated TEST (synthetic byte fixture, not a photo); it checks read/write endpoint and generation fences, receipt reconciliation, valid cancellation, clean stop/restart. Actual wire-loss/kill under concurrent writes and resource/mount/DAC/SDH acceptance remain open. No Core TD or Vision finding is closed. Next isolated R03.A/B step: integrate the existing CAM01 owner via this Storage API and durable spool, after verifying scope/contracts; existing BENCH remains untouched until approved replacement.

## 27 December 2026 · R03.A.1 — isolated diagnostic path support

Owner accepted isolated R03.A implementation after `410b53b`, with applicable outstanding G3/G4 checks before operational deployment; see the canonical audit [execution gate](../docs/Build_Development/EngineeringAudit.md#5-execution-sequence-and-stopreview-checkpoints). Status: source staged, target/operational acceptance OPEN.

- Use the approved `TEST/YYYY-MM-DD/CAMxx/` layout (UTC capture date derived from immutable `acquired_host_realtime_ns`, not commit/retry time). New diagnostic capture context has `material_purpose="TEST"` and `mission_id=null`; this is material purpose, never command authority. For working/cache media with an associated diagnostic frame use `<FrameID>_<MediaID>.<ext>`; reject diagnostic ARCHIVE kind. Keep media IDs independent, no duplicate originals or new DB. R04 later integrates separate viewer derivative provenance and authorization.
- Explicit `Catalogue(root, diagnostic_layout=True)` initializes semantic schema 5 only in a new empty configured root, without a destructive migration. SQL shape remains v3; version fence prevents an old writer/recovery from interpreting new paths as corruption. Existing v3/v4 roots and default BENCH flow unchanged; reopening v5 requires explicit mode. Read/write compatibility upgrade together before actual service deployment. No mounting or root selection is implemented here.
- Catalogue, Publication, Reader and Recovery use a single derived path rule, component-by-component no-follow same-filesystem opens and parent/target sync. Reader still exposes Media ID alone. Startup recovery checks only affected media and staging; only explicit full audit enumerates the fixed-depth TEST tree, preserving orphans. Reissue exact historical receipt; no new exposure or false positive commit.
- Local x86_64 Python 3.12.16 / SQLite 3.55.0: Storage 111/111 (existing 104 + seven new diagnostic-path groups; 12 abrupt-exit boundaries exercised for both legacy and TEST), Camera 78/78, Processing 32/32, all PASS. Sacrificial roots and software fixtures only. No Raspberry Pi execution, no hardware commands, no deployed changes, no service qualification/power-loss claim. TD-10/22 remain OPEN.
- Next R03.A.2: bounded unresolved-operation reconciliation and the supported Storage service/write + read-only status/receipt API, then independent CAM01 integration. Do not start a parallel writable catalogue or run old BENCH capture against v5.

## Previous handover — 26 December 2026 (paused)

Storage code and earlier isolated qualification are unchanged by operational Core migration (accepted Pi baseline `57401b7`). R03.A independent writable ownership and durable read/receipt/recovery boundary follow G0/R02.G, then R03.B CAM01 Manager after concrete scope approval. Follow the [consolidated corrective plan](../docs/Build_Development/EngineeringAudit.md) and [§03 V05.A](../docs/en/03_Storage.md). No second catalogue; verify actual NVMe data location/reserve and preserve existing media. No temporary roots or single-shot BENCH receipts as operational Storage acceptance.

## 24 December 2026 · V05.B.4 target benchmark PASS

B.1 target acceptance: owner-reported 20/20 PASS (0.120 s, local HEAD output
not supplied). B.2 implemented after approval; executor 49/49 PASS (20
catalogue and 29 publication/migration tests, Python 3.13.5, SQLite 3.46.1).
Owner-reported Pi verification 49/49 PASS (0.250 s, prescribed test command;
local HEAD output not supplied). B.3 implemented after approval; executor
74/74 PASS (49 regression + 25 recovery/migration tests, including 12 abrupt
process-exit subcases). Owner-reported Pi verification 74/74 PASS (1.697 s,
prescribed test command; local HEAD output not supplied). No runtime service,
camera or motion dispatch.

- [Catalogue](catalogue.py): one local writer on its owning thread, advisory
  process lock, explicit existing service-private root, schema v3, WAL/FULL,
  foreign keys, 1 s busy timeout and passive checkpoint. Exact schema identity
  checked. Explicit `Catalogue(root, migrate_v1=True)` or
  `Catalogue(root, migrate_v2=True)` upgrades the respective known version
  to v3 within a single transaction, preserving rows and FK relationships;
  ordinary open rejects old and unknown schemas. No existing production DB
  is migrated by this implementation.
- `admit`: persistent Request ID, trusted authority scope, canonical
  arguments and reservation, unique Operation ID. Only `created=True` is a
  new admission, never permission to expose. Cancellation of positively
  unstarted operations retains the deduplication tombstone.
- Capacity: filesystem free minus outstanding reservations and absolute
  reserve; default 30 GiB and pressure 80/90%. Logical, not allocated bytes.
  Recheck before each new file, protecting other reservations and floor
  without counting the current write twice; retain the full operation
  reservation until set commitment. Concurrent external writes and
  filesystem overhead can still cause I/O errors; no automatic deletion.
- Frame ID identifies an exposure reported by the caller, independent Media
  ID identifies immutable file bytes, source links and append-only metadata
  revisions. Limit 64 media members per operation by default (constructor
  configuration). Provider supplies encoded binary stream, expected length
  and SHA-256; no camera/codec/transport dependency. Capture context is
  schema-neutral; the coordinator supplies telemetry validity and intended
  capture count, not the storage layer.
- [Publication](publication.py): stream in at most 1 MiB reads; verify
  length/hash, fsync staged file and directory. Same-filesystem hard-link
  publication is no-clobber; fsync destination directory before removing
  only the redundant staging name. Relative paths generated by catalogue;
  managed directories and files not followed through symlinks. Partial or
  corrupt stages and conflicting final files are retained. Existing matching
  file or complete stage can be reused with verified identical input.
- `seal_set` freezes caller-declared exact registered member IDs and
  metadata revision per member; all registered frames must be represented.
  ADMITTED → SEALED → COMMITTED is storage lifecycle only, not robot state.
  No new members after seal; no ACK for individual published file.
  `commit_set` rereads/verifies and syncs every member/directory, then
  atomically commits set, media states, historical receipt and reservation
  release in SQLite. Receipt reissue verifies current bytes; corrupt or
  missing member rejects, never re-exposes. COMMITTED describes historical
  durable publication, not proof of present availability after external loss.
  B.3 records independent availability observations and reconciles affected
  entries without replay. Successful set verification updates availability in
  the same SQLite transaction; the final root-sync marker is cleared by one
  additional transaction per set, not per file. Measure its cost in B.4.
- B.2 intentionally rehashes the complete set prior to ACK; B.4 must measure
  this additional read cost before tuning the stop-to-resume critical path.
  Upstream encoded-length/hash preparation, codec and actual NVMe throughput
  are not measured yet. No original-retention, sync, role or UI logic here.

- [Recovery](recovery.py): persistent ACTIVE marker before accepting work;
  explicit `clean_shutdown()` only marks CLEAN_SHUTDOWN after recovery is
  complete, no admitted/sealed operation or unsettled receipt remains,
  checkpoint and root sync succeed; then closes the writer. Plain `close()`
  never implies clean. A refusal leaves ACTIVE and does not control OS power.
  Pending uncertain/incomplete work can therefore require targeted recovery
  again after an otherwise orderly OS shutdown. The future service must drain,
  close any scan, and invoke this hook through the existing power/control
  policy, not from a new route. This integration is not implemented.
- **Owner decision:** clean startup skips all archive/staging enumeration and
  content reads; ordinary DB open/identity and indexed pending checks remain.
  Unknown/dirty startup prioritizes ADMITTED/SEALED operations, committed
  sets between SQLite commit and final root sync, and staging entries only.
  No startup-wide archive scan even after power loss. A sealed complete set
  may be verified and finalized through Publication, but unsealed or
  incomplete sets retain pending state/reservation; never infer completeness,
  release uncertain work or issue a new exposure. A valid stage may restore
  a missing registered file without copying bytes; a corrupt/conflicting
  final or partial stage is preserved. Only a redundant same-inode staging
  name is removed after final verification/sync.
- Availability is independent of historical COMMITTED: UNVERIFIED (no
  observation), VERIFIED, MISSING, CORRUPT, IO_ERROR, with checked timestamp
  and bounded reason in Catalogue. A previous VERIFIED observation is not
  proof of current presence. Startup and explicit full audit reports persist
  exact counters for encountered entries and up to 16 diagnostic samples
  per mode; no unbounded orphan registry. Unknown final-path files outside
  staging are discovered only by explicit full audit. Audit does not repair
  or delete files; completion means scan finished, not all files healthy.
- `Recovery.step()` is cooperative, default 16 record events / 16 MiB
  read budget per call (1 MiB reads, one open file at a time; OS calls may
  block). Uses keyset queries and incremental directory iteration; caller
  runs startup pass before enabling new capture and schedules explicit audit
  during idle time. No autonomous service/thread or Developer Menu yet.
  Full-file verification remains incremental across calls, including
  re-verification of recovered sealed sets; no real-time latency claim.

Run isolated tests from repo root:

```sh
/usr/bin/python3 -B -m unittest discover -s tests -p 'test_storage_*.py' -v
```


### B.4 target benchmark

[Benchmark script](../tests/bench_storage_nvme.py), owner approved. Run as
the ordinary Pi user from repository root:

```sh
/usr/bin/python3 -B tests/bench_storage_nvme.py --parent "$HOME"
```

- Verifies direct NVMe ext4 source and matching block-device identity,
  requires 30 GiB reserve plus 4 GiB test budget and active yorik-web,
  creates a private fresh directory outside Git. No service changes, camera,
  formatting, physical power interruption or deletion. Data retained in
  printed `yorik-nvme-b4-*` directory for review; do not use a production
  storage root. Full test is refused on other filesystems.
- Interleaved 10 repetitions each of 1/4/8 synthetic 24 MiB working files
  plus 4 KiB JSON per frame (130 frames / 260 files), separate admission,
  registration, publication and verification/commit ACK timings.
  Input generation and prehash preparation explicitly separated; full
  wall and summed storage-active time both reported. Report minimum,
  median and maximum. Measure process CPU and peak RSS, aggregate CPU/iowait,
  available RAM, temperature, throttling, free space and service state.
  OS caches remain enabled; not a raw SSD or codec benchmark.
- Independently reread every file and verify byte/hash, ID/inode uniqueness,
  zero unsettled media/reservations, final names and catalogue membership.
  Clean reopen must read/scan zero archive records. One additional 24 MiB
  sealed fixture with deliberate child exit before hard-link publication
  checks targeted dirty recovery and deduplication (no hardware power loss).
  Total 30 normal operations + one recovery, 261 verified files, about
  3.07 GiB payload, 4 GiB allocated test budget.
- Printed summary plus raw per-operation JSON in test directory;
  preserve results for engineering review. Target verification PASS; see results below.
  Executor: 74/74 regression PASS, small `--smoke` on tmpfs PASS
  (3 normal operations, 27 files including recovery); ordinary full
  benchmark refused on tmpfs. No performance inference from smoke.

### B.4 target results — 24 December 2026

Owner supplied summary for full benchmark at verified target HEAD
[f4ce418](https://github.com/AnyDr/YouRick_A/commit/f4ce418fae451d4d5c00d0b3fd1e7c79a9a2def0),
Python 3.13.5, /dev/nvme0n1p2 ext4 root, web service active at all three
sample points. **NVME_TEST_PASS within approved synthetic workload scope.**
30 normal operations, 130 frames, 31 committed operations including recovery,
261 verified unique files, 3,297,255,424 verified payload bytes (3.071 GiB),
3,297,689,600 allocated bytes, zero pending media and reserved bytes.
Full raw report retained on Pi at `~/yorik-nvme-b4-0ajgfurw/report.json`;
owner supplied summary, not raw samples. Test materials remain isolated
and retained; no cleanup performed.

All entries below are min / median / max, milliseconds except throughput.

| Measurement | 1 frame | 4 frames | 8 frames |
|---|---:|---:|---:|
| Admission | 1.224 / 1.778 / 5.541 | 1.713 / 1.758 / 5.289 | 1.739 / 1.764 / 5.251 |
| Synthetic input preparation (generation + prehash) | 118.452 / 118.502 / 130.808 | 473.874 / 474.023 / 478.622 | 947.897 / 948.040 / 964.940 |
| Registration | 11.401 / 11.656 / 31.215 | 46.036 / 47.008 / 153.039 | 92.531 / 96.547 / 242.383 |
| Publication | 126.562 / 136.482 / 137.816 | 505.839 / 546.324 / 561.239 | 1011.655 / 1090.165 / 1112.024 |
| Verification + commit ACK | 35.203 / 35.591 / 37.501 | 97.219 / 98.521 / 103.397 | 180.335 / 181.653 / 189.480 |
| Storage active (excludes input prep) | 184.773 / 185.742 / 211.807 | 691.642 / 698.928 / 804.957 | 1366.068 / 1385.537 / 1443.983 |
| Wall through ACK (includes synthetic input prep) | 303.414 / 304.927 / 334.284 | 1165.904 / 1173.150 / 1282.527 | 2314.452 / 2333.798 / 2409.161 |
| Effective storage MiB/s | 113.329 / 129.233 / 129.910 | 119.280 / 137.380 / 138.823 | 132.987 / 138.600 / 140.572 |

- Workload-wide system CPU busy 15.28%, iowait 10.24% (separate); process
  median CPU equivalent to 57.241/58.963/59.505% of one core (includes
  synthetic input preparation). Peak process RSS 50,128 KiB (48.95 MiB).
  Available RAM 7,160,240 → 7,023,968 → 7,007,952 KiB; Pi temperature
  46.6 → 50.5 → 51.0 °C, throttled=0x0 at all samples. Free bytes
  933,058,961,408 → 929,782,304,768 → 929,761,267,712.
- Independent verification 2502.393 ms (page cache allowed; not raw SSD
  read throughput). Clean shutdown 19.986 ms; clean open 16.036 ms + recovery
  0.038 ms, zero records/bytes. Dirty open 10.862 ms + recovery 74.218 ms;
  50,331,648 bytes read (twice one 24 MiB fixture), RESTORED=1,
  RECONCILED_SET=1; no new exposure or archive scan.
- Decision/recommendation: retain current algorithm for CAM01 integration.
  Publication dominates storage time; final verification/ACK is about
  13–19% of profile medians, not evidence to remove durability checks.
  Near-linear scaling and resource baseline do not justify speculative
  optimization. L13 4.167 s for eight encoded JPEG/DNG/JSON sets did not
  measure durable ACK; synthetic input preparation is not DNG encoding.
  No claim of actual stop-to-resume, multi-camera throughput, media quality
  or sudden-power-loss qualification. Measure full camera critical path in V08.

[Vision implementation plan](https://github.com/AnyDr/YouRick_A/blob/0a4ded999bfb43556d39f00191ff37e8218f31ed/docs/Build_Development/05_Vision/ImplementationPlan.md).
Next: approve V05.C provider scope. No storage optimization before CAM01
integration; revisit with measured end-to-end timings in V08.
Production configuration and service integration remain pending. Isolated
tests simulate I/O/ENOSPC, directory sync, late collision, SQLite faults and
12 separate process exits from admission to final receipt. No real disk exhaustion or sudden power-loss qualification; synthetic
single-owner NVMe latency measured below.

## 25 December 2026 · V05.D.2.1 Storage Read Interface

Owner approved the storage-only read boundary before Web Media Gateway.
[MediaReader](reader.py) accepts a configured existing canonical same-UID
private (0700) root and canonical UUID4 Media ID. No HTTP, device, role,
lease, command or path-routing contract in Storage. No writer API changes,
schema migration, additional database, full archive enumeration or copy.

- Open one short SQLite `mode=ro` transaction per record, `query_only=ON`,
  no `immutable=1` (must observe WAL), check existing application/schema
  identity, same-filesystem regular DB/WAL/SHM and pinned root. No catalogue
  writer flock, DDL, state/availability update, recovery, checkpoint or
  persistent read connection. SQLite may maintain its own WAL/SHM coordination
  files; logical catalogue state is unchanged, not a guarantee of zero
  filesystem writes by SQLite. Close the read transaction before streaming.
- Return only COMMITTED media and operation with persisted seal/receipt,
  selected member's sealed metadata revision, no reservation or unsettled
  commit. Latest metadata revision and immutable frame context are separate;
  bounded canonical JSON, expected size/hash, IDs, kind/extension and
  recorded availability/timestamp. Index remains readable if media absent;
  availability is a historical observation, not current local proof.
  Frame context is stored evidence, not current Mission authority.
- Context-managed `open_media(MediaId)` independently returns the exact
  authorized-to-be-projected record and pinned file descriptor, only for
  recorded VERIFIED. Reuse managed path grammar and directory checks;
  no caller path, no symlinks, no non-regular file or cross-filesystem
  file, validate ownership/length and descriptor/path identity before
  and after each bounded positional read (max existing 1 MiB chunk).
  Detect changed inode/size/mtime/ctime or directory during open/read;
  close on caller failure/cancellation. No reader mutation even on error.
  Cooperative private same-UID storage, not a defence against a racing
  non-cooperating actor. Pre-open same-size corruption is not detected by
  size/identity checks: expected SHA-256 is historical, not freshly
  recomputed on every read. Receiver or explicit audit/qualification
  verifies current bytes; no server-sync receipt implied.
- Tests: real SQLite, live writer lock and uncommitted revision isolation,
  clean marker preserved, pending/unsettled rejection, bound reads and
  file/directory replacement, invalid paths/IDs, metadata/seals, wrong
  schema, no database creation and historical hash distinction.
  Executor Python 3.13.5: 104/104 storage (74 regression + 30 new),
  48/48 camera; Python 3.12.16: 30/30 new reader PASS. Synthetic acceptance
  harness smoke using fake-camera DNG/JSON via existing CameraManager
  and actual Catalogue/Publication PASS (one operation/frame, two files,
  no reservations/unsettled). Not an actual CAM01 read. YCL/Worker/Web
  regressions not rerun (not changed); target real file verification pending.
  No packages or service changes.

Target Pi from repo root (existing C.3 bench files; no capture):
```sh
set -e
export PYTHONPATH="$PWD"
WEBPY="$HOME/.local/venvs/yorik-web/bin/python"
/usr/bin/python3 -B -m unittest discover -s tests -p 'test_storage_*.py' -q
"$WEBPY" -B -m unittest discover -s tests -p test_storage_reader.py -q
/usr/bin/python3 -B -m unittest discover -s tests -p 'test_camera_*.py' -q
"$WEBPY" -B tests/accept_storage_read.py \
  --root "$HOME/yorik-cam01-JY9LkB" \
  --original-id 09fb9afe-fa31-466c-a223-b4b59f550840 \
  --metadata-id 0dfccc95-ebd2-4e9b-aafa-4d8044e333f2 \
  --original-sha256 6f9ec00fef860ec6d8e58d28db673d3004708f6b0a51b27ac8b438aa27c1b6c1 \
  --metadata-sha256 d5980d68b59a0c17b3958245cb5ae07d1ebe587a173a2fb47c80cf78d08f8e67
systemctl is-active yorik-web.service
```

Expect 104 storage, 30 Web-runtime reader, 48 camera PASS, then
STORAGE_READ_TARGET_PASS, original 23,888,608 B and sidecar 2236 B
independently hashed against known C.3 values, matching metadata/context,
unchanged logical catalogue and CLEAN_SHUTDOWN, Web active at sample.
No physical photo, LibRaw re-decode, network streaming or Web authorization
test. D.2.2 scope approval after target verification.

### Target acceptance — 25 Dec 2026

Owner-reported Pi 5 at 635ed98: 104 storage tests (1.847 s), 30
Web-venv reader tests (0.174 s), 48 camera tests (0.114 s), all PASS;
STORAGE_READ_TARGET_PASS from existing C.3 CAM01 fixture. Independently
verified DNG 23,888,608 B / 23.622287 ms through hash and JSON 2236 B /
2.909522 ms through hash against known C.3 SHA-256 values above; metadata
revisions sealed/current both 1, recorded availability VERIFIED. Same
operation 5de5f26e-7239-4e46-9a7e-cb44c38a6d42 and frame
24bce29c-917f-46c6-b4f4-5a9cf7b5b24a. Capture context matches; logical
catalogue unchanged (1 operation, 1 frame, 2 media, 0 reservations,
0 unsettled commits), CLEAN_SHUTDOWN retained; Web active at both samples.
D.2.1 PASS. Timings are one local sample per existing file, not cold-cache,
HTTP, concurrent-load or throughput qualification. No camera access,
new media, archive scan, Web routes or authorization tested. Next D.2.2
scope approval.

### V05.D.3.4 physical capture durable/close evidence — 25 Dec 2026

Owner-reported Pi 08aabed CAM01_WSS_CAPTURE_PASS, new independent Worker
storage `/home/yorick/yorik-vision-d34-6YghrR/storage`. One physical shot
DNG 23,888,608 B + JSON 2234 B; exact same request returns identical
settled receipt, 1 operation, 1 frame, 2 media, no reservations or unsettled
commits. Local full hash 23.806/3.024 ms, verified HTTPS transfer
79.397/11.337 ms, current/sealed metadata revisions both 1. Following
Worker termination owner reported D34_CLEAN_SHUTDOWN_PASS: clean marker
and counts unchanged, receipt/hash/context reverified, endpoint socket
absent. No full archive scan or source deletion. Retain the settled pair
for D.4 historical retrieval; no new capture required. Full IDs/hashes and
capture/resource measurements in [Vision handover](../vision/Developing.md).
Storage qualification here is one shot and controlled close, not power-loss
recovery or real mission/sustained load.

## 25 December 2026 · V05.E.3 — Optional offline processing queue schema

Explicit additive schema 3 → 4 migration via BENCH scheduler init under existing Catalogue writer lock; default new/unchanged roots stay schema 3, previous migrations unchanged. Schema 4 adds processing_control (PAUSED/RUNNING), processing_jobs with source/media and settled-operation FKs, FIFO/state index and unique one-PROCESSING index. MediaReader accepts only either exact schema, no migration or write capability. Queue writes use same owner SQLite FULL transactions. Clean shutdown refuses unpaused/active queue, while paused queued work persists. 1024 outstanding (including FAILED), 4096 retained records, no auto-deletion. Existing storage reservations/publication/recovery continue as sole durable evidence. Executor storage 104/104 each Python runtime, scheduler migration/recovery/strict v4 tests PASS; target pending. See [Vision handover](../vision/Developing.md).

Owner-reported Pi 5 target at `8940e27` (25 Dec 2026): 32 processing tests OK in 0.669 s; isolated C.3.4 five-capture copy `/home/yorick/yorik-processing-e3-XAumWL/storage`. Explicit init PAUSED/clean; first two jobs completed in 21.551 s wall (28.258 user/0.790 sys), clean PAUSED with 3 QUEUED; fresh resume three jobs in 32.109 s wall (42.289 user/1.068 sys), PAUSED with 5 COMPLETED, 0 QUEUED/PROCESSING/FAILED. Third empty run no processing events and identical completed IDs/attempts; all five actual jobs attempt 1, replay false, 5 distinct durable operation receipts and 10 distinct output media IDs, all reported clean_shutdown true; Web active. Job elapsed min/median/max/mean 10618.928/10665.001/10738.035/10670.143 ms, sum 53350.717 ms; summed processing-command wall 53.660 s excluding initialization/enqueue/empty run. E.3 functional target acceptance PASS, V05.E isolated software scope complete; no new capture or deployed configuration. No independent post-run hash/DB count audit or duplicate enqueue on this target command (covered by existing source/receipt fences and executor checks); no sustained-load, peak RAM, image-quality, actual power-loss or concurrent capture qualification. V06 separate scope approval; D.4 final operational cleanup confirmation remains open before another physical capture. [Vision handover](../vision/Developing.md).

### R03.C.3 — coordinated diagnostic capture source and target gate (27 December 2026)

Extend the existing service writer, now with separate shared write endpoint restricted to the Storage/Vision service capabilities. Existing read endpoint remains separate; Vision gains writable spool only, does not own archive or Catalogue. Actual NVMe identity/volume checked; existing bounded reservation and durable receipt protocol reused. Operational admission validates original SCH Request ID, LIVE generation scope, CAM01 and L09_DIAGNOSTIC@1; sidecar LIVE authority, TEST material purpose and null Mission. Existing schema/layout TEST/YYYY-MM-DD/CAM01 unchanged. No dual writer or migration, no duplicate image; exact lookup/reconciliation, unknown never proves cancellation. Local Storage service tests 7/7 and real isolated catalogue/file Camera–Storage tests 12/12 (camera fixture) PASS. Target writer, DAC, file durability and physical DNG/JSON acceptance pending; no claim of real Pi results.

### R03.C — actual target acceptance (27 December 2026)

Actual Storage writer committed one CAM01 DNG/JSON pair with LIVE authority and TEST material. Independent actual Storage-owner read verified hashed originals, sidecar and exact receipt, no Mission. R03.C real diagnostic slice PASS; R04.B/C media delivery/derivative and R06 archive remain open. [Central evidence](../docs/ENGINEERING_HISTORY.md#r03c--real-diagnostic-cam01-acceptance-27-december-2026).


### R04 — combined diagnostic Vision HUD source gate (27 December 2026)

A single bounded read-only media lane in existing Storage returns a full-size diagnostic JPEG descriptor by committed original Media ID only; verifies both original and sidecar, exact receipt and TEST/no-Mission scope. One bounded ephemeral cached descriptor, no catalogue mutation or archive migration. Native target decode and browser opening pending.


### R04 follow-up A — read-only TEST catalogue (27 December 2026)

Existing MediaReader queries settled LIVE TEST DNG/sidecar pairs only, current service schema, bounded 16 rows per keyset page (commit time/Media ID), no migrations, write capability, filesystem enumeration or new owner. Availability is recorded evidence of both files; opening still requires the existing exact receipt and source verification. Existing local Storage media plane returns bounded metadata-only response (8 KiB) with peer UID checks and no file paths; Web HTTPS role/session scope unchanged (Inspector/Developer, Observer denied). Existing TEST layout and originals remain untouched. Local reader tests 31/31 and catalogue tests 20/20 PASS; media socket/ASGI integrated and Pi acceptance pending; no deployment.
