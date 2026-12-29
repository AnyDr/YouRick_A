"""Offline cutover ordering and fail-closed checks; no system services or CAN."""
from contextlib import ExitStack
from copy import deepcopy
from unittest.mock import Mock, patch, call
from uuid import uuid4
import unittest

from deployment.motion import registry11_cutover as release


def data():
    config = {"ifname": "can0", "ifindex": 3, "up": True, "restart_ms": 0,
              "parentbus": "spi", "parentdev": "spi0.0", "mtu": 16, "txqlen": 128,
              "clock": 40000000, "ctrlmode": [], "bittiming": {"bitrate": 1000000}}
    identity = {"monitor": {"generation": "old"}, "sch": {"generation": "old"}}
    motion = {"sch": "one", "motion": "two", "generation": "three", "epochs": {}}
    units = {unit: {"ActiveState": "active", "MainPID": "1"} for unit in release.inv.UNITS_ALL}
    return {"phase": "STAGED", "approval": "approved",
            "baseline": {"can0": config, "identities": identity, "motion": motion, "units": units}}


class CanTests(unittest.TestCase):
    def test_change_only_restart_policy_after_owner_absence(self):
        manifest = data()
        old = release.expected_can(manifest, "old")
        new = release.expected_can(manifest, "new")
        with patch.object(release, "verify_blocked") as fence, \
             patch.object(release.c, "absent") as absent, \
             patch.object(release, "can_now", side_effect=[old, new]), \
             patch.object(release.stage, "command") as command:
            release.configure_can(manifest, "new")
        fence.assert_called_once_with(manifest)
        absent.assert_called_once()
        self.assertEqual(command.call_args_list, [
            call("ip", "link", "set", "dev", "can0", "down"),
            call("ip", "link", "set", "dev", "can0", "type", "can", "restart-ms", "1000"),
            call("ip", "link", "set", "dev", "can0", "up")])

    def test_rollback_restores_disabled_restart(self):
        manifest = data()
        with patch.object(release, "verify_blocked"), patch.object(release.c, "absent"), \
             patch.object(release, "can_now", side_effect=[release.expected_can(manifest, "new"),
                                                          release.expected_can(manifest, "old")]), \
             patch.object(release.stage, "command") as command:
            release.configure_can(manifest, "old")
        self.assertIn(call("ip", "link", "set", "dev", "can0", "type", "can", "restart-ms", "0"),
                      command.call_args_list)

    def test_unexpected_configuration_never_reconfigured(self):
        manifest = data()
        changed = {**release.expected_can(manifest, "old"), "txqlen": 10}
        with patch.object(release, "verify_blocked"), patch.object(release.c, "absent"), \
             patch.object(release, "can_now", return_value=changed), \
             patch.object(release.stage, "command") as command:
            with self.assertRaisesRegex(RuntimeError, "Unexpected CAN0"):
                release.configure_can(manifest, "new")
            command.assert_not_called()

    def test_absence_failure_never_changes_can(self):
        with patch.object(release, "verify_blocked"), \
             patch.object(release.c, "absent", side_effect=RuntimeError("owner present")), \
             patch.object(release.stage, "command") as command:
            with self.assertRaisesRegex(RuntimeError, "owner present"):
                release.configure_can(data(), "new")
            command.assert_not_called()

    def test_interrupted_down_state_is_known_only_with_exact_timing(self):
        manifest = data()
        release.known_can(manifest, {**release.expected_can(manifest, "new"), "up": False})
        with self.assertRaises(RuntimeError):
            release.known_can(manifest, {**release.expected_can(manifest, "new"), "clock": 1})


class PairTests(unittest.TestCase):
    def pair(self, groups):
        return {"sch": str(uuid4()), "motion": str(uuid4()), "phase": "RETIRED",
                "grant": {"generation": str(uuid4()), "epochs": {g: str(uuid4()) for g in groups}}}

    def test_both_retired_revision_shapes_allowed(self):
        for groups in (release.OLD_GROUPS, release.NEW_GROUPS):
            pair = self.pair(groups)
            release.retired_pair(pair, {"sch": pair["sch"], "motion": pair["motion"], **pair["grant"]})

    def test_active_or_unrelated_pair_rejected(self):
        pair = self.pair(release.OLD_GROUPS)
        with self.assertRaisesRegex(RuntimeError, "not explicitly retired"):
            release.retired_pair({**pair, "phase": "SCH_RESERVED"})
        with self.assertRaisesRegex(RuntimeError, "differs from"):
            release.retired_pair(pair, {"sch": str(uuid4()), "motion": pair["motion"], **pair["grant"]})

    def test_stale_ticket_refuses_pair_removal(self):
        with patch.object(release.c, "absent"), patch.object(release.c, "exists", return_value=True):
            with self.assertRaisesRegex(RuntimeError, "Stale Motion launch ticket"):
                release.clear_retired_pair()

    def test_new_and_old_native_argv_differ_by_two_epochs(self):
        for wanted, count, groups, fields in (("old", 13, release.OLD_GROUPS, 4),
                                              ("new", 15, release.NEW_GROUPS, 24)):
            evidence = {"epochs": {g: "epoch" for g in groups},
                        "validity": {str(i): "UNAVAILABLE" for i in range(fields)},
                        "producer_sequence": {str(i): 1 for i in range(fields)}}
            with patch.object(release.c, "motion_evidence", return_value=evidence) as probe:
                self.assertEqual(release.motion_evidence({}, wanted), evidence)
                probe.assert_called_once_with({}, motion_argv_size=count)


class TransactionTests(unittest.TestCase):
    def setUp(self):
        self.data = data()
        self.calls = []
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.mocks = {}
        for name in ("checkout", "other_fences", "unit_layout", "verify_files", "preserved",
                     "block", "stop", "exchange", "configure_can", "start", "finish", "refence"):
            mock = self.stack.enter_context(patch.object(release, name))
            mock.side_effect = lambda *a, _name=name, **kw: self.calls.append(_name)
            self.mocks[name] = mock
        self.mocks["preserved"].side_effect = lambda *_: {"logger": 99}
        self.mocks["start"].side_effect = lambda *_: self.calls.append("start") or {}
        self.mocks["finish"].side_effect = lambda d, w: d.update(phase="APPLIED" if w == "new" else "ROLLED_BACK")
        self.stack.enter_context(patch.object(release, "phase", side_effect=lambda d, p: d.update(phase=p)))
        self.stack.enter_context(patch.object(release.c, "exists", return_value=False))
        self.stack.enter_context(patch.object(release.c, "props", return_value={"ActiveState": "active", "MainPID": "1"}))
        self.stack.enter_context(patch.object(release.c, "owner_checks", return_value=(Mock(), lambda: self.data["baseline"]["identities"], Mock())))
        self.stack.enter_context(patch.object(release.c, "ready_peripherals"))
        self.stack.enter_context(patch.object(release.c, "remove_exact"))
        self.stack.enter_context(patch.object(release, "motion_evidence", return_value=self.data["baseline"]["motion"]))
        self.stack.enter_context(patch.object(release, "can_now", return_value=self.data["baseline"]["can0"]))

    def test_apply_stops_before_exchange_and_configures_before_start(self):
        release.apply(self.data, "approved")
        self.assertLess(self.calls.index("block"), self.calls.index("stop"))
        self.assertLess(self.calls.index("stop"), self.calls.index("exchange"))
        self.assertLess(self.calls.index("exchange"), self.calls.index("configure_can"))
        self.assertLess(self.calls.index("configure_can"), self.calls.index("start"))
        self.assertEqual(self.data["phase"], "APPLIED")

    def test_stop_failure_does_not_exchange_or_set_can(self):
        self.mocks["stop"].side_effect = RuntimeError("owner present")
        with self.assertRaisesRegex(RuntimeError, "owner present"):
            release.apply(self.data, "approved")
        self.mocks["exchange"].assert_not_called()
        self.mocks["configure_can"].assert_not_called()
        self.mocks["refence"].assert_called_once()

    def test_start_failure_refences_with_no_automatic_rollback(self):
        self.mocks["start"].side_effect = RuntimeError("start failure")
        with self.assertRaisesRegex(RuntimeError, "start failure"):
            release.apply(self.data, "approved")
        self.mocks["exchange"].assert_called_once_with(self.data, "new")
        self.mocks["refence"].assert_called_once()
        self.mocks["finish"].assert_not_called()
        self.assertEqual(self.data["phase"], "STARTING")

    def test_rollback_restores_old_before_start(self):
        self.data["phase"] = "STARTING"
        release.rollback(self.data, "approved")
        self.mocks["exchange"].assert_called_once_with(self.data, "old")
        self.mocks["configure_can"].assert_called_once_with(self.data, "old")
        self.mocks["start"].assert_called_once_with(self.data, "old", None)
        self.assertEqual(self.data["phase"], "ROLLED_BACK")

    def test_wrong_approval_is_nonmutating(self):
        with self.assertRaises(RuntimeError):
            release.apply(self.data, "wrong")
        self.mocks["block"].assert_not_called()
        self.mocks["configure_can"].assert_not_called()


if __name__ == "__main__":
    unittest.main()
