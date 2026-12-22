"""Explicit, single-worker HTTPS Preview launch with bounded State transport."""
import argparse

import uvicorn

from app.protocol import MAX_STATE_REQUEST_BYTES
from app.sessions.bounded_transport import BoundedStateProtocol


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--ssl-certfile", required=True)
    parser.add_argument("--ssl-keyfile", required=True)
    args = parser.parse_args()
    uvicorn.run(
        "app.main:app", host=args.host, port=args.port,
        ssl_certfile=args.ssl_certfile, ssl_keyfile=args.ssl_keyfile,
        proxy_headers=False, workers=1, ws=BoundedStateProtocol,
        ws_max_size=MAX_STATE_REQUEST_BYTES, ws_per_message_deflate=False, limit_concurrency=32,
    )


if __name__ == "__main__":
    main()
