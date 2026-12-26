"""Cross-language native SCH acceptance; no physical executor or deployment."""
import argparse
from contextlib import contextmanager, ExitStack
from dataclasses import dataclass
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import time
from uuid import uuid4

import zmq
import sch_command_v1_pb2 as wire
import ycl_transport_v1_pb2 as ycl_wire
from libraries.ycl.protocol import make_request_header, validate_reply_header
from libraries.ycl.transport import LocalDealer

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = json.loads((ROOT / "contracts/command_registry.json").read_text())
SOCKETS = ("cmd.sock", "protect.sock", "exec.sock", "protect-exec.sock")
MS = 1_000_000


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def uuid():
    return str(uuid4())


@dataclass(frozen=True)
class Fixture:
    instances: tuple[str, str, str, str]
    session: str
    lease: str
    epoch: str

    @classmethod
    def fresh(cls):
        return cls(tuple(uuid() for _ in SOCKETS), uuid(), uuid(), uuid())

    def context(self):
        return wire.Context(session_id=self.session, lease_id=self.lease, epoch=self.epoch)


@contextmanager
def worker(binary, root, fixture, *, lease_ms=30_000, result_ms=1000, logic=False, mixed=False):
    child = subprocess.Popen(
        [str(binary), "--isolated-mixed" if mixed else "--isolated-logic" if logic else "--isolated-bench", str(root), *fixture.instances,
         fixture.session, fixture.lease, fixture.epoch, str(lease_ms), str(result_ms)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        until = time.monotonic() + 5
        while not all((root / p).is_socket() for p in SOCKETS):
            check(child.poll() is None and time.monotonic() < until, "SCH bind failed")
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
            raise AssertionError("SCH shutdown timeout")
        check(child.returncode == 0 and "SCH_IPC_READY TEST" in stdout
              and "SCH_IPC_CLEAN_STOP" in stdout, f"SCH exit: {stdout} {stderr}")
        check(not any((root / p).exists() for p in SOCKETS), "endpoint cleanup")
        print(stdout.strip(), flush=True)


class Peer:
    """Fixed test peer, no retries. Header generation must be explicit."""
    def __init__(self, path, source):
        self.path = path
        self.source = source
        self.generation = None
        self.dealer = LocalDealer(path)

    def close(self):
        self.dealer.close()

    def request(self, field, payload, *, expected=True, source=None):
        msg = wire.Request()
        msg.header.CopyFrom(make_request_header(source or self.source, 1500,
                            expected_generation=self.generation if expected else None))
        getattr(msg, field).CopyFrom(payload)
        return msg

    def exchange(self, req):
        reply = wire.Reply.FromString(self.dealer.exchange(req.SerializeToString(), 1500))
        check(reply.HasField("header"), "missing reply header")
        validate_reply_header(reply.header, req.header)
        if reply.header.result == ycl_wire.OK:
            check(reply.namespace_id == "TEST" and not reply.error_code, "TEST namespace")
        else:
            check(not reply.WhichOneof("payload") and not reply.namespace_id, "protocol rejection shape")
        return reply

    def health(self):
        r = self.exchange(self.request("health", ycl_wire.HealthRequest(), expected=False))
        check(r.header.result == ycl_wire.OK and r.HasField("health"), "health")
        self.generation = r.header.worker_generation

    def call(self, field, payload):
        r = self.exchange(self.request(field, payload))
        check(r.header.result == ycl_wire.OK, f"{field}: {r}")
        return r

    def result(self, field, payload, code="OK"):
        r = self.call(field, payload)
        check(r.HasField("result") and r.result.code == code, f"{field} expected {code}: {r}")
        return r.result

    def lookup(self, request_id):
        return self.result("lookup", wire.Lookup(request_id=request_id)).operation

    def diagnostics(self):
        return self.call("diagnostics", wire.DiagnosticsRequest()).diagnostics


@contextmanager
def peers(root, fixture):
    with ExitStack() as stack:
        values = [Peer(root / path, instance)
                  for path, instance in zip(SOCKETS, fixture.instances)]
        for peer in values:
            stack.callback(peer.close)
            peer.health()
        check(len({peer.generation for peer in values}) == 1, "same SCH generation")
        yield values


def request_id(generation, deadline):
    return f"{generation}:{deadline}:{uuid()}"


def capture(fixture, generation, *, start_ms=4000):
    deadline = time.monotonic_ns() + start_ms * MS
    return wire.Submit(request_id=request_id(generation, deadline), command_id="camera.capture",
                       registry_revision=REGISTRY["registry_revision"],
                       context=fixture.context(), capture=wire.Capture(camera_id="CAM01",
                       preset_id="TEST_PROFILE", preset_revision=1),
                       start_by_monotonic_ns=deadline)


def stop(trigger):
    return wire.Protect(request_id=uuid(), command_id="motion.stop", trigger=trigger,
                        registry_revision=REGISTRY["registry_revision"])


def ref(op):
    return wire.OperationRef(request_id=op.request_id, operation_id=op.operation_id)


def wait_state(peer, request, state, timeout=3):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        op = peer.lookup(request)
        if op.state == state:
            return op
        time.sleep(.01)
    raise AssertionError(f"status did not reach {state}: {peer.lookup(request)}")


class FakeExecutor:
    """Only records simulated starts; never opens devices or writes media."""
    def __init__(self, peer):
        self.peer = peer
        self.started = set()

    def claim(self):
        r = self.peer.result("claim", wire.Claim())
        check(r.operation.state == wire.DISPATCHED and not r.test_permit_until_monotonic_ns,
              "dispatch is not a begin grant")
        return r.operation

    def begin(self, op):
        r = self.peer.result("begin", ref(op))
        check(r.operation.state == wire.EXECUTING and
              time.monotonic_ns() < r.test_permit_until_monotonic_ns
              and op.operation_id not in self.started, "fresh single TEST grant")
        self.started.add(op.operation_id)  # sole simulated effect

    def report(self, op, outcome=wire.TEST_COMPLETED, *, replay=False):
        r = self.peer.result("report", wire.Report(operation=ref(op), outcome=outcome))
        check(r.operation.test_confirmation and r.replay == replay
              and not r.test_permit_until_monotonic_ns, "confirmed TEST-only result")
        return r.operation


def discard_reply(peer, req, cmd, request_id, state):
    """Actual DEALER send without consuming the answer; observe via CMD."""
    with zmq.Context() as context:
        socket = context.socket(zmq.DEALER)
        try:
            socket.setsockopt(zmq.LINGER, 0)
            socket.setsockopt(zmq.IMMEDIATE, 1)
            socket.setsockopt(zmq.SNDHWM, 1)
            socket.setsockopt(zmq.RCVHWM, 1)
            socket.connect(f"ipc://{peer.path}")
            check(socket.poll(1000, zmq.POLLOUT) & zmq.POLLOUT, "fault client ready")
            socket.send(req.SerializeToString(), zmq.DONTWAIT)
            # Do not consume the reply, even if available.
            wait_state(cmd, request_id, state)
        finally:
            socket.close()


def validate(cmd, protection, executor, fixture):
    reg = cmd.call("registry", wire.RegistryRequest()).registry
    check(reg.revision == REGISTRY["registry_revision"]
          and json.loads(reg.canonical_json) == REGISTRY, "canonical registry")
    program = capture(fixture, cmd.generation)
    program.command_id = "program.transition"
    program.program.action = wire.PROGRAM_START
    program.program.expected_revision = 1
    cmd.result("submit", program, "TEST_LOGIC_UNAVAILABLE")
    req = cmd.request("submit", capture(fixture, cmd.generation), expected=False)
    r = cmd.exchange(req)
    check(r.header.result == ycl_wire.INVALID_REQUEST and r.error_code == "GENERATION_REQUIRED",
          "generation mandatory")
    req = cmd.request("submit", capture(fixture, cmd.generation), source=uuid())
    r = cmd.exchange(req)
    check(r.header.result == ycl_wire.INVALID_REQUEST and r.error_code == "INSTANCE_FENCE",
          "configured instance fence")
    r = cmd.exchange(cmd.request("protect", stop(wire.EMERGENCY)))
    check(r.header.result == ycl_wire.INVALID_REQUEST and r.error_code == "ENDPOINT_PAYLOAD_DENIED",
          "ordinary sender cannot select priority")
    r = protection.exchange(protection.request("submit", capture(fixture, cmd.generation)))
    check(r.header.result == ycl_wire.INVALID_REQUEST, "protect cannot submit ordinary action")
    r = executor.exchange(executor.request("submit", capture(fixture, cmd.generation)))
    check(r.header.result == ycl_wire.INVALID_REQUEST, "executor cannot submit")
    bad = capture(fixture, cmd.generation)
    bad.registry_revision += 1
    r = cmd.exchange(cmd.request("submit", bad))
    check(r.header.result == ycl_wire.INVALID_REQUEST and r.error_code == "REGISTRY_MISMATCH",
          "registry revision fence")
    bad = capture(fixture, cmd.generation)
    bad.context.lease_id = uuid()
    cmd.result("submit", bad, "AUTHORITY_DENIED")
    bad = capture(fixture, cmd.generation)
    bad.capture.camera_id = "CAM02"
    cmd.result("submit", bad, "CAPABILITY_UNAVAILABLE")
    bad = capture(fixture, cmd.generation)
    bad.command_id = "unknown"
    cmd.result("submit", bad, "INVALID_COMMAND")
    bad = capture(fixture, cmd.generation)
    bad.start_by_monotonic_ns = time.monotonic_ns() - 1
    cmd.result("submit", bad, "INVALID_REQUEST_ID")
    bad.request_id = request_id(cmd.generation, bad.start_by_monotonic_ns)
    cmd.result("submit", bad, "INVALID_START_DEADLINE")
    # Unknown field at root (field 100, varint 1); a correlatable request.
    req = cmd.request("submit", capture(fixture, cmd.generation))
    r = wire.Reply.FromString(cmd.dealer.exchange(req.SerializeToString() + b"\xa0\x06\x01", 1500))
    validate_reply_header(r.header, req.header)
    check(r.header.result == ycl_wire.INVALID_REQUEST and r.error_code == "UNKNOWN_FIELDS",
          "strict wire schema")
    check(cmd.diagnostics().retained == 0, "negative requests do not admit")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe", type=Path, required=True)
    args = parser.parse_args()
    checks = []

    def passed(name):
        checks.append(name)
        print(name, "PASS", flush=True)

    with TemporaryDirectory(prefix="sch-ipc-") as directory:
        root = Path(directory).resolve()
        fixture = Fixture.fresh()
        with worker(args.probe.resolve(), root, fixture):
            with peers(root, fixture) as (cmd, protection, normal, urgent):
                old_generation = cmd.generation
                validate(cmd, protection, normal, fixture)
                passed("REGISTRY_CHANNEL_AND_AUTHORITY_FENCES")

                executor = FakeExecutor(normal)
                action = capture(fixture, cmd.generation)
                accepted = cmd.result("submit", action)
                check(accepted.operation.state == wire.QUEUED and not accepted.test_permit_until_monotonic_ns,
                      "admission not execution")
                replay = cmd.result("submit", action)
                check(replay.replay and replay.operation.operation_id == accepted.operation.operation_id,
                      "deduplication")
                changed = wire.Submit()
                changed.CopyFrom(action)
                changed.start_by_monotonic_ns += MS
                cmd.result("submit", changed, "REQUEST_CONFLICT")
                op = executor.claim()
                normal.result("report", wire.Report(operation=ref(op), outcome=wire.TEST_COMPLETED),
                              "RESULT_WITHOUT_BEGIN")
                executor.begin(op)
                normal.result("begin", ref(op), "BEGIN_DENIED")
                check(len(executor.started) == 1, "one simulated execution")
                # Lose the completion response after one simulated effect.
                report = normal.request("report", wire.Report(operation=ref(op), outcome=wire.TEST_COMPLETED))
                discard_reply(normal, report, cmd, op.request_id, wire.COMPLETED)
                done = executor.report(op, replay=True)
                check(done.state == wire.COMPLETED, "completed TEST operation")
                normal.result("report", wire.Report(operation=ref(op), outcome=wire.TEST_FAILED),
                              "RESULT_CONFLICT")
                passed("FIFO_IDEMPOTENCY_AND_TEST_COMPLETION")

                lost = capture(fixture, cmd.generation)
                cmd.result("submit", lost)
                op = executor.claim()
                discard_reply(normal, normal.request("begin", ref(op)), cmd, op.request_id, wire.EXECUTING)
                normal.result("begin", ref(op), "BEGIN_DENIED")
                wait_state(cmd, lost.request_id, wire.UNCERTAIN)
                another = capture(fixture, cmd.generation)
                cmd.result("submit", another)
                normal.result("claim", wire.Claim(), "NO_WORK")
                check(op.operation_id not in executor.started, "discarded grant never simulated")
                check(executor.report(op, wire.TEST_CANCELLED).state == wire.CANCELLED,
                      "explicit executor reconciliation")
                running = executor.claim()
                executor.begin(running)
                passed("LOST_BEGIN_REPLY_NO_REPLAY_AND_RECONCILIATION")

                # A normal active operation and eight queued actions. P0/P1
                # enter through their separate sockets while normal is full.
                queued = [capture(fixture, cmd.generation) for _ in range(8)]
                for req in queued:
                    cmd.result("submit", req)
                cmd.result("submit", capture(fixture, cmd.generation), "BUSY")
                p1, p0 = stop(wire.PROTECTIVE), stop(wire.EMERGENCY)
                protection.result("protect", p1)
                protection.result("protect", p0)
                check(all(cmd.lookup(req.request_id).state == wire.REJECTED for req in queued),
                      "queued work invalidated")
                cmd.result("submit", capture(fixture, cmd.generation), "PROTECTIVE_INHIBIT")
                priority_executor = FakeExecutor(urgent)
                emergency = priority_executor.claim()
                check(emergency.trigger == wire.EMERGENCY, "P0 first")
                priority_executor.begin(emergency)
                protective = priority_executor.claim()
                check(protective.trigger == wire.PROTECTIVE, "separate P1 slot")
                priority_executor.begin(protective)
                priority_executor.report(emergency)
                priority_executor.report(protective)
                check(executor.report(running).state == wire.COMPLETED, "retain existing result")
                check(protection.result("protect", p1).replay, "stop replay")
                protection.result("protect", stop(wire.PROTECTIVE), "ALREADY_LATCHED")
                diag = cmd.diagnostics()
                check(diag.protective_latched and diag.emergency_latched and diag.overflow == 1
                      and not diag.normal_active and diag.queued == 0, "sticky inhibit and bounded queue")
                check(len(executor.started) == 2 and len(priority_executor.started) == 2, "TEST effect counts")
                passed("PROTECTIVE_PRIORITY_UNDER_NORMAL_OVERFLOW")

        # Both resources are explicit TEST fixtures; the real executor is not involved.
        fixture = Fixture.fresh()
        with worker(args.probe.resolve(), root, fixture, mixed=True, result_ms=1000, lease_ms=60_000):
            with peers(root, fixture) as (cmd, _, normal, _):
                executor = FakeExecutor(normal)
                mixed_capture = capture(fixture, cmd.generation)
                cmd.result("submit", mixed_capture)
                running = executor.claim()
                executor.begin(running)
                check(cmd.lookup(running.request_id).state == wire.EXECUTING, "capture executing")
                delays = []
                for i in range(100):
                    if i == 1:
                        wait_state(cmd, running.request_id, wire.UNCERTAIN)
                    pause = capture(fixture, cmd.generation)
                    pause.command_id = "program.transition"
                    pause.program.action = wire.PROGRAM_PAUSE
                    pause.program.expected_revision = 1
                    admitted = cmd.result("submit", pause).operation
                    dispatched = executor.claim()
                    check(dispatched.request_id == pause.request_id and dispatched.HasField("program"),
                          "PAUSE independent of capture slot")
                    delays.append((dispatched.dispatched_monotonic_ns-admitted.admitted_monotonic_ns)/MS)
                    if i == 0:
                        check(cmd.lookup(running.request_id).state == wire.EXECUTING and delays[-1] <= 100,
                              "PAUSE dispatch during executing capture")
                    executor.begin(dispatched)
                    normal.result("report", wire.Report(operation=ref(dispatched),
                                  outcome=wire.TEST_COMPLETED, reason="OK"))
                normal.result("claim", wire.Claim(), "NO_WORK")
                check(cmd.lookup(running.request_id).state == wire.UNCERTAIN, "capture still unresolved")
                check(executor.report(running, wire.TEST_CANCELLED).state == wire.CANCELLED, "reconcile capture")
                p99 = sorted(delays)[98]
                print(f"PAUSE_ADMISSION_TO_DISPATCH_MS p99={p99:.3f} max={max(delays):.3f} n={len(delays)}", flush=True)
                check(p99 <= 100, "proposed G1 PAUSE p99 target")
                passed("INDEPENDENT_TARGET_PAUSE_EXECUTING_AND_UNCERTAIN_CAPTURE")

        # New process and new TEST context; no previous queue or grants restored.
        fixture = Fixture.fresh()
        with worker(args.probe.resolve(), root, fixture):
            with peers(root, fixture) as (cmd, _, normal, _):
                check(cmd.generation != old_generation, "fresh SCH generation")
                req = cmd.request("submit", capture(fixture, cmd.generation))
                req.header.expected_worker_generation = old_generation
                r = cmd.exchange(req)
                check(r.header.result == ycl_wire.STALE_GENERATION, "obsolete generation")
                cmd.result("lookup", wire.Lookup(request_id=action.request_id), "NOT_FOUND")
                stale = capture(fixture, old_generation)
                cmd.result("submit", stale, "INVALID_REQUEST_ID")
                normal.result("claim", wire.Claim(), "NO_WORK")
                check(cmd.diagnostics().retained == 0 and not cmd.diagnostics().protective_latched,
                      "empty TEST generation, not physical readiness")
                passed("RESTART_GENERATION_NO_AUTOMATIC_REPLAY")

        # Fresh fixture with an independently expiring grant. Expiry is enforced
        # at Begin even when the ordinary command's own window remains open.
        fixture = Fixture.fresh()
        with worker(args.probe.resolve(), root, fixture, lease_ms=3000):
            with peers(root, fixture) as (cmd, _, normal, _):
                action = capture(fixture, cmd.generation, start_ms=5000)
                cmd.result("submit", action)
                executor = FakeExecutor(normal)
                op = executor.claim()
                denied = wait_state(cmd, action.request_id, wire.REJECTED, timeout=5)
                check(denied.reason == "AUTHORITY_DENIED", "lease expiry not command TTL")
                normal.result("begin", ref(op), "BEGIN_DENIED")
                normal.result("claim", wire.Claim(), "NO_WORK")
                check(not executor.started, "revoked dispatch never started")
                passed("LEASE_EXPIRY_BEFORE_BEGIN")

    print(json.dumps({"result": "SCH_IPC_PASS", "checks": checks,
                      "namespace": "TEST", "hardware_commands": False,
                      "persistent_configuration_changed": False}, indent=2))


if __name__ == "__main__":
    main()
