"""Real operational HTTPS/WSS authority acceptance.

Run as the original non-root developer; PINs supplied on a private stdin pipe.
Reuses existing wire test client, not ASGI mocks or camera hardware.
"""
import asyncio
from contextlib import AsyncExitStack
from collections import deque
import json
import os
import subprocess
from pathlib import Path
import ssl
import sys
import time
from uuid import uuid4

from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus
from accept_media_https import Client, SESSION, check
from accept_capture_wss import Wire, state_sync, drain
from app.protocol import CONTROL_SERVER_TYPES, STATE_SERVER_TYPES

MAINT = "/api/v1/development/maintenance"
NETWORK = "/api/v1/development/network-management"
PROGRAM = "/api/v1/development/program/mode"
PROGRAM_STATE = "/api/v1/development/data/snapshot/program"


def lease(view):
    return {key: view[key] for key in ("generation", "lease_id")}


def required_record(snapshots, group, data_id):
    values = [r for snapshot in snapshots if snapshot["group"] == group
              for r in snapshot["records"] if r["id"] == data_id]
    check(len(values) == 1, f"Expected exactly one {group}/{data_id} record; got {len(values)}")
    return values[0]


def require_peripheral_projection(snapshots):
    """Registry 10 real diagnostic read access, including the unimplemented cameras."""
    camera=required_record(snapshots,"vision","camera.cam01.status")
    check(camera["source"]=="LIVE" and camera["validity"]=="VALID" and
          camera["producer"]=="vision.camera.cam01" and camera["value"]["owns_device"] is True
          and camera["value"]["capture_ready"] is False
          and camera["value"]["preview_state"]=="STREAMING", "CAM01 preview projection missing")
    for i in range(2,6):
        row=required_record(snapshots,"vision",f"camera.cam{i:02}.status")
        check(row["validity"]=="UNINITIALIZED" and row["value"] is None and
              row["source"] is None and row["producer"] is None, "Unimplemented camera fabricated")
    status=required_record(snapshots,"storage_service","storage.service.status")
    capacity=required_record(snapshots,"storage_service_capacity","storage.service.capacity")
    check(status["source"]==capacity["source"]=="LIVE" and
          status["validity"]==capacity["validity"]=="VALID" and
          status["producer"]=="storage.service.status" and capacity["producer"]=="storage.service.capacity"
          and status["value"]["writer_ready"] is True and capacity["value"]["admissible_bytes"]>0,
          "Storage diagnostic projection missing")


async def http_startup_ready(client):
    # Registry separates Computing and Safety delivery. A bounded acceptance
    # read checks each independently; it does not change runtime acquisition.
    snapshots = []
    for group in ("computing", "safety"):
        response = await asyncio.to_thread(client.open, "/api/v1/development/data/snapshot/"+group)
        with response:
            if response.code == 503:
                return False
            check(response.code == 200, f"Unexpected {group} SDH HTTP response: {response.code}")
            body = json.load(response)
        check(body["group"] == group and body["registry_revision"] == 11,
              f"Unexpected {group} snapshot contract")
        snapshots.append(body)
    check(snapshots[0]["preview_generation"] == snapshots[1]["preview_generation"],
          "Web generation changed during startup evidence")
    cpu = required_record(snapshots, "computing", "system.cpu.utilization")
    safety = required_record(snapshots, "safety", "system.safety.status")
    return (cpu["validity"]=="VALID" and cpu["source"]=="LIVE" and cpu["value"] is not None
            and safety["source"]=="LIVE" and safety["validity"]=="VALID"
            and safety["producer"]=="system.safety.monitor"
            and isinstance(safety["value"],dict)
            and safety["value"]["health"]=="UNKNOWN"
            and safety["value"]["physical_execution_allowed"] is False
            and safety["value"]["sch_ack"] is True)


async def scenario(pins, origin, cert):
    context = ssl.create_default_context(cafile=cert)
    inspector = Client(origin, context)
    observers = [Client(origin, context) for _ in range(3)]
    newcomer = Client(origin, context)
    async def req(client, suffix="", post=None, status=200, headers=None):
        return await asyncio.to_thread(client.json, SESSION+suffix, post=post, status=status, headers=headers)
    async def admit(client, suffix, role, post):
        v = await req(client, suffix, post)
        check(v["role"] == role and v["hardware_dispatch"] is False, "Unexpected session admission")
    async def open_wire(stack, client, channel):
        ws = await stack.enter_async_context(connect(origin.replace("https:", "wss:")+"/ws/v1/"+channel,
            ssl=context, origin=origin, additional_headers={"Cookie": client.cookie()},
            open_timeout=4, close_timeout=1, proxy=None))
        return Wire(ws, STATE_SERVER_TYPES if channel=="state" else CONTROL_SERVER_TYPES)
    tasks = []
    browser_states = []
    program_events = deque(maxlen=32)
    def observe_program(message):
        body = message["payload"]
        if body.get("group") == "program":
            program_events.append((time.monotonic(), message))
    async def record_state(client, snapshots):
        registry = await asyncio.to_thread(client.json, "/api/v1/registry")
        check(registry["payload"]["registry"]["registry_revision"]==11, "Operational registry mismatch")
        sample = required_record(snapshots, "safety", "system.safety.status")
        value = sample["value"]
        check(sample["source"]=="LIVE" and sample["validity"]=="VALID"
              and sample["producer"]=="system.safety.monitor" and isinstance(value,dict)
              and value["health"]=="UNKNOWN" and value["physical_execution_allowed"] is False
              and value["sch_ack"] is True, "Operational WSS SSM projection missing")
        profile = required_record(snapshots, "network_profile", "network.profile")
        value = profile["value"]
        check(profile["source"]=="LIVE" and profile["validity"]=="VALID"
              and profile["producer"]=="network.management.profile"
              and isinstance(value,dict)
              and set(value)=={"active","confirmed","phase","status_revision"}
              and value["phase"]=="STABLE" and value["active"]==value["confirmed"]
              and value["active"] in ("development","standalone","office")
              and isinstance(value["status_revision"],str) and bool(value["status_revision"]),
              "Operational SDH profile projection missing")
        require_peripheral_projection(snapshots)
        browser_states.append({"registry":registry["payload"], "snapshots":snapshots})
    async def program_state(client):
        sample = (await asyncio.to_thread(client.json, PROGRAM_STATE))["records"][0]
        v = sample["value"]
        check(sample["id"]=="robot.program.status" and sample["source"]=="LIVE"
              and sample["validity"]=="VALID" and sample["producer"]=="robot.logic.program"
              and v["namespace"]=="LIVE" and v["program"]=="IDLE"
              and v["physical_execution_allowed"] is False, "Actual Program state missing")
        return v

    async def change_mode(client, view, mode):
        old = await program_state(client)
        check(old["mode"]!=mode,"Mode transition must change observed state")
        payload = {"mode":mode,"revision":old["revision"],"logic_instance":old["logic_instance"],**lease(view)}
        result = await asyncio.to_thread(client.json,PROGRAM,post=payload,status=202)
        check(result["state"]=="ADMITTED","Mode command not admitted")
        end=time.monotonic()+3
        while time.monotonic()<end:
            current=await program_state(client)
            if (current["mode"]==mode and current["revision"]==old["revision"]+1
                    and current["logic_instance"]==old["logic_instance"]):
                return payload
            await asyncio.sleep(.1)
        raise AssertionError("Mode admission without actual SDH change")

    pulse_stop = asyncio.Event()
    async def pulse_loop(control, held):
        seq = 0
        while not pulse_stop.is_set():
            seq += 1
            reply = await control.exchange("control.heartbeat", {**lease(held), "sequence":seq}, "control.snapshot")
            check(reply["accepted"] and reply["owned"] and lease(reply)==lease(held), "Inspector heartbeat failed")
            await asyncio.sleep(.2)
    async def bind(stack, client, on_message=None):
        state = await open_wire(stack, client, "state")
        registry = (await asyncio.to_thread(client.json, "/api/v1/registry"))["payload"]
        snapshots = await state_sync(state, registry_groups=registry["groups"])
        record = required_record(snapshots, "program", "robot.program.status")
        check(record["source"]=="LIVE" and record["validity"]=="VALID" and
              record["producer"]=="robot.logic.program" and record["value"]["namespace"]=="LIVE",
              "Actual program WSS state missing")
        await record_state(client, snapshots)
        tasks.append(asyncio.create_task(drain(state, on_message)))
        control = await open_wire(stack, client, "control")
        await control.hello("control.hello")
        view = await control.exchange("control.bind", {"state_stream": state.stream}, "control.snapshot")
        return control, view
    # Wait for the real SDH sample, not the Web startup HTTP alone.
    await admit(inspector, "/login", "INSPECTOR", {"pin": pins["inspector"]})
    end = time.monotonic()+12
    while time.monotonic()<end:
        if await http_startup_ready(inspector):
            break
        await asyncio.sleep(.2)
    else:
        raise RuntimeError("Real SDH state unavailable")
    print("OPERATIONAL_SSM_HTTP_PROJECTION PASS",flush=True)
    async with AsyncExitStack() as stack:
        try:
            ic, held = await bind(stack, inspector, observe_program)
            check(held["owned"] and held["owner_role"]=="INSPECTOR", "Inspector lease missing")
            pulse = asyncio.create_task(pulse_loop(ic, held))
            tasks.append(pulse)
            before = await program_state(inspector)
            target = "AUTO" if before["mode"]=="MAN" else "MAN"
            delays = []
            for mode in (target,before["mode"]):
                started = time.monotonic()
                payload = await change_mode(inspector,held,mode)
                deadline = started + 1.5
                while time.monotonic() < deadline:
                    match = next((stamp for stamp,m in program_events if stamp >= started and
                        m["type"] == "state.delta" and
                        m["payload"]["records"][0]["value"]["revision"] == payload["revision"]+1 and
                        m["payload"]["records"][0]["value"]["mode"] == mode), None)
                    if match is not None:
                        delays.append(round((match-started)*1000,3))
                        break
                    await asyncio.sleep(.02)
                else:
                    raise AssertionError("Program change not delivered within 1.5 s")
            stable = time.monotonic()
            await asyncio.sleep(6.5)
            events = [(stamp,m) for stamp,m in program_events if stamp >= stable]
            check(len(events)>=5 and all(m["type"]=="state.event" and
                  m["payload"]["records"][0].keys()=={"id","measurement_time","received_time",
                      "publication_time","age_ms","received_age_ms"} for _,m in events),
                  "Stable Program must deliver freshness only")
            ages = [m["payload"]["records"][0] for _,m in events]
            gaps = [(events[i+1][0]-events[i][0])*1000 for i in range(len(events)-1)]
            check(all((r["age_ms"] if r["age_ms"] is not None else r["received_age_ms"])+gap<3000
                      for r,gap in zip(ages,gaps)), "Program freshness deadline crossed")
            print("INSPECTOR_MODE_SCH_SDH_ROUNDTRIP PASS",flush=True)
            print("PROGRAM_ON_CHANGE_WSS_PASS",json.dumps({"mode_change_ms":delays,
                  "freshness_events":len(events),"max_gap_ms":round(max(gaps),3)}),flush=True)
            # PIN verification rate limit is real; wait rather than bypass it.
            await asyncio.sleep(2.1)
            dup = await req(newcomer, "/login", {"pin": pins["inspector"]}, status=409)
            check(dup["state"]=="INSPECTOR_OCCUPIED", "Duplicate Inspector admitted")
            for c in observers:
                await admit(c, "/observe", "OBSERVER", {})
            check((await req(newcomer, "/observe", {}, status=409))["state"]=="OBSERVER_LIMIT",
                  "Observer limit not enforced")
            old_cookie = observers[0].cookie()
            try:
                async with connect(origin.replace("https:", "wss:")+"/ws/v1/control", ssl=context,
                                   origin=origin, additional_headers={"Cookie": old_cookie},
                                   open_timeout=4, close_timeout=1, proxy=None) as ws:
                    # Server may accept handshake then immediately close 1008.
                    from websockets.exceptions import ConnectionClosed
                    try:
                        await asyncio.wait_for(ws.recv(), 3)
                    except ConnectionClosed as error:
                        check(error.rcvd is not None and error.rcvd.code==1008, "Unexpected Observer close")
                    else:
                        raise AssertionError("Observer Control admitted")
            except InvalidStatus as error:
                check(error.response.status_code==403, "Unexpected Observer handshake status")
            developer = observers.pop(0)
            await admit(developer, "/developer", "DEVELOPER", {"pin": pins["developer"]})
            check((await req(Client(origin, context), headers={"Cookie":old_cookie}))["state"]=="AUTH_REQUIRED",
                  "Old role cookie still valid")
            await admit(newcomer, "/observe", "OBSERVER", {})
            observers.append(newcomer)
            # Three actual read-only State peers in addition to two controllers.
            for c in observers:
                w = await open_wire(stack, c, "state")
                registry = (await asyncio.to_thread(c.json, "/api/v1/registry"))["payload"]
                snapshots = await state_sync(w, registry_groups=registry["groups"])
                check(any(r["id"]=="system.cpu.utilization" and r["source"]=="LIVE" and r["validity"]=="VALID"
                          for s in snapshots for r in s["records"]), "Observer LIVE sample missing")
                await record_state(c, snapshots)
                tasks.append(asyncio.create_task(drain(w)))
            dc, dv = await bind(stack, developer)
            check(not dv["owned"] and dv["owner_role"]=="INSPECTOR", "Elevation took control")
            check(len(browser_states)==5, "Peripheral role projection incomplete")
            print("FIVE_PEER_CAMERA_STORAGE_SDH_PROJECTION_PASS",flush=True)
            old = await program_state(inspector)
            denied_payload = {"mode":"AUTO" if old["mode"]=="MAN" else "MAN",
                              "revision":old["revision"],"logic_instance":old["logic_instance"],**lease(held)}
            for c in (developer,*observers):
                await asyncio.to_thread(c.json,PROGRAM,post=denied_payload,status=403)
            print("PROGRAM_NONOWNER_OBSERVER_DENIED PASS",flush=True)
            # Five sessions: passive Developer receives independent native
            # anchors; Inspector heartbeat remains active. No status request.
            anchors = []
            async with dc.lock:
                end = time.monotonic()+5
                while len(anchors)<3 and time.monotonic()<end:
                    msg = await asyncio.wait_for(dc.receive(), max(.01,end-time.monotonic()))
                    check(msg["type"]=="control.liveness" and msg["payload"]=={}, "Idle standby projection changed")
                    anchors.append(time.monotonic())
            check(len(anchors)==3, "Missing independent standby liveness")
            print("CONTROL_STANDBY_LIVENESS_PASS", json.dumps({
                "max_gap_ms":max(b-a for a,b in zip(anchors, anchors[1:]))*1000}), flush=True)
            pulse_stop.set()
            await pulse
            tasks.remove(pulse)
            now = held  # every owner heartbeat ACK above proved the same lease
            started = time.monotonic()
            take = await dc.exchange("control.take", {"generation":dv["generation"]}, "control.snapshot")
            check(take["owned"] and take["owner_role"]=="DEVELOPER" and lease(take)!=lease(held),
                  "Explicit takeover failed")
            pulse_stop.clear()
            pulse = asyncio.create_task(pulse_loop(dc, take))
            tasks.append(pulse)
            overridden = await ic.control_update(lambda v: not v["owned"] and v["owner_role"]=="DEVELOPER")
            take_push_ms = (time.monotonic()-started)*1000
            check(overridden["lease_id"] is None, "Non-owner lease leak")
            superseded = await ic.exchange("control.heartbeat", {**lease(held), "sequence":999}, "control.snapshot")
            check(not superseded["accepted"],
                  "Old lease still accepted")
            result = await dc.exchange("control.request",
                {"request_id":str(uuid4()), "command_id":"camera.capture", **lease(take)}, "control.receipt")
            check(result["state"]=="REJECTED" and result["error_code"]=="CAPTURE_UNAVAILABLE", "Capture not gated")
            profile = await asyncio.to_thread(developer.json, NETWORK)
            check(profile["state"]=="READY" and profile["command_enabled"] is True
                  and profile["current"]==profile["confirmed"] and profile["pending"] is None,
                  "Operational Network Profile maintenance projection unavailable")
            # Developer was the last peer synchronized. Match its public SDH
            # revision against protected details from the same stable root view.
            public = required_record(browser_states[-1]["snapshots"],
                                     "network_profile", "network.profile")["value"]
            check(profile["status_revision"]==public["status_revision"]
                  and profile["current"]==public["active"] and profile["confirmed"]==public["confirmed"],
                  "Protected details do not match SDH profile evidence")
            for c in (inspector, *observers):
                await asyncio.to_thread(c.json, NETWORK, status=403)
            print("NETWORK_PROFILE_MAINTENANCE_VISIBILITY_PASS", flush=True)
            print("NETWORK_PROFILE_SDH_DETAILS_REVISION_PASS", flush=True)
            maintenance = await asyncio.to_thread(developer.json, MAINT)
            check(maintenance["state"]=="DISABLED" and maintenance["hardware_dispatch"] is False,
                  "Native maintenance capability incorrectly enabled")
            # Read-only tests: deny before dispatch. Invalid action values also
            # ensure no physical command even if an unexpected adapter is loaded.
            for path, body in ((MAINT+"/power", {"action":"acceptance-invalid", **lease(take)}),
                               (NETWORK+"/switch", {"profile":"acceptance-invalid"}),
                               (NETWORK+"/confirm", {"id":"acceptance-invalid"})):
                v = await asyncio.to_thread(developer.json, path, post=body, status=403)
                check(v["state"]=="FORBIDDEN", "Direct OS route not disabled")
            pulse_stop.set()
            await pulse
            tasks.remove(pulse)
            started = time.monotonic()
            released = await dc.exchange("control.release", lease(take), "control.snapshot")
            check(released["accepted"] and not released["owned"], "Developer release failed")
            restored = await ic.control_update(lambda v: v["owned"])
            print("CONTROL_ON_CHANGE_WSS_PASS", json.dumps({"take_push_ms":take_push_ms,
                "handback_push_ms":(time.monotonic()-started)*1000}), flush=True)
            check(restored["owned"] and restored["lease_id"]!=held["lease_id"], "Inspector not restored")
            check((await req(developer, "/logout", {}))["state"]=="AUTH_REQUIRED", "Logout not confirmed")
            print("FIVE_HTTPS_SESSIONS_LIVE_SDH_TAKE_RELEASE_AND_DENIAL PASS", flush=True)
            probe = Path(__file__).resolve().parents[2]/"web/tests/contract_probe.mjs"
            await asyncio.to_thread(subprocess.run, [os.environ["YORIK_TEST_NODE"], str(probe)],
                input=json.dumps({"controls":[held,dv,now,take,superseded,released,restored],
                                  "states":browser_states}), text=True, timeout=10, check=True)
            # Leave one authenticated cookie for the parent restart fence.
            return inspector.cookie()
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)


if __name__=="__main__":
    import os
    check(os.getuid()!=0 and len(sys.argv)==4, "Nonroot HTTPS client required")
    result = asyncio.run(asyncio.wait_for(scenario(json.load(sys.stdin), sys.argv[2], sys.argv[3]), 50))
    # Private pipe only; caller removes the cookie from output.
    Path(sys.argv[1]).write_text(result)
