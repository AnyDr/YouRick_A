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
