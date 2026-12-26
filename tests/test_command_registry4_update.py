"""Nonprivileged tests of the exact R02.G.1 installation and failure boundary."""
from contextlib import ExitStack
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from deployment.core import update_command_registry4 as update


class CommandRegistryUpdateTests(unittest.TestCase):
    def test_exact_inventory(self):
        entries = update.specs(Path("/candidate"))
        self.assertEqual(entries, {
            update.CMD/"bin/yorik_sch": (Path("/candidate/sch/yorik_sch"), 0o755),
            update.CORE/"bin/yorik_robot_logic": (Path("/candidate/robot_logic/robot_logic_probe"), 0o755),
            update.CLIENT: (update.ROOT/"libraries/sch/client.py", 0o644),
        })
        self.assertEqual(set(update.AFFECTED), {update.SCH, update.SSM, update.LOGIC, update.WEB})
        self.assertFalse(set(update.REGISTRIES) & entries.keys())
        self.assertNotIn(update.GENERATED, entries)

    def test_baseline_mismatch_stops_before_mutation(self):
        with patch.object(update, "baseline", return_value={"old": 1}), \
             patch.object(update, "stage_all") as stage, patch.object(update, "ctl") as ctl:
            with self.assertRaisesRegex(RuntimeError, "baseline mismatch"):
                update.apply(Path("/candidate"), {}, {"old": 2})
            stage.assert_not_called()
            ctl.assert_not_called()

    def test_candidate_binding_and_build_source_fence(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)/"repo"
            build = Path(work)/"build"
            for name in ("sch", "robot_logic"):
                (root/"core"/name).mkdir(parents=True)
                (build/name).mkdir(parents=True)
                (build/name/"CMakeCache.txt").write_text(
                    "CMAKE_HOME_DIRECTORY:INTERNAL="+str(root/"core"/name)+"\n")
            (root/"contracts").mkdir()
            (root/"contracts/command_registry.json").write_text("registry")
            (root/"libraries/sch").mkdir(parents=True)
            (root/"libraries/sch/client.py").write_text("client")
            (build/"sch/yorik_sch").write_bytes(b"sch")
            (build/"robot_logic/robot_logic_probe").write_bytes(b"logic")
            (build/"sch/yorik_sch").chmod(0o755)
            (build/"robot_logic/robot_logic_probe").chmod(0o755)
            (build/"py").mkdir()
            fresh = build/"py/sch_command_v1_pb2.py"
            fresh.write_bytes(b"same")
            installed = Path(work)/"installed.py"
            installed.write_bytes(b"same")
            with patch.object(update, "ROOT", root), \
                 patch.object(update, "GENERATED", installed), \
                 patch.object(update, "root_file"), \
                 patch.object(update, "COMMAND_REGISTRY", update.blob(b"registry")), \
                 patch.object(update, "NEW_CLIENT", update.blob(b"client")):
                entries = update.specs(build)
                self.assertEqual(len(update.candidate(build, entries)), 3)
                fresh.write_bytes(b"changed")
                with self.assertRaisesRegex(RuntimeError, "binding differs"):
                    update.candidate(build, entries)
                fresh.write_bytes(b"same")
                (build/"sch/CMakeCache.txt").write_text("CMAKE_HOME_DIRECTORY:INTERNAL=/wrong")
                with self.assertRaisesRegex(RuntimeError, "Build source differs"):
                    update.candidate(build, entries)

    def test_staged_digest_mismatch_stops(self):
        with tempfile.TemporaryDirectory() as work:
            dest = Path(work)/"installed"
            source = Path(work)/"source"
            source.write_bytes(b"new")
            with ExitStack() as stack, patch.object(update, "trusted"), \
                 patch.object(update, "installed_sha", side_effect=lambda path, mode: update.sha(path)):
                with self.assertRaisesRegex(RuntimeError, "Staged artifact differs"):
                    update.stage_all({dest: (source, 0o644)}, {str(dest): "wrong"}, stack)
            self.assertFalse(dest.exists())

    def test_fence_only_affected_units_and_preserve_existing_directory(self):
        with tempfile.TemporaryDirectory() as work:
            units = Path(work)
            marker = units/".maintenance"
            existing = units/(update.WEB+".d")
            existing.mkdir()
            with patch.object(update, "UNITS", units), patch.object(update, "MARK", marker), \
                 patch.object(update, "trusted"), patch.object(update, "ctl"), \
                 patch.object(update, "properties", side_effect=lambda unit, prop:
                              {"DropInPaths": str(units/(unit+".d")/update.GATE)}):
                created = update.block_start()
                self.assertTrue(marker.exists())
                self.assertEqual(len(created), 3)
                for path in update.gate_paths():
                    self.assertIn("ConditionPathExists=!"+str(marker), path.read_text())
                self.assertFalse((units/(update.SDH+".d")).exists())
                self.assertFalse((units/(update.MON+".d")).exists())
                update.unblock_start(created)
                self.assertTrue(existing.is_dir())
                self.assertFalse(marker.exists())
                self.assertFalse(any(path.exists() for path in update.gate_paths()))

    def test_incomplete_stage_never_fences(self):
        with patch.object(update, "block_start") as fence:
            with self.assertRaisesRegex(RuntimeError, "Incomplete staged"):
                update.exchange_release(update.specs(Path("/candidate")), {}, {})
            fence.assert_not_called()

    def test_verification_failure_never_unfences_or_starts(self):
        # A failed exchange is deliberately left fenced for manual inspection.
        entries = update.specs(Path("/candidate"))
        staged = {path: source for path, (source, _) in entries.items()}
        expected = {"installed": {"old": 1}, "preserved": {"pids": {}},
                    "candidate": {str(path): "new" for path in entries}}
        with patch.object(update, "block_start") as fence, \
             patch.object(update, "ctl") as ctl, patch.object(update, "stopped"), \
             patch.object(update, "observe", return_value=expected["installed"]), \
             patch.object(update, "preserved", return_value=expected["preserved"]), \
             patch.object(update.os, "replace") as replace, \
             patch.object(update, "sync_parent"), \
             patch.object(update, "installed_sha", return_value="new"), \
             patch.object(update, "verify_release", side_effect=RuntimeError("verification failed")), \
             patch.object(update, "unblock_start") as unfence:
            with self.assertRaisesRegex(RuntimeError, "verification failed"):
                update.exchange_release(entries, expected, staged)
            fence.assert_called_once()
            self.assertEqual(replace.call_count, 3)
            unfence.assert_not_called()
            self.assertEqual([call.args for call in ctl.call_args_list],
                             [("stop", *update.AFFECTED[:-1]), ("stop", update.SCH)])

    def test_successful_start_is_after_release_verification(self):
        entries = update.specs(Path("/candidate"))
        staged = {path: source for path, (source, _) in entries.items()}
        expected = {"installed": {"old": 1}, "preserved": {"pids": {}},
                    "candidate": {str(path): "new" for path in entries}}
        actions = []
        with patch.object(update, "block_start", side_effect=lambda: actions.append("fence") or []), \
             patch.object(update, "ctl", side_effect=lambda *args: actions.append(args)), \
             patch.object(update, "stopped"), \
             patch.object(update, "observe", return_value=expected["installed"]), \
             patch.object(update, "preserved", return_value=expected["preserved"]), \
             patch.object(update.os, "replace") as replace, \
             patch.object(update, "sync_parent"), \
             patch.object(update, "installed_sha", return_value="new"), \
             patch.object(update, "verify_release", side_effect=lambda *_: actions.append("verified")), \
             patch.object(update, "unblock_start", side_effect=lambda *_: actions.append("unfence")), \
             patch.object(update, "properties", return_value={"ActiveState": "active", "MainPID": "1", "DropInPaths": ""}), \
             patch.object(update, "command", return_value="{}"):
            update.exchange_release(entries, expected, staged)
        self.assertEqual(replace.call_count, 3)
        self.assertEqual(actions, ["fence", ("stop", *update.AFFECTED[:-1]),
                                  ("stop", update.SCH), "verified", "unfence",
                                  ("start", update.SCH, update.SSM, update.LOGIC, update.WEB), "verified"])


if __name__ == "__main__":
    unittest.main()
