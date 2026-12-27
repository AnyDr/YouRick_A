"""Isolated real YCL/Protobuf acceptance; run on Pi in both approved runtimes."""
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

import storage_service_v1_pb2 as wire
import ycl_transport_v1_pb2 as ycl

from libraries.ycl.transport import LocalDealer, TransportError
from storage.client import StorageClient
from storage.protocol import make_request, validate_reply
from storage.service import FRAME_BYTES
from test_storage_service import fixture


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def main():
    with tempfile.TemporaryDirectory(prefix="yorik-storage-") as directory:
        root = Path(directory)
        for name in ("data", "spool", "ipc"):
            (root / name).mkdir(mode=0o700)
        command = [sys.executable, "-B", "-m", "storage.runtime", "--isolated-root", str(root),
                   "--reserve-bytes", "0", "--max-unsettled", "2",
                   "--spool-budget-bytes", str(2 * FRAME_BYTES)]
        process = subprocess.Popen(command)
        try:
            with StorageClient(root / "ipc") as client:
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline and process.poll() is None:
                    try:
                        status = client.exchange(wire.StatusRequest(), timeout_ms=300)
                        if status.status.writer_ready:
                            break
                    except TransportError:
                        pass
                else:
                    raise AssertionError("Storage did not become ready")
                generation = status.header.worker_generation
                lookup = wire.LookupRequest(request_id="wire1", authority_scope="TEST")
                admit = wire.AdmitRequest(request_id="wire1", authority_scope="TEST",
                                          camera_id="CAM02", preset_id="L09", preset_revision=1)
                def exchange(p):
                    reply = client.exchange(p, generation=generation, timeout_ms=5000)
                    check(reply.header.result == ycl.OK, "transport rejected")
                    return reply.operation
                check(exchange(lookup).state == wire.NOT_FOUND, "unexpected preexisting request")
                check(client.exchange(admit, generation=str(uuid4())).header.result == ycl.STALE_GENERATION,
                      "stale generation accepted")
                # A write on the read endpoint is rejected before mutation.
                with LocalDealer(root / "ipc" / "read.sock") as dealer:
                    request = make_request(str(uuid4()), admit, generation, 1000)
                    reply = validate_reply(dealer.exchange(request.SerializeToString()), request)
                    check(reply.header.result == ycl.INVALID_REQUEST, "read endpoint mutated")
                check(exchange(lookup).state == wire.NOT_FOUND, "wrong-route request mutated")
                a = exchange(admit)
                check(a.state == wire.RESERVED and a.created, "no durable admission")
                check(not exchange(admit).created, "duplicate created admission")
                frame, original, metadata = fixture(root / "spool", "wire1", a.operation_id, "CAM02")
                commit = wire.CommitRequest(request_id="wire1", authority_scope="TEST",
                                            operation_id=a.operation_id, frame_id=frame,
                                            original=wire.SpoolReference(**vars(original)),
                                            metadata=wire.SpoolReference(**vars(metadata)))
                # Send once using a direct DEALER with a tiny reply timeout would
                # confound admission/deadline. Instead execute normally and
                # discard the application receipt to simulate caller loss.
                exchange(commit)
                settled = exchange(lookup)
                check(settled.state == wire.COMMITTED and len(settled.receipt.members) == 2,
                      "lookup lost receipt")
                for ref in (original, metadata):
                    (root / "spool" / ref.name).unlink()
                check(exchange(commit).receipt == settled.receipt, "retry changed receipt")
                second = wire.AdmitRequest(request_id="wire2", authority_scope="TEST",
                                           camera_id="CAM01", preset_id="L09", preset_revision=1)
                b = exchange(second)
                cancel = wire.CancelUnusedRequest(request_id="wire2", authority_scope="TEST",
                                                   operation_id=b.operation_id, executor_generation=str(uuid4()),
                                                   reason="isolated executor confirms no begin")
                check(client.exchange(cancel, generation=generation).header.result == ycl.INVALID_REQUEST,
                      "cancel without positive proof accepted")
                cancel.confirmed_unstarted = True
                check(exchange(cancel).state == wire.CANCELLED, "cancel result missing")
                process.terminate()
                check(process.wait(10) == 0, "clean stop failed")
            process = subprocess.Popen(command)
            with StorageClient(root / "ipc") as client:
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline and process.poll() is None:
                    try:
                        status = client.exchange(wire.StatusRequest(), timeout_ms=300)
                        if status.status.writer_ready:
                            break
                    except TransportError:
                        pass
                else:
                    raise AssertionError("restart not ready")
                new = status.header.worker_generation
                check(new != generation, "generation replay")
                replay = client.exchange(lookup, generation=new).operation
                check(replay.receipt == settled.receipt, "restart changed receipt")
                process.terminate()
                check(process.wait(10) == 0, "second stop failed")
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(5)
    print("STORAGE_SERVICE_IPC_PASS namespace=TEST hardware_commands=false")


if __name__ == "__main__":
    main()
