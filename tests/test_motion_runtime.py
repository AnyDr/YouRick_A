"""Finite paired grant decisions; no real service identities, wire or CAN."""
from pathlib import Path
from types import SimpleNamespace
import unittest
import time
import sys
import os
from unittest.mock import Mock, patch
from uuid import uuid4

from deployment.core import core_runtime as core
from deployment.core.motion_runtime import Identity, IDS, Pair, Runtime


def state(active=False, generation=None, epochs=None):
    return SimpleNamespace(principal="motion", active=active,
                           sdh_generation=generation or str(uuid4()),
                           epochs=epochs or tuple((p, str(uuid4())) for p in core.MOTION_PRODUCERS))


class PairTests(unittest.TestCase):
    def setUp(self):
        self.base = Mock()
        self.base.ipc = Path("/run/test/core/ipc")
        self.base.install = Path("/test/install")
        self.base.ids.sdh_uid = 22
        self.runtime = Runtime(self.base, Identity(31, 32, 33, 41, 42),
                               Path("/run/test/motion"), Path("/run/test/sch"))
        self.old = state(True)
        self.grant = core.Grant.from_state(self.old, "motion")
        self.pair = Pair(str(uuid4()), str(uuid4()), self.grant, "MOTION_READY")
        self.client = self.base.admin.return_value
        self.runtime.load = Mock(return_value=self.pair)
        self.runtime.save = Mock()
        self.runtime.socket_ready = Mock()
        self.runtime.status = Mock(return_value=self.old)

    def test_pair_parse_strict(self):
        # The existing grant parser supplies the wire-independent ID check;
        # mock its generated-module import in this source-only suite.
        from deployment.core.motion_runtime import ident
        def valid(value):
            try:
                ident(value)
                return True
            except (ValueError, RuntimeError, TypeError):
                return False
        with patch.dict(sys.modules, {"libraries.ycl.protocol": SimpleNamespace(_valid_id=valid)}):
            self.assertEqual(Pair.parse(self.pair.as_dict()), self.pair)
            self.assertNotIn("mode", self.pair.as_dict())
            control = Pair(self.pair.sch, self.pair.motion, self.grant, "MOTION_READY", "CONTROL")
            self.assertEqual(Pair.parse(control.as_dict()), control)
            self.assertEqual(control.advance("RETIRED").mode, "CONTROL")
            for bad in (dict(self.pair.as_dict(), phase="BAD"),
                        dict(self.pair.as_dict(), motion=self.pair.sch),
                        dict(self.pair.as_dict(), mode="control"),
                        dict(self.pair.as_dict(), mode=None),
                        dict(self.pair.as_dict(), extra=1)):
                with self.assertRaises(RuntimeError):
                    Pair.parse(bad)

    def test_refuse_unknown_active_epoch(self):
        for pair in (None, Pair(self.pair.sch, self.pair.motion,
                               core.Grant.from_state(state(True), "motion"), "RETIRED")):
            with self.assertRaises(RuntimeError):
                self.runtime.retire_current(pair, self.old)
        self.client.lost.assert_not_called()

    def test_retire_lost_ack_status_only(self):
        inactive = state(False, self.old.sdh_generation, self.old.epochs)
        self.client.lost.side_effect = TimeoutError
        self.client.status.return_value = inactive
        self.assertIs(self.runtime.retire_current(self.pair, self.old), inactive)
        self.client.lost.assert_called_once_with(self.old)
        self.client.status.assert_called_once_with("motion")

    def test_prepare_refuses_old_process(self):
        with patch.object(core, "no_process", side_effect=[None, RuntimeError("SCH live")]):
            with self.assertRaises(RuntimeError):
                self.runtime.prepare()
        self.runtime.status.assert_not_called()
        self.client.activate.assert_not_called()

    def test_prepare_fresh_pair(self):
        inactive = state(False, self.old.sdh_generation, self.old.epochs)
        new = state(True, self.old.sdh_generation)
        self.client.lost.return_value = inactive
        self.client.activate.return_value = new
        with patch.dict(os.environ, {"YORIK_MOTION_CONTROL": "0"}), \
             patch.object(core, "no_process") as fence, patch.object(core, "write_grant") as write:
            self.runtime.prepare()
        self.assertEqual([x.args[0] for x in fence.call_args_list], [31, 41])
        pair = self.runtime.save.call_args.args[0]
        self.assertEqual(pair.phase, "PREPARED")
        self.assertEqual(pair.mode, "TELEMETRY_ONLY")
        self.assertNotEqual(pair.sch, self.pair.sch)
        self.assertNotEqual(pair.motion, self.pair.motion)
        self.assertEqual(pair.grant, core.Grant.from_state(new, "motion"))
        write.assert_called_once_with(self.runtime.launch_path, 32, pair.as_dict())

    def test_control_selection_and_rollback(self):
        for setting, expected in (("1", "CONTROL"), ("0", "TELEMETRY_ONLY")):
            current = self.runtime.status.return_value
            self.client.lost.return_value = state(False, current.sdh_generation, current.epochs)
            self.client.activate.return_value = state(True, current.sdh_generation)
            with patch.dict(os.environ, {"YORIK_MOTION_CONTROL": setting}), \
                 patch.object(core, "no_process"), patch.object(core, "write_grant") as write:
                self.runtime.prepare()
            pair = self.runtime.save.call_args.args[0]
            self.assertEqual(pair.mode, expected)
            self.assertEqual(write.call_args.args[2], pair.as_dict())
            self.runtime.load.return_value = pair
            self.runtime.status.return_value = self.client.activate.return_value

    def test_launch_uses_ticket_not_environment(self):
        for mode, flag in (("CONTROL", "--control-capable"),
                           ("TELEMETRY_ONLY", "--telemetry-only")):
            pair = Pair(self.pair.sch, self.pair.motion, self.grant, "PREPARED", mode)
            transport = SimpleNamespace(SharedAccess=Mock(), reconcile_stale_endpoint=Mock())
            with patch.dict(os.environ, {"YORIK_MOTION_CONTROL": "0" if mode == "CONTROL" else "1"}), \
                 patch.dict(sys.modules, {"libraries.ycl.transport": transport}), \
                 patch.object(self.runtime, "layout"), patch.object(core, "read_grant"), \
                 patch.object(Pair, "parse", return_value=pair), patch("os.execv") as launch:
                self.runtime.launch()
            self.assertEqual(launch.call_args.args[1][1], flag)

    def test_logger_capability_is_exact_and_optional(self):
        pair = Pair(self.pair.sch, self.pair.motion, self.grant, "PREPARED")
        transport = SimpleNamespace(SharedAccess=Mock(), reconcile_stale_endpoint=Mock())
        with patch.dict(os.environ, {"YORIK_LOGGER_ENABLED": "1"}), \
             patch("deployment.core.motion_runtime.grp.getgrnam",
                   return_value=SimpleNamespace(gr_gid=55)), \
             patch.dict(sys.modules, {"libraries.ycl.transport": transport}), \
             patch.object(self.runtime, "layout"), patch.object(core, "read_grant"), \
             patch.object(Pair, "parse", return_value=pair), patch("os.execv"):
            self.runtime.launch()
        self.base.actor.assert_called_once_with(31, 32, {32, 55})
        self.base.actor.reset_mock()
        with patch.dict(os.environ, {"YORIK_LOGGER_ENABLED": "1"}), \
             patch("deployment.core.motion_runtime.grp.getgrnam",
                   return_value=SimpleNamespace(gr_gid=33)):
            with self.assertRaises(RuntimeError):
                self.runtime.launch()
        self.base.actor.assert_not_called()

    def test_invalid_mode_has_no_side_effect(self):
        with patch.dict(os.environ, {"YORIK_MOTION_CONTROL": "yes"}), \
             patch.object(core, "no_process") as fence:
            with self.assertRaises(RuntimeError):
                self.runtime.prepare()
        fence.assert_not_called()
        self.runtime.save.assert_not_called()

    def test_reserve_control_mode_from_pair_not_environment(self):
        self.runtime.load.return_value = Pair(self.pair.sch, self.pair.motion, self.grant,
                                              "MOTION_READY", "CONTROL")
        with patch.dict(os.environ, {"YORIK_MOTION_CONTROL": "0"}), \
             patch.object(core, "no_process"), patch.object(core, "directory"), \
             patch.object(core, "write_grant") as write:
            self.runtime.reserve_sch()
        self.assertEqual(write.call_args.args[2]["mode"], "CONTROL")
        self.assertEqual(self.runtime.save.call_args.args[0].mode, "CONTROL")

    def test_reserve_consumes_pair_before_publishing(self):
        order = []
        self.runtime.save.side_effect = lambda p: order.append(p.phase)
        with patch.object(core, "no_process"), patch.object(core, "directory"), \
             patch.object(core, "write_grant", side_effect=lambda *a: order.append("write")) as write:
            self.runtime.reserve_sch()
            self.assertEqual(order, ["SCH_RESERVED", "write"])
            self.assertEqual(write.call_args.args[2]["sch"], self.pair.sch)
            self.runtime.load.return_value = self.pair.advance("SCH_RESERVED")
            with self.assertRaises(RuntimeError):
                self.runtime.reserve_sch()
            write.assert_called_once()

    def test_reserve_rejects_replaced_epoch(self):
        self.runtime.status.return_value = state(True)
        with patch.object(core, "no_process"), patch.object(core, "directory"), patch.object(core, "write_grant") as write:
            with self.assertRaises(RuntimeError):
                self.runtime.reserve_sch()
        write.assert_not_called()
        self.runtime.save.assert_not_called()

    def test_readiness_uses_receipts_not_zero_or_actuation(self):
        wire = SimpleNamespace(VALID=1, UNAVAILABLE=2, LIVE=3)
        records = []
        for key, (producer, _) in IDS.items():
            r = Mock(id=key, producer=producer, producer_generation=dict(self.grant.epochs)[producer],
                     source=wire.LIVE, validity=wire.UNAVAILABLE, producer_sequence=1, received_age_ms=10)
            r.HasField.return_value = True
            records.append(r)
        snapshot = SimpleNamespace(generation=self.grant.generation, records=records,
                                   publication_monotonic_ns=time.monotonic_ns())
        self.assertTrue(Runtime.received(snapshot, self.grant, wire))
        records[5].received_age_ms = 501
        self.assertFalse(Runtime.received(snapshot, self.grant, wire))
        records[5].received_age_ms = 10
        # A receipt is required for every new group, even when its values
        # are unavailable. A missing diagnostic sample cannot qualify readiness.
        removed = records.pop()
        self.assertFalse(Runtime.received(snapshot, self.grant, wire))
        records.append(removed)
        records[0].producer_generation = str(uuid4())
        self.assertFalse(Runtime.received(snapshot, self.grant, wire))

    def test_inspect_reports_only_current_paired_receipts(self):
        wire = SimpleNamespace(VALID=1, UNAVAILABLE=2, LIVE=3,
                               Validity=SimpleNamespace(Name=lambda v: {1: "VALID", 2: "UNAVAILABLE"}[v]))
        self.runtime.load.return_value = self.pair.advance("SCH_RESERVED")
        records = []
        for key, (producer, _) in IDS.items():
            r = Mock(id=key, producer=producer, producer_generation=dict(self.grant.epochs)[producer],
                     source=wire.LIVE, validity=wire.UNAVAILABLE, producer_sequence=2, received_age_ms=10)
            r.HasField.return_value = True
            records.append(r)
        snapshot = SimpleNamespace(generation=self.grant.generation, records=records,
                                   publication_monotonic_ns=time.monotonic_ns())
        self.base.snapshot_client.return_value = context = Mock()
        context.__enter__ = Mock(return_value=Mock(sync=Mock(return_value=snapshot)))
        context.__exit__ = Mock(return_value=False)
        with patch.dict(sys.modules, {"sdh_state_v1_pb2": wire}):
            result = self.runtime.inspect()
            self.assertEqual(result["sch"], self.pair.sch)
            self.assertEqual(result["mode"], "TELEMETRY_ONLY")
            self.assertEqual(set(result["validity"].values()), {"UNAVAILABLE"})
            self.assertEqual(set(result["producer_sequence"]), set(IDS))
            records[0].received_age_ms = 3000
            with self.assertRaisesRegex(RuntimeError, "receipts not current"):
                self.runtime.inspect()
        self.runtime.save.assert_not_called()

    def test_inspect_refuses_unreserved_pair(self):
        with patch.dict(sys.modules, {"sdh_state_v1_pb2": SimpleNamespace()}):
            with self.assertRaisesRegex(RuntimeError, "pair not reserved"):
                self.runtime.inspect()
        self.base.snapshot_client.assert_not_called()

    def test_no_retire_replacement_on_stop(self):
        self.runtime.status.return_value = state(True)
        with patch.object(core, "no_process"):
            with self.assertRaises(RuntimeError):
                self.runtime.stopped()
        self.client.lost.assert_not_called()
        self.runtime.save.assert_not_called()


if __name__ == "__main__":
    unittest.main()
