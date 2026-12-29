"""Canonical registry generation checks, without a Web runtime or C++ build."""
import json
from pathlib import Path
import tempfile
import unittest

from core.sdh.generate_registry import ROOT, literal, render


class GeneratorTests(unittest.TestCase):
    def setUp(self):
        self.source = ROOT / "contracts" / "data_registry.json"
        self.doc = json.loads(self.source.read_text(encoding="utf-8"))

    def render_doc(self, doc):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "registry.json"
            path.write_text(json.dumps(doc), encoding="utf-8")
            return render(path)

    def test_canonical_all_70_deterministic(self):
        output = render(self.source)
        self.assertEqual(self.doc["registry_revision"], 11)
        self.assertEqual(len(self.doc["parameters"]), 70)
        self.assertEqual(output, self.render_doc(self.doc))
        self.assertIn("revision = 11ULL", output)
        for definition in self.doc["parameters"]:
            self.assertIn(literal(definition["id"]), output)
            self.assertIn(literal(definition["owner"]), output)

    def test_motion_runtime_and_web_membership(self):
        from deployment.core.motion_runtime import IDS
        from app.gateways.data_gateway import SDH_PRODUCERS, LIVE_GROUPS
        motion = {e["id"]: e for e in self.doc["parameters"] if e["owner"] == "motion.propulsion"}
        self.assertEqual(len(motion), 24)
        self.assertEqual(set(motion), set(IDS))
        self.assertEqual(set(motion), {id for id, producer in SDH_PRODUCERS.items()
                                      if producer.startswith("motion.propulsion.")})
        for id, (producer, _) in IDS.items():
            self.assertEqual(SDH_PRODUCERS[id], producer)
        for group, count, interval in (("dji_battery", 5, 1000), ("motion_velocity", 9, 100),
                                       ("motion_imu", 9, 100), ("motion_diagnostics", 1, 1000)):
            self.assertEqual(len(LIVE_GROUPS[group]), count)
            for id in LIVE_GROUPS[group]:
                self.assertEqual(motion[id]["update_interval_ms"], interval)
                self.assertEqual(motion[id]["freshness_limit_ms"], interval * 3)

    def test_invalid_registry_version(self):
        self.doc["schema_version"] = 2
        with self.assertRaises(ValueError):
            self.render_doc(self.doc)

    def test_duplicate_data_id(self):
        self.doc["parameters"].append(self.doc["parameters"][0])
        with self.assertRaises(ValueError):
            self.render_doc(self.doc)

    def test_duplicate_json_key(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "registry.json"
            path.write_text('{"schema_version":1,"schema_version":1}', encoding="utf-8")
            with self.assertRaises(ValueError):
                render(path)

    def test_invalid_periodic_interval(self):
        self.doc["parameters"][0]["update_interval_ms"] = 0
        with self.assertRaises(ValueError):
            self.render_doc(self.doc)

    def test_cpp_literal_utf8_and_nul(self):
        self.assertEqual(literal('a"\\\0ä'), 'std::string("\\141\\042\\134\\000\\303\\244", 6)')


if __name__ == "__main__":
    unittest.main()
