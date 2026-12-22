"""Manual C03.05.01 acceptance against the isolated HTTPS Preview on port 8001.

Run with PYTHONPATH=web/backend. Prompts once for the current Preview PIN.
No credentials are saved, printed or sent to a different Origin.
"""
import argparse
import asyncio
import getpass
from http.cookiejar import CookieJar
import ipaddress
import json
import ssl
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import (HTTPSHandler, HTTPRedirectHandler, HTTPCookieProcessor, ProxyHandler,
                            Request, build_opener)

import websockets
from websockets.exceptions import ConnectionClosed, InvalidStatus

from app.protocol import REST_TYPES, STATE_SERVER_TYPES, decode_message, encode_message

SESSION = "/api/v1/development/session"


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def make_client(origin, ca):
    context = ssl.create_default_context(cafile=ca)
    jar = CookieJar()

    # Do not follow redirects, especially for credential-bearing requests.
    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    opener = build_opener(ProxyHandler({}), HTTPSHandler(context=context), HTTPCookieProcessor(jar), NoRedirect())

    def http(path, *, data=None):
        headers = {"Origin": origin}
        body = None
        if data is not None:
            body = json.dumps(data).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = Request(origin + path, data=body, headers=headers)
        try:
            with opener.open(request, timeout=5) as response:
                return response.status, response.read().decode("utf-8")
        except HTTPError as error:
            return error.code, error.read().decode("utf-8")

    def connect(*, ws_origin=origin, cookie=None, max_queue=16):
        return websockets.connect(
            "wss://" + urlsplit(origin).netloc + "/ws/v1/state",
            ssl=context, origin=ws_origin, proxy=None,
            additional_headers=None if cookie is None else {"Cookie": cookie},
            open_timeout=5, close_timeout=3, max_queue=max_queue,
        )

    return jar, http, connect


async def run(origin, ca, pin):
    jar, http, connect = make_client(origin, ca)

    async def denied(label, **kwargs):
        try:
            async with connect(**kwargs):
                raise AssertionError(label + ": unexpectedly upgraded")
        except InvalidStatus as error:
            check(error.response.status_code == 403, label + ": unexpected HTTP status")
        print("PASS", label)

    status, text = http("/api/v1/info")
    check(status == 200, "Info unavailable")
    info = decode_message(text, allowed_types=REST_TYPES)
    check(info["type"] == "rest.info" and info["payload"]["hardware_dispatch"] is False, "Info metadata")
    check(http("/api/v1/registry")[0] == 401, "Registry must require authentication")
    await denied("WSS without session")
    print("PASS verified HTTPS, read-only info, protected Registry")

    logged_in = False
    try:
        status, text = http(SESSION + "/login", data={"pin": pin})
        check(status == 200 and json.loads(text).get("state") == "AUTHENTICATED",
              f"Login failed (HTTP {status}); no automatic retry")
        logged_in = True
        req = Request(origin + "/api/v1/registry")
        jar.add_cookie_header(req)
        cookie = req.get_header("Cookie")
        check(bool(cookie), "Secure session cookie missing")
        status, text = http("/api/v1/registry")
        check(status == 200, "Authorized Registry unavailable")
        envelope = decode_message(text, allowed_types=REST_TYPES)
        check(envelope["type"] == "rest.registry", "Registry envelope")
        registry = envelope["payload"]
        groups = {g["id"]: g for g in registry["groups"]}
        assignments = registry["assignments"]
        check(set(groups) == {"computing", "storage", "network", "test"}, "Unexpected groups")
        check(len(assignments) == 39 and list(assignments.values()).count("LIVE") == 15
              and list(assignments.values()).count("TEST") == 24, "Registry assignments")
        print("PASS PIN login and 39 registered IDs")
        await denied("WSS with wrong Origin", ws_origin="https://invalid.example", cookie=cookie)

        async with connect(cookie=cookie) as ws:
            check(ws.response.headers.get("Sec-WebSocket-Extensions") is None, "Compression negotiated")
            hello = decode_message(await asyncio.wait_for(ws.recv(), 5), allowed_types=STATE_SERVER_TYPES)
            check((hello["type"], hello["seq"]) == ("state.hello", 1), "Hello order")
            stream = hello["stream_id"]
            generation = registry["preview_generation"]
            revision = registry["registry"]["registry_revision"]
            identity = hello["payload"]
            check(identity["preview_generation"] == generation and identity["registry_revision"] == revision
                  and identity["boot_id"] == info["payload"]["boot_id"]
                  and identity["hardware_dispatch"] is False, "Hello identity")
            sequence = 1

            async def receive(*, heartbeat=False, timeout=8):
                nonlocal sequence
                async with asyncio.timeout(timeout):
                    while True:
                        message = decode_message(await ws.recv(), allowed_types=STATE_SERVER_TYPES)
                        sequence += 1
                        check((message["stream_id"], message["seq"]) == (stream, sequence), "Sequence/stream gap")
                        if message["type"] == "state.heartbeat":
                            check(message["payload"] == {}, "Heartbeat payload")
                            if not heartbeat:
                                continue
                        return message

            async def send(kind, payload):
                await ws.send(encode_message(kind, payload, stream_id=stream))

            def snapshot(message, group, kind="state.snapshot"):
                body = message["payload"]
                check(message["type"] == kind and body["group"] == group, "Unexpected publication")
                check(body["preview_generation"] == generation and body["registry_revision"] == revision,
                      "Publication context")
                records = body["records"]
                ids = [r["id"] for r in records]
                check(len(ids) == len(set(ids)) and set(ids) == set(groups[group]["data_ids"]),
                      "Incomplete group membership")
                check(all(r["source"] == assignments[r["id"]] for r in records), "Source assignment mismatch")
                return body

            check((await receive(heartbeat=True))["type"] == "state.heartbeat", "Idle heartbeat")
            await denied("Duplicate WSS session", cookie=cookie)
            print("PASS verified WSS hello, heartbeat and exclusive session")

            initial = {}
            for group in groups:
                interval = None if group == "test" else 60000
                await send("state.subscribe", {"group": group, "interval_ms": interval})
                ack = await receive()
                check(ack["type"] == "state.subscription" and ack["payload"]["group"] == group
                      and ack["payload"]["active"] is True and ack["payload"]["interval_ms"] == interval,
                      "Subscription ACK")
                initial[group] = snapshot(await receive(), group)
            print("PASS coherent snapshots, 39 IDs")

            await send("state.resync", {"request_id": "accept-01"})
            resynced = {}
            for _ in groups:
                message = await receive()
                group = message["payload"]["group"]
                body = snapshot(message, group)
                check(group not in resynced and body["request_id"] == "accept-01", "Resync correlation")
                previous = initial[group]
                check(body["sample_sequence"] >= previous["sample_sequence"], "Sample sequence decreased")
                if body["sample_sequence"] == previous["sample_sequence"]:
                    before = {r["id"]: r for r in previous["records"]}
                    for record in body["records"]:
                        old = before[record["id"]]
                        check(all(record[k] == old[k] for k in ("value", "received_time", "measurement_time")),
                              "Cached sample changed")
                resynced[group] = body
            check(set(resynced) == set(groups) and resynced["test"]["sample_sequence"] == 1, "Resync scope")
            print("PASS correlated Resync; static and sample identity preserved")

            await send("state.subscribe", {"group": "network", "interval_ms": 1000})
            ack = await receive()
            check(ack["type"] == "state.subscription" and ack["payload"]["interval_ms"] == 1000, "Rate update")
            delta = snapshot(await receive(), "network", "state.delta")
            check(delta["sample_sequence"] > resynced["network"]["sample_sequence"], "Newer Delta absent")
            print("PASS newer LIVE Delta")

            # End demand before Logout; old queued packets cannot prove post-revocation access.
            for group in groups:
                await send("state.unsubscribe", {"group": group})
                while True:
                    message = await receive()
                    if message["type"] == "state.subscription":
                        check(message["payload"]["group"] == group and message["payload"]["active"] is False,
                              "Unsubscribe ACK")
                        break
                    check(message["type"] == "state.delta" and message["payload"]["group"] == "network",
                          "Unexpected publication during release")
            check((await asyncio.to_thread(http, SESSION + "/logout", data={}))[0] == 200, "Logout failed")
            logged_in = False
            try:
                async with asyncio.timeout(6):
                    while True:
                        message = await receive(heartbeat=True)
                        check(message["type"] == "state.heartbeat", "Unexpected data following release/logout")
            except ConnectionClosed as error:
                check(error.rcvd is not None and error.rcvd.code == 1008, "Unexpected logout close")
        check(http("/api/v1/registry")[0] == 401, "Registry exposed after logout")
        await denied("Revoked cookie cannot reconnect", cookie=cookie)
        print("PASS Logout, close 1008, revoked Registry/session")
        print("C03.05.01 PASS (single-client TLS path; not multi-client/resource qualification)")
    finally:
        if logged_in:
            # Preserve the original test exception if cleanup fails.
            try:
                http(SESSION + "/logout", data={})
            except Exception:
                print("WARNING: test session cleanup failed; stop isolated server")


def valid_origin(origin):
    parsed = urlsplit(origin)
    try:
        ip = ipaddress.IPv4Address(parsed.hostname)
        return ip.is_private and parsed.port == 8001 and origin == f"https://{ip}:8001"
    except (ValueError, TypeError):
        return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True, help="Exact test HTTPS IPv4 origin on port 8001")
    parser.add_argument("--ca", required=True, help="Trusted local CA certificate PEM")
    args = parser.parse_args()
    if not valid_origin(args.origin):
        parser.error("Use an explicit private HTTPS IPv4 origin on isolated port 8001")
    asyncio.run(run(args.origin, args.ca, getpass.getpass("Preview PIN: ")))


if __name__ == "__main__":
    main()
