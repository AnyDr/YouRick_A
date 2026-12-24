# Storage Service — development handover

## 24 December 2026 · V05.B.1

Catalogue and admission code implemented; executor tests 20/20 PASS (Python
3.13.5, SQLite 3.46.1). Owner-reported Pi verification 20/20 PASS (0.120 s, prescribed test command;
local HEAD output not supplied). No runtime service,
media publication, camera access or motion dispatch.

- [Catalogue](catalogue.py): one local writer on its owning thread, advisory
  process lock, explicit existing service-private root, SQLite schema v1,
  WAL/FULL, foreign keys, 1 s busy timeout and passive checkpoint. Reject
  unexpected database identity/schema; no implicit migration.
- `admit` persistently binds request identity, trusted authority scope,
  canonical arguments and reservation to a unique Operation ID. Only
  `created=True` indicates a new admission, not permission to expose. A
  retry returns the prior operation without a new reservation. Conflicts
  reject. Cancel unused operations only on positive confirmation that
  acquisition did not start; retain the deduplication tombstone.
- Capacity uses filesystem free bytes minus the absolute reserve and all
  outstanding logical reservations; default floor 30 GiB, pressure 80/90%.
  Not preallocated space; recheck and handle I/O errors at publication.
  Reservations are conservative until later settlement.
- Frame ID identifies an exposure reported by the caller; Media ID identifies
  a pending immutable file, independently of camera, format and provider.
  Source links, expected byte length/hash and append-only metadata revisions
  persist. A generated relative path is not a published file or durable media
  ACK. Capture context is schema-neutral JSON; telemetry provenance/validity
  and mission binding must be supplied by future authorized coordination.
- Restart retains committed reservations and pending records, never executes
  or replays requests. Tests include abrupt process exit with rollback of an
  uncommitted transaction, conflicts, capacity boundaries, identity/schema
  rejection and referential integrity. No physical power-loss claim.

Run the isolated tests from repository root:

```sh
/usr/bin/python3 -B -m unittest discover -s tests -p 'test_storage_catalogue.py' -v
```

[Vision implementation plan](../docs/Build_Development/05_Vision/ImplementationPlan.md)
governs subsequent work. Next: owner approval of
B.2 publication scope (staging, checksums, fsync, no-clobber publication,
durable capture-set ACK and reservation accounting). B.3 reconciliation,
B.4 NVMe acceptance, production configuration and service integration remain
pending. No cleanup of originals, server sync/manifest, authorization or UI
is implemented here.
