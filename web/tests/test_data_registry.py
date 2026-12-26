"""Isolated contract checks; no backend server, hardware, or runtime integration."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from app.data_registry import REGISTRY_PATH, load_registry


class DataRegistryTests(unittest.TestCase):
    def setUp(self):
        self.document = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        self.registry = load_registry()

    def load_document(self, document):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "registry.json"
            path.write_text(json.dumps(document), encoding="utf-8")
            return load_registry(path)

    def test_initial_registry(self):
        expected = {
            "system.identity.model", "system.uptime", "system.cpu.utilization",
            "system.cpu.cores", "system.cpu.temperature", "system.cpu.load_average",
            "system.cooling.fan_speed", "system.memory.total", "system.memory.available",
            "system.memory.swap.total", "system.memory.swap.free", "system.storage.total",
            "system.storage.free", "system.storage.used", "network.interfaces", "network.profile",
        }
        self.assertTrue(expected.issubset(self.registry.entries))
        self.assertEqual(self.registry.revision, self.document["registry_revision"])
        self.assertEqual(self.registry.entries["system.cpu.temperature"]["unit"], "°C")

    def test_null_is_not_zero_and_unknown_id_rejected(self):
        self.assertIsNone(self.registry.validate_value("system.cpu.temperature", None))
        self.assertEqual(self.registry.validate_value("system.cpu.temperature", 0), 0)
        with self.assertRaises(ValueError):
            self.registry.validate_value("system.missing.value", None)

    def test_all_logical_types(self):
        cases = [
            ("boolean", True, [0, "true"]),
            ("integer", 0, [True, 1.5, "1", 2**53]),
            ("float", 46.5, [False, "46.5", float("nan"), float("inf")]),
            ("string", "Pi", [3, False]),
            ("enum", "IDLE", ["RUN", 0]),
            ("object", {"cores": [0, 3.5, None]}, [[], {"x": float("inf")}, {1: "x"}, {"x": (1, 2)}]),
        ]
        for kind, good, bad_values in cases:
            with self.subTest(kind=kind):
                document = copy.deepcopy(self.document)
                entry = dict(document["parameters"][0], id="test.contract.value", type=kind)
                if kind == "enum":
                    entry["enum_values"] = ["IDLE", "PAUSE"]
                document["parameters"].append(entry)
                registry = self.load_document(document)
                self.assertIs(registry.validate_value(entry["id"], good), good)
                for bad in bad_values:
                    with self.assertRaises(ValueError):
                        registry.validate_value(entry["id"], bad)

    def test_bad_metadata(self):
        for field, bad in [
            ("id", "Bad ID"), ("owner", ""), ("type", "number"),
            ("unit", ""), ("update_policy", "RANDOM"),
            ("update_interval_ms", 0), ("freshness_limit_ms", True),
            ("freshness_limit_ms", None), ("access_policy", "ALLOW_ALL"),
            ("schema_version", True), ("schema_version", 2),
        ]:
            with self.subTest(field=field, bad=bad):
                document = copy.deepcopy(self.document)
                next(e for e in document["parameters"] if e["update_policy"] == "PERIODIC")[field] = bad
                with self.assertRaises(ValueError):
                    self.load_document(document)

    def test_missing_and_unknown_metadata(self):
        for field in self.document["parameters"][0]:
            with self.subTest(field=field):
                document = copy.deepcopy(self.document)
                del document["parameters"][0][field]
                with self.assertRaises(ValueError):
                    self.load_document(document)
        self.document["parameters"][0]["unexpected"] = True
        with self.assertRaises(ValueError):
            self.load_document(self.document)

    def test_duplicate_ids(self):
        self.document["parameters"].append(self.document["parameters"][0])
        with self.assertRaisesRegex(ValueError, "Duplicate Data ID"):
            self.load_document(self.document)

    def test_bad_header(self):
        for field, bad in [
            ("schema_version", 2), ("schema_version", True),
            ("registry_revision", 0), ("parameters", []), ("parameters", {}),
        ]:
            with self.subTest(field=field, bad=bad):
                document = copy.deepcopy(self.document)
                document[field] = bad
                with self.assertRaises(ValueError):
                    self.load_document(document)

    def test_invalid_enum_choices(self):
        for values in ([], ["IDLE", "IDLE"], ["IDLE", 1], [""]):
            with self.subTest(values=values):
                document = copy.deepcopy(self.document)
                document["parameters"][0].update(type="enum", enum_values=values)
                with self.assertRaises(ValueError):
                    self.load_document(document)

    def test_duplicate_json_keys_and_non_json_constants(self):
        for raw in ('{"schema_version":1,"schema_version":1}', '{"registry_revision":NaN}'):
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "registry.json"
                path.write_text(raw)
                with self.assertRaises(ValueError):
                    load_registry(path)

    def test_metadata_immutable(self):
        with self.assertRaises(TypeError):
            self.registry.entries["system.cpu.temperature"]["unit"] = "K"
        with self.assertRaises(TypeError):
            self.registry.entries["new.entry"] = {}


if __name__ == "__main__":
    unittest.main()
