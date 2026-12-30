"""Isolated native SCH ownership / command capability with real Linux IDs.

Run as root supervisor on the Pi with either supported wire runtime. No
installed account, service, hardware or persistent configuration is touched.
"""
import argparse
import asyncio
from dataclasses import asdict
import json
import os
from pathlib import Path
import pwd
import grp
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import time

import google.protobuf as protobuf
from google.protobuf.internal import api_implementation
import zmq
import sch_command_v1_pb2 as wire
import ycl_transport_v1_pb2 as transport_wire
from accept_sch_ipc import Peer, check, uuid, REGISTRY, stop
from libraries.ycl.transport import LocalDealer, SharedAccess
from libraries.ycl.protocol import ProtocolError
from libraries.sch.client import AdapterGrant, AsyncOwnershipClient, LifecycleClient, OwnershipNoticeReader

ROOT = Path(__file__).resolve().parents[1]
S = 1_000_000_000


def identities(count=6):
    used = {u.pw_uid for u in pwd.getpwall()} | {u.pw_gid for u in pwd.getpwall()} | {g.gr_gid for g in grp.getgrall()}
    for path in Path('/proc').glob('[0-9]*/status'):
        try:
            for line in path.read_text().splitlines():
                if line.startswith(('Uid:', 'Gid:', 'Groups:')):
                    used.update(map(int, line.split()[1:]))
        except (FileNotFoundError, ProcessLookupError):
            pass
    ids = [n for n in range(59000, 60000) if n not in used]
    check(len(ids) >= count, 'unavailable test identities')
    return ids[:count]


def runtime():
    return [list(sys.version_info[:3]), zmq.__version__, zmq.zmq_version(),
            zmq.backend.Socket.__module__, protobuf.__version__, api_implementation.Type()]


def stage(root):
    root.mkdir(mode=0o755)
    for name in ('tests/accept_sch_ownership.py', 'tests/accept_sch_ipc.py',
                 'contracts/command_registry.json', 'libraries/ycl/__init__.py',
                 'libraries/ycl/protocol.py', 'libraries/ycl/transport.py',
                 'libraries/sch/client.py'):
        dst = root / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, dst)
    for module in (wire, transport_wire):
        shutil.copyfile(module.__file__, root / (module.__name__ + '.py'))
    z = Path(zmq.__file__).resolve().parent
    p = Path(protobuf.__file__).resolve().parent
    for src, dst in ((z, root / 'zmq'), (p, root / 'google/protobuf'),
                     (z.parent / 'pyzmq.libs', root / 'pyzmq.libs'),
                     (p.parent / '_upb', root / 'google/_upb')):
        if src.is_dir():
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    for name in ('six', 'typing_extensions'):
        module = sys.modules.get(name)
        if module is not None and getattr(module, '__file__', None):
            shutil.copyfile(module.__file__, root / (name + '.py'))
    for path in root.rglob('*'):
        path.chmod(0o755 if path.is_dir() else 0o644)


def stage_web(root):
    # The Web venv and home are private. Copy installed dependencies and
    # repository code into a disposable root-owned exec-enabled test stage;
    # copy no PIN, PKI, service environment, media or other user data.
    import fastapi
    site = Path(fastapi.__file__).resolve().parent.parent
    shutil.copytree(site, root / "webdeps",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pth"))
    for name in ("web/backend/app", "vision", "storage", "libraries/sdh"):
        shutil.copytree(ROOT / name, root / name,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for name in ("web/tests/accept_sch_web.py", "web/tests/test_state_connection.py",
                 "web/tests/sdh_fixture.py", "web/tests/static_fixture.py",
                 "web/tests/test_data.json", "contracts/data_registry.json"):
        dst = root / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, dst)
    for path in root.rglob("*"):
        path.chmod(0o755 if path.is_dir() else 0o644)


class WebPeer(Peer):
    def __init__(self, path, source, owner, gid):
        self.path, self.source, self.generation = path, source, None
        self.dealer = LocalDealer(path, access=SharedAccess(owner, gid))
        self.seq = 0

    def snapshot(self):
        return self.call('ownership_query', wire.OwnershipQuery()).ownership

    def event(self, action, ref, expected='OK', **kwargs):
        v = self.snapshot()
        self.seq += 1
        args = dict(action=action, adapter_sequence=self.seq, observed_monotonic_ns=time.monotonic_ns(),
                    session_id=ref[0], credential_epoch=ref[1], state_stream_id=ref[2],
                    control_stream_id=ref[3], ownership_generation=v.generation, lease_id=v.lease_id)
        args.update(kwargs)
        reply = self.call('ownership_event', wire.OwnershipEvent(**args)).ownership
        check(reply.code == expected, f'{wire.OwnershipAction.Name(action)} expected {expected}: {reply}')
        return reply

    def register(self, ref, role):
        self.event(wire.REGISTER, ref, role=role, session_expires_monotonic_ns=time.monotonic_ns() + 60*S)

    def lost_logout_reply(self, ref):
        # Actual DEALER transport without receiving its reply. Status-only
        # reconciliation of the serialized event, not re-execution.
        self.seq += 1
        e = wire.OwnershipEvent(action=wire.LOGOUT, adapter_sequence=self.seq,
                                observed_monotonic_ns=time.monotonic_ns(),
                                session_id=ref[0], credential_epoch=ref[1])
        request = self.request('ownership_event', e)
        with zmq.Context() as context:
            sock = context.socket(zmq.DEALER)
            try:
                sock.setsockopt(zmq.LINGER, 0)
                sock.setsockopt(zmq.IMMEDIATE, 1)
                sock.setsockopt(zmq.SNDHWM, 1)
                sock.setsockopt(zmq.RCVHWM, 1)
                sock.connect(f'ipc://{self.path}')
                check(sock.poll(500, zmq.POLLOUT) & zmq.POLLOUT, 'lost reply peer ready')
                sock.send(request.SerializeToString(), zmq.DONTWAIT)
                deadline = time.monotonic() + 1
                while time.monotonic() < deadline:
                    snapshot = self.snapshot()
                    if snapshot.adapter_sequence == self.seq:
                        check(snapshot.last_event_code == 'OK', 'logout was consumed')
                        return
                    time.sleep(.005)
                raise AssertionError('unconfirmed logout')
            finally:
                sock.close()

    def capture(self, v, code='OK'):
        deadline = time.monotonic_ns() + 4*S
        req = wire.Submit(request_id=f'{self.generation}:{deadline}:{uuid()}', command_id='camera.capture',
                          registry_revision=REGISTRY['registry_revision'],
                          context=wire.Context(session_id=v.subject_session_id, lease_id=v.lease_id, epoch=v.generation),
                          capture=wire.Capture(camera_id='CAM01', preset_id='TEST_PROFILE', preset_revision=1),
                          start_by_monotonic_ns=deadline)
        return self.result('submit', req, code)


def denial(path):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as peer:
        peer.settimeout(.5)
        try:
            peer.connect(str(path))
        except PermissionError:
            return
    raise AssertionError(f'kernel allowed forbidden socket: {path}')


def wait_notice(reader, predicate, seconds=2):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        n = reader.receive(100)
        if n is not None and predicate(n):
            return n
    raise AssertionError("ownership notice deadline")


def notice_scenario(peer, owner, gid):
    peer.health()
    grant = AdapterGrant(peer.generation, peer.source, True, False)
    access = SharedAccess(owner, gid)
    with OwnershipNoticeReader(peer.path, grant, access) as reader:
        initial = wait_notice(reader, lambda n: True)
        check(peer.snapshot().ownership_revision == initial.revision, "initial confirmed revision")
        inspector = tuple(uuid() for _ in range(4))
        peer.register(inspector, wire.INSPECTOR)
        peer.event(wire.BIND, inspector)
        check(peer.snapshot().ownership_revision == initial.revision, "no semantic change on empty bind")
        before = time.monotonic_ns()
        held = peer.event(wire.SYNCHRONIZE, inspector)
        changed = wait_notice(reader, lambda n: n.revision > initial.revision)
        change_ms = (time.monotonic_ns()-before)/1e6
        check(held.state == wire.HELD and changed.revision == held.ownership_revision,
              "grant notice confirmed by event reply")
        stable = 0
        end = time.monotonic() + 1.5
        next_heartbeat = 0
        seq = 0
        while time.monotonic() < end:
            if time.monotonic() >= next_heartbeat:
                seq += 1
                ack = peer.event(wire.HEARTBEAT, inspector, heartbeat_sequence=seq)
                check(ack.ownership_revision == held.ownership_revision, "heartbeat not semantic change")
                last_activity = ack.deadline_monotonic_ns-2*S
                next_heartbeat = time.monotonic()+.25
            notice = reader.receive(100)
            if notice is not None:
                check(notice.revision == held.ownership_revision, "stable announcement")
                stable += 1
        check(stable >= 1, "independent liveness while held")
        # No request or renewal after last heartbeat. Native warning and expiry
        # must arrive autonomously; snapshot reads only confirm the event.
        warning = wait_notice(reader, lambda n: n.revision > held.ownership_revision)
        observed = peer.snapshot()
        check(observed.state == wire.HELD and observed.link_warning and
              observed.ownership_revision == warning.revision, "autonomous warning confirmed")
        reserved = wait_notice(reader, lambda n: n.revision > warning.revision)
        observed = peer.snapshot()
        check(observed.state == wire.RESERVED and not observed.lease_id and
              observed.ownership_revision == reserved.revision, "autonomous expiry confirmed")
        with OwnershipNoticeReader(peer.path, grant, access) as late:
            anchor = wait_notice(late, lambda n: n.revision >= reserved.revision)
            check(anchor.revision == peer.snapshot().ownership_revision, "late subscriber resync")
        return {"grant_notice_ms": change_ms, "stable_announcements": stable,
                "warning_publish_ms_since_heartbeat": (warning.published_ns-last_activity)/1e6,
                "reserve_publish_ms_since_heartbeat": (reserved.published_ns-last_activity)/1e6}


def scenario(peer):
    peer.health()
    check(peer.snapshot().state == wire.FREE, 'initial vacancy')
    inspector, developer, observer = [tuple(uuid() for _ in range(4)) for _ in range(3)]
    peer.register(observer, wire.OBSERVER)
    peer.event(wire.BIND, observer, 'ROLE_DENIED')
    peer.event(wire.REQUEST_CONTROL, observer, 'ROLE_DENIED')
    peer.register(inspector, wire.INSPECTOR)
    peer.register(developer, wire.DEVELOPER)
    peer.event(wire.BIND, developer)
    peer.event(wire.SYNCHRONIZE, developer, 'NO_AUTOMATIC_GRANT')
    peer.event(wire.BIND, inspector)
    held = peer.event(wire.SYNCHRONIZE, inspector)
    check(held.state == wire.HELD and held.subject_role == wire.INSPECTOR, 'initial owner')
    op = peer.capture(held).operation
    # Native SCH rejects the previously admitted request on ownership transfer.
    pending = peer.event(wire.TAKEOVER, developer)
    check(pending.state == wire.TRANSFER_PENDING and not pending.lease_id, 'takeover fences')
    check(peer.lookup(op.request_id).state == wire.REJECTED, 'pending invalidates queued capture')
    peer.capture(held, 'AUTHORITY_DENIED')
    peer.event(wire.HEARTBEAT, inspector, 'OWNERSHIP_FENCE', ownership_generation=held.generation,
               lease_id=held.lease_id, heartbeat_sequence=1)
    dev = peer.event(wire.COMPLETE_TAKEOVER, developer)
    check(dev.subject_role == wire.DEVELOPER, 'developer owner')
    peer.event(wire.RELEASE, developer)
    restored = peer.event(wire.SYNCHRONIZE, inspector)
    check(restored.lease_id != held.lease_id, 'fresh automatic handback')
    peer.event(wire.HEARTBEAT, inspector, heartbeat_sequence=1)
    peer.event(wire.HEARTBEAT, inspector, 'HEARTBEAT_FENCE', heartbeat_sequence=1)
    acknowledged = peer.snapshot()
    check(acknowledged.adapter_sequence == peer.seq and
          acknowledged.last_event_code == 'HEARTBEAT_FENCE', 'status reconciles last consumed event')
    # No heartbeat or ownership query while asleep. Server deadline is independent
    # of the Web process; the next command must already be denied.
    time.sleep(2.15)
    peer.capture(restored, 'AUTHORITY_DENIED')
    reserve = peer.snapshot()
    check(reserve.state == wire.RESERVED and not reserve.lease_id, 'silent expiry')
    peer.event(wire.SYNCHRONIZE, inspector, 'STREAM_FENCE')
    peer.event(wire.BIND, inspector, 'STREAM_RETIRED')
    fresh = inspector[:2] + (uuid(), uuid())
    peer.event(wire.BIND, fresh)
    peer.event(wire.LOST, inspector, 'STREAM_FENCE')
    recovered = peer.event(wire.SYNCHRONIZE, fresh)
    check(recovered.state == wire.HELD and recovered.lease_id != restored.lease_id, 'reservation restoration')
    peer.lost_logout_reply(developer)
    peer.event(wire.BIND, developer, 'SESSION_FENCE')
    # Credential elevation preserves the existing hard session deadline. Use
    # a new Inspector record with known exact hard expiry for this case.
    peer.event(wire.LOGOUT, fresh)
    other = tuple(uuid() for _ in range(4))
    expiry = time.monotonic_ns() + 60*S
    peer.event(wire.REGISTER, other, role=wire.INSPECTOR, session_expires_monotonic_ns=expiry)
    peer.event(wire.BIND, other)
    old = peer.event(wire.SYNCHRONIZE, other)
    credential = uuid()
    rotated = peer.event(wire.ROTATE, other, role=wire.DEVELOPER,
                         new_credential_epoch=credential, session_expires_monotonic_ns=expiry)
    check(rotated.lease_id == old.lease_id and rotated.deadline_monotonic_ns == old.deadline_monotonic_ns
          and rotated.generation != old.generation and not rotated.logical_authority,
          'credential rotation without renewal or bound authority')
    peer.event(wire.LOGOUT, other, 'SESSION_FENCE')
    peer.capture(rotated, 'AUTHORITY_DENIED')
    current = (other[0], credential, uuid(), uuid())
    peer.event(wire.BIND, current)
    active = peer.snapshot()
    check(active.logical_authority, 'new binding restores logical authority')
    peer.capture(active)
    # A missing adapter event may be a logout. Retire rather than skip.
    peer.seq += 1
    retired = peer.event(wire.HEARTBEAT, current, 'ADAPTER_RETIRED', heartbeat_sequence=1)
    check(retired.adapter_retired and retired.state == wire.INHIBITED and not retired.lease_id, 'gap retires')
    peer.capture(active, 'AUTHORITY_DENIED')
    return {'generation': peer.generation, 'adapter_sequence': peer.seq}


def rejected(function, code):
    try:
        function()
    except ProtocolError as error:
        check(error.code == code, f'expected {code}: {error}')
    else:
        raise AssertionError(f'expected {code}')


def supervise(req, gid):
    cmd, admin = Path(req['cmd']), Path(req['admin'])
    denial(cmd)
    denial(cmd.with_name('ownership.sock'))
    client = LifecycleClient(admin, req['admin_instance'], SharedAccess(req['owner'], gid))
    grant = client.status()
    action = req['action']
    if action == 'empty':
        check(not grant.active and not grant.instance and not grant.fault, 'initial inactive')
    elif action == 'activate':
        before = grant
        if not before.instance:
            exchange = client._peer.exchange
            def lost_activation(*args):
                exchange(*args)
                raise ProtocolError('INJECTED_ACK_LOSS')
            client._peer.exchange = lost_activation
            rejected(lambda: client.activate(before), 'INJECTED_ACK_LOSS')
            client._peer.exchange = exchange
            grant = client.status(before.generation)
        else:
            grant = client.activate(before)
        check(grant.active and not grant.fault and grant.instance != before.instance, 'new grant')
        # A stale activation is not a request to replace the current adapter.
        rejected(lambda: client.activate(before), 'ADAPTER_FENCE')
        if 'old_grant' in req:
            old = AdapterGrant(**req['old_grant'])
            rejected(lambda: client.retire(old), 'ADAPTER_FENCE')
    elif action == 'retire':
        before = AdapterGrant(**req['grant'])
        check(grant.active and grant.fault == req.get('expect_fault', True) and
              grant.instance == before.instance, 'current grant/fault visible to supervisor')
        # Inject loss after the native transition has committed. Recovery is a
        # status-only query on the same worker generation, not a second retire.
        exchange = client._peer.exchange
        def lose_reply(*args):
            exchange(*args)
            raise ProtocolError('INJECTED_ACK_LOSS')
        client._peer.exchange = lose_reply
        rejected(lambda: client.retire(grant), 'INJECTED_ACK_LOSS')
        client._peer.exchange = exchange
        grant = client.status(before.generation)
        check(not grant.active and grant.instance == before.instance and not grant.fault, 'retire reconciled')
    elif action == 'restart':
        old = AdapterGrant(**req['grant'])
        check(not grant.active and not grant.instance and grant.generation != old.generation, 'new empty worker')
        rejected(lambda: client.status(old.generation), 'STALE_GENERATION')
    else:
        raise AssertionError('unknown supervisor action')
    return asdict(grant)


async def async_web(req, gid):
    cmd, admin = Path(req['cmd']), Path(req['admin'])
    denial(admin)
    denial(Path(req['private']) / 'exec.sock')
    access = SharedAccess(req['owner'], gid)
    grant = AdapterGrant(**req['grant'])
    peer = WebPeer(cmd, grant.instance, req['owner'], gid)
    try:
        peer.health()
        check(peer.generation == grant.generation, 'grant generation')
        # The command capability cannot impersonate the lifecycle writer.
        r = peer.exchange(peer.request('adapter_lifecycle', wire.AdapterLifecycle(action=wire.ADAPTER_RETIRE,
                                 expected_adapter_instance=grant.instance)))
        check(r.header.result == transport_wire.INVALID_REQUEST, 'CMD lifecycle denied')
        if 'old_adapter' in req:
            r = peer.exchange(peer.request('ownership_query', wire.OwnershipQuery(), source=req['old_adapter']))
            check(r.error_code == 'INSTANCE_FENCE', 'retired adapter denied on current worker')
        client = AsyncOwnershipClient(cmd, grant, access)
        v = await client.snapshot()
        check(v.state == wire.FREE and v.adapter_sequence == 0 and not v.lease_id, 'fresh empty adapter')
        with OwnershipNoticeReader(cmd, grant, access) as reader:
            initial = wait_notice(reader, lambda n: True)
            check(initial.revision == v.ownership_revision, 'supervised active grant notice')
        session, credential, state, control = (uuid() for _ in range(4))

        def event(action, **kw):
            return wire.OwnershipEvent(action=action, observed_monotonic_ns=time.monotonic_ns(),
                session_id=session, credential_epoch=credential, state_stream_id=state, control_stream_id=control,
                **kw)

        # Off-loop transport: an independent event-loop task runs while an
        # injected slow RPC is active; actual SCH replies still validate.
        exchange = client._peer.exchange
        def slow_exchange(*args):
            time.sleep(.10)
            return exchange(*args)
        client._peer.exchange = slow_exchange
        pending = asyncio.create_task(client.event(event(wire.REGISTER, role=wire.INSPECTOR,
                                                          session_expires_monotonic_ns=time.monotonic_ns()+60*S)))
        await asyncio.sleep(.02)
        check(not pending.done(), 'event loop progressed during RPC')
        check((await pending).snapshot.code == 'OK', 'register')
        client._peer.exchange = exchange
        check((await client.event(event(wire.BIND))).snapshot.code == 'OK', 'bind')
        v = (await client.event(event(wire.SYNCHRONIZE, ownership_generation=v.generation))).snapshot
        check(v.state == wire.HELD and v.lease_id and v.logical_authority, 'native logical lease')
        if req.get('logout_only'):
            v = (await client.event(event(wire.LOGOUT))).snapshot
            check(v.state == wire.INHIBITED and v.reason == 'OWNER_LOGOUT' and not v.logical_authority,
                  'native logout')
            return True
        r = peer.exchange(peer.request('submit', wire.Submit()))
        check(r.header.result == transport_wire.INVALID_REQUEST and r.error_code == 'LOGICAL_ONLY',
              'logical mode cannot admit TEST commands')
        # Actual typed wire ingress while Motion is unbound. The fixture
        # must not accidentally admit an operation through the Web capability.
        issued = time.monotonic_ns()
        motion = wire.MotionInput(
            context=wire.Context(session_id=session, lease_id=v.lease_id, epoch=v.generation),
            credential_epoch=credential, state_stream_id=state, control_stream_id=control,
            gesture=issued, issued_monotonic_ns=issued,
            axes=wire.MotionAxes(sequence=1,drive=0.5,slide=0.0,turn=0.0))
        r = peer.exchange(peer.request('motion_input', motion))
        check(r.header.result == transport_wire.INVALID_REQUEST and r.error_code == 'MOTION_NOT_CONFIGURED',
              'unbound native Motion denied')
        motion.ClearField('axes')
        motion.axes.sequence = 1
        motion.axes.drive = 0.0
        motion.axes.turn = 0.0  # deliberately missing explicit slide
        r = peer.exchange(peer.request('motion_input', motion))
        check(r.header.result == transport_wire.INVALID_REQUEST and r.error_code == 'INVALID_MOTION_INPUT',
              'partial axis vector denied')
        motion.axes.slide = 0.0
        r = peer.exchange(peer.request('motion_input', motion, source=uuid()))
        check(r.error_code == 'INSTANCE_FENCE', 'foreign adapter cannot submit Motion')
        # Lose exactly one event ACK after commit; the client may query only.
        fields = []
        def lose_event(field, *args):
            fields.append(field)
            result = exchange(field, *args)
            if field == 'ownership_event':
                raise ProtocolError('INJECTED_ACK_LOSS')
            return result
        client._peer.exchange = lose_event
        confirmed = await client.event(event(wire.HEARTBEAT, ownership_generation=v.generation,
                                              lease_id=v.lease_id, heartbeat_sequence=1))
        check(confirmed.reconciled and confirmed.snapshot.code == 'OK' and
              fields == ['ownership_event', 'ownership_query'], 'status-only event reconciliation')
        client._peer.exchange = exchange
        # Simulate an absent event: the actual native service retires the
        # adapter and denies its grants; the Python client then fails closed.
        peer.seq = confirmed.snapshot.adapter_sequence + 1
        retired = peer.event(wire.HEARTBEAT, (session, credential, state, control),
                             'ADAPTER_RETIRED', heartbeat_sequence=2)
        check(retired.adapter_retired and not retired.lease_id and not retired.logical_authority, 'native gap retires')
        try:
            await client.snapshot()
        except ProtocolError:
            check(client.failed, 'adapter poisoned')
        else:
            raise AssertionError('retired snapshot accepted')
        return True
    finally:
        peer.close()


def probe():
    req = json.loads(sys.stdin.buffer.read(65536))
    uid, gid = req['identity']
    check(os.getresuid() == (uid,)*3 and os.getresgid() == (gid,)*3 and not os.getgroups(), 'identity drop')
    check(runtime() == req['runtime'], 'wire runtime mismatch')
    check(all(Path(m.__file__).resolve().is_relative_to(ROOT) for m in (wire, transport_wire, zmq, protobuf)),
          'wire module origin')
    cmd, private = Path(req['cmd']), Path(req['private'])
    mode, ids = req['mode'], req['instances']
    if mode == 'supervised_admin':
        result = supervise(req, gid)
    elif mode == 'supervised_web':
        result = asyncio.run(async_web(req, gid))
    elif mode == 'actual_web':
        home = Path.home()
        info = home.lstat()
        check(home == Path(req['home']) and home.resolve(strict=True) == home and
              stat.S_ISDIR(info.st_mode) and info.st_uid == uid and info.st_gid == gid and
              stat.S_IMODE(info.st_mode) == 0o700 and not any(home.iterdir()),
              'fresh private Web test home')
        for name in ('web/backend', 'web/tests', 'webdeps'):
            sys.path.append(str(ROOT / name))
        from accept_sch_web import scenario as web_scenario
        result = asyncio.run(web_scenario(req))
    elif mode == 'supervised_inactive':
        denial(Path(req['admin']))
        p = WebPeer(cmd, ids[0], req['owner'], gid)
        try:
            r = p.exchange(p.request('health', transport_wire.HealthRequest(), expected=False))
            check(r.error_code == 'ADAPTER_INACTIVE', 'cold start denies Web')
        finally:
            p.close()
        result = True
    elif mode == 'supervised_intruder':
        denial(cmd)
        denial(cmd.with_name('ownership.sock'))
        denial(Path(req['admin']))
        result = True
    elif mode == 'supervised_private':
        for endpoint, instance, field, payload in (
                ('protect.sock', ids[1], 'protect', stop(wire.EMERGENCY)),
                ('exec.sock', ids[2], 'claim', wire.Claim()),
                ('protect-exec.sock', ids[3], 'claim', wire.Claim())):
            p = Peer(private / endpoint, instance)
            try:
                p.health()
                r = p.exchange(p.request(field, payload))
                check(r.error_code == 'LOGICAL_ONLY', 'execution/protection fixture is disabled')
            finally:
                p.close()
        result = True
    elif mode == 'intruder':
        denial(cmd)
        denial(cmd.with_name('ownership.sock'))
        denial(private / 'protect.sock')
        result = True
    elif mode == 'protect':
        p = Peer(private / 'protect.sock', ids[1])
        try:
            p.health()
            p.result('protect', stop(wire.EMERGENCY))
            result = True
        finally:
            p.close()
    else:
        denial(private / 'protect.sock')
        denial(private / 'exec.sock')
        try:
            fd = os.open(cmd.parent / 'forbidden', os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except PermissionError:
            pass
        else:
            os.close(fd)
            raise AssertionError('Web identity can replace shared socket')
        p = WebPeer(cmd, ids[0], req['owner'], gid)
        try:
            if mode == 'notice':
                result = notice_scenario(p, req['owner'], gid)
            elif mode == 'scenario':
                result = scenario(p)
            else:
                p.health()
                v = p.snapshot()
                if mode == 'protection':
                    check(v.protection_active and v.adapter_retired and v.state == wire.INHIBITED, 'independent protection')
                elif mode == 'restart':
                    r = p.request('ownership_query', wire.OwnershipQuery())
                    r.header.expected_worker_generation = req['old_generation']
                    check(p.exchange(r).header.result == transport_wire.STALE_GENERATION, 'old worker generation')
                    r = p.request('ownership_query', wire.OwnershipQuery(), source=req['old_adapter'])
                    check(p.exchange(r).header.result == transport_wire.INVALID_REQUEST, 'old adapter epoch')
                    check(v.state == wire.FREE and v.adapter_sequence == 0 and not v.lease_id, 'restart empty')
                result = True
        finally:
            p.close()
    print(json.dumps(result))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--probe', type=Path, required=True)
    parser.add_argument('--web-integration', action='store_true', help='also run actual Web ASGI with the Web venv')
    parser.add_argument('--motion-only', action='store_true',
                        help='run positive MAN wire acceptance with sch_motion_ingress_probe only')
    args = parser.parse_args()
    if args.motion_only:
        check(args.web_integration and args.probe.name == "sch_motion_ingress_probe",
              "Motion-only requires --web-integration and isolated probe target")
    check(os.getuid() == os.geteuid() == 0, 'root supervisor required')
    owner, web, intruder, owner_gid, web_gid, intruder_gid, supervisor, admin_gid = identities(8)
    with tempfile.TemporaryDirectory(prefix='yr-sch-', dir='/run') as work, \
            tempfile.TemporaryDirectory(prefix='yr-sch-bin-', dir='/var/tmp') as binaries:
        root, binary_root = Path(work), Path(binaries)
        root.chmod(0o755); binary_root.chmod(0o755)
        check(not (os.statvfs(binary_root).f_flag & os.ST_NOEXEC),
              'test binary and Python extension staging requires an exec-enabled /var/tmp mount')
        binary = binary_root / 'probe'
        shutil.copyfile(args.probe, binary); binary.chmod(0o755)
        # /run may be noexec: IPC stays there, but native Python extensions
        # must be loaded from the same disposable exec-enabled root as the probe.
        staged = binary_root / 'stage'
        stage(staged)
        web_home = None
        if args.web_integration:
            stage_web(staged)
            # Numeric test UID has no passwd entry. Web resolves PIN/media
            # paths at import; use a private empty home, never the real user's
            # home or the root-owned executable/code stage.
            web_home = root / 'web-home'
            web_home.mkdir(mode=0o700)
            os.chown(web_home, web, web_gid)
            web_home.chmod(0o700)
        private, shared = root / 'sch-private', root / 'web'
        private.mkdir(); os.chown(private, owner, owner_gid); private.chmod(0o700)
        shared.mkdir(); os.chown(shared, owner, web_gid); shared.chmod(0o2750)
        admin_dir = root / 'admin'
        admin_dir.mkdir(); os.chown(admin_dir, owner, admin_gid); admin_dir.chmod(0o2750)
        admin = admin_dir / 'lifecycle.sock'
        admin_instance = uuid()
        cmd = shared / 'cmd.sock'
        notice = shared / 'ownership.sock'
        ids = [uuid() for _ in range(4)]
        checks = []

        def run(mode, identity, **extra):
            data = dict(mode=mode, identity=identity, cmd=str(cmd), private=str(private), owner=owner,
                        instances=ids, runtime=runtime(), admin=str(admin), admin_instance=admin_instance, **extra)
            env = {'PATH': '/usr/bin:/bin', 'LC_ALL': 'C',
                   'PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION': runtime()[-1]}
            if mode == 'actual_web':
                check(web_home is not None and identity == (web, web_gid), 'Web home identity')
                env['HOME'] = str(web_home)
                data['home'] = str(web_home)
            process = subprocess.run(
                [str(Path(sys.executable).resolve(strict=True)), '-I', '-S', '-B', '-c',
                 'import sys; sys.path[:0] = sys.argv[1:3]; from accept_sch_ownership import probe; probe()',
                 str(staged), str(staged / 'tests')],
                input=json.dumps(data).encode(), stdout=subprocess.PIPE, check=True, timeout=60 if mode == "actual_web" else 20,
                user=identity[0], group=identity[1], extra_groups=(), cwd=staged, umask=0o077,
                env=env)
            return json.loads(process.stdout)

        def start(supervised=False):
            arguments = [str(binary), '--isolated-supervised' if supervised else '--isolated-ownership',
                         str(private), str(cmd), str(web_gid), *ids]
            if supervised:
                arguments += [str(admin), str(admin_gid), admin_instance]
            child = subprocess.Popen(arguments, user=owner, group=owner_gid, extra_groups=(),
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, umask=0o077)
            deadline = time.monotonic() + 5
            try:
                while not (cmd.is_socket() and stat.S_IMODE(cmd.stat().st_mode) == 0o660 and
                           notice.is_socket() and stat.S_IMODE(notice.stat().st_mode) == 0o660 and
                           (private / 'protect-exec.sock').is_socket() and
                           (not supervised or admin.is_socket() and stat.S_IMODE(admin.stat().st_mode) == 0o660)):
                    check(child.poll() is None and time.monotonic() < deadline, 'native SCH bind')
                    time.sleep(.01)
                return child
            except BaseException:
                finish(child)
                raise

        def finish(child):
            if child.poll() is None:
                child.terminate()
            try:
                out, err = child.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill(); child.communicate()
                raise AssertionError('SCH shutdown timeout')
            check(child.returncode == 0 and 'SCH_OWNERSHIP_READY TEST' in out and
                  'SCH_OWNERSHIP_CLEAN_STOP' in out, f'SCH exit: {out} {err}')
            check(not cmd.exists() and not notice.exists() and not admin.exists() and not any(private.glob('*.sock')), 'socket cleanup')
            print(out.strip(), flush=True)
            return out

        def passed(label):
            checks.append(label); print(label + ' PASS', flush=True)

        if args.motion_only:
            child = start(supervised=True)
            try:
                run('supervised_intruder', (intruder, intruder_gid))
                grant = run('supervised_admin', (supervisor, admin_gid), action='activate')
                labels = run('actual_web', (web, web_gid), grant=grant, motion_only=True)
                check(labels == ["MAN_NATIVE_INGRESS_RELEASE_EXPIRY_RECOVERY"], "MAN acceptance group")
                run('supervised_admin', (supervisor, admin_gid), action='retire', grant=grant, expect_fault=False)
            finally:
                out = finish(child)
            targets = [tuple(map(float, line.split()[1:])) for line in out.splitlines()
                       if line.startswith("MOTION_FAKE_TARGET ")]
            # Fake-port profile: 0.65 rad/s maximum, 15 RPM working pivot
            # minimum at nominal 0.2 m lever arm and 0.1 m wheel diameter.
            pivot_min = 15 * 3.141592653589793 * 0.1 / (60 * 0.2)
            expected = [(0.125,-0.0625,0.1625), (0,-0.0625,0),
                        (0,0,-(pivot_min+0.65)/2), (-0.125,0,0)]
            check(len(targets)==len(expected) and all(
                all(abs(x-y)<1e-6 for x,y in zip(actual,wanted))
                for actual,wanted in zip(targets,expected)), f"actual fake port vectors {targets}")
            counts = [tuple(map(int,line.split()[1:])) for line in out.splitlines()
                      if line.startswith("MOTION_FAKE_COUNTS ")]
            check(len(counts)==1 and counts[0][0]==2 and counts[0][1]>=2 and counts[0][2]==1, f"fake arm/stop/neutral counts {counts}")
            passed("MAN_NATIVE_INGRESS_RELEASE_EXPIRY_RECOVERY")
            print("MOTION_MAN_GENERATED_IPC_PASS (fake port; no CAN)",flush=True)
            return

        child = start()
        try:
            result = run('notice', (web, web_gid))
            print("OWNERSHIP_NOTICE_TIMING " + json.dumps(result), flush=True)
            passed('OWNERSHIP_NOTICE_CHANGE_LIVENESS_AUTONOMOUS_EXPIRY_AND_RESYNC')
        finally:
            finish(child)
        child = start()
        try:
            run('intruder', (intruder, intruder_gid))
            passed('REAL_UID_GID_CAPABILITY_ISOLATION')
            first = run('scenario', (web, web_gid))
            passed('NATIVE_OWNERSHIP_COMMAND_AND_LIFECYCLE_FENCES')
            run('protect', (owner, owner_gid))
            run('protection', (web, web_gid))
            passed('PROTECTION_INDEPENDENT_OF_RETIRED_ADAPTER')
        finally:
            finish(child)
        old_adapter = ids[0]
        ids[0] = uuid()
        child = start()
        try:
            run('restart', (web, web_gid), old_generation=first['generation'], old_adapter=old_adapter)
            passed('RESTART_EMPTY_AND_GENERATION_FENCE')
        finally:
            finish(child)
        child = start(supervised=True)
        try:
            run('supervised_intruder', (intruder, intruder_gid))
            run('supervised_inactive', (web, web_gid))
            run('supervised_admin', (supervisor, admin_gid), action='empty')
            passed('SUPERVISOR_CAPABILITY_AND_COLD_START')
            grant = run('supervised_admin', (supervisor, admin_gid), action='activate')
            run('supervised_private', (owner, owner_gid))
            run('supervised_web', (web, web_gid), grant=grant)
            passed('ASYNC_ADAPTER_AND_STATUS_ONLY_EVENT_RECONCILIATION')
            # run() has reaped the previous Web process before retirement.
            run('supervised_admin', (supervisor, admin_gid), action='retire', grant=grant)
            new = run('supervised_admin', (supervisor, admin_gid), action='activate', old_grant=grant)
            check(new['generation'] == grant['generation'], 'same native service')
            run('supervised_web', (web, web_gid), grant=new, old_adapter=grant['instance'], logout_only=True)
            passed('SUPERVISED_RETIRE_REACTIVATE_NO_SESSION_REPLAY')
            if args.web_integration:
                run('supervised_admin', (supervisor, admin_gid), action='retire', grant=new, expect_fault=False)
                new = run('supervised_admin', (supervisor, admin_gid), action='activate', old_grant=new)
                labels = run('actual_web', (web, web_gid), grant=new)
                check(len(labels) == 5, 'Web acceptance groups')
                for label in labels:
                    passed(label)
                run('supervised_admin', (supervisor, admin_gid), action='retire', grant=new, expect_fault=False)
        finally:
            supervised_out = finish(child)
        # A startup-only sink is not enough: both grants happened after
        # supervisor activation, with a retire/reactivate between them.
        ownership_events = [line for line in supervised_out.splitlines()
                            if line.startswith('SCH_OWNERSHIP_EVENT ')]
        held = 'SCH_OWNERSHIP_EVENT SCH_OWNERSHIP_HELD INSPECTOR_ASSIGNED'
        free = 'SCH_OWNERSHIP_EVENT SCH_OWNERSHIP_FREE INITIAL'
        logout = 'SCH_OWNERSHIP_EVENT SCH_OWNERSHIP_INHIBITED OWNER_LOGOUT'
        expected = iter((held, free, free, held, logout))
        next_event = next(expected, None)
        for observed in ownership_events:
            if observed == next_event:
                next_event = next(expected, None)
        check(next_event is None,
              'Logger sink lost across native adapter lifecycle')
        passed('LOGGER_OWNERSHIP_SINK_NATIVE_LIFECYCLE')
        child = start(supervised=True)
        try:
            run('supervised_admin', (supervisor, admin_gid), action='restart', grant=new)
            run('supervised_inactive', (web, web_gid))
            passed('SUPERVISED_WORKER_RESTART_FAIL_CLOSED')
        finally:
            finish(child)
        print(json.dumps({'result': 'SCH_OWNERSHIP_IPC_PASS', 'checks': checks,
                          'runtime': runtime(), 'hardware_commands': False,
                          'persistent_configuration_changed': False}, indent=2))


if __name__ == '__main__':
    main()
