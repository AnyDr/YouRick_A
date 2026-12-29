"""Contract and observation scheduling without native IPC or real hardware."""
import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock
from libraries.sdh.producer import ObservationDelivery

ROOT = Path(__file__).resolve().parents[1]


class ObservationTests(TestCase):
    def test_change_and_real_confirmation_without_read_refresh(self):
        sink = Mock()
        send = ObservationDelivery(sink, interval_ms=1000, on_change=True)
        a = {"state":"READY"}
        self.assertTrue(send.observe(a, 100, 1_000_000_000))
        self.assertFalse(send.observe(a, 200, 1_000_000_000))
        self.assertFalse(send.observe(a, 300, 1_500_000_000))
        self.assertTrue(send.observe(a, 400, 2_000_000_000))
        self.assertTrue(send.observe({"state":"ERROR"}, 500, 2_010_000_000))
        self.assertEqual([x.args[0]["revision"] for x in sink.publish.call_args_list], [1,1,2])
        self.assertEqual([x.args[2] for x in sink.publish.call_args_list],
                         [1_000_000_000,2_000_000_000,2_010_000_000])

    def test_capacity_periodic_and_missing_not_zero(self):
        sink = Mock()
        send = ObservationDelivery(sink, interval_ms=5000, on_change=False)
        self.assertTrue(send.observe({"free_bytes":300}, 100, 1_000_000_000))
        self.assertFalse(send.observe({"free_bytes":200}, 200, 2_000_000_000))
        self.assertTrue(send.observe(None, 300, 6_000_000_000))
        self.assertEqual(sink.publish.call_args_list[-1].args[0], None)

    def test_uncertain_publication_retires_no_replay(self):
        sink = Mock()
        sink.publish.side_effect = TimeoutError
        send = ObservationDelivery(sink, interval_ms=1000, on_change=True)
        with self.assertRaises(TimeoutError):
            send.observe({"state":"READY"}, 100, 1)
        self.assertFalse(send.observe({"state":"READY"}, 200, 2_000_000_000))
        sink.publish.assert_called_once()
        sink.close.assert_called_once()

    def test_registry_contract(self):
        data = json.loads((ROOT / "contracts/data_registry.json").read_text())
        self.assertEqual(data["registry_revision"], 11)
        entries = {x["id"]:x for x in data["parameters"]}
        self.assertEqual(len(entries),70)
        for i in range(1,6):
            row = entries[f"camera.cam{i:02}.status"]
            self.assertEqual(row["owner"],"vision.camera" if i<5 else "vision.video")
            self.assertEqual((row["type"],row["update_policy"],row["update_interval_ms"],
                              row["freshness_limit_ms"],row["access_policy"]),
                             ("object","ON_CHANGE",None,3000,"PREVIEW_READ"))
        config=entries["vision.configuration.capture_preset"]
        self.assertEqual((config["owner"],config["type"],config["update_policy"],
                          config["update_interval_ms"],config["freshness_limit_ms"],config["access_policy"]),
                         ("vision.configuration","object","ON_CHANGE",None,3000,"PREVIEW_READ"))
        status = entries["storage.service.status"]
        capacity = entries["storage.service.capacity"]
        self.assertEqual((status["owner"],status["update_policy"],status["freshness_limit_ms"]),
                         ("storage.service","ON_CHANGE",3000))
        self.assertEqual((capacity["owner"],capacity["update_policy"],capacity["update_interval_ms"],
                          capacity["freshness_limit_ms"]),("storage.service","PERIODIC",5000,15000))
