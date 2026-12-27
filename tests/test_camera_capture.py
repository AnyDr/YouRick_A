"""C.2 tests: fake camera, actual SQLite and filesystem, no hardware access."""

from dataclasses import replace
import hashlib
import json
from pathlib import Path
import tempfile
from threading import Thread
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

from storage.catalogue import Catalogue, Conflict, InsufficientSpace
from storage.recovery import Recovery
from vision.bench_capture import L09
from vision.capture_profiles import (L09B, L05_AUTO, L09_FAST, L09B_QUALITY,
                                     DEFAULT_OPERATIONAL_PRESET, OPERATIONAL_PRESETS,
                                     operational_preset, select_bench_profile)
from vision.manager import CameraManager
from vision.provider import (CameraBinding, CameraStatus, CapturedFrame, ProviderError,
                             ProviderState)
from vision.providers.picamera2 import Picamera2Provider


class FakeRequest:
    def __init__(self, backend):
        self.backend = backend

    def get_metadata(self):
        return {"SensorTimestamp": 123, "ExposureTime": 49977, "AnalogueGain": 1.122807,
                "DigitalGain": 1.0, "ColourGains": (2.3, 1.35), "AfState": 2}

    def save_dng(self, output):
        if self.backend.fail == "encode":
            raise OSError("codec error")
        output.write(b"II*\x00" + b"fake raw" * 100)

    def release(self):
        self.backend.events.append("request_release")
        if self.backend.fail == "request_release":
            raise OSError("release error")


class Native:
    def __init__(self, backend):
        self.backend = backend
        self.camera = SimpleNamespace(id=backend.id)
        self.sensor_resolution = (4608, 2592)
        self.sensor_modes = [{"format": "SRGGB10_CSI2P", "size": self.sensor_resolution,
                              "bit_depth": 10, "fps": 14.35}]
        self.camera_controls = {
            "AfMode": (0, 2, 0), "AfTrigger": (0, 1, 0),
            "AeEnable": (False, True, True), "AwbEnable": (False, True, None),
            "ExposureTime": (26, 220416802, 20000),
            "AnalogueGain": (1.1228070259094238, 16., 1.),
            "ColourGains": (0., 32., None), "FrameDurationLimits": (69669, 220535845, (33333, 33333)),
        }

    def create_still_configuration(self, **kwargs):
        self.backend.config = kwargs
        return kwargs

    def configure(self, config):
        self.backend.events.append("configure")
        if self.backend.fail == "config":
            raise OSError("config error")

    def camera_configuration(self):
        return {"raw": {"size": (1, 1) if self.backend.fail == "geometry" else self.sensor_resolution,
                        "format": "BGGR_PISP_COMP1"}, "sensor": self.backend.config["sensor"]}

    def set_controls(self, controls):
        self.backend.sent = controls

    def start(self):
        self.backend.events.append("start")

    def stop(self):
        self.backend.events.append("stop")

    def autofocus_cycle(self, *, wait):
        assert wait is False
        self.backend.events.append("af")
        return "af"

    def capture_request(self, *, wait, flush):
        assert wait is False and flush is True
        self.backend.events.append("capture")
        return "capture"

    def wait(self, job, *, timeout):
        self.backend.timeouts.append((job, timeout))
        if self.backend.fail == job + "_timeout":
            raise TimeoutError(job)
        if job == "af":
            return self.backend.fail != "af_false"
        return FakeRequest(self.backend)

    def close(self):
        self.backend.events.append("close")


class Backend:
    def __init__(self):
        self.id = "/test/" + str(uuid4())
        self.events = []
        self.timeouts = []
        self.fail = None

    def global_camera_info(self):
        return [{"Id": self.id, "Model": "fake"}]

    def __call__(self, position):
        assert position == 0
        self.events.append("open")
        return Native(self)


class ProfileTests(unittest.TestCase):
    def test_legacy_defaults_and_exact_selection(self):
        self.assertIsNone(select_bench_profile(False))
        self.assertIs(select_bench_profile(True), L09)
        self.assertIs(select_bench_profile(True, "L09_BENCH@1"), L09)
        self.assertEqual((L09.preset_id, L09.revision, L09.resolution, L09.exposure_us,
                          L09.analogue_gain, L09.colour_gains, L09.autofocus_timeout_s,
                          L09.capture_timeout_s),
                         ("L09_BENCH", 1, (4608, 2592), 50000, 1.1228070259094238,
                          (2.30, 1.35), 10.0, 5.0))
        self.assertIs(select_bench_profile(True, "L09B_BENCH@1"), L09B)
        self.assertEqual(L09B, replace(L09, preset_id="L09B_BENCH", colour_gains=(2.72, 1.10)))

    def test_permanent_catalogue_names_and_immutable_parameters(self):
        self.assertEqual([entry.key for entry in OPERATIONAL_PRESETS],
                         ["L05_AUTO@1", "L09_FAST@1", "L09B_QUALITY@1"])
        self.assertEqual(DEFAULT_OPERATIONAL_PRESET, "L09_FAST@1")
        self.assertEqual([entry.label.split(" · ")[0] for entry in OPERATIONAL_PRESETS],
                         ["Auto", "Fast", "Quality"])
        self.assertEqual(L05_AUTO, replace(L09, preset_id="L05_AUTO", colour_gains=None))
        self.assertEqual(L09_FAST, replace(L09, preset_id="L09_FAST"))
        self.assertEqual(L09B_QUALITY, replace(L09B, preset_id="L09B_QUALITY"))
        for entry in OPERATIONAL_PRESETS:
            self.assertIs(operational_preset(entry.key), entry)
        for invalid in ("L09_BENCH@1", "L09_DIAGNOSTIC@1", "L05_AUTO@2", "L09_FAST"):
            with self.assertRaises(ValueError):
                operational_preset(invalid)

    def test_no_implicit_capture_or_profile_fallback(self):
        with self.assertRaises(ValueError):
            select_bench_profile(False, "L09B_BENCH@1")
        for invalid in ("", "L09B_BENCH", "L09B_BENCH@2", "L09_BENCH@01", "UNKNOWN@1"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                select_bench_profile(True, invalid)


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.backend = Backend()
        self.provider = self.make_provider()
        self.addCleanup(self.provider.release)
        self.cat = Catalogue(self.root, reserve_bytes=0)
        self.addCleanup(self.cat.close)
        self.recover()
        self.manager = CameraManager(self.provider, self.cat, authority_check=lambda _: True)

    def make_provider(self):
        return Picamera2Provider(CameraBinding("CAM01", "picamera2", self.backend.id),
                                 backend_loader=lambda: self.backend)

    def recover(self):
        with Recovery(self.cat) as recovery:
            while not recovery.done:
                recovery.step()
            self.assertTrue(recovery.complete)

    def capture(self, request="request", profile=L09):
        return self.manager.capture(request, "scope", profile)

    def test_manual_auto_manual_uses_native_awb_not_fake_gains(self):
        for profile in (L09_FAST, L05_AUTO, L09B_QUALITY):
            result = self.capture(request=profile.preset_id, profile=profile)
            self.assertEqual(result["state"], "COMPLETED")
            self.assertFalse(self.backend.sent["AeEnable"])
            self.assertEqual(self.backend.sent["ExposureTime"], 50000)
            self.assertEqual(self.backend.sent["AwbEnable"], profile.colour_gains is None)
            if profile.colour_gains is None:
                self.assertNotIn("ColourGains", self.backend.sent)
            else:
                self.assertEqual(self.backend.sent["ColourGains"], profile.colour_gains)
        self.assertEqual(self.backend.events.count("capture"), 3)
        self.assertEqual(self.backend.events.count("af"), 3)

    def test_full_capture_ack_and_same_request(self):
        result = self.capture()
        self.assertEqual(result["state"], "COMPLETED")
        self.assertFalse(result["replay"])
        files = result["files"]
        self.assertEqual(len(files), 2)
        self.assertEqual(len({f["frame_id"] for f in files}), 1)
        for f in files:
            payload = (self.root / f["relative_path"]).read_bytes()
            self.assertEqual(len(payload), f["expected_bytes"])
            self.assertEqual(hashlib.sha256(payload).hexdigest(), f["sha256"])
        data = json.loads(next(self.root.glob("working/*.json")).read_text())
        self.assertEqual(data["actual"]["exposure_us"], 49977)
        self.assertEqual(data["requested_profile"]["exposure_us"], 50000)
        self.assertTrue(data["actual"]["af_focused"])
        self.assertIsNone(data["telemetry"]["lighting"])
        self.assertEqual(data["original"]["sha256"], next(f["sha256"] for f in files if f["relative_path"].endswith(".dng")))
        self.assertEqual(self.backend.events, ["open", "configure", "start", "af", "capture", "request_release"])
        self.assertEqual(self.backend.config["buffer_count"], 3)
        self.assertFalse(self.backend.config["queue"])
        self.assertEqual(self.backend.sent["FrameDurationLimits"], (69669, 69669))
        self.assertEqual(self.backend.timeouts, [("af", 10.), ("capture", 5.)])
        self.assertEqual(self.cat.capacity()["reserved_bytes"], 0)
        replay = self.capture()
        self.assertTrue(replay["replay"])
        self.assertEqual(replay["receipt"], result["receipt"])
        self.assertEqual(self.backend.events.count("capture"), 1)

    def test_second_new_request_one_more_capture(self):
        self.capture()
        self.capture("new")
        self.assertEqual(self.backend.events.count("open"), 1)
        self.assertEqual(self.backend.events.count("af"), 2)
        self.assertEqual(self.backend.events.count("capture"), 2)
        self.assertIn("stop", self.backend.events)

    def test_l09b_configured_and_durably_recorded(self):
        result = self.capture(profile=select_bench_profile(True, "L09B_BENCH@1"))
        self.assertEqual(result["state"], "COMPLETED")
        self.assertEqual(self.backend.sent["ColourGains"], L09B.colour_gains)
        self.assertEqual(self.backend.events.count("capture"), 1)
        self.assertEqual(self.backend.events.count("af"), 1)
        data = json.loads(next(self.root.glob("working/*.json")).read_text())
        self.assertEqual(data["requested_profile"]["preset_id"], "L09B_BENCH")
        self.assertEqual(data["requested_profile"]["revision"], 1)
        self.assertEqual(data["requested_profile"]["colour_gains"], [2.72, 1.10])
        self.assertEqual(data["configuration"]["controls_sent"]["ColourGains"], [2.72, 1.10])
        # Fake native metadata deliberately remains independent of the requested gains.
        self.assertEqual(data["actual"]["colour_gains"], [2.30, 1.35])
        self.assertEqual(self.capture(profile=L09B)["receipt"], result["receipt"])
        self.assertEqual(self.backend.events.count("capture"), 1)

    def test_duplicate_after_restart_without_camera(self):
        first = self.capture()
        self.provider.release()
        self.assertTrue(self.cat.clean_shutdown())
        self.cat = Catalogue(self.root, reserve_bytes=0)
        self.addCleanup(self.cat.close)
        self.recover()
        provider = self.make_provider()
        self.addCleanup(provider.release)
        manager = CameraManager(provider, self.cat, authority_check=lambda _: True)
        replay = manager.capture("request", "scope", L09)
        self.assertEqual(first["receipt"], replay["receipt"])
        self.assertEqual(provider.status().state, ProviderState.UNAVAILABLE)
        self.assertEqual(self.backend.events.count("capture"), 1)

    def test_conflicting_parameters_never_expose(self):
        self.capture()
        with self.assertRaises(Conflict):
            self.capture(profile=replace(L09, exposure_us=40000))
        self.assertEqual(self.backend.events.count("capture"), 1)

    def test_denial_before_admission(self):
        self.manager.authority_check = lambda _: False
        with self.assertRaises(ProviderError):
            self.capture()
        self.assertEqual(self.backend.events, [])
        self.assertEqual(self.cat.capacity()["reserved_bytes"], 0)

    def test_authority_lost_after_af(self):
        replies = iter([True, False])
        self.manager.authority_check = lambda _: next(replies)
        with self.assertRaises(ProviderError):
            self.capture()
        self.assertNotIn("capture", self.backend.events)
        self.assertEqual(self.cat.capacity()["reserved_bytes"], 0)
        self.manager.authority_check = lambda _: True
        self.assertEqual(self.capture()["state"], "CANCELLED")

    def test_reservation_denied_before_open(self):
        self.cat.reserve_bytes = self.cat.capacity()["free_bytes"]
        with self.assertRaises(InsufficientSpace):
            self.capture()
        self.assertFalse(self.backend.events)

    def test_config_error(self):
        self.backend.fail = "config"
        with self.assertRaises(ProviderError):
            self.capture()
        self.assertNotIn("af", self.backend.events)
        self.assertEqual(self.cat.capacity()["reserved_bytes"], 0)

    def test_negotiated_geometry_mismatch(self):
        self.backend.fail = "geometry"
        with self.assertRaises(ProviderError):
            self.capture()
        self.assertNotIn("start", self.backend.events)

    def test_configured_range_rejected(self):
        with self.assertRaises(ProviderError):
            self.capture(profile=replace(L09, analogue_gain=1.0))
        self.assertNotIn("start", self.backend.events)

    def test_af_failure(self):
        self.backend.fail = "af_false"
        with self.assertRaises(ProviderError):
            self.capture()
        self.assertNotIn("capture", self.backend.events)
        self.assertEqual(self.cat.capacity()["reserved_bytes"], 0)

    def test_af_timeout(self):
        self.backend.fail = "af_timeout"
        with self.assertRaises(ProviderError):
            self.capture()
        self.assertNotIn("capture", self.backend.events)
        self.assertEqual(self.provider.status().state, ProviderState.ERROR)

    def test_capture_timeout_uncertain_no_replay(self):
        self.backend.fail = "capture_timeout"
        with self.assertRaises(ProviderError):
            self.capture()
        self.assertEqual(self.capture()["state"], "UNCERTAIN")
        self.assertEqual(self.backend.events.count("capture"), 1)
        self.assertGreater(self.cat.capacity()["reserved_bytes"], 0)

    def test_codec_error_releases_request_no_replay(self):
        self.backend.fail = "encode"
        with self.assertRaises(ProviderError):
            self.capture()
        self.assertIn("request_release", self.backend.events)
        self.assertEqual(self.capture()["state"], "UNCERTAIN")

    def test_request_release_error_keeps_encoded_original(self):
        self.backend.fail = "request_release"
        self.assertEqual(self.capture()["state"], "COMPLETED")
        self.assertEqual(self.provider.status().state, ProviderState.ERROR)

    def test_storage_error_keeps_same_frame_and_blocks_other_request(self):
        publish = self.manager.publication.publish
        with patch.object(self.manager.publication, "publish", side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                self.capture()
            self.assertEqual(self.manager.state, "PENDING_STORAGE")
            with self.assertRaises(ProviderError):
                self.capture("other")
            with self.assertRaises(Conflict):
                self.capture(profile=replace(L09, exposure_us=40000))
        with patch.object(self.manager.publication, "publish", wraps=publish):
            result = self.capture()
        self.assertTrue(result["replay"])
        self.assertEqual(result["state"], "COMPLETED")
        self.assertEqual(self.backend.events.count("capture"), 1)

    def test_partial_registration_retry_same_ids(self):
        register = self.cat.register_media
        def fail_json(*args, **kwargs):
            if kwargs["extension"] == "json":
                raise OSError("registration")
            return register(*args, **kwargs)
        with patch.object(self.cat, "register_media", side_effect=fail_json):
            with self.assertRaises(OSError):
                self.capture()
        self.assertEqual(self.capture()["state"], "COMPLETED")
        self.assertEqual(self.backend.events.count("capture"), 1)

    def test_missing_committed_file_no_ack(self):
        self.capture()
        next(self.root.glob("working/*.dng")).unlink()
        with self.assertRaises(FileNotFoundError):
            self.capture()
        self.assertEqual(self.backend.events.count("capture"), 1)

    def test_reentrant_capture_denied(self):
        def reenter(_):
            with self.assertRaises(ProviderError) as error:
                self.capture("another")
            self.assertEqual(error.exception.code, "BUSY")
            return True
        self.manager.authority_check = reenter
        self.assertEqual(self.capture()["state"], "COMPLETED")

    def test_bounded_encoded_output(self):
        self.provider.initialize()
        self.provider.configure(L09)
        self.provider.autofocus(10)
        with self.assertRaises(ProviderError):
            self.provider.capture(5, 10)
        self.assertIn("request_release", self.backend.events)

    def test_model_independent_manager(self):
        class OtherProvider:
            binding = CameraBinding("CAM99", "other", "other-device")
            def status(self):
                return CameraStatus(self.binding, ProviderState.READY, True, False, 0)
            def configure(self, profile):
                return {"resolution": profile.resolution}
            def autofocus(self, timeout):
                pass
            def capture(self, timeout, max_bytes):
                return CapturedFrame("raw", b"other original", {"af_focused": True}, 123, 1)
        manager = CameraManager(OtherProvider(), self.cat, authority_check=lambda _: True)
        result = manager.capture("other", "scope", replace(L09, resolution=(100, 100)))
        self.assertEqual(result["state"], "COMPLETED")
        self.assertEqual(next(self.root.glob("working/*.raw")).read_bytes(), b"other original")
        self.assertFalse(self.backend.events)

    def test_storage_commit_ack_failure_reconciles_same_original(self):
        commit = self.manager.publication.commit_set
        def fail_after_commit(*args):
            commit(*args)
            raise OSError("lost ACK")
        with patch.object(self.manager.publication, "commit_set", side_effect=fail_after_commit):
            with self.assertRaises(OSError):
                self.capture()
        self.assertEqual(self.capture()["state"], "COMPLETED")
        self.assertEqual(self.backend.events.count("capture"), 1)

    def test_wrong_thread(self):
        errors = []
        def other():
            try:
                self.capture()
            except ProviderError as exc:
                errors.append(exc.code)
        t = Thread(target=other)
        t.start()
        t.join()
        self.assertEqual(errors, ["WRONG_THREAD"])
        self.assertFalse(self.backend.events)


if __name__ == "__main__":
    unittest.main()
