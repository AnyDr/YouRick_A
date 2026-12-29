"""Web credential publication under delayed/failed native acknowledgements.

No emulated ownership policy. Real native SCH/ASGI integration is a separate
acceptance, run under a dedicated Linux identity on the target.
"""
import asyncio
import ipaddress
import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import test_role_sessions as roles
from app.sessions.preview import PreviewAccess, Role
from app.sessions.native_ownership import NativeOwnership, NativeUnavailable


class NativeFixture:
    def __init__(self):
        self.available = True
        self.session_event = AsyncMock()

    def retire(self):
        self.available = False


class NativeSessionTests(unittest.IsolatedAsyncioTestCase):
    request = roles.RoleSessionTests.request

    def setUp(self):
        self.native = NativeFixture()
        with patch.dict(os.environ, {"YORIK_PREVIEW_ORIGIN": ""}):
            self.access = PreviewAccess(native=self.native)
        self.access.origin, self.access.host = roles.ORIGIN, roles.HOST
        self.access.network = ipaddress.IPv4Network("192.168.10.0/24")
        self.access.inspector_pin.verify = AsyncMock(return_value=None)
        self.access.developer_pin.verify = AsyncMock(return_value=None)
        self.assertFalse(hasattr(self.access,"ownership"))

    @staticmethod
    def cookie(response):
        return response.headers["set-cookie"].split(";", 1)[0].split("=", 1)[1]

    def test_partial_configuration_cannot_select_legacy_mode(self):
        self.assertIsNone(NativeOwnership.from_environment({}))
        with self.assertRaises(KeyError):
            NativeOwnership.from_environment({"YORIK_SCH_SOCKET": "/tmp/sch.sock"})

    def test_https_never_selects_local_authority(self):
        env = {"YORIK_PREVIEW_ORIGIN": roles.ORIGIN}
        with self.assertRaises(NativeUnavailable):
            NativeOwnership.from_environment(env)
        with patch.dict(os.environ, env):
            with self.assertRaises(RuntimeError):
                PreviewAccess()

    async def test_loopback_has_no_authentication_or_control_grant(self):
        with patch.dict(os.environ, {"YORIK_PREVIEW_ORIGIN": ""}):
            access = PreviewAccess()
        result = await access._issue(Role.INSPECTOR, "AUTHENTICATED")
        self.assertEqual(result.status_code, 503)
        self.assertFalse(access.sessions)
        self.assertNotIn("set-cookie", result.headers)
        from app.sessions.preview import Session
        import secrets, time
        token = secrets.token_urlsafe(32)
        access.sessions[token] = Session(Role.INSPECTOR, time.monotonic()+60)
        self.assertIsNone(access.session(self.request(token=token)))

    async def test_cookie_and_role_slot_wait_for_native_ack(self):
        entered, release = asyncio.Event(), asyncio.Event()

        async def hold(*args):
            entered.set()
            await release.wait()

        self.native.session_event.side_effect = hold
        login = asyncio.create_task(self.access.login(self.request({"pin": "111111"})))
        await entered.wait()
        self.assertFalse(self.access.sessions)
        conflict = await self.access.observe(self.request())
        self.assertEqual(conflict.status_code, 429)
        release.set()
        token = self.cookie(await login)
        self.assertEqual(self.access.role(self.request(token=token)), Role.INSPECTOR)

    async def test_logout_during_rotation_never_publishes_new_cookie(self):
        token = self.cookie(await self.access.observe(self.request()))
        original = self.access.session(self.request(token=token))
        entered, release = asyncio.Event(), asyncio.Event()

        async def hold(action, *args):
            if action == "ROTATE":
                entered.set()
                await release.wait()

        self.native.session_event.side_effect = hold
        pending = asyncio.create_task(self.access.authorize_developer(
            self.request({"pin": "222222"}, token=token)))
        await entered.wait()
        self.assertIsNone(self.access.session(self.request(token=token)))
        self.assertEqual((await self.access.logout(self.request(token=token))).status_code, 200)
        release.set()
        result = await pending
        self.assertEqual(result.status_code, 409)
        self.assertNotIn("set-cookie", result.headers)
        self.assertFalse(self.access.sessions)
        actions = self.native.session_event.await_args_list
        self.assertEqual([a.args[0] for a in actions], ["REGISTER", "ROTATE", "LOGOUT"])
        replacement = actions[1].args[2]
        self.assertEqual(replacement.expires, original.expires)
        self.assertEqual(replacement.session_id, original.session_id)
        self.assertNotEqual(replacement.credential_epoch, original.credential_epoch)
        self.assertIs(actions[2].args[1], replacement)

    async def test_unconfirmed_mutation_fails_closed(self):
        token = self.cookie(await self.access.observe(self.request()))
        self.native.session_event.side_effect = NativeUnavailable("lost event")
        result = await self.access.authorize_developer(self.request({"pin": "222222"}, token=token))
        self.assertEqual(result.status_code, 503)
        self.assertEqual(json.loads(result.body)["state"], "AUTHORITY_UNAVAILABLE")
        self.assertFalse(self.native.available)
        self.assertFalse(self.access.sessions)
        self.assertNotIn("set-cookie", result.headers)
        self.assertEqual((await self.access.observe(self.request())).status_code, 503)

    async def test_cancelled_native_registration_never_admits_session(self):
        entered = asyncio.Event()
        async def pending(*args):
            entered.set()
            await asyncio.Future()
        self.native.session_event.side_effect = pending
        task = asyncio.create_task(self.access.observe(self.request()))
        await entered.wait()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertFalse(self.native.available)
        self.assertFalse(self.access.sessions)


class NativeVisibilityTests(unittest.IsolatedAsyncioTestCase):
    async def test_stable_anchor_gap_and_silence(self):
        # Exercise only watch scheduling, not simulated authority. Wire and
        # exact Linux identity behavior are covered by native target acceptance.
        native = NativeOwnership.__new__(NativeOwnership)
        native.retired = False
        native.path = "/unused"
        native.grant = native.capability = None
        native.namespace = "TEST"
        native.capture_revision = 0
        native.client = SimpleNamespace(failed=False, retire=Mock())
        native.snapshot = AsyncMock(side_effect=[
            SimpleNamespace(ownership_revision=1),
            SimpleNamespace(ownership_revision=3)])
        clock = [1_000_000_000]
        def frame(rev, gap, capture_revision):
            return SimpleNamespace(revision=rev, gap=gap, published_ns=clock[0],
                                   capture_revision=capture_revision)
        # Capture changes independently of ownership; no extra snapshot RPC.
        events = iter([(1,False,4),(1,False,5),(3,True,6),None,None,None])
        closed = []
        class Reader:
            def __init__(self,*args,**kw):
                self.thread = __import__("threading").get_ident()
            def receive(self,timeout):
                self.assert_thread()
                clock[0] += 1_000_000_000
                item = next(events)
                return None if item is None else frame(*item)
            def assert_thread(self):
                assert self.thread == __import__("threading").get_ident()
            def close(self):
                self.assert_thread()
                closed.append(True)
        module = SimpleNamespace(OwnershipNoticeReader=Reader, NOTICE_FRESHNESS_NS=3_000_000_000)
        captures = []
        async def collect(view):
            captures.append(native.capture_revision)
        publish = AsyncMock(side_effect=collect)
        with patch.dict("sys.modules", {"libraries.sch.client":module}), \
                patch("app.sessions.native_ownership.monotonic_ns",side_effect=lambda:clock[0]):
            await native.watch(publish)
        self.assertEqual([x.args[0].ownership_revision for x in publish.await_args_list],[1,1,3])
        self.assertEqual(captures, [4,5,6])
        self.assertEqual(native.snapshot.await_count,2)
        self.assertFalse(native.available)
        self.assertEqual(closed,[True])
