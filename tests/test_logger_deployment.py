"""Nonprivileged deployment flow tests. No systemd, filesystem or service action."""
from contextlib import redirect_stdout
import hashlib
import io
import importlib.util
from pathlib import Path
import sys
import tempfile
from types import ModuleType
import unittest
from unittest.mock import Mock, patch


def load_deployment():
    # Stub only the target-specific historical deployment imports. Exercise
    # actual new orchestration logic with isolated root-operation doubles.
    mod = ModuleType("update_vision_hud")
    for name in ("CORE", "CMD", "UNITS", "JOURNAL", "ENGINE"):
        setattr(mod, name, Path("/fictional") / name.lower())
    for name in ("SDH", "SCH", "MON", "SSM", "LOGIC", "WEB"):
        setattr(mod, name, name.lower() + ".service")
    mod.BASE, mod.REGISTRY = (mod.SDH, mod.MON), ()
    for name in ("sync_parent", "new_file", "trusted", "copy", "digest", "ctl", "properties",
                 "idle_network", "installed_sha", "stopped", "wait_state", "storage_ready",
                 "camera_ready", "operational", "command", "root_file"):
        setattr(mod, name, Mock(name=name))

    def check(value, message):
        if not value:
            raise RuntimeError(message)

    mod.check = check
    peripheral = ModuleType("update_registry9")
    peripheral.STORAGE, peripheral.VISION = "storage.service", "vision.service"
    path = Path(__file__).resolve().parents[1] / "deployment/logger/activate.py"
    spec = importlib.util.spec_from_file_location("logger_deployment_test_subject", path)
    subject = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"update_vision_hud": mod, "update_registry9": peripheral}), \
         patch.object(sys, "path", list(sys.path)):
        spec.loader.exec_module(subject)
    return subject


class DeploymentTests(unittest.TestCase):
    def setUp(self):
        self.d = load_deployment()

    def test_events_effective_manifest_preserves_original_archive(self):
        d = self.d
        with tempfile.TemporaryDirectory() as work:
            root=Path(work)
            cmd=root/"sch"
            runtime,binary=cmd/"runtime.py",cmd/"bin/yorik_sch"
            bundle=root/"events"
            (bundle/"candidate").mkdir(parents=True)
            manifest={"old":{str(runtime):"original-r",str(binary):"original-b"},
                      "new":{str(runtime):"activated-r",str(binary):"activated-b"},"phase":"APPLIED"}
            files={str(runtime):{"old":"activated-r","new":"fixed-r"},
                   str(binary):{"old":"activated-b","new":"fixed-b"}}
            side=bundle/"manifest.json"
            import json
            side.write_text(json.dumps({"phase":"APPLIED","files":files}))
            artifacts={runtime:("sch-runtime.py",None,0o644,"original-r"),
                       binary:("yorik_sch",None,0o755,"original-b")}
            values={runtime:"fixed-r",binary:"fixed-b",
                    bundle/"candidate/sch-runtime.py":"fixed-r",bundle/"candidate/yorik_sch":"fixed-b"}
            with patch.multiple(d,CMD=cmd,EVENTS_BUNDLE=bundle,ARTIFACTS=artifacts,
                                load_base_manifest=Mock(side_effect=lambda:json.loads(json.dumps(manifest))),
                                root_file=Mock(),sha=lambda p,m:values[p]):
                effective=d.load_manifest()
                self.assertEqual(effective["new"],{str(runtime):"fixed-r",str(binary):"fixed-b"})
                self.assertEqual(manifest["new"][str(runtime)],"activated-r")
                side.write_text(json.dumps({"phase":"EXCHANGED","files":files}))
                with self.assertRaisesRegex(RuntimeError,"Events exchange incomplete"):
                    d.load_manifest()

    def test_utc_manifest_layers_and_fences_incomplete_exchange(self):
        import json
        d=self.d
        with tempfile.TemporaryDirectory() as work:
            root=Path(work)
            cmd,core=root/"sch",root/"core"
            events,utc=root/"events",root/"utc"
            (events/"candidate").mkdir(parents=True)
            (utc/"candidate").mkdir(parents=True)
            runtime=cmd/"runtime.py"
            binaries=(cmd/"bin/yorik_sch",core/"bin/yorik_ssm",core/"bin/yorik_robot_logic")
            paths=(runtime,*binaries)
            artifacts={p:(p.name,None,0o644 if p==runtime else 0o755,"original-"+p.name) for p in paths}
            base={"old":{str(p):"original-"+p.name for p in paths},"new":{str(p):"base-"+p.name for p in paths},"phase":"APPLIED"}
            ef={str(p):{"old":"base-"+p.name,"new":"events-"+p.name} for p in paths[:2]}
            uf={str(p):{"old":ef[str(p)]["new"] if str(p) in ef else "base-"+p.name,"new":"utc-"+p.name} for p in binaries}
            (events/"manifest.json").write_text(json.dumps({"phase":"APPLIED","files":ef}))
            side=utc/"manifest.json"
            side.write_text(json.dumps({"phase":"APPLIED","files":uf}))
            artifacts[runtime]=( "sch-runtime.py",None,0o644,"original-"+runtime.name)
            values={runtime:ef[str(runtime)]["new"],**{p:uf[str(p)]["new"] for p in binaries}}
            values.update({events/"candidate"/artifacts[p][0]:ef[str(p)]["new"] for p in paths[:2]})
            values.update({utc/"candidate"/artifacts[p][0]:uf[str(p)]["new"] for p in binaries})
            with patch.multiple(d,CMD=cmd,CORE=core,EVENTS_BUNDLE=events,UTC_BUNDLE=utc,ARTIFACTS=artifacts,
                                load_base_manifest=Mock(side_effect=lambda:json.loads(json.dumps(base))),
                                root_file=Mock(),sha=lambda p,m:values[p]):
                self.assertEqual(d.load_manifest()["new"],{str(p):values[p] for p in paths})
                self.assertFalse(d.utc_rolled_back())
                side.write_text(json.dumps({"phase":"EXCHANGED","files":uf}))
                with self.assertRaisesRegex(RuntimeError,"UTC exchange incomplete"):
                    d.load_manifest()
                side.write_text(json.dumps({"phase":"ROLLED_BACK","files":uf}))
                self.assertTrue(d.utc_rolled_back())
                for p in binaries:values[p]=uf[str(p)]["old"]
                self.assertEqual(d.load_manifest()["new"],{str(p):values[p] for p in paths})

    def test_independent_readiness_failure_never_fences_sources(self):
        d = self.d
        tracker = Mock()
        with patch.multiple(d, check_build=tracker.build, check_empty_install=tracker.empty,
                            baseline=Mock(return_value=({}, {})), prepare=Mock(return_value={}),
                            install_logger=Mock(side_effect=RuntimeError("Logger not ready")),
                            block=tracker.block, stop_dependents=tracker.stop, atomic_copy=tracker.exchange):
            with self.assertRaisesRegex(RuntimeError, "Logger not ready"):
                d.activate(Path("/fictional/build"))
        tracker.block.assert_not_called()
        tracker.stop.assert_not_called()
        tracker.exchange.assert_not_called()

    def test_changed_baseline_never_stops_sources(self):
        d = self.d
        tracker = Mock()
        with patch.multiple(d, check_build=tracker.build, check_empty_install=tracker.empty,
                            baseline=Mock(side_effect=[({"old": True}, {}), ({"old": False}, {})]),
                            prepare=Mock(return_value={}),
                            install_logger=Mock(return_value={"ActiveState": "active", "MainPID": "42"}),
                            block=tracker.block, stop_dependents=tracker.stop):
            with self.assertRaisesRegex(RuntimeError, "Baseline changed"):
                d.activate(Path("/fictional/build"))
        tracker.block.assert_not_called()
        tracker.stop.assert_not_called()

    def test_restart_failure_rearms_fence_without_retry(self):
        d = self.d
        tracker = Mock()
        keep = {"units": {}}
        old, new = {}, {}
        logger_pid = {"ActiveState": "active", "MainPID": "42"}
        with patch.multiple(d, ARTIFACTS={}, DROPINS={}, check_build=tracker.build,
                            check_empty_install=tracker.empty, baseline=Mock(return_value=({}, keep)),
                            prepare=Mock(return_value={"old": old, "new": new}),
                            install_logger=Mock(return_value=logger_pid), phase=tracker.phase,
                            block=tracker.block, stop_dependents=tracker.stop,
                            tracked=Mock(return_value={}), preserved=Mock(return_value=keep),
                            ctl=tracker.ctl, verify_layout=tracker.verify, unblock=tracker.unblock,
                            start_dependents=Mock(side_effect=RuntimeError("restart failed"))):
            with self.assertRaisesRegex(RuntimeError, "restart failed"):
                d.activate(Path("/fictional/build"))
        self.assertEqual(tracker.block.call_count, 2)
        tracker.stop.assert_called_once()
        tracker.unblock.assert_called_once()

    def test_atomic_copy_refuses_unexpected_destination_and_retains_bytes(self):
        d = self.d
        with tempfile.TemporaryDirectory() as directory:
            source, dest = (Path(directory) / n for n in ("candidate", "installed"))
            source.write_bytes(b"new")
            dest.write_bytes(b"old")
            def fake_copy(a, b, mode):
                b.write_bytes(a.read_bytes())
                b.chmod(mode)
            def fake_sha(path, mode):
                return hashlib.sha256(path.read_bytes()).hexdigest()
            with patch.multiple(d, copy=fake_copy, sha=fake_sha, trusted=Mock(), sync_parent=Mock()):
                with self.assertRaisesRegex(RuntimeError, "Expected absent"):
                    d.atomic_copy(source, dest, 0o644)
                with self.assertRaisesRegex(RuntimeError, "Destination changed"):
                    d.atomic_copy(source, dest, 0o644, previous="wrong")
                self.assertEqual(dest.read_bytes(), b"old")
                d.atomic_copy(source, dest, 0o644, previous=fake_sha(dest, 0o644))
                self.assertEqual(dest.read_bytes(), b"new")

    def test_prepared_rollback_leaves_sources_running(self):
        d = self.d
        tracker = Mock()
        manifest = {"phase": "PREPARED"}
        with patch.multiple(d, load_manifest=Mock(return_value=manifest), other_fences=tracker.fences,
                            tracked=Mock(return_value={}), original=Mock(return_value={}),
                            exists=Mock(return_value=False), stop_logger_if_installed=tracker.logger,
                            phase=tracker.phase, block=tracker.block, stop_dependents=tracker.stop):
            with redirect_stdout(io.StringIO()):
                d.rollback()
        tracker.logger.assert_called_once()
        tracker.block.assert_not_called()
        tracker.stop.assert_not_called()
        tracker.phase.assert_called_once_with(manifest, "ROLLED_BACK")

    def test_partial_rollback_without_fence_refuses_stop(self):
        d = self.d
        tracker = Mock()
        with patch.multiple(d, load_manifest=Mock(return_value={"phase": "EXCHANGED"}),
                            other_fences=tracker.fences, source_matches=tracker.match,
                            exists=Mock(return_value=False),
                            properties=Mock(return_value={"ActiveState": "inactive"}),
                            block=tracker.block, stop_dependents=tracker.stop):
            with self.assertRaisesRegex(RuntimeError, "without maintenance fence"):
                d.rollback()
        tracker.block.assert_not_called()
        tracker.stop.assert_not_called()

    def test_startup_evidence_rejects_wrong_instance_or_missing_event(self):
        d = self.d
        identity = {"ssm": {"instance": "s"}, "logic": {"instance": "l"}}
        records = [{"source": source, "instance": instance, "code": code}
                   for source, instance, code in (
                       ("SSM", "s", "SSM_RESTRICTION_REASON"),
                       ("SSM", "s", "SSM_RESTRICTION_DELIVERY"),
                       ("ROBOT_LOGIC", "l", "LOGIC_PROGRAM_IDLE"),
                       ("ROBOT_LOGIC", "l", "LOGIC_MODE_MAN"))]
        self.assertTrue(d.startup_events({"records": records}, identity))
        self.assertFalse(d.startup_events({"records": records[:-1]}, identity))
        records[0]["instance"] = "stale"
        self.assertFalse(d.startup_events({"records": records}, identity))


    def test_tray_exchange_uses_only_static_tree_and_preserves_service_ids(self):
        d = self.d
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            dist = root / "web/frontend/dist"
            (dist / "assets").mkdir(parents=True)
            (dist / "index.html").write_text("candidate")
            event = ModuleType("update_events")
            event.DIST = root / "installed"
            event.inventory = Mock(return_value={str(event.DIST): "old"})
            manifest = {"files": {str(event.DIST): {"old": "old", "new": "new"}}}
            event.prepare = Mock(return_value=manifest)
            event.replace = Mock()
            event.phase = Mock()
            utc = ModuleType("update_utc")
            spec = importlib.util.spec_from_file_location("tray_test", Path(__file__).resolve().parents[1] / "deployment/logger/update_tray.py")
            tray = importlib.util.module_from_spec(spec)
            with patch.dict(sys.modules, {"activate": d, "update_events": event, "update_utc": utc}), patch.object(sys, "path", list(sys.path)):
                spec.loader.exec_module(tray)
            with patch.object(d, "ROOT", root), patch.object(tray, "snapshot", return_value={"web": {"MainPID": "1"}}), patch.object(tray, "utc_baseline"), patch.object(tray, "BUNDLE", root / "tray"):
                tray.apply()
                event.replace.assert_called_once_with(tray.entries(), manifest, bundle=tray.BUNDLE)
                self.assertEqual(list(tray.entries()), [event.DIST])
                self.assertEqual([call.args[1] for call in event.phase.call_args_list], ["EXCHANGED", "APPLIED"])
                event.replace.reset_mock()
                event.phase.reset_mock()
                with patch.object(tray, "snapshot", side_effect=[{"web": 1}, {"web": 2}]):
                    with self.assertRaisesRegex(RuntimeError, "Baseline changed"):
                        tray.apply()
                event.replace.assert_not_called()
                event.phase.assert_not_called()


if __name__ == "__main__":
    unittest.main()
