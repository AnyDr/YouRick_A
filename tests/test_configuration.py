"""Private temporary directory, real filesystem, no SCH or hardware authority."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from libraries.configuration import ConfigurationError, RevisionConflict
from vision.configuration import CAPTURE_PRESET, capture_selection
from vision.capture_profiles import DEFAULT_OPERATIONAL_PRESET


class ConfigurationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.store = capture_selection(self.directory)
        self.path = self.directory / (CAPTURE_PRESET.config_id + ".json")

    def initialize(self):
        return self.store.provision(lambda value: value == DEFAULT_OPERATIONAL_PRESET)

    def commit(self, value="L05_AUTO@1", expected=1, request="request-1", role="INSPECTOR",
               confirm=lambda _: True):
        return self.store.commit(expected_revision=expected, value=value,
                                 request_id=request, source="operator-session", role=role,
                                 confirm=confirm)

    def test_explicit_provision_and_reopen_no_implicit_default(self):
        with self.assertRaises(FileNotFoundError):
            self.store.read()
        with self.assertRaises(ConfigurationError):
            self.store.provision(lambda _: False)
        self.assertFalse(self.path.exists())
        initial = self.initialize()
        self.assertEqual(initial.active.value, "L09_FAST@1")
        self.assertEqual(initial.active.revision, 1)
        self.assertIsNone(initial.previous)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(capture_selection(self.directory).read(), initial)
        self.assertEqual(capture_selection(self.directory).restore(lambda _: True), initial)
        with self.assertRaises(ConfigurationError):
            capture_selection(self.directory).restore(lambda _: False)

    def test_persistent_changes_and_prior_revision(self):
        initial = self.initialize()
        second = self.commit()
        self.assertEqual(second.active.value, "L05_AUTO@1")
        self.assertEqual(second.previous, initial.active)
        self.assertEqual(second.active.role, "INSPECTOR")
        self.assertEqual(capture_selection(self.directory).read(), second)
        self.assertEqual(self.initialize(), second)  # provisioning never resets a saved choice
        third = self.commit("L09B_QUALITY@1", expected=2, request="request-2", role="DEVELOPER")
        self.assertEqual(third.active.revision, 3)
        self.assertEqual(third.previous, second.active)
        self.assertEqual(capture_selection(self.directory).read(), third)
        self.assertEqual(list(self.directory.iterdir()), [self.path])

    def test_owner_slot_commits_recipe_without_capture_and_restores(self):
        from threading import Event
        import time
        from vision.capture_execution import CaptureExecution
        from vision.provider import CameraBinding
        initial=self.initialize()
        binding=CameraBinding("CAM01","picamera2","/base/fixture")
        slot=CaptureExecution(binding,None,Event(),selection_store=self.store,selection=initial)
        # Controlled owner-state fixture, no camera or exposure invoked.
        slot._ready=True
        def apply(value, revision, request, permit=None, applicable=lambda _: True):
            return slot.apply_configuration(expected_revision=revision,value=value,
                request_id=request,source="operator",role="INSPECTOR",
                permit_deadline_ns=permit if permit is not None else time.monotonic_ns()+1_000_000_000,
                applicable=applicable)
        self.assertEqual(apply("L05_AUTO@1",1,"expired",permit=1)[0],"REJECTED")
        self.assertEqual(apply("L05_AUTO@1",1,"unsupported",applicable=lambda _: False)[0],"REJECTED")
        self.assertEqual(slot.configuration_readback(),initial)
        result=apply("L05_AUTO@1",1,"auto")
        self.assertEqual(result[0],"APPLIED")
        self.assertEqual(slot.profile.preset_id,"L05_AUTO")
        self.assertIsNone(slot.profile.colour_gains)
        self.assertEqual(apply("L09B_QUALITY@1",1,"stale")[0],"REJECTED")
        self.assertEqual(apply("L09B_QUALITY@1",2,"quality")[0],"APPLIED")
        restored=capture_selection(self.directory).restore(lambda _: True)
        reopened=CaptureExecution(binding,None,Event(),selection_store=self.store,selection=restored)
        self.assertEqual(reopened.profile.preset_id,"L09B_QUALITY")
        self.assertEqual(reopened.configuration_readback().active.revision,3)
        self.assertEqual(restored.previous.value,"L05_AUTO@1")

    def test_exact_replay_and_noop(self):
        first = self.initialize()
        identical = self.commit("L09_FAST@1")
        self.assertEqual(first, identical)
        second = self.commit(request="another")
        self.assertEqual(self.commit(request="another", confirm=lambda _: self.fail("reapplication")), second)
        with self.assertRaises(RevisionConflict):
            self.commit("L09B_QUALITY@1", request="another")
        with self.assertRaises(RevisionConflict):
            self.commit("L05_AUTO@1", request="stale")
        self.assertEqual(self.store.read(), second)

    def test_two_requests_same_revision(self):
        self.initialize()
        def attempt(value, request):
            try:
                return self.commit(value, request=request)
            except RevisionConflict:
                return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            both = [pool.submit(attempt, value, request) for value, request in
                    (("L05_AUTO@1", "one"), ("L09B_QUALITY@1", "two"))]
            results = [f.result() for f in both]
        self.assertEqual(sum(r is not None for r in results), 1)
        self.assertEqual(self.store.read().active.revision, 2)

    def test_invalid_selection_role_or_applicability(self):
        initial = self.initialize()
        for value in ("L09_BENCH@1", "L09_DIAGNOSTIC@1", "L05_AUTO@2", None):
            with self.assertRaises(ValueError):
                self.commit(value)
        with self.assertRaises(ConfigurationError):
            self.commit(role="OBSERVER")
        with self.assertRaises(ConfigurationError):
            self.commit(confirm=lambda _: False)
        with self.assertRaises(ConfigurationError):
            self.commit(expected=True)
        self.assertEqual(self.store.read(), initial)

    def test_corrupt_state_never_reset(self):
        self.initialize()
        body = json.loads(self.path.read_text())
        for data in ('{"schema":1,"schema":1}', "not JSON",
                     json.dumps({**body, "schema": 2}),
                     json.dumps({**body, "active": {**body["active"], "value": "UNKNOWN"}})):
            self.path.write_text(data)
            with self.assertRaises(ConfigurationError):
                self.store.read()
            with self.assertRaises(ConfigurationError):
                self.initialize()
            self.assertEqual(self.path.read_text(), data)

    def test_unsafe_permissions_symlink_and_missing(self):
        self.initialize()
        self.path.chmod(0o644)
        with self.assertRaises(ConfigurationError):
            self.store.read()
        self.path.unlink()
        self.path.symlink_to("/dev/null")
        with self.assertRaises(OSError):
            self.store.read()
        self.path.unlink()
        self.directory.chmod(0o755)
        with self.assertRaises(ConfigurationError):
            self.store.read()

    def test_failed_replace_preserves_active(self):
        initial = self.initialize()
        with patch("libraries.configuration.os.replace", side_effect=OSError("disk")):
            with self.assertRaises(ConfigurationError):
                self.commit()
        self.assertEqual(self.store.read(), initial)
        self.assertEqual(list(self.directory.iterdir()), [self.path])

    def test_uncertain_directory_sync_blocks_owner(self):
        self.initialize()
        fsync = os.fsync
        def fail_directory(fd):
            if os.path.isdir(f"/proc/self/fd/{fd}"):
                raise OSError("directory sync failed")
            fsync(fd)
        with patch("libraries.configuration.os.fsync", side_effect=fail_directory):
            with self.assertRaises(ConfigurationError):
                self.commit()
        with self.assertRaises(ConfigurationError):
            self.store.read()
        with self.assertRaises(ConfigurationError):
            self.commit()
        # A new owner reads the actual persisted revision, without replay.
        recovered = capture_selection(self.directory).restore(lambda _: True)
        self.assertEqual(recovered.active.value, "L05_AUTO@1")
        self.assertEqual(recovered.active.revision, 2)


if __name__ == "__main__":
    unittest.main()
