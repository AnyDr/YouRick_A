"""Contract tests with fake native API; never import or open actual hardware."""

from dataclasses import asdict, FrozenInstanceError
from enum import IntEnum
import json
from threading import Thread
from types import SimpleNamespace
import unittest
from uuid import uuid4

from vision.provider import CameraBinding, ProviderError, ProviderState
from vision.providers.picamera2 import Picamera2Provider
from vision.probe import probe


class FakeEnum(IntEnum):
    AUTO = 1


class FakeCamera:
    def __init__(self, backend, device):
        self.backend = backend
        self.camera = SimpleNamespace(id=backend.opened_override or device)
        self.sensor_resolution = (4608, 2592)
        self.camera_controls = {
            "AfMode": (0, 2, FakeEnum.AUTO),
            "AfTrigger": (0, 1, None),
            "ExposureTime": (1, 1000000, 10000),
            "AnalogueGain": (1.0, 16.0, 1.0),
            "ColourGains": ((0.0, 0.0), (32.0, 32.0), (1.0, 1.0)),
            "AeEnable": (False, True, True),
            "Sharpness": (0.0, 16.0, float("nan")),
            "UnrelatedNativeControl": (0, 1, 0),
        } if backend.controls_override is None else backend.controls_override

    @property
    def sensor_modes(self):
        self.backend.mode_queries += 1
        if self.backend.capability_failure:
            raise self.backend.capability_failure
        return ([{"format": "SGBRG10", "size": (4608, 2592), "bit_depth": 10,
                  "fps": 14.35, "exposure_limits": (10, 1000000)}]
                if self.backend.modes_override is None else self.backend.modes_override)

    def close(self):
        self.backend.close_calls += 1
        if self.backend.close_failure:
            raise self.backend.close_failure

    def start(self):
        raise AssertionError("C.1 must not stream")

    def capture_request(self):
        raise AssertionError("C.1 must not capture")

    def set_controls(self, controls):
        raise AssertionError("C.1 must not apply capture controls")


class FakeBackend:
    def __init__(self, entries):
        self.entries = entries
        self.open_calls = []
        self.close_calls = self.mode_queries = self.discover_calls = 0
        self.discovery_failure = self.open_failure = self.capability_failure = self.close_failure = None
        self.opened_override = self.controls_override = self.modes_override = None

    def global_camera_info(self):
        self.discover_calls += 1
        if self.discovery_failure:
            raise self.discovery_failure
        return self.entries

    def __call__(self, position):
        self.open_calls.append(position)
        if self.open_failure:
            raise self.open_failure
        return FakeCamera(self, self.entries[position]["Id"])


class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.device = "/native/" + str(uuid4())
        self.other = "/native/" + str(uuid4())
        # Num is NOT the public sorted position.
        self.backend = FakeBackend([{"Id": self.other, "Num": 0, "Model": "other"},
                                    {"Id": self.device, "Num": 9, "Model": "imx708"}])
        self.binding = CameraBinding("CAM01", "picamera2", self.device)

    def owner(self, binding=None):
        return Picamera2Provider(binding or self.binding, backend_loader=lambda: self.backend)

    def assert_code(self, code, function):
        with self.assertRaises(ProviderError) as error:
            function()
        self.assertEqual(error.exception.code, code)

    def test_discovery_only_no_acquisition(self):
        devices = Picamera2Provider.discover(backend_loader=lambda: self.backend)
        self.assertEqual([d.device_id for d in devices], [self.other, self.device])
        self.assertEqual(self.backend.open_calls, [])
        self.assertEqual(self.backend.mode_queries, 0)

    def test_public_position_not_num_and_identity_verified(self):
        provider = self.owner()
        caps = provider.initialize()
        self.assertEqual(self.backend.open_calls, [1])
        self.assertEqual(caps.device.device_id, self.device)
        self.assertEqual(caps.native_resolution, (4608, 2592))
        ready = provider.status()
        self.assertEqual(ready.state, ProviderState.READY)
        self.assertTrue(ready.owns_device)
        self.assertFalse(ready.capture_ready)
        provider.release()
        self.assertEqual(provider.status().state, ProviderState.UNAVAILABLE)
        self.assertFalse(provider.status().owns_device)

    def test_reenumeration_after_order_changes(self):
        provider = self.owner()
        Picamera2Provider.discover(backend_loader=lambda: self.backend)
        self.backend.entries.reverse()
        provider.initialize()
        self.assertEqual(self.backend.open_calls, [0])
        provider.release()

    def test_no_model_or_index_fallback(self):
        self.backend.entries = [{"Id": self.other, "Num": 0, "Model": "imx708"}]
        provider = self.owner()
        self.assert_code("DEVICE_NOT_FOUND", provider.initialize)
        self.assertEqual(self.backend.open_calls, [])
        self.assertEqual(provider.status().state, ProviderState.UNAVAILABLE)

    def test_duplicate_identity_rejected_before_open(self):
        self.backend.entries.append(dict(self.backend.entries[-1]))
        provider = self.owner()
        self.assert_code("DISCOVERY_INVALID", provider.initialize)
        self.assertEqual(self.backend.open_calls, [])

    def test_missing_identity_rejected_before_open(self):
        self.backend.entries = [{"Num": 0, "Model": "imx708"}]
        provider = self.owner()
        self.assert_code("DISCOVERY_INVALID", provider.initialize)
        self.assertEqual(self.backend.open_calls, [])

    def test_empty_inventory_reports_unavailable(self):
        self.backend.entries = []
        self.assertEqual(Picamera2Provider.discover(backend_loader=lambda: self.backend), ())
        provider = self.owner()
        self.assert_code("DEVICE_NOT_FOUND", provider.initialize)
        self.assertFalse(provider.status().owns_device)

    def test_dependency_unavailable_is_not_ready(self):
        def missing():
            raise ImportError("native stack missing")
        provider = Picamera2Provider(self.binding, backend_loader=missing)
        self.assert_code("DEPENDENCY_UNAVAILABLE", provider.initialize)
        self.assertEqual(provider.status().state, ProviderState.UNAVAILABLE)
        self.assertFalse(provider.status().capture_ready)

    def test_discovery_failure_not_a_missing_camera(self):
        self.backend.discovery_failure = RuntimeError("native enumeration failed")
        provider = self.owner()
        self.assert_code("DISCOVERY_FAILED", provider.initialize)
        self.assertEqual(provider.status().state, ProviderState.ERROR)
        self.assertFalse(provider.status().owns_device)

    def test_same_process_double_owner_denied_even_different_logical_id(self):
        a = self.owner()
        b = self.owner(CameraBinding("OTHER", "picamera2", self.device))
        a.initialize()
        self.assert_code("DEVICE_ALREADY_OWNED", b.initialize)
        self.assertEqual(self.backend.open_calls, [1])
        a.release()
        b.initialize()
        self.assertEqual(self.backend.open_calls, [1, 1])
        b.release()

    def test_idempotent_initialize_and_release(self):
        provider = self.owner()
        first = provider.initialize()
        self.assertIs(provider.initialize(), first)
        self.assertEqual(self.backend.mode_queries, 1)
        self.assertEqual(self.backend.open_calls, [1])
        provider.release()
        provider.release()
        self.assertEqual(self.backend.close_calls, 1)
        self.assert_code("NOT_READY", provider.capabilities)
        provider.initialize()
        provider.release()
        self.assertEqual(self.backend.close_calls, 2)

    def test_capability_values_json_safe_and_unknown_not_zero(self):
        provider = self.owner()
        caps = provider.initialize()
        controls = {item.key: item for item in caps.controls}
        self.assertTrue(caps.autofocus_advertised)
        self.assertTrue(caps.raw_modes_advertised)
        self.assertEqual(caps.control_scope, "PROBE")
        self.assertEqual(caps.sensor_modes[0].bit_depth, 10)
        self.assertEqual(caps.sensor_modes[0].exposure_limits_us, (10, 1000000))
        self.assertEqual(controls["autofocus_mode"].default, 1)
        self.assertIsNone(controls["autofocus_trigger"].default)
        self.assertFalse(controls["auto_exposure"].minimum)
        self.assertIsNone(controls["sharpness"].default)
        self.assertEqual(controls["colour_gains"].maximum, (32.0, 32.0))
        self.assertEqual(controls["exposure_time"].unit, "us")
        self.assertNotIn("UnrelatedNativeControl", controls)
        json.dumps(asdict(caps), allow_nan=False)
        with self.assertRaises(FrozenInstanceError):
            caps.autofocus_advertised = False
        provider.release()

    def test_different_camera_model_and_no_autofocus_or_raw(self):
        self.backend.entries[1]["Model"] = "different-model"
        self.backend.controls_override = {}
        self.backend.modes_override = [{"format": "YUV420"}]
        provider = self.owner()
        caps = provider.initialize()
        self.assertEqual(caps.device.model, "different-model")
        self.assertFalse(caps.autofocus_advertised)
        self.assertFalse(caps.raw_modes_advertised)
        self.assertIsNone(caps.sensor_modes[0].resolution)
        provider.release()

    def test_constructor_failure_holds_uncertain_claim(self):
        self.backend.open_failure = RuntimeError("device unavailable or busy")
        provider = self.owner()
        self.assert_code("OPEN_FAILED", provider.initialize)
        self.assertIsNone(provider.status().owns_device)
        self.assertEqual(provider.status().state, ProviderState.ERROR)
        self.assert_code("OWNERSHIP_UNCERTAIN", provider.initialize)
        self.assert_code("OWNERSHIP_UNCERTAIN", provider.release)
        self.assert_code("DEVICE_ALREADY_OWNED", self.owner().initialize)
        self.assertEqual(self.backend.open_calls, [1])

    def test_native_id_changed_during_open_closes_wrong_device(self):
        self.backend.opened_override = self.other
        provider = self.owner()
        self.assert_code("DEVICE_MISMATCH", provider.initialize)
        self.assertEqual(self.backend.close_calls, 1)
        self.assertEqual(self.backend.mode_queries, 0)
        self.assertFalse(provider.status().owns_device)
        self.backend.opened_override = None
        provider.initialize()
        provider.release()

    def test_capability_failure_releases_handle(self):
        self.backend.capability_failure = RuntimeError("mode probe failed")
        provider = self.owner()
        self.assert_code("CAPABILITY_FAILED", provider.initialize)
        self.assertEqual(self.backend.close_calls, 1)
        self.assertFalse(provider.status().owns_device)
        self.assert_code("NOT_READY", provider.capabilities)
        self.backend.capability_failure = None
        provider.initialize()
        provider.release()

    def test_release_failure_does_not_claim_hardware_is_free(self):
        provider = self.owner()
        provider.initialize()
        self.backend.close_failure = RuntimeError("close failed")
        self.assert_code("RELEASE_FAILED", provider.release)
        self.assertIsNone(provider.status().owns_device)
        self.assert_code("NOT_READY", provider.capabilities)
        self.assert_code("DEVICE_ALREADY_OWNED", self.owner().initialize)
        self.backend.close_failure = None
        provider.release()
        self.assertFalse(provider.status().owns_device)
        self.assertEqual(provider.status().state, ProviderState.UNAVAILABLE)

    def test_capability_and_cleanup_failure_retains_claim(self):
        provider = self.owner()
        self.backend.capability_failure = RuntimeError("mode probe failed")
        self.backend.close_failure = RuntimeError("close failed")
        self.assert_code("RELEASE_FAILED", provider.initialize)
        self.assertIsNone(provider.status().owns_device)
        self.assert_code("DEVICE_ALREADY_OWNED", self.owner().initialize)
        self.backend.close_failure = None
        provider.release()

    def test_thread_affinity_prevents_foreign_native_calls(self):
        provider = self.owner()
        errors = []
        def foreign():
            try:
                provider.initialize()
            except ProviderError as exc:
                errors.append(exc.code)
        thread = Thread(target=foreign)
        thread.start()
        thread.join(timeout=3)
        self.assertEqual(errors, ["WRONG_THREAD"])
        self.assertEqual(self.backend.open_calls, [])

    def test_interruption_during_capability_query_closes(self):
        self.backend.capability_failure = KeyboardInterrupt()
        provider = self.owner()
        with self.assertRaises(KeyboardInterrupt):
            provider.initialize()
        self.assertEqual(self.backend.close_calls, 1)
        self.assertFalse(provider.status().owns_device)

    def test_interruption_during_open_preserves_uncertain_state(self):
        self.backend.open_failure = KeyboardInterrupt()
        provider = self.owner()
        with self.assertRaises(KeyboardInterrupt):
            provider.initialize()
        self.assertEqual(provider.status().state, ProviderState.ERROR)
        self.assertIsNone(provider.status().owns_device)

    def test_probe_two_cycles_and_no_stream(self):
        result = probe(self.device, 2, provider_factory=lambda binding: self.owner(binding))
        self.assertEqual(result["result"], "OWNER_PROBE_PASS")
        self.assertEqual(len(result["cycles"]), 2)
        self.assertTrue(result["cycles"][1]["capabilities_equal_to_first"])
        self.assertFalse(result["capture_tested"])
        self.assertEqual(self.backend.close_calls, 2)
        json.dumps(result, allow_nan=False)

    def test_probe_release_failure_is_not_pass(self):
        self.backend.close_failure = RuntimeError("close failed")
        result = probe(self.device, 2, provider_factory=lambda binding: self.owner(binding))
        self.assertEqual(result["result"], "PROBE_FAILED")
        self.assertEqual(result["error"], "RELEASE_FAILED")
        self.assertIsNone(result["status"]["owns_device"])
        self.assertEqual(self.backend.open_calls, [1])

    def test_probe_cycle_limit(self):
        with self.assertRaises(ValueError):
            probe(self.device, 0, provider_factory=lambda binding: self.owner(binding))
        with self.assertRaises(ValueError):
            probe(self.device, 3, provider_factory=lambda binding: self.owner(binding))
        self.assertEqual(self.backend.open_calls, [])

    def test_invalid_binding_rejected(self):
        with self.assertRaises(ValueError):
            CameraBinding("CAM01", "picamera2", "")
        with self.assertRaises(ValueError):
            self.owner(CameraBinding("CAM01", "other", self.device))


if __name__ == "__main__":
    unittest.main()
