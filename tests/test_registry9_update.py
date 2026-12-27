"""Registry 9 deployment and diagnostic gate tests; no root or hardware."""
from contextlib import ExitStack
import json
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch, Mock

from deployment.core import update_registry9 as u


class Registry9UpdateTests(TestCase):
    def test_inventory(self):
        entries=u.specs(Path("/candidate"))
        self.assertEqual(len(entries),22)
        self.assertEqual(set(u.NEW),{u.CORE/"storage",u.CORE/"vision",
                         u.CORE/"peripheral_runtime.py",u.CORE/"libraries/sdh/producer.py",
                         u.CORE/"generated/storage_service_v1_pb2.py",
                         u.UNITS/u.STORAGE,u.UNITS/u.VISION})
        self.assertNotIn(u.CMD/"bin/yorik_sch",entries)
        self.assertNotIn(u.CMD/"generated/sch_command_v1_pb2.py",entries)
        self.assertNotIn(u.ENV,entries)
        self.assertNotIn(u.JOURNAL/"state.json",entries)
        self.assertNotIn(u.DATA,entries)
        self.assertNotIn(u.SPOOL,entries)
        self.assertEqual(set(u.STOP_ORDER),set(u.ALL))
        self.assertEqual(len(u.gate_paths()),8)

    def test_policy_exact_old_ids(self):
        new=(u.ROOT/"contracts/data_registry.json").read_bytes()
        doc=json.loads(new)
        old={**doc,"registry_revision":8,"parameters":[r for r in doc["parameters"] if r["id"] not in u.NEW_IDS]}
        raw=(json.dumps(old,ensure_ascii=False,indent=2)+"\n").encode()
        u.policy_transition(raw,new)
        doc["parameters"][0]["owner"]="bad"
        modified=(json.dumps(doc,ensure_ascii=False,indent=2)+"\n").encode()
        with patch.object(u,"NEW_REGISTRY",u.blob(modified)),self.assertRaisesRegex(RuntimeError,"Existing Data IDs changed"):
            u.policy_transition(raw,modified)

    def test_staged_packages_exclude_bench_tools_and_docs(self):
        entries=u.specs(Path("/candidate"))
        with tempfile.TemporaryDirectory() as work:
            for package in ("storage","vision"):
                path=u.CORE/package
                source,mode=entries[path]
                target=Path(work)/package
                u.copy_release(path,source,mode,target)
                files={str(f.relative_to(target)) for f in target.rglob("*") if f.is_file()}
                expected=set(u.STORAGE_FILES if package=="storage" else u.VISION_FILES)
                self.assertEqual(files,expected)

    def test_no_incomplete_release_fence(self):
        with patch.object(u,"block_start") as fence:
            with self.assertRaisesRegex(RuntimeError,"Incomplete staged"):
                u.exchange_release(u.specs(Path("/build")),{},{},"device","uuid","camera")
            fence.assert_not_called()

    def test_new_path_not_overwritten(self):
        with tempfile.TemporaryDirectory() as work:
            p=Path(work)/"data"
            p.mkdir()
            with patch.object(u,"NEW",{p}),patch.object(u,"trusted"):
                with self.assertRaisesRegex(RuntimeError,"Unexpected new installation entry"):
                    u.observe({p:(p,None)},initial=True)

    def test_failed_scope_restores_stopped_service(self):
        before={"generation":"a","active":{"storage":True,"vision":True},
                "records":{"storage.service.status":{"epoch":"s"},"camera.cam01.status":{"epoch":"v"}}}
        with patch.object(u,"idle_network"),patch.object(u,"wait_state",side_effect=[before,RuntimeError("test fault")]), \
             patch.object(u,"operational",return_value={}),patch.object(u,"properties",return_value={}), \
             patch.object(u,"preserved",return_value={}),patch.object(u,"preview_probe",return_value={}), \
             patch.object(u,"observe",return_value={}),patch.object(u,"ctl") as ctl:
            with self.assertRaisesRegex(RuntimeError,"test fault"):
                u.accept_live()
            self.assertEqual([x.args for x in ctl.call_args_list],[("stop",u.STORAGE),("start",u.STORAGE)])

    def test_failed_volume_checkpoint_before_stop(self):
        entries=u.specs(Path("/build"))
        staged={p:(p,"hash") for p in entries}
        with patch.object(u,"block_start",return_value=[]),patch.object(u,"ctl"),patch.object(u,"stopped"), \
             patch.object(u,"observe",return_value={}),patch.object(u,"preserved",return_value={}), \
             patch.object(u,"local_preflight",side_effect=RuntimeError("wrong volume")), \
             patch.object(u.os,"replace") as replace,patch.object(u,"exchange") as exchange:
            with self.assertRaisesRegex(RuntimeError,"wrong volume"):
                u.exchange_release(entries,{"installed":{},"preserved":{}},staged,"device","uuid","camera")
            replace.assert_not_called()
            exchange.assert_not_called()
