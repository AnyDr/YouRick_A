"""One synchronous capture owner, zero queued requests; no native camera imports.

Caller supplies the existing authority fence; this module does not interpret
roles or dispatch robot actions. Storage owns the durable result.
"""

from dataclasses import asdict
import hashlib
import io
import json
import logging
from pathlib import Path
from threading import current_thread
import time
from uuid import uuid4

from storage.publication import Publication
from vision.provider import PreviewState, ProviderError, ProviderState
from vision.capture_authority import Checkpoint

SINGLE_FRAME_RESERVATION = 64 * 1024**2
METADATA_BUDGET = 64 * 1024
LOG = logging.getLogger(__name__)


def _json_object(value):
    return json.loads(json.dumps(value, allow_nan=False))


def _digest(payload):
    return hashlib.sha256(payload).hexdigest()


def _boot_id():
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    except OSError:
        return None


class CameraManager:
    def __init__(self, provider, catalogue=None, *, storage=None, authority_check=None, checkpoint_check=None, progress=None,
                 reservation=SINGLE_FRAME_RESERVATION, preview_priority=False, preview_resume_allowed=None,
                 namespace="BENCH"):
        if type(reservation) is not int or reservation <= METADATA_BUDGET:
            raise ValueError("invalid single-frame reservation")
        if (catalogue is None) == (storage is None):
            raise ValueError("exactly one Storage backend required")
        if namespace not in ("BENCH", "LIVE") or (namespace=="LIVE" and (storage is None or checkpoint_check is None)):
            raise ValueError("LIVE capture requires independent Storage and checkpoints")
        self.namespace = namespace
        self.provider = provider
        self.catalogue = catalogue  # explicit legacy BENCH only
        self.storage = storage
        self.publication = Publication(catalogue) if catalogue is not None else None
        if storage is not None and reservation != SINGLE_FRAME_RESERVATION:
            raise ValueError("independent Storage uses the agreed single-frame budget")
        if (authority_check is None) == (checkpoint_check is None):
            raise ValueError("exactly one authority callback required")
        self.authority_check = authority_check
        self.checkpoint_check = checkpoint_check
        self.progress = progress
        self.reservation = reservation
        if type(preview_priority) is not bool:
            raise ValueError("preview_priority must be explicit boolean")
        self._preview_priority = preview_priority
        self._preview_resume_allowed = preview_resume_allowed
        self._thread = current_thread()
        self._active = False
        self._pending = None
        self.state = "IDLE"

    def _authority(self, scope, checkpoint, operation_id=None):
        accepted = (self.checkpoint_check(scope, checkpoint, operation_id)
                    if self.checkpoint_check is not None else self.authority_check(scope))
        if accepted is not True:
            raise ProviderError("AUTHORITY_DENIED", "capture authority not confirmed")

    def parameters(self, profile):
        return _json_object({"schema": 1, "binding": asdict(self.provider.binding),
                             "profile": asdict(profile), "namespace": "BENCH"})

    def _progress(self, state, operation_id):
        self.state = state
        if self.progress is not None:
            self.progress(state, operation_id)

    def _restore_preview(self):
        # A committed receipt must not be invalidated by a later video fault.
        # Restoration is permitted only with a positively known healthy owner.
        start = time.perf_counter_ns()
        status = self.provider.status()
        if self._preview_resume_allowed is not None and not self._preview_resume_allowed():
            outcome = {"state": "BLOCKED", "error_code": "WORKER_STOPPING"}
        elif status.state != ProviderState.READY or status.owns_device is not True:
            outcome = {"state": "BLOCKED", "error_code": status.error_code or "PREVIEW_RESUME_UNSAFE"}
        else:
            try:
                self.provider.resume_preview_after_capture()
                outcome = {"state": "RESUMED"}
            except Exception as exc:
                outcome = {"state": "FAILED", "error_code": getattr(exc, "code", "PREVIEW_RESUME_FAILED"),
                           "detail": str(exc)[:512]}
        outcome["elapsed_ms"] = (time.perf_counter_ns() - start) / 1e6
        if outcome["state"] != "RESUMED":
            LOG.warning("PREVIEW_RESTORE_FAILED: %s", outcome)
        return outcome

    def capture(self, request_id, scope, profile):
        if self._thread is not current_thread():
            raise ProviderError("WRONG_THREAD", "capture owner thread required")
        if self._active:
            raise ProviderError("BUSY", "zero queued captures")
        if self.catalogue is not None and self.catalogue.needs_startup_recovery:
            raise ProviderError("RECOVERY_REQUIRED", "finish targeted storage recovery first")
        if self._pending is not None and (self._pending["request_id"] != request_id
                                           or self._pending.get("scope") != scope):
            raise ProviderError("PENDING_CAPTURE", "reconcile retained original first")

        self._active = True
        self.state = "ADMITTING"
        try:
            parameters = self.parameters(profile)
            if self.storage is not None and self._pending is not None:
                # A retained original can only reconcile with the exact
                # existing reservation. Never admit again after a lost reply,
                # different Storage root or missing history.
                if self._pending["parameters"] != parameters:
                    raise ProviderError("REQUEST_CONFLICT", "pending capture profile differs")
                self.state = "PENDING_STORAGE"
                observed = self.storage.lookup(request_id, scope)
                if (observed.get("operation_id") != self._pending["operation_id"]
                        or observed["state"] not in ("RESERVED", "UNSETTLED", "COMMITTED")):
                    raise ProviderError("STORAGE_RECONCILIATION_REQUIRED", "retained original not matched")
                return self._save(self._pending, {}, replay=True)
            self._authority(scope, Checkpoint.ADMISSION)
            start = time.perf_counter_ns()
            if self.storage is not None:
                op = self.storage.admit(request_id, scope, profile, self.provider.binding.camera_id)
                operation_id = op["operation_id"]
            else:
                op = self.catalogue.admit(request_id, scope, parameters, self.reservation)
                operation_id = op["id"]
            timings = {"admission_ms": (time.perf_counter_ns() - start) / 1e6}
            if not op.get("created", False):
                if (self._pending is not None and op["state"] not in ("ABANDONED", "CANCELLED")
                        and self._pending["operation_id"] == operation_id):
                    return self._save(self._pending, timings, replay=True)
                if op["state"] == "COMMITTED":
                    if self.storage is not None:
                        # Historical durable receipt is not a current file audit.
                        receipt = op["receipt"]
                    else:
                        seal = self.catalogue.set_record(operation_id)
                        receipt = self.publication.commit_set(operation_id, list(json.loads(seal["members"])))
                    self.state = "COMPLETED"
                    return self._result(receipt, replay=True, timings=timings)
                if self.storage is not None and op["state"] in ("RESERVED", "UNSETTLED"):
                    self._progress("SAVING", operation_id)
                    receipt = self.storage.reconcile_existing(request_id, scope, operation_id,
                                                              self.provider.binding.camera_id, profile)
                    if receipt is not None:
                        self.state = "COMPLETED"
                        return self._result(receipt, replay=True, timings=timings)
                self.state = op["state"] if op["state"] == "CANCELLED" else "UNCERTAIN"
                return {"state": self.state, "operation_id": operation_id,
                        "catalogue_state": op["state"], "replay": True}
            if self.storage is not None and op["state"] != "RESERVED":
                raise ProviderError("STORAGE_OUTCOME_UNKNOWN", "new reservation not confirmed")
            capture_dispatched = False
            preview_paused = False
            try:
                self._progress("PREPARING", operation_id)
                if self._preview_priority and self.provider.preview_snapshot().state == PreviewState.STREAMING:
                    start = time.perf_counter_ns()
                    self.provider.stop_preview()
                    preview_paused = True
                    timings["preview_pause_ms"] = (time.perf_counter_ns() - start) / 1e6
                start = time.perf_counter_ns()
                if self.provider.status().state == ProviderState.UNAVAILABLE:
                    self.provider.initialize()
                configured = self.provider.configure(profile)
                timings["prepare_ms"] = (time.perf_counter_ns() - start) / 1e6
                self._progress("FOCUSING", operation_id)
                start = time.perf_counter_ns()
                self.provider.autofocus(profile.autofocus_timeout_s)
                timings["autofocus_ms"] = (time.perf_counter_ns() - start) / 1e6
                self._authority(scope, Checkpoint.BEFORE_EXPOSURE, operation_id)
                self._progress("ACQUIRING", operation_id)
                capture_dispatched = True
                start = time.perf_counter_ns()
                frame = self.provider.capture(profile.capture_timeout_s,
                                              self.reservation - METADATA_BUDGET)
                timings["capture_with_encoding_ms"] = (time.perf_counter_ns() - start) / 1e6
                timings["encoding_ms"] = frame.encoding_ms
                self.state = "ACQUIRED"
                # Stable IDs and the same original are retained in this owner
                # until publication succeeds; a retry cannot re-expose.
                self._pending = {"frame": frame, "request_id": request_id,
                                 "scope": scope, "operation_id": operation_id, "frame_id": str(uuid4()),
                                 "original_id": str(uuid4()), "metadata_id": str(uuid4()),
                                 "parameters": parameters, "configuration": configured,
                                 "boot_id": _boot_id(), "timings": dict(timings)}
                result = self._save(self._pending, timings)
            except Exception:
                if not capture_dispatched:
                    self.state = "FAILED_UNSTARTED"
                    if self.storage is not None:
                        try:
                            self.storage.cancel_unused(request_id, scope, operation_id)
                        except Exception:
                            self.state = "UNCERTAIN"
                            raise
                        finally:
                            if preview_paused:
                                self._restore_preview()
                    else:
                        self.catalogue.cancel_unused(operation_id, confirmed_unstarted=True)
                        if preview_paused:
                            self._restore_preview()
                elif self._pending is None:
                    self.state = "UNCERTAIN"
                else:
                    self.state = "PENDING_STORAGE"
                    # Independent Storage failure must not stop a known-healthy
                    # preview owner. Uncertain native ownership still blocks.
                    if self.storage is not None and preview_paused:
                        self._restore_preview()
                raise
            # Outside the acquisition/publication exception handler: a video
            # fault after durable ACK must never classify the still as uncertain.
            if preview_paused:
                result["preview_recovery"] = self._restore_preview()
            return result
        finally:
            self._active = False

    def _result(self, receipt, *, replay, timings):
        if self.storage is not None:
            return {"state": "COMPLETED", "replay": replay, "receipt": receipt,
                    "timings_ms": timings}
        members = []
        for media_id in receipt["members"]:
            row = self.catalogue.media(media_id)
            members.append({k: row[k] for k in ("id", "frame_id", "relative_path",
                                                 "expected_bytes")})
            members[-1]["sha256"] = row["expected_sha256"]
        return {"state": "COMPLETED", "replay": replay, "receipt": receipt,
                "files": members, "timings_ms": timings}

    def _save(self, pending, timings, *, replay=False):
        self._progress("SAVING", pending["operation_id"])
        try:
            frame = pending["frame"]
            op = pending["operation_id"]
            fid = pending["frame_id"]
            original = pending["original_id"]
            sidecar = pending["metadata_id"]
            context = _json_object({
                "schema": 1, "namespace": "BENCH", "mission_id": None,
                "request_id": pending["request_id"], "operation_id": op,
                "frame_id": fid, "original_media_id": original, "metadata_media_id": sidecar,
                "binding": pending["parameters"]["binding"],
                "requested_profile": pending["parameters"]["profile"],
                "configuration": pending["configuration"], "actual": frame.actual,
                "capture_metadata_check": {
                    "af_focused": frame.actual.get("af_focused"),
                    "missing_fields": [k for k in ("sensor_timestamp_ns", "exposure_us",
                                                   "analogue_gain", "colour_gains",
                                                   "af_focused") if frame.actual.get(k) is None]},
                "acquired_host_realtime_ns": frame.acquired_ns,
                "boot_id": pending["boot_id"],
                "telemetry": {"pose": None, "distance": None, "lighting": None,
                              "validity": "UNAVAILABLE"},
                "capture_timings_ms": pending["timings"],
                "original": {"extension": frame.extension, "bytes": len(frame.payload),
                             "sha256": _digest(frame.payload)}})
            if self.storage is not None:
                context["namespace"] = self.namespace
                context["material_purpose"] = "TEST"
            encoded = json.dumps(context, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
            if (not 0 < len(frame.payload) <= self.reservation - METADATA_BUDGET
                    or len(encoded) > METADATA_BUDGET):
                raise ValueError("capture payload exceeds bounded reservation")
            start = time.perf_counter_ns()
            if self.storage is not None:
                receipt = self.storage.commit(pending, encoded)
                timings["storage_commit_ms"] = (time.perf_counter_ns() - start) / 1e6
                result = self._result(receipt, replay=replay, timings=timings)
                self._pending = None
                self.state = "COMPLETED"
                return result
            if self.catalogue.operation(op)["state"] == "ADMITTED":
                self.catalogue.register_frame(op, self.provider.binding.camera_id, context, frame_id=fid)
                for media_id, extension, data in ((original, frame.extension, frame.payload),
                                                   (sidecar, "json", encoded)):
                    self.catalogue.register_media(op, kind="WORKING", extension=extension,
                                                  expected_bytes=len(data), sha256=_digest(data),
                                                  frame_id=fid, media_id=media_id)
                    if not self.catalogue.metadata(media_id):
                        self.catalogue.append_metadata(media_id, context, expected_revision=0)
                self.catalogue.seal_set(op, [original, sidecar])
            timings["registration_ms"] = (time.perf_counter_ns() - start) / 1e6
            start = time.perf_counter_ns()
            for media_id, data in ((original, frame.payload), (sidecar, encoded)):
                self.publication.publish(media_id, io.BytesIO(data))
            timings["publication_ms"] = (time.perf_counter_ns() - start) / 1e6
            start = time.perf_counter_ns()
            receipt = self.publication.commit_set(op, [original, sidecar])
            timings["ack_ms"] = (time.perf_counter_ns() - start) / 1e6
            result = self._result(receipt, replay=replay, timings=timings)
            self._pending = None
            self.state = "COMPLETED"
            return result
        except Exception:
            self.state = "PENDING_STORAGE"
            raise
