"""Actual Web ASGI handlers + supervised native SCH, isolated Linux test identity.

Invoked by tests/accept_sch_ownership.py --web-integration. No real TLS,
browser, SDH producer, hardware, installed service or persistent credentials.
"""
import asyncio
import ipaddress
import json
import os
import resource
import sys
import time
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from app.protocol import CONTROL_SERVER_TYPES, decode_message, encode_message
from app.sessions.preview import COOKIE, pin_hash
from app.sessions.permissions import registry_view
from sdh_fixture import fixture_gateway
from test_state_connection import SocketPeer, HOST, ORIGIN, subscribe_initial, wait_synchronized


def check(ok, label):
    if not ok:
        raise AssertionError(label)


async def scenario(req):
    # This runs inside the existing real-UID supervisor's fresh exec worker.
    grant = req["grant"]
    os.environ.update({
        "YORIK_SCH_SOCKET": req["cmd"], "YORIK_SCH_GENERATION": grant["generation"],
        "YORIK_SCH_ADAPTER_INSTANCE": grant["instance"],
        "YORIK_SCH_OWNER_UID": str(req["owner"]), "YORIK_SCH_WEB_GID": str(os.getgid()),
        # Deliberately leave old opt-ins present: they must not enable bypasses.
        "YORIK_PREVIEW_ISOLATED_POWER": "1", "YORIK_PREVIEW_NETWORK_MANAGEMENT": "1",
        "YORIK_VISION_SOCKET": req["private"] + "/unreachable-vision.sock",
    })
    from app import main
    from libraries.ycl.protocol import ProtocolError
    import sch_command_v1_pb2 as wire

    access = main.access
    check(access.native is not None and not hasattr(access,"ownership"), "parallel Web owner")
    check(not main.capture_gateway.enabled, "legacy capture configured")
    access.origin, access.host = ORIGIN, HOST
    access.network = ipaddress.IPv4Network("192.168.10.0/24")
    salt = b"i" * 16
    access.inspector_pin.verifier = (salt, pin_hash("111111", salt))
    salt = b"d" * 16
    access.developer_pin.verifier = (salt, pin_hash("222222", salt))
    gateway = fixture_gateway()
    peers = []
    results = []

    async def http(path, token=None, data=None, method="POST"):
        headers = [(b"host", HOST.encode()), (b"origin", ORIGIN.encode()),
                   (b"content-type", b"application/json")]
        if token:
            headers.append((b"cookie", (COOKIE + "=" + token).encode()))
        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
                 "method": method, "path": path, "raw_path": path.encode(), "root_path": "",
                 "scheme": "https", "query_string": b"", "headers": headers,
                 "client": ("192.168.10.3", 1234), "server": ("192.168.10.2", 8000)}
        sent = False
        output = []

        async def receive():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": json.dumps(data).encode(), "more_body": False}
            await asyncio.Future()

        async def send(message):
            output.append(message)

        await asyncio.wait_for(main.app(scope, receive, send), 4)
        start = next(m for m in output if m["type"] == "http.response.start")
        body = json.loads(b"".join(m.get("body", b"") for m in output if m["type"] == "http.response.body"))
        cookie = None
        for key, value in start["headers"]:
            if key.lower() == b"set-cookie" and value.startswith(COOKIE.encode() + b"="):
                cookie = value.decode().split(";", 1)[0].split("=", 1)[1]
        return start["status"], body, cookie

    async def admit(path, role, data=None, token=None):
        code, body, cookie = await http(main.SESSION_PATH + path, token, data)
        check(code == 200 and body.get("role") == role and cookie, "auth admission")
        return cookie

    def peer(token, path):
        p = SocketPeer(token=token)
        p.scope["path"] = path
        p.scope["asgi"] = {"version": "3.0"}
        p.task = asyncio.create_task(main.app(p.scope, p.incoming.get, p.outgoing.put))
        p.lock = asyncio.Lock()
        peers.append(p)
        return p

    async def state_only(token):
        state = peer(token, "/ws/v1/state")
        await state.hello()
        role = access.sessions[token].role
        for group in registry_view(gateway.registry_payload(), role)["groups"]:
            await subscribe_initial(state, group)
        await wait_synchronized(main.state_connections, token, state.stream)
        return state

    async def state_bind(token):
        state = await state_only(token)
        control, view = await control_bind(token, state)
        return state, control, view

    async def control_bind(token, state):
        control = peer(token, "/ws/v1/control")
        check((await control.event())["type"] == "websocket.accept", "control acceptance")
        hello = decode_message((await control.event())["text"], allowed_types=CONTROL_SERVER_TYPES)
        check(hello["type"] == "control.hello", "control hello")
        control.stream = hello["stream_id"]
        control.sequence = 1
        return control, await exchange(control, "control.bind", {"state_stream": state.stream})

    async def next_control(p, timeout=4):
        e = await p.event(timeout)
        check(e["type"] == "websocket.send", "control connection closed")
        m = decode_message(e["text"], allowed_types=CONTROL_SERVER_TYPES)
        p.sequence += 1
        check(m["seq"] == p.sequence and m["stream_id"] == p.stream, "control stream order")
        if m["type"] == "control.liveness":
            check(m["payload"] == {}, "liveness carries no authority")
        return m

    async def exchange(p, kind, payload, expected="control.snapshot"):
        async with p.lock:
            await p.incoming.put({"type": "websocket.receive",
                "text": encode_message(kind, payload, stream_id=p.stream)})
            end = time.monotonic()+4
            while time.monotonic() < end:
                m = await next_control(p, max(.01,end-time.monotonic()))
                if m["type"] in ("control.update", "control.liveness"):
                    continue
                check(m["type"] == expected, "control result")
                return m["payload"]
            raise AssertionError("control ACK deadline")

    async def pushed(p, predicate, timeout=4):
        async with p.lock:
            end = time.monotonic()+timeout
            while time.monotonic() < end:
                m = await next_control(p, max(.01,end-time.monotonic()))
                if m["type"] == "control.update" and predicate(m["payload"]):
                    return m["payload"]
                check(m["type"] in ("control.update","control.liveness"), "unrequested response")
            raise AssertionError("Ownership push deadline")

    def lease(v):
        return {key: v[key] for key in ("generation", "lease_id")}

    async def pulse(control, initial, stop):
        seq = 0
        while not stop.is_set():
            seq += 1
            reply = await exchange(control, "control.heartbeat", {**lease(initial), "sequence": seq})
            check(reply["accepted"] and reply["owned"] and lease(reply) == lease(initial),
                  "owner lease changed")
            await asyncio.sleep(.5)

    async def motion_scenario(token, state, control, held):
        # Actual ASGI / NativeOwnership / AsyncOwnershipClient / generated
        # native SCH wire. No monkeypatch of the Motion ingress or native call.
        from accept_sch_ownership import WebPeer
        from pathlib import Path
        diagnostic = WebPeer(Path(req["cmd"]), grant["instance"], req["owner"], os.getgid())
        timings = []
        async def settled():
            end = time.monotonic()+1
            while time.monotonic()<end:
                r = diagnostic.call("diagnostics", wire.DiagnosticsRequest())
                m = r.diagnostics.motion
                if m.settled and m.feedback_fresh and m.stop_observed and not m.enabled:
                    return
                await asyncio.sleep(.01)
            raise AssertionError("fresh fake stop/standstill not confirmed")
        async def send(kind, payload):
            await control.incoming.put({"type":"websocket.receive",
                "text":encode_message(kind,{**lease(held),**payload},stream_id=control.stream)})
        async def wait(kind,rid,code=None):
            end=time.monotonic()+2
            while time.monotonic()<end:
                m=await next_control(control,max(.01,end-time.monotonic()))
                if m["type"] in ("control.update","control.liveness"):
                    continue
                check(m["type"] in ("control.motion.clock","control.motion.receipt"),
                    f"unexpected motion exchange {m}")
                r=m["payload"]
                if m["type"]==kind and r["request_id"]==rid:
                    check(code is None or r["code"]==code,f"expected {code}: {r}")
                    return r
            raise AssertionError("motion response deadline")
        async def clock():
            rid=str(uuid4())
            await send("control.motion.clock.request",{"request_id":rid})
            r=await wait("control.motion.clock",rid,"CLOCK")
            check(r["anchor"],"missing clock credit")
            return rid,r["anchor"]
        async def axes(rid,anchor,seq,drive,slide,turn,expected=None):
            started=time.monotonic_ns()
            await send("control.motion.input",dict(kind="AXES",request_id=rid,anchor=anchor,
                sequence=seq,drive=drive,slide=slide,turn=turn))
            if expected:
                r=await wait("control.motion.receipt",rid,expected)
                check(r["sequence"]==seq,"receipt sequence")
                timings.append((time.monotonic_ns()-started)/1e6)
        async def release(rid,seq):
            started=time.monotonic_ns()
            await send("control.motion.input",dict(kind="RELEASE",request_id=rid,sequence=seq))
            r=await wait("control.motion.receipt",rid,"ADMITTED")
            check(r["sequence"]==seq,"release sequence")
            timings.append((time.monotonic_ns()-started)/1e6)
        async def neutral():
            end=time.monotonic()+1
            while time.monotonic()<end:
                m=diagnostic.call("diagnostics",wire.DiagnosticsRequest()).diagnostics.motion
                if m.phase=="IDLE" and m.enabled and not m.active and not m.stop_required:
                    return
                await asyncio.sleep(.01)
            raise AssertionError("healthy enabled neutral not observed")
        try:
            diagnostic.health()
            await settled()
            # Original clock deadline, not receive time.
            rid,a=await clock()
            await wait("control.motion.receipt",rid,"MOTION_TIME_FENCE")
            await axes(rid,a,1,1,0,0,"MOTION_CONTEXT_FENCE")
            rid,a=await clock()
            await axes(rid,a,1,.5,-.5,.25,"ADMITTED")
            a=(await wait("control.motion.clock",rid,"CLOCK"))["anchor"]
            await axes(rid,a,2,0,-.5,0) # no per-sample receipt
            await asyncio.sleep(.035)
            await release(rid,3)
            await neutral()
            await axes(rid,a,4,1,0,0,"MOTION_CONTEXT_FENCE")
            # No next sample, while the lease and Web connection still exist.
            rid,a=await clock()
            await axes(rid,a,1,0,0,-.5,"ADMITTED")
            await wait("control.motion.receipt",rid,"MOTION_TIME_FENCE")
            await settled()
            await axes(rid,a,2,0,0,-.5,"MOTION_CONTEXT_FENCE")
            # Fresh gesture then State loss. Native STOP is independent of
            # zero receipt or additional traffic from the disconnected client.
            rid,a=await clock()
            await axes(rid,a,1,-.5,0,0,"ADMITTED")
            await asyncio.sleep(.025)
            old_pair=state.stream,control.stream
            await state.disconnect()
            await settled()
            await control.disconnect()
            state,control,held=await state_bind(token)
            check(held["owned"],"fresh logical lease")
            await axes(rid,a,2,1,0,0,"MOTION_CONTEXT_FENCE")
            # Exercise the native source fence, not only Web's retired anchor:
            # even freshly stamped AXES with the old stream pair are denied.
            from app.sessions.native_ownership import canonical
            session = access.sessions[token]
            issued = time.monotonic_ns()
            m = wire.MotionInput(context=wire.Context(session_id=canonical(session.session_id),
                lease_id=canonical(held["lease_id"]),epoch=canonical(held["generation"])),
                credential_epoch=canonical(session.credential_epoch),state_stream_id=canonical(old_pair[0]),
                control_stream_id=canonical(old_pair[1]),gesture=issued,issued_monotonic_ns=issued,
                axes=wire.MotionAxes(sequence=1,drive=1.0,slide=0.0,turn=0.0))
            request = diagnostic.request("motion_input",m)
            request.header.deadline_monotonic_ns = issued+100_000_000
            reply = diagnostic.exchange(request)
            check(reply.HasField("motion_input_receipt") and
                  reply.motion_input_receipt.code=="MOTION_CONTEXT_FENCE",
                  f"native old pair denied: result={reply.header.result} "
                  f"error={reply.error_code} receipt={reply.motion_input_receipt.code}")
            await settled()
            # Exercise the typed native reset route with both obsolete and
            # current pair. No genuine fault exists in this healthy fixture.
            reset=wire.MotionFaultReset(context=m.context,credential_epoch=m.credential_epoch,
                state_stream_id=m.state_stream_id,control_stream_id=m.control_stream_id)
            for pair,expected in ((old_pair,"MOTION_CONTEXT_FENCE"),
                                 ((state.stream,control.stream),"MOTION_RESET_NOT_READY")):
                reset.state_stream_id,reset.control_stream_id=map(canonical,pair)
                request=diagnostic.request("motion_fault_reset",reset)
                request.header.deadline_monotonic_ns=time.monotonic_ns()+100_000_000
                reply=diagnostic.exchange(request)
                check(reply.HasField("motion_fault_reset_receipt") and
                    reply.motion_fault_reset_receipt.code==expected,
                    f"native reset fence: expected={expected} error={reply.error_code} receipt={reply.motion_fault_reset_receipt.code}")
            print("MAN_NATIVE_RECEIPT_MS "+json.dumps(timings),file=sys.stderr,flush=True)
            return ["MAN_NATIVE_INGRESS_RELEASE_EXPIRY_RECOVERY"]
        finally:
            diagnostic.close()

    heartbeat = None
    stop = asyncio.Event()
    # Direct dispatch functions were removed. Fence any accidental async OS
    # process creation while exercising actual Web routes.
    with patch.object(main, "get_data_gateway", return_value=gateway), \
         patch("asyncio.create_subprocess_exec", new_callable=AsyncMock) as spawn:
        async with main.app.router.lifespan_context(main.app):
            try:
                it = await admit("/login", "INSPECTOR", {"pin": "111111"})
                ins_state, ins_control, held = await state_bind(it)
                check(held["owned"] and held["owner_role"] == "INSPECTOR", "initial lease")
                if req.get("motion_only"):
                    return await motion_scenario(it, ins_state, ins_control, held)
                heartbeat = asyncio.create_task(pulse(ins_control, held, stop))
                access.inspector_pin.next_attempt = 0
                check((await http(main.SESSION_PATH + "/login", data={"pin": "111111"}))[0] == 409,
                      "second inspector denied")
                observers = [await admit("/observe", "OBSERVER") for _ in range(3)]
                check((await http(main.SESSION_PATH + "/observe"))[0] == 409, "observer cap")
                old = peer(observers[0], "/ws/v1/state")
                await old.hello()
                forbidden = peer(observers[0], "/ws/v1/control")
                check(await forbidden.closed() == 1008, "observer control denied")
                # Drop the ROTATE reply after actual native commit, then check
                # that Web publishes exactly one new cookie after status query.
                exchange_native = access.native.client._peer.exchange
                actions = []
                def lost_ack(field, payload, *rest):
                    if field == "ownership_event" and payload.action == wire.ROTATE:
                        actions.append("ROTATE")
                        exchange_native(field, payload, *rest)
                        raise ProtocolError("INJECTED_ROTATE_ACK_LOSS")
                    if field == "ownership_query":
                        actions.append("QUERY")
                    return exchange_native(field, payload, *rest)
                access.native.client._peer.exchange = lost_ack
                try:
                    dt = await admit("/developer", "DEVELOPER", {"pin": "222222"}, observers[0])
                finally:
                    access.native.client._peer.exchange = exchange_native
                check(actions.count("ROTATE") == 1 and "QUERY" in actions[actions.index("ROTATE") + 1:],
                      "status-only reconciliation, no mutation retry")
                check((await http(main.SESSION_PATH, observers[0], method="GET"))[1]["state"] ==
                      "AUTH_REQUIRED", "old cookie invalid")
                # Old State transport must terminate even when no messages arrive.
                while not old.task.done():
                    event = await old.event()
                    if event["type"] == "websocket.close":
                        break
                await asyncio.wait_for(old.task, 4)
                check((await http(main.SESSION_PATH, it, method="GET"))[1]["role"] == "INSPECTOR",
                      "inspector still registered")
                observers[0] = await admit("/observe", "OBSERVER")
                check(len(access.sessions) == 5, "five sessions")
                access.developer_pin.next_attempt = 0
                check((await http(main.SESSION_PATH + "/developer", observers[1], {"pin": "222222"}))[0] == 409,
                      "developer slot no eviction")
                dev_state, dev_control, dev = await state_bind(dt)
                check(not dev["owned"] and dev["owner_role"] == "INSPECTOR", "elevation not takeover")
                # Actual five synchronized State sessions (two Control, three
                # Observers). Standby terminal sends nothing during this sample.
                observer_states = [await state_only(t) for t in observers]
                check(main.state_connections.active_count == 5, "five synchronized State peers")
                # Consume the initial independent anchor before measuring.
                end = time.monotonic()+4
                while time.monotonic()<end:
                    if (await next_control(dev_control, max(.01,end-time.monotonic())))["type"] == "control.liveness":
                        break
                else:
                    raise AssertionError("initial standby anchor missing")
                original = access.native.client._peer.exchange
                counts = {"query": 0, "event": 0}
                def counted(field, payload, *rest):
                    if field == "ownership_query":
                        counts["query"] += 1
                    elif field == "ownership_event":
                        counts["event"] += 1
                    return original(field, payload, *rest)
                access.native.client._peer.exchange = counted
                wall, cpu = time.monotonic(), time.process_time()
                anchors = []
                try:
                    for _ in range(3):
                        msg = await next_control(dev_control)
                        check(msg["type"] == "control.liveness", "stable standby must receive only liveness")
                        anchors.append(time.monotonic())
                finally:
                    access.native.client._peer.exchange = original
                check(counts["query"] == 0 and counts["event"] >= 4, "no steady status RPC, owner heartbeat active")
                elapsed = time.monotonic()-wall
                sample = {"seconds": elapsed, "queries": counts["query"], "owner_events": counts["event"],
                          "web_cpu_one_core_percent": (time.process_time()-cpu)/elapsed*100,
                          "web_peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                          "max_anchor_gap_ms": max(b-a for a,b in zip(anchors, anchors[1:]))*1000}
                stop.set()
                await heartbeat
                heartbeat = None
                results.append("OBSERVER_ELEVATION_COOKIE_ROTATION_NO_TAKEOVER")
                started = time.monotonic()
                take = await exchange(dev_control, "control.take", {"generation": dev["generation"]})
                check(take["owned"] and take["owner_role"] == "DEVELOPER" and take["lease_id"] != held["lease_id"],
                      "explicit takeover")
                stop.clear()
                heartbeat = asyncio.create_task(pulse(dev_control, take, stop))
                overridden = await pushed(ins_control, lambda v: v["owner_role"] == "DEVELOPER" and not v["owned"])
                sample["take_push_ms"] = (time.monotonic()-started)*1000
                check(not overridden["lease_id"], "non-owner receives no lease")
                # Observer transports remain independent; none acquires Control.
                check(all(not p.task.done() for p in observer_states), "observer link changed")
                old_heartbeat = await exchange(ins_control, "control.heartbeat", {**lease(held), "sequence": 999})
                check(not old_heartbeat["accepted"] and not old_heartbeat["owned"], "old grant fenced")
                denied = await exchange(dev_control, "control.request",
                    {"request_id": str(uuid4()), "command_id": "camera.capture", **lease(take)},
                    "control.receipt")
                check(denied["state"] == "REJECTED" and denied["error_code"] == "CAPTURE_UNAVAILABLE", "capture gated")
                check((await http(main.MAINTENANCE_PATH + "/power", dt,
                                  {"action": "reboot", **lease(take)}))[0] == 403, "power gated")
                check((await http(main.NETWORK_MANAGEMENT_PATH + "/switch", dt,
                                  {"profile": "standalone"}))[0] == 403, "network switch gated")
                check((await http(main.NETWORK_MANAGEMENT_PATH + "/confirm", dt,
                                  {"id": str(uuid4())}))[0] == 403, "network confirm gated")
                spawn.assert_not_awaited()
                denied_take = await exchange(ins_control, "control.take", {"generation": take["generation"]})
                check(not denied_take["accepted"] and not denied_take["owned"], "inspector cannot override developer")
                # Control-only loss: the synchronized State stream survives,
                # but the retired Control pair and old lease must not return.
                stop.set()
                await heartbeat
                heartbeat = None
                await dev_control.disconnect()
                reserved = await pushed(ins_control, lambda v: v["state"] == "RESERVED")
                check(reserved["state"] == "RESERVED" and reserved["reserved_role"] == "DEVELOPER"
                      and not reserved["owned"], "developer reservation")
                dev_control, fresh = await control_bind(dt, dev_state)
                check(fresh["owned"] and fresh["lease_id"] != take["lease_id"], "developer fresh Control pair")
                denied_heartbeat = await exchange(dev_control, "control.heartbeat",
                    {**lease(take), "sequence": 1})
                check(not denied_heartbeat["accepted"], "retired developer lease fenced")
                started = time.monotonic()
                rel = await exchange(dev_control, "control.release", lease(fresh))
                check(rel["accepted"] and not rel["owned"], "developer release")
                restored = await pushed(ins_control, lambda v: v["owned"])
                sample["handback_push_ms"] = (time.monotonic()-started)*1000
                print("CONTROL_ON_CHANGE_FIVE_SESSION " + json.dumps(sample), file=sys.stderr, flush=True)
                results.append("CONTROL_ON_CHANGE_NO_STANDBY_POLLING")
                check(restored["owned"] and restored["lease_id"] != held["lease_id"], "inspector handback")
                results.append("TAKE_RELEASE_AND_LEGACY_COMMAND_BYPASS_DENIAL")
                await ins_state.disconnect()
                current = await access.native.snapshot()
                check(current.state == wire.RESERVED and not current.logical_authority, "State loss forwarded")
                await ins_control.disconnect()
                ins_state, ins_control, restored2 = await state_bind(it)
                check(restored2["owned"] and restored2["lease_id"] != restored["lease_id"], "fresh pair recovery")
                results.append("STATE_LOSS_RESERVATION_AND_NEW_PAIR")
                check((await http(main.SESSION_PATH + "/logout", dt))[0] == 200, "logout")
                check((await http(main.SESSION_PATH, dt, method="GET"))[1]["state"] == "AUTH_REQUIRED", "logout fence")
                # Unconfirmed native mutation: reject every cookie and never
                # use the old Python lease implementation.
                def unavailable(*args):
                    raise ProtocolError("INJECTED_NATIVE_LOSS")
                access.native.client._peer.exchange = unavailable
                with unittest.TestCase().assertLogs("app.sessions.native_ownership", level="WARNING") as logs:
                    failure = await http(main.SESSION_PATH + "/logout", it)
                check(logs.output == ["WARNING:app.sessions.native_ownership:SCH adapter unavailable: ProtocolError"],
                      "expected native loss diagnostic")
                check(failure[0] == 503 and not access.native.available and not hasattr(access,"ownership"), "fail closed")
                check((await http(main.SESSION_PATH, observers[1], method="GET"))[1]["state"] ==
                      "AUTH_REQUIRED", "no stale sessions on native loss")
                results.append("NATIVE_LOSS_NO_LOCAL_FALLBACK")
            finally:
                stop.set()
                if heartbeat is not None:
                    heartbeat.cancel()
                    await asyncio.gather(heartbeat, return_exceptions=True)
                for p in peers:
                    if not p.task.done():
                        await p.incoming.put({"type": "websocket.disconnect", "code": 1000})
                await asyncio.wait_for(asyncio.gather(*(p.task for p in peers)), 5)
                if req.get("motion_only"):
                    gateway.close()
    gateway.close()
    return results
