"""A02–A05: sessions, permissions and logical ownership; no physical OS calls."""
import asyncio
import ipaddress
import json
import os
import time
import unittest
from expected_logs import expected_logs
from unittest.mock import patch, AsyncMock

from fastapi import Request
from app.sessions.preview import COOKIE, PreviewAccess, Role, Session, pin_hash
from app.sessions.maintenance import DeveloperMaintenance
from app.sessions.ownership import ControlOwnership, OwnershipState
from test_control_lease import ManualClock
from app.sessions.state import StateConnections
from test_state_connection import SocketPeer
from sdh_fixture import fixture_gateway

HOST = "192.168.10.2:8000"
ORIGIN = "https://" + HOST


class RoleSessionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        with patch.dict(os.environ, {"YORIK_PREVIEW_ORIGIN": "", "YORIK_PREVIEW_ISOLATED_POWER": ""}):
            self.access = PreviewAccess()
            self.maintenance = DeveloperMaintenance()
        # Real PIN/session lifecycle; deterministic lease timing independent of host load.
        self.lease_clock = ManualClock()
        self.access.ownership = ControlOwnership(self.access._session_is_current,
                                                  clock=self.lease_clock.clock,
                                                  schedule=self.lease_clock.schedule)
        self.access.origin = ORIGIN
        self.access.host = HOST
        self.access.network = ipaddress.IPv4Network("192.168.10.0/24")
        # Use real hashes once per fixture; production verifier settings unchanged.
        salt = b"x"*16
        self.access.inspector_pin.verifier = (salt, pin_hash("111111", salt))
        self.access.developer_pin.verifier = (salt, pin_hash("222222", salt))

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

    async def login(self, pin="111111", **kwargs):
        self.access.inspector_pin.next_attempt = 0
        return await self.access.login(self.request({"pin":pin}, **kwargs))

    async def elevate(self, token, pin="222222"):
        self.access.developer_pin.next_attempt = 0
        return await self.access.authorize_developer(self.request({"pin":pin},token=token))

    def token(self, response, role):
        self.assertEqual(response.status_code,200)
        self.assertEqual(json.loads(response.body)["role"],role)
        cookie = response.headers["set-cookie"]
        for flag in ("Secure", "HttpOnly", "SameSite=strict", "Path=/"):
            self.assertIn(flag.lower(),cookie.lower())
        value = cookie.split(";",1)[0].split("=",1)[1]
        self.assertEqual(len(value),43)
        self.assertEqual(self.access.role(self.request(token=value)),role)
        return value

    async def test_roles_and_capacity_no_eviction(self):
        inspector = self.token(await self.login(),Role.INSPECTOR)
        denied = await self.login()
        self.assertEqual((denied.status_code,json.loads(denied.body)["state"]),(409,"INSPECTOR_OCCUPIED"))
        observers = [self.token((await self.access.observe(self.request())),Role.OBSERVER) for _ in range(3)]
        self.assertEqual((await self.access.observe(self.request())).status_code,409)
        developer = self.token(await self.elevate(observers[0]),Role.DEVELOPER)
        self.assertFalse(self.access.valid_session(self.request(token=observers[0])))
        self.assertEqual((await self.elevate(inspector)).status_code,409)
        self.assertEqual(self.access.role(self.request(token=inspector)),Role.INSPECTOR)
        self.token((await self.access.observe(self.request())),Role.OBSERVER)
        self.assertEqual(len(self.access.sessions),5)
        self.assertEqual(self.access.role(self.request(token=developer)),Role.DEVELOPER)

    @expected_logs('app.sessions.preview',
                   ('WARNING', 'INSPECTOR authorization denied'),
                   ('WARNING', 'DEVELOPER authorization denied'),
                   )
    async def test_pins_are_independent_and_no_role_injection(self):
        self.assertEqual((await self.login("222222")).status_code,401)
        token = self.token(await self.login(),Role.INSPECTOR)
        self.assertEqual((await self.elevate(token,"111111")).status_code,401)
        self.assertEqual(self.access.role(self.request(token=token)),Role.INSPECTOR)
        self.assertEqual((await self.access.login(self.request({"pin":"111111","role":"DEVELOPER"}))).status_code,400)
        for kwargs in ({"origin":None},{"origin":"https://evil.invalid"},{"duplicate":True}):
            self.assertEqual((await self.login(**kwargs)).status_code,403)
            self.assertEqual((await self.access.observe(self.request(**kwargs))).status_code,403)

    async def test_elevation_rotates_without_extending_expiry_and_logout_releases(self):
        token = self.token(await self.login(),Role.INSPECTOR)
        expiry = self.access.sessions[token].expires
        dev = self.token(await self.elevate(token),Role.DEVELOPER)
        self.assertNotEqual(dev,token)
        self.assertNotIn(token,self.access.sessions)
        self.assertEqual(self.access.sessions[dev].expires,expiry)
        # No downgrade via either login path.
        self.assertEqual((await self.login(token=dev)).status_code,409)
        self.assertEqual((await self.access.observe(self.request(token=dev))).status_code,409)
        self.token(await self.login(),Role.INSPECTOR)
        self.assertEqual((await self.access.logout(self.request(token=dev))).status_code,200)
        self.assertFalse(self.access.valid_session(self.request(token=dev)))
        other = self.token((await self.access.observe(self.request())),Role.OBSERVER)
        self.token(await self.elevate(other),Role.DEVELOPER)

    async def test_expiry_prunes_slots_restart_has_no_authority(self):
        token = self.token(await self.login(),Role.INSPECTOR)
        self.access.sessions[token] = Session(Role.INSPECTOR,time.monotonic()-1)
        self.assertFalse(self.access.valid_session(self.request(token=token)))
        new = self.token(await self.login(),Role.INSPECTOR)
        self.assertNotIn(token,self.access.sessions)
        with patch.dict(os.environ,{"YORIK_PREVIEW_ORIGIN":""}):
            restarted = PreviewAccess()
        self.assertFalse(restarted.valid_session(self.request(token=new)))

    async def test_observer_rest_is_live_only_and_shared_registry_unchanged(self):
        from app import main
        token = self.token((await self.access.observe(self.request())),Role.OBSERVER)
        inspector = self.token(await self.login(),Role.INSPECTOR)
        async def call(path, cookie=token):
            sent=[]
            req=self.request(token=cookie)
            scope={**req.scope,"method":"GET","path":path,"raw_path":path.encode(),"query_string":b"","root_path":"","http_version":"1.1"}
            events=asyncio.Queue()
            events.put_nowait({"type":"http.request","body":b"","more_body":False})
            async def send(event): sent.append(event)
            await main.app(scope,events.get,send)
            status = next(e["status"] for e in sent if e["type"]=="http.response.start")
            body = json.loads(b"".join(e.get("body",b"") for e in sent if e["type"]=="http.response.body"))
            return status, body
        with patch.object(main,"access",self.access), patch.object(main,"maintenance",self.maintenance), \
                patch.object(main, "get_data_gateway", return_value=fixture_gateway()):
            self.assertEqual((await call(main.SESSION_PATH))[0],200)
            status, registry = await call(main.REGISTRY_PATH)
            self.assertEqual(status,200)
            view = registry["payload"]
            self.assertEqual(len(view["registry"]["parameters"]),16)
            self.assertEqual(set(view["assignments"].values()),{"LIVE"})
            self.assertEqual({g["id"] for g in view["groups"]},{"computing","storage","network"})
            self.assertEqual((await call("/api/v1/development/data/registry")),(200,view))
            for group,count in (("computing",11),("storage",3),("network",2)):
                status, snapshot = await call("/api/v1/development/data/snapshot/"+group)
                self.assertEqual(status,200)
                self.assertEqual(snapshot["preview_generation"],view["preview_generation"])
                self.assertEqual(len(snapshot["records"]),count)
                self.assertTrue(all(r["source"]=="LIVE" for r in snapshot["records"]))
            for path in (main.MAINTENANCE_PATH,"/api/v1/development/data/snapshot/test","/api/v1/development/computing","/api/v1/unknown"):
                self.assertEqual((await call(path))[0],403)
            status, full = await call(main.REGISTRY_PATH,inspector)
            self.assertEqual(status,200)
            self.assertEqual(len(full["payload"]["registry"]["parameters"]),40)
            self.assertNotEqual(view["preview_generation"],full["payload"]["preview_generation"])
        self.assertEqual((await self.maintenance.power(self.request({"action":"reboot"},token=token),self.access)).status_code,403)

    async def test_observer_wss_rejects_test_and_elevation_replaces_projection(self):
        from app.protocol import encode_message
        token = self.token((await self.access.observe(self.request())),Role.OBSERVER)
        gateway, pool = fixture_gateway(), StateConnections()
        peer=SocketPeer(token=token).start(pool,self.access,lambda:gateway)
        try:
            hello=await peer.hello()
            generation=hello["payload"]["preview_generation"]
            self.assertNotEqual(generation,gateway.generation)
            stream=hello["stream_id"]
            denied=await peer.reply(encode_message("state.subscribe",{"group":"test","interval_ms":None},stream_id=stream))
            self.assertEqual(denied["type"],"state.error")
            self.assertEqual(denied["payload"]["error"]["code"],"UNKNOWN_DATA_GROUP")
            ack=await peer.reply(encode_message("state.subscribe",{"group":"storage","interval_ms":60000},stream_id=stream))
            self.assertEqual(ack["type"],"state.subscription")
            sample=await peer.next_message()
            self.assertEqual(sample["type"],"state.snapshot")
            self.assertEqual(sample["payload"]["preview_generation"],generation)
            self.assertTrue(all(r["source"]=="LIVE" for r in sample["payload"]["records"]))
            resync=await peer.reply(encode_message("state.resync",{"request_id":"observe"},stream_id=stream))
            self.assertEqual(resync["payload"]["request_id"],"observe")
            self.assertEqual(resync["payload"]["preview_generation"],generation)
            dev=self.token(await self.elevate(token),Role.DEVELOPER)
            self.assertEqual(await peer.closed(),1008)
            new=SocketPeer(token=dev).start(pool,self.access,lambda:gateway)
            try:
                new_hello=await new.hello()
                self.assertEqual(new_hello["payload"]["preview_generation"],gateway.generation)
                ack=await new.reply(encode_message("state.subscribe",{"group":"test","interval_ms":None},stream_id=new_hello["stream_id"]))
                self.assertEqual(ack["type"],"state.subscription")
                self.assertEqual(len((await new.next_message())["payload"]["records"]),24)
            finally:
                await new.disconnect()
        finally:
            if not peer.task.done():
                peer.task.cancel()
                await asyncio.gather(peer.task,return_exceptions=True)

    async def test_revocation_during_verification_cannot_restore_authority(self):
        token = self.token((await self.access.observe(self.request())),Role.OBSERVER)
        entered, release = asyncio.Event(), asyncio.Event()
        async def slow_verify(*args):
            entered.set()
            await release.wait()
            return None
        with patch.object(self.access.developer_pin,"verify",side_effect=slow_verify):
            pending = asyncio.create_task(self.elevate(token))
            await entered.wait()
            (await self.access.logout(self.request(token=token)))
            release.set()
            self.assertEqual((await pending).status_code,403)
        self.assertFalse(self.access.sessions)

    async def test_developer_auth_independent_from_power_opt_in(self):
        token = self.token((await self.access.observe(self.request())),Role.OBSERVER)
        dev = self.token(await self.elevate(token),Role.DEVELOPER)
        response = await self.maintenance.power(self.request({"action":"reboot"},token=dev),self.access)
        self.assertEqual(response.status_code,403)

    async def test_concurrent_inspector_login_single_admission(self):
        results = await asyncio.gather(*(self.access.login(self.request({"pin":"111111"})) for _ in range(5)))
        self.assertEqual(sum(r.status_code==200 for r in results),1)
        self.assertTrue(all(r.status_code in (200,409,429) for r in results))
        self.assertEqual(len(self.access.sessions),1)

    async def test_elevation_closes_old_wss_and_new_cookie_reconnects(self):
        token = self.token(await self.login(),Role.INSPECTOR)
        pool = StateConnections()
        gateway = fixture_gateway()
        peer=SocketPeer(token=token).start(pool,self.access,lambda:gateway)
        try:
            hello=await peer.hello()
            developer=self.token(await self.elevate(token),Role.DEVELOPER)
            self.assertEqual(await peer.closed(),1008)
            old=SocketPeer(token=token).start(pool,self.access,lambda:self.fail("Old cookie reached Gateway"))
            self.assertEqual(await old.closed(),1008)
            new=SocketPeer(token=developer).start(pool,self.access,lambda:gateway)
            try:
                restored=await new.hello()
                self.assertNotEqual(hello["stream_id"],restored["stream_id"])
            finally:
                await new.disconnect()
        finally:
            if not peer.task.done():
                peer.task.cancel()
                await asyncio.gather(peer.task,return_exceptions=True)

    async def test_actual_session_routes_and_legacy_power_gate(self):
        from app import main
        async def call(method,path,token=None,data=None):
            sent=[]
            req=self.request(data,token=token)
            scope={**req.scope,"method":method,"path":path,"raw_path":path.encode(),"query_string":b"","root_path":"","http_version":"1.1"}
            events=asyncio.Queue()
            events.put_nowait({"type":"http.request","body":json.dumps(data).encode(),"more_body":False})
            async def send(event): sent.append(event)
            await main.app(scope,events.get,send)
            start=next(e for e in sent if e["type"]=="http.response.start")
            body=json.loads(b"".join(e.get("body",b"") for e in sent if e["type"]=="http.response.body"))
            headers=dict(start["headers"])
            new_cookie=headers.get(b"set-cookie",b"").decode().split(";",1)[0].partition("=")[2]
            return start["status"],body,new_cookie
        root=main.SESSION_PATH
        with (patch.object(main,"access",self.access), patch.object(main,"maintenance",self.maintenance),
              patch.object(main,"get_data_gateway",return_value=fixture_gateway()),
              patch.object(main,"_public_storage_task",None)):
            status,body,inspector=await call("POST",root+"/login",data={"pin":"111111"})
            self.assertEqual((status,body["role"]),(200,"INSPECTOR"))
            status,body,_=await call("GET",root,token=inspector)
            self.assertEqual((status,body["role"]),(200,"INSPECTOR"))
            status,body,observer=await call("POST",root+"/observe")
            self.assertEqual((status,body["role"]),(200,"OBSERVER"))
            self.assertEqual((await call("POST",root+"/developer",data={"pin":"222222"}))[0],401)
            status,body,dev=await call("POST",root+"/developer",token=observer,data={"pin":"222222"})
            self.assertEqual((status,body["role"]),(200,"DEVELOPER"))
            self.assertNotEqual(dev,observer)
            status,body,_=await call("GET",root,token=observer)
            self.assertEqual((status,body["state"],body["storage_available"]),(200,"AUTH_REQUIRED",True))
            self.assertEqual((await call("GET",main.MAINTENANCE_PATH,token=dev))[1]["state"],"DISABLED")
            for token in (inspector,dev):
                for path, data in (("/authorize", {"pin":"222222"}), ("/power", {"action":"reboot"})):
                    self.assertEqual((await call("POST",main.MAINTENANCE_PATH+path,token=token,data=data))[0],403)
            self.assertEqual((await call("POST",root+"/logout",token=dev))[0],200)

    async def test_ownership_explicit_initial_admission_and_no_role_inference(self):
        control = self.access.ownership
        free = control.snapshot()
        inspector = self.token(await self.login(),Role.INSPECTOR)
        observer = self.token((await self.access.observe(self.request())),Role.OBSERVER)
        first = self.access.sessions[inspector]
        guest = self.access.sessions[observer]
        self.assertEqual(control.snapshot(), free)
        self.assertFalse(control.admit_initial_inspector(guest,generation=free.generation))
        forged = Session(Role.INSPECTOR,first.expires,first.session_id)
        self.assertFalse(control.admit_initial_inspector(forged,generation=free.generation))
        self.assertFalse(control.admit_initial_inspector(first,generation="old"))
        self.assertTrue(control.admit_initial_inspector(first,generation=free.generation))
        held = control.snapshot()
        self.assertEqual(held.state,OwnershipState.HELD)
        self.assertEqual(held.owner_session_id,first.session_id)
        self.assertNotEqual(held.owner_session_id,inspector)
        self.assertEqual(held.owner_role,Role.INSPECTOR)
        self.assertNotEqual(held.generation,free.generation)
        self.assertTrue(control.owns(first,generation=held.generation,lease_id=held.lease_id))
        self.assertFalse(control.owns(forged,generation=held.generation,lease_id=held.lease_id))
        self.assertFalse(control.admit_initial_inspector(first,generation=held.generation))
        self.assertEqual(control.snapshot(),held)
        dev = self.token(await self.elevate(observer),Role.DEVELOPER)
        self.assertEqual(control.snapshot(),held)
        self.assertFalse(control.release(self.access.sessions[dev],generation=held.generation,lease_id=held.lease_id))
        (await self.access.logout(self.request(token=dev)))
        self.assertEqual(control.snapshot(),held)

    async def test_ownership_elevation_preserves_owner_and_fences_old_session(self):
        token = self.token(await self.login(),Role.INSPECTOR)
        old = self.access.sessions[token]
        control = self.access.ownership
        self.assertTrue(control.admit_initial_inspector(old,generation=control.snapshot().generation))
        held = control.snapshot()
        dev = self.token(await self.elevate(token),Role.DEVELOPER)
        new = self.access.sessions[dev]
        changed = control.snapshot()
        self.assertEqual(changed.state,OwnershipState.HELD)
        self.assertEqual(changed.lease_id,held.lease_id)
        self.assertEqual(changed.owner_session_id,held.owner_session_id)
        self.assertEqual(changed.owner_role,Role.DEVELOPER)
        self.assertNotEqual(changed.generation,held.generation)
        self.assertFalse(control.owns(old,generation=changed.generation,lease_id=changed.lease_id))
        self.assertFalse(control.owns(new,generation=held.generation,lease_id=held.lease_id))
        self.assertTrue(control.owns(new,generation=changed.generation,lease_id=changed.lease_id))
        # Former cookie cannot revoke the rotated owner.
        (await self.access.logout(self.request(token=token)))
        self.assertEqual(control.snapshot(),changed)
        other = self.token(await self.login(),Role.INSPECTOR)
        self.assertFalse(control.admit_initial_inspector(self.access.sessions[other],generation=changed.generation))
        (await self.access.logout(self.request(token=dev)))
        revoked = control.snapshot()
        self.assertEqual(revoked.state,OwnershipState.INHIBITED)
        self.assertIsNone(revoked.lease_id)
        self.assertIsNone(revoked.owner_session_id)
        self.assertNotEqual(revoked.generation,changed.generation)
        self.assertFalse(control.admit_initial_inspector(self.access.sessions[other],generation=revoked.generation))

    async def test_ownership_takeover_revokes_before_any_new_admission(self):
        token = self.token(await self.login(),Role.INSPECTOR)
        owner = self.access.sessions[token]
        observer = self.token((await self.access.observe(self.request())),Role.OBSERVER)
        control = self.access.ownership
        self.assertTrue(control.admit_initial_inspector(owner,generation=control.snapshot().generation))
        held = control.snapshot()
        self.assertFalse(control.begin_takeover(self.access.sessions[observer],generation=held.generation))
        dev = self.token(await self.elevate(observer),Role.DEVELOPER)
        requester = self.access.sessions[dev]
        self.assertFalse(control.begin_takeover(requester,generation="stale"))
        self.assertTrue(control.begin_takeover(requester,generation=held.generation))
        pending = control.snapshot()
        self.assertEqual(pending.state,OwnershipState.TRANSFER_PENDING)
        self.assertIsNone(pending.owner_session_id)
        self.assertIsNone(pending.lease_id)
        self.assertNotEqual(pending.generation,held.generation)
        self.assertFalse(control.owns(owner,generation=held.generation,lease_id=held.lease_id))
        self.assertFalse(control.owns(requester,generation=pending.generation,lease_id=held.lease_id))
        self.assertFalse(control.admit_initial_inspector(owner,generation=pending.generation))
        self.assertFalse(control.begin_takeover(requester,generation=pending.generation))
        (await self.access.logout(self.request(token=token)))
        self.assertEqual(control.snapshot(),pending)
        (await self.access.logout(self.request(token=dev)))
        self.assertEqual(control.snapshot().state,OwnershipState.INHIBITED)
        self.assertEqual(control.snapshot().reason,"REQUESTER_LOGOUT")

    async def test_ownership_release_requires_current_owner_and_generation(self):
        token = self.token(await self.login(),Role.INSPECTOR)
        record = self.access.sessions[token]
        control = self.access.ownership
        free = control.snapshot()
        self.assertTrue(control.admit_initial_inspector(record,generation=free.generation))
        held = control.snapshot()
        self.assertFalse(control.release(record,generation=free.generation,lease_id=held.lease_id))
        self.assertFalse(control.release(record,generation=held.generation,lease_id="other"))
        self.assertEqual(control.snapshot(),held)
        self.assertTrue(control.release(record,generation=held.generation,lease_id=held.lease_id))
        inhibited = control.snapshot()
        self.assertEqual(inhibited.state,OwnershipState.INHIBITED)
        self.assertFalse(control.release(record,generation=held.generation,lease_id=held.lease_id))
        self.assertFalse(control.admit_initial_inspector(record,generation=inhibited.generation))

    async def test_ownership_expired_session_and_restart_cannot_restore(self):
        token = self.token(await self.login(),Role.INSPECTOR)
        record = self.access.sessions[token]
        control = self.access.ownership
        self.assertTrue(control.admit_initial_inspector(record,generation=control.snapshot().generation))
        held = control.snapshot()
        # No subsequent login/prune is needed for an ownership check to fail.
        with patch("app.sessions.preview.time.monotonic",return_value=record.expires):
            self.assertFalse(control.owns(record,generation=held.generation,lease_id=held.lease_id))
            self.assertEqual(control.snapshot().reason,"OWNER_SESSION_INVALID")
        self.assertEqual(control.snapshot().state,OwnershipState.INHIBITED)
        with patch.dict(os.environ,{"YORIK_PREVIEW_ORIGIN":""}):
            restarted = PreviewAccess().ownership
        self.assertEqual(restarted.snapshot().state,OwnershipState.FREE)
        self.assertNotEqual(restarted.snapshot().generation,held.generation)
        self.assertFalse(restarted.admit_initial_inspector(record,generation=restarted.snapshot().generation))

    async def test_ownership_admission_conflict_and_no_command_route(self):
        from app import main
        token = self.token(await self.login(),Role.INSPECTOR)
        record = self.access.sessions[token]
        control = self.access.ownership
        initial = control.snapshot()
        async def attempt():
            await asyncio.sleep(0)
            return control.admit_initial_inspector(record,generation=initial.generation)
        self.assertEqual(sum(await asyncio.gather(*(attempt() for _ in range(10)))),1)
        # A06 mounts lease-only control, not a physical command path.
        routes = {route.path for route in main.app.routes}
        self.assertIn("/ws/v1/control",routes)
        self.assertFalse(any("lease" in path or "ownership" in path for path in routes))
        self.assertEqual(control.snapshot().state,OwnershipState.HELD)

    @expected_logs("app.sessions.preview", ("WARNING", "INSPECTOR authorization denied"))
    async def test_cancelled_pin_request_still_counts_failed_attempt(self):
        entered, release = asyncio.Event(), asyncio.Event()
        async def slow_hash(*args):
            entered.set()
            await release.wait()
            return b"wrong"
        with patch("app.sessions.preview.asyncio.to_thread",side_effect=slow_hash):
            attempt=asyncio.create_task(self.login("000000"))
            await entered.wait()
            attempt.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await attempt
            self.assertTrue(self.access.inspector_pin.verifying)
            self.assertEqual((await self.login()).status_code,429)
            release.set()
            for _ in range(10):
                await asyncio.sleep(0)
                if not self.access.inspector_pin.verifying:
                    break
            self.assertEqual(self.access.inspector_pin.failed,1)
            self.assertFalse(self.access.sessions)
