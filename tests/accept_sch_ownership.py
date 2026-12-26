"""Isolated native SCH ownership / command capability with real Linux IDs.

Run as root supervisor on the Pi with either supported wire runtime. No
installed account, service, hardware or persistent configuration is touched.
"""
import argparse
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

ROOT = Path(__file__).resolve().parents[1]
S = 1_000_000_000


def identities():
    used = {u.pw_uid for u in pwd.getpwall()} | {u.pw_gid for u in pwd.getpwall()} | {g.gr_gid for g in grp.getgrall()}
    for path in Path('/proc').glob('[0-9]*/status'):
        try:
            for line in path.read_text().splitlines():
                if line.startswith(('Uid:', 'Gid:', 'Groups:')):
                    used.update(map(int, line.split()[1:]))
        except (FileNotFoundError, ProcessLookupError):
            pass
    ids = [n for n in range(59000, 60000) if n not in used]
    check(len(ids) >= 6, 'unavailable test identities')
    return ids[:6]


def runtime():
    return [list(sys.version_info[:3]), zmq.__version__, zmq.zmq_version(),
            zmq.backend.Socket.__module__, protobuf.__version__, api_implementation.Type()]


def stage(root):
    root.mkdir(mode=0o755)
    for name in ('tests/accept_sch_ownership.py', 'tests/accept_sch_ipc.py',
                 'contracts/command_registry.json', 'libraries/ycl/__init__.py',
                 'libraries/ycl/protocol.py', 'libraries/ycl/transport.py'):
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
        req = wire.Submit(request_id=uuid(), command_id='camera.capture',
                          registry_revision=REGISTRY['registry_revision'],
                          context=wire.Context(session_id=v.subject_session_id, lease_id=v.lease_id, epoch=v.generation),
                          capture=wire.Capture(camera_id='CAM01', preset_id='TEST_PROFILE', preset_revision=1),
                          start_by_monotonic_ns=time.monotonic_ns() + 4*S)
        return self.result('submit', req, code)


def denial(path):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as peer:
        peer.settimeout(.5)
        try:
            peer.connect(str(path))
        except PermissionError:
            return
    raise AssertionError(f'kernel allowed forbidden socket: {path}')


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
          and rotated.generation != old.generation, 'credential rotation without renewal')
    peer.event(wire.LOGOUT, other, 'SESSION_FENCE')
    peer.capture(rotated, 'AUTHORITY_DENIED')
    current = (other[0], credential, uuid(), uuid())
    peer.event(wire.BIND, current)
    active = peer.snapshot()
    peer.capture(active)
    # A missing adapter event may be a logout. Retire rather than skip.
    peer.seq += 1
    retired = peer.event(wire.HEARTBEAT, current, 'ADAPTER_RETIRED', heartbeat_sequence=1)
    check(retired.adapter_retired and retired.state == wire.INHIBITED and not retired.lease_id, 'gap retires')
    peer.capture(active, 'AUTHORITY_DENIED')
    return {'generation': peer.generation, 'adapter_sequence': peer.seq}


def probe():
    req = json.loads(sys.stdin.buffer.read(65536))
    uid, gid = req['identity']
    check(os.getresuid() == (uid,)*3 and os.getresgid() == (gid,)*3 and not os.getgroups(), 'identity drop')
    check(runtime() == req['runtime'], 'wire runtime mismatch')
    check(all(Path(m.__file__).resolve().is_relative_to(ROOT) for m in (wire, transport_wire, zmq, protobuf)),
          'wire module origin')
    cmd, private = Path(req['cmd']), Path(req['private'])
    mode, ids = req['mode'], req['instances']
    if mode == 'intruder':
        denial(cmd)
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
            if mode == 'scenario':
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
    args = parser.parse_args()
    check(os.getuid() == os.geteuid() == 0, 'root supervisor required')
    owner, web, intruder, owner_gid, web_gid, intruder_gid = identities()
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
        private, shared = root / 'sch-private', root / 'web'
        private.mkdir(); os.chown(private, owner, owner_gid); private.chmod(0o700)
        shared.mkdir(); os.chown(shared, owner, web_gid); shared.chmod(0o2750)
        cmd = shared / 'cmd.sock'
        ids = [uuid() for _ in range(4)]
        checks = []

        def run(mode, identity, **extra):
            data = dict(mode=mode, identity=identity, cmd=str(cmd), private=str(private), owner=owner,
                        instances=ids, runtime=runtime(), **extra)
            process = subprocess.run(
                [str(Path(sys.executable).resolve(strict=True)), '-I', '-S', '-B', '-c',
                 'import sys; sys.path[:0] = sys.argv[1:3]; from accept_sch_ownership import probe; probe()',
                 str(staged), str(staged / 'tests')],
                input=json.dumps(data).encode(), stdout=subprocess.PIPE, check=True, timeout=20,
                user=identity[0], group=identity[1], extra_groups=(), cwd=staged, umask=0o077,
                env={'PATH': '/usr/bin:/bin', 'LC_ALL': 'C',
                     'PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION': runtime()[-1]})
            return json.loads(process.stdout)

        def start():
            child = subprocess.Popen([str(binary), '--isolated-ownership', str(private), str(cmd),
                                      str(web_gid), *ids], user=owner, group=owner_gid, extra_groups=(),
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, umask=0o077)
            deadline = time.monotonic() + 5
            try:
                while not (cmd.is_socket() and stat.S_IMODE(cmd.stat().st_mode) == 0o660 and
                           (private / 'protect-exec.sock').is_socket()):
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
            check(not cmd.exists() and not any(private.glob('*.sock')), 'socket cleanup')
            print(out.strip(), flush=True)

        def passed(label):
            checks.append(label); print(label + ' PASS', flush=True)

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
        print(json.dumps({'result': 'SCH_OWNERSHIP_IPC_PASS', 'checks': checks,
                          'runtime': runtime(), 'hardware_commands': False,
                          'persistent_configuration_changed': False}, indent=2))


if __name__ == '__main__':
    main()
