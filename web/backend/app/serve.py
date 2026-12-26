"""Explicit, single-worker HTTPS Preview launch with bounded State transport."""
import argparse
import asyncio

import uvicorn

from app.protocol import MAX_STATE_REQUEST_BYTES
from app.sessions.bounded_transport import BoundedStateProtocol


async def serve_required(server, app):
    """Retire the process on loss of its native grant; systemd owns restart."""
    async def watch():
        while not getattr(app.state, "native_failed", False):
            await asyncio.sleep(.1)
        server.should_exit = True
    monitor = asyncio.create_task(watch())
    try:
        await server.serve()
    finally:
        monitor.cancel()
        await asyncio.gather(monitor, return_exceptions=True)
    if getattr(app.state, "native_failed", False) or not server.started:
        raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--ssl-certfile", required=True)
    parser.add_argument("--ssl-keyfile", required=True)
    args = parser.parse_args()
    options = dict(host=args.host, port=args.port,
        ssl_certfile=args.ssl_certfile, ssl_keyfile=args.ssl_keyfile,
        proxy_headers=False, workers=1, ws=BoundedStateProtocol,
        ws_max_size=MAX_STATE_REQUEST_BYTES, ws_per_message_deflate=False, limit_concurrency=32,
    )
    from app.main import app, access
    if access.native is None or not access.origin:
        raise SystemExit("HTTPS requires native SCH authority and configured origin")
    server = uvicorn.Server(uvicorn.Config(app, timeout_graceful_shutdown=5, **options))
    asyncio.run(serve_required(server, app))


if __name__ == "__main__":
    main()
