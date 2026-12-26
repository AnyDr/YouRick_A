"""Real Linux cross-UID acceptance of the local SDH authority boundary.

Run explicitly as root on the target Pi. Root is the test supervisor only.
Disposable /run paths and unused numeric IDs; no user/group database,
installed units, web configuration, camera or archive changes. Native SDH
and monitor run non-root. Unprivileged Python probes start fresh interpreters
with real UID/GID, staged runtime packages and no inherited application IPC.
"""
import argparse
import base64
from contextlib import contextmanager, redirect_stdout
import errno
import grp
import json
import os
from pathlib import Path
import pwd
import select
import shutil
import socket
import stat
import subprocess
import tempfile
import sys
import time
from uuid import uuid4

import zmq
import google.protobuf as protobuf
from google.protobuf.internal import api_implementation
import sdh_state_v1_pb2 as wire
import ycl_transport_v1_pb2 as transport_wire
from libraries.sdh.client import SnapshotClient
from libraries.sdh.lifecycle import LifecycleClient, LifecycleState
from libraries.ycl.protocol import make_request_header, parse_message, validate_reply_header
from libraries.ycl.transport import LocalDealer, SharedAccess
from accept_system_monitor import (REV, IDS, MONITOR_IDS, PRODUCERS, check, record,
                                  assert_ownership, real_values)


def unused_ids(count):
    accounts = pwd.getpwall()
    used = {u.pw_uid for u in accounts} | {u.pw_gid for u in accounts} | {g.gr_gid for g in grp.getgrall()}
    for path in Path('/proc').glob('[0-9]*/status'):
        try:
            lines = path.read_text().splitlines()
        except (FileNotFoundError, ProcessLookupError):
            continue
        for line in lines:
            if line.startswith(('Uid:', 'Gid:', 'Groups:')):
                used.update(map(int, line.split()[1:]))
    available = [n for n in range(59000, 60000) if n not in used]
    check(len(available) >= count, 'not enough unused numeric identities')
    return available[:count]


MAX_PROBE_BYTES = 128 * 1024


def runtime_identity():
    return [list(sys.version_info[:3]), zmq.__version__, zmq.zmq_version(),
            zmq.backend.Socket.__module__, protobuf.__version__, api_implementation.Type()]


def stage_probes(root):
    """Copy only the test's actual dependencies; no chmod on home or venv."""
    root.mkdir(mode=0o755)
    source = Path(__file__).resolve().parents[1]
    files = ('tests/accept_sdh_authority.py', 'tests/accept_system_monitor.py',
             'contracts/data_registry.json', 'libraries/sdh/client.py',
             'libraries/sdh/lifecycle.py', 'libraries/ycl/__init__.py',
             'libraries/ycl/transport.py', 'libraries/ycl/protocol.py')
    for name in files:
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / name, target)
    for module in (wire, transport_wire):
        shutil.copyfile(module.__file__, root / (module.__name__ + '.py'))
    zmq_path = Path(zmq.__file__).resolve().parent
    proto_path = Path(protobuf.__file__).resolve().parent
    packages = [(zmq_path, root / 'zmq'), (proto_path, root / 'google/protobuf')]
    # Native wheels may bundle libzmq/libsodium via a relative RPATH or use
    # google._upb; distro installations normally use system shared libraries.
    for src, dst in ((zmq_path.parent / 'pyzmq.libs', root / 'pyzmq.libs'),
                     (proto_path.parent / '_upb', root / 'google/_upb')):
        if src.is_dir():
            packages.append((src, dst))
    for src, dst in packages:
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    # Older Protobuf/PyZMQ versions can import these pure-Python modules.
    for name in ('six', 'typing_extensions'):
        module = sys.modules.get(name)
        if module is not None and getattr(module, '__file__', None):
            shutil.copyfile(module.__file__, root / (name + '.py'))
    # copytree preserves source modes; only this disposable, root-controlled
    # staging tree is made traversable/readable by the temporary identities.
    root.chmod(0o755)
    for path in root.rglob('*'):
        path.chmod(0o755 if path.is_dir() else 0o644)


class ProbeRunner:
    def __init__(self, root, ipc, owner):
        self.root, self.ipc, self.owner = root, ipc, owner
        self.python = Path(sys.executable).resolve(strict=True)
        self.runtime = runtime_identity()
        stage_probes(root)

    def run(self, uid, gid, action, **args):
        request = json.dumps({'uid': uid, 'gid': gid, 'ipc': str(self.ipc),
                              'owner': self.owner, 'action': action, 'args': args,
                              'runtime': self.runtime}).encode()
        check(len(request) <= MAX_PROBE_BYTES, 'probe request too large')
        # -I -S excludes ambient PYTHONPATH and site/.pth execution. Only the
        # resolved interpreter, standard library and staged modules are used.
        command = [str(self.python), '-I', '-S', '-B', '-c',
                   'import sys; sys.path[:0] = sys.argv[1:3]; '
                   'from accept_sdh_authority import probe_main; probe_main()',
                   str(self.root), str(self.root / 'tests')]
        # Popen performs the UID/GID change before exec, without a Python
        # preexec_fn or copying a threaded interpreter. Only stdin/stdout and
        # the diagnostic stderr are inherited; structured JSON only.
        result = subprocess.run(command, input=request, stdout=subprocess.PIPE,
                                timeout=8, check=True, user=uid, group=gid,
                                extra_groups=(), umask=0o077, close_fds=True,
                                cwd=self.root, env={'PATH': '/usr/bin:/bin', 'LC_ALL': 'C',
                                                    'PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION': self.runtime[-1]})
        check(len(result.stdout) <= MAX_PROBE_BYTES, 'probe result too large')
        return json.loads(result.stdout)['result']


def denied(path):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as peer:
        peer.settimeout(.5)
        try:
            peer.connect(str(path))
        except PermissionError:
            return
        raise AssertionError(f'kernel allowed forbidden socket: {path}')


def directory_denied(path):
    try:
        fd = os.open(path / 'forbidden', os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except PermissionError:
        return
    os.close(fd)
    raise AssertionError(f'peer could create directory entry: {path}')


def exchange(path, access, request):
    with LocalDealer(path, access=access) as dealer:
        reply = parse_message(wire.Reply, dealer.exchange(request.SerializeToString(), 1000))
    check(reply.HasField('header'), 'missing reply header')
    validate_reply_header(reply.header, request.header)
    return reply


def publication(sdh_generation, producer_epoch, *, data_id='network.interfaces', sequence=1):
    request = wire.Request()
    request.header.CopyFrom(make_request_header(producer_epoch, 1000, expected_generation=sdh_generation))
    request.publication.registry_revision = REV
    request.publication.sequence = sequence
    # No fabricated valid LIVE samples used for successful admission. Only
    # negative tests submit this explicit unavailable observation.
    request.publication.samples.add(id=data_id, validity=wire.UNAVAILABLE, provenance=wire.REPORTED)
    return request


def lifecycle_request(state, action, *, expected=None, sdh_generation=None):
    request = wire.Request()
    request.header.CopyFrom(make_request_header(str(uuid4()), 1000,
        expected_generation=state.sdh_generation if sdh_generation is None else sdh_generation))
    request.lifecycle.registry_revision = REV
    request.lifecycle.principal = state.principal
    request.lifecycle.action = action
    for producer, gen in state.epochs if expected is None else expected:
        request.lifecycle.expected.add(producer=producer, generation=gen)
    return request


def rejection(reply, error, result=transport_wire.INVALID_REQUEST):
    check(reply.header.result == result and reply.error_code == error
          and reply.WhichOneof('payload') is None, f'unexpected reply: {reply}')


@contextmanager
def child(binary, uid, gid, *arguments):
    process = subprocess.Popen([str(binary), *map(str, arguments)], user=uid, group=gid,
                               extra_groups=(), umask=0o077, env={'PATH': '/usr/bin:/bin', 'LC_ALL': 'C'},
                               text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        yield process
    finally:
        if process.poll() is None:
            process.kill()
        process.communicate(timeout=5)


def wait_for(predicate, seconds=5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if predicate():
            return
        time.sleep(.025)
    raise AssertionError('condition timeout')


def epoch_data(state):
    return dict(sdh_generation=state.sdh_generation, principal=state.principal,
                epochs=state.epochs, active=state.active)


def execute_probe(action, args, ipc, owner, gid):
    snapshot_path = ipc / 'read/snapshot.sock'
    pub_path = ipc / 'read/state.sock'
    writer_path = ipc / 'system/receiver.sock'
    admin_path = ipc / 'admin/lifecycle.sock'
    access = SharedAccess(owner, gid)
    if action == 'snapshot':
        with SnapshotClient(ipc, REV, IDS, access=access) as client:
            return base64.b64encode(client.sync().SerializeToString()).decode()
    if action == 'reject_publication':
        endpoint = {'read': snapshot_path, 'write': writer_path}[args['endpoint']]
        request = publication(args['sdh_generation'], args['epoch'], data_id=args['data_id'])
        rejection(exchange(endpoint, access, request), args['error'], args['result'])
    elif action == 'reader_probe':
        denied(writer_path)
        denied(admin_path)
        directory_denied(ipc / 'read')
        directory_denied(ipc / 'system')
        state = LifecycleState(**args['state'])
        request = publication(state.sdh_generation, args['network'])
        rejection(exchange(snapshot_path, access, request), 'ENDPOINT_PAYLOAD_DENIED')
        rejection(exchange(snapshot_path, access, lifecycle_request(state, wire.LIFECYCLE_ACTIVATE)),
                  'ENDPOINT_PAYLOAD_DENIED')
    elif action == 'writer_probe':
        denied(snapshot_path)
        denied(pub_path)
        denied(admin_path)
        directory_denied(ipc / 'system')
        state = LifecycleState(**args['state'])
        rejection(exchange(writer_path, access, lifecycle_request(state, wire.LIFECYCLE_ACTIVATE)),
                  'ENDPOINT_PAYLOAD_DENIED')
    elif action == 'intruder_probe':
        for path in (snapshot_path, pub_path, writer_path, admin_path):
            denied(path)
    elif action == 'real_values':
        real_values(wire.Snapshot.FromString(base64.b64decode(args['snapshot'], validate=True)))
    elif action == 'subscribed':
        with SnapshotClient(ipc, REV, IDS, access=access) as client:
            baseline = client.sync()
            end = time.monotonic() + 4
            while time.monotonic() < end:
                data = client.subscriber.receive(200)
                if data is not None:
                    new = client._validate(parse_message(wire.Snapshot, data))
                    if new.version > baseline.version and new.generation == baseline.generation:
                        return True
            return False
    elif action == 'malformed_reader':
        context = zmq.Context(io_threads=1)
        dealer = context.socket(zmq.DEALER)
        try:
            dealer.setsockopt(zmq.LINGER, 0)
            dealer.setsockopt(zmq.IMMEDIATE, 1)
            dealer.connect('ipc://' + str(snapshot_path))
            check(bool(dealer.poll(1000, zmq.POLLOUT)), 'malformed test connect')
            dealer.send_multipart([b'invalid'] * 12, flags=zmq.DONTWAIT)
            wait_for(lambda: not snapshot_path.exists(), seconds=3)
        finally:
            dealer.close(linger=0)
            context.term()
    else:
        raise ValueError(f'unknown probe action {action}')


def probe_main():
    request_bytes = sys.stdin.buffer.read(MAX_PROBE_BYTES + 1)
    check(len(request_bytes) <= MAX_PROBE_BYTES, 'probe request too large')
    request = json.loads(request_bytes)
    uid, gid = request['uid'], request['gid']
    check(uid > 0 and gid > 0 and os.getresuid() == (uid,) * 3 and os.getresgid() == (gid,) * 3
          and not os.getgroups(), 'identity drop failed')
    stage_root = Path(__file__).resolve().parents[1]
    check(all(Path(module.__file__).resolve().is_relative_to(stage_root)
              for module in (wire, transport_wire, zmq, protobuf)), 'unexpected wire package origin')
    check(runtime_identity() == request['runtime'], 'staged Python wire runtime mismatch')
    # Keep actual Linux observations visible, without mixing them into JSON.
    with redirect_stdout(sys.stderr):
        result = execute_probe(request['action'], request['args'], Path(request['ipc']), request['owner'], gid)
    data = json.dumps({'result': result}).encode()
    check(len(data) <= MAX_PROBE_BYTES, 'probe result too large')
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()


def ready(process, paths, marker):
    wait_for(lambda: process.poll() is not None or all(p.is_socket() and
             stat.S_IMODE(p.stat().st_mode) == 0o660 for p in paths))
    check(process.poll() is None, f'{marker} exited during startup')
    check(bool(select.select([process.stdout], [], [], 5)[0]) and marker in process.stdout.readline(),
          f'{marker} not observed')


def stop_clean(process, marker):
    check(process.poll() is None, f'{marker}: process already stopped')
    process.terminate()
    out, err = process.communicate(timeout=5)
    check(process.returncode == 0 and marker in out, f'clean stop: {out} {err}')
    print(out.strip(), flush=True)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sdh', type=Path, required=True)
    parser.add_argument('--monitor', type=Path, required=True)
    args = parser.parse_args()
    check(os.getuid() == os.geteuid() == 0, 'root test supervisor required')
    sdh_uid, monitor_uid, reader_uid, intruder_uid, sdh_gid, monitor_gid, reader_gid, admin_gid, intruder_gid = unused_ids(9)
    checks = []

    def passed(name):
        checks.append(name)
        print(name + ' PASS', flush=True)

    # Root-owned non-writable ancestor; never use the live /run/yorik tree.
    # The executable files are copied only for this test so unrelated home
    # directory permissions are not relaxed for the unprivileged services.
    with (tempfile.TemporaryDirectory(prefix='yr-sdh-', dir='/run') as work,
          tempfile.TemporaryDirectory(prefix='yr-sdh-bin-', dir='/var/tmp') as bin_work):
        root = Path(work)
        root.chmod(0o755)
        bin_root = Path(bin_work)
        bin_root.chmod(0o755)
        sdh_binary, monitor_binary = bin_root / 'sdh', bin_root / 'monitor'
        for source, target in ((args.sdh, sdh_binary), (args.monitor, monitor_binary)):
            shutil.copyfile(source, target)
            target.chmod(0o755)
            check(os.access(target, os.X_OK), "test binary staging not executable (/var/tmp mount)")
        ipc = root / 'ipc'
        ipc.mkdir(mode=0o755)
        ipc.chmod(0o755)
        for name, gid in (('read', reader_gid), ('admin', admin_gid), ('system', monitor_gid)):
            directory = ipc / name
            directory.mkdir()
            os.chown(directory, sdh_uid, gid)
            directory.chmod(0o2750)
        snapshot_path = ipc / 'read/snapshot.sock'
        pub_path = ipc / 'read/state.sock'
        writer_path = ipc / 'system/receiver.sock'
        admin_path = ipc / 'admin/lifecycle.sock'
        paths = (snapshot_path, pub_path, writer_path, admin_path)
        admin_access = SharedAccess(sdh_uid, admin_gid)
        admin = LifecycleClient(ipc, REV, admin_access)
        probes = ProbeRunner(bin_root / 'python', ipc, sdh_uid)
        command = ('--local', ipc, reader_gid, admin_gid, monitor_gid)

        def read_state():
            data = probes.run(reader_uid, reader_gid, 'snapshot')
            return wire.Snapshot.FromString(base64.b64decode(data, validate=True))

        def wait_state(predicate, seconds=8):
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                state = read_state()
                if predicate(state):
                    return state
                time.sleep(.1)
            raise AssertionError('state convergence timeout')

        def writer_reject(state, generation, error, *, data_id='network.interfaces',
                          expected=None, result=transport_wire.INVALID_REQUEST):
            probes.run(monitor_uid, monitor_gid, 'reject_publication', endpoint='write',
                       sdh_generation=state.sdh_generation if expected is None else expected,
                       epoch=generation, data_id=data_id, error=error, result=result)

        def initial(state):
            check(all(r.validity == wire.UNINITIALIZED and not r.HasField('value') for r in state.records)
                  and len(state.records) == len(IDS), 'non-initial record')

        # A wrong shared directory mode must fail closed even if this would
        # otherwise be a valid root-controlled runtime layout.
        (ipc / 'read').chmod(0o2770)
        with child(sdh_binary, sdh_uid, sdh_gid, *command) as sdh:
            out, err = sdh.communicate(timeout=5)
            check(sdh.returncode != 0 and 'IPC_SHARED_PERMISSIONS' in err, f'bad mode admitted: {out} {err}')
        (ipc / 'read').chmod(0o2750)
        ipc.chmod(0o775)
        with child(sdh_binary, sdh_uid, sdh_gid, *command) as sdh:
            out, err = sdh.communicate(timeout=5)
            check(sdh.returncode != 0 and 'IPC_UNTRUSTED_ANCESTOR' in err, f'bad ancestor admitted: {out} {err}')
        ipc.chmod(0o755)
        with child(sdh_binary, sdh_uid, sdh_gid, '--local', ipc, reader_gid, reader_gid, monitor_gid) as sdh:
            out, err = sdh.communicate(timeout=5)
            check(sdh.returncode != 0 and 'INVALID_ACCESS_CONFIG' in err, f'duplicate role admitted: {out} {err}')
        passed('SHARED_PATH_FAIL_CLOSED')

        with child(sdh_binary, sdh_uid, sdh_gid, *command) as sdh:
            ready(sdh, paths, 'SDH_LOCAL_READY')
            for path, group in zip(paths, (reader_gid, reader_gid, monitor_gid, admin_gid)):
                info = path.lstat()
                check(info.st_uid == sdh_uid and info.st_gid == group and stat.S_IMODE(info.st_mode) == 0o660,
                      'actual Linux socket permissions')
            first = admin.status('system')
            check(not first.active and set(dict(first.epochs)) == set(PRODUCERS), 'initial lifecycle status')
            initial(read_state())
            network = dict(first.epochs)[PRODUCERS[2]]
            writer_reject(first, network, 'SOURCE_RECONCILIATION_REQUIRED')

            probes.run(reader_uid, reader_gid, 'reader_probe', state=epoch_data(first), network=network)
            probes.run(monitor_uid, monitor_gid, 'writer_probe', state=epoch_data(first))
            probes.run(intruder_uid, intruder_gid, 'intruder_probe')
            initial(read_state())
            passed('REAL_UID_GID_READ_WRITE_ADMIN_ISOLATION')

            bad = list(first.epochs)
            bad[-1] = (bad[-1][0], str(uuid4()))
            rejection(exchange(admin_path, admin_access,
                                lifecycle_request(first, wire.LIFECYCLE_ACTIVATE, expected=bad)), 'STALE_GENERATION')
            check(admin.status('system') == first, 'partial lifecycle mutation')
            active = admin.activate(first)
            first_gen = active.sdh_generation
            generation_map = dict(active.epochs)
            initial(read_state())
            rejection(exchange(admin_path, admin_access,
                                lifecycle_request(active, wire.LIFECYCLE_ACTIVATE)), 'PRODUCER_ALREADY_ACTIVE')
            writer_reject(active, network, 'UNBOUND_PRODUCER')
            writer_reject(active, generation_map[PRODUCERS[2]], 'UNBOUND_DATA_ID', data_id='system.uptime')
            probes.run(reader_uid, reader_gid, 'reject_publication', endpoint='read',
                       sdh_generation=active.sdh_generation, epoch=generation_map[PRODUCERS[2]],
                       data_id='network.interfaces', error='ENDPOINT_PAYLOAD_DENIED',
                       result=transport_wire.INVALID_REQUEST)
            initial(read_state())
            passed('TRUSTED_ACTIVATION_AND_DATA_ID_FENCE')

            def monitor_command(state):
                epochs = dict(state.epochs)
                return ('--local', ipc, sdh_uid, monitor_gid, state.sdh_generation,
                        *(epochs[p] for p in PRODUCERS))

            with child(monitor_binary, monitor_uid, monitor_gid, *monitor_command(active)) as monitor:
                state = wait_state(lambda s: all(record(s, id).HasField('producer_sequence') for id in MONITOR_IDS)
                                   and record(s, 'system.cpu.utilization').validity == wire.VALID)
                assert_ownership(state, tuple(generation_map[p] for p in PRODUCERS))
                probes.run(monitor_uid, monitor_gid, 'real_values',
                           snapshot=base64.b64encode(state.SerializeToString()).decode())
                check(monitor.poll() is None and sdh.poll() is None, 'services stopped')
                # Read-only consumer must receive actual PUB after sync, not just RPC.
                check(probes.run(reader_uid, reader_gid, 'subscribed'), 'read-only PUB not observed')
                passed('AUTHORIZED_REAL_MONITOR_AND_SNAPSHOT_SUBSCRIBER')

                # The read-only UID may be non-cooperative. Oversized multipart
                # retires its channel; independent writer and store stay alive.
                before = read_state()
                probes.run(reader_uid, reader_gid, 'malformed_reader')
                wait_for(lambda: snapshot_path.is_socket() and stat.S_IMODE(snapshot_path.stat().st_mode) == 0o660)
                previous_seq = record(before, 'system.uptime').producer_sequence
                state = wait_state(lambda s: record(s, 'system.uptime').producer_sequence > previous_seq)
                check(state.generation == first_gen and admin.status('system') == active
                      and sdh.poll() is None and monitor.poll() is None, 'read channel fault reset SDH')
                passed('MALFORMED_READER_CHANNEL_ISOLATED')
                stop_clean(monitor, 'SYSTEM_MONITOR_CLEAN_STOP')

            # No inferred lifecycle loss merely because the owner stops sending.
            stale = wait_state(lambda s: record(s, 'system.uptime').validity == wire.STALE)
            check(admin.status('system') == active, 'silence inferred as lifecycle loss')
            lost = admin.lost(active)  # supervisor has waited for confirmed process exit
            lost_state = read_state()
            check(not lost.active and dict(lost.epochs) == generation_map, 'loss epoch changed')
            for id in MONITOR_IDS:
                before, after = record(stale, id), record(lost_state, id)
                check(after.validity == wire.SIGNAL_LOST and after.value == before.value
                      and after.producer_sequence == before.producer_sequence
                      and after.received_utc_ns == before.received_utc_ns, 'loss refreshed prior observation')
            writer_reject(lost, generation_map[PRODUCERS[2]], 'SOURCE_RECONCILIATION_REQUIRED')
            second = admin.activate(lost)
            check(second.sdh_generation == first_gen, 'producer restart restarted SDH')
            initial(read_state())
            rejection(exchange(admin_path, admin_access,
                                lifecycle_request(active, wire.LIFECYCLE_LOST)), 'STALE_GENERATION')
            writer_reject(second, generation_map[PRODUCERS[2]], 'UNBOUND_PRODUCER')
            passed('SILENCE_LOSS_ATOMIC_RESTART_NO_REPLAY')

            with child(monitor_binary, monitor_uid, monitor_gid, *monitor_command(second)) as monitor:
                state = wait_state(lambda s: all(record(s, id).HasField('producer_sequence') for id in MONITOR_IDS)
                                   and record(s, 'system.cpu.utilization').validity == wire.VALID)
                assert_ownership(state, tuple(dict(second.epochs)[p] for p in PRODUCERS))
                summary = stop_clean(sdh, 'SDH_LOCAL_CLEAN_STOP')
                check('retired_channels=1' in summary, 'reader retirement not reported')
                out, err = monitor.communicate(timeout=5)
                check(monitor.returncode != 0 and 'SYSTEM_MONITOR_FAILED' in err, f'old monitor resumed: {out} {err}')
                print(err.strip(), flush=True)
            check(not any(p.exists() for p in paths), 'SDH did not remove own sockets')

        with child(sdh_binary, sdh_uid, sdh_gid, *command) as sdh:
            ready(sdh, paths, 'SDH_LOCAL_READY')
            fresh = admin.status('system')
            check(fresh.sdh_generation != first_gen and not fresh.active, 'SDH generation did not reset')
            initial(read_state())
            rejection(exchange(admin_path, admin_access,
                                lifecycle_request(second, wire.LIFECYCLE_LOST)), '', transport_wire.STALE_GENERATION)
            writer_reject(second, dict(second.epochs)[PRODUCERS[2]], '', result=transport_wire.STALE_GENERATION)
            writer_reject(fresh, dict(second.epochs)[PRODUCERS[2]], 'UNBOUND_PRODUCER')
            initial(read_state())
            stop_clean(sdh, 'SDH_LOCAL_CLEAN_STOP')
            check(not any(p.exists() for p in paths), 'restart cleanup')
            passed('SDH_RESTART_EMPTY_AND_OLD_HEADER_FENCE')

    print(json.dumps({'result': 'SDH_AUTHORITY_PASS', 'checks': checks,
                      'linux_identities': {'sdh_uid': sdh_uid, 'monitor_uid': monitor_uid,
                                           'reader_uid': reader_uid, 'intruder_uid': intruder_uid},
                      'python_probe_mode': 'fresh_exec', 'python_probe_runtime': probes.runtime,
                      'persistent_configuration_changed': False, 'hardware_commands': False}, indent=2))


if __name__ == '__main__':
    main()
