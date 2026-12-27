"""Nonprivileged coverage of the approved fixed inventory and cutover fences."""
from contextlib import ExitStack
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from deployment.core import update_registry8 as update


class Registry8UpdateTests(unittest.TestCase):
    def test_exact_inventory(self):
        b = Path("/candidate")
        self.assertEqual(update.specs(b), {
            update.CORE/"core_runtime.py": (update.HERE/"core_runtime.py", 0o644),
            update.CORE/"bin/yorik_sdh": (b/"monitor/sdh/yorik_sdh", 0o755),
            update.CORE/"bin/yorik_system_monitor": (b/"monitor/yorik_system_monitor", 0o755),
            update.CORE/"bin/yorik_ssm": (b/"ssm/yorik_ssm", 0o755),
            update.CORE/"bin/yorik_robot_logic": (b/"logic/robot_logic_probe", 0o755),
            update.CMD/"web/backend/app": (update.ROOT/"web/backend/app", None),
            update.CMD/"web/frontend/dist": (b/"dist", None),
            **{p:(update.ROOT/"contracts/data_registry.json", 0o644) for p in update.REGISTRIES},
        })
        self.assertEqual(set(update.STOP_ORDER), set(update.ALL))

    def test_exact_policy_and_no_other_change(self):
        new = json.loads((update.ROOT/"contracts/data_registry.json").read_bytes())
        if new["registry_revision"] == 9:
            new["registry_revision"] = 8
            additions = {*(f"camera.cam{i:02}.status" for i in range(1,6)),
                         "storage.service.status", "storage.service.capacity"}
            new["parameters"] = [row for row in new["parameters"] if row["id"] not in additions]
            self.assertEqual(update.blob((json.dumps(new, ensure_ascii=False, indent=2)+"\n").encode()),
                             update.NEW_REGISTRY)
        old = json.loads(json.dumps(new))
        old["registry_revision"] = 7
        for e in old["parameters"]:
            if e["id"] in update.DISCRETE:
                e.update(update_policy="PERIODIC", update_interval_ms=1000)
        a, b = [json.dumps(v).encode() for v in (old,new)]
        with patch.object(update, "OLD_REGISTRY", update.blob(a)), \
             patch.object(update, "NEW_REGISTRY", update.blob(b)):
            update.policy_transition(a,b)
        new["parameters"][0]["owner"] = "wrong"
        b = json.dumps(new).encode()
        with patch.object(update, "OLD_REGISTRY", update.blob(a)), \
             patch.object(update, "NEW_REGISTRY", update.blob(b)):
            with self.assertRaisesRegex(RuntimeError, "Unexpected Registry"):
                update.policy_transition(a,b)

    def test_build_paths_and_accepted_frontend(self):
        with tempfile.TemporaryDirectory() as work:
            build = Path(work)/"build"
            for folder, source in (("monitor","system_monitor"),("ssm","ssm"),("logic","robot_logic")):
                (build/folder).mkdir(parents=True)
                (build/folder/"CMakeCache.txt").write_text(
                    "CMAKE_HOME_DIRECTORY:INTERNAL="+str(update.ROOT/"core"/source)+"\n")
            entries = update.specs(build)
            for path, (source, mode) in entries.items():
                if mode == 0o755:
                    source.parent.mkdir(parents=True,exist_ok=True)
                    source.write_bytes(b"binary")
                    source.chmod(mode)
            dist = build/"dist"
            (dist/"assets").mkdir(parents=True)
            names = ("index-dfMLC0Hq.js","index-gQKd_cni.css")
            (dist/"index.html").write_text(" ".join(names))
            for name in names:
                (dist/"assets"/name).write_text("asset")
            registry = Path(work)/"old.json"
            registry.write_bytes(b"old")
            # This is a historical deployment fixture. The real installer
            # keeps its pinned Registry 8 runtime hash; use a disposable
            # candidate here to exercise exact-digest and build-path checks.
            runtime = build/"core_runtime.py"
            runtime.write_bytes(b"historical runtime fixture")
            entries[update.CORE/"core_runtime.py"] = (runtime,0o644)
            with patch.object(update, "REGISTRIES", (registry,)), \
                 patch.object(update, "policy_transition"), \
                 patch.object(update, "NEW_RUNTIME", update.blob(runtime.read_bytes())):
                entries[registry] = (update.ROOT/"contracts/data_registry.json",0o644)
                update.build_checks(build,entries)
                runtime.write_bytes(b"wrong runtime")
                with self.assertRaisesRegex(RuntimeError, "Candidate Core runtime differs"):
                    update.build_checks(build,entries)
                runtime.write_bytes(b"historical runtime fixture")
                (dist/"assets"/names[0]).unlink()
                with self.assertRaisesRegex(RuntimeError, "Not the accepted"):
                    update.build_checks(build,entries)
                (dist/"assets"/names[0]).write_text("asset")
                (build/"logic/CMakeCache.txt").write_text("CMAKE_HOME_DIRECTORY:INTERNAL=/wrong")
                with self.assertRaisesRegex(RuntimeError, "Build source differs"):
                    update.build_checks(build,entries)

    def test_baseline_mismatch_stops_before_mutation(self):
        with patch.object(update, "inspect", return_value={"wrong":1}), \
             patch.object(update, "stage_all") as stage, patch.object(update, "ctl") as ctl, \
             patch.object(update.os, "umask"):
            with self.assertRaisesRegex(RuntimeError, "baseline mismatch"):
                update.apply(Path("/candidate"), {}, {"old":2})
            stage.assert_not_called()
            ctl.assert_not_called()

    def test_staged_digest_mismatch_never_replaces(self):
        with tempfile.TemporaryDirectory() as work:
            dest = Path(work)/"installed"
            source = Path(work)/"source"
            source.write_bytes(b"new")
            with ExitStack() as stack, patch.object(update, "trusted"), \
                 patch.object(update, "digest", side_effect=lambda p, owner: update.blob(p.read_bytes())):
                with self.assertRaisesRegex(RuntimeError, "Staged artifact differs"):
                    update.stage_all({dest:(source,0o644)}, {str(dest):"wrong"}, stack)
            self.assertFalse(dest.exists())

    def test_fence_all_six_and_keep_preexisting_empty_dir(self):
        with tempfile.TemporaryDirectory() as work:
            units = Path(work)
            marker = units/".maintenance"
            existing = units/(update.WEB+".d")
            existing.mkdir()
            with patch.object(update, "UNITS", units), patch.object(update, "MARK", marker), \
                 patch.object(update, "trusted"), patch.object(update, "ctl"), \
                 patch.object(update, "properties", side_effect=lambda unit, prop:
                              {"DropInPaths":str(units/(unit+".d")/update.GATE)}):
                created = update.block_start()
                self.assertEqual(len(created), 5)
                self.assertTrue(marker.exists())
                for path in update.gate_paths():
                    self.assertIn("ConditionPathExists=!"+str(marker), path.read_text())
                update.unblock_start(created)
                self.assertTrue(existing.is_dir())
                self.assertFalse(marker.exists())
                self.assertFalse(any(path.exists() for path in update.gate_paths()))

    def test_incomplete_stage_never_fences(self):
        with patch.object(update, "block_start") as fence:
            with self.assertRaisesRegex(RuntimeError, "Incomplete staged"):
                update.exchange_release(update.specs(Path("/candidate")), {}, {})
            fence.assert_not_called()

    def exchange_scenario(self, failure=False):
        entries = update.specs(Path("/candidate"))
        staged = {path:source for path,(source,_) in entries.items()}
        expected = {"installed":{"old":1}, "preserved":{"network":"same"},
                    "candidate":{str(p):"new" for p in entries}}
        log = []
        def verify(*_):
            log.append("verified")
            if failure:
                raise RuntimeError("verification failed")
        ssm = {"sch_ack":True,"physical_execution_allowed":False,"sdh_generation":"a","sch_generation":"b"}
        logic = {**ssm, "program":"IDLE"}
        def command(*args):
            if args[-1]=="inspect":
                if args[-2].endswith("core_runtime.py"):
                    return json.dumps({"active":True,"observed":True,"generation":"a",
                        "epochs":{"network.management.profile":"p","a":"1","b":"2","c":"3"},
                        "validity":{"network.profile":"VALID"}})
                return json.dumps(ssm if args[-2].endswith("ssm_runtime.py") else logic)
            log.append(("layout",Path(args[-2]).name))
        with patch.object(update, "block_start", side_effect=lambda: log.append("fence") or []), \
             patch.object(update, "ctl", side_effect=lambda *args: log.append(args)), \
             patch.object(update, "stopped"), \
             patch.object(update, "observe", return_value=expected["installed"]), \
             patch.object(update, "preserved", return_value=expected["preserved"]), \
             patch.object(update.os, "replace") as replace, patch.object(update, "exchange") as exchange, \
             patch.object(update, "sync_parent"), patch.object(update, "digest", return_value="new"), \
             patch.object(update, "verify_release", side_effect=verify), \
             patch.object(update, "unblock_start", side_effect=lambda *_: log.append("unfence")), \
             patch.object(update, "properties", return_value={"ActiveState":"active","MainPID":"1","DropInPaths":""}), \
             patch.object(update, "command", side_effect=command):
            if failure:
                with self.assertRaisesRegex(RuntimeError, "verification failed"):
                    update.exchange_release(entries, expected, staged)
            else:
                update.exchange_release(entries, expected, staged)
            self.assertEqual(replace.call_count,7)
            self.assertEqual(exchange.call_count,2)
        return log

    def test_verification_failure_never_unfences_or_starts(self):
        self.assertEqual(self.exchange_scenario(failure=True),
                         ["fence",("stop",*update.STOP_ORDER),"verified"])

    def test_successful_start_after_complete_verification_and_layout(self):
        self.assertEqual(self.exchange_scenario(),
                         ["fence",("stop",*update.STOP_ORDER),"verified",
                          ("layout","core_runtime.py"),("layout","ssm_runtime.py"),
                          ("layout","logic_runtime.py"),"unfence",
                          ("start",update.SDH,update.SCH,update.MON,update.SSM,update.LOGIC,update.WEB),
                          "verified"])


if __name__ == "__main__":
    unittest.main()
