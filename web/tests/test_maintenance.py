"""Isolated maintenance authorization and dispatch boundary; OS calls always mocked."""
import asyncio
import ipaddress
import json
import os
import secrets
import time
import unittest
from expected_logs import expected_logs
from unittest.mock import AsyncMock, Mock, patch

from fastapi import Request
from app.sessions.preview import COOKIE, PreviewAccess, Role, Session
from app.sessions.ownership import ControlOwnership, OwnershipState
from test_control_lease import ManualClock
from app.sessions.maintenance import DeveloperMaintenance, pin_hash

HOST = "192.168.10.2:8000"
ORIGIN = "https://" + HOST


class MaintenanceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        with patch.dict(os.environ, {"YORIK_PREVIEW_ORIGIN": "", "YORIK_PREVIEW_ISOLATED_POWER": ""}):
            self.access = PreviewAccess()
            self.maintenance = DeveloperMaintenance()
        self.access.origin = ORIGIN
        self.access.host = HOST
        self.access.network = ipaddress.IPv4Network("192.168.10.0/24")
        self.token, self.other = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        self.access.sessions = {self.token: Session(Role.INSPECTOR, time.monotonic() + 60),
                                self.other: Session(Role.OBSERVER, time.monotonic() + 60)}
        self.maintenance.isolated_enabled = True
        self.clock=ManualClock()
        self.access.ownership=ControlOwnership(self.access._session_is_current,clock=self.clock.clock,schedule=self.clock.schedule)
        self.maintenance.control_ready=lambda session: True
        self.salt = b"x"*16
        self.access.developer_pin.verifier = (self.salt, pin_hash("123456", self.salt))
        self.os_request = AsyncMock(return_value=True)
        self.patch = patch("app.sessions.maintenance.request_os_power", self.os_request)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def request(self, data=None, *, token=None, origin=ORIGIN, duplicate=False):
        headers = [(b"host", HOST.encode()), (b"content-type", b"application/json")]
        if origin is not None:
            headers.append((b"origin", origin.encode()))
        if duplicate:
            headers.append((b"origin", ORIGIN.encode()))
        if token is not None:
            headers.append((b"cookie", f"{COOKIE}={token}".encode()))
        async def receive():
            return {"type":"http.request","body":json.dumps(data).encode(),"more_body":False}
        return Request({"type":"http","method":"POST","scheme":"https","path":"/","headers":headers,
                        "client":("192.168.10.3",123),"server":("192.168.10.2",8000)}, receive)

    async def authorize(self, token=None):
        self.access.developer_pin.next_attempt = 0
        previous = token or self.token
        if previous==self.token and self.access.ownership.snapshot().state==OwnershipState.FREE:
            self.access.ownership.admit_initial_inspector(self.access.sessions[previous],generation=self.access.ownership.snapshot().generation)
        result = await self.maintenance.authorize(self.request({"pin":"123456"},token=previous),self.access)
        if "set-cookie" in result.headers:
            new_token = result.headers["set-cookie"].split(";", 1)[0].split("=", 1)[1]
            if previous == self.token:
                self.token = new_token
            else:
                self.other = new_token
        return result

    def power_data(self, action="reboot"):
        view=self.access.ownership.snapshot()
        return {"action":action,"generation":view.generation,"lease_id":view.lease_id}

    async def power(self, token=None, **kwargs):
        return await self.maintenance.power(self.request(self.power_data(),token=token or self.token,**kwargs),self.access)

    async def test_capture_conflicts_before_power_admission(self):
        self.assertEqual((await self.authorize()).status_code, 200)
        gate = Mock(conflict_probe=AsyncMock(return_value=False), conflict_current=Mock(return_value=True))
        self.maintenance.capture_gate = gate
        self.assertEqual((await self.power()).status_code, 409)
        gate.conflict_probe.return_value = True
        gate.conflict_current.return_value = False
        self.assertEqual((await self.power()).status_code, 409)
        self.os_request.assert_not_awaited()
        self.assertIsNone(self.maintenance.power_state)

    async def test_default_off_and_loopback(self):
        verifier = self.access.developer_pin.verifier
        self.access.developer_pin.verifier = None
        self.assertEqual((await self.authorize()).status_code,403)
        self.access.developer_pin.verifier = verifier
        self.access.origin = None
        self.assertEqual((await self.authorize()).status_code,403)
        self.os_request.assert_not_awaited()

    async def test_requires_base_session_and_origin(self):
        for req in (self.request({"pin":"123456"}), self.request({"pin":"123456"},token=self.token,origin=None),
                    self.request({"pin":"123456"},token=self.token,origin="https://other.invalid"),
                    self.request({"pin":"123456"},token=self.token,duplicate=True)):
            self.assertEqual((await self.maintenance.authorize(req,self.access)).status_code,403)
        self.assertEqual((await self.power()).status_code,403)
        self.os_request.assert_not_awaited()

    async def test_grant_exclusive_and_revoked_with_session(self):
        self.assertEqual((await self.authorize()).status_code,200)
        self.assertEqual((await self.authorize(self.other)).status_code,409)
        self.assertEqual((await self.power(self.other)).status_code,403)
        self.access.sessions.pop(self.token)
        self.assertEqual((await self.power()).status_code,403)
        self.assertEqual((await self.authorize(self.other)).status_code,200)
        self.os_request.assert_not_awaited()

    @expected_logs("app.sessions.preview", *[("WARNING", "DEVELOPER authorization denied")]*4,
                   ("WARNING", "DEVELOPER PIN attempts locked"))
    async def test_rate_limit_and_lockout(self):
        for i in range(5):
            self.access.developer_pin.next_attempt = 0
            result = await self.maintenance.authorize(self.request({"pin":"000000"},token=self.token),self.access)
            self.assertEqual(result.status_code,401 if i<4 else 429)
        self.assertEqual((await self.authorize()).status_code,429)
        self.os_request.assert_not_awaited()

    @expected_logs('app.sessions.maintenance',
                   ('WARNING', 'Isolated Pi power request admitted: reboot'),
                   ('WARNING', 'Isolated Pi power request result: POWER_ACCEPTED'),
                   )
    async def test_inspector_lease_required_and_generation_fenced(self):
        self.assertEqual((await self.power()).status_code,403)
        owner=self.access.sessions[self.token]
        self.assertTrue(self.access.ownership.admit_initial_inspector(owner,generation=self.access.ownership.snapshot().generation))
        data=self.power_data()
        self.assertEqual((await self.maintenance.power(self.request({**data,"generation":"old"},token=self.token),self.access)).status_code,403)
        self.maintenance.control_ready=lambda session: False
        self.assertEqual((await self.power()).status_code,403)
        self.maintenance.control_ready=lambda session: True
        self.assertEqual((await self.power()).status_code,202)
        self.os_request.assert_awaited_once_with("reboot")

    @expected_logs('app.sessions.maintenance',
                   ('WARNING', 'Isolated Pi power request admitted: reboot'),
                   ('WARNING', 'Isolated Pi power request result: POWER_ACCEPTED'),
                   )
    async def test_invalid_operation_and_single_dispatch(self):
        await self.authorize()
        for data in ({"action":"shell"}, {"action":[]}, {"action":"reboot","extra":True}, {"action":"reboot"*800}):
            result = await self.maintenance.power(self.request(data,token=self.token),self.access)
            self.assertEqual(result.status_code,400)
        self.assertEqual((await self.power(origin=None)).status_code,403)
        self.assertEqual((await self.power()).status_code,202)
        self.assertEqual((await self.power()).status_code,409)
        self.os_request.assert_awaited_once_with("reboot")

    @expected_logs('app.sessions.maintenance',
                   ('WARNING', 'Isolated Pi power request admitted: shutdown'),
                   ('WARNING', 'Isolated Pi power request result: POWER_UNCONFIRMED'),
                   )
    async def test_failed_or_uncertain_never_replayed(self):
        await self.authorize()
        self.os_request.return_value = False
        result = await self.maintenance.power(self.request(self.power_data("shutdown"),token=self.token),self.access)
        self.assertEqual((result.status_code,json.loads(result.body)["state"]),(503,"POWER_UNCONFIRMED"))
        self.assertEqual((await self.power()).status_code,409)
        self.os_request.assert_awaited_once_with("shutdown")

    @expected_logs('app.sessions.maintenance',
                   ('WARNING', 'Isolated Pi power request admitted: reboot'),
                   ('WARNING', 'Isolated Pi power request result: POWER_ACCEPTED'),
                   )
    async def test_concurrent_request_and_lost_waiter(self):
        await self.authorize()
        entered, release = asyncio.Event(), asyncio.Event()
        async def slow(action):
            entered.set()
            await release.wait()
            return True
        self.os_request.side_effect = slow
        first = asyncio.create_task(self.power())
        await entered.wait()
        self.assertEqual((await self.power()).status_code,409)
        first.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await first
        release.set()
        await self.maintenance.task
        self.assertEqual(self.maintenance.power_state,"POWER_ACCEPTED")
        self.os_request.assert_awaited_once_with("reboot")

    @expected_logs('app.sessions.maintenance',
                   ('WARNING', 'Isolated Pi power request admitted: reboot'),
                   ('WARNING', 'Isolated Pi power request result: POWER_ACCEPTED'),
                   )
    async def test_main_middleware_routes_remain_protected(self):
        from app import main
        async def call(path, token=None):
            sent=[]
            req=self.request(self.power_data(),token=token)
            scope={**req.scope,"path":path,"raw_path":path.encode(),"query_string":b"","root_path":"","http_version":"1.1"}
            events=asyncio.Queue()
            events.put_nowait({"type":"http.request","body":json.dumps(self.power_data()).encode(),"more_body":False})
            async def send(event): sent.append(event)
            await main.app(scope,events.get,send)
            return next(e["status"] for e in sent if e["type"]=="http.response.start")
        with patch.object(main,"access",self.access), patch.object(main,"maintenance",self.maintenance):
            self.assertEqual(await call(main.MAINTENANCE_PATH+"/power"),401)
            self.assertEqual(await call(main.MAINTENANCE_PATH+"/power",self.token),403)
            self.assertEqual(await call("/api/v1/development/arbitrary",self.token),403)
            await self.authorize()
            self.assertEqual(await call(main.MAINTENANCE_PATH+"/power",self.token),202)
        self.os_request.assert_awaited_once_with("reboot")


class OsPowerDiagnosticsTests(unittest.IsolatedAsyncioTestCase):
    async def test_fixed_command_reports_os_failure_without_retry(self):
        from app.sessions.maintenance import request_os_power
        process = AsyncMock()
        process.returncode = 1
        process.communicate.return_value = (None, b"Access denied")
        with patch("app.sessions.maintenance.asyncio.create_subprocess_exec", return_value=process) as spawn:
            with self.assertLogs("app.sessions.maintenance", level="WARNING") as logs:
                self.assertFalse(await request_os_power("reboot"))
            self.assertIn("Access denied", logs.output[0])
            spawn.assert_awaited_once()
            self.assertEqual(spawn.call_args.args[-3:], ("Reboot", "b", "false"))
