"""Camera Manager against actual isolated Storage files/catalogue.
Native camera and IPC transport are fixtures; actual YCL separately on Pi.
"""
import json
from pathlib import Path
import tempfile
from threading import Event, Thread
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from test_camera_preview import Backend
from storage.service import StorageOwner, FRAME_BYTES
from vision.capture_execution import CaptureExecution, Intent, storage_observation
from vision.capture_authority import CaptureIdentity, Checkpoint, sch_request_id, capture_scope
from vision.capture_profiles import L09, L09_FAST, L09_DIAGNOSTIC
from vision.manager import CameraManager
from vision.provider import CameraBinding, ProviderState, PreviewState, ProviderError
from vision.providers.picamera2 import Picamera2Provider
from vision.storage_capture import CaptureStorage
from storage.reader import MediaReader
from test_vision_capture_execution import FakeProvider, wait_until


class FixtureClient:
    """Direct stand-in for the typed client, without a second writer."""
    def __init__(self, owner):
        self.owner = owner
        self.generation = str(uuid4())
        self.online = True
        self.admissions = 0

    def status(self):
        if not self.online:
            raise OSError("Storage offline")
        return {"generation": self.generation, "writer_ready": True}

    def admit(self, *args, generation):
        self.admissions += 1
        assert generation == self.generation
        return self.owner.admit(*args)

    def commit(self, *args, generation):
        assert generation == self.generation
        return self.owner.commit(*args)

    def cancel_unused(self, *args, generation):
        assert generation == self.generation
        return self.owner.cancel_unused(*args)

    def lookup(self, request_id, scope, *, generation):
        assert generation == self.generation
        return self.owner.reader.lookup_operation(request_id, scope)


class Integration(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="yorik-storage-")
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.data, self.spool = root / "data", root / "spool"
        self.data.mkdir(mode=0o700)
        self.spool.mkdir(mode=0o700)
        self.owner = StorageOwner(self.data, self.spool, reserve_bytes=0, max_unsettled=2,
                                  spool_budget_bytes=2 * FRAME_BYTES)
        self.addCleanup(self.owner.close)
        self.assertTrue(self.owner.recover())
        self.client = FixtureClient(self.owner)
        self.backend = Backend()
        self.binding = CameraBinding("CAM01", "picamera2", self.backend.id)
        self.provider = Picamera2Provider(self.binding, backend_loader=lambda: self.backend)
        self.addCleanup(self.provider.release)
        self.provider.initialize()
        self.provider.start_preview()
        self.first = self.provider.poll_preview()
        self.storage = CaptureStorage(self.client, self.spool, str(uuid4()))
        self.manager = CameraManager(self.provider, storage=self.storage,
                                     authority_check=lambda _: True, preview_priority=True)
        self.rid = str(uuid4())

    def capture(self):
        return self.manager.capture(self.rid, "scope", L09)

    def test_receipt_without_catalogue_in_manager(self):
        self.assertIsNone(self.manager.catalogue)
        self.assertIsNone(self.manager.publication)
        result = self.capture()
        receipt = result["receipt"]
        history = self.owner.reader.lookup_operation(self.rid, "scope")
        self.assertEqual(receipt, history["receipt"])
        observed = storage_observation(history)
        self.assertEqual(observed.receipt.frame_id, receipt["frame_id"])
        self.assertEqual(observed.receipt.original_media_id, receipt["original_media_id"])
        self.assertEqual(observed.receipt.metadata_media_id, receipt["metadata_media_id"])
        self.assertEqual(self.provider.preview_snapshot().state, PreviewState.STREAMING)
        self.assertEqual(list(self.spool.iterdir()), [])
        paths = list((self.data / "TEST").glob("*/CAM01/*"))
        self.assertEqual(len(paths), 2)
        context = json.loads(next(p for p in paths if p.suffix == ".json").read_bytes())
        self.assertEqual(context["material_purpose"], "TEST")
        self.assertIsNone(context["mission_id"])
        self.assertEqual(context["request_id"], self.rid)
        self.assertEqual(receipt, self.capture()["receipt"])
        self.assertEqual(self.backend.events.count("capture"), 1)

    def test_live_diagnostic_exact_identity_two_checkpoints_and_durable_pair(self):
        # Actual isolated catalogue and file commits; native camera fixture.
        self.owner.operational=True
        generation=str(uuid4())
        request=f"{generation}:{time.monotonic_ns()+4_000_000_000}:{uuid4()}"
        scope=capture_scope(request)
        self.assertTrue(sch_request_id(request))
        identity=CaptureIdentity(request,scope,generation,str(uuid4()),namespace="LIVE")
        self.assertEqual(identity.request_id,request)
        for candidate in (self.rid,request.replace(generation,str(uuid4()),1)):
            with self.assertRaises(ValueError):
                CaptureIdentity(candidate,scope,generation,str(uuid4()),namespace="LIVE")
        with self.assertRaises(ValueError):
            self.owner.admit(self.rid,"scope","CAM01","L09_DIAGNOSTIC",1)
        with self.assertRaises(ValueError):
            self.owner.admit(request,scope,"CAM01","L09_BENCH",1)
        with self.assertRaises(ValueError):
            self.owner.admit(request,scope,"CAM01","L09_DIAGNOSTIC",1)
        checkpoints=[]
        manager=CameraManager(self.provider,storage=self.storage,namespace="LIVE",
            checkpoint_check=lambda s,p,o: checkpoints.append((s,p,o)) or True,
            preview_priority=True)
        result=manager.capture(request,scope,L09_FAST)
        receipt=result["receipt"]
        self.assertEqual(checkpoints,[(scope,Checkpoint.ADMISSION,None),
                                       (scope,Checkpoint.BEFORE_EXPOSURE,receipt["operation_id"])])
        self.assertEqual(self.owner.reader.lookup_operation(request,scope)["receipt"],receipt)
        paths=list((self.data/"TEST").glob("*/CAM01/*"))
        self.assertEqual(len(paths),2)
        md=json.loads(next(p for p in paths if p.suffix==".json").read_bytes())
        self.assertEqual((md["namespace"],md["material_purpose"],md["request_id"]),("LIVE","TEST",request))
        self.assertEqual(md["requested_profile"]["preset_id"],"L09_FAST")
        self.assertEqual(manager.capture(request,scope,L09_FAST)["receipt"],receipt)
        self.assertEqual(self.backend.events.count("capture"),1)
        self.assertEqual(list(self.spool.iterdir()),[])

    def test_storage_offline_never_pauses_or_exposes(self):
        self.client.online = False
        with self.assertRaises(OSError):
            self.capture()
        self.assertIs(self.provider.preview_snapshot().frame, self.first)
        self.assertNotIn("capture", self.backend.events)

    def test_lost_admission_reply_never_exposes_same_id(self):
        admit = self.client.admit
        def lose(*args, **kwargs):
            admit(*args, **kwargs)
            raise TimeoutError("lost reply")
        with patch.object(self.client, "admit", side_effect=lose):
            with self.assertRaises(TimeoutError):
                self.capture()
        self.assertEqual(self.capture()["state"], "UNCERTAIN")
        self.assertNotIn("capture", self.backend.events)
        self.assertEqual(self.owner.reader.lookup_operation(self.rid, "scope")["state"], "RESERVED")

    def test_lost_commit_reconciles_only_retained_original(self):
        commit = self.client.commit
        def lose(*args, **kwargs):
            commit(*args, **kwargs)
            raise TimeoutError("lost ACK")
        with patch.object(self.client, "commit", side_effect=lose):
            with self.assertRaises(TimeoutError):
                self.capture()
        self.assertEqual(self.manager.state, "PENDING_STORAGE")
        self.assertEqual(self.provider.preview_snapshot().state, PreviewState.STREAMING)
        self.assertEqual(len(list(self.spool.glob("*.ready"))), 2)
        expected = self.owner.reader.lookup_operation(self.rid, "scope")["receipt"]
        self.client.generation = str(uuid4())
        self.assertEqual(self.capture()["receipt"], expected)
        self.assertEqual(self.client.admissions, 1)
        self.assertEqual(self.backend.events.count("capture"), 1)
        self.assertEqual(list(self.spool.iterdir()), [])

    def test_restart_explicit_duplicate_reconciles_complete_spool(self):
        with patch.object(self.client, "commit", side_effect=OSError("interrupted before Storage commit")):
            with self.assertRaises(OSError):
                self.capture()
        self.assertEqual(len(list(self.spool.glob("*.ready"))), 2)
        # Discard the old manager (lost RAM), retaining durable spool only.
        new_manager = CameraManager(self.provider, storage=CaptureStorage(self.client, self.spool, str(uuid4())),
                                    authority_check=lambda _: True, preview_priority=True)
        result = new_manager.capture(self.rid, "scope", L09)
        self.assertEqual(result["state"], "COMPLETED")
        self.assertEqual(self.backend.events.count("capture"), 1)
        self.assertEqual(list(self.spool.iterdir()), [])

    def test_partial_spool_preserves_mapping_and_never_reexposes(self):
        stage = self.storage._stage
        def fail_original(directory, ref, content):
            if ref.extension == "dng":
                raise OSError("interrupted original write")
            return stage(directory, ref, content)
        with patch.object(self.storage, "_stage", side_effect=fail_original):
            with self.assertRaises(OSError):
                self.capture()
        files = list(self.spool.glob("*.ready"))
        self.assertEqual(len(files), 1)
        self.assertEqual(json.loads(files[0].read_bytes())["request_id"], self.rid)
        new_manager = CameraManager(self.provider, storage=CaptureStorage(self.client, self.spool, str(uuid4())),
                                    authority_check=lambda _: True, preview_priority=True)
        self.assertEqual(new_manager.capture(self.rid, "scope", L09)["state"], "UNCERTAIN")
        self.assertEqual(self.backend.events.count("capture"), 1)
        self.assertEqual(list(self.spool.glob("*.ready")), files)

    def test_missing_history_never_readmits_pending_capture(self):
        with patch.object(self.client, "commit", side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                self.capture()
        with patch.object(self.client, "lookup", return_value={"request_id": self.rid, "state": "NOT_FOUND"}):
            with self.assertRaisesRegex(ProviderError, "STORAGE_RECONCILIATION_REQUIRED"):
                self.capture()
        self.assertEqual(self.client.admissions, 1)
        self.assertEqual(self.backend.events.count("capture"), 1)
        self.assertEqual(len(list(self.spool.glob("*.ready"))), 2)

    def test_cancel_settled_af_negative_restores_preview(self):
        self.backend.fail = "af_false"
        with self.assertRaisesRegex(ProviderError, "AF_NOT_CONFIRMED"):
            self.capture()
        self.assertEqual(self.owner.reader.lookup_operation(self.rid, "scope")["state"], "CANCELLED")
        self.assertEqual(self.provider.preview_snapshot().state, PreviewState.STREAMING)
        self.assertEqual(self.provider.status().state, ProviderState.READY)
        self.assertNotIn("capture", self.backend.events)

    def test_af_timeout_stays_error_no_exposure(self):
        self.backend.fail = "af_timeout"
        with self.assertRaisesRegex(ProviderError, "AF_FAILED"):
            self.capture()
        self.assertEqual(self.provider.status().state, ProviderState.ERROR)
        self.assertNotEqual(self.provider.preview_snapshot().state, PreviewState.STREAMING)
        self.assertNotIn("capture", self.backend.events)

    def test_independent_historical_read_scope_and_busy_failure(self):
        self.capture()
        execution = CaptureExecution(self.binding, L09, Event(), storage_lookup=self.owner.reader.lookup_operation)
        self.assertEqual(execution.status(self.rid).state, "REJECTED")
        self.assertEqual(execution.status(self.rid, "scope").state, "COMPLETED")
        self.assertEqual(execution.status(self.rid, "other").state, "BUSY")
        self.assertEqual(execution.status(str(uuid4()), "scope").state, "NOT_FOUND")
        self.assertFalse(execution._blocked)


class ExecutorStorageIntegration(unittest.TestCase):
    def test_explicit_pending_reconciliation_and_independent_history(self):
        with tempfile.TemporaryDirectory(prefix="yorik-storage-") as directory:
            data, spool = (Path(directory) / x for x in ("data", "spool"))
            for path in (data, spool):
                path.mkdir(mode=0o700)
            binding = CameraBinding("CAM01", "fake", "isolated")
            reader = MediaReader(data)
            stop = Event()
            executor = CaptureExecution(binding, L09, stop, storage_lookup=reader.lookup_operation)
            rid, source, generation = (str(uuid4()) for _ in range(3))
            intent = Intent(CaptureIdentity(rid, "scope", source, generation), binding.camera_id,
                            L09.preset_id, L09.revision)
            shared, errors = {}, []
            def run():
                try:
                    owner = StorageOwner(data, spool, reserve_bytes=0, max_unsettled=2,
                                         spool_budget_bytes=2 * FRAME_BYTES)
                    try:
                        assert owner.recover()
                        client = FixtureClient(owner)
                        provider = FakeProvider(binding)
                        provider.gate = "autofocus"
                        shared["provider"] = provider
                        commit = client.commit
                        def lost_once(*args, **kwargs):
                            result = commit(*args, **kwargs)
                            client.commit = commit
                            raise TimeoutError("lost reply after commit")
                        client.commit = lost_once
                        manager = CameraManager(provider, storage=CaptureStorage(client, spool, generation),
                                                checkpoint_check=executor.checkpoint, progress=executor.progress)
                        executor.run(manager, lambda _: None)
                        provider.release()
                    finally:
                        owner.close(clean=True)
                except BaseException as exc:
                    errors.append(exc)
            thread = Thread(target=run)
            thread.start()
            try:
                wait_until(executor.activity, lambda state: state == ("IDLE", None))
                self.assertEqual(executor.start(intent).state, "ACCEPTED")
                def permit(point):
                    obs = wait_until(lambda: executor.status(rid, "scope"),
                                     lambda o: o.state == "WAITING_AUTHORITY" and o.challenge.checkpoint == point)
                    c = obs.challenge
                    now = time.monotonic_ns()
                    self.assertIsNotNone(executor.decide(lambda fence: fence.decide(
                        c.identity, c.challenge_id, c.checkpoint, allow=True,
                        permit_deadline_ns=min(now + 200_000_000, c.deadline_ns),
                        request_deadline_ns=now + 1_000_000_000)))
                permit(Checkpoint.ADMISSION)
                provider = shared["provider"]
                self.assertTrue(provider.entered.wait(2))
                # Historical query does not queue behind a blocked native owner.
                self.assertEqual(executor.status(str(uuid4()), "scope").state, "NOT_FOUND")
                provider.unblock.set()
                permit(Checkpoint.BEFORE_EXPOSURE)
                wait_until(lambda: executor.status(rid, "scope"), lambda x: x.state == "PENDING_STORAGE")
                other = Intent(CaptureIdentity(str(uuid4()), "scope", source, generation), binding.camera_id,
                               L09.preset_id, L09.revision)
                self.assertEqual(executor.start(other).state, "REJECTED")
                executor.start(intent)  # explicit same-ID storage-only reconciliation
                result = wait_until(lambda: executor.status(rid, "scope"), lambda x: x.state == "COMPLETED")
                self.assertEqual(result.receipt.frame_id, reader.lookup_operation(rid, "scope")["receipt"]["frame_id"])
                self.assertEqual(provider.events.count("capture"), 1)
                self.assertEqual(list(spool.iterdir()), [])
            finally:
                stop.set()
                if "provider" in shared:
                    shared["provider"].unblock.set()
                thread.join(5)
                self.assertFalse(thread.is_alive())
            self.assertFalse(errors)


if __name__ == "__main__":
    unittest.main()
