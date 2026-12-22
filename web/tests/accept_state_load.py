"""Manual, bounded C03.05.02 load observation of isolated HTTPS Preview port 8001."""
import argparse
import asyncio
from collections import Counter
from contextlib import suppress
import getpass
import json
import os
from pathlib import Path
import time
from urllib.request import Request
from websockets.exceptions import ConnectionClosed

from app.sessions.bounded_transport import MAX_FRAGMENTS

from accept_state_wss import SESSION, check, make_client, valid_origin
from app.protocol import REST_TYPES, STATE_SERVER_TYPES, decode_message, encode_message

CLK_TCK = os.sysconf("SC_CLK_TCK")


def process_sample(pid):
    proc = Path("/proc") / str(pid)
    status = dict(line.split(":", 1) for line in (proc / "status").read_text().splitlines() if ":" in line)
    stat = (proc / "stat").read_text().rsplit(")", 1)[1].split()
    return (time.monotonic(), int(stat[11]) + int(stat[12]),
            int(status["VmRSS"].split()[0]), int(status["Threads"]), len(list((proc / "fd").iterdir())))


def report(title, samples):
    start, end = samples[0], samples[-1]
    cpu = 100 * (end[1] - start[1]) / CLK_TCK / max(.001, end[0] - start[0])
    print(f"{title}: CPU avg={cpu:.2f}% of one core; RSS start/peak/end="
          f"{start[2]}/{max(s[2] for s in samples)}/{end[2]} KiB; "
          f"threads start/peak/end={start[3]}/{max(s[3] for s in samples)}/{end[3]}; "
          f"FD start/peak/end={start[4]}/{max(s[4] for s in samples)}/{end[4]}", flush=True)


def check_process(pid):
    proc = Path("/proc") / str(pid)
    args = (proc / "cmdline").read_bytes().split(b"\0")
    check(proc.stat().st_uid == os.getuid() and b"app.serve" in args and b"--port" in args
          and args[args.index(b"--port") + 1] == b"8001",
          "PID must be the same-user isolated bounded Preview instance on port 8001")


def transport_source():
    import uvicorn
    import websockets
    from app.sessions.bounded_transport import (
        BoundedStateProtocol, MAX_FRAGMENTS, MAX_PENDING_MESSAGES,
        MAX_RECEIVE_BYTES, LIFECYCLE_RESERVE,
    )
    print(f"Transport: uvicorn={uvicorn.__version__}; websockets={websockets.__version__}; "
          f"{BoundedStateProtocol.__name__}")
    print(f"Configured: fragments={MAX_FRAGMENTS}; pending={MAX_PENDING_MESSAGES}; "
          f"lifecycle reserve={LIFECYCLE_RESERVE}; receive batch={MAX_RECEIVE_BYTES} bytes")
    print("Resource observation is not full DoS or TCP/TLS buffer qualification")


class Peer:
    """One reader per real WSS; no message history, only counters and cursors."""
    def __init__(self, ws, registry):
        self.ws = ws
        self.registry = registry
        self.groups = {g["id"]: g for g in registry["groups"]}
        self.stream = None
        self.seq = 0
        self.cursors = {}
        self.acked = set()
        self.deltas = Counter()
        self.heartbeats = 0
        self.ready = asyncio.Event()
        self.task = None
        self.max_gap = 0.0
        self.last = None

    async def open(self):
        hello = decode_message(await asyncio.wait_for(self.ws.recv(), 5), allowed_types=STATE_SERVER_TYPES)
        check((hello["type"], hello["seq"]) == ("state.hello", 1), "Incorrect Hello")
        self.stream, self.seq = hello["stream_id"], 1
        self.last = time.monotonic()
        check(hello["payload"]["preview_generation"] == self.registry["preview_generation"]
              and hello["payload"]["registry_revision"] == self.registry["registry"]["registry_revision"]
              and hello["payload"]["hardware_dispatch"] is False, "Hello context")
        self.task = asyncio.create_task(self.read())
        for group, meta in self.groups.items():
            await self.ws.send(encode_message("state.subscribe", {
                "group": group, "interval_ms": meta["interval_ms"]
            }, stream_id=self.stream))
        # Wait for the complete initial group set or raise the actual reader error.
        ready = asyncio.create_task(self.ready.wait())
        try:
            done, _ = await asyncio.wait({ready, self.task}, timeout=15, return_when=asyncio.FIRST_COMPLETED)
            if self.task in done:
                self.task.result()
                raise AssertionError("Reader stopped")
            check(ready in done, "Initial group sync timed out")
        finally:
            ready.cancel()
            await asyncio.gather(ready, return_exceptions=True)

    async def read(self):
        while True:
            msg = decode_message(await asyncio.wait_for(self.ws.recv(), 4), allowed_types=STATE_SERVER_TYPES)
            now = time.monotonic()
            self.max_gap = max(self.max_gap, now - self.last)
            self.last = now
            self.seq += 1
            check((msg["seq"], msg["stream_id"]) == (self.seq, self.stream), "Stream gap")
            body, kind = msg["payload"], msg["type"]
            if kind == "state.heartbeat":
                check(body == {}, "Heartbeat payload")
                self.heartbeats += 1
            elif kind == "state.subscription":
                group = body["group"]
                check(group not in self.acked and body["active"] is True
                      and body["interval_ms"] == self.groups[group]["interval_ms"], "ACK policy")
                self.acked.add(group)
            elif kind in ("state.snapshot", "state.delta"):
                group = body["group"]
                check(group in self.acked and body["preview_generation"] == self.registry["preview_generation"]
                      and body["registry_revision"] == self.registry["registry"]["registry_revision"], "Context")
                ids = [r["id"] for r in body["records"]]
                check(len(ids) == len(set(ids)) and set(ids) == set(self.groups[group]["data_ids"])
                      and all(r["source"] == self.registry["assignments"][r["id"]] for r in body["records"]),
                      "Group membership/source")
                seq = body["sample_sequence"]
                check(type(seq) is int and seq > self.cursors.get(group, 0), "Non-increasing sample")
                check(kind == ("state.delta" if group in self.cursors else "state.snapshot"), "Publication type")
                if kind == "state.delta":
                    check(group != "test", "STATIC periodic publication")
                    self.deltas[group] += 1
                self.cursors[group] = seq
            else:
                raise AssertionError("Unexpected State type: " + kind)
            if set(self.cursors) == set(self.groups):
                self.ready.set()

    def healthy(self):
        if self.task.done():
            self.task.result()
            raise AssertionError("Reader stopped unexpectedly")

    async def pause(self):
        self.task.cancel()
        with suppress(asyncio.CancelledError):
            await self.task

    async def close(self):
        try:
            if self.task is not None and not self.task.done():
                await self.pause()
            elif self.task is not None:
                # Retrieve exception even if a different check already failed.
                await asyncio.gather(self.task, return_exceptions=True)
        finally:
            await self.ws.close()


async def phase(pid, label, seconds, peers=()):
    start_counts = [p.deltas.copy() for p in peers]
    samples = [process_sample(pid)]
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        await asyncio.sleep(min(1, max(0, deadline - time.monotonic())))
        for peer in peers:
            peer.healthy()
        samples.append(process_sample(pid))
    report(label, samples)
    for i, peer in enumerate(peers):
        delta = peer.deltas - start_counts[i]
        check(all(delta[g] > 0 for g in ("computing", "network", "storage")), "No LIVE delta in phase")
        print(f"  peer {i+1}: deltas={dict(delta)}, max State gap={peer.max_gap:.3f}s")
    return samples[-1]


async def run(origin, ca, pin, pid, *, baseline=5, single=10, endurance=60, slow=15, recovery=10, cycles=10):
    check_process(pid)
    transport_source()
    sessions, peers = [], []
    registry = None

    async def login(expected=200):
        jar, http, connect = make_client(origin, ca)
        status, text = await asyncio.to_thread(http, SESSION + "/login", data={"pin": pin})
        check(status == expected, f"Login expected HTTP {expected}, got {status}; no automatic retry")
        if expected != 200:
            check(json.loads(text).get("state") == "SESSION_LIMIT", "Unexpected capacity refusal")
            return
        sessions.append(http)
        check(json.loads(text).get("state") == "AUTHENTICATED", "Login state")
        req = Request(origin + "/api/v1/registry")
        jar.add_cookie_header(req)
        cookie = req.get_header("Cookie")
        check(bool(cookie), "Session cookie absent")
        status, text = await asyncio.to_thread(http, "/api/v1/registry")
        check(status == 200, "Registry unavailable")
        nonlocal registry
        current = decode_message(text, allowed_types=REST_TYPES)["payload"]
        if registry is None:
            registry = current
            check(len(registry["assignments"]) == 39, "Registry mismatch")
        else:
            check(current == registry, "Registry changed across clients")
        return connect, cookie

    async def add_peer(connection, *, max_queue=16):
        connect, cookie = connection
        ws = await connect(cookie=cookie, max_queue=max_queue)
        peer = Peer(ws, registry)
        peers.append(peer)
        await peer.open()
        return peer

    try:
        base = await phase(pid, "Baseline", baseline)
        first = await login()
        await add_peer(first)
        await phase(pid, "Single client", single, peers)
        for i in range(4):
            await asyncio.sleep(2.1)  # Existing global PIN verification cadence.
            connection = await login()
            await add_peer(connection, max_queue=1 if i == 3 else 16)
        fifth_connection = connection
        await asyncio.sleep(2.1)
        await login(expected=409)
        print("PASS five simultaneous sessions; sixth PIN session refused (HTTP 409)")
        await phase(pid, "Five clients", endurance, peers)
        # One client stops consuming. Its small client receive queue applies
        # backpressure; this need not saturate the server TCP send buffer.
        paused = peers[-1]
        await paused.pause()
        await phase(pid, "One paused reader / four healthy", slow, peers[:-1])
        print(f"PASS healthy streams during paused reader; paused client state={paused.ws.state.name}")
        print("NOTE: paused reader test does not prove a saturated server send buffer")
        # A finite over-limit message on the already paused fifth client.
        # The four healthy sessions keep receiving; the same cookie must still
        # authorize Registry and a fresh State connection without a PIN.
        text = encode_message("state.unsubscribe", {"group": "test"}, stream_id=paused.stream)
        fragments = [text[:1]] + [""] * (MAX_FRAGMENTS - 2) + [text[1:]]
        async def exceed_fragments():
            try:
                await paused.ws.send(fragments)  # iterable adds final continuation
                while True:
                    await paused.ws.recv()
            except ConnectionClosed:
                pass
        await asyncio.wait_for(exceed_fragments(), 5)
        check(paused.ws.close_code == 1006, "Expected transport abort")
        await paused.close()
        peers.pop()
        for peer in peers:
            peer.healthy()
        check((await asyncio.to_thread(sessions[-1], "/api/v1/registry"))[0] == 200,
              "Transport closure revoked the session")
        await asyncio.sleep(.2)
        recovered = await add_peer(fifth_connection, max_queue=1)
        check(recovered.stream != paused.stream, "Transport recovery stream reused")
        print("PASS fragment limit isolates fifth socket; same session recovered without PIN")
        await phase(pid, "Five clients after transport recovery", 8, peers)
        for peer in peers:
            await peer.close()
        peers.clear()

        connect, cookie = first
        stream = None
        for i in range(cycles):
            async with connect(cookie=cookie) as ws:
                hello = decode_message(await asyncio.wait_for(ws.recv(), 5), allowed_types=STATE_SERVER_TYPES)
                check((hello["type"], hello["seq"]) == ("state.hello", 1)
                      and hello["stream_id"] != stream, "Reconnect Hello")
                stream = hello["stream_id"]
                if i == 0:
                    # One finite unfinished message; never flood fragments.
                    # Close the connection before the rest is sent, then
                    # subsequent reconnects verify admission is available.
                    started = asyncio.Event()
                    async def partial():
                        yield '{"version":'
                        started.set()
                        await asyncio.Future()
                    sender = asyncio.create_task(ws.send(partial()))
                    try:
                        await asyncio.wait_for(started.wait(), 3)
                        await ws.close()
                    finally:
                        sender.cancel()
                        await asyncio.gather(sender, return_exceptions=True)
            await asyncio.sleep(.2)
        print(f"PASS {cycles} sequential reconnect cycles, including one incomplete message disconnect")
        for http in sessions:
            check((await asyncio.to_thread(http, SESSION + "/logout", data={}))[0] == 200, "Logout failed")
            check((await asyncio.to_thread(http, "/api/v1/registry"))[0] == 401, "Registry after Logout")
        sessions.clear()
        post = await phase(pid, "Post-cleanup", recovery)
        print(f"Resource delta vs cold baseline: RSS={post[2]-base[2]:+d} KiB; "
              f"threads={post[3]-base[3]:+d}; FD={post[4]-base[4]:+d}")
        print("C03.05.03.02 OBSERVATION COMPLETE (evaluate resource/gap results before acceptance)")
    finally:
        for peer in peers:
            try:
                await peer.close()
            except Exception:
                print("WARNING: peer cleanup failed; stop isolated server")
        for http in sessions:
            try:
                await asyncio.to_thread(http, SESSION + "/logout", data={})
            except Exception:
                print("WARNING: session cleanup failed; stop isolated server")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True)
    parser.add_argument("--ca", required=True)
    parser.add_argument("--pid", required=True, type=int)
    args = parser.parse_args()
    if not valid_origin(args.origin):
        parser.error("Use private HTTPS IPv4 origin on port 8001")
    asyncio.run(run(args.origin, args.ca, getpass.getpass("Preview PIN: "), args.pid))


if __name__ == "__main__":
    main()
