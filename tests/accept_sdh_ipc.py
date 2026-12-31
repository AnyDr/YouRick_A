"""Real local C++ SDH <-> Python wire acceptance, synthetic isolated observations only."""
import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import time
from uuid import uuid4

import sdh_state_v1_pb2 as wire
import ycl_transport_v1_pb2 as ycl_wire
from libraries.sdh.client import SnapshotClient, MAX_PUBLICATION_AGE_NS
from libraries.ycl.protocol import ProtocolError, make_request_header, validate_reply_header
from libraries.ycl.transport import LocalDealer, LocalRouter, TransportError

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = json.loads((ROOT / "contracts/data_registry.json").read_text())
REV = REGISTRY["registry_revision"]
IDS = {item["id"] for item in REGISTRY["parameters"]}
UPTIME = "system.uptime"
MODEL = "system.identity.model"
CORES = "system.cpu.cores"
NETWORK = "network.profile"


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def uuid():
    return str(uuid4())


@contextmanager
def worker(binary, root, producer, other, mode="LIVE-HARNESS"):
    child = subprocess.Popen([str(binary), "--isolated-bench", str(root), producer, other, mode],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        until = time.monotonic() + 5
        while not all((root / p).is_socket() for p in ("receiver.sock", "snapshot.sock", "state.sock")):
            check(child.poll() is None and time.monotonic() < until, "SDH bind failed")
            time.sleep(.01)
        yield child
    finally:
        if child.poll() is None:
            child.terminate()
        try:
            stdout, stderr = child.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
            child.communicate()
            raise AssertionError("SDH shutdown timeout")
        check(child.returncode == 0 and "SDH_IPC_CLEAN_STOP" in stdout, f"SDH stop: {stdout} {stderr}")
        check(not any((root / p).exists() for p in ("receiver.sock", "snapshot.sock", "state.sock")),
              "endpoint cleanup")
        print(stdout.strip())


def exchange(root, req, *, endpoint="receiver.sock", timeout_ms=1500):
    with LocalDealer(root / endpoint) as dealer:
        reply = wire.Reply.FromString(dealer.exchange(req.SerializeToString(), timeout_ms))
    check(reply.HasField("header"), "missing reply header")
    validate_reply_header(reply.header, req.header)
    return reply


def batch(source, generation, seq, model="bench-only", uptime=1.5, measurement=True):
    req = wire.Request()
    req.header.CopyFrom(make_request_header(source, 1500, expected_generation=generation))
    req.publication.registry_revision = REV
    req.publication.sequence = seq
    for name in (UPTIME, MODEL, CORES):
        s = req.publication.samples.add(id=name, validity=wire.VALID, provenance=wire.MEASURED)
        if measurement:
            s.measurement_monotonic_ns = time.monotonic_ns()
    s1, s2, s3 = req.publication.samples
    s1.value.real = uptime
    s2.value.text = model
    items = s3.value.object.entries.add(key="cores").value.array.items
    items.add(integer=0)
    items.add(real=1.25)
    items.add(boolean=False)
    items.add(null_value=True)
    return req


def network(source, generation, seq, size):
    req = wire.Request()
    req.header.CopyFrom(make_request_header(source, 1500, expected_generation=generation))
    req.publication.registry_revision = REV
    req.publication.sequence = seq
    s = req.publication.samples.add(id=NETWORK, validity=wire.VALID, provenance=wire.REPORTED)
    s.value.object.entries.add(key="text").value.text = "n" * size
    return req


def commit(root, req):
    reply = exchange(root, req)
    check(reply.header.result == ycl_wire.OK and reply.HasField("receipt") and not reply.error_code,
          f"commit rejected: {reply}")
    return reply.receipt


def reject(root, req, code, *, endpoint="receiver.sock", result=ycl_wire.INVALID_REQUEST):
    reply = exchange(root, req, endpoint=endpoint)
    check(reply.header.result == result and not reply.WhichOneof("payload"),
          f"expected rejection {code}: {reply}")
    if code:
        check(reply.error_code == code, f"reason {reply.error_code} != {code}")


def record(snapshot, name):
    return next(r for r in snapshot.records if r.id == name)


def until_state(client, predicate, *, seconds=5):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        state = client.poll(100)
        if predicate(state):
            return state
    raise AssertionError("snapshot convergence timeout")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe", type=Path, required=True)
    args = parser.parse_args()
    checks = []
    with TemporaryDirectory(prefix="sdh-ipc-") as directory:
        root = Path(directory).resolve()
        producer, other = uuid(), uuid()
        with worker(args.probe.resolve(), root, producer, other):
            with SnapshotClient(root, REV, IDS) as reader, SnapshotClient(root, REV, IDS) as slow:
                initial = reader.sync()
                slow.sync()
                generation = initial.generation
                check(initial.version == 0 and len(initial.records) == len(IDS)
                      and all(r.validity == wire.UNINITIALIZED for r in initial.records), "initial state")
                try:
                    duplicate = LocalRouter(root / "state.sock")
                except TransportError as exc:
                    check(exc.code == "ENDPOINT_OWNED", "PUB ownership not fenced")
                else:
                    duplicate.close()
                    raise AssertionError("duplicate publisher endpoint bind")
                checks.append("INITIAL_SNAPSHOT_OWNERSHIP")

                # No write or expiry can change this empty store. Two real
                # repeated announcements must have one version and new
                # publication times, not one publication per internal tick.
                announcements = []
                deadline = time.monotonic() + 4
                while len(announcements) < 2 and time.monotonic() < deadline:
                    payload = reader.subscriber.receive(100)
                    if payload is None:
                        continue
                    announced = wire.Snapshot.FromString(payload)
                    check(announced.version == 0 and announced.generation == generation
                          and len(announced.records) == len(IDS), "idle announcement identity")
                    announcements.append(announced.publication_monotonic_ns)
                check(len(announcements) == 2 and announcements[1] - announcements[0] >= 900_000_000,
                      "unchanged store did not retain independent one-second announcement")
                checks.append("UNCHANGED_ANNOUNCEMENT_CADENCE")

                req = batch(producer, generation, 1)
                reject(root, req, "ENDPOINT_PAYLOAD_DENIED", endpoint="snapshot.sock")
                req = batch(uuid(), generation, 1)
                reject(root, req, "UNBOUND_PRODUCER")
                req = batch(producer, generation, 1)
                req.header.ClearField("expected_worker_generation")
                reject(root, req, "GENERATION_REQUIRED")
                req = batch(producer, uuid(), 1)
                reject(root, req, None, result=ycl_wire.STALE_GENERATION)
                req = batch(producer, generation, 1)
                req.publication.registry_revision += 1
                reject(root, req, "REGISTRY_MISMATCH")
                req = batch(producer, generation, 1)
                req.publication.samples[1].id = UPTIME
                reject(root, req, "DUPLICATE_SAMPLE")
                req = batch(producer, generation, 1)
                req.publication.samples[1].value.integer = 42
                reject(root, req, "INVALID_TYPE")
                req = batch(producer, generation, 1)
                req.publication.samples[2].value.object.entries.add(key="cores").value.integer = 5
                reject(root, req, "DUPLICATE_OBJECT_KEY")
                req = batch(producer, generation, 1)
                req.publication.samples[0].measurement_monotonic_ns = time.monotonic_ns() + 10**10
                reject(root, req, "FUTURE_MEASUREMENT")
                check(reader.sync().version == 0, "negative request mutated store")
                checks.append("AUTHORITY_FENCES_ATOMIC_REJECTION")

                ack = commit(root, batch(producer, generation, 1))
                check(ack.version == 1 and ack.skipped_sequences == 0, "first receipt")
                state = until_state(reader, lambda s: s.version >= ack.version)
                cores = record(state, CORES).value.object.entries[0].value.array.items
                check([v.WhichOneof("kind") for v in cores] == ["integer", "real", "boolean", "null_value"],
                      "typed round trip")
                check(record(state, MODEL).value.text == "bench-only"
                      and record(state, MODEL).HasField("age_ms"), "record values and age")
                reject(root, batch(producer, generation, 1), "INVALID_SEQUENCE")
                seq_gap = commit(root, batch(producer, generation, 4))
                check(seq_gap.skipped_sequences == 2, "producer sequence gap")
                checks.append("TYPED_BATCH_AND_SEQUENCE")

                # A 40 kB record and a separate 30 kB group each fit input
                # framing. Their aggregate snapshot must be rejected before commit.
                commit(root, batch(producer, generation, 5, "x" * 40000))
                before = reader.sync()
                reject(root, network(other, generation, 1, 30000), "SNAPSHOT_TOO_LARGE")
                after = reader.sync()
                check(after.version == before.version and record(after, NETWORK).validity == wire.UNINITIALIZED,
                      "aggregate rejection was not atomic")
                commit(root, network(other, generation, 1, 10))
                checks.append("AGGREGATE_WIRE_BUDGET")

                # Deliberately do not consume the slow subscriber during updates.
                # ACK and the independent snapshot request must remain responsive.
                for seq in range(6, 22):
                    last = commit(root, batch(producer, generation, seq, "x" * 40000,
                                              uptime=float(seq), measurement=False))
                state = reader.sync()
                check(state.version >= last.version and record(state, UPTIME).value.real == 21,
                      "writer/read RPC stalled")
                check(not record(state, UPTIME).HasField("age_ms")
                      and record(state, UPTIME).HasField("received_age_ms"), "unknown age")
                # Explicit test-induced discard models lost PUB frames (not a claim
                # about precise native queue drops). A repeated full announcement
                # detects even a missed last change, without a new publication.
                deadline = time.monotonic() + 3
                while time.monotonic() < deadline:
                    payload = slow.subscriber.receive(100)
                    if payload is not None and wire.Snapshot.FromString(payload).version >= last.version:
                        break
                else:
                    raise AssertionError("no announcement for slow subscriber")
                old_resyncs = slow.resyncs
                latest = until_state(slow, lambda s: s.version >= last.version)
                check(slow.resyncs > old_resyncs and record(latest, UPTIME).value.real == 21,
                      "gap did not request fresh snapshot")
                checks.append("SLOW_SUBSCRIBER_GAP_RESYNC")

                old_received = record(latest, UPTIME).received_utc_ns
                stale = until_state(reader, lambda s: record(s, UPTIME).validity == wire.STALE)
                r = record(stale, UPTIME)
                check(r.received_utc_ns == old_received and r.value.real == 21
                      and r.received_age_ms >= 3000 and not r.HasField("age_ms"),
                      "heartbeat refreshed measurement or freshness not evaluated")
                checks.append("IDLE_FRESHNESS_WITHOUT_NEW_DATA")

        # Separate client remains alive across a clean SDH restart.
        with SnapshotClient(root, REV, IDS) as survivor:
            new_producer, new_other = uuid(), uuid()
            with worker(args.probe.resolve(), root, new_producer, new_other):
                first = survivor.sync()
                check(first.generation != generation and first.version == 0, "SDH restart")
                reject(root, batch(producer, generation, 22), None, result=ycl_wire.STALE_GENERATION)
                reject(root, batch(producer, first.generation, 1), "UNBOUND_PRODUCER")
                commit(root, batch(new_producer, first.generation, 1))
                until_state(survivor, lambda s: s.version >= 1)
            # New-generation PUB while the consumer still holds a recent
            # old-generation snapshot: explicitly resync, do not mix versions.
            with worker(args.probe.resolve(), root, uuid(), uuid()):
                sync_count = survivor.resyncs
                replacement = until_state(survivor, lambda s: s.generation != first.generation)
                check(replacement.version == 0 and survivor.resyncs > sync_count
                      and record(replacement, UPTIME).validity == wire.UNINITIALIZED,
                      "generation change not resynchronized")
            time.sleep(MAX_PUBLICATION_AGE_NS / 1e9 + .1)
            try:
                survivor.current()
            except ProtocolError as exc:
                check(exc.code == "SNAPSHOT_EXPIRED", "unexpected loss reason")
            else:
                raise AssertionError("expired snapshot exposed")
            with worker(args.probe.resolve(), root, uuid(), uuid()):
                second = survivor.poll()
                check(second.generation != replacement.generation and second.version == 0
                      and record(second, UPTIME).validity == wire.UNINITIALIZED,
                      "restart carried old data")
            checks.append("EXPIRY_AND_RESTART_GENERATION")

        fixture = uuid()
        with worker(args.probe.resolve(), root, fixture, uuid(), mode="TEST"):
            with SnapshotClient(root, REV, IDS, source=wire.TEST) as test_reader:
                state = test_reader.sync()
                reject(root, batch(fixture, state.generation, 1), "INVALID_TEST_PROVENANCE")
                req = batch(fixture, state.generation, 1, measurement=False)
                for item in req.publication.samples:
                    item.provenance = wire.FIXTURE
                commit(root, req)
                fixture_record = record(test_reader.sync(), MODEL)
                check(fixture_record.source == wire.TEST and fixture_record.provenance == wire.FIXTURE
                      and not fixture_record.HasField("received_utc_ns")
                      and not fixture_record.HasField("received_age_ms"), "TEST wire isolation")
                with SnapshotClient(root, REV, IDS) as live_reader:
                    try:
                        live_reader.sync()
                    except ProtocolError as exc:
                        check(exc.code == "INVALID_SNAPSHOT", "incorrect mode rejection")
                    else:
                        raise AssertionError("TEST state exposed as LIVE")
            checks.append("LIVE_TEST_WIRE_ISOLATION")
    for item in checks:
        print(item, "PASS")
    print(json.dumps({"result": "SDH_IPC_PASS", "checks": checks, "hardware_used": False}, indent=2))


if __name__ == "__main__":
    main()
