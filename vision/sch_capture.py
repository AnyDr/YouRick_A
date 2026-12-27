"""Actual SCH-to-existing CameraWorker binding, one owner slot, no new service.

Notices only wake the existing IPC loop. Preparation and exposure require
separate correlated, expiring replies. The native owner consumes each permit
once at its existing checkpoints. No automatic exposure/retry.
"""
import logging
from pathlib import Path
import time

import sch_command_v1_pb2 as wire

from libraries.sch.client import CaptureExecutorClient, NOTICE_LIMIT, NOTICE_FRESHNESS_NS
from libraries.ycl.protocol import VERSION, ProtocolError, parse_message
from libraries.ycl.transport import LocalSubscriber
from vision.capture_authority import CaptureIdentity, Checkpoint, capture_scope, uuid4_id
from vision.capture_execution import Intent, storage_observation

LOG = logging.getLogger(__name__)
TERMINAL = frozenset({"COMPLETED", "CANCELLED", "REJECTED", "FAILED_UNSTARTED",
                      "CONFLICT", "BUSY", "PENDING_STORAGE", "UNCERTAIN"})


class CaptureAdapter:
    """Runs on the existing Vision IPC thread; never opens the native camera."""
    def __init__(self, path, grant, access):
        self.client = CaptureExecutorClient(path, grant, access)
        self.sub = LocalSubscriber(Path(path).with_name("work.sock"), access=access)
        self.grant = grant
        self.notice = None
        self.current = None
        self.attempted = set()  # at most two checkpoints on the single slot
        self.preparation_permitted = False
        self.reconciliation_seen = None
        self.awaiting_notice_since=time.monotonic_ns()
        self.configuration_registered=False

    def close(self):
        self.sub.close()

    def _observe(self, data):
        n = parse_message(wire.CaptureNotice, data, max_message_bytes=NOTICE_LIMIT)
        if (n.protocol_version != VERSION or n.sch_generation != self.grant.generation
                or n.instance != self.grant.instance or not n.active or not n.sequence
                or not 0 <= time.monotonic_ns()-n.published_monotonic_ns < NOTICE_FRESHNESS_NS):
            return False  # an initial inactive/older-epoch announcement is not a wake
        if self.notice is not None and n.sequence <= self.notice.sequence:
            return False
        self.notice = n
        return True

    def _reference(self, op, storage=None):
        return wire.OperationRef(request_id=op.request_id, operation_id=op.operation_id,
                                 storage_operation_id=storage or "")

    def _call_for(self, op, field, payload):
        result = self.client.call(field, payload)
        if result.HasField("operation"):
            self.client.operation(result, self.grant.generation, op.request_id, op.operation_id)
        return result

    def _report(self, op, observation, *, reconcile=False, confirmed_no_admit=False):
        if observation.request_id!=op.request_id:
            raise ProtocolError("CAPTURE_OBSERVATION_IDENTITY")
        if observation.state == "COMPLETED" and observation.receipt is not None:
            report = wire.CaptureReport(operation=self._reference(op, observation.operation_id),
                disposition=wire.STORAGE_COMMITTED, reason="STORAGE_COMMITTED", reconcile=reconcile)
            receipt = observation.receipt
            report.receipt.CopyFrom(wire.StorageReceipt(operation_id=observation.operation_id,
                frame_id=receipt.frame_id, original_media_id=receipt.original_media_id,
                metadata_media_id=receipt.metadata_media_id,
                original_metadata_revision=receipt.original_metadata_revision,
                sidecar_metadata_revision=receipt.sidecar_metadata_revision,
                committed_realtime_ns=receipt.committed_realtime_ns))
        elif observation.state == "CANCELLED" and uuid4_id(observation.operation_id):
            report = wire.CaptureReport(operation=self._reference(op, observation.operation_id),
                disposition=wire.CONFIRMED_UNSTARTED, reason="STORAGE_CONFIRMED_UNSTARTED", reconcile=reconcile)
        elif confirmed_no_admit and not reconcile:
            report = wire.CaptureReport(operation=self._reference(op), disposition=wire.CONFIRMED_UNSTARTED,
                                       reason="NO_PREPARATION_CONSUMED")
        elif reconcile:
            return False  # never infer cancellation from absent or partial bytes
        else:
            report = wire.CaptureReport(operation=self._reference(op), disposition=wire.CAPTURE_OUTCOME_UNKNOWN,
                                       reason="STORAGE_OR_CAPTURE_OUTCOME_UNKNOWN")
        try:
            result = self._call_for(op, "capture_report", report)
            if result.code=="OK":
                return True
        except Exception:
            # One status-only exchange after an unconfirmed mutation.
            pass
        try:
            result = self._call_for(op, "lookup", wire.Lookup(request_id=op.request_id))
            if result.code=="OK" and result.operation.state in (wire.COMPLETED, wire.CANCELLED, wire.REJECTED, wire.EXPIRED):
                return True
        except Exception:
            pass
        LOG.warning("SCH_CAPTURE_RESULT_UNCONFIRMED request_id=%s", op.request_id)
        # Reconciliation on a new supervised generation can inspect durable
        # Storage history; it cannot re-capture. Stop only the Vision owner.
        if not reconcile:
            raise ProtocolError("SCH_CAPTURE_REPORT_UNCONFIRMED")
        return False

    def _lookup_storage(self, worker, op):
        try:
            observation=storage_observation(worker.capture_execution.storage_lookup(
                op.request_id,capture_scope(op.request_id)))
            return observation if observation.request_id==op.request_id else None
        except Exception:
            return None

    def _challenge(self, worker, observation):
        challenge = observation.challenge
        if challenge is None or challenge.challenge_id in self.attempted:
            return
        now = time.monotonic_ns()
        if now>=challenge.deadline_ns:
            return
        if challenge.checkpoint is Checkpoint.BEFORE_EXPOSURE:
            # An AF/configure step can make the old record stale. Wait only
            # within the existing owner checkpoint for current evidence.
            if (self.notice is None or not self.notice.evidence_current
                    or now-self.notice.published_monotonic_ns>=NOTICE_FRESHNESS_NS):
                return
        self.attempted.add(challenge.challenge_id)
        op = self.current
        permit = None
        try:
            if challenge.checkpoint is Checkpoint.ADMISSION:
                result = self._call_for(op, "capture_prepare", self._reference(op))
                if result.code=="OK":
                    permit=result.capture_prepare_until_monotonic_ns
            elif uuid4_id(observation.operation_id):
                result = self._call_for(op, "begin", self._reference(op, observation.operation_id))
                if result.code=="OK" and result.operation.storage_operation_id==observation.operation_id:
                    permit=result.capture_exposure_until_monotonic_ns
        except Exception:
            # A lost permit reply cannot be reconstructed, retried or consumed.
            LOG.warning("SCH_CAPTURE_CHECKPOINT_UNCONFIRMED request_id=%s", op.request_id)
        now=time.monotonic_ns()
        allow=permit is not None and now<min(permit,challenge.deadline_ns)
        if allow:
            # The SCH window may outlast the remaining local challenge. Use
            # only the earlier bound, never mint a fresh 250 ms.
            permit=min(permit,challenge.deadline_ns)
        accepted=worker.capture_execution.decide(lambda fence: fence.decide(
            challenge.identity, challenge.challenge_id, challenge.checkpoint, allow=allow,
            permit_deadline_ns=permit if allow else None, request_deadline_ns=challenge.deadline_ns))
        if challenge.checkpoint is Checkpoint.ADMISSION and accepted is not None and allow:
            self.preparation_permitted=True

    @staticmethod
    def _configuration_value(snapshot):
        if snapshot is None:
            return None
        active=snapshot.active
        from vision.capture_profiles import operational_preset
        profile=operational_preset(active.value).profile
        return wire.ConfigurationValue(preset_id=profile.preset_id,
            preset_revision=profile.revision,revision=active.revision,
            request_id=active.request_id)

    def _configuration_report(self,op,disposition,snapshot,reason,*,reconcile=False):
        report=wire.ConfigurationReport(operation=self._reference(op),
            disposition=getattr(wire,"CONFIGURATION_"+disposition),
            reason=reason,reconcile=reconcile)
        value=self._configuration_value(snapshot)
        if value is not None:
            report.active.CopyFrom(value)
        try:
            r=self._call_for(op,"configuration_report",report)
            if r.code=="OK" and disposition!="UNKNOWN":
                return True
        except Exception:
            pass
        try:
            # One status-only exchange. Never retransmit a selection or permit.
            r=self._call_for(op,"lookup",wire.Lookup(request_id=op.request_id))
            if r.code=="OK" and r.operation.HasField("configuration"):
                if r.operation.state in (wire.COMPLETED,wire.CANCELLED,wire.REJECTED,wire.EXPIRED):
                    if disposition!="UNKNOWN" and (r.operation.state!=wire.COMPLETED
                            or (value is not None and r.operation.configuration_result==value)):
                        return True
        except Exception:
            pass
        if not reconcile:
            raise ProtocolError("CONFIGURATION_RESULT_UNCONFIRMED")
        return False

    def _configuration(self,worker,op,*,reconcile=False):
        slot=worker.capture_execution
        snapshot=slot.configuration_readback()
        value=self._configuration_value(snapshot)
        wanted=op.configuration
        if reconcile:
            if value is None:
                return False
            if value==op.configuration_before:
                return self._configuration_report(op,"REJECTED",snapshot,
                    "CONFIGURATION_CONFIRMED_UNCHANGED",reconcile=True)
            if (value.revision==wanted.expected_revision+1
                    and value.request_id==op.request_id and value.preset_id==wanted.preset_id
                    and value.preset_revision==wanted.preset_revision):
                return self._configuration_report(op,"APPLIED",snapshot,
                    "CONFIGURATION_COMMITTED",reconcile=True)
            return False
        if value is None or value!=op.configuration_before:
            raise ProtocolError("CONFIGURATION_BEFORE_MISMATCH")
        try:
            r=self._call_for(op,"configuration_begin",self._reference(op))
            permit=r.configuration_permit_until_monotonic_ns if r.code=="OK" else 0
        except Exception:
            permit=0
        if not permit or time.monotonic_ns()>=permit:
            return self._configuration_report(op,"REJECTED",snapshot,"CONFIGURATION_BEGIN_UNCONFIRMED")
        disposition,snapshot,reason=slot.apply_configuration(
            expected_revision=wanted.expected_revision,
            value=f"{wanted.preset_id}@{wanted.preset_revision}",request_id=op.request_id,
            source=op.configuration_source,role=wire.TerminalRole.Name(op.configuration_role),
            permit_deadline_ns=permit,applicable=worker.profile_applicable)
        return self._configuration_report(op,disposition,snapshot,reason)

    def step(self, worker):
        data=self.sub.receive(0)
        new_notice=data is not None and self._observe(data)
        last=self.notice.published_monotonic_ns if self.notice is not None else self.awaiting_notice_since
        if time.monotonic_ns()-last>=NOTICE_FRESHNESS_NS:
            raise ProtocolError("SCH_CAPTURE_NOTICE_LOST")
        if new_notice and not self.notice.work_pending:
            self.reconciliation_seen=None
        slot=worker.capture_execution
        if not self.configuration_registered and slot is not None and slot.selection_store is not None:
            self.client.observe_configuration(self._configuration_value(slot.configuration_readback()))
            self.configuration_registered=True
        if self.current is not None:
            op=self.current
            observation=slot.status(op.request_id, capture_scope(op.request_id))
            if observation.state=="WAITING_AUTHORITY":
                self._challenge(worker, observation)
                return
            if observation.state not in TERMINAL:
                return
            if observation.state in ("PENDING_STORAGE","UNCERTAIN","FAILED_UNSTARTED"):
                durable=self._lookup_storage(worker, op)
                if durable is not None and durable.state in ("COMPLETED","CANCELLED"):
                    observation=durable
            self._report(op, observation, confirmed_no_admit=not self.preparation_permitted)
            self.current=None
            self.attempted.clear()
            self.preparation_permitted=False
            return
        if not new_notice or not self.notice.work_pending or slot is None or self.reconciliation_seen is not None:
            return
        # A retired op may be reconciled even if the new camera is absent.
        # For new requests SSM and SCH enforce actual evidence at admission;
        # start() positively rejects if the local slot is not ready.
        result=self.client.call("claim",wire.Claim())
        if result.code=="NO_WORK":
            return
        op=self.client.operation(result,self.grant.generation)
        if result.code=="RECONCILE":
            if not op.capture_retired or op.state!=wire.UNCERTAIN:
                raise ProtocolError("INVALID_CAPTURE_RECONCILIATION")
            if self.reconciliation_seen!=op.request_id:
                self.reconciliation_seen=op.request_id
                if op.HasField("configuration"):
                    if self._configuration(worker,op,reconcile=True):
                        self.reconciliation_seen=None
                else:
                    observed=self._lookup_storage(worker,op)
                    if observed is not None and self._report(op,observed,reconcile=True):
                        self.reconciliation_seen=None
            return
        if result.code!="OK" or op.state!=wire.DISPATCHED or op.capture_retired:
            raise ProtocolError("INVALID_CAPTURE_CLAIM")
        if op.HasField("configuration"):
            self._configuration(worker,op)
            return
        self.current=op
        identity=CaptureIdentity(op.request_id,capture_scope(op.request_id),
            self.grant.generation,worker.generation,namespace="LIVE")
        observation=slot.start(Intent(identity,op.capture.camera_id,op.capture.preset_id,op.capture.preset_revision))
        if observation.state!="ACCEPTED":
            self._report(op,observation,confirmed_no_admit=True)
            self.current=None
