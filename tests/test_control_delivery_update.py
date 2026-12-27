"""Nonprivileged checks for the fixed, fail-closed D.3 release exchange."""
from contextlib import ExitStack
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from deployment.core import update_control_delivery as update


class ControlDeliveryUpdateTests(unittest.TestCase):
    def test_exact_inventory(self):
        a,b = Path("/native"),Path("/web")
        self.assertEqual(update.specs(a,b),{
            update.NATIVE:(a/"sch/yorik_sch",0o755),
            update.RUNTIME:(update.ROOT/"deployment/sch/runtime.py",0o644),
            update.CLIENT:(update.ROOT/"libraries/sch/client.py",0o644),
            update.BINDING:(b/"py/sch_command_v1_pb2.py",0o644),
            update.APP:(update.ROOT/"web/backend/app",None),
            update.DIST:(b/"dist",None)})
        self.assertEqual(update.AFFECTED,(update.WEB,update.LOGIC,update.SSM,update.SCH))
        self.assertFalse(set(update.AFFECTED)&{update.SDH,update.MON})

    def test_build_paths_and_binding_parity(self):
        with tempfile.TemporaryDirectory() as work:
            a = Path(work)/"yorik-r02g2d1.sLZxLW"
            b = Path(work)/"yorik-r02g2d2.QmwTPQ"
            entries = update.specs(a,b)
            (a/"sch").mkdir(parents=True)
            (a/"sch/CMakeCache.txt").write_text(
                "CMAKE_HOME_DIRECTORY:INTERNAL="+str(update.ROOT/"core/sch"))
            binary = entries[update.NATIVE][0]
            binary.write_bytes(b"binary")
            binary.chmod(0o755)
            for root in (a,b):
                (root/"py").mkdir(parents=True)
                (root/"py"/update.BINDING.name).write_bytes(b"generated")
            dist = b/"dist"
            (dist/"assets").mkdir(parents=True)
            names = ("index-CQOP75WJ.js","index-gQKd_cni.css","test-camera-Bf1HH6Wv.svg")
            (dist/"index.html").write_text(" ".join(names))
            for name in names:
                (dist/"assets"/name).write_text("asset")
            def generate(*args):
                out = next(v.split("=",1)[1] for v in args if v.startswith("--python_out="))
                (Path(out)/update.BINDING.name).write_bytes(b"generated")
            with patch.object(update,"command",side_effect=generate):
                update.build_checks(a,b,entries)
                entries[update.BINDING][0].write_bytes(b"wrong")
                with self.assertRaisesRegex(RuntimeError,"generated binding differs"):
                    update.build_checks(a,b,entries)
                entries[update.BINDING][0].write_bytes(b"generated")
                (dist/"assets"/names[0]).unlink()
                with self.assertRaisesRegex(RuntimeError,"Unexpected production bundle"):
                    update.build_checks(a,b,entries)
                with self.assertRaisesRegex(RuntimeError,"accepted D.1/D.2"):
                    update.build_checks(a,b.with_name("wrong"),entries)

    def test_baseline_mismatch_stops_before_mutation(self):
        with patch.object(update,"inspect",return_value={"wrong":1}), \
             patch.object(update,"stage_all") as stage, patch.object(update,"ctl") as ctl, \
             patch.object(update.os,"umask"):
            with self.assertRaisesRegex(RuntimeError,"baseline mismatch"):
                update.apply(Path("/native"),Path("/web"),{},{"old":2})
            stage.assert_not_called()
            ctl.assert_not_called()

    def test_staged_digest_mismatch_never_replaces(self):
        with tempfile.TemporaryDirectory() as work:
            dest = Path(work)/"installed"
            source = Path(work)/"source"
            source.write_bytes(b"new")
            with ExitStack() as stack, patch.object(update,"trusted"), \
                 patch.object(update,"digest",side_effect=lambda p,owner:update.blob(p.read_bytes())):
                with self.assertRaisesRegex(RuntimeError,"Staged artifact differs"):
                    update.stage_all({dest:(source,0o644)},{str(dest):"wrong"},stack)
            self.assertFalse(dest.exists())

    def test_fence_only_four_and_keep_preexisting_empty_dir(self):
        with tempfile.TemporaryDirectory() as work:
            units = Path(work)
            marker = units/".maintenance"
            existing = units/(update.WEB+".d")
            existing.mkdir()
            with patch.object(update,"UNITS",units), patch.object(update,"MARK",marker), \
                 patch.object(update,"trusted"), patch.object(update,"ctl"), \
                 patch.object(update,"properties",side_effect=lambda unit,prop:
                              {"DropInPaths":str(units/(unit+".d")/update.GATE)}):
                created = update.block_start()
                self.assertEqual(len(created),3)
                for path in update.gate_paths():
                    self.assertIn("ConditionPathExists=!"+str(marker),path.read_text())
                self.assertFalse((units/(update.SDH+".d")).exists())
                self.assertFalse((units/(update.MON+".d")).exists())
                update.unblock_start(created)
                self.assertTrue(existing.is_dir())
                self.assertFalse(marker.exists())
                self.assertFalse(any(path.exists() for path in update.gate_paths()))

    def test_incomplete_stage_never_fences(self):
        with patch.object(update,"block_start") as fence:
            with self.assertRaisesRegex(RuntimeError,"Incomplete staged"):
                update.exchange_release(update.specs(Path("/a"),Path("/b")),{}, {})
            fence.assert_not_called()

    def exchange_scenario(self,failure=False):
        entries = update.specs(Path("/a"),Path("/b"))
        staged = {path:source for path,(source,_) in entries.items()}
        expected = {"installed":{"old":1},"preserved":{"units":{}},
                    "candidate":{str(p):"new" for p in entries},"identities":{}}
        log = []
        def verify(*_):
            log.append("verified")
            if failure:
                raise RuntimeError("verification failed")
        with patch.object(update,"block_start",side_effect=lambda:log.append("fence") or []), \
             patch.object(update,"ctl",side_effect=lambda *args:log.append(args)), \
             patch.object(update,"stopped"), \
             patch.object(update,"observe",return_value=expected["installed"]), \
             patch.object(update,"preserved",return_value=expected["preserved"]), \
             patch.object(update.os,"replace") as replace, patch.object(update,"exchange") as exchange, \
             patch.object(update,"sync_parent"), patch.object(update,"digest",return_value="new"), \
             patch.object(update,"verify_release",side_effect=verify), \
             patch.object(update,"unblock_start",side_effect=lambda *_:log.append("unfence")), \
             patch.object(update,"properties",return_value={"ActiveState":"active","MainPID":"1","DropInPaths":""}), \
             patch.object(update,"command",side_effect=lambda *args:log.append(("layout",Path(args[-2]).name))), \
             patch.object(update,"operational",return_value={}), \
             patch.object(update,"fresh",side_effect=lambda *_:log.append("fresh")), \
             patch.object(update,"notice_socket",side_effect=lambda:log.append("socket")):
            if failure:
                with self.assertRaisesRegex(RuntimeError,"verification failed"):
                    update.exchange_release(entries,expected,staged)
            else:
                update.exchange_release(entries,expected,staged)
            self.assertEqual(replace.call_count,4)
            self.assertEqual(exchange.call_count,2)
        return log

    def test_verification_failure_never_unfences_or_starts(self):
        self.assertEqual(self.exchange_scenario(True),
            ["fence",("stop",*update.AFFECTED[:-1]),("stop",update.SCH),"verified"])

    def test_successful_start_after_complete_verification_and_layout(self):
        self.assertEqual(self.exchange_scenario(),
            ["fence",("stop",*update.AFFECTED[:-1]),("stop",update.SCH),"verified",
             ("layout","ssm_runtime.py"),("layout","logic_runtime.py"),"unfence",
             ("start",update.SCH,update.SSM,update.LOGIC,update.WEB),"verified","fresh","socket"])

    def test_fresh_generations_and_preserved_monitor(self):
        before = {"monitor":{"generation":"sdh","epochs":{"profile":"1"}},
                  "sch":{"generation":"old","instance":"old"},
                  "ssm":{"instance":"old","epoch":"old"},"logic":{"instance":"old","epoch":"old"}}
        after = {**before,"sch":{"generation":"new","instance":"new"},
                 "ssm":{"instance":"new","epoch":"new"},"logic":{"instance":"new","epoch":"new"}}
        update.fresh(before,after)
        with self.assertRaisesRegex(RuntimeError,"SDH/Monitor generation changed"):
            update.fresh(before,{**after,"monitor":{}})
        for key in ("sch","ssm","logic"):
            with self.assertRaisesRegex(RuntimeError,"Missing fresh generation"):
                update.fresh(before,{**after,key:before[key]})


if __name__ == "__main__":
    unittest.main()
