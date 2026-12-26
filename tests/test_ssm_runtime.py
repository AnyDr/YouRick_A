"""Trusted hook decisions without systemd, root or generated protobuf."""
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from deployment.core.ssm_runtime import Runtime, LaunchGrant, sch_transition, belongs_sdh, belongs_sch


def uid():
    return str(uuid4())


def dstate(grant, active=True):
    return SimpleNamespace(sdh_generation=grant.sdh_generation, principal="safety",
                           epochs=(("system.safety.monitor",grant.epoch),),active=active)


def cstate(grant, active=True):
    return SimpleNamespace(generation=grant.sch_generation,instance=grant.instance,active=active)


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        printer=patch("deployment.core.ssm_runtime.print", create=True)
        printer.start()
        self.addCleanup(printer.stop)
        self.old=LaunchGrant(*(uid() for _ in range(4)))
        self.core=Mock(ids=SimpleNamespace(sdh_uid=11,monitor_uid=12,ssm_uid=13,
                      sdh_gid=21,reader_gid=22,admin_gid=23,writer_gid=24,safety_gid=25))
        self.sch=Mock(ids=SimpleNamespace(sdh_uid=11,sch_uid=14,web_uid=15,reader_gid=22,
                    sch_gid=26,web_gid=27,admin_gid=28,safety_gid=29))
        self.ops=Mock()
        self.work=tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.core.run=Path(self.work.name)
        self.runtime=Runtime(self.core,self.sch,self.ops)
        self.ops.read_grant.return_value=vars(self.old)
        self.core.status.return_value=dstate(self.old)
        self.sch.safety_admin.return_value.status.return_value=cstate(self.old)

    def test_prepare_process_fence(self):
        self.ops.no_process.side_effect=RuntimeError("busy")
        with self.assertRaisesRegex(RuntimeError,"busy"):
            self.runtime.prepare()
        self.core.status.assert_not_called()
        self.sch.safety_admin.assert_not_called()
        self.ops.write_grant.assert_not_called()

    def test_prepare_rotation_before_launch(self):
        next_grant=LaunchGrant(self.old.sdh_generation,uid(),self.old.sch_generation,uid())
        self.ops.retire.return_value=dstate(self.old,False)
        self.ops.activate.return_value=SimpleNamespace(generation=next_grant.sdh_generation,
                                    epochs=(("system.safety.monitor",next_grant.epoch),))
        c=self.sch.safety_admin.return_value
        c.retire.return_value=cstate(self.old,False)
        c.activate.return_value=cstate(next_grant)
        self.runtime.prepare()
        self.ops.write_grant.assert_called_once_with(self.runtime.path,25,vars(next_grant))
        self.ops.retire.assert_called_once()
        c.retire.assert_called_once()

    def test_partial_activation_does_not_save_grant(self):
        self.ops.retire.return_value=dstate(self.old,False)
        self.ops.activate.return_value=SimpleNamespace(generation=self.old.sdh_generation,
                            epochs=(("system.safety.monitor",uid()),))
        c=self.sch.safety_admin.return_value
        c.retire.return_value=cstate(self.old,False)
        c.activate.side_effect=TimeoutError
        c.status.return_value=cstate(self.old)
        with self.assertRaises(RuntimeError):
            self.runtime.prepare()
        self.ops.write_grant.assert_not_called()
        c.activate.assert_called_once()

    def test_retire_only_matching_grants(self):
        self.runtime.path.touch()
        self.sch.safety_admin.return_value.retire.return_value=cstate(self.old,False)
        self.runtime.stopped()
        self.ops.retire.assert_called_once()
        self.sch.safety_admin.return_value.retire.assert_called_once()
        self.assertFalse(self.runtime.path.exists())

    def test_old_stop_cannot_retire_replacement(self):
        self.runtime.path.touch()
        other=LaunchGrant(*(uid() for _ in range(4)))
        self.core.status.return_value=dstate(other)
        self.sch.safety_admin.return_value.status.return_value=cstate(other)
        with self.assertRaisesRegex(RuntimeError,"replacement grant"):
            self.runtime.stopped()
        self.ops.retire.assert_not_called()
        self.sch.safety_admin.return_value.retire.assert_not_called()
        self.assertTrue(self.runtime.path.exists())

    def test_one_hub_unavailable_other_retired(self):
        self.core.status.side_effect=RuntimeError("SDH lost")
        self.sch.safety_admin.return_value.retire.return_value=cstate(self.old,False)
        self.runtime.stopped()
        self.ops.retire.assert_not_called()
        self.sch.safety_admin.return_value.retire.assert_called_once()

    def test_shared_capability_overlap_refused(self):
        self.sch.ids.safety_gid=self.core.ids.writer_gid
        with self.assertRaisesRegex(RuntimeError,"Overlapping"):
            Runtime(self.core,self.sch,self.ops)

    def test_grant_parse_and_generation_fences(self):
        self.assertEqual(LaunchGrant.parse(vars(self.old)),self.old)
        with self.assertRaises(RuntimeError):
            LaunchGrant.parse({**vars(self.old),"extra":uid()})
        self.assertTrue(belongs_sdh(dstate(self.old),self.old))
        self.assertTrue(belongs_sch(cstate(self.old),self.old))
        self.assertFalse(belongs_sdh(dstate(LaunchGrant(uid(),self.old.epoch,self.old.sch_generation,self.old.instance)),self.old))

    def test_lost_sch_ack_status_only(self):
        c=Mock()
        before=cstate(self.old,False)
        new=LaunchGrant(self.old.sdh_generation,self.old.epoch,self.old.sch_generation,uid())
        c.activate.side_effect=TimeoutError
        c.status.return_value=cstate(new)
        self.assertEqual(sch_transition(c,before,"activate"),cstate(new))
        c.activate.assert_called_once_with(before)
        c.status.assert_called_once_with(before.generation)


if __name__=="__main__":
    unittest.main()
