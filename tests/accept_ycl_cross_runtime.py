"""Owner target smoke: real system ROUTER <-> Web DEALER; no camera/commands."""

import argparse
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4

import ycl_transport_v1_pb2 as wire
from libraries.ycl.protocol import respond_health
from libraries.ycl.transport import LocalRouter


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--web-python", required=True)
    args = parser.parse_args()
    generation = str(uuid4())
    with TemporaryDirectory(prefix="ycl-cross-") as root:
        path = Path(root) / "probe.sock"
        with LocalRouter(path) as router:
            client = subprocess.Popen([args.web_python, "-B", "-c", """
import sys
import ycl_transport_v1_pb2 as wire
from libraries.ycl.protocol import HealthClient
from uuid import uuid4

client = HealthClient(sys.argv[1])
try:
    first = client.probe(3000)
    assert first.header.result == wire.OK
    generation = first.header.worker_generation
    second = client.probe(3000, expected_generation=generation)
    assert second.header.result == wire.OK
    stale = client.probe(3000, expected_generation=str(uuid4()))
    assert stale.header.result == wire.STALE_GENERATION
    print("WEB_YCL_ROUNDTRIP_PASS", flush=True)
finally:
    client.close()
""", str(path)], env=os.environ.copy())
            try:
                for _ in range(3):
                    request = router.receive(5000)
                    assert request is not None, "client message missing"
                    router.reply(request, respond_health(request.payload, generation))
                assert client.wait(timeout=5) == 0
            finally:
                if client.poll() is None:
                    client.kill()
                    client.wait(timeout=5)
    print("YCL_CROSS_RUNTIME_PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
