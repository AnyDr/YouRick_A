"""Storage process: isolated mutation qualification or supervised diagnostic readiness."""
import argparse
from pathlib import Path
from contextlib import nullcontext
import signal
from threading import Event, Lock, Thread
import time
from uuid import uuid4

import storage_service_v1_pb2 as wire

from libraries.sdh.producer import ObservationDelivery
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


def storage_observation(status, *, volume_verified=False):
    """Separate semantic writer/reader state from actual working-volume bytes."""
    capacity = None
    if status.HasField("capacity"):
        capacity = {key: getattr(status.capacity, key) for key in
                    ("total_bytes", "free_bytes", "reserved_bytes", "reserve_bytes",
                     "admissible_bytes", "pressure")}
    error = ("STORAGE_UNAVAILABLE" if capacity is None else
             "WRITER_PROGRESS_STALE" if status.phase == wire.READY and not status.writer_ready else
             "STORAGE_FAILED" if status.phase == wire.FAILED else None)
    # Writer readiness is not proof of future fsync or admission. A volume
    # without verified production mount/write evidence is not declared writable.
    value = {"state": wire.Phase.Name(status.phase), "writer_ready": status.writer_ready,
             "writable": (False if capacity is not None and capacity["admissible_bytes"] == 0 else
                          True if volume_verified and capacity is not None and status.writer_ready else None),
             "unresolved_count": status.unsettled_count if status.HasField("unsettled_count") else None,
             "capacity_state": None if capacity is None else capacity["pressure"], "error_code": error}
    return value, capacity


def serve(root, *, reserve_bytes, max_unsettled, spool_budget_bytes, stop, status_producers_factory=None):
    base, _ = _private(root)
    if not base.name.startswith("yorik-storage-"):
        raise ValueError("isolated sacrificial yorik-storage-* root required")
    data, _ = _private(base / "data")
    spool, _ = _private(base / "spool")
    ipc, _ = _private(base / "ipc")
    return _serve(data, spool, ipc / "read.sock", ipc / "write.sock",
                  reserve_bytes=reserve_bytes, max_unsettled=max_unsettled,
                  spool_budget_bytes=spool_budget_bytes, stop=stop,
                  status_producers_factory=status_producers_factory)


def serve_diagnostic(data, spool, read_socket, *, reserve_bytes, max_unsettled, spool_budget_bytes,
                     stop, spool_access, read_access, status_producers_factory, volume_check, watchdog=None):
    """Trusted C6 composition: recover the catalogue; bind only a read endpoint.

    No Admit/Commit/CancelUnused socket in the diagnostic release. C6 proves
    readiness, not SCH execution authorization. No isolated CLI selects this.
    """
    volume_check()
    return _serve(data, spool, read_socket, None, reserve_bytes=reserve_bytes,
                  max_unsettled=max_unsettled, spool_budget_bytes=spool_budget_bytes,
                  stop=stop, spool_access=spool_access, read_access=read_access,
                  status_producers_factory=status_producers_factory, volume_check=volume_check, watchdog=watchdog)


def serve_capture(data, spool, read_socket, write_socket, *, reserve_bytes, max_unsettled,
                  spool_budget_bytes, stop, spool_access, read_access, write_access,
                  status_producers_factory, volume_check, watchdog=None):
    """Supervised composition only: same writer and read endpoint, private Vision write capability."""
    if write_access is None or write_socket == read_socket or not callable(volume_check):
        raise ValueError("explicit operational write capability and volume check required")
    volume_check()
    return _serve(data, spool, read_socket, write_socket, reserve_bytes=reserve_bytes,
                  max_unsettled=max_unsettled, spool_budget_bytes=spool_budget_bytes, stop=stop,
                  spool_access=spool_access, read_access=read_access, write_access=write_access,
                  status_producers_factory=status_producers_factory, volume_check=volume_check, watchdog=watchdog)


def _serve(data, spool, read_socket, write_socket, *, reserve_bytes, max_unsettled,
           spool_budget_bytes, stop, status_producers_factory, spool_access=None,
           read_access=None, write_access=None, volume_check=None, watchdog=None):
    generation = str(uuid4())
    phase = Phase()
    query_started = Event()
    query_failed = Event()

    def read_worker():
        reader = MediaReader(data)

        def status():
            s = phase.snapshot()
            try:
                if volume_check is not None:
                    try:
                        volume_check()
                    except (OSError, RuntimeError, ValueError):
                        s.phase = wire.FAILED
                        return s
                observation = reader.storage_status(reserve_bytes)
                s.capacity.CopyFrom(wire.Capacity(**observation["capacity"]))
                s.unsettled_count = observation["unsettled_count"]
            except (MediaReadError, OSError, RuntimeError, ValueError):
                return s
            # This is writer loop readiness, neither physical authority nor
            # guaranteed admission (spool/space checked durably by writer).
            s.writer_ready = (s.phase == wire.READY and
                              time.monotonic_ns() - s.progress_monotonic_ns <= MAX_TIMEOUT_MS * 10**6)
            return s
        deliveries = ()
        next_observation_ns = 0
        try:
            # Optional, trusted composition only. Sockets are owned by this
            # reader thread; acquisition is not driven by Web/IPC requests.
            if status_producers_factory is not None:
                status_producer, capacity_producer = status_producers_factory()
                deliveries = (ObservationDelivery(status_producer, interval_ms=1000, on_change=True),
                              ObservationDelivery(capacity_producer, interval_ms=5000, on_change=False))
            with LocalRouter(read_socket, hwm=1, access=read_access) as router:
                query_started.set()
                while not stop.is_set():
                    if any(d.producer is not None for d in deliveries) and time.monotonic_ns() >= next_observation_ns:
                        observed = status()
                        if watchdog is not None and observed.phase != wire.FAILED:
                            watchdog(observed.progress_monotonic_ns, MAX_TIMEOUT_MS * 10**6)
                        mono, utc = time.monotonic_ns(), time.time_ns()
                        next_observation_ns = mono + 1_000_000_000
                        for delivery, value in zip(deliveries, storage_observation(
                                observed, volume_verified=volume_check is not None and observed.HasField("capacity"))):
                            try:
                                delivery.observe(value, utc, mono)
                            except Exception as exc:
                                # Loss of publication cannot replay a write or
                                # mutate the catalogue; SDH expires its evidence.
                                print("STORAGE_SDH_PUBLICATION_RETIRED", str(exc)[:256], flush=True)
                                if volume_check is not None:
                                    # Supervisor supplies a fresh epoch after a
                                    # full owner stop; never replay a publication.
                                    query_failed.set()
                                    stop.set()
                                    break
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
            for delivery in deliveries:
                delivery.close()
            query_started.set()

    owner = thread = None
    normal_exit = False
    try:
        # Bind writer first. Generic YCL refuses stale or active endpoints.
        # Explicit reconciliation is a separate CLI action, not implicit on bind.
        with (LocalRouter(write_socket, hwm=1, access=write_access) if write_socket is not None else nullcontext()) as router:
            thread = Thread(target=read_worker, name="storage-read", daemon=True)
            thread.start()
            if not query_started.wait(5) or query_failed.is_set():
                raise RuntimeError("Storage reader did not start")
            owner = StorageOwner(data, spool, reserve_bytes=reserve_bytes,
                                 max_unsettled=max_unsettled, spool_budget_bytes=spool_budget_bytes,
                                 spool_access=spool_access, operational=write_access is not None)
            phase.update(wire.RECOVERING)
            if owner.recover(stop, phase.update):
                phase.update(wire.READY)
                print("STORAGE_READY LIVE" if write_access is not None else
                      "STORAGE_READY TEST" if router is not None else "STORAGE_READY DIAGNOSTIC", flush=True)
                while not stop.is_set():
                    if router is None:
                        # Keep actual writer progress distinct from read
                        # requests without admitting any physical operation.
                        stop.wait(.05)
                        phase.update()
                        continue
                    routed = _receive(router)
                    phase.update()
                    if routed is None or stop.is_set():
                        continue
                    phase.update(wire.WRITING)
                    try:
                        if volume_check is not None:
                            volume_check()  # never mutate a fallback or unverified volume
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
