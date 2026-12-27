"""Isolated native SDH/Monitor/SCH -> actual Web gateways and five ASGI State peers.

Run via sudo using the Web venv, with generated contracts on PYTHONPATH.
The Web child runs as the invoking non-root user with separate temporary
SCH Web and SDH read capabilities, mirroring operational group separation.
No live socket, TLS service, account database, archive or hardware action.
"""
import argparse
import asyncio
from contextlib import ExitStack
import ipaddress
import json
import os
from pathlib import Path
import select
import shutil
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

def check(ok, label):
    if not ok:
        raise AssertionError(label)


def marker(process, expected, timeout=15):
    check(bool(select.select([process.stdout], [], [], timeout)[0]), "Web phase timeout: " + expected)
    line = process.stdout.readline().strip()
    check(line == expected, f"Web phase {expected}: {line}")
    print(expected + " PASS", flush=True)


async def reader():
    from app import main
    from app.gateways.data_gateway import DataUnavailable
    from app.protocol import CONTROL_SERVER_TYPES, decode_message, encode_message
    from app.sessions.permissions import registry_view
    from app.sessions.preview import Role
    from test_state_connection import SocketPeer, HOST, ORIGIN, subscribe_initial, wait_synchronized

    check(os.getuid() == os.geteuid() != 0 and os.getgid() == os.getegid(), "reader isolation")
    check(os.getgid() == int(os.environ["YORIK_SCH_WEB_GID"]) and
          set(os.getgroups()) == {int(os.environ["YORIK_SDH_READ_GID"])}, "Web capability groups")
    gateway = main.get_data_gateway()
    routes = {route.path for route in main.app.routes}
    check(not ({"/api/v1/development/computing", "/api/v1/development/network"} & routes),
          "legacy OS path still mounted")
    pool, controls, access = main.state_connections, main.control_connections, main.access
    check(access.native is not None and getattr(access, "ownership", None) is None,
          "native SCH grant required; no parallel owner")
    access.origin, access.host = ORIGIN, HOST
    access.network = ipaddress.IPv4Network("192.168.10.0/24")
    peers = []
    control = None
    status_task = None
    native_watch = None
    cpu = "system.cpu.utilization"
    heartbeat_count = 0

    def record(body):
        return next(r for r in body["records"] if r["id"] == cpu)

    async def await_cpu(peer, validity, timeout=12):
        end = time.monotonic()+timeout
        while time.monotonic()<end:
            msg = await peer.next_message(timeout=max(.01, end-time.monotonic()))
            body = msg["payload"]
            if msg["type"] in ("state.snapshot", "state.delta") and body["group"] == "computing":
                r = record(body)
                if r["validity"] == validity:
                    return body
        raise AssertionError("CPU state not observed: " + validity)

    async def control_exchange(kind, payload):
        await control.incoming.put({"type":"websocket.receive", "text":encode_message(
            kind, payload, stream_id=control.stream)})
        end = time.monotonic()+2
        while time.monotonic()<end:
            event = await control.event(max(.01,end-time.monotonic()))
            check(event["type"] == "websocket.send", "control closed during SDH transition")
            msg = decode_message(event["text"], allowed_types=CONTROL_SERVER_TYPES)
            if msg["type"] in ("control.update","control.liveness"):
                continue
            check(msg["type"] == "control.snapshot", "unexpected control response")
            return msg["payload"]
        raise AssertionError("Control response deadline")

    async def status_loop(generation, lease_id):
        nonlocal heartbeat_count
        sequence = 0
        while True:
            sequence += 1
            result = await control_exchange("control.heartbeat",
                {"generation":generation,"lease_id":lease_id,"sequence":sequence})
            check(result["accepted"] and result["owned"] and result["generation"] == generation
                  and result["lease_id"] == lease_id and not result["hardware_dispatch"],
                  "SDH changed logical control authority")
            heartbeat_count += 1
            await asyncio.sleep(.35)

    async def phase(validity, name, previous=None):
        bodies = await asyncio.gather(*(await_cpu(p, validity) for p in peers))
        if previous is not None:
            check(all(b["sample_sequence"] > old["sample_sequence"] for b,old in zip(bodies,previous)),
                  "Web sequence regression")
        check(all((record(b)["value"] is None) == (validity == "UNINITIALIZED") for b in bodies),
              "unexpected CPU value")
        # Prove at least one actual native ACK after the phase was observed,
        # rather than merely that the heartbeat coroutine has not stopped.
        before_count = heartbeat_count
        deadline = time.monotonic() + 2
        while heartbeat_count == before_count:
            check(not status_task.done() and time.monotonic() < deadline, "native heartbeat missing in " + name)
            await asyncio.sleep(.02)
        print(name, flush=True)
        return bodies

    try:
        await access.native.start()
        native_watch = asyncio.create_task(main.watch_native(access.native))
        # CPU needs two actual samples; no synthetic producer or fallback.
        deadline = time.monotonic()+12
        while time.monotonic()<deadline:
            try:
                if record(gateway.snapshot("computing"))["validity"] == "VALID":
                    break
            except DataUnavailable:
                pass
            await asyncio.sleep(.1)
        else:
            raise AssertionError("Initial actual CPU data unavailable")
        roles = [Role.INSPECTOR, Role.DEVELOPER] + [Role.OBSERVER]*3
        async def issue(role, previous=None):
            # PIN/session HTTP acceptance is covered separately. This fixture
            # uses the real credential publication path, including native ACK.
            deadline = access.sessions[previous].expires if previous else time.monotonic()+120
            response = await access._issue(role, "AUTHENTICATED", expires=deadline, previous=previous)
            check(response.status_code == 200 and "set-cookie" in response.headers, "native session admission")
            return response.headers["set-cookie"].split(";", 1)[0].split("=", 1)[1]

        inspector = await issue(Role.INSPECTOR)
        observer = await issue(Role.OBSERVER)
        developer = await issue(Role.DEVELOPER, previous=observer)
        tokens = [inspector, developer] + [await issue(Role.OBSERVER) for _ in range(3)]
        for token in tokens:
            peers.append(SocketPeer(token=token).start(pool, access, lambda: gateway))
        await asyncio.gather(*(p.hello() for p in peers))
        registry = gateway.registry_payload()
        check("TEST" not in registry["assignments"].values()
              and all(group["id"] != "test" for group in registry["groups"]), "runtime publishes fixture")

        async def synchronize(peer, token, role):
            groups = registry_view(registry, role)["groups"]
            expected = 10 if role == Role.OBSERVER else 11
            check(len(groups) == expected, "Unexpected authorized group count")
            check(("program" in {g["id"] for g in groups}) == (role != Role.OBSERVER),
                  "Program role scope")
            for group in groups:
                await subscribe_initial(peer, group)
            await wait_synchronized(pool, token, peer.stream)

        # Follow precisely the Registry-driven Control bootstrap contract.
        # All five peers must settle every authorized group, not just computing.
        await asyncio.gather(*(synchronize(p,t,r) for p,t,r in zip(peers,tokens,roles)))
        check(pool.active_count == 5 and all(pool.synchronized(t,p.stream)
              for p,t in zip(peers,tokens)), "five State peers")
        control = SocketPeer(token=tokens[0])
        control.task = asyncio.create_task(controls.serve(control.socket, access))
        check((await control.event())["type"] == "websocket.accept", "control not accepted")
        hello = decode_message((await control.event())["text"], allowed_types=CONTROL_SERVER_TYPES)
        control.stream = hello["stream_id"]
        check(hello["type"] == "control.hello" and not hello["payload"]["hardware_dispatch"], "control hello")
        held = await control_exchange("control.bind", {"state_stream":peers[0].stream})
        check(held["owned"] and held["owner_role"] == "INSPECTOR" and held["lease_id"], "native control lease absent")
        status_task = asyncio.create_task(status_loop(held["generation"],held["lease_id"]))
        before = await phase("VALID","LIVE_READY")
        lost = await phase("SIGNAL_LOST","LOSS_READY",before)
        empty = await phase("UNINITIALIZED","EMPTY_READY",lost)
        recovered = await phase("VALID","RECOVERED",empty)
        states = [{"registry":registry_view(gateway.registry_payload(), role),
                   "snapshots":[before[i],lost[i],empty[i],recovered[i]]}
                  for i,role in enumerate(roles)]
        probe = Path(__file__).with_name("contract_probe.mjs").resolve()
        await asyncio.to_thread(subprocess.run,[os.environ["YORIK_TEST_NODE"],str(probe)],
                                input=json.dumps({"states":states}),text=True,check=True,timeout=5)
        status_task.cancel()
        results = await asyncio.gather(status_task, return_exceptions=True)
        check(isinstance(results[0], asyncio.CancelledError), "control heartbeat failed")
        for peer in peers:
            await peer.disconnect()
        check(pool.active_count == 0, "State clients not closed")
    finally:
        if status_task is not None:
            if not status_task.done():
                status_task.cancel()
            await asyncio.gather(status_task, return_exceptions=True)
        if control is not None and not control.task.done():
            await control.incoming.put({"type":"websocket.disconnect","code":1000})
            await asyncio.wait_for(control.task,4)
        for peer in peers:
            if not peer.task.done():
                peer.task.cancel()
                await asyncio.gather(peer.task, return_exceptions=True)
        if native_watch is not None:
            native_watch.cancel()
            await asyncio.gather(native_watch, return_exceptions=True)
        access.native.retire()
        gateway.close()


def supervisor(args):
    from accept_sdh_authority import child, ready, stop_clean, unused_ids, REV, PRODUCERS
    from libraries.sdh.lifecycle import LifecycleClient
    from libraries.sch.client import LifecycleClient as SCHLifecycleClient
    from libraries.ycl.transport import SharedAccess

    check(os.geteuid() == 0, "sudo supervisor required")
    reader_uid = int(os.environ.get("SUDO_UID","0"))
    check(reader_uid > 0, "invoke through sudo from the Web user")
    for binary in (args.sdh, args.monitor, args.sch, args.node):
        check(binary.is_absolute() and binary.is_file() and os.access(binary, os.X_OK),
              "explicit executable required: " + str(binary))
    sdh_uid, monitor_uid, sdh_gid, monitor_gid, reader_gid, admin_gid, sch_uid, sch_gid, web_gid, sch_admin_gid = unused_ids(10)
    with (tempfile.TemporaryDirectory(prefix="yr-sdh-web-", dir="/run") as work,
          tempfile.TemporaryDirectory(prefix="yr-sdh-web-bin-", dir="/var/tmp") as bins):
        root, binroot = Path(work), Path(bins)
        root.chmod(0o755)
        binroot.chmod(0o755)
        for src, dst in ((args.sdh, binroot/"sdh"),(args.monitor,binroot/"monitor"),(args.sch,binroot/"sch")):
            shutil.copyfile(src,dst)
            dst.chmod(0o755)
        ipc = root/"ipc"
        ipc.mkdir(mode=0o755)
        ipc.chmod(0o755)
        for name,gid in (("read",reader_gid),("admin",admin_gid),("system",monitor_gid)):
            path = ipc/name
            path.mkdir()
            os.chown(path,sdh_uid,gid)
            path.chmod(0o2750)
        paths = [ipc/"read/snapshot.sock",ipc/"read/state.sock",ipc/"admin/lifecycle.sock",ipc/"system/receiver.sock"]
        admin = LifecycleClient(ipc,REV,SharedAccess(sdh_uid,admin_gid))
        cmd = ("--local",ipc,reader_gid,admin_gid,monitor_gid)
        def monitor_command():
            state = admin.activate(admin.status("system"))
            return ("--local",ipc,sdh_uid,monitor_gid,state.sdh_generation,
                    *(dict(state.epochs)[p] for p in PRODUCERS))
        sch_root = root/"sch"
        sch_root.mkdir(mode=0o755)
        sch_root.chmod(0o755)
        for name, gid, mode in (("private", sch_gid, 0o700), ("web", web_gid, 0o2750),
                                ("admin", sch_admin_gid, 0o2750)):
            path = sch_root/name
            path.mkdir()
            os.chown(path, sch_uid, gid)
            path.chmod(mode)
        sch_socket, lifecycle = sch_root/"web/cmd.sock", sch_root/"admin/lifecycle.sock"
        admin_instance = str(uuid4())
        sch_admin = SCHLifecycleClient(lifecycle, admin_instance, SharedAccess(sch_uid, sch_admin_gid))
        home = root/"web-home"
        home.mkdir()
        os.chown(home, reader_uid, web_gid)
        home.chmod(0o700)
        with ExitStack() as stack:
            sch = stack.enter_context(child(binroot/"sch",sch_uid,sch_gid,
                "--logical-only",sch_root,web_gid,sch_admin_gid,admin_instance))
            ready(sch,[sch_socket,lifecycle],"SCH_LOGICAL_READY")
            cold = sch_admin.status()
            check(not cold.active and not cold.instance and not cold.fault, "SCH cold start")
            grant = sch_admin.activate(cold)
            sdh = stack.enter_context(child(binroot/"sdh",sdh_uid,sdh_gid,*cmd))
            ready(sdh,paths,"SDH_LOCAL_READY")
            monitor = stack.enter_context(child(binroot/"monitor",monitor_uid,monitor_gid,*monitor_command()))
            env = {"PATH":"/usr/bin:/bin","HOME":str(home),
                   "PYTHONPATH":os.environ["PYTHONPATH"],"YORIK_DATA_SOURCE":"SDH",
                   "YORIK_SDH_ROOT":str(ipc),"YORIK_SDH_UID":str(sdh_uid),
                   "YORIK_SDH_READ_GID":str(reader_gid),"LC_ALL":"C","YORIK_TEST_NODE":str(args.node),
                   "YORIK_SCH_SOCKET":str(sch_socket),"YORIK_SCH_GENERATION":grant.generation,
                   "YORIK_SCH_ADAPTER_INSTANCE":grant.instance,"YORIK_SCH_OWNER_UID":str(sch_uid),
                   "YORIK_SCH_WEB_GID":str(web_gid)}
            with subprocess.Popen([sys.executable,"-B",str(Path(__file__).resolve()),"--reader"],
                  user=reader_uid, group=web_gid, extra_groups=(reader_gid,), close_fds=True,
                  env=env, text=True, stdout=subprocess.PIPE) as web:
                try:
                    marker(web,"LIVE_READY")
                    stop_clean(sdh,"SDH_LOCAL_CLEAN_STOP")
                    out,err = monitor.communicate(timeout=5)
                    check(monitor.returncode != 0 and "SYSTEM_MONITOR_FAILED" in err,"old Monitor survived SDH loss")
                    marker(web,"LOSS_READY")
                    fresh = stack.enter_context(child(binroot/"sdh",sdh_uid,sdh_gid,*cmd))
                    ready(fresh,paths,"SDH_LOCAL_READY")
                    marker(web,"EMPTY_READY")
                    replacement = stack.enter_context(child(binroot/"monitor",monitor_uid,monitor_gid,*monitor_command()))
                    marker(web,"RECOVERED")
                    marker(web,"BROWSER_CONTRACT_PASS",timeout=8)
                    check(web.wait(timeout=8)==0,"Web reader failed cleanup")
                    stop_clean(replacement,"SYSTEM_MONITOR_CLEAN_STOP")
                    stop_clean(fresh,"SDH_LOCAL_CLEAN_STOP")
                finally:
                    if web.poll() is None:
                        web.kill()
                        web.wait(timeout=5)
            # Retire only after the Web process has exited; no session replay.
            current = sch_admin.status(grant.generation)
            check(current.active and current.instance == grant.instance and not current.fault,
                  "SCH generation/grant changed during SDH recovery")
            retired = sch_admin.retire(current)
            check(not retired.active and not retired.fault, "SCH retirement")
            stop_clean(sch,"SCH_LOGICAL_CLEAN_STOP")
    print(json.dumps({"result":"SDH_WEB_GATEWAY_PASS","state_peers":5,"control_heartbeat_during_loss":True,
                      "native_sch":True,"browser_contract":True,
                      "persistent_configuration_changed":False,"hardware_commands":False},indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reader",action="store_true")
    parser.add_argument("--sdh",type=Path)
    parser.add_argument("--monitor",type=Path)
    parser.add_argument("--sch",type=Path)
    parser.add_argument("--node",type=Path)
    args = parser.parse_args()
    if args.reader:
        asyncio.run(reader())
    else:
        check(args.sdh and args.monitor and args.sch and args.node and args.node.is_absolute() and args.node.is_file(),
              "Native binaries and explicit Node executable required")
        supervisor(args)
