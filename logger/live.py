"""Independent LIVE owner. The installed launcher fixes paths and identity."""
from contextlib import ExitStack
from pathlib import Path
import grp
import os
import pwd
import signal
from threading import Event
from uuid import uuid4

from libraries.ycl.protocol import ProtocolError
from libraries.ycl.transport import LocalRouter, SharedAccess, TransportError, reconcile_stale_endpoint
from logger.protocol import respond
from logger.store import EventStore, LIVE_NORMAL, LIVE_CRITICAL, StoreError

SOURCES = {"sch": "SCH", "ssm": "SSM", "logic": "ROBOT_LOGIC",
           "motion": "MOTION", "web": "WEB"}
DATA = Path("/var/lib/yorik-logger")
IPC = Path("/run/yorik-logger")


def serve(data, ipc, groups, *, stop, namespace="LIVE"):
    owner = os.getuid()
    if owner == 0 or owner != os.geteuid() or set(groups) != {*SOURCES, "read"}:
        raise ValueError("distinct nonroot Logger capability owner required")
    if len(set(groups.values())) != len(groups) or any(g <= 0 for g in groups.values()):
        raise ValueError("distinct capability groups required")
    limits = (LIVE_NORMAL, LIVE_CRITICAL) if namespace == "LIVE" else (16, 8)
    generation = str(uuid4())
    with ExitStack() as stack:
        store = stack.enter_context(EventStore(data, normal_limit=limits[0],
                                               critical_limit=limits[1], namespace=namespace))
        routes = []
        # Each priority/source receives at most one request per round.
        for lane in ("critical", "normal", "read"):
            for name in (("read",) if lane == "read" else SOURCES):
                path = ipc / name / (lane + ".sock")
                access = SharedAccess(owner, groups[name])
                # Systemd runs one owner; YCL refuses active, replaced or unknown sockets.
                reconcile_stale_endpoint(path, access=access)
                router = stack.enter_context(LocalRouter(path, hwm=1, access=access))
                routes.append((lane, SOURCES.get(name), router))
        print("LOGGER_READY", namespace, generation, flush=True)
        while not stop.is_set():
            for i, (lane, source, router) in enumerate(routes):
                if stop.is_set():
                    break
                try:
                    request = router.receive(20 if i == 0 else 0)
                except TransportError as exc:
                    if exc.code not in ("INVALID_ROUTE", "INVALID_FRAMING", "INVALID_SIZE"):
                        raise
                    continue
                if request is None:
                    continue
                try:
                    response = respond(request.payload, generation, lane, store, producer=source)
                except ProtocolError:
                    continue
                try:
                    router.reply(request, response)
                except TransportError as exc:
                    if exc.code != "ROUTE_UNAVAILABLE":
                        raise
                if not store.available:
                    raise StoreError("uncertain writer; supervised reopen required")
        print("LOGGER_STOPPED", namespace, flush=True)


def main(argv):
    if argv not in ([], ["--initialize"]):
        raise SystemExit("usage: launch.py [--initialize]")
    account = pwd.getpwnam("yorik-logger")
    if (os.getuid(), os.geteuid(), os.getgid(), os.getegid()) != (
            account.pw_uid, account.pw_uid, account.pw_gid, account.pw_gid) or not account.pw_uid:
        raise SystemExit("Logger identity mismatch")
    groups = {name: grp.getgrnam("yorik-logger-" + name).gr_gid for name in (*SOURCES, "read")}
    if argv:
        with EventStore(DATA, normal_limit=LIVE_NORMAL, critical_limit=LIVE_CRITICAL,
                        namespace="LIVE", create=True):
            print("LOGGER_LIVE_INITIALIZED", flush=True)
        return
    stop = Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    serve(DATA, IPC, groups, stop=stop)
