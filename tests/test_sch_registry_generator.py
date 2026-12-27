"""Registry validation must reject policy not implemented by SCH."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from core.sch.generate_registry import render

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "contracts/command_registry.json"


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(REGISTRY.read_text())
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "registry.json"

    def compile(self, data):
        self.path.write_text(json.dumps(data))
        return render(self.path)

    def test_exact_canonical_registry(self):
        result = self.compile(self.data)
        self.assertIn('revision = 6u', result)
        self.assertIn('configuration_id[] = "vision.preset.select"', result)
        self.assertIn('power_id[] = "system.power"', result)
        self.assertIn('capture_id[] = "camera.capture"', result)
        self.assertIn('normal_targets{std::string_view{"camera"}, std::string_view{"robot.logic"}}', result)
        self.assertIn('capture_timeout_ms = 60000u', result)
        self.assertEqual(result, render(REGISTRY))

    def test_no_unknown_commands_or_fields(self):
        for mutate in (
            lambda d: d["commands"].append(copy.deepcopy(d["commands"][0])),
            lambda d: d["commands"][0].update(id="motion.drive"),
            lambda d: d["commands"][0].update(unimplemented=True),
        ):
            data = copy.deepcopy(self.data)
            mutate(data)
            with self.assertRaises(ValueError):
                self.compile(data)

    def test_no_policy_drift(self):
        for field, value in (("allowed_roles", ["OBSERVER"]), ("lease_required", False),
                             ("priority", "P0"), ("confirmation_policy", "ACK"),
                             ("preconditions", [])):
            with self.subTest(field=field):
                data = copy.deepcopy(self.data)
                data["commands"][0][field] = value
                with self.assertRaises(ValueError):
                    self.compile(data)

    def test_protection_not_normal_fifo(self):
        data = copy.deepcopy(self.data)
        data["commands"][1]["execution_policy"] = "BOUNDED_FIFO"
        with self.assertRaises(ValueError):
            self.compile(data)

    def test_strict_numeric_types_and_bounds(self):
        for value in (True, 1.0, 0, 5001):
            data = copy.deepcopy(self.data)
            data["commands"][0]["admission_window_ms"] = value
            with self.assertRaises(ValueError):
                self.compile(data)
        data = copy.deepcopy(self.data)
        data["commands"][0]["parameters"]["preset_revision"]["maximum"] = 2**32
        with self.assertRaises(ValueError):
            self.compile(data)

    def test_duplicate_keys(self):
        self.path.write_text('{"registry_revision":1,"registry_revision":2,"commands":[]}')
        with self.assertRaisesRegex(ValueError, "duplicate"):
            render(self.path)


if __name__ == "__main__":
    unittest.main()
