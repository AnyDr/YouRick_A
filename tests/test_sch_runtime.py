"""Lifecycle hook unit tests; no root, systemd, hardware or generated wire required."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import os
import sys
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from deployment.sch.runtime import Identities, Runtime, no_process, transition


def state(active=False, generation=None, instance=None, fault=False):
    return SimpleNamespace(active=active, generation=generation or str(uuid4()),
                           instance=instance if instance is not None else (str(uuid4()) if active else ""),
                           fault=fault)


class TransitionTests(unittest.TestCase):
    def setUp(self):
        self.client = Mock()

    def test_activation_confirmed(self):
        old = state()
        new = state(True, old.generation)
        self.client.activate.return_value = new
        self.assertIs(transition(self.client, old, "activate"), new)
        self.client.status.assert_not_called()

    def test_lost_activation_ack_status_only(self):
        old = state()
        new = state(True, old.generation)
        self.client.activate.side_effect = TimeoutError
        self.client.status.return_value = new
        self.assertIs(transition(self.client, old, "activate"), new)
        self.client.activate.assert_called_once_with(old)
        self.client.status.assert_called_once_with(old.generation)

    def test_activation_rejects_old_faulted_or_changed(self):
        old = state(False, instance=str(uuid4()))
        for candidate in (state(True, old.generation, old.instance),
                          state(True, old.generation, fault=True), state(True), old):
            self.client.activate.return_value = candidate
            with self.assertRaises(RuntimeError):
                transition(self.client, old, "activate")

    def test_lost_retirement_ack_status_only(self):
        old = state(True)
        new = state(False, old.generation, old.instance)
        self.client.retire.side_effect = TimeoutError
        self.client.status.return_value = new
        self.assertIs(transition(self.client, old, "retire"), new)
        self.client.retire.assert_called_once_with(old)
        self.client.status.assert_called_once_with(old.generation)

    def test_retirement_unconfirmed(self):
        old = state(True)
        self.client.retire.return_value = old
        with self.assertRaises(RuntimeError):
            transition(self.client, old, "retire")

    def test_no_mutation_for_wrong_previous_state(self):
        with self.assertRaises(RuntimeError):
            transition(self.client, state(True), "activate")
        with self.assertRaises(RuntimeError):
            transition(self.client, state(), "retire")
        self.client.activate.assert_not_called()
        self.client.retire.assert_not_called()


class MotionGrantTests(unittest.TestCase):
    def test_legacy_and_explicit_control_ticket(self):
        runtime = Runtime(Identities(11,12,13,14,15,16,17,18,19,20))
        ticket = dict(sch=str(uuid4()), motion=str(uuid4()), uid=31, gid=32)
        with patch("deployment.sch.runtime.pwd.getpwnam", return_value=SimpleNamespace(pw_uid=31)), \
             patch("deployment.sch.runtime.grp.getgrnam", return_value=SimpleNamespace(gr_gid=32)), \
             patch.object(runtime, "read") as read:
            for body in (ticket, dict(ticket, mode="CONTROL")):
                read.return_value = body
                self.assertEqual(runtime.motion_grant(), body)
            for body in (dict(ticket, mode="control"), dict(ticket, mode=None),
                         dict(ticket, mode="CONTROL", unknown=1), dict(ticket, uid=11)):
                read.return_value = body
                with self.assertRaises(RuntimeError):
                    runtime.motion_grant()


class ProcessFenceTests(unittest.TestCase):
    def test_every_uid_slot_and_missing_uid(self):
        with TemporaryDirectory() as root:
            proc = Path(root)
            (proc/"123").mkdir()
            status = proc/"123/status"
            for i in range(4):
                values = [1]*4
                values[i] = 77
                status.write_text("Uid: "+" ".join(map(str, values)))
                with self.assertRaises(RuntimeError):
                    no_process(77, proc)
            status.write_text("Name: test")
            with self.assertRaises(RuntimeError):
                no_process(77, proc)
            status.write_text("Uid: 1 1 1 1")
            no_process(77, proc)

    def test_prepare_does_not_mutate_if_process_exists(self):
        runtime = Runtime(Identities(11,12,13,14,15,16,17,18))
        with patch.object(runtime, "root"), patch("deployment.sch.runtime.no_process", side_effect=RuntimeError), \
             patch.object(runtime, "status") as status, patch.object(runtime, "write") as write:
            with self.assertRaises(RuntimeError):
                runtime.web_prepare()
            status.assert_not_called()
            write.assert_not_called()

    def test_stop_cannot_retire_different_active_grant(self):
        runtime = Runtime(Identities(11,12,13,14,15,16,17,18))
        new = state(True)
        old = dict(generation=new.generation, instance=str(uuid4()))
        with patch.object(runtime, "root"), patch("deployment.sch.runtime.no_process"), \
             patch.object(runtime, "status", return_value=new), patch.object(runtime, "grant", return_value=old), \
             patch.object(runtime, "admin") as admin:
            with self.assertRaises(RuntimeError):
                runtime.web_stopped()
            admin.assert_not_called()



class WebLoggerGrantTests(unittest.TestCase):
    def test_writer_is_added_to_exact_credentials_and_sanitized_environment(self):
        from deployment.sch import runtime
        service = Runtime(SimpleNamespace(web_uid=20, web_gid=21, reader_gid=22,
                                          sch_uid=23, sdh_uid=24))
        service.actor = Mock()
        service.grant = Mock(return_value={"generation": "G", "instance": "I"})
        group = {"yorik-vision-preview": 25, "yorik-storage-media": 26,
                 "yorik-logger-read": 27, "yorik-logger-web": 28}
        def run(read, write):
            return patch.dict(os.environ, {"YORIK_LOGGER_READ_ENABLED": read,
                "YORIK_LOGGER_WEB_ENABLED": write,
                "CREDENTIALS_DIRECTORY": str(runtime.SERVICE_CREDENTIALS)}, clear=True)
        main = Mock()
        with patch.object(runtime.grp, "getgrnam", side_effect=lambda n: SimpleNamespace(gr_gid=group[n])), \
             patch.object(runtime.pwd, "getpwnam", return_value=SimpleNamespace(pw_uid=42)), \
             patch.object(runtime.Endpoint, "parse", return_value=SimpleNamespace(
                 host="192.168.1.2", origin="https://192.168.1.2:8000", network="192.168.1.0/24")), \
             patch.object(Path, "is_file", return_value=True), patch("os.access", return_value=True), \
             patch.dict(sys.modules, {"app.serve": SimpleNamespace(main=main)}), \
             patch.object(sys, "path", list(sys.path)), patch.object(sys, "argv", list(sys.argv)):
            with run("1", "1"):
                service.web()
                service.actor.assert_called_with(20, 21, {21, 22, 25, 26, 27, 28})
                self.assertEqual(os.environ["YORIK_LOGGER_WEB_ENABLED"], "1")
            with run("1", "0"):
                service.web()
                service.actor.assert_called_with(20, 21, {21, 22, 25, 26, 27})
                self.assertNotIn("YORIK_LOGGER_WEB_ENABLED", os.environ)
            with run("0", "1"):
                with self.assertRaises(RuntimeError):
                    service.web()
            self.assertEqual(main.call_count, 2)

if __name__ == "__main__":
    unittest.main()
