"""Isolated target C++17 <-> Python local IPC, no devices or commands."""
import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import socket
import select
import subprocess
import sys
import time
from tempfile import TemporaryDirectory
from uuid import uuid4

import ycl_transport_v1_pb2 as wire
import zmq

from libraries.ycl.protocol import HealthClient, make_health_request, respond_health
from libraries.ycl.transport import LocalDealer, LocalRouter, TransportError


def check(condition, message):
    if not condition:
        raise AssertionError(message)


@contextmanager
def child(binary, *args):
    process = subprocess.Popen([str(binary), *map(str, args)], text=True,
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        yield process
    finally:
        if process.poll() is None:
            process.kill()  # isolated child only; never a deployed service
        process.communicate()


def finish(process, marker, *, error=False, stop_server=False):
    stdout, stderr = process.communicate(input="q" if stop_server else None, timeout=10)
    check((process.returncode != 0) == error, f"child exit {process.returncode}: {stdout} {stderr}")
    check(marker in (stderr if error else stdout), f"missing {marker}: {stdout} {stderr}")
    return stdout


def wait_bound(process, path):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if process.poll() is not None:
            out, err = process.communicate()
            raise AssertionError(f"server exited before bind: {out} {err}")
        if path.is_socket():
            return
        time.sleep(0.01)
    raise AssertionError("C++ bind timeout")


def cpp_server(binary, path):
    generation = str(uuid4())
    # 3 valid identity/generation probes, 5 correlatable invalid requests,
    # 2 uncorrelatable messages, 1 malformed multipart, 1 valid final probe.
    with child(binary, "serve", path, 12, generation) as process:
        wait_bound(process, path)
        try:
            duplicate = LocalRouter(path)
        except TransportError as exc:
            check(exc.code == "ENDPOINT_OWNED", "C++ lock not shared with Python")
        else:
            duplicate.close()
            raise AssertionError("duplicate Python bind accepted")

        client = HealthClient(path)
        try:
            check(client.probe(2000).header.worker_generation == generation, "generation")
            check(client.probe(2000, expected_generation=generation).header.result == wire.OK, "match")
            check(client.probe(2000, expected_generation=str(uuid4())).header.result
                  == wire.STALE_GENERATION, "stale generation")
        finally:
            client.close()

        source = str(uuid4())
        with LocalDealer(path) as dealer:
            for field, value, code in (
                ("protocol_version", 99, wire.UNSUPPORTED_VERSION),
                ("deadline_monotonic_ns", 1, wire.DEADLINE_EXPIRED),
                ("deadline_monotonic_ns", time.monotonic_ns() + 60_000_000_000, wire.INVALID_REQUEST),
                ("expected_worker_generation", "invalid", wire.INVALID_REQUEST),
                (None, None, wire.INVALID_REQUEST),
            ):
                request = make_health_request(source, 2000)
                if field is None:
                    request.ClearField("health")
                else:
                    setattr(request.header, field, value)
                reply = wire.Reply.FromString(dealer.exchange(request.SerializeToString(), 2000))
                check(reply.header.result == code and reply.WhichOneof("payload") is None
                      and reply.header.correlation_id == request.header.correlation_id
                      and reply.header.source_instance_id == source
                      and reply.header.worker_generation == generation, "typed negative reply")

        invalid = make_health_request(source, 1000)
        invalid.header.source_instance_id = "not-a-uuid"
        for data in (invalid.SerializeToString(), b"\xff"):
            with LocalDealer(path) as dealer:
                try:
                    dealer.exchange(data, 500)
                except TransportError as exc:
                    check(exc.code == "REPLY_TIMEOUT", f"uncorrelatable request: {exc.code}")
                else:
                    raise AssertionError("uncorrelatable request received a reply")

        # Extra frame is drained within the bound, then the server must
        # accept a new correctly framed request on the same connection.
        context = zmq.Context()
        sock = context.socket(zmq.DEALER)
        try:
            sock.setsockopt(zmq.LINGER, 0)
            sock.setsockopt(zmq.SNDTIMEO, 2000)
            sock.setsockopt(zmq.IMMEDIATE, 1)
            sock.connect("ipc://" + str(path))
            sock.send_multipart([make_health_request(source, 1000).SerializeToString(), b"extra"])
            check(not sock.poll(300, zmq.POLLIN), "malformed multipart received a reply")
            request = make_health_request(source, 2000)
            sock.send(request.SerializeToString())
            check(sock.poll(2000, zmq.POLLIN), "router did not recover from malformed multipart")
            reply = wire.Reply.FromString(sock.recv())
            check(reply.header.result == wire.OK and reply.header.correlation_id
                  == request.header.correlation_id, "post-malformed reply")
        finally:
            sock.close()
            context.term()
        out = finish(process, "SERVER_COMPLETE", stop_server=True)
        check(all(f"DROPPED {c}" in out for c in ("INVALID_IDENTITY", "MALFORMED", "INVALID_FRAMING")),
              "negative input diagnostics")
    check(not path.exists(), "C++ endpoint not removed")


def cpp_client(binary, path):
    generation = str(uuid4())
    with LocalRouter(path) as router:
        original = path.stat().st_ino
        with child(binary, "serve", path, 1, generation) as duplicate:
            finish(duplicate, "ENDPOINT_OWNED", error=True)
        check(path.stat().st_ino == original, "duplicate C++ bind changed Python endpoint")
        with child(binary, "probe", path) as process:
            for _ in range(3):
                request = router.receive(5000)
                check(request is not None, "missing C++ request")
                router.reply(request, respond_health(request.payload, generation))
            finish(process, "CLIENT_COMPLETE")
    check(not path.exists(), "Python endpoint not removed")


def cpp_client_rejection(binary, path, code):
    with LocalRouter(path) as router, child(binary, "reject", path, code) as process:
        request = router.receive(5000)
        check(request is not None, "missing C++ request")
        if code == "CORRELATION_MISMATCH":
            reply = wire.Reply.FromString(respond_health(request.payload, str(uuid4())))
            reply.header.correlation_id = str(uuid4())
            router.reply(request, reply.SerializeToString())
        # Leave the request unanswered in REPLY_TIMEOUT case.
        finish(process, "CLIENT_RETIRED")
        check(router.receive(300) is None, "unexpected retry after uncertain/rejected reply")


def stale_endpoint(binary, path):
    generation = str(uuid4())
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as stale:
        stale.bind(str(path))
    identity = path.stat().st_ino
    with child(binary, "serve", path, 1, generation) as process:
        finish(process, "ENDPOINT_EXISTS", error=True)
    check(path.is_socket() and path.stat().st_ino == identity, "stale endpoint removed by bind")


def framing_limit(binary, path):
    with child(binary, "serve", path, 1, str(uuid4())) as process:
        wait_bound(process, path)
        ctx = zmq.Context()
        sock = ctx.socket(zmq.DEALER)
        try:
            sock.setsockopt(zmq.LINGER, 0)
            sock.setsockopt(zmq.SNDTIMEO, 2000)
            sock.setsockopt(zmq.IMMEDIATE, 1)
            sock.connect("ipc://" + str(path))
            sock.send_multipart([b"body"] + [b"extra"] * 9)
            finish(process, "FRAMING_LIMIT", error=True)
        finally:
            sock.close()
            ctx.term()
    check(not path.exists(), "retired endpoint not removed")


def cpp_subscriber(binary, path):
    context=zmq.Context()
    sock=context.socket(zmq.PUB)
    try:
        sock.setsockopt(zmq.LINGER,0)
        sock.bind("ipc://"+str(path))
        inode=path.stat().st_ino
        with child(binary,"subscribe",path) as process:
            check(select.select([process.stdout],[],[],5)[0],"subscriber readiness deadline")
            check(process.stdout.readline().strip()=="SUBSCRIBER_READY","subscriber idle timeout")
            deadline=time.monotonic()+2
            while process.poll() is None and time.monotonic()<deadline:
                sock.send(b"event")
                time.sleep(.02)
            finish(process,"SUBSCRIBER_COMPLETE")
        check(path.stat().st_ino==inode,"subscriber modified publisher endpoint")
    finally:
        sock.close()
        context.term()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", required=True, type=Path)
    args = parser.parse_args()
    binary = args.binary.resolve(strict=True)
    checks = [
        ("CPP_ROUTER_PYTHON_DEALER", cpp_server),
        ("PYTHON_ROUTER_CPP_DEALER", cpp_client),
        ("CPP_CORRELATION_FENCE", lambda b, p: cpp_client_rejection(b, p, "CORRELATION_MISMATCH")),
        ("CPP_TIMEOUT_NO_RETRY", lambda b, p: cpp_client_rejection(b, p, "REPLY_TIMEOUT")),
        ("CPP_STALE_ENDPOINT_REFUSAL", stale_endpoint),
        ("CPP_MULTIPART_LIMIT", framing_limit),
        ("PYTHON_PUB_CPP_SUB", cpp_subscriber),
    ]
    completed = []
    with TemporaryDirectory(prefix="ycl-cpp-") as root:
        for i, (name, test) in enumerate(checks):
            test(binary, Path(root) / f"case-{i}.sock")
            completed.append(name)
            print(name + " PASS", flush=True)
    print(json.dumps({"result": "YCL_CPP_PYTHON_PASS", "python": sys.executable,
                      "checks": completed, "hardware_used": False}, indent=2))


if __name__ == "__main__":
    main()
