# Structured Logger — S01.C.1

28 December 2026 · Owner approved isolated foundation and confirmed **Observer has no Events access**. Existing minimal Observer read scope unchanged. Reviewed baseline `fd5f453` (operational code `2cc1be7`, Registry 10 / Command 7). Governing [§19.H/I/J](../docs/en/19_Software_Architecture.md), [§20B.11](../docs/en/20B_System_Status.md), [TD-23](../docs/Build_Development/EngineeringAudit.md#td-23--durable-event-log-p1-before-real-mission-r06).

## Scope and contract

- Separate [versioned Protobuf](../contracts/logger/v1/logger_event_v1.proto) on existing YCL; explicit same-UID private disposable `yorik-logger-*` directory and TEST only. No installed systemd service, production permissions, LIVE publisher, SDH/Command Registry changes, HUD, motion, mission or Storage catalogue access. Source instance in the header matches the submitted event, but is correlation, not authentication. Production per-source Linux capability/authorization and consumer grants require S01.C.2/C.3 qualification. No Observer read, mutation, ACK, copy or export path.
- [Event store](store.py) sole owning thread and advisory writer lock; explicit creation in empty private data directory, exact application/schema/namespace/quota fence on reopen, integrity check. SQLite rollback journal (DELETE) and synchronous FULL, no separate DB server, no file paths or arbitrary text accepted through the contract. One immutable canonical record per UUID, source, producer instance, boot and local monotonic observation time; optional UTC only when supplied; bounded code/reason/operation/request/condition identifiers and source role. No raw session/lease credential or unstructured data fields. TEST evidence never implies hardware state. Actual role/credential-free correlation and current clock provenance must be qualified at the source in C.2.
- Separate YCL read, normal append and critical append endpoints, one synchronous loop prioritizes one critical request per pass before normal/read; 20 ms critical receive bound when idle, HWM 1 per peer. Isolated same-UID/known peer trust only, not a global hostile-peer bound. Read path cannot append. All append/lookup/page requests require observed generation, deadline and matching correlation; no implicit retry. No control/protective operation depends on service; C.2 producer outboxes must be nonblocking with reserved critical capacity, bounded controlled retry and explicit loss accounting (not implemented here). Single writer I/O may stall this isolated Logger, not yet qualified under load. 
- Identical Event ID/payload retry returns original committed sequence and SHA-256; conflicting payload rejected; no new entry. ACK only after SQLite COMMIT; capacity returns explicit refusal, SQLite/I/O error marks writer unavailable and outcome unknown, no subsequent receipt/read before explicit reopen. Lookup and bounded descending cursor pagination return immutable records, never action authorization. Max validated record 2 KiB; max page 16 records within YCL 64 KiB. No auto-delete, no retention policy implementation/active fault projection, ACK or grouping yet. 
- Explicit independent normal/critical row quotas (1–4096 each); main DB btree/page limit `4096 × (64 + 8 × total quota)` bytes, conservative isolated cap, not production 2 GB category budgets or filesystem guarantee. DELETE rollback file may temporarily add disk usage; no guarantee against disk exhaustion by other writers. Quota full refuses new IDs; separately reserved critical rows are available despite ordinary quota exhaustion, subject to physical I/O. Counts and configured limits visible through status; rejected/uncertain counters per process only, producer-loss accounting pending C.2. Retention and mission references must be approved before deletion or widening budgets. 
- Existing `journald` remains distinct; no telemetry polling/source snapshot copy, no synthetic production events.

## Verification and next action

Executor Python 3.12.16/SQLite 3.55.0 and Python 3.13.5/SQLite 3.46.1: [11 store tests](../tests/test_logger_store.py) PASS per runtime, covering strict inputs, canonical receipts and duplicate/conflict, independent quotas, cursor pagination, restart/dedup, single writer/no implicit creation, symlink rejection, forced COMMIT failure, SQLITE_FULL on a disposable DB, explicit DB page cap and corrupted payload refusal. Python syntax PASS. No protoc, PyZMQ or Protobuf available locally: [isolated IPC acceptance](../tests/accept_logger_ipc.py) is **target pending**, not a local wire or power-loss PASS.

On Pi, synchronize approved main, then run in an isolated temporary generation directory (no sudo or live services/registry/DB modifications):

```bash
GEN="$(mktemp -d)"
protoc -I contracts/ycl/v1 -I contracts/logger/v1 --python_out="$GEN" \
  contracts/ycl/v1/ycl_transport_v1.proto contracts/logger/v1/logger_event_v1.proto
for PY in /usr/bin/python3 "$HOME/.local/venvs/yorik-web/bin/python"; do
  PYTHONPATH="$PWD:$GEN" "$PY" -B -m unittest discover -s tests -p test_logger_store.py
  PYTHONPATH="$PWD:$GEN" "$PY" -B tests/accept_logger_ipc.py
done
```

Wire acceptance: stale generation, wrong endpoint, wrong priority/source and invalid namespace negative cases, no unintended mutation, exact receipt/dedup/conflict, quotas, page cursor, clean restart and abrupt exit after committed fixture (explicit stale endpoint reconciliation, no physical operations). Required marker `LOGGER_C1_ISOLATED_IPC_PASS` per runtime. Do not start source bindings or claim target PASS until evidence reviewed. No persistent service, hardware, process/peer load, producer crash-loss, actual disk power-loss, production quota/retention or permissions qualification.
