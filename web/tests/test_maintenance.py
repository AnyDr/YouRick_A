"""Retired Web power endpoints cannot dispatch, even with old opt-in flags."""
import ipaddress
import os
import secrets
import time
import unittest
from unittest.mock import AsyncMock, Mock, patch

from app.sessions.preview import PreviewAccess, Role, Session
from app.sessions.maintenance import DeveloperMaintenance
import test_role_sessions as roles


class MaintenanceTests(unittest.IsolatedAsyncioTestCase):
    request = roles.RoleSessionTests.request

    async def test_retired_power_and_authorize_for_every_role(self):
        for native in (None, Mock(available=True)):
            with patch.dict(os.environ, {"YORIK_PREVIEW_ORIGIN": "",
                                         "YORIK_PREVIEW_ISOLATED_POWER": "1",
                                         "YORIK_PREVIEW_NETWORK_MANAGEMENT": "1"}):
                access = PreviewAccess(native=native)
                access.origin, access.host = roles.ORIGIN, roles.HOST
                access.network = ipaddress.IPv4Network("192.168.10.0/24")
                adapter = DeveloperMaintenance()
                with patch("asyncio.create_subprocess_exec", new_callable=AsyncMock) as spawn:
                    for role in Role:
                        token = secrets.token_urlsafe(32)
                        access.sessions[token] = Session(role, time.monotonic() + 60)
                        self.assertEqual(adapter.status(self.request(token=token),access).status_code,200)
                        for data in ({"action":"reboot", "generation":"x", "lease_id":"y"},
                                     {"action":"shutdown"}):
                            result=await adapter.power(self.request(data,token=token),access)
                            self.assertEqual(result.status_code,403)
                        result=await adapter.authorize(self.request({"pin":"123456"},token=token),access)
                        self.assertEqual(result.status_code,403)
                        self.assertIs(access.sessions[token].role,role)
                    self.assertEqual((await adapter.power(self.request({"action":"reboot"}),access)).status_code,403)
                    spawn.assert_not_awaited()

    async def test_developer_pin_lockout_survives_removal_of_power_authorize_alias(self):
        from app.sessions.preview import pin_hash
        with patch.dict(os.environ, {"YORIK_PREVIEW_ORIGIN": ""}):
            access = PreviewAccess(native=Mock(available=True))
        access.origin, access.host = roles.ORIGIN, roles.HOST
        access.network = ipaddress.IPv4Network("192.168.10.0/24")
        token = secrets.token_urlsafe(32)
        access.sessions[token] = Session(Role.INSPECTOR, time.monotonic()+60)
        salt = b"x"*16
        access.developer_pin.verifier = (salt, pin_hash("123456", salt))
        with self.assertLogs("app.sessions.preview", level="WARNING") as logs:
            for i in range(5):
                access.developer_pin.next_attempt = 0
                result = await access.authorize_developer(self.request({"pin":"000000"}, token=token))
                self.assertEqual(result.status_code, 401 if i < 4 else 429)
        self.assertIn("DEVELOPER PIN attempts locked", logs.output[-1])
        self.assertEqual((await access.authorize_developer(
            self.request({"pin":"123456"}, token=token))).status_code, 429)
