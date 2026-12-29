"""Root-orchestrated sacrificial TEST ledger with real separate Linux identities.

No account creation, systemd changes, production paths or synthetic LIVE records.
Use existing source service users; their qualification processes have only the
selected primary GID, no supplementary groups. The server is nobody, not Logger.
"""
import argparse
from dataclasses import replace
import grp
import json
import os
from pathlib import Path
import pwd
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

from logger.store import Event, EventStore

ACTORS = {"sch": ("yorik-sch", "yorik-sch"),
          "ssm": ("yorik-ssm", "yorik-sdh-safety"),
          "logic": ("yorik-logic", "yorik-sdh-logic"),
          "motion": ("yorik-motion", "yorik-sdh-motion"),
          "web": ("yorik-web", None),
          "read": ("yorik-web", "yorik-web")}
from logger.live import SOURCES


def child(root, config, action, *args):
    from threading import Event as Stop
    from logger.live import serve
    from logger.protocol import event_to_wire, make_request, validate_reply
    from libraries.ycl.transport import LocalDealer, SharedAccess
    import logger_event_v1_pb2 as w
    import ycl_transport_v1_pb2 as ycl
    owner, groups = config
    if action == "init":
        with EventStore(root / "data", normal_limit=16, critical_limit=8, create=True):
            pass
    elif action == "serve":
        stop = Stop()
        signal.signal(signal.SIGTERM, lambda *_: stop.set())
        serve(root / "data", root / "ipc", groups, stop=stop, namespace="TEST")
    elif action == "denied":
        path = root / "ipc" / args[0] / (args[1] + ".sock")
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(1)
            try:
                sock.connect(str(path))
            except PermissionError:
                return
            raise AssertionError("cross-capability socket connect was not denied")
    elif action == "rpc":
        name, lane, operation, instance, generation, body = args
        generation = generation or None
        payload = {"status": w.StatusRequest, "page": lambda: w.PageRequest(limit=16),
                   "append": lambda: w.AppendRequest(event=event_to_wire(Event(**json.loads(body))))}[operation]()
        req = make_request(instance, payload, generation, 1000)
        with LocalDealer(root / "ipc" / name / (lane + ".sock"),
                         hwm=1, access=SharedAccess(owner, groups[name])) as client:
            reply = validate_reply(client.exchange(req.SerializeToString(), 1000), req)
        result = {"result": reply.header.result, "generation": reply.header.worker_generation}
        if reply.header.result == ycl.OK:
            if operation == "append":
                result.update(state=reply.append.state, created=reply.append.created,
                              sequence=reply.append.receipt.sequence, hash=reply.append.receipt.sha256)
            elif operation == "page":
                result.update(ids=[r.event.event_id for r in reply.page.records])
        print(json.dumps(result))


def parent(generated):
    if os.getuid() != 0:
        raise SystemExit("root required solely for sacrificial cross-UID test")
    import logger_event_v1_pb2 as w
    import ycl_transport_v1_pb2 as ycl
    repo = Path(__file__).resolve().parents[1]
    # Web's two capabilities need separate groups even before deployment.
    # An unassigned numeric GID exists only on sacrificial nodes/processes.
    allocated = {g.gr_gid for g in grp.getgrall()}
    disposable = next(g for g in range(59000, 60000) if g not in allocated)
    actors = {name: (pwd.getpwnam(user).pw_uid,
                     disposable if group is None else grp.getgrnam(group).gr_gid)
              for name, (user, group) in ACTORS.items()}
    account = pwd.getpwnam("nobody")
    owner = (account.pw_uid, account.pw_gid)
    assert actors["web"][0] == actors["read"][0]
    assert len({uid for uid, _ in (*actors.values(), owner)}) == len(actors)
    assert len({gid for _, gid in (*actors.values(), owner)}) == len(actors) + 1
    assert all(uid > 0 and gid > 0 for uid, gid in (*actors.values(), owner))
    config = json.dumps([owner[0], {name: gid for name, (_, gid) in actors.items()}])
    with tempfile.TemporaryDirectory(prefix="yorik-log-qual-", dir="/run") as tmp:
        root = Path(tmp)
        root.chmod(0o755)
        stage = root / "code"
        # Copy only trusted source/bindings from the checked-out release.
        for directory in ("logger", "libraries/ycl"):
            target = stage / directory
            target.mkdir(parents=True, mode=0o755)
            for path in (repo / directory).glob("*.py"):
                shutil.copyfile(path, target / path.name)
        shutil.copyfile(__file__, stage / "qualification.py")
        for path in generated.glob("*_pb2.py"):
            shutil.copyfile(path, stage / path.name)
        for directory in [stage, *[p for p in stage.rglob("*") if p.is_dir()]]:
            directory.chmod(0o755)
        for path in stage.rglob("*.py"):
            path.chmod(0o644)
        data = root / "data"
        data.mkdir(mode=0o700)
        os.chown(data, *owner)
        ipc = root / "ipc"
        ipc.mkdir(mode=0o755)
        for name, (_, gid) in actors.items():
            path = ipc / name
            path.mkdir()
            os.chown(path, owner[0], gid)
            path.chmod(0o2750)

        def command(identity, action, *args, start=False):
            argv = [sys.executable, "-B", str(stage / "qualification.py"),
                    "--child", str(root), config, action, *args]
            options = dict(user=identity[0], group=identity[1], extra_groups=[], cwd=stage,
                           env={"PATH": "/usr/bin:/bin", "PYTHONPATH": str(stage)})
            if start:
                return subprocess.Popen(argv, **options)
            return subprocess.check_output(argv, timeout=5, text=True, **options)

        command(owner, "init")
        proc = command(owner, "serve", start=True)

        def rpc(actor, route, lane, operation, gen="", event=None):
            instance = event.producer_instance if event else str(uuid4())
            from dataclasses import asdict
            return json.loads(command(actors[actor], "rpc", route, lane, operation,
                                      instance, gen, json.dumps(asdict(event)) if event else ""))

        def ready():
            until = time.monotonic() + 10
            while proc.poll() is None and time.monotonic() < until:
                if all((ipc / n / ("read.sock" if n == "read" else "normal.sock")).is_socket()
                       for n in actors):
                    try:
                        return rpc("read", "read", "read", "status")["generation"]
                    except subprocess.CalledProcessError:
                        pass
                time.sleep(0.05)
            raise AssertionError("sacrificial Logger not ready")

        try:
            gen = ready()
            accepted = []
            for name, source in SOURCES.items():
                for other in actors:
                    if other != name:
                        command(actors[name], "denied", other, "read" if other == "read" else "normal")
                        if other != "read":
                            command(actors[name], "denied", other, "critical")
                assert rpc(name, name, "normal", "status")["generation"] == gen
                assert rpc(name, name, "normal", "page", gen)["result"] == ycl.INVALID_REQUEST
                e = Event(str(uuid4()), "TEST", source, str(uuid4()), str(uuid4()),
                          time.monotonic_ns(), "NOTICE", "OBSERVED", "QUALIFICATION", "SYSTEM")
                for wrong in SOURCES.values():
                    if wrong != source:
                        assert rpc(name, name, "normal", "append", gen,
                                   replace(e, source=wrong))["result"] == ycl.INVALID_REQUEST
                for bad, lane in ((replace(e, namespace="LIVE"), "normal"), (e, "critical")):
                    assert rpc(name, name, lane, "append", gen, bad)["result"] == ycl.INVALID_REQUEST
                a = rpc(name, name, "normal", "append", gen, e)
                assert a["state"] == w.COMMITTED and a["created"]
                accepted.append((name, e, a))
                critical = replace(e, event_id=str(uuid4()), severity="CRITICAL")
                a = rpc(name, name, "critical", "append", gen, critical)
                assert a["state"] == w.COMMITTED and a["created"]
                accepted.append((name, critical, a))
                command(actors["read"], "denied", name, "normal")
                command(actors["read"], "denied", name, "critical")
            # A different service identity with no capability cannot access any lane.
            outsider = pwd.getpwnam("yorik-vision")
            for name in actors:
                command((outsider.pw_uid, outsider.pw_gid), "denied", name,
                        "read" if name == "read" else "normal")
            assert rpc("read", "read", "read", "append", gen, accepted[0][1])["result"] == ycl.INVALID_REQUEST
            assert set(rpc("read", "read", "read", "page", gen)["ids"]) == {e.event_id for _, e, _ in accepted}
            proc.kill()
            proc.wait(timeout=10)
            proc = command(owner, "serve", start=True)
            new = ready()
            assert new != gen
            for name, e, prior in accepted:
                lane = "critical" if e.critical else "normal"
                a = rpc(name, name, lane, "append", new, e)
                assert a["state"] == w.COMMITTED and not a["created"]
                assert (a["sequence"], a["hash"]) == (prior["sequence"], prior["hash"])
            proc.terminate()
            assert proc.wait(timeout=10) == 0
            print("LOGGER_C23_CAPABILITIES_PASS")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=10)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--child":
        child(Path(sys.argv[2]), json.loads(sys.argv[3]), *sys.argv[4:])
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("--generated", type=Path, required=True)
        parent(parser.parse_args().generated.resolve())
