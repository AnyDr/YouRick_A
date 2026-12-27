"""Read-only network adapter and retired direct action boundary."""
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
        owner = patch.object(api, "STATUS_OWNER", os.getuid())
        owner.start(); self.addCleanup(owner.stop)
        self.write(projection())
        self.access.native = Mock(available=True)
        p = patch.dict(os.environ, {"YORIK_SCH_REQUIRED":"1"})
        p.start(); self.addCleanup(p.stop)

    @staticmethod
    def write_fixture(path, raw):
        # The real root publisher fchmods every new file to 0644 before
        # publishing it. Do the same; never depend on the caller's umask.
        with path.open("wb") as file:
            file.write(raw)
            file.flush()
            os.fchmod(file.fileno(), 0o644)

    def write(self, data):
        self.write_fixture(self.file, json.dumps(data).encode("utf-8"))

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

    async def test_operational_native_status_without_direct_commands(self):
        self.access.native = Mock(available=True)
        with patch.dict(os.environ, {"YORIK_SCH_REQUIRED":"1","YORIK_PREVIEW_ORIGIN":ORIGIN,
                                    "YORIK_PREVIEW_NETWORK_MANAGEMENT":"0"}):
            response = self.adapter.status(self.request(),self.access)
            self.assertEqual(response.status_code,200)
            self.assertIs(json.loads(response.body)["command_enabled"],False)
            for role in (Role.INSPECTOR,Role.OBSERVER):
                self.assertEqual(self.adapter.status(self.request(role=role),self.access).status_code,403)
            for kind,body in (("switch",{"profile":"standalone"}),("confirm",{"id":ID})):
                response=await self.adapter.action(self.request(body),self.access,kind)
                self.assertEqual(response.status_code,403)

    async def test_live_sch_admission_and_revision_fence(self):
        self.access.native=Mock(available=True,namespace="LIVE",network=AsyncMock(return_value="NETWORK_ACCEPTED"))
        version=json.loads(self.adapter.status(self.request(),self.access).body)["status_revision"]
        body={"profile":"standalone","status_revision":version,"generation":ID,"lease_id":ID}
        self.assertIs(json.loads(self.adapter.status(self.request(),self.access).body)["command_enabled"],True)
        self.assertEqual((await self.adapter.action(self.request(body,role=Role.INSPECTOR),self.access,"switch")).status_code,403)
        self.assertEqual((await self.adapter.action(self.request(body,origin=None),self.access,"switch")).status_code,403)
        self.assertEqual((await self.adapter.action(self.request({**body,"status_revision":"stale"}),self.access,"switch")).status_code,409)
        self.assertEqual((await self.adapter.action(self.request({**body,"profile":"office"}),self.access,"switch")).status_code,409)
        self.access.native.network.assert_not_awaited()
        result=await self.adapter.action(self.request(body),self.access,"switch")
        self.assertEqual(result.status_code,202)
        self.access.native.network.assert_awaited_once()
        self.assertEqual(self.access.native.network.await_args.args[3:],(False,"standalone",version))
        self.write(projection(pending=waiting()))
        version=json.loads(self.adapter.status(self.request(),self.access).body)["status_revision"]
        confirmation={"id":ID,"status_revision":version,"generation":ID,"lease_id":ID}
        result=await self.adapter.action(self.request(confirmation),self.access,"confirm")
        self.assertEqual(result.status_code,202)
        self.assertEqual(self.access.native.network.await_args.args[3:],(True,ID,version))

    async def test_open_file_revision_correlates_details_and_rejects_unsafe_sources(self):
        initial = self.adapter.status(self.request(),self.access)
        self.assertEqual(initial.status_code, 200)
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o644)
        first = json.loads(initial.body)["status_revision"]
        self.assertEqual(first, api.status_revision(self.file.stat()))
        self.assertEqual(first, json.loads(self.adapter.status(self.request(),self.access).body)["status_revision"])
        # Root publishes by replacing the file; same content can still have a new revision.
        replacement = self.file.with_name("next.json")
        self.write_fixture(replacement, self.file.read_bytes())
        replacement.replace(self.file)
        second = json.loads(self.adapter.status(self.request(),self.access).body)["status_revision"]
        self.assertNotEqual(first, second)
        # Replacement between read and pathname identity check must fail closed.
        self.write_fixture(replacement, self.file.read_bytes())
        original_stat = os.stat
        def replace_before_check(path, *args, **kwargs):
            if kwargs.get("dir_fd") is not None and path == self.file.name:
                os.replace(replacement, self.file)
            return original_stat(path, *args, **kwargs)
        with patch.object(api.os, "stat", side_effect=replace_before_check):
            self.assertEqual(self.adapter.status(self.request(),self.access).status_code,503)
        for unsafe in (0o664, 0o646, 0o666):
            self.file.chmod(unsafe)
            self.assertEqual(self.adapter.status(self.request(),self.access).status_code,503)
        self.file.chmod(0o644)
        self.file.rename(replacement)
        self.file.symlink_to(replacement)
        self.assertEqual(self.adapter.status(self.request(),self.access).status_code,503)
        self.file.unlink()
        self.assertEqual(self.adapter.status(self.request(),self.access).status_code,503)

    async def test_roles_and_origin(self):
        for role in (None, Role.INSPECTOR, Role.OBSERVER):
            req=self.request({"profile":"standalone"},role)
            self.assertEqual(self.adapter.status(req,self.access).status_code,403)
            self.assertEqual((await self.adapter.action(req,self.access,"switch")).status_code,403)
        for kwargs in ({"origin":None},{"origin":"https://other.invalid"},{"duplicate":True}):
            req=self.request({"profile":"standalone"},**kwargs)
            self.assertEqual((await self.adapter.action(req,self.access,"switch")).status_code,403)

    async def test_pending_projection_and_denied_confirmation(self):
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
        for kind, body in (("switch", {"profile":"development"}), ("confirm", {"id":ID})):
            self.assertEqual((await self.adapter.action(self.request(body),self.access,kind)).status_code,403)
        p=waiting();p["deadline"]=time.monotonic()-1
        self.write(projection(pending=p))
        self.assertEqual(json.loads(self.adapter.status(self.request(),self.access).body)["pending"]["remaining_seconds"],0)

    async def test_failed_or_malformed_status_fails_closed(self):
        for data in ({}, {**projection(),"boot_id":"old"}, {**projection(),"origin":"https://192.168.9.1:8000"}):
            self.write(data)
            self.assertEqual(self.adapter.status(self.request(),self.access).status_code,503)
            self.assertEqual((await self.adapter.action(self.request({"profile":"standalone"}),self.access,"switch")).status_code,403)

    async def test_real_routes_and_middleware(self):
        # Main imports the real deployment config at module initialization.
        # The synthetic native fixture is installed only after that import.
        with patch.dict(os.environ, {"YORIK_SCH_REQUIRED":"0"}):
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
            await asyncio.wait_for(main.app(scope,events.get,send), 3)
            return next(e for e in sent if e["type"]=="http.response.start")
        with patch.object(main, "access", self.access), patch.object(main, "network_management", self.adapter):
            for role in (Role.INSPECTOR, Role.OBSERVER):
                self.assertEqual((await call("GET",path,role))["status"],403)
                self.assertEqual((await call("POST",path+"/switch",role,{"profile":"standalone"}))["status"],403)
            role=Role.DEVELOPER
            result=await call("GET",path,role)
            self.assertEqual(result["status"],200)
            self.assertIn((b"cache-control",b"no-store"),result["headers"])
            self.assertEqual((await call("POST",path+"/switch",role,{"profile":"standalone"}))["status"],403)
            self.assertEqual((await call("POST",path+"/confirm",role,{"id":ID}))["status"],403)
            self.assertEqual((await call("POST",path+"/arbitrary",role,{}))["status"],403)

    async def test_stale_opt_in_with_no_native_authority_cannot_dispatch(self):
        self.access.native = None
        with patch.dict(os.environ, {"YORIK_SCH_REQUIRED":"0", "YORIK_PREVIEW_NETWORK_MANAGEMENT":"1"}):
            self.assertEqual(self.adapter.status(self.request(), self.access).status_code,403)
            for kind, data in (("switch", {"profile":"standalone"}), ("confirm", {"id":ID})):
                self.assertEqual((await self.adapter.action(self.request(data),self.access,kind)).status_code,403)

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
