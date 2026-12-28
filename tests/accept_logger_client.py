"""S01.C.2 isolated C++ owners -> Python Logger, including lost receipt/restart."""
import argparse
from contextlib import ExitStack
from pathlib import Path
import select
import subprocess
import tempfile
import threading
import time
from uuid import uuid4

import logger_event_v1_pb2 as wire
from libraries.ycl.transport import LocalRouter, TransportError
from logger.protocol import respond
from logger.store import EventStore


def check(ok, why):
    if not ok:
        raise AssertionError(why)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="yorik-logger-") as directory:
        root = Path(directory).resolve()
        for name in ("data", "ipc"):
            (root / name).mkdir(mode=0o700)
        proc = subprocess.Popen([str(args.probe.resolve(strict=True)), str(root)],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        halt = threading.Event()
        found = {"id": None, "duplicate": False, "fail": None}
        worker = None

        def serve():
            # A new generation is created after the first settled append's
            # intentionally unreturned receipt. No arbitrary path cleanup.
            create = True
            try:
                while not halt.is_set():
                    generation = str(uuid4())
                    restart = False
                    with ExitStack() as stack:
                        store = stack.enter_context(EventStore(root / "data",
                            normal_limit=32, critical_limit=16, create=create))
                        create = False
                        routes = {route: stack.enter_context(LocalRouter(root / "ipc" / (route + ".sock"), hwm=1))
                                  for route in ("critical", "normal", "read")}
                        while not halt.is_set() and not restart:
                            for route, router in routes.items():
                                request = router.receive(10 if route == "critical" else 0)
                                if request is None:
                                    continue
                                reply = respond(request.payload, generation, route, store)
                                parsed = wire.LoggerReply.FromString(reply)
                                if parsed.HasField("append") and parsed.append.state == wire.COMMITTED:
                                    a = parsed.append
                                    event = wire.LoggerRequest.FromString(request.payload).append.event
                                    if found["id"] is None and event.code == "TEST_UTC":
                                        check(a.created, "first receipt not new")
                                        found["id"] = a.receipt.event_id
                                        restart = True
                                        break  # deliberately lose committed receipt, close endpoints
                                    if a.receipt.event_id == found["id"] and not a.created:
                                        found["duplicate"] = True
                                try:
                                    router.reply(request, reply)
                                except TransportError as exc:
                                    if exc.code != "ROUTE_UNAVAILABLE":
                                        raise
            except BaseException as exc:
                found["fail"] = exc
                halt.set()

        try:
            # Client starts with no Logger process or bound endpoint.
            readable, _, _ = select.select([proc.stdout], [], [], 10)
            check(readable, "native client failed to report buffered outage")
            line = proc.stdout.readline()
            print(line, end="")
            check("LOGGER_NATIVE_BUFFERED" in line, "native startup")
            worker = threading.Thread(target=serve)
            worker.start()
            output, _ = proc.communicate(timeout=40)
            print(output, end="")
            check(proc.returncode == 0 and "LOGGER_NATIVE_CLIENT_PASS" in output, "native delivery")
        finally:
            halt.set()
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=10)
            if worker is not None:
                worker.join(timeout=10)
                check(not worker.is_alive(), "isolated server join")
        if found["fail"] is not None:
            raise found["fail"]
        check(found["duplicate"], "same-ID receipt reconciliation after restart absent")
        with EventStore(root / "data", normal_limit=32, critical_limit=16) as store:
            records, cursor = store.page(16, None)
            check(cursor is None and len(records) == 16, "missing or duplicate owner records")
            check(len({r.event.event_id for r in records}) == 16, "duplicate IDs")
            counts = {source: sum(r.event.source == source for r in records)
                      for source in ("SCH", "SSM", "ROBOT_LOGIC")}
            check(counts == {"SCH": 9, "SSM": 4, "ROBOT_LOGIC": 3}, "source counts")
            check(sum(r.event.critical for r in records) == 5, "critical lane")
            check(all(r.event.namespace == "TEST" and r.event.observed_utc_ns ==
                      (1798476000000000000 if r.event.code == "TEST_UTC" else None)
                      for r in records), "namespace and immutable UTC/null receipt provenance")
            check(any(r.event.role == "INSPECTOR" and r.event.phase == "ADMITTED"
                      for r in records), "authenticated admission role")
        print("LOGGER_C2_NATIVE_IPC_PASS", flush=True)


if __name__ == "__main__":
    main()
