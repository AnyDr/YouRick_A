"""Owner-approved C.2.3 live fault/recovery test, confined to Logger.

The owner performs ordinary Inspector authentication/logout only. No robot,
camera, motion, program, network or power command is sent by this test.
"""
import argparse
import fcntl
import json
import os
from pathlib import Path
import grp
import pwd
import select
import signal
import sys
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "deployment/logger"))
from activate import (INSTALL, IPC, LOGGER, STOP, KEEP, JOURNAL, MARK, active_snapshot,
                      check, credentials, ctl, exists, load_manifest, other_fences,
                      preserved, properties, root_file, tracked, verify_layout)


def snapshot():
    other_fences()
    check(not exists(MARK), "Logger deployment fence present")
    verify_layout(new=True)
    identity = active_snapshot()  # authenticated logical IDLE and deny-only
    credentials()
    units = {unit: properties(unit, "MainPID", "ActiveState") for unit in (*STOP, *KEEP)}
    check(all(p["ActiveState"] == "active" for p in units.values()), "Source chain not active")
    return {"identity": identity, "units": units, "preserved": preserved()}


def reader():
    # Use only the installed, root-owned code and read endpoint. No test
    # publisher, event construction, direct SQLite access or source mutation.
    sys.path[:0] = [str(INSTALL), str(INSTALL / "generated")]
    import logger_event_v1_pb2 as w
    import ycl_transport_v1_pb2 as ycl
    from logger.protocol import make_request, validate_reply
    from libraries.ycl.transport import LocalDealer, SharedAccess
    access = SharedAccess(pwd.getpwnam("yorik-logger").pw_uid,
                          grp.getgrnam("yorik-logger-read").gr_gid)
    instance = str(uuid4())

    def rpc(payload, generation=None):
        req = make_request(instance, payload, generation, 1000)
        with LocalDealer(IPC / "read/read.sock", hwm=1, access=access) as client:
            response = validate_reply(client.exchange(req.SerializeToString(), 1000), req)
        check(response.header.result == ycl.OK, "Logger read not OK")
        return response

    def record(r):
        e = r.event
        check(e.namespace == w.LIVE, "Non-LIVE record on production endpoint")
        return {"event_id": e.event_id, "sequence": r.receipt.sequence, "sha256": r.receipt.sha256,
                "source": w.Source.Name(e.source), "instance": e.producer_instance,
                "namespace": w.Namespace.Name(e.namespace), "severity": w.Severity.Name(e.severity),
                "phase": w.Phase.Name(e.phase), "code": e.code, "reason": e.reason_code,
                "boot_id": e.boot_id, "observed_monotonic_ns": e.observed_monotonic_ns}

    def status():
        r = rpc(w.StatusRequest())
        s = r.status
        check(s.available and (s.normal_limit, s.critical_limit, s.max_db_bytes) ==
              (20000, 5000, 819462144), "Logger not ready")
        return r.header.worker_generation, {
            k: getattr(s, k) for k in ("normal_count", "critical_count", "rejected_capacity",
                                       "rejected_conflict", "uncertain_writes")}

    def page(generation):
        p = rpc(w.PageRequest(limit=16), generation).page
        check(p.available, "Logger page unavailable")
        return [record(r) for r in p.records]

    def lookup(generation, event_id):
        l = rpc(w.LookupRequest(event_id=event_id), generation).lookup
        check(l.state == w.FOUND, "Receipt unavailable: " + event_id)
        return record(l.record)

    return status, page, lookup


def interrupt(sig, _frame):
    raise KeyboardInterrupt("Logger test interrupted by signal " + str(sig))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sch-event", required=True, help="known committed SCH LIVE event ID")
    parser.add_argument("--critical-event", required=True, help="known committed SSM critical LIVE event ID")
    args = parser.parse_args()
    check(os.getresuid() == (0, 0, 0) and sys.stdin.isatty(), "sudo and interactive terminal required")
    root_file(JOURNAL / "lock")
    with (JOURNAL / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        manifest = load_manifest()
        check(manifest["phase"] == "APPLIED" and tracked() == manifest["new"], "Activation baseline differs")
        before = snapshot()
        logger_before = properties(LOGGER, "ActiveState", "UnitFileState", "MainPID")
        check(logger_before["ActiveState"] == "active" and logger_before["UnitFileState"] == "enabled"
              and int(logger_before["MainPID"]) > 0, "Logger not active/enabled")
        status, page, lookup = reader()
        generation, counts = status()
        sch = lookup(generation, args.sch_event)
        critical = lookup(generation, args.critical_event)
        boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        check(sch["source"] == "SCH" and critical["source"] == "SSM" and critical["severity"] == "CRITICAL",
              "Wrong reference event sources")
        check(sch["boot_id"] == boot and critical["boot_id"] == boot,
              "Reference events from another boot; inspect current evidence first")
        high = max(r["sequence"] for r in page(generation))
        for sig in (signal.SIGTERM, signal.SIGHUP):
            signal.signal(sig, interrupt)
        start_ns = end_ns = 0
        # Always attempt to start the previously enabled Logger, including
        # timeout, Ctrl-C and failed stop. No other unit is stopped/started.
        try:
            ctl("stop", LOGGER)
            check(properties(LOGGER, "ActiveState", "MainPID") ==
                  {"ActiveState": "inactive", "MainPID": "0"}, "Logger did not stop")
            start_ns = time.monotonic_ns()
            check(snapshot() == before, "Source or preserved state changed with Logger stopped")
            print("LOGGER_OFFLINE_SOURCE_CHAIN_OK", flush=True)
            print("HUD: if signed in, LOGOUT. Sign in as INSPECTOR, wait for connected state, "
                  "then LOGOUT. Do not send any control command. Press Enter here when done (120 s).", flush=True)
            ready, _, _ = select.select([sys.stdin], [], [], 120)
            check(ready and sys.stdin.readline() != "", "Authentication-test confirmation timed out")
            check(properties(LOGGER, "ActiveState", "MainPID") ==
                  {"ActiveState": "inactive", "MainPID": "0"}, "Logger restarted during outage")
            check(snapshot() == before, "Source or preserved state changed during outage")
            end_ns = time.monotonic_ns()
        finally:
            ctl("start", LOGGER)
            print("LOGGER_RESTART_REQUESTED", flush=True)

        deadline = time.monotonic() + 30
        result = None
        last = ""
        while time.monotonic() < deadline:
            try:
                new_generation, after_counts = status()
                check(new_generation != generation, "Logger generation not replaced")
                check(lookup(new_generation, sch["event_id"]) == sch and
                      lookup(new_generation, critical["event_id"]) == critical, "Committed receipt changed")
                records = [r for r in page(new_generation) if
                           r["sequence"] > high and r["source"] == "SCH" and
                           r["instance"] == sch["instance"] and r["boot_id"] == boot and
                           start_ns <= r["observed_monotonic_ns"] <= end_ns]
                codes = {(r["code"], r["reason"]) for r in records}
                if {("SCH_OWNERSHIP_HELD", "INSPECTOR_ASSIGNED"),
                    ("SCH_OWNERSHIP_INHIBITED", "OWNER_LOGOUT")} <= codes:
                    check(after_counts["normal_count"] + after_counts["critical_count"] >=
                          counts["normal_count"] + counts["critical_count"] + 2,
                          "Ledger count did not grow by the two offline events")
                    check(not any(after_counts[k] for k in ("rejected_capacity", "rejected_conflict",
                                                           "uncertain_writes")),
                          "New writer reported rejected/uncertain operations")
                    result = {"result": "LOGGER_C23_OPERATIONAL_RECOVERY_PASS",
                              "old_generation": generation, "new_generation": new_generation,
                              "outage_seconds": round((end_ns - start_ns) / 1e9, 3),
                              "previous_receipts_unchanged": [sch["event_id"], critical["event_id"]],
                              "events_observed_while_offline": records, "status_before": counts,
                              "status_after": after_counts}
                    break
                last = "Required offline Inspector assignment/logout records not yet visible"
            except (OSError, RuntimeError, ValueError) as exc:
                last = str(exc)
            time.sleep(0.25)
        check(result is not None, "Logger recovery evidence missing: " + last)
        check(snapshot() == before, "Source or preserved state changed after Logger restart")
        logger_after = properties(LOGGER, "ActiveState", "UnitFileState", "MainPID")
        check(logger_after["ActiveState"] == "active" and logger_after["UnitFileState"] == "enabled"
              and int(logger_after["MainPID"]) > 0, "Logger not restored")
        result["sources_unchanged"] = before["units"]
        print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
