"""Isolated Vision worker; capture execution opt-in at composition only."""

import argparse
from dataclasses import replace
import logging
import os
from pathlib import Path
import signal
import stat
from threading import Event, Lock, Thread
import time
from uuid import uuid4

from libraries.ycl.protocol import ProtocolError
from libraries.ycl.transport import LocalRouter, TransportError, reconcile_stale_endpoint
from storage.catalogue import Catalogue
from storage.recovery import Recovery
from vision.manager import CameraManager
from vision.capture_execution import CaptureExecution
from vision.capture_profiles import select_bench_profile
from vision.provider import CameraBinding
from vision.worker_protocol import WorkerSnapshot, respond_vision

LOG = logging.getLogger(__name__)
IPC_POLL_MS = 100
SHUTDOWN_WARNING_S = 10


class CameraWorker:
    """One owner thread constructs, uses and releases all mutable resources.

    IPC reads frozen observations, admits one slot and records fence decisions.
    No native handle or SQLite connection crosses this boundary.
    """

    def __init__(self, root, binding, stop, *, provider_factory,
                 catalogue_factory=Catalogue, recovery_factory=Recovery, capture_profile=None):
        self.root, self.binding, self.stop = root, binding, stop
        self.provider_factory = provider_factory
        self.catalogue_factory = catalogue_factory
        self.recovery_factory = recovery_factory
        self._lock = Lock()
        # No profile means deny-all. D.3.4 explicitly resolves the isolated BENCH profile.
        self.capture_execution = (CaptureExecution(binding, capture_profile, stop)
                                  if capture_profile is not None else None)
        self._snapshot = WorkerSnapshot(binding, "STARTING", time.monotonic_ns(), "NOT_OPEN",
                                        capture_activity="DISABLED")

    def snapshot(self):
        with self._lock:
            snapshot = self._snapshot
        if self.capture_execution is not None:
            activity, rid = self.capture_execution.activity()
            snapshot = replace(snapshot, capture_activity=activity, capture_request_id=rid,
                               observed_ns=time.monotonic_ns())
        return snapshot

    def _publish(self, **changes):
        with self._lock:
            self._snapshot = replace(self._snapshot, observed_ns=time.monotonic_ns(), **changes)

    def run(self):
        catalogue = provider = manager = None
        failure = None
        phase = "STORAGE_OPEN_FAILED"
        try:
            catalogue = self.catalogue_factory(self.root)
            self._publish(storage_state="RECOVERING")
            phase = "STORAGE_RECOVERY_FAILED"
            with self.recovery_factory(catalogue) as recovery:
                self._publish(recovery_mode=recovery.mode)
                while not recovery.done and not self.stop.is_set():
                    recovery.step()
                if not recovery.complete:
                    if self.stop.is_set():
                        raise RuntimeError("startup recovery interrupted")
                    raise RuntimeError("startup recovery incomplete")
            # Recovery can finish its scan while preserving unresolved sets.
            # Report that distinctly; never treat an unfinished commit as ready.
            phase = "STORAGE_RECOVERY_CHECK_FAILED"
            if (catalogue.next_operation("ADMITTED") is not None
                    or catalogue.next_operation("SEALED") is not None
                    or catalogue.next_unsettled() is not None):
                phase = "STORAGE_RECONCILIATION_REQUIRED"
                raise RuntimeError("unresolved catalogue operations preserved")
            self._publish(storage_state="STORAGE_READY")
            if not self.stop.is_set():
                phase = "PROVIDER_SETUP_FAILED"
                provider = self.provider_factory(self.binding)
                self._publish(camera=provider.status())
                phase = "MANAGER_SETUP_FAILED"
                executor = self.capture_execution
                if executor is None:
                    manager = CameraManager(provider, catalogue, authority_check=lambda _: False)
                else:
                    def checkpoint(scope, point, operation_id):
                        self._publish(camera=provider.status())
                        return executor.checkpoint(scope, point, operation_id)

                    def progress(state, operation_id):
                        executor.progress(state, operation_id)
                        # No provider call between the final permit and capture submission.
                        if state != "ACQUIRING":
                            self._publish(camera=provider.status())

                    manager = CameraManager(provider, catalogue, checkpoint_check=checkpoint,
                                            progress=progress)
                if not self.stop.is_set():
                    self._publish(state="READY")
                    phase = "CAPTURE_EXECUTOR_FAILED"
                    if executor is None:
                        self.stop.wait()
                    else:
                        executor.run(manager, lambda camera: self._publish(camera=camera))
        except BaseException as exc:
            failure = phase
            LOG.error("%s: %s", phase, str(exc)[:512])
            changes = {"state": "ERROR", "error_code": failure}
            if phase.startswith("STORAGE_"):
                changes["storage_state"] = "STORAGE_ERROR"
            self._publish(**changes)
        finally:
            # Drop the manager before releasing the resources it references.
            manager = None
            if failure is None:
                self._publish(state="STOPPING")
            if provider is not None:
                try:
                    provider.release()
                    self._publish(camera=provider.status())
                except BaseException as exc:
                    failure = failure or "PROVIDER_RELEASE_FAILED"
                    LOG.error("PROVIDER_RELEASE_FAILED: %s", str(exc)[:512])
                    # Do not publish a previous ownership observation as current.
                    self._publish(camera=None, state="ERROR", error_code=failure)
            if catalogue is not None:
                try:
                    clean = catalogue.clean_shutdown()
                    self._publish(clean_shutdown=clean,
                                  storage_state="CLOSED" if clean else "STORAGE_ERROR")
                    if not clean:
                        failure = failure or "STORAGE_SHUTDOWN_INCOMPLETE"
                except BaseException as exc:
                    failure = failure or "STORAGE_SHUTDOWN_FAILED"
                    LOG.error("STORAGE_SHUTDOWN_FAILED: %s", str(exc)[:512])
                    self._publish(storage_state="STORAGE_ERROR")
                finally:
                    try:
                        catalogue.close()
                    except BaseException as exc:
                        failure = failure or "STORAGE_SHUTDOWN_FAILED"
                        LOG.error("STORAGE_CLOSE_FAILED: %s", str(exc)[:512])
                        self._publish(storage_state="STORAGE_ERROR")
            self._publish(state="ERROR" if failure else "STOPPED", error_code=failure)


def serve(path, worker):
    """IPC owner is the calling thread. Bind before starting the storage owner."""
    generation = str(uuid4())
    thread = Thread(target=worker.run, name="vision-owner", daemon=False)
    with LocalRouter(path) as router:
        thread.start()
        try:
            stop_deadline = None
            warned = False
            while not worker.stop.is_set() or thread.is_alive():
                if worker.stop.is_set():
                    if stop_deadline is None:
                        stop_deadline = time.monotonic() + SHUTDOWN_WARNING_S
                    if not warned and time.monotonic() >= stop_deadline:
                        LOG.error("SHUTDOWN_PENDING: owner still active; no clean shutdown confirmed")
                        warned = True
                try:
                    request = router.receive(IPC_POLL_MS)
                except TransportError as exc:
                    if exc.code in ("INVALID_FRAMING", "INVALID_SIZE", "INVALID_ROUTE"):
                        continue
                    raise
                if request is None:
                    continue
                try:
                    payload = respond_vision(request.payload, generation, worker.snapshot(),
                                             capture=worker.capture_execution)
                except ProtocolError:
                    continue  # invalid/uncorrelatable traffic is not an application action
                try:
                    router.reply(request, payload)
                except TransportError as exc:
                    if exc.code != "ROUTE_UNAVAILABLE":
                        raise
        finally:
            worker.stop.set()
            thread.join(SHUTDOWN_WARNING_S)
            if thread.is_alive():
                LOG.error("SHUTDOWN_PENDING: owner still active; no clean shutdown confirmed")
                # No forced release from the IPC thread. Wait for the owner;
                # a supervisor/operator may explicitly terminate the process.
                thread.join()
    return worker.snapshot()


def _private_directory(path):
    info = path.lstat()
    if (path.resolve(strict=True) != path or not stat.S_ISDIR(info.st_mode)
            or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700):
        raise ValueError("directory must be canonical, owned, mode 0700")


def isolated_root(value, *, prepare_storage=True):
    path = Path(value).expanduser().absolute()
    _private_directory(path)
    if path.parent != Path.home().resolve() or not path.name.startswith("yorik-vision-"):
        raise ValueError("use a dedicated private ~/yorik-vision-* directory (mktemp -d)")
    if any(entry.name not in ("worker.sock", "worker.sock.lock", "storage")
           for entry in path.iterdir()):
        raise ValueError("unexpected entry in isolated worker root")
    if not prepare_storage:
        return path
    data = path / "storage"
    data.mkdir(mode=0o700, exist_ok=True)
    _private_directory(data)
    if not (data / "catalogue.sqlite3").exists() and any(data.iterdir()):
        raise ValueError("new worker storage must be empty")
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True)
    parser.add_argument("--device-id")
    parser.add_argument("--bench-capture", action="store_true",
                        help="explicit isolated BENCH capture; existing typed authority required")
    parser.add_argument("--bench-profile", metavar="ID@REVISION",
                        help="explicit BENCH profile (default L09_BENCH@1)")
    parser.add_argument("--reconcile-endpoint", action="store_true",
                        help="explicit offline stale IPC recovery; no storage or camera access")
    args = parser.parse_args()
    if not args.reconcile_endpoint and not args.device_id:
        parser.error("--device-id is required to start the worker")
    if args.reconcile_endpoint and (args.device_id is not None or args.bench_capture
                                    or args.bench_profile is not None):
        parser.error("--reconcile-endpoint does not accept a device ID or capture opt-in")
    try:
        profile = select_bench_profile(args.bench_capture, args.bench_profile)
    except ValueError as exc:
        parser.error(str(exc))
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    stop = Event()
    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, lambda *_: stop.set())
    try:
        if args.reconcile_endpoint:
            root = isolated_root(args.root, prepare_storage=False)
            result = reconcile_stale_endpoint(root / "worker.sock")
            print("VISION_ENDPOINT_" + result, flush=True)
            return 0
        # Composition root: only this bench entry point selects the adapter.
        from vision.providers.picamera2 import PROVIDER_ID, Picamera2Provider

        root = isolated_root(args.root)
        binding = CameraBinding("CAM01", PROVIDER_ID, args.device_id)
        worker = CameraWorker(root / "storage", binding, stop, provider_factory=Picamera2Provider,
                              capture_profile=profile)
        result = serve(root / "worker.sock", worker)
        if result.state == "STOPPED" and result.clean_shutdown is True:
            print("VISION_WORKER_CLEAN_STOP", flush=True)
            return 0
        LOG.error("VISION_WORKER_FAILED: %s", result.error_code)
    except Exception as exc:
        LOG.error("VISION_WORKER_FAILED: %s", str(exc)[:512])
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
