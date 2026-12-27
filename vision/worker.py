"""Isolated Vision worker; capture execution opt-in at composition only."""

import argparse
from contextlib import ExitStack
from dataclasses import replace
import logging
import os
from pathlib import Path
import signal
import stat
from threading import Event, Lock, Thread
import time
from uuid import uuid4

from libraries.sdh.producer import ObservationDelivery
from libraries.ycl.protocol import ProtocolError
from libraries.ycl.transport import LocalRouter, TransportError, reconcile_stale_endpoint
from storage.catalogue import Catalogue
from storage.recovery import Recovery
from vision.manager import CameraManager
from vision.capture_execution import CaptureExecution
from vision.capture_profiles import select_bench_profile
from vision.provider import CameraBinding, PreviewSnapshot, PreviewState, ProviderState, ProviderError
from vision.preview_protocol import PREVIEW_WIRE_BYTES, PREVIEW_HWM, respond_preview
from vision.worker_protocol import WorkerSnapshot, respond_vision

LOG = logging.getLogger(__name__)
IPC_POLL_MS = 100
PREVIEW_CONTROL_POLL_MS = 10
SHUTDOWN_WARNING_S = 10


class CameraWorker:
    """One owner thread constructs, uses and releases all mutable resources.

    IPC reads frozen observations, admits one slot and records fence decisions.
    No native handle or SQLite connection crosses this boundary.
    """

    def __init__(self, root, binding, stop, *, provider_factory,
                 catalogue_factory=Catalogue, recovery_factory=Recovery, capture_profile=None,
                 preview_enabled=False, storage_factory=None, storage_lookup=None, retry_missing=False,
                 operational_capture=False, selection_store=None, selection=None):
        self.root, self.binding, self.stop = root, binding, stop
        if (storage_factory is None) != (storage_lookup is None):
            raise ValueError("independent Storage requires both writer client and reader")
        if storage_factory is not None and root is not None:
            raise ValueError("independent Vision must not open a local catalogue")
        self.provider_factory = provider_factory
        self.storage_factory = storage_factory
        self.generation = str(uuid4())
        self.catalogue_factory = catalogue_factory
        self.recovery_factory = recovery_factory
        self._lock = Lock()
        self._configuration_caps = None
        if type(preview_enabled) is not bool:
            raise ValueError("preview opt-in must be boolean")
        self.preview_enabled = preview_enabled
        if operational_capture and (storage_factory is None or
                                    (capture_profile is None and selection_store is None) or not preview_enabled):
            raise ValueError("trusted LIVE composition requires a profile and independent Storage with preview")
        self.operational_capture = operational_capture
        if type(retry_missing) is not bool or (retry_missing and capture_profile is not None and not operational_capture):
            raise ValueError("rediscovery is restricted to diagnostic preview")
        self.retry_missing = retry_missing
        self._preview_reader = None
        # No profile means deny-all. D.3.4 explicitly resolves the isolated BENCH profile.
        self.capture_execution = (CaptureExecution(binding, capture_profile, stop, storage_lookup=storage_lookup,
                                                    selection_store=selection_store, selection=selection)
                                  if capture_profile is not None or selection_store is not None else None)
        self._snapshot = WorkerSnapshot(binding, "STARTING", time.monotonic_ns(), "NOT_OPEN",
                                        capture_activity="DISABLED",
                                        independent_storage=storage_factory is not None)

    def snapshot(self):
        with self._lock:
            snapshot = self._snapshot
        if self.capture_execution is not None:
            activity, rid = self.capture_execution.activity()
            snapshot = replace(snapshot, capture_activity=activity, capture_request_id=rid,
                               observed_ns=(snapshot.observed_ns if snapshot.independent_storage
                                            else time.monotonic_ns()))
        return snapshot

    def profile_applicable(self, profile):
        # Probe capabilities are not configured-stream control guarantees.
        # The provider validates actual ranges again before capture.
        with self._lock:
            caps = self._configuration_caps
            camera = self._snapshot.camera
        if (caps is None or camera is None or camera.owns_device is not True
                or camera.state != ProviderState.READY or self.stop.is_set()):
            return False
        controls = {c.key for c in caps.controls}
        needed = {"auto_exposure", "exposure_time", "analogue_gain", "auto_white_balance",
                  "autofocus_mode", "autofocus_trigger"}
        if profile.colour_gains is not None:
            needed.add("colour_gains")
        return (caps.native_resolution == profile.resolution and caps.autofocus_advertised
                and caps.raw_modes_advertised and needed <= controls
                and any(m.resolution == profile.resolution for m in caps.sensor_modes))

    def preview_snapshot(self):
        # The only cross-thread provider operation is its immutable slot getter.
        # No native handle, request, or storage access is exposed to IPC.
        with self._lock:
            state = self._snapshot.state
            if self.stop.is_set() or not self.preview_enabled:
                return PreviewSnapshot()
            if state == "ERROR":
                return PreviewSnapshot(PreviewState.ERROR, error_code=self._snapshot.error_code)
            camera = self._snapshot.camera
            if camera is not None and camera.state == ProviderState.ERROR:
                return PreviewSnapshot(PreviewState.ERROR, error_code=camera.error_code or "CAMERA_ERROR")
            if state != "READY" or self._preview_reader is None:
                return PreviewSnapshot(PreviewState.STARTING if state == "STARTING" else PreviewState.STOPPED)
            snap = self._preview_reader()
        if self.capture_execution is not None and snap.state != PreviewState.ERROR:
            activity, _ = self.capture_execution.activity()
            if ((activity == "UNSETTLED" and self.storage_factory is None)
                    or (activity == "ACTIVE" and snap.state == PreviewState.STOPPED)):
                return PreviewSnapshot(PreviewState.PAUSED)
        return PreviewSnapshot() if self.stop.is_set() else snap

    def _publish(self, **changes):
        with self._lock:
            self._snapshot = replace(self._snapshot, observed_ns=time.monotonic_ns(), **changes)

    def run(self):
        catalogue = provider = manager = storage = None
        failure = None
        phase = "STORAGE_OPEN_FAILED"
        try:
            if self.storage_factory is not None:
                try:
                    storage = self.storage_factory(self.generation, lambda ready: self._publish(
                        storage_state="STORAGE_READY" if ready else "STORAGE_ERROR",
                        storage_observed_ns=time.monotonic_ns()))
                    storage.observe()
                except Exception:
                    # Preview is independent of Storage, including a missing
                    # spool/mount. Any capture executor still needs its backend.
                    self._publish(storage_state="STORAGE_ERROR", storage_observed_ns=time.monotonic_ns())
                    if storage is None and self.capture_execution is not None and not self.operational_capture:
                        raise
            else:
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
                if self.preview_enabled and not self.stop.is_set():
                    phase = "PREVIEW_SETUP_FAILED"
                    while not self.stop.is_set():
                        try:
                            caps = provider.initialize()
                            provider.start_preview()
                            with self._lock:
                                self._preview_reader = provider.preview_snapshot
                                self._configuration_caps = caps
                            self._publish(camera=provider.status())
                            break
                        except ProviderError as error:
                            actual = provider.status()
                            if (not self.retry_missing or actual.state != ProviderState.UNAVAILABLE
                                    or actual.owns_device is not False
                                    or error.code not in ("DEVICE_NOT_FOUND", "DEPENDENCY_UNAVAILABLE")):
                                raise
                            # Real owner-thread rediscovery, fixed CAM01 binding.
                            # No recovery of uncertain native ownership by retry.
                            self._publish(state="READY", camera=actual)
                            self.stop.wait(1.0)

                def poll_preview():
                    if self.stop.is_set() or provider.preview_snapshot().state != PreviewState.STREAMING:
                        return False
                    provider.poll_preview()
                    self._publish(camera=provider.status())
                    return True

                phase = "MANAGER_SETUP_FAILED"
                executor = self.capture_execution if storage is not None or not self.operational_capture else None
                if executor is None:
                    if catalogue is not None or storage is not None:
                        manager = CameraManager(provider, catalogue, storage=storage, authority_check=lambda _: False)
                else:
                    def checkpoint(scope, point, operation_id):
                        self._publish(camera=provider.status())
                        return executor.checkpoint(scope, point, operation_id)

                    def progress(state, operation_id):
                        executor.progress(state, operation_id)
                        # No provider call between the final permit and capture submission.
                        if state != "ACQUIRING":
                            self._publish(camera=provider.status())

                    manager = CameraManager(provider, catalogue, storage=storage, checkpoint_check=checkpoint,
                                            progress=progress, preview_priority=self.preview_enabled,
                                            namespace="LIVE" if self.operational_capture else "BENCH",
                                            preview_resume_allowed=lambda: not self.stop.is_set())
                if not self.stop.is_set():
                    self._publish(state="READY")
                    phase = "CAPTURE_EXECUTOR_FAILED"
                    if executor is None:
                        if self.preview_enabled:
                            phase = "PREVIEW_POLL_FAILED"
                            while not self.stop.is_set():
                                if not poll_preview():
                                    self.stop.wait(.05)
                        else:
                            self.stop.wait()
                    elif self.preview_enabled:
                        executor.run(manager, lambda camera: self._publish(camera=camera), idle=poll_preview)
                    else:
                        executor.run(manager, lambda camera: self._publish(camera=camera))
        except BaseException as exc:
            failure = phase
            LOG.error("%s: %s", phase, str(exc)[:512])
            changes = {"state": "ERROR", "error_code": failure}
            if provider is not None:
                try:
                    changes["camera"] = provider.status()
                except Exception:
                    changes["camera"] = None
            if phase.startswith("STORAGE_"):
                changes["storage_state"] = "STORAGE_ERROR"
                if self.storage_factory is not None:
                    changes["storage_observed_ns"] = time.monotonic_ns()
            self._publish(**changes)
        finally:
            # Drop the manager before releasing the resources it references.
            manager = None
            with self._lock:
                self._preview_reader = None
                self._configuration_caps = None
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
            if storage is not None:
                try:
                    storage.client.close()
                    self._publish(storage_state="CLOSED", storage_observed_ns=time.monotonic_ns())
                except Exception as exc:
                    failure = failure or "STORAGE_CLIENT_CLOSE_FAILED"
                    LOG.error("STORAGE_CLIENT_CLOSE_FAILED: %s", str(exc)[:512])
            self._publish(state="ERROR" if failure else "STOPPED", error_code=failure)


def _serve_one(router, timeout_ms, respond):
    try:
        request = router.receive(timeout_ms)
    except TransportError as exc:
        if exc.code in ("INVALID_FRAMING", "INVALID_SIZE", "INVALID_ROUTE"):
            return
        raise
    if request is None:
        return
    try:
        payload = respond(request.payload)
    except ProtocolError:
        return  # invalid/uncorrelatable traffic is not an application action
    try:
        router.reply(request, payload)
    except TransportError as exc:
        if exc.code != "ROUTE_UNAVAILABLE":
            raise


def camera_observation(snapshot, preview):
    """Report only a provider observation, never synthesize age from IPC reads."""
    camera = snapshot.camera
    if camera is None or camera.observed_monotonic_ns is None:
        return None
    return ({"state": camera.state.value, "capture_ready": camera.capture_ready,
             "owns_device": camera.owns_device, "preview_state": preview.state.value,
             "model": camera.model, "error_code": camera.error_code},
            camera.observed_ns, camera.observed_monotonic_ns)


def serve(path, worker, *, status_producer=None, preview_path=None, preview_access=None, supervised=False,
          watchdog=None, capture_adapter=None, configuration_producer=None):
    """Existing IPC thread owns both sockets; one nonblocking preview per control turn."""
    if worker.operational_capture != (capture_adapter is not None):
        raise ValueError("LIVE worker must use its SCH adapter exclusively")
    generation = str(uuid4())
    worker.generation = generation
    thread = Thread(target=worker.run, name="vision-owner", daemon=False)
    status_delivery = (None if status_producer is None else
                       ObservationDelivery(status_producer, interval_ms=1000, on_change=True))
    configuration_delivery = (None if configuration_producer is None else
        ObservationDelivery(configuration_producer, interval_ms=1000, on_change=True))
    with ExitStack() as stack:
        if configuration_delivery is not None:
            stack.callback(configuration_delivery.close)
        # Only a caller holding the trusted grant can supply a writer; the
        # isolated CLI continues without SDH or any operational authority.
        if status_delivery is not None:
            stack.callback(status_delivery.close)
        router = stack.enter_context(LocalRouter(path))
        preview = None
        if worker.preview_enabled is True:
            preview = stack.enter_context(LocalRouter(preview_path or Path(path).with_name("preview.sock"),
                                                       max_message_bytes=PREVIEW_WIRE_BYTES, hwm=PREVIEW_HWM,
                                                       access=preview_access))
        if capture_adapter is not None:
            stack.callback(capture_adapter.close)
        thread.start()
        try:
            stop_deadline = None
            warned = False
            failure = None
            while not worker.stop.is_set() or thread.is_alive():
                if worker.stop.is_set():
                    if stop_deadline is None:
                        stop_deadline = time.monotonic() + SHUTDOWN_WARNING_S
                    if not warned and time.monotonic() >= stop_deadline:
                        LOG.error("SHUTDOWN_PENDING: owner still active; no clean shutdown confirmed")
                        warned = True
                if status_delivery is not None:
                    observation = camera_observation(worker.snapshot(), worker.preview_snapshot())
                    if observation is not None:
                        if watchdog is not None and not worker.stop.is_set():
                            watchdog(observation[2], 3_000_000_000)
                        try:
                            status_delivery.observe(*observation)
                        except Exception as exc:
                            LOG.error("VISION_SDH_PUBLICATION_RETIRED: %s", str(exc)[:256])
                            status_delivery.close()
                            status_delivery = None
                            if supervised:
                                failure = "VISION_SDH_PUBLICATION_RETIRED"
                                worker.stop.set()
                if supervised and not thread.is_alive():
                    break
                if capture_adapter is not None and not worker.stop.is_set():
                    capture_adapter.step(worker)
                    if configuration_delivery is not None and capture_adapter.configuration_registered:
                        snapshot=worker.capture_execution.configuration_readback()
                        value=capture_adapter._configuration_value(snapshot)
                        # Confirm the existing in-memory owner state on the
                        # normal 1 s acquisition cadence; never poll disk or Web.
                        public=None if value is None else {"preset_id":value.preset_id,
                            "preset_revision":value.preset_revision,
                            "configuration_revision":value.revision}
                        configuration_delivery.observe(public,time.time_ns(),time.monotonic_ns())
                _serve_one(router, PREVIEW_CONTROL_POLL_MS if preview is not None else IPC_POLL_MS,
                           lambda data: respond_vision(data, generation, worker.snapshot(),
                                                       capture=None if worker.operational_capture else worker.capture_execution))
                if preview is not None:
                    try:
                        _serve_one(preview, 0, lambda data: respond_preview(
                            data, generation, worker.binding.camera_id, worker.preview_snapshot))
                    except Exception as exc:
                        # Fatal preview framing/socket fault must not retire the
                        # command channel. No auto rebind of the bulk endpoint.
                        LOG.error("PREVIEW_IPC_FAILED: %s", str(exc)[:512])
                        try:
                            preview.close()
                        except Exception as close_exc:
                            LOG.error("PREVIEW_IPC_CLOSE_FAILED: %s", str(close_exc)[:512])
                        preview = None
                        if supervised:
                            failure = "VISION_PREVIEW_IPC_FAILED"
                            worker.stop.set()
        finally:
            worker.stop.set()
            thread.join(SHUTDOWN_WARNING_S)
            if thread.is_alive():
                LOG.error("SHUTDOWN_PENDING: owner still active; no clean shutdown confirmed")
                thread.join()
    if supervised and failure:
        raise RuntimeError(failure)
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
    if any(entry.name not in ("worker.sock", "worker.sock.lock", "preview.sock", "preview.sock.lock", "storage")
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
    parser.add_argument("--isolated-storage-root",
                        help="existing private ~/yorik-storage-* service root; no local Catalogue")
    parser.add_argument("--bench-preview", action="store_true",
                        help="explicit local BENCH preview; does not grant capture authority")
    reconcile = parser.add_mutually_exclusive_group()
    reconcile.add_argument("--reconcile-endpoint", action="store_true",
                        help="explicit offline stale IPC recovery; no storage or camera access")
    reconcile.add_argument("--reconcile-preview-endpoint", action="store_true",
                           help="explicit offline stale preview IPC recovery")
    args = parser.parse_args()
    offline = args.reconcile_endpoint or args.reconcile_preview_endpoint
    if not offline and not args.device_id:
        parser.error("--device-id is required to start the worker")
    if offline and (args.device_id is not None or args.bench_capture or args.bench_preview
                    or args.bench_profile is not None or args.isolated_storage_root is not None):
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
        if offline:
            root = isolated_root(args.root, prepare_storage=False)
            endpoint = "preview.sock" if args.reconcile_preview_endpoint else "worker.sock"
            result = reconcile_stale_endpoint(root / endpoint)
            print(("VISION_PREVIEW_ENDPOINT_" if args.reconcile_preview_endpoint else "VISION_ENDPOINT_")
                  + result, flush=True)
            return 0
        # Composition root: only this bench entry point selects the adapter.
        from vision.providers.picamera2 import PROVIDER_ID, Picamera2Provider

        independent = args.isolated_storage_root is not None
        root = isolated_root(args.root, prepare_storage=not independent)
        binding = CameraBinding("CAM01", PROVIDER_ID, args.device_id)
        with ExitStack() as stack:
            options = {}
            if independent:
                from storage.client import StorageClient
                from vision.storage_capture import CaptureStorage

                service_root = Path(args.isolated_storage_root).expanduser().absolute()
                _private_directory(service_root)
                if (service_root.parent != Path.home().resolve()
                        or not service_root.name.startswith("yorik-storage-") or (root / "storage").exists()):
                    raise ValueError("separate dedicated private ~/yorik-storage-* and empty Vision data root required")
                for name in ("spool", "ipc"):
                    _private_directory(service_root / name)
                history = stack.enter_context(StorageClient(service_root / "ipc"))

                def lookup(request_id, scope):
                    observed = history.status()
                    return history.lookup(request_id, scope, generation=observed["generation"])

                def create_storage(generation, observe):
                    return CaptureStorage(StorageClient(service_root / "ipc"), service_root / "spool",
                                          generation, on_status=observe)

                options = {"storage_factory": create_storage, "storage_lookup": lookup}
            worker = CameraWorker(None if independent else root / "storage", binding, stop,
                                  provider_factory=Picamera2Provider, capture_profile=profile,
                                  preview_enabled=args.bench_preview, **options)
            result = serve(root / "worker.sock", worker)
        if result.state == "STOPPED" and (independent or result.clean_shutdown is True):
            print("VISION_WORKER_STOPPED" if independent else "VISION_WORKER_CLEAN_STOP", flush=True)
            return 0
        LOG.error("VISION_WORKER_FAILED: %s", result.error_code)
    except Exception as exc:
        LOG.error("VISION_WORKER_FAILED: %s", str(exc)[:512])
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
