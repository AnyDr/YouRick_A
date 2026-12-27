"""One isolated capture slot, driven by the existing Vision owner thread.

No transport, native adapter, authority policy, new writer or command queue.
The IPC caller sees immutable observations and can record fence decisions only.
"""

from dataclasses import dataclass
import json
import logging
from threading import Condition
import time

from storage.catalogue import InsufficientSpace
from vision.capture_authority import CaptureAuthorityFence, CaptureIdentity, Challenge, uuid4_id, identifier
from vision.provider import CaptureProfile, ProviderError, ProviderState
from vision.capture_profiles import operational_preset

LOG = logging.getLogger(__name__)
WAIT_S = .05  # bound observation of the existing stop Event without another timer/thread


@dataclass(frozen=True)
class Receipt:
    frame_id: str
    original_media_id: str
    metadata_media_id: str
    original_metadata_revision: int
    sidecar_metadata_revision: int
    committed_realtime_ns: int


@dataclass(frozen=True)
class Observation:
    request_id: str
    state: str
    operation_id: str | None = None
    error_code: str | None = None
    challenge: Challenge | None = None
    receipt: Receipt | None = None


@dataclass(frozen=True)
class Intent:
    identity: CaptureIdentity
    camera_id: str
    preset_id: str
    revision: int

    @property
    def request_id(self):
        return self.identity.request_id


def _historical(catalogue, row):
    """Derive single-frame receipt from sealed Storage membership, never from paths supplied by IPC."""
    rid, op = row["request_id"], row["id"]
    if row["state"] == "CANCELLED":
        return Observation(rid, "CANCELLED", op)
    settled = catalogue.settled_receipt(op)
    if settled is None:
        return Observation(rid, "UNCERTAIN", op, "STORAGE_RECONCILIATION_REQUIRED")
    members = settled["members"]
    if len(members) != 2:
        raise ValueError("not a single-frame receipt")
    rows = [catalogue.media(mid) for mid in members]
    if any(r is None or r["operation_id"] != op or r["state"] != "COMMITTED"
           or r["kind"] != "WORKING" or not r["frame_id"] for r in rows):
        raise ValueError("invalid receipt member")
    sidecars = [r for r in rows if r["relative_path"].endswith(".json")]
    if len(sidecars) != 1 or rows[0]["frame_id"] != rows[1]["frame_id"]:
        raise ValueError("invalid single-frame membership")
    sidecar = sidecars[0]
    original = next(r for r in rows if r != sidecar)
    ids = (op, original["frame_id"], original["id"], sidecar["id"])
    if (not all(uuid4_id(x) for x in ids) or len(set(ids)) != 4
            or any(type(rev) is not int or rev <= 0 for rev in members.values())
            or type(settled["committed_ns"]) is not int or settled["committed_ns"] <= 0):
        raise ValueError("invalid settled receipt identity")
    receipt = Receipt(original["frame_id"], original["id"], sidecar["id"],
                      members[original["id"]], members[sidecar["id"]], settled["committed_ns"])
    return Observation(rid, "COMPLETED", op, receipt=receipt)


def storage_observation(result):
    """Project the independent Storage receipt without a Catalogue connection."""
    rid, state = result["request_id"], result["state"]
    op = result.get("operation_id")
    if state == "NOT_FOUND":
        return Observation(rid, "NOT_FOUND")
    if state == "CANCELLED":
        return Observation(rid, "CANCELLED", op)
    if state in ("RESERVED", "UNSETTLED", "ABANDONED"):
        return Observation(rid, "UNCERTAIN", op, "STORAGE_RECONCILIATION_REQUIRED")
    if state == "COMMITTED":
        r = result["receipt"]
        ids = (op, r["frame_id"], r["original_media_id"], r["metadata_media_id"])
        if (not all(uuid4_id(x) for x in ids) or len(set(ids)) != 4
                or r["operation_id"] != op or set(r["members"]) != set(ids[2:])
                or any(type(v) is not int or v <= 0 for v in r["members"].values())
                or type(r["committed_ns"]) is not int or r["committed_ns"] <= 0):
            raise ValueError("invalid independent Storage receipt")
        return Observation(rid, "COMPLETED", op, receipt=Receipt(
            ids[1], ids[2], ids[3], r["members"][ids[2]], r["members"][ids[3]], r["committed_ns"]))
    if state == "CONFLICT":
        return Observation(rid, "CONFLICT", error_code="REQUEST_CONFLICT")
    return Observation(rid, "BUSY", error_code="LOOKUP_UNAVAILABLE")


class CaptureExecution:
    def __init__(self, binding, profile, stop, *, storage_lookup=None, selection_store=None, selection=None):
        if not isinstance(profile, CaptureProfile) and not (profile is None and selection_store is not None):
            raise TypeError("resolved capture profile required")
        self.binding, self.profile, self.stop = binding, profile, stop
        self.selection_store = selection_store
        self.selection = selection
        if selection_store is not None:
            self.profile = operational_preset(selection.active.value).profile if selection else None
        self.storage_lookup = storage_lookup  # independent IPC-thread reader; None = legacy BENCH
        self._cv = Condition()
        self._ready = False
        self._blocked = False
        self._blocked_request_id = None
        self._job = None  # Intent or one status lookup ID; never a waiting queue
        self._intent = None
        self._latest = None
        self._lookup = None  # one bounded historical observation, not a registry
        self._fence = None

    def activity(self):
        with self._cv:
            if self._blocked:
                return "UNSETTLED", self._blocked_request_id
            if isinstance(self._job, Intent):
                return "ACTIVE", self._job.request_id
            if not self._ready or self.stop.is_set() or self.profile is None:
                return "UNSETTLED", None
            return "IDLE", None

    def _available(self):
        return self._ready and not self._blocked and not self.stop.is_set() and self.profile is not None

    def configuration_readback(self):
        with self._cv:
            return self.selection

    def apply_configuration(self, *, expected_revision, value, request_id, source, role,
                            permit_deadline_ns, applicable):
        """Serialize recipe publication with the existing single capture slot.

        No camera I/O or exposure is authorized here. The next capture uses
        exactly the immutable, durably committed selection.
        """
        with self._cv:
            before = self.selection
            if (self.selection_store is None or before is None):
                return "UNKNOWN", None, "CONFIGURATION_UNAVAILABLE"
            if (not self._available() or self._job is not None
                    or time.monotonic_ns() >= permit_deadline_ns):
                return "REJECTED", before, "CONFIGURATION_NOT_IDLE"
            try:
                profile = operational_preset(value).profile
                snapshot = self.selection_store.commit(
                    expected_revision=expected_revision, value=value,
                    request_id=request_id, source=source, role=role,
                    confirm=lambda _: not self.stop.is_set()
                    and time.monotonic_ns() < permit_deadline_ns
                    and applicable(profile))
            except Exception as exc:
                LOG.warning("CONFIGURATION_COMMIT_FAILED: %s", str(exc)[:256])
                try:
                    if self.selection_store.read() == before:
                        return "REJECTED", before, "CONFIGURATION_NOT_COMMITTED"
                except Exception:
                    pass
                # A replacement may have occurred without a durable reply.
                # A fresh supervised owner must restore it, never replay.
                self.selection = self.profile = None
                return "UNKNOWN", None, "CONFIGURATION_UNCONFIRMED"
            self.selection, self.profile = snapshot, profile
            return "APPLIED", snapshot, "CONFIGURATION_COMMITTED"

    def start(self, intent):
        with self._cv:
            rid = intent.request_id
            if self._intent is not None and rid == self._intent.request_id:
                if intent != self._intent:
                    return Observation(rid, "CONFLICT", error_code="REQUEST_CONFLICT")
                if (self.storage_lookup is not None and self._job is None and self._ready
                        and not self.stop.is_set() and self._latest.state == "PENDING_STORAGE"):
                    # Explicit same-intent reconciliation of the retained frame.
                    # CameraManager must prove the original reservation; never
                    # reuse this path to dispatch exposure.
                    self._job = intent
                    self._fence = CaptureAuthorityFence(intent.identity)
                    self._cv.notify_all()
                return self._latest
            if not self._available():
                return Observation(rid, "REJECTED", error_code="CAPTURE_UNAVAILABLE")
            if self._job is not None:
                return Observation(rid, "BUSY", error_code="CAPTURE_BUSY")
            if self.selection_store is not None and (
                    intent.camera_id, intent.preset_id, intent.revision) != (
                    self.binding.camera_id, self.profile.preset_id, self.profile.revision):
                return Observation(rid, "REJECTED", error_code="UNSUPPORTED_CAPTURE_PROFILE")
            self._intent = self._job = intent
            self._lookup = None
            self._latest = Observation(rid, "ACCEPTED")
            self._fence = CaptureAuthorityFence(intent.identity)
            self._cv.notify_all()
            return self._latest

    def status(self, request_id, authority_scope=None):
        if self.storage_lookup is not None:
            if not identifier(authority_scope):
                return Observation(request_id, "REJECTED", error_code="SCOPE_REQUIRED")
            with self._cv:
                if self._intent is not None and request_id == self._intent.request_id:
                    if self._intent.identity.authority_scope != authority_scope:
                        return Observation(request_id, "CONFLICT", error_code="REQUEST_CONFLICT")
                    return self._latest
            # No camera-owner slot, condition lock or Catalogue writer needed.
            try:
                return storage_observation(self.storage_lookup(request_id, authority_scope))
            except Exception:
                return Observation(request_id, "BUSY", error_code="LOOKUP_UNAVAILABLE")
        with self._cv:
            if self._latest is not None and request_id == self._latest.request_id:
                return self._latest
            if self._lookup is not None and self._lookup.request_id == request_id:
                return self._lookup
            if not self._available():
                return Observation(request_id, "BUSY", error_code="LOOKUP_UNAVAILABLE")
            if self._job is None:
                self._job = request_id
                self._cv.notify_all()
            # Never claim NOT_FOUND from an empty RAM cache or a busy owner.
            # A different occupied slot did not admit this lookup.
            return Observation(request_id, "BUSY", error_code=(
                "LOOKUP_PENDING" if self._job == request_id else "LOOKUP_BUSY"))

    def decide(self, apply):
        """apply is the existing typed decision validator; no authority granted here."""
        with self._cv:
            if (not self._available() or not isinstance(self._job, Intent)
                    or self._fence is None or not apply(self._fence)):
                return None
            self._cv.notify_all()
            return self._latest

    def checkpoint(self, scope, checkpoint, operation_id):
        with self._cv:
            if (not self._available() or self._fence is None
                    or self._fence.identity.authority_scope != scope):
                return False
            challenge = self._fence.issue(checkpoint)
            self._latest = Observation(challenge.identity.request_id, "WAITING_AUTHORITY",
                                       operation_id, challenge=challenge)
            while not self.stop.is_set():
                accepted = self._fence.consume(challenge)
                if accepted is not None:
                    return accepted
                remaining = (challenge.deadline_ns - time.monotonic_ns()) / 1e9
                self._cv.wait(max(0, min(WAIT_S, remaining)))
            self._fence.invalidate()
            return False

    def progress(self, state, operation_id):
        with self._cv:
            self._latest = Observation(self._intent.request_id, state, operation_id)

    def _execute(self, manager, intent):
        if self.storage_lookup is not None:
            return self._execute_storage(manager, intent)
        catalogue = manager.catalogue
        rid = intent.request_id
        try:
            known = catalogue.operation_by_request(rid)
            matches_profile = (intent.camera_id, intent.preset_id, intent.revision) == (
                self.binding.camera_id, self.profile.preset_id, self.profile.revision)
            if known is not None:
                if (not matches_profile or known["authority_scope"] != intent.identity.authority_scope
                        or json.loads(known["parameters"]) != manager.parameters(self.profile)
                        or known["requested_bytes"] != manager.reservation):
                    return Observation(rid, "CONFLICT", error_code="REQUEST_CONFLICT"), False
                result = _historical(catalogue, known)
                return result, result.state == "UNCERTAIN"
            if not matches_profile:
                return Observation(rid, "REJECTED", error_code="UNSUPPORTED_CAPTURE_PROFILE"), False
            result = manager.capture(rid, intent.identity.authority_scope, self.profile)
            row = catalogue.operation_by_request(rid)
            observed = _historical(catalogue, row)
            if (result["state"] != "COMPLETED" or observed.state != "COMPLETED"
                    or result["receipt"] != catalogue.settled_receipt(row["id"])):
                raise RuntimeError("missing settled capture receipt")
            return observed, manager.provider.status().state == ProviderState.ERROR
        except Exception as exc:
            LOG.warning("CAPTURE_EXECUTION_FAILED: %s", str(exc)[:512])
            # A failed cancel, interrupted commit or unknown native acquisition is
            # not releasable. Do not retry manager.capture or _save implicitly.
            op = self._latest.operation_id
            try:
                row = catalogue.operation_by_request(rid)
                if row is not None:
                    op = row["id"]
                    if row["state"] == "CANCELLED":
                        return (Observation(rid, "CANCELLED", op),
                                manager.provider.status().state == ProviderState.ERROR)
                    state = "PENDING_STORAGE" if manager.state == "PENDING_STORAGE" else "UNCERTAIN"
                    return Observation(rid, state, op, "STORAGE_RECONCILIATION_REQUIRED"), True
                if op is not None:
                    return Observation(rid, "UNCERTAIN", op, "STORAGE_RECONCILIATION_REQUIRED"), True
                if isinstance(exc, ProviderError) and exc.code == "AUTHORITY_DENIED":
                    return Observation(rid, "REJECTED", error_code="AUTHORITY_DENIED"), False
                if isinstance(exc, InsufficientSpace):
                    return Observation(rid, "FAILED_UNSTARTED", error_code="INSUFFICIENT_SPACE"), False
                return Observation(rid, "FAILED_UNSTARTED", error_code="CAPTURE_FAILED"), True
            except Exception:
                if op is not None:
                    return Observation(rid, "UNCERTAIN", op, "STORAGE_UNAVAILABLE"), True
                # No operation ID is known and no acquisition can have been
                # submitted without the PREPARING progress observation.
                return Observation(rid, "FAILED_UNSTARTED", error_code="STORAGE_UNAVAILABLE"), True

    def _execute_storage(self, manager, intent):
        rid, scope = intent.request_id, intent.identity.authority_scope
        if (intent.camera_id, intent.preset_id, intent.revision) != (
                self.binding.camera_id, self.profile.preset_id, self.profile.revision):
            return Observation(rid, "REJECTED", error_code="UNSUPPORTED_CAPTURE_PROFILE"), False
        try:
            result = manager.capture(rid, scope, self.profile)
            if result["state"] == "COMPLETED":
                receipt = result["receipt"]
                observed = storage_observation({"request_id": rid, "state": "COMMITTED",
                                                "operation_id": receipt["operation_id"], "receipt": receipt})
            else:
                observed = storage_observation({"request_id": rid, "operation_id": result["operation_id"],
                                                "state": result["catalogue_state"]})
            return observed, manager.provider.status().state == ProviderState.ERROR
        except Exception as exc:
            LOG.warning("CAPTURE_STORAGE_FAILED: %s", str(exc)[:512])
            op = self._latest.operation_id
            native_error = manager.provider.status().state == ProviderState.ERROR
            if manager.state == "PENDING_STORAGE" and op is not None:
                return Observation(rid, "PENDING_STORAGE", op, "STORAGE_RECONCILIATION_REQUIRED"), True
            if op is not None:
                if manager.state == "FAILED_UNSTARTED":
                    try:
                        observed = storage_observation(manager.storage.lookup(rid, scope))
                        if observed.state == "CANCELLED":
                            return observed, native_error
                    except Exception:
                        pass
                return Observation(rid, "UNCERTAIN", op, "STORAGE_RECONCILIATION_REQUIRED"), native_error
            code = getattr(exc, "code", "STORAGE_UNAVAILABLE")
            if code == "AUTHORITY_DENIED":
                return Observation(rid, "REJECTED", error_code=code), native_error
            if code in ("STORAGE_CONFLICT", "REQUEST_CONFLICT"):
                return Observation(rid, "CONFLICT", error_code="REQUEST_CONFLICT"), native_error
            if code == "STORAGE_BUSY":
                return Observation(rid, "BUSY", error_code="STORAGE_BUSY"), native_error
            # No positive admission was observed; this owner did not submit
            # exposure. A lost Admit may still leave a durable reservation.
            return Observation(rid, "FAILED_UNSTARTED", error_code="STORAGE_UNAVAILABLE"), native_error

    def run(self, manager, publish_camera, *, idle=None):
        """Called exclusively by the existing owner; all Catalogue/native work here."""
        with self._cv:
            self._ready = True
        try:
            while True:
                with self._cv:
                    while (self._job is None and not self.stop.is_set()
                           and (idle is None or (self._blocked and self.storage_lookup is None))):
                        self._cv.wait(WAIT_S)
                    job = self._job
                    if self.stop.is_set():
                        if isinstance(job, Intent):
                            self._latest = Observation(job.request_id, "REJECTED", error_code="WORKER_STOPPING")
                        self._job = None
                        return
                if job is None:
                    # At most one bounded preview poll between capture/lookup
                    # admissions; never hold the command condition over native I/O.
                    if not idle():
                        with self._cv:
                            if self._job is None and not self.stop.is_set():
                                self._cv.wait(WAIT_S)
                    continue
                if isinstance(job, Intent):
                    observation, blocked = self._execute(manager, job)
                    # Snapshot the provider only on its owner thread.
                    publish_camera(manager.provider.status())
                    with self._cv:
                        self._latest = observation
                        if blocked:
                            self._blocked = True
                            self._blocked_request_id = job.request_id
                        elif self.storage_lookup is not None:
                            self._blocked = False
                            self._blocked_request_id = None
                        self._fence.invalidate()
                        self._fence = None
                        self._job = None
                else:
                    try:
                        row = manager.catalogue.operation_by_request(job)
                        observation = _historical(manager.catalogue, row) if row else Observation(job, "NOT_FOUND")
                        blocked = observation.state == "UNCERTAIN"
                    except Exception as exc:
                        LOG.warning("CAPTURE_LOOKUP_FAILED: %s", str(exc)[:512])
                        observation = Observation(job, "BUSY", error_code="LOOKUP_FAILED")
                        blocked = True
                    with self._cv:
                        self._lookup = observation
                        if blocked:
                            self._blocked = True
                            self._blocked_request_id = job if observation.operation_id else None
                        self._job = None
        finally:
            with self._cv:
                self._ready = False
                if self._fence is not None:
                    self._fence.invalidate()
                if isinstance(self._job, Intent):
                    # Unexpected owner failure after an admitted job. Do not
                    # leave a stale active/challenge observation on a dead owner.
                    op = self._latest.operation_id
                    self._blocked = True
                    self._blocked_request_id = self._job.request_id
                    self._latest = Observation(self._job.request_id,
                                               "UNCERTAIN" if op else "FAILED_UNSTARTED",
                                               op, "OWNER_FAILED")
                self._job = None
