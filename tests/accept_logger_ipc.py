"""S01.C.1 real isolated YCL/Protobuf acceptance; no installed service or LIVE data."""
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

import logger_event_v1_pb2 as wire
import ycl_transport_v1_pb2 as ycl

from libraries.ycl.transport import LocalDealer, TransportError, reconcile_stale_endpoint
from logger.protocol import event_to_wire, make_request, validate_reply
from logger.store import Event


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def main():
    with tempfile.TemporaryDirectory(prefix="yorik-logger-") as directory:
        root = Path(directory).resolve()
        for name in ("data", "ipc"):
            (root / name).mkdir(mode=0o700)
        instance, boot = str(uuid4()), str(uuid4())
        command = [sys.executable, "-B", "-m", "logger.runtime",
                   "--isolated-root", str(root), "--normal-limit", "2",
                   "--critical-limit", "1"]

        def launch(create):
            return subprocess.Popen(command + (["--create"] if create else []))

        def exchange(route, payload, generation=None, *, source=instance, timeout=1000):
            request = make_request(source, payload, generation, timeout)
            with LocalDealer(root / "ipc" / (route + ".sock"), hwm=1) as client:
                raw = client.exchange(request.SerializeToString(), timeout)
            return validate_reply(raw, request)

        def ready(proc):
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline and proc.poll() is None:
                try:
                    reply = exchange("read", wire.StatusRequest(), timeout=500)
                    if reply.header.result == ycl.OK and reply.status.available:
                        return reply.header.worker_generation
                except (TransportError, FileNotFoundError):
                    pass
                time.sleep(0.05)
            raise AssertionError("isolated Logger not ready")

        def fixture(severity="NOTICE", source="SCH"):
            return Event(str(uuid4()), "TEST", source, instance, boot,
                         time.monotonic_ns(), severity, "OBSERVED", "TEST_EVENT", "SYSTEM")

        def append(e, gen, route=None, source=instance):
            return exchange(route or ("critical" if e.critical else "normal"),
                            wire.AppendRequest(event=event_to_wire(e)), gen, source=source)

        e, e2, c = fixture(), fixture(source="WEB"), fixture("CRITICAL", source="MOTION")
        process = launch(True)
        try:
            generation = ready(process)
            check(append(e, str(uuid4())).header.result == ycl.STALE_GENERATION, "stale generation")
            check(append(e, generation, "read").header.result == ycl.INVALID_REQUEST, "read mutated")
            check(append(c, generation, "normal").header.result == ycl.INVALID_REQUEST, "wrong priority")
            check(append(e, generation, source=str(uuid4())).header.result == ycl.INVALID_REQUEST, "instance mismatch")
            invalid = event_to_wire(e)
            invalid.namespace = 99
            check(exchange("normal", wire.AppendRequest(event=invalid), generation).header.result ==
                  ycl.INVALID_REQUEST, "unknown namespace accepted")
            invalid = event_to_wire(e)
            invalid.source = 99
            check(exchange("normal", wire.AppendRequest(event=invalid), generation).header.result ==
                  ycl.INVALID_REQUEST, "unknown source accepted")
            check(exchange("read", wire.LookupRequest(event_id=e.event_id), generation).lookup.state
                  == wire.NOT_FOUND, "rejected requests mutated store")
            a = append(e, generation).append
            check(a.state == wire.COMMITTED and a.created, "no durable receipt")
            receipt = a.receipt.SerializeToString()
            duplicate = append(e, generation).append
            check(not duplicate.created and duplicate.receipt.SerializeToString() == receipt, "dedup")
            altered = event_to_wire(e)
            altered.code = "CHANGED"
            check(exchange("normal", wire.AppendRequest(event=altered), generation).append.state
                  == wire.CONFLICT, "conflicting event ID")
            check(append(e2, generation).append.state == wire.COMMITTED, "second normal event")
            check(append(fixture(), generation).append.state == wire.CAPACITY, "normal quota")
            check(append(c, generation).append.state == wire.COMMITTED, "critical reservation")
            check(append(fixture("CRITICAL"), generation).append.state == wire.CAPACITY, "critical quota")
            p1 = exchange("read", wire.PageRequest(limit=2), generation).page
            check(p1.available and [r.event.event_id for r in p1.records] == [c.event_id, e2.event_id]
                  and [r.event.source for r in p1.records] == [wire.MOTION, wire.WEB]
                  and p1.HasField("next_before_sequence"), "first page")
            p2 = exchange("read", wire.PageRequest(limit=2, before_sequence=p1.next_before_sequence),
                          generation).page
            check([r.event.event_id for r in p2.records] == [e.event_id]
                  and not p2.HasField("next_before_sequence"), "second page")
            check(exchange("normal", wire.PageRequest(limit=1), generation).header.result ==
                  ycl.INVALID_REQUEST, "write route read")
            process.terminate()
            check(process.wait(timeout=10) == 0, "clean stop")
            process = launch(False)
            new_generation = ready(process)
            check(new_generation != generation, "generation reused")
            check(append(e, generation).header.result == ycl.STALE_GENERATION, "old generation replay")
            l = exchange("read", wire.LookupRequest(event_id=e.event_id), new_generation).lookup
            check(l.state == wire.FOUND and l.record.receipt.SerializeToString() == receipt,
                  "durable receipt lost after restart")
            check(append(e, new_generation).append.receipt.SerializeToString() == receipt,
                  "receipt reconciliation after restart")
            # Deliberately kill only the sacrificial process after settled commit.
            process.kill()
            process.wait(timeout=10)
            for route in ("read", "normal", "critical"):
                check(reconcile_stale_endpoint(root / "ipc" / (route + ".sock")) in
                      ("ABSENT", "REMOVED_STALE"), "explicit stale reconciliation")
            process = launch(False)
            final_generation = ready(process)
            st = exchange("read", wire.StatusRequest()).status
            check(st.normal_count == 2 and st.critical_count == 1, "quota state after abrupt exit")
            l = exchange("read", wire.LookupRequest(event_id=e.event_id), final_generation).lookup
            check(l.state == wire.FOUND and l.record.receipt.SerializeToString() == receipt,
                  "committed event lost across abrupt exit")
            process.terminate()
            check(process.wait(timeout=10) == 0, "final clean stop")
            print("LOGGER_C1_ISOLATED_IPC_PASS", flush=True)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=10)


if __name__ == "__main__":
    main()
