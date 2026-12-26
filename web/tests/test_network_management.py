"""Network UI adapter: mock OS dispatch; verify real Preview role/origin boundaries."""
import asyncio
import ipaddress
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
import time
import unittest
from unittest.mock import AsyncMock, Mock, patch

from fastapi import Request
from app.sessions.preview import COOKIE, PreviewAccess, Role, Session
from app.sessions import network_management as api

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "deployment/network"))
import publish_status

HOST = "192.168.10.1:8000"
ORIGIN = "https://" + HOST
ID = "9e7b2bcd-5c28-4094-aa4d-bb9e7fa636ed"
BOOT = Path("/proc/sys/kernel/random/boot_id").read_text().strip()


def identity(profile):
    return {"profile": profile, "uuid": ID}


def projection(*, pending=None, confirmed="development", recovery=None):
    state = {"confirmed": identity(confirmed), "recovery": identity(recovery) if recovery else None,
             "pending": pending}
    return publish_status.make_status(state, {"development": ID, "standalone": ID, "office": None},
                                      ORIGIN, {}, BOOT)


def waiting():
    return {"id": ID, "boot": BOOT, "deadline": time.monotonic() + 285,
            "source": identity("development"), "target": identity("standalone"),
            "phase": "awaiting_confirmation", "previous_env": "PRIVATE_VALUE"}


class NetworkManagementTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        with patch.dict(os.environ, {"YORIK_PREVIEW_ORIGIN": "", "YORIK_PREVIEW_NETWORK_MANAGEMENT": ""}):
            self.access = PreviewAccess()
            self.adapter = api.NetworkManagement()
        self.access.origin, self.access.host = ORIGIN, HOST
        self.access.network = ipaddress.IPv4Network("192.168.10.0/24")
        self.adapter.enabled = True
        self.tokens = {}
        for role in Role:
            token = secrets.token_urlsafe(32)
            self.tokens[role] = token
            self.access.sessions[token] = Session(role, time.monotonic() + 60)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.file = Path(self.temp.name) / "status.json"
        p = patch.object(api, "STATUS", self.file)
        p.start(); self.addCleanup(p.stop)
        self.write(projection())
        self.worker = AsyncMock(return_value=True)
        p = patch.object(api, "start_worker", self.worker)
        p.start(); self.addCleanup(p.stop)

    def write(self, data):
        self.file.write_text(json.dumps(data))

    def request(self, data=None, role=Role.DEVELOPER, origin=ORIGIN, duplicate=False):
        headers = [(b"host", HOST.encode()), (b"content-type", b"application/json")]
        if origin is not None:
            headers.append((b"origin", origin.encode()))
        if duplicate:
            headers.append((b"origin", ORIGIN.encode()))
        if role is not None:
            headers.append((b"cookie", f"{COOKIE}={self.tokens[role]}".encode()))
        async def receive():
            return {"type": "http.request", "body": json.dumps(data).encode(), "more_body": False}
        return Request({"type":"http","method":"POST","scheme":"https","path":"/","headers":headers,
                        "client":("192.168.10.11",123),"server":("192.168.10.1",8000)}, receive)

    async def test_capture_conflicts_switch_not_confirmation(self):
        gate = Mock(conflict_probe=AsyncMock(return_value=False), conflict_current=Mock(return_value=True))
        self.adapter.capture_gate = gate
        req = self.request({"profile": "standalone"})
        self.assertEqual((await self.adapter.action(req, self.access, "switch")).status_code, 409)
        gate.conflict_probe.return_value = True
        gate.conflict_current.return_value = False
        self.assertEqual((await self.adapter.action(self.request({"profile": "standalone"}), self.access, "switch")).status_code, 409)
        self.worker.assert_not_awaited()
        self.write(projection(pending=waiting()))
        self.assertEqual((await self.adapter.action(self.request({"id": ID}), self.access, "confirm")).status_code, 202)
        self.worker.assert_awaited_once_with(f"yorik-network-confirm@{ID}.service")

    async def test_capture_probe_requires_stable_root_projection_and_units(self):
        def output(active="inactive", job="0"):
            return "\n\n".join(f"Id={unit}\nLoadState=loaded\nActiveState={active}\nJob={job}\nExecMainStartTimestampMonotonic=0"
                               for unit in api.CAPTURE_NETWORK_UNITS)
        with patch.object(api.subprocess, "run", return_value=Mock(stdout=output())) as systemctl:
            self.assertTrue(await self.adapter.capture_probe(ORIGIN))
            self.adapter._switch_handoff_ns = time.time_ns()
            self.assertFalse(await self.adapter.capture_probe(ORIGIN))
            self.write(projection())
            self.assertTrue(await self.adapter.capture_probe(ORIGIN))
            systemctl.return_value.stdout = output(active="activating")
            self.assertFalse(await self.adapter.capture_probe(ORIGIN))
            systemctl.return_value.stdout = output(job="123")
            self.assertFalse(await self.adapter.capture_probe(ORIGIN))
            systemctl.return_value.stdout = output()
            self.write(projection(pending=waiting()))
            self.assertFalse(await self.adapter.capture_probe(ORIGIN))

    async def test_operational_native_status_without_direct_commands(self):
        self.access.native = Mock(available=True)
        self.adapter.enabled = False
        with patch.dict(os.environ, {"YORIK_SCH_REQUIRED":"1","YORIK_PREVIEW_ORIGIN":ORIGIN,
                                    "YORIK_PREVIEW_NETWORK_MANAGEMENT":"0"}):
            from app.api.network import profile_status
            self.assertEqual(profile_status()["active"], "development")
            response = self.adapter.status(self.request(),self.access)
            self.assertEqual(response.status_code,200)
            self.assertIs(json.loads(response.body)["command_enabled"],False)
            for role in (Role.INSPECTOR,Role.OBSERVER):
                self.assertEqual(self.adapter.status(self.request(role=role),self.access).status_code,403)
            for kind,body in (("switch",{"profile":"standalone"}),("confirm",{"id":ID})):
                response=await self.adapter.action(self.request(body),self.access,kind)
                self.assertEqual(response.status_code,403)
            self.worker.assert_not_awaited()

    async def test_roles_and_origin(self):
        for role in (None, Role.INSPECTOR, Role.OBSERVER):
            req=self.request({"profile":"standalone"},role)
            self.assertEqual(self.adapter.status(req,self.access).status_code,403)
            self.assertEqual((await self.adapter.action(req,self.access,"switch")).status_code,403)
        for kwargs in ({"origin":None},{"origin":"https://other.invalid"},{"duplicate":True}):
            req=self.request({"profile":"standalone"},**kwargs)
            self.assertEqual((await self.adapter.action(req,self.access,"switch")).status_code,403)
        self.worker.assert_not_awaited()

    async def test_default_off_and_revocation(self):
        self.adapter.enabled=False
        req=self.request({"profile":"standalone"})
        self.assertEqual((await self.adapter.action(req,self.access,"switch")).status_code,403)
        self.adapter.enabled=True
        self.access.sessions.clear()
        self.assertEqual((await self.adapter.action(req,self.access,"switch")).status_code,403)
        self.worker.assert_not_awaited()

    async def test_switch_admits_fixed_profile_only(self):
        for body,code in [({"profile":"office"},409),({"profile":"development"},409),
                          ({"profile":"evil.service"},400),({"profile":"standalone","unit":"x"},400)]:
            self.assertEqual((await self.adapter.action(self.request(body),self.access,"switch")).status_code,code)
        self.worker.assert_not_awaited()
        result=await self.adapter.action(self.request({"profile":"standalone"}),self.access,"switch")
        self.assertEqual(result.status_code,202)
        self.worker.assert_awaited_once_with("yorik-network-switch@standalone.service")

    async def test_confirm_requires_matching_unexpired_pending(self):
        self.write(projection(pending=waiting()))
        self.assertNotIn("PRIVATE_VALUE",self.file.read_text())
        response=self.adapter.status(self.request(),self.access)
        self.assertEqual(response.status_code,200)
        data=json.loads(response.body)
        self.assertFalse(data["hardware_dispatch"])
        self.assertNotIn("deadline",data["pending"])
        self.assertEqual(data["pending"]["id"],ID)
        self.assertGreater(data["pending"]["remaining_seconds"], 280)
        self.assertLessEqual(data["pending"]["remaining_seconds"], 300)
        self.assertEqual((await self.adapter.action(self.request({"profile":"development"}),self.access,"switch")).status_code,409)
        self.assertEqual((await self.adapter.action(self.request({"id":"00000000-0000-0000-0000-000000000000"}),self.access,"confirm")).status_code,409)
        self.worker.assert_not_awaited()
        self.assertEqual((await self.adapter.action(self.request({"id":ID}),self.access,"confirm")).status_code,202)
        self.worker.assert_awaited_once_with(f"yorik-network-confirm@{ID}.service")
        p=waiting();p["deadline"]=time.monotonic()-1
        self.write(projection(pending=p))
        self.worker.reset_mock()
        self.assertEqual((await self.adapter.action(self.request({"id":ID}),self.access,"confirm")).status_code,409)
        self.worker.assert_not_awaited()

    async def test_failed_or_malformed_status_fails_closed(self):
        for data in ({}, {**projection(),"boot_id":"old"}, {**projection(),"origin":"https://192.168.9.1:8000"}):
            self.write(data)
            self.assertEqual(self.adapter.status(self.request(),self.access).status_code,503)
            self.assertEqual((await self.adapter.action(self.request({"profile":"standalone"}),self.access,"switch")).status_code,503)
        self.worker.assert_not_awaited()

    async def test_worker_outcome_is_not_completion(self):
        self.worker.return_value=False
        r=await self.adapter.action(self.request({"profile":"standalone"}),self.access,"switch")
        self.assertEqual(r.status_code,503)
        self.assertEqual(json.loads(r.body)["state"],"NETWORK_UNCONFIRMED")

    async def test_power_and_concurrent_request_block(self):
        req=self.request({"profile":"standalone"})
        self.assertEqual((await self.adapter.action(req,self.access,"switch",power_pending=True)).status_code,409)
        self.adapter.busy=True
        self.assertEqual((await self.adapter.action(self.request({"profile":"standalone"}),self.access,"switch")).status_code,409)
        self.worker.assert_not_awaited()

    async def test_real_routes_and_middleware(self):
        from app import main
        path = "/api/v1/development/network-management"
        async def call(method, route, role, data=None):
            req=self.request(data,role)
            scope={**req.scope,"method":method,"path":route,"raw_path":route.encode(),
                   "query_string":b"","root_path":"","http_version":"1.1"}
            events=asyncio.Queue()
            events.put_nowait({"type":"http.request","body":json.dumps(data).encode(),"more_body":False})
            sent=[]
            async def send(event):
                sent.append(event)
            await main.app(scope,events.get,send)
            return next(e for e in sent if e["type"]=="http.response.start")
        with patch.object(main, "access", self.access), patch.object(main, "network_management", self.adapter):
            for role in (Role.INSPECTOR, Role.OBSERVER):
                self.assertEqual((await call("GET",path,role))["status"],403)
                self.assertEqual((await call("POST",path+"/switch",role,{"profile":"standalone"}))["status"],403)
            role=Role.DEVELOPER
            result=await call("GET",path,role)
            self.assertEqual(result["status"],200)
            self.assertIn((b"cache-control",b"no-store"),result["headers"])
            self.assertEqual((await call("POST",path+"/switch",role,{"profile":"standalone"}))["status"],202)
            self.worker.assert_awaited_once_with("yorik-network-switch@standalone.service")
            self.assertEqual((await call("POST",path+"/arbitrary",role,{}))["status"],403)

    def test_read_only_profile_projection_has_no_management_metadata(self):
        from app.api.network import profile_status
        with patch.dict(os.environ, {"YORIK_PREVIEW_NETWORK_MANAGEMENT":"1","YORIK_PREVIEW_ORIGIN":ORIGIN}):
            self.write(projection(pending=waiting()))
            self.assertEqual(profile_status(), {"active":"standalone","confirmed":"development","phase":"PENDING"})
            self.write(projection(confirmed="standalone"))
            self.assertEqual(profile_status(), {"active":"standalone","confirmed":"standalone","phase":"STABLE"})
            self.write({**projection(), "boot_id":"old"})
            self.assertIsNone(profile_status())
        with patch.dict(os.environ, {"YORIK_PREVIEW_NETWORK_MANAGEMENT":"0"}):
            self.assertIsNone(profile_status())

    def test_projection_preserves_known_endpoint_and_filter(self):
        old=projection()
        old["origins"]["office"]="https://evil.invalid:8000"
        view=publish_status.make_status({"confirmed":identity("standalone"),"pending":None},
            {"development":ID,"standalone":ID,"office":None},ORIGIN,old,BOOT)
        self.assertEqual(view["origins"]["development"],ORIGIN)
        self.assertNotIn("office",view["origins"])
        self.assertEqual(view["current"],"standalone")


if __name__ == "__main__":
    unittest.main()
