"""Isolated Storage process. No LIVE mode, systemd install or hardware access."""
import argparse
from pathlib import Path
import signal
from threading import Event, Lock, Thread
import time
from uuid import uuid4

import storage_service_v1_pb2 as wire

from libraries.ycl.protocol import ProtocolError
from libraries.ycl.transport import LocalRouter, TransportError, MAX_TIMEOUT_MS, reconcile_stale_endpoint
from storage.protocol import respond
from storage.reader import MediaReader, MediaReadError
from storage.service import StorageOwner, _private


class Phase:
    def __init__(self):
        self.lock = Lock()
        self.phase = wire.STARTING
        self.since = self.progress = time.monotonic_ns()

    def update(self, phase=None):
        with self.lock:
            now = time.monotonic_ns()
            if phase is not None and phase != self.phase:
                self.phase, self.since = phase, now
            self.progress = now

    def snapshot(self):
        with self.lock:
            return wire.Status(phase=self.phase, phase_since_monotonic_ns=self.since,
                               progress_monotonic_ns=self.progress)


def _receive(router):
    try:
        return router.receive(50)
    except TransportError as exc:
        if exc.code not in ("INVALID_ROUTE", "INVALID_FRAMING", "INVALID_SIZE"):
            raise
        return None


def _reply(router, routed, data):
    try:
        router.reply(routed, data)
    except TransportError as exc:
        if exc.code != "ROUTE_UNAVAILABLE":
            raise
        # The durable result remains available through Lookup; no replay.


def serve(root, *, reserve_bytes, max_unsettled, spool_budget_bytes, stop):
    base, _ = _private(root)
    if not base.name.startswith("yorik-storage-"):
        raise ValueError("isolated sacrificial yorik-storage-* root required")
    data, _ = _private(base / "data")
    spool, _ = _private(base / "spool")
    ipc, _ = _private(base / "ipc")
    generation = str(uuid4())
    phase = Phase()
    query_started = Event()
    query_failed = Event()

    def read_worker():
        reader = MediaReader(data)

        def status():
            s = phase.snapshot()
            try:
                observation = reader.storage_status(reserve_bytes)
                s.capacity.CopyFrom(wire.Capacity(**observation["capacity"]))
                s.unsettled_count = observation["unsettled_count"]
            except MediaReadError:
                return s
            # This is writer loop readiness, neither physical authority nor
            # guaranteed admission (spool/space checked durably by writer).
            s.writer_ready = (s.phase == wire.READY and
                              time.monotonic_ns() - s.progress_monotonic_ns <= MAX_TIMEOUT_MS * 10**6)
            return s
        try:
            with LocalRouter(ipc / "read.sock", hwm=1) as router:
                query_started.set()
                while not stop.is_set():
                    routed = _receive(router)
                    if routed is not None:
                        try:
                            result = respond(routed.payload, generation, reader=reader, status=status)
                        except ProtocolError:
                            continue
                        _reply(router, routed, result)
        except Exception:
            query_failed.set()
            stop.set()
            raise
        finally:
            query_started.set()

    owner = thread = None
    normal_exit = False
    try:
        # Bind writer first. Generic YCL refuses stale or active endpoints.
        # Explicit reconciliation is a separate CLI action, not implicit on bind.
        with LocalRouter(ipc / "write.sock", hwm=1) as router:
            thread = Thread(target=read_worker, name="storage-read", daemon=True)
            thread.start()
            if not query_started.wait(5) or query_failed.is_set():
                raise RuntimeError("Storage reader did not start")
            owner = StorageOwner(data, spool, reserve_bytes=reserve_bytes,
                                 max_unsettled=max_unsettled, spool_budget_bytes=spool_budget_bytes)
            phase.update(wire.RECOVERING)
            if owner.recover(stop, phase.update):
                phase.update(wire.READY)
                print("STORAGE_READY TEST", flush=True)
                while not stop.is_set():
                    routed = _receive(router)
                    phase.update()
                    if routed is None or stop.is_set():
                        continue
                    phase.update(wire.WRITING)
                    try:
                        result = respond(routed.payload, generation, owner=owner)
                    except ProtocolError:
                        continue
                    finally:
                        phase.update(wire.READY)
                    _reply(router, routed, result)
                normal_exit = not query_failed.is_set()
            else:
                print("STORAGE_RECOVERY_INCOMPLETE", flush=True)
    finally:
        phase.update(wire.STOPPING if normal_exit else wire.FAILED)
        stop.set()
        try:
            if owner is not None:
                clean = owner.close(clean=normal_exit)
                print("STORAGE_CLEAN_STOP" if clean else "STORAGE_UNSETTLED_STOP", flush=True)
        finally:
            if thread is not None:
                thread.join(5)
                if thread.is_alive():
                    raise RuntimeError("Storage reader did not stop")
    if query_failed.is_set() or not normal_exit:
        raise RuntimeError("Storage did not complete normal lifecycle")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--isolated-root", required=True, type=Path)
    parser.add_argument("--reserve-bytes", required=True, type=int)
    parser.add_argument("--max-unsettled", required=True, type=int)
    parser.add_argument("--spool-budget-bytes", required=True, type=int)
    parser.add_argument("--reconcile-stale-ipc", action="store_true",
                        help="explicit stopped-owner endpoint reconciliation only; does not launch")
    args = parser.parse_args()
    base, _ = _private(args.isolated_root)
    if not base.name.startswith("yorik-storage-"):
        parser.error("isolated sacrificial yorik-storage-* root required")
    if args.reconcile_stale_ipc:
        ipc, _ = _private(base / "ipc")
        for name in ("write.sock", "read.sock"):
            print(name, reconcile_stale_endpoint(ipc / name), flush=True)
        return
    stop = Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    serve(base, reserve_bytes=args.reserve_bytes, max_unsettled=args.max_unsettled,
          spool_budget_bytes=args.spool_budget_bytes, stop=stop)


if __name__ == "__main__":
    main()
