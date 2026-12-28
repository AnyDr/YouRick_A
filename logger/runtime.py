"""Isolated TEST runner only. No installed service or connection to live producers."""
import argparse
from contextlib import ExitStack
from pathlib import Path
import signal
from threading import Event
from uuid import uuid4

from libraries.ycl.protocol import ProtocolError
from libraries.ycl.transport import LocalRouter, TransportError
from logger.protocol import respond
from logger.store import EventStore, private_dir


def serve(root, *, normal_limit, critical_limit, create, stop):
    root = private_dir(root)
    if not root.name.startswith("yorik-logger-"):
        raise ValueError("isolated sacrificial yorik-logger-* root required")
    data = private_dir(root / "data")
    ipc = private_dir(root / "ipc")
    generation = str(uuid4())
    # No producer or UI shares these endpoints in normal operation. One
    # synchronous owner, one request per lane per pass, critical lane first.
    # HWM is per peer. Poll only critical up to 20 ms when idle; no busy spin.
    with ExitStack() as stack:
        store = stack.enter_context(EventStore(data, normal_limit=normal_limit,
                                               critical_limit=critical_limit, create=create))
        routes = {route: stack.enter_context(LocalRouter(ipc / (route + ".sock"), hwm=1))
                  for route in ("critical", "normal", "read")}
        print("LOGGER_TEST_READY", flush=True)
        while not stop.is_set():
            for route, router in routes.items():
                if stop.is_set():
                    break
                try:
                    request = router.receive(20 if route == "critical" else 0)
                except TransportError as exc:
                    if exc.code not in ("INVALID_ROUTE", "INVALID_FRAMING", "INVALID_SIZE"):
                        raise
                    continue
                if request is None:
                    continue
                try:
                    response = respond(request.payload, generation, route, store)
                except ProtocolError:
                    # No valid correlation; never invent a reply or event.
                    continue
                try:
                    router.reply(request, response)
                except TransportError as exc:
                    if exc.code != "ROUTE_UNAVAILABLE":
                        raise
                    # Durable receipt remains discoverable; do not replay.
        print("LOGGER_TEST_STOPPED", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--isolated-root", type=Path, required=True)
    parser.add_argument("--normal-limit", type=int, required=True)
    parser.add_argument("--critical-limit", type=int, required=True)
    parser.add_argument("--create", action="store_true", help="explicit first initialization, empty data directory")
    args = parser.parse_args()
    stop = Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    serve(args.isolated_root, normal_limit=args.normal_limit,
          critical_limit=args.critical_limit, create=args.create, stop=stop)


if __name__ == "__main__":
    main()
