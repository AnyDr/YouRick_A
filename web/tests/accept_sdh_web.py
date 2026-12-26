"""Isolated native SDH/Monitor -> actual Web gateway and five ASGI State peers.

Run via sudo using the Web venv, with generated contracts on PYTHONPATH.
The Web child runs as the invoking non-root user with only the temporary read
GID; no live socket, TLS service, account database, archive or hardware action.
"""
import argparse
import asyncio
from contextlib import ExitStack
import ipaddress
import json
import os
from pathlib import Path
import pwd
import secrets
import select
import shutil
import subprocess
import sys
import tempfile
import time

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
    from app.sessions.control import ControlConnections
    from app.sessions.permissions import registry_view
    from app.sessions.preview import PreviewAccess, Role, Session
    from app.sessions.state import StateConnections
    from test_state_connection import SocketPeer, HOST, ORIGIN

    check(os.getuid() == os.geteuid() != 0 and not os.getgroups(), "reader isolation")
    check(os.getgid() == int(os.environ["YORIK_SDH_READ_GID"]), "reader GID")
    gateway = main.get_data_gateway()
    routes = {route.path for route in main.app.routes}
    check(not ({"/api/v1/development/computing", "/api/v1/development/network"} & routes),
          "legacy OS path still mounted")
    pool = StateConnections()
    controls = ControlConnections(pool, lambda: True)
    access = PreviewAccess(recovery_ready=controls.recovery_ready)
    access.origin, access.host = ORIGIN, HOST
    access.network = ipaddress.IPv4Network("192.168.10.0/24")
    peers = []
    control = None
    status_task = None
    cpu = "system.cpu.utilization"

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

    async def subscribe(peer, group):
        interval = {"computing":1000, "storage":5000, "network":1000, "test":None}[group]
        await peer.incoming.put({"type":"websocket.receive", "text":encode_message(
            "state.subscribe", {"group":group, "interval_ms":interval}, stream_id=peer.stream)})
        end = time.monotonic()+8
        ack = sample = False
        while time.monotonic()<end:
            msg = await peer.next_message(timeout=max(.01,end-time.monotonic()))
            if msg["payload"].get("group") == group:
                ack |= msg["type"] == "state.subscription"
                sample |= msg["type"] == "state.snapshot"
            if ack and sample:
                return
        raise AssertionError("Initial state not synchronized: " + group)

    async def control_exchange(kind, payload):
        await control.incoming.put({"type":"websocket.receive", "text":encode_message(
            kind, payload, stream_id=control.stream)})
        event = await control.event(2)
        check(event["type"] == "websocket.send", "control closed during SDH transition")
        msg = decode_message(event["text"], allowed_types=CONTROL_SERVER_TYPES)
        check(msg["type"] == "control.snapshot", "unexpected control response")
        return msg["payload"]

    async def status_loop(generation, lease_id):
        sequence = 0
        while True:
            sequence += 1
            result = await control_exchange("control.heartbeat",
                {"generation":generation,"lease_id":lease_id,"sequence":sequence})
            check(result["accepted"] and result["generation"] == generation and result["lease_id"] == lease_id,
                  "SDH changed logical control authority")
            await asyncio.sleep(.35)

    async def phase(validity, name, previous=None):
        bodies = await asyncio.gather(*(await_cpu(p, validity) for p in peers))
        if previous is not None:
            check(all(b["sample_sequence"] > old["sample_sequence"] for b,old in zip(bodies,previous)),
                  "Web sequence regression")
        check(all((record(b)["value"] is None) == (validity == "UNINITIALIZED") for b in bodies),
              "unexpected CPU value")
        check(status_task is None or not status_task.done(), "control status failed")
        print(name, flush=True)
        return bodies

    try:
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
        tokens = [secrets.token_urlsafe(32) for _ in roles]
        for token, role in zip(tokens, roles):
            access.sessions[token] = Session(role, time.monotonic()+120)
            peers.append(SocketPeer(token=token).start(pool, access, lambda: gateway))
        await asyncio.gather(*(p.hello() for p in peers))
        await asyncio.gather(*(subscribe(p, "computing") for p in peers))
        for group in ("storage","network","test"):
            await subscribe(peers[0], group)
        check(pool.active_count == 5 and pool.synchronized(tokens[0], peers[0].stream), "five State peers")
        control = SocketPeer(token=tokens[0])
        control.task = asyncio.create_task(controls.serve(control.socket, access))
        check((await control.event())["type"] == "websocket.accept", "control not accepted")
        hello = decode_message((await control.event())["text"], allowed_types=CONTROL_SERVER_TYPES)
        control.stream = hello["stream_id"]
        check(hello["type"] == "control.hello" and not hello["payload"]["hardware_dispatch"], "control hello")
        held = await control_exchange("control.bind", {"state_stream":peers[0].stream})
        check(held["lease_id"] is not None, "control lease absent")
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
        gateway.close()


def supervisor(args):
    from accept_sdh_authority import child, ready, stop_clean, unused_ids, REV, PRODUCERS
    from libraries.sdh.lifecycle import LifecycleClient
    from libraries.ycl.transport import SharedAccess

    check(os.geteuid() == 0, "sudo supervisor required")
    reader_uid = int(os.environ.get("SUDO_UID","0"))
    check(reader_uid > 0, "invoke through sudo from the Web user")
    sdh_uid, monitor_uid, sdh_gid, monitor_gid, reader_gid, admin_gid = unused_ids(6)
    with (tempfile.TemporaryDirectory(prefix="yr-sdh-web-", dir="/run") as work,
          tempfile.TemporaryDirectory(prefix="yr-sdh-web-bin-", dir="/var/tmp") as bins):
        root, binroot = Path(work), Path(bins)
        root.chmod(0o755)
        binroot.chmod(0o755)
        for src, dst in ((args.sdh, binroot/"sdh"),(args.monitor,binroot/"monitor")):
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
        with ExitStack() as stack:
            sdh = stack.enter_context(child(binroot/"sdh",sdh_uid,sdh_gid,*cmd))
            ready(sdh,paths,"SDH_LOCAL_READY")
            monitor = stack.enter_context(child(binroot/"monitor",monitor_uid,monitor_gid,*monitor_command()))
            env = {"PATH":"/usr/bin:/bin","HOME":pwd.getpwuid(reader_uid).pw_dir,
                   "PYTHONPATH":os.environ["PYTHONPATH"],"YORIK_DATA_SOURCE":"SDH",
                   "YORIK_SDH_ROOT":str(ipc),"YORIK_SDH_UID":str(sdh_uid),
                   "YORIK_SDH_READ_GID":str(reader_gid),"LC_ALL":"C","YORIK_TEST_NODE":str(args.node)}
            with subprocess.Popen([sys.executable,"-B",str(Path(__file__).resolve()),"--reader"],
                  user=reader_uid, group=reader_gid, extra_groups=(), close_fds=True,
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
    print(json.dumps({"result":"SDH_WEB_GATEWAY_PASS","state_peers":5,"control_heartbeat_during_loss":True,"browser_contract":True,
                      "persistent_configuration_changed":False,"hardware_commands":False},indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reader",action="store_true")
    parser.add_argument("--sdh",type=Path)
    parser.add_argument("--monitor",type=Path)
    parser.add_argument("--node",type=Path)
    args = parser.parse_args()
    if args.reader:
        asyncio.run(reader())
    else:
        check(args.sdh and args.monitor and args.node and args.node.is_absolute() and args.node.is_file(),
              "Native binaries and explicit Node executable required")
        supervisor(args)
