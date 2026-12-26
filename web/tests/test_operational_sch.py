"""Operational grant loss never selects legacy authority or reuses the process."""
import asyncio
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from app.sessions.native_ownership import NativeOwnership, NativeUnavailable
from app.sessions.preview import PreviewAccess
from app.serve import serve_required


class OperationalTests(unittest.IsolatedAsyncioTestCase):
    def test_required_grant_and_https(self):
        with self.assertRaises(NativeUnavailable):
            NativeOwnership.from_environment({"YORIK_SCH_REQUIRED":"1"})
        with self.assertRaises(KeyError):
            NativeOwnership.from_environment({"YORIK_SCH_REQUIRED":"1","YORIK_SCH_SOCKET":"/tmp/sch.sock"})
        with patch.dict(os.environ, {"YORIK_SCH_REQUIRED":"1","YORIK_PREVIEW_ORIGIN":""}):
            with self.assertRaises(RuntimeError):
                PreviewAccess()

    async def test_native_loss_exits_nonzero(self):
        app = SimpleNamespace(state=SimpleNamespace(native_failed=False))
        class Server:
            started = True
            should_exit = False
            async def serve(self):
                app.state.native_failed = True
                async with asyncio.timeout(1):
                    while not self.should_exit:
                        await asyncio.sleep(.01)
        with self.assertRaises(SystemExit) as result:
            await serve_required(Server(),app)
        self.assertEqual(result.exception.code,1)

    async def test_normal_shutdown_no_failure_and_startup_failure(self):
        app = SimpleNamespace(state=SimpleNamespace(native_failed=False))
        class Server:
            started = True
            should_exit = False
            async def serve(self):
                return
        await serve_required(Server(),app)
        server=Server()
        server.started=False
        with self.assertRaises(SystemExit) as result:
            await serve_required(server,app)
        self.assertEqual(result.exception.code,1)


class CredentialTests(unittest.TestCase):
    """Use real descriptors, mock only the privileged systemd mount metadata."""
    def setUp(self):
        import json
        import tempfile
        from pathlib import Path
        from app.sessions import preview
        self.preview = preview
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.pin = self.directory/"preview-pin.json"
        self.developer = self.directory/"developer-pin.json"
        self.record = {"salt": "ab"*16, "hash": "cd"*32}
        for path in (self.pin, self.developer):
            path.write_text(json.dumps(self.record))
            path.chmod(0o440)
        self.fstat = os.fstat
        self.expected = (bytes.fromhex(self.record["salt"]), bytes.fromhex(self.record["hash"]))
        for mock in (patch.object(preview, "SYSTEMD_CREDENTIALS", self.directory),
                     patch.dict(os.environ, {"CREDENTIALS_DIRECTORY": str(self.directory)})):
            mock.start()
            self.addCleanup(mock.stop)

    def metadata(self, *, uid=0, gid=0, mount=os.ST_RDONLY):
        from contextlib import ExitStack
        stack = ExitStack()
        def fstat(fd):
            info = self.fstat(fd)
            return SimpleNamespace(st_mode=info.st_mode, st_uid=uid, st_gid=gid)
        stack.enter_context(patch.object(os, "fstat", side_effect=fstat))
        stack.enter_context(patch.object(os, "fstatvfs", return_value=SimpleNamespace(f_flag=mount)))
        return stack

    def test_both_verifiers_loaded_in_operational_mode(self):
        with self.metadata(), patch.dict(os.environ, {
            "YORIK_SCH_REQUIRED": "1",
            "YORIK_PREVIEW_ORIGIN": "https://192.168.10.1:8000",
            "YORIK_PREVIEW_NETWORK": "192.168.10.0/24",
        }), patch.object(self.preview, "PIN_FILE", self.pin), patch.object(
            self.preview, "DEVELOPER_PIN_FILE", self.developer
        ):
            access = PreviewAccess(native=SimpleNamespace())
            self.assertEqual(access.inspector_pin.verifier, self.expected)
            self.assertEqual(access.developer_pin.verifier, self.expected)
            self.assertFalse(hasattr(access,"ownership"))
        self.pin.chmod(0o400)
        with self.metadata():
            self.assertEqual(self.preview.read_verifier(self.pin, systemd=True), self.expected)

    def test_legacy_rejects_group_read_even_for_systemd_path(self):
        with self.assertRaises(ValueError):
            self.preview.read_verifier(self.pin)
        self.pin.chmod(0o600)
        self.assertEqual(self.preview.read_verifier(self.pin), self.expected)

    def test_operational_rejects_writable_or_exposed_modes(self):
        with self.metadata():
            for mode in (0o600, 0o640, 0o444, 0o460, 0o404, 0o450, 0o4440):
                with self.subTest(mode=oct(mode)):
                    self.pin.chmod(mode)
                    with self.assertRaises(ValueError):
                        self.preview.read_verifier(self.pin, systemd=True)

    def test_operational_rejects_nonroot_or_writable_mount(self):
        for kwargs in ({"uid": 1000}, {"gid": 1000}, {"mount": 0}):
            with self.subTest(kwargs=kwargs), self.metadata(**kwargs), self.assertRaises(ValueError):
                self.preview.read_verifier(self.pin, systemd=True)

    def test_operational_rejects_wrong_path_and_missing_or_wrong_environment(self):
        with self.metadata():
            for path in (self.directory/"other.json", self.directory.parent/"preview-pin.json"):
                with self.assertRaises(ValueError):
                    self.preview.read_verifier(path, systemd=True)
            for value in ("", str(self.directory.parent)):
                with patch.dict(os.environ, {"CREDENTIALS_DIRECTORY": value}), self.assertRaises(ValueError):
                    self.preview.read_verifier(self.pin, systemd=True)

    def test_operational_rejects_symlink_and_nonregular_file(self):
        self.pin.unlink()
        self.pin.symlink_to(self.developer)
        with self.metadata(), self.assertRaises(OSError):
            self.preview.read_verifier(self.pin, systemd=True)
        self.pin.unlink()
        os.mkfifo(self.pin, 0o440)
        with self.metadata(), self.assertRaises(ValueError):
            self.preview.read_verifier(self.pin, systemd=True)

    def test_operational_rejects_bad_json_and_oversized_credential(self):
        import json
        for data in (b"{}", b"not-json", b"x"*65537, json.dumps(
                {"salt": "ab", "hash": "cd"*32}).encode()):
            with self.subTest(size=len(data)):
                self.pin.chmod(0o600)
                self.pin.write_bytes(data)
                self.pin.chmod(0o440)
                with self.metadata(), self.assertRaises(ValueError):
                    self.preview.read_verifier(self.pin, systemd=True)
