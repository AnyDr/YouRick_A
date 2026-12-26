from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import Mock
from uuid import uuid4

from deployment.core.logic_runtime import Runtime, LaunchGrant, PRODUCER

def uid():
    return str(uuid4())

class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.core=Mock(ids=SimpleNamespace(sdh_uid=11,monitor_uid=12,ssm_uid=13,logic_uid=16,
            sdh_gid=21,reader_gid=22,admin_gid=23,writer_gid=24,safety_gid=25,logic_gid=30))
        self.sch=Mock(ids=SimpleNamespace(sdh_uid=11,sch_uid=14,web_uid=15,reader_gid=22,
            sch_gid=26,web_gid=27,admin_gid=28,safety_gid=29,logic_gid=31))
        self.ops=Mock()
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.core.run=Path(folder.name)
        self.runtime=Runtime(self.core,self.sch,self.ops)
        self.old=LaunchGrant(*(uid() for _ in range(4)))
        self.ops.read_grant.return_value=vars(self.old)
        self.core.status.return_value=self.ds(self.old)
        self.sch.logic_admin.return_value.status.return_value=self.cs(self.old)

    def ds(self,g,active=True):
        return SimpleNamespace(sdh_generation=g.sdh_generation,epochs=((PRODUCER,g.epoch),),
            principal="logic",active=active)

    def cs(self,g,active=True):
        return SimpleNamespace(generation=g.sch_generation,instance=g.instance,active=active,ready=False)

    def test_prepare_process_fence(self):
        self.ops.no_process.side_effect=RuntimeError("busy")
        with self.assertRaises(RuntimeError):
            self.runtime.prepare()
        self.core.status.assert_not_called()
        self.ops.write_grant.assert_not_called()

    def test_new_epochs_and_instance(self):
        g=LaunchGrant(self.old.sdh_generation,uid(),self.old.sch_generation,uid())
        self.ops.retire.return_value=self.ds(self.old,False)
        self.ops.activate.return_value=SimpleNamespace(generation=g.sdh_generation,epochs=((PRODUCER,g.epoch),))
        c=self.sch.logic_admin.return_value
        c.retire.return_value=self.cs(self.old,False)
        c.activate.return_value=self.cs(g)
        self.runtime.prepare()
        self.ops.write_grant.assert_called_once_with(self.runtime.path,30,vars(g))

    def test_stop_does_not_retire_replacement(self):
        other=LaunchGrant(*(uid() for _ in range(4)))
        self.core.status.return_value=self.ds(other)
        self.sch.logic_admin.return_value.status.return_value=self.cs(other)
        with self.assertRaisesRegex(RuntimeError,"replacement grant"):
            self.runtime.stopped()
        self.ops.retire.assert_not_called()
        self.sch.logic_admin.return_value.retire.assert_not_called()

    def test_cross_hub_capability_overlap_refused(self):
        self.sch.ids.logic_gid=self.core.ids.logic_gid
        with self.assertRaisesRegex(RuntimeError,"Overlapping"):
            Runtime(self.core,self.sch,self.ops)
