"""Test lifecycle decisions without root, systemd, hardware or generated wire."""
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from deployment.core.core_runtime import Grant, PRODUCERS, Runtime, activate, no_process, retire


def state(active, generation=None, epochs=None):
    return SimpleNamespace(principal="system", active=active,
                           sdh_generation=generation or str(uuid4()),
                           epochs=epochs or tuple((p, str(uuid4())) for p in PRODUCERS))


class TransitionTests(unittest.TestCase):
    def setUp(self):
        self.old = state(True)
        self.inactive = state(False, self.old.sdh_generation, self.old.epochs)
        self.new = state(True, self.old.sdh_generation)
        self.client = Mock()

    def test_retire_ack(self):
        self.client.lost.return_value = self.inactive
        self.assertIs(retire(self.client, self.old), self.inactive)
        self.client.lost.assert_called_once_with(self.old)
        self.client.status.assert_not_called()

    def test_retire_lost_ack_status_only(self):
        self.client.lost.side_effect = TimeoutError
        self.client.status.return_value = self.inactive
        self.assertIs(retire(self.client, self.old), self.inactive)
        self.client.lost.assert_called_once_with(self.old)
        self.client.status.assert_called_once_with("system")

    def test_retire_unknown_or_still_active_refused(self):
        for result in (self.old, state(False), state(False, self.old.sdh_generation)):
            with self.subTest(result=result):
                self.client.reset_mock()
                self.client.lost.side_effect = TimeoutError
                self.client.status.return_value = result
                with self.assertRaisesRegex(RuntimeError, "Retirement unconfirmed"):
                    retire(self.client, self.old)
                self.client.lost.assert_called_once()

    def test_activation_ack(self):
        self.client.activate.return_value = self.new
        self.assertEqual(activate(self.client, self.inactive), Grant.from_state(self.new))
        self.client.activate.assert_called_once_with(self.inactive)
        self.client.status.assert_not_called()

    def test_activation_lost_ack_status_only(self):
        self.client.activate.side_effect = TimeoutError
        self.client.status.return_value = self.new
        self.assertEqual(activate(self.client, self.inactive), Grant.from_state(self.new))
        self.client.activate.assert_called_once_with(self.inactive)
        self.client.status.assert_called_once_with("system")

    def test_activation_refuses_old_partial_changed_generation(self):
        partial = (self.old.epochs[0], *self.new.epochs[1:])
        for result in (self.inactive, self.old, state(True),
                       state(True, self.old.sdh_generation, partial)):
            with self.subTest(result=result):
                self.client.reset_mock()
                self.client.activate.side_effect = TimeoutError
                self.client.status.return_value = result
                with self.assertRaisesRegex(RuntimeError, "Activation unconfirmed"):
                    activate(self.client, self.inactive)
                self.client.activate.assert_called_once()

    def test_active_cannot_activate_inactive_cannot_retire(self):
        with self.assertRaisesRegex(RuntimeError, "Previous producer epoch"):
            activate(self.client, self.old)
        with self.assertRaisesRegex(RuntimeError, "Cannot retire inactive"):
            retire(self.client, self.inactive)
        self.assertEqual(self.client.mock_calls, [])

    def test_grant_rejects_missing_or_duplicate_groups(self):
        for epochs in (self.old.epochs[:-1], (*self.old.epochs, self.old.epochs[0])):
            with self.assertRaisesRegex(RuntimeError, "Unexpected producer group"):
                Grant.from_state(state(True, epochs=epochs))


class ProcessFenceTests(unittest.TestCase):
    def test_all_uid_slots_and_missing_uid(self):
        with tempfile.TemporaryDirectory() as parent:
            proc = Path(parent)
            pid = proc / "123"
            pid.mkdir()
            status = pid / "status"
            status.write_bytes(b"Uid:\t200\t200\t200\t200\n")
            no_process(201, proc)
            for i in range(4):
                uids = [200] * 4
                uids[i] = 201
                status.write_text("Uid:\t" + "\t".join(map(str, uids)) + "\n")
                with self.assertRaisesRegex(RuntimeError, "Previous Monitor identity"):
                    no_process(201, proc)
            status.write_text("Name: unknown\n")
            with self.assertRaisesRegex(RuntimeError, "Cannot verify"):
                no_process(201, proc)

    def test_prepare_does_not_mutate_with_previous_process(self):
        runtime = Mock(ids=SimpleNamespace(monitor_uid=201))
        with patch("deployment.core.core_runtime.no_process", side_effect=RuntimeError("busy")):
            with self.assertRaisesRegex(RuntimeError, "busy"):
                Runtime.monitor_prepare(runtime)
        runtime.status.assert_not_called()
        runtime.admin.assert_not_called()
        runtime.save_grant.assert_not_called()

    def test_stopped_old_grant_cannot_retire_new_active(self):
        runtime = Mock(ids=SimpleNamespace(monitor_uid=201))
        runtime.load_grant.return_value = Grant.from_state(state(True))
        runtime.status.return_value = state(True)
        with patch("deployment.core.core_runtime.no_process"):
            with self.assertRaisesRegex(RuntimeError, "retirement unconfirmed"):
                Runtime.monitor_stopped(runtime)
        runtime.admin.assert_not_called()
        runtime.grant_path.unlink.assert_not_called()


if __name__ == "__main__":
    unittest.main()
