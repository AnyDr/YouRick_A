"""TD-03 target-only acceptance. One controlled Monitor stop/start, five real
HTTPS/WSS peers, native SDH receipt correlation; no production code or hardware.
Root drives only fixed systemd actions; the PIN-bearing peer runs as the owner.
"""
import asyncio
from collections import Counter
from contextlib import AsyncExitStack
from datetime import datetime, timedelta, timezone
import fcntl
import getpass
import json
import math
import os
from pathlib import Path
import select
import signal
import ssl
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SAFETY = "system.safety.status"
ROLES = ("Inspector", "Developer", "Observer1", "Observer2", "Observer3")
CONTROLLERS = frozenset(("Inspector", "Developer"))
FRESH_MS = 3000
STABLE_NS = 4_500_000_000
MAX_EVENTS = 256
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def program_allowed(role):
    # Existing role policy: Program is not an Observer Data ID.
    require(role in ROLES, "Unknown acceptance peer")
    return role in CONTROLLERS


def receipt_key(ns):
    # Same lossless-to-microsecond projection as the installed SDH Web gateway.
    return (EPOCH + timedelta(microseconds=ns // 1000)).isoformat()


def safety_value(value):
    expected = {"health", "coverage", "reason", "current", "expected",
                "unknown_measurement_age", "physical_execution_allowed", "sch_ack"}
    require(isinstance(value, dict) and set(value) == expected
            and value["health"] == "UNKNOWN" and value["physical_execution_allowed"] is False
            and value["sch_ack"] is True and value["coverage"] in ("UNKNOWN", "PARTIAL", "CURRENT")
            and all(type(value[k]) is int for k in ("current", "expected", "unknown_measurement_age"))
            and 0 <= value["unknown_measurement_age"] <= value["current"] <= value["expected"]
            and value["expected"] > 0, "Invalid or non-restrictive Safety projection")
    coverage = ("CURRENT" if value["current"] == value["expected"] else
                "PARTIAL" if value["current"] else "UNKNOWN")
    require(value["coverage"] == coverage and value["reason"] ==
            ("HARDWARE_UNQUALIFIED" if coverage=="CURRENT" else "OBSERVATIONS_INCOMPLETE"),
            "Safety assessment/cause inconsistent with live SDH observations")
    return value


def native_sample(snapshot, generation, epoch, wire):
    require(snapshot.generation == generation, "SDH generation changed")
    records = [r for r in snapshot.records if r.id == SAFETY]
    require(len(records) == 1, "Missing/duplicated native Safety record")
    r = records[0]
    require(r.source == wire.LIVE and r.validity == wire.VALID and r.provenance == wire.CALCULATED
            and r.producer == "system.safety.monitor" and r.producer_generation == epoch
            and all(r.HasField(k) for k in ("producer_sequence", "received_utc_ns", "received_age_ms", "age_ms"))
            and r.producer_sequence > 0 and r.received_age_ms < FRESH_MS and r.age_ms < FRESH_MS,
            "Native Safety source/epoch/freshness mismatch")
    require(r.value.WhichOneof("kind") == "object", "Native Safety value is not object")
    value = {}
    for entry in r.value.object.entries:
        kind = entry.value.WhichOneof("kind")
        require(kind in ("text", "integer", "boolean") and entry.key not in value,
                "Invalid native Safety field")
        value[entry.key] = getattr(entry.value, kind)
    # SDH uses floor((publication_mono - receipt_mono)/1ms). Reconstruct the
    # conservative interval for that receipt with <1ms quantization error.
    upper = snapshot.publication_monotonic_ns - r.received_age_ms * 1_000_000
    require(upper > 1_000_000, "Invalid SDH receipt clock")
    return {"key": receipt_key(r.received_utc_ns), "seq": r.producer_sequence,
            "earliest_ns": upper - 999_999, "latest_ns": upper, "value": safety_value(value)}


def lost_observations(value):
    require(value["current"] > 0, "No live observation coverage to remove; abort before stop")
    return {**value, "coverage": "UNKNOWN", "reason": "OBSERVATIONS_INCOMPLETE",
            "current": 0, "unknown_measurement_age": 0}


def phase_result(events, phase, role):
    native = phase["native"]
    target = phase["target"]
    # The actual source transition, not a later equal-valued heartbeat.
    candidates = [e for e in events if e["kind"] == "state.delta" and
                  e["ns"] >= phase["start_ns"] and e["ns"] <= phase["end_ns"]
                  and e["record"]["value"] == native[target]["value"]]
    require(candidates and candidates[0]["record"]["received_time"] == target,
            f"{role}: first Safety delta not correlated with actual SDH change")
    first = candidates[0]
    require(first["ns"] >= native[target]["earliest_ns"], f"{role}: invalid receipt clock")
    latency = (first["ns"] - native[target]["earliest_ns"]) / 1e6
    require(latency < FRESH_MS, f"{role}: Safety delta already expired at receiver")
    stable = [e for e in events if first["ns"] < e["ns"] <= phase["end_ns"]
              and e["kind"] in ("state.delta", "state.event")]
    require(all(e["kind"] == "state.event" for e in stable),
            f"{role}: unexpected semantic delta during stable Safety window")
    require(len(stable) >= 3, f"{role}: insufficient independent Safety freshness events")
    for e in stable:
        key = e["record"]["received_time"]
        require(key in native and native[key]["value"] == native[target]["value"],
                f"{role}: freshness not correlated with genuine stable SDH receipt")
    seqs = [native[e["record"]["received_time"]]["seq"] for e in [first, *stable]]
    require(all(b > a for a, b in zip(seqs, seqs[1:])), f"{role}: repeated/old Safety evidence")
    edges = [first, *stable]
    gaps = [(b["ns"] - a["ns"]) / 1e6 for a, b in zip(edges, edges[1:])]
    # WSS age is as of projection; native receipt gives a monotonic upper bound
    # including transit/receiver scheduling, and through the stable window end.
    ages = [(b["ns"] - native[a["record"]["received_time"]]["earliest_ns"]) / 1e6
            for a, b in zip(edges, edges[1:])]
    ages.append((phase["end_ns"] - native[edges[-1]["record"]["received_time"]]["earliest_ns"]) / 1e6)
    require(max(ages) < FRESH_MS, f"{role}: Safety freshness deadline crossed")
    return {"role": role, "delta_ms_upper": round(latency, 3),
            "freshness_events": len(stable), "max_gap_ms": round(max(gaps), 3),
            "max_age_upper_ms": round(max(ages), 3)}


def verify_results(report, phases, initial):
    require(set(report) == set(ROLES), "Incomplete five-peer evidence")
    results = {}
    for name in ("loss", "recovery"):
        phase = phases[name]
        rows = []
        for role in ROLES:
            data = report[role]
            require(data["initial"] == initial, f"{role}: initial Safety mismatch")
            require(len(data["events"]) <= MAX_EVENTS and len(data["other"]) <= MAX_EVENTS,
                    "Unbounded peer evidence")
            traffic = Counter(group for stamp, group in data["other"]
                              if phase["start_ns"] <= stamp <= phase["end_ns"])
            # A retired Computing producer sends a changed loss record once,
            # not fabricated periodic data. Only controllers may see Program.
            require(traffic["computing"] >= (1 if name=="loss" else 2),
                    f"{role}: missing concurrent Computing traffic")
            if program_allowed(role):
                require(traffic["program"] >= 3, f"{role}: missing concurrent Program traffic")
            else:
                require(not any(group=="program" for _,group in data["other"]),
                        f"{role}: forbidden Program traffic")
            rows.append({**phase_result(data["events"], phase, role), "other_traffic": dict(traffic)})
        results[name] = rows
    samples = sorted(row["delta_ms_upper"] for rows in results.values() for row in rows)
    # With ten correlated observations this is descriptive, not statistical
    # qualification of a long-run p99 or a physical-safety latency.
    return {"samples": len(samples), "p99_ms_upper": samples[math.ceil(.99*len(samples))-1],
            "max_ms_upper": samples[-1], "within_proposed_100ms": samples[-1] <= 100,
            "source_transitions": {name:{k:phase["native"][phase["target"]][k]
                                         for k in ("key","seq","earliest_ns","latest_ns","value")}
                                   for name,phase in phases.items()},
            "phases": results}


async def peer_scenario(origin, ca, pins):
    from websockets.asyncio.client import connect
    from accept_media_https import Client, SESSION
    from accept_capture_wss import Wire, state_sync, drain
    from app.protocol import STATE_SERVER_TYPES, CONTROL_SERVER_TYPES

    context = ssl.create_default_context(cafile=ca)
    clients = {role: Client(origin, context) for role in ROLES}
    admitted = []
    data = {}
    tasks = []
    async def req(client, suffix, body):
        return await asyncio.to_thread(client.json, SESSION + suffix, post=body)

    async def login(role, path, body, expected):
        v = await req(clients[role], path, body)
        require(v["role"] == expected and v["hardware_dispatch"] is False,
                f"{role}: unexpected admission")
        if role not in admitted:
            admitted.append(role)

    async def open_wire(stack, client, channel):
        ws = await stack.enter_async_context(connect(origin.replace("https:", "wss:") + "/ws/v1/" + channel,
            ssl=context, origin=origin, additional_headers={"Cookie": client.cookie()},
            open_timeout=4, close_timeout=1, proxy=None))
        return Wire(ws, STATE_SERVER_TYPES if channel == "state" else CONTROL_SERVER_TYPES)

    def validate_full(r):
        require(r["id"] == SAFETY and r["source"] == "LIVE" and r["validity"] == "VALID"
                and r["producer"] == "system.safety.monitor" and r["provenance"] == "CALCULATED",
                "WSS Safety validity/source not retained")
        return safety_value(r["value"])

    def observe(role, message):
        stamp = time.monotonic_ns()
        body, kind = message["payload"], message["type"]
        group = body.get("group")
        if group == "safety":
            require(kind in ("state.delta", "state.event") and len(body["records"]) == 1,
                    f"{role}: unexpected Safety message")
            r = body["records"][0]
            if kind == "state.delta":
                validate_full(r)
            else:
                require(set(r) == {"id","measurement_time","received_time","publication_time","age_ms","received_age_ms"},
                        "Freshness event carries semantic payload")
            require(r["id"] == SAFETY and isinstance(r["received_time"], str)
                    and all(type(r[k]) is int and 0 <= r[k] < FRESH_MS for k in ("age_ms","received_age_ms")),
                    f"{role}: stale or fabricated Safety receipt")
            target = data[role]["events"]
            require(len(target) < MAX_EVENTS, "Safety evidence limit")
            target.append({"ns": stamp, "kind": kind, "record": r})
        elif group and kind in ("state.delta","state.event","state.snapshot"):
            require(group!="program" or program_allowed(role), f"{role}: forbidden Program traffic")
            target = data[role]["other"]
            require(len(target) < MAX_EVENTS, "Concurrent traffic evidence limit")
            target.append((stamp, group))

    async def pulse(control, held):
        lease = {k: held[k] for k in ("generation", "lease_id")}
        seq = 0
        while True:
            seq += 1
            reply = await control.exchange("control.heartbeat", {**lease,"sequence":seq}, "control.snapshot")
            require(reply["accepted"] and reply["owned"] and all(reply[k] == v for k,v in lease.items()),
                    "Inspector heartbeat/lease lost")
            await asyncio.sleep(.5)

    try:
        await login("Inspector","/login",{"pin":pins["inspector"]},"INSPECTOR")
        await login("Developer","/observe",{},"OBSERVER")
        await login("Developer","/developer",{"pin":pins["developer"]},"DEVELOPER")
        for role in ROLES[2:]:
            await login(role,"/observe",{},"OBSERVER")
        async with AsyncExitStack() as stack:
            try:
                states = {}
                for role, client in clients.items():
                    state = await open_wire(stack, client, "state")
                    try:
                        registry = (await asyncio.to_thread(client.json, "/api/v1/registry"))["payload"]
                        snaps = await state_sync(state, registry_groups=registry["groups"])
                    except AssertionError as error:
                        raise AssertionError(f"{role}: {error}") from error
                    samples = [r for s in snaps if s["group"] == "safety" for r in s["records"]]
                    require(len(samples) == 1, "Missing initial Safety snapshot")
                    data[role] = {"initial": validate_full(samples[0]), "events": [], "other": []}
                    states[role] = state
                    tasks.append(asyncio.create_task(drain(state, lambda m, role=role: observe(role,m))))
                # Owner heartbeat is actual SCH authority; no hardware command,
                # mode mutation, takeover or artificial Safety injection.
                ic = await open_wire(stack,clients["Inspector"],"control")
                await ic.hello("control.hello")
                held = await ic.exchange("control.bind",{"state_stream":states["Inspector"].stream},"control.snapshot")
                require(held["owned"] and held["owner_role"]=="INSPECTOR", "No Inspector lease")
                tasks.append(asyncio.create_task(pulse(ic,held)))
                dc = await open_wire(stack, clients["Developer"],"control")
                await dc.hello("control.hello")
                passive = await dc.exchange("control.bind",{"state_stream":states["Developer"].stream},"control.snapshot")
                require(not passive["owned"] and passive["owner_role"] == "INSPECTOR", "Developer took control")
                async def passive_watch():
                    while True:
                        m = await dc.receive()
                        require(m["type"] in ("control.update","control.liveness"), "Unexpected passive Control push")
                tasks.append(asyncio.create_task(passive_watch()))
                print("SAFETY_PEERS_READY",flush=True)
                loop = asyncio.get_running_loop()
                done = loop.create_future()
                def finish():
                    loop.remove_reader(sys.stdin.fileno())
                    if not done.done():
                        done.set_result(sys.stdin.readline())
                loop.add_reader(sys.stdin.fileno(),finish)
                try:
                    completed,_ = await asyncio.wait([done,*tasks],return_when=asyncio.FIRST_COMPLETED)
                    for task in completed:
                        if task is not done:
                            task.result()
                            raise RuntimeError("Peer task ended early")
                    require(done.result().strip()=="DONE","Missing parent completion")
                    for task in tasks:
                        if task.done():
                            task.result()
                finally:
                    loop.remove_reader(sys.stdin.fileno())
                    done.cancel()
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks,return_exceptions=True)
    finally:
        # Test sessions are normally explicitly released. Never reset Web or
        # any unrelated service merely to clean up failed login.
        for role in reversed(admitted):
            await req(clients[role],"/logout",{})
    print(json.dumps(data,separators=(",",":")),flush=True)


def peer_main():
    require(os.getuid()!=0 and len(sys.argv)==4,"Non-root peer invocation required")
    pins = json.loads(sys.stdin.readline())
    asyncio.run(asyncio.wait_for(peer_scenario(sys.argv[2],sys.argv[3],pins),110))


def run_phase(action, expected, client, sample, previous_seq, child, release):
    start = time.monotonic_ns()
    release.ctl("--no-block",action,release.MON)
    native = {}
    target = None
    stable_from = None
    deadline = start + 35_000_000_000
    desired = "inactive" if action=="stop" else "active"
    while time.monotonic_ns() < deadline:
        require(child.poll() is None, "Peer process exited during Monitor transition")
        snap = client.poll(timeout_ms=100)
        row = sample(snap)
        require(row["seq"] >= previous_seq,"Native Safety sequence regressed")
        previous_seq = row["seq"]
        if row["key"] in native:
            require(native[row["key"]]["seq"] == row["seq"], "Ambiguous SDH receipt")
        else:
            require(len(native) < MAX_EVENTS,"Native Safety evidence limit")
            native[row["key"]] = row
        now = time.monotonic_ns()
        if row["value"] == expected and row["earliest_ns"] >= start:
            if target is None:
                target,stable_from = row["key"],now
        elif target is not None:
            raise RuntimeError("Safety state changed again within proposed stable test window")
        if target is not None and now-stable_from >= STABLE_NS:
            state = release.properties(release.MON,"ActiveState","MainPID")
            if state["ActiveState"] == desired and (int(state["MainPID"]) > 0) == (action=="start"):
                return {"start_ns":start,"end_ns":now,"target":target,"native":native}, previous_seq
    raise RuntimeError("Monitor transition or stable Safety evidence deadline: "+action)


# TD-06/27: bounded diagnostic-only run against installed Registry 9 (Core groups only).
CADENCE_SECONDS = 60
IDLE_SECONDS = 15
PERIODIC = {"computing": 1000, "storage": 5000}
EVENT_GROUPS = frozenset(("identity", "safety", "storage_capacity", "network", "network_profile", "program"))
SEMANTIC_KEYS = ("id", "value", "validity", "source", "producer", "provenance")
RECEIPT_KEYS = {"id", "measurement_time", "received_time", "publication_time", "age_ms", "received_age_ms"}


def percentile(values):
    if not values:
        return None
    return round(sorted(values)[math.ceil(.99*len(values))-1], 3)


class CadenceTrace:
    def __init__(self, role, registry):
        self.role, self.generation = role, registry["preview_generation"]
        require(registry["registry"]["registry_revision"] == 9, "Unexpected Registry revision")
        all_specs = {g["id"]:g for g in registry["groups"]}
        additional = {"vision", "storage_service", "storage_service_capacity"}
        self.specs = {g: spec for g, spec in all_specs.items() if g not in additional}
        self.additional = additional
        expected = set(PERIODIC) | EVENT_GROUPS
        if not program_allowed(role):
            expected.remove("program")
        require(set(self.specs)==expected and set(all_specs)==expected | additional and len(all_specs)==len(registry["groups"]),
                f"{role}: unexpected group scope")
        self.limits = {p["id"]:p["freshness_limit_ms"] for p in registry["registry"]["parameters"]}
        self.ids = {i for g in self.specs.values() for i in g["data_ids"]}
        require(len(self.ids)==(18 if program_allowed(role) else 17)
                and all(registry["assignments"][i]=="LIVE" for i in self.ids),
                f"{role}: unexpected LIVE scope")
        for group,g in self.specs.items():
            require(g["mode"]==("PERIODIC" if group in PERIODIC else "ON_CHANGE")
                    and g["interval_ms"]==PERIODIC.get(group)
                    and all(type(self.limits[i]) is int and self.limits[i]>0 for i in g["data_ids"]),
                    f"{role}: unexpected {group} cadence")
        self.current, self.receipts, self.last, self.seq = {}, {}, {}, {}
        self.reset()

    def reset(self):
        self.start = time.monotonic_ns()
        self.offset = time.time_ns()-self.start
        self.rows = {g:[] for g in self.specs}
        self.gaps = {i:[] for i in self.ids}
        self.unknown = set()
        self.nonvalid = set()
        self.duplicates = Counter()
        self.stale_age = set()

    def observe(self, message):
        kind, p = message["type"], message["payload"]
        if kind=="state.heartbeat":
            return
        group = p.get("group")
        # TD-06 measures unchanged Core sources, not optional new peripherals.
        # R03.C7 qualifies their independent liveness and delivery.
        if group in self.additional:
            require(p["registry_revision"] == 9 and p["preview_generation"] == self.generation,
                    f"{self.role}: unexpected peripheral registry/generation")
            return
        require(group in self.specs and kind in ("state.snapshot","state.delta","state.event")
                and p["registry_revision"]==9 and p["preview_generation"]==self.generation,
                f"{self.role}: unexpected group/generation {group}")
        require(type(p["sample_sequence"]) is int and p["sample_sequence"]>self.seq.get(group,0),
                f"{self.role}/{group}: non-increasing sample sequence")
        self.seq[group] = p["sample_sequence"]
        records = p["records"]
        require([r["id"] for r in records]==self.specs[group]["data_ids"], f"{self.role}/{group}: membership")
        now, wall = time.monotonic_ns(), time.time_ns()
        if kind=="state.snapshot":
            require(group not in self.current, f"{self.role}/{group}: unexpected resnapshot")
        if kind=="state.event":
            require(group in EVENT_GROUPS and group in self.current and p["event"]=="SOURCE_FRESHNESS"
                    and all(set(r)==RECEIPT_KEYS for r in records), f"{self.role}/{group}: invalid freshness event")
        else:
            semantic = [{k:r[k] for k in SEMANTIC_KEYS} for r in records]
            if kind=="state.delta" and group in EVENT_GROUPS and self.current.get(group)==semantic:
                self.duplicates[group] += 1
            self.current[group] = semantic
            for r in records:
                require(r["source"]=="LIVE" and r["producer"] and r["provenance"]!="FIXTURE",
                        f"{self.role}/{group}: non-LIVE source")
                if r["id"]==SAFETY:
                    safety_value(r["value"])
                if r["id"]=="robot.program.status":
                    require(r["value"]["program"]=="IDLE" and r["value"]["physical_execution_allowed"] is False,
                            "Program not IDLE/restricted")
                if r["id"]=="network.profile":
                    require(r["value"]["phase"]=="STABLE" and r["value"]["active"]==r["value"]["confirmed"],
                            "Network not stable")
        changed = False
        arrival_ages = []
        for r, semantic in zip(records,self.current[group]):
            i = r["id"]
            receipt = r["received_time"]
            measure, age = r["measurement_time"], r["age_ms"]
            # UTC metadata and same-host monotonic measurement age are independent
            # optional SDH fields. SSM/Logic intentionally publish monotonic time only.
            require(measure is None or isinstance(measure,str), f"{self.role}/{i}: invalid measurement UTC")
            require(age is None or (type(age) is int and age>=0), f"{self.role}/{i}: invalid measurement age")
            if age is None:
                self.unknown.add(i)
            if semantic["validity"]!="VALID":
                self.nonvalid.add(i)
            if receipt is None:
                require(semantic["validity"]!="VALID", f"{self.role}/{i}: missing LIVE receipt")
                continue
            require(isinstance(receipt,str) and type(r["received_age_ms"]) is int
                    and r["received_age_ms"]>=0, f"{self.role}/{i}: invalid receipt age")
            effective_age = r["received_age_ms"] if age is None else age
            require(type(effective_age) is int and effective_age>=0,f"{self.role}/{i}: invalid effective age")
            if effective_age>=self.limits[i]:
                self.stale_age.add(i)
            old = self.receipts.get(i)
            # Same receipt cannot extend freshness. Report gaps between genuine new receipts.
            if old != receipt:
                require(old is None or datetime.fromisoformat(receipt)>datetime.fromisoformat(old),
                        f"{self.role}/{i}: regressed receipt")
                if i in self.last:
                    self.gaps[i].append((now-self.last[i])/1e6)
                self.last[i] = now
                self.receipts[i] = receipt
                changed = True
            origin = datetime.fromisoformat(receipt)-EPOCH
            receipt_ns = (origin.days*86400+origin.seconds)*1_000_000_000+origin.microseconds*1000
            arrival_ages.append((wall-receipt_ns)/1e6)
        if kind=="state.event":
            require(changed, f"{self.role}/{group}: no new receipt in freshness event")
        require(len(self.rows[group])<1024, "Cadence evidence bound")
        self.rows[group].append((now,kind,max(arrival_ages,default=0)))

    def report(self):
        end = time.monotonic_ns()
        duration = (end-self.start)/1e9
        clock_step = abs(time.time_ns()-end-self.offset)/1e6
        reports, review = {}, []
        for group,spec in self.specs.items():
            rows = self.rows[group]
            times = [r[0] for r in rows]
            gaps = [(b-a)/1e6 for a,b in zip(times,times[1:])]
            interval = spec["interval_ms"]
            counts = Counter(r[1] for r in rows)
            limits = [self.limits[i] for i in spec["data_ids"]]
            max_gap = max(((b-a)/1e6 for a,b in zip([self.start,*times],[*times,end])), default=0)
            ages = [r[2] for r in rows]
            receipt_gap = max((max([*self.gaps[i],(end-self.last.get(i,self.start))/1e6])
                               for i in spec["data_ids"]),default=0)
            if not rows or max_gap>=min(limits) or receipt_gap>=min(limits) or self.duplicates[group]:
                review.append(group)
            if interval is not None and (counts["state.delta"] < max(1,math.floor(duration*1000/interval)-2)
                                         or counts["state.event"]):
                review.append(group)
            if clock_step<=10 and ages and (min(ages)<-2 or max(ages)>=min(limits)):
                review.append(group)
            reports[group]={"interval_ms":interval,"deltas":counts["state.delta"],"freshness":counts["state.event"],
                "gap_samples":len(gaps),"gap_p99_ms":percentile(gaps),"gap_max_ms":round(max_gap,3),
                "jitter_p99_ms":percentile([abs(g-interval) for g in gaps]) if interval else None,
                "receipt_gap_max_ms":round(receipt_gap,3),"receipt_to_client_p99_ms":percentile(ages) if clock_step<=10 else None,
                "receipt_to_client_max_ms":round(max(ages),3) if ages and clock_step<=10 else None,
                "duplicate_semantic_deltas":self.duplicates[group]}
        if self.nonvalid:
            review.append("nonvalid_source")
        if self.stale_age:
            review.append("stale_source_age")
        if clock_step>10:
            review.append("wall_clock_step")
        return {"duration_s":round(duration,3),"clock_offset_change_ms":round(clock_step,3),
                "unknown_measurement_age_ids":sorted(self.unknown),"nonvalid_ids":sorted(self.nonvalid),
                "stale_age_ids":sorted(self.stale_age),"review":sorted(set(review)),"groups":reports}


async def cadence_peer(origin, ca, pins):
    from websockets.asyncio.client import connect
    from accept_media_https import Client, SESSION
    from accept_capture_wss import Wire, state_sync, drain
    from app.protocol import STATE_SERVER_TYPES, CONTROL_SERVER_TYPES

    context = ssl.create_default_context(cafile=ca)
    clients = {role:Client(origin,context) for role in ROLES}
    admitted, tasks, traces, states = [], [], {}, {}
    async def req(role, suffix, body):
        return await asyncio.to_thread(clients[role].json,SESSION+suffix,post=body)

    async def login(role, path, body, expected):
        v = await req(role,path,body)
        if role not in admitted:
            admitted.append(role)
        require(v["role"]==expected and v["hardware_dispatch"] is False,f"{role}: unexpected admission")

    async def open_wire(stack,role,channel):
        ws = await stack.enter_async_context(connect(origin.replace("https:","wss:")+"/ws/v1/"+channel,
             ssl=context,origin=origin,additional_headers={"Cookie":clients[role].cookie()},
             open_timeout=4,close_timeout=1,proxy=None))
        return Wire(ws,STATE_SERVER_TYPES if channel=="state" else CONTROL_SERVER_TYPES)

    async def bind_state(stack,role):
        registry = (await asyncio.to_thread(clients[role].json,"/api/v1/registry"))["payload"]
        trace = traces[role] = CadenceTrace(role,registry)
        state = states[role] = await open_wire(stack,role,"state")
        await state_sync(state,registry_groups=registry["groups"],on_message=trace.observe)
        tasks.append(asyncio.create_task(drain(state,trace.observe)))

    async def pulse(control,held):
        lease = {k:held[k] for k in ("generation","lease_id")}
        seq=0
        while True:
            seq+=1
            r=await control.exchange("control.heartbeat",{**lease,"sequence":seq},"control.snapshot")
            require(r["accepted"] and r["owned"] and all(r[k]==v for k,v in lease.items()),"Owner lease lost")
            await asyncio.sleep(.5)

    async def passive_watch(control):
        while True:
            m=await control.receive()
            require(m["type"] in ("control.update","control.liveness"),"Unexpected passive Control push")

    async def phase(name):
        for trace in traces.values():
            trace.reset()
        print(name+"_START",flush=True)
        timer=asyncio.create_task(asyncio.sleep(CADENCE_SECONDS))
        try:
            done,_=await asyncio.wait([timer,*tasks],return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                if task is not timer:
                    task.result()
                    raise RuntimeError("Cadence peer ended early")
            report={role:trace.report() for role,trace in traces.items()}
            print(name+"_END "+json.dumps(report,separators=(",",":")),flush=True)
        finally:
            timer.cancel()
            await asyncio.gather(timer,return_exceptions=True)

    try:
        async with AsyncExitStack() as stack:
            try:
                await login("Inspector","/login",{"pin":pins["inspector"]},"INSPECTOR")
                await bind_state(stack,"Inspector")
                ic=await open_wire(stack,"Inspector","control")
                await ic.hello("control.hello")
                held=await ic.exchange("control.bind",{"state_stream":states["Inspector"].stream},"control.snapshot")
                require(held["owned"] and held["owner_role"]=="INSPECTOR","No Inspector lease")
                tasks.append(asyncio.create_task(pulse(ic,held)))
                await phase("ONE")
                await login("Developer","/observe",{},"OBSERVER")
                await login("Developer","/developer",{"pin":pins["developer"]},"DEVELOPER")
                await bind_state(stack,"Developer")
                for role in ROLES[2:]:
                    await login(role,"/observe",{},"OBSERVER")
                    await bind_state(stack,role)
                dc=await open_wire(stack,"Developer","control")
                await dc.hello("control.hello")
                passive=await dc.exchange("control.bind",{"state_stream":states["Developer"].stream},"control.snapshot")
                require(not passive["owned"] and passive["owner_role"]=="INSPECTOR","Developer took control")
                tasks.append(asyncio.create_task(passive_watch(dc)))
                await phase("FIVE")
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks,return_exceptions=True)
    finally:
        for role in reversed(admitted):
            await req(role,"/logout",{})


def resource_sample(states):
    values = {}
    for unit,state in states.items():
        pid=int(state["MainPID"])
        proc=Path(f"/proc/{pid}")
        stat=(proc/"stat").read_text().rsplit(")",1)[1].split()
        status=dict(line.split(":",1) for line in (proc/"status").read_text().splitlines() if ":" in line)
        values[unit]={"pid":pid,"start":int(stat[19]),"cpu":int(stat[11])+int(stat[12]),
                      "rss":int(status["VmRSS"].split()[0]),"hwm":int(status["VmHWM"].split()[0]),
                      "threads":int(status["Threads"].split()[0]),
                      "switches":int(status["voluntary_ctxt_switches"])+int(status["nonvoluntary_ctxt_switches"])}
    return time.monotonic(),values


def resource_report(before,after):
    duration=after[0]-before[0]
    require(duration>0,"Invalid resource window")
    result={}
    for unit,a in before[1].items():
        b=after[1][unit]
        require(a["pid"]==b["pid"] and a["start"]==b["start"] and b["cpu"]>=a["cpu"]
                and b["switches"]>=a["switches"],f"{unit}: process identity/counter changed")
        result[unit]={"cpu_percent_one_core":round(100*(b["cpu"]-a["cpu"])/os.sysconf("SC_CLK_TCK")/duration,3),
                      "rss_start_kib":a["rss"],"rss_end_kib":b["rss"],"lifetime_peak_rss_kib":b["hwm"],
                      "threads_start":a["threads"],"threads_end":b["threads"],
                      "main_thread_context_switches_s":round((b["switches"]-a["switches"])/duration,3)}
    return {"duration_s":round(duration,3),"services":result}


def cadence_run(web_python,uid,gid,env,origin,ca,pins,states,release,before,ids,entries,installed,client,wire):
    def native_ages():
        snapshot=client.sync()
        require(snapshot.generation==ids["monitor"]["generation"],"Native SDH generation changed")
        rows=[r for r in snapshot.records if r.source==wire.LIVE and not r.id.startswith(("camera.", "storage.service."))]
        require(len(rows)==18, "Unexpected native LIVE coverage")
        return {"unknown_measurement_age_ids":sorted(r.id for r in rows if not r.HasField("age_ms")),
                "unknown_measurement_time_ids":sorted(r.id for r in rows if not r.HasField("measurement_utc_ns")),
                "nonvalid_ids":sorted(r.id for r in rows if r.validity!=wire.VALID)}
    ages_before=native_ages()
    print("TD06_IDLE_BASELINE_BEGIN",flush=True)
    first=resource_sample(states)
    time.sleep(IDLE_SECONDS)
    resources={"idle":resource_report(first,resource_sample(states))}
    print("TD06_IDLE_BASELINE_END",flush=True)
    child=subprocess.Popen([str(web_python),"-B",str(Path(__file__).resolve()),"--cadence-peer",origin,str(ca)],
        cwd=ROOT,user=uid,group=gid,extra_groups=[],env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,bufsize=0)
    reports={}
    def line(timeout):
        ready,_,_=select.select([child.stdout],[],[],timeout)
        require(ready,"Cadence peer readiness/measurement deadline")
        raw=child.stdout.readline(65537)
        require(raw and len(raw)<=65536 and raw.endswith(b"\n"),"Cadence peer ended or exceeded report bound")
        return raw.decode().strip()
    try:
        child.stdin.write((json.dumps(pins)+"\n").encode())
        child.stdin.close()
        for phase in ("ONE","FIVE"):
            require(line(40)==phase+"_START",f"{phase}: peer not ready")
            start=resource_sample(states)
            print("TD06_"+phase+"_MEASUREMENT_BEGIN",flush=True)
            result=line(CADENCE_SECONDS+12)
            require(result.startswith(phase+"_END "),f"{phase}: missing measurement result")
            resources[phase.lower()]=resource_report(start,resource_sample(states))
            reports[phase.lower()]=json.loads(result.split(" ",1)[1])
            require(set(reports[phase.lower()])==({"Inspector"} if phase=="ONE" else set(ROLES)), "Peer count mismatch")
            print("TD06_"+phase+"_MEASUREMENT_END",flush=True)
        require(child.wait(timeout=25)==0,"Cadence peer cleanup failed")
    finally:
        if child.poll() is None:
            child.send_signal(signal.SIGINT)
            try:
                child.wait(timeout=15)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
    release.idle_network()
    require(release.operational()==ids and release.preserved()==before and release.observe(entries)==installed
            and all(s==release.properties(u,"ActiveState","MainPID","DropInPaths") for u,s in states.items()),
            "Operational baseline changed during measurement")
    ages_after=native_ages()
    review={phase:{role:r["review"] for role,r in peers.items() if r["review"]} for phase,peers in reports.items()}
    print(json.dumps({"result":"TD06_STATE_CADENCE_REVIEW" if any(review.values()) else "TD06_STATE_CADENCE_PASS",
        "scope":"short descriptive cadence and resource baseline; no restart, no hardware command, no clock qualification",
        "boot_id":Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
        "review":review,"phases":reports,"resources":resources,"unchanged_installed_inventory":True,
        "native_measurement_age":{"before":ages_before,"after":ages_after},
        "physical_execution_enabled":False},separators=(",",":")),flush=True)


def main():
    cadence = len(sys.argv)==3 and sys.argv[2]=="--cadence"
    require(os.getresuid()==(0,0,0) and (len(sys.argv)==2 or cadence),
            "sudo /usr/bin/python3 -B accept_safety_delivery.py WEB_PYTHON [--cadence]")
    uid,gid = int(os.environ["SUDO_UID"]),int(os.environ["SUDO_GID"])
    require(uid>0 and gid>0,"Original nonroot developer required")
    web_python = Path(sys.argv[1])
    require(web_python.is_absolute() and web_python.is_file() and os.access(web_python,os.X_OK),
            "Explicit Web runtime Python required")

    sys.path.insert(0,str(ROOT/"deployment/core"))
    import update_control_delivery as release
    from common import endpoint_env
    from runtime import Endpoint,CREDENTIALS
    sys.path[:0] = [str(release.CORE),str(release.CORE/"generated")]
    from core_runtime import Runtime, Identities
    import sdh_state_v1_pb2 as wire

    release.preflight()
    release.idle_network()
    require(not any(os.path.lexists(p) for p in (release.MARK,*release.PRIOR_MARKS)),
            "Incomplete maintenance; do not test")
    before = release.preserved()
    ids = release.operational()
    states = {u:release.properties(u,"ActiveState","MainPID","DropInPaths") for u in release.ALL}
    require(all(s["ActiveState"]=="active" and int(s["MainPID"])>0 and not s["DropInPaths"]
                for s in states.values()),"Unexpected service layout")
    entries = {p:(None,mode) for p,mode in ((release.NATIVE,0o755),(release.RUNTIME,0o644),
        (release.CLIENT,0o644),(release.BINDING,0o644),(release.APP,None),(release.DIST,None))}
    for p,sha in release.NEW_SOURCE.items():
        release.match(p,sha)
    installed = release.observe(entries)
    require(installed[str(release.APP)]==release.NEW_APP,"Unexpected Web source inventory")
    release.bundle(release.DIST,"index-CQOP75WJ.js")
    release.notice_socket()
    if not cadence:
        print("TD03_INSTALLED_INVENTORY",json.dumps({"release":installed,"preserved":before,"identities":ids}),flush=True)
    core = Runtime(Identities.load())
    require(core.revision == 8,"Unexpected Data Registry")
    def sample(snapshot):
        return native_sample(snapshot,ids["monitor"]["generation"],ids["ssm"]["epoch"],wire)

    pins = {k:getpass.getpass(label+" PIN: ") for k,label in (("inspector","Inspector"),("developer","Developer"))}
    require(all(len(v)==6 and v.isascii() and v.isdecimal() for v in pins.values()),"Invalid PIN format")
    origin = Endpoint.parse(endpoint_env(release.ENV.read_text())).origin
    def interrupted(*_):
        raise KeyboardInterrupt
    sigterm = signal.signal(signal.SIGTERM,interrupted)
    try:
        with (release.JOURNAL/"lock").open("a") as lock, tempfile.TemporaryDirectory(prefix="yorik-td03-") as work:
            fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
            release.idle_network()
            with core.snapshot_client() as client:
                folder = Path(work)
                os.chown(folder,uid,gid)
                ca = folder/"ca.pem"
                ca.write_bytes((CREDENTIALS/"ca.pem").read_bytes())
                os.chown(ca,uid,gid)
                ca.chmod(0o600)
                env = {"PATH":"/usr/bin:/bin","PYTHONPATH":":".join(map(str,
                    (ROOT,ROOT/"web/backend",ROOT/"web/tests",ROOT/"tests")))}
                if cadence:
                    cadence_run(web_python,uid,gid,env,origin,ca,pins,states,release,before,ids,entries,installed,client,wire)
                    return
                child = subprocess.Popen([str(web_python),"-B",str(Path(__file__).resolve()),
                    "--peer",origin,str(ca)],cwd=ROOT,user=uid,group=gid,extra_groups=[],
                    env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
                attempted_stop = False
                recovery_done = False
                try:
                    child.stdin.write(json.dumps(pins)+"\n")
                    child.stdin.flush()
                    del pins
                    ready,_,_ = select.select([child.stdout],[],[],25)
                    require(ready and child.stdout.readline().strip()=="SAFETY_PEERS_READY",
                            "Five peers not ready; Monitor untouched")
                    # PIN entry and peer sync may take time. Revalidate all
                    # authority fences immediately before the only fault action.
                    release.idle_network()
                    require(release.operational()==ids and release.preserved()==before
                            and release.observe(entries)==installed and
                            all(s==release.properties(u,"ActiveState","MainPID","DropInPaths")
                                for u,s in states.items()), "Operational baseline changed before stop")
                    initial = sample(client.sync())
                    lost = lost_observations(initial["value"])
                    print("TD03_CONTROLLED_MONITOR_STOP",flush=True)
                    attempted_stop = True
                    loss,seq = run_phase("stop",lost,client,sample,initial["seq"],child,release)
                    print("TD03_CONTROLLED_MONITOR_START",flush=True)
                    recovery,_ = run_phase("start",initial["value"],client,sample,seq,child,release)
                    recovery_done = True
                    out,_ = child.communicate(input="DONE\n",timeout=25)
                    require(child.returncode==0,"Five-peer scenario failed")
                    report = json.loads(out)
                    result = verify_results(report,{"loss":loss,"recovery":recovery},initial["value"])
                finally:
                    # Restore the only deliberately stopped unit even on peer,
                    # timing or assertion failure. Do not retry an unsafe action.
                    try:
                        if attempted_stop and not recovery_done:
                            release.ctl("start",release.MON)
                            print("TD03_MONITOR_RESTORED_AFTER_FAILURE",flush=True)
                    finally:
                        if child.poll() is None:
                            try:
                                child.communicate(input="ABORT\n",timeout=8)
                            except (OSError,ValueError,subprocess.TimeoutExpired):
                                child.terminate()
                                try:
                                    child.wait(timeout=5)
                                except subprocess.TimeoutExpired:
                                    child.kill()
                                    child.wait()
                # Verify fresh Monitor epochs; no other authority is retired.
                after = release.preserved()
                end_ids = release.operational()
                require(before["files"] == after["files"] and release.observe(entries)==installed,
                        "Installed artifact or Network journal changed")
                require(all(s==release.properties(u,"ActiveState","MainPID","DropInPaths")
                            for u,s in states.items() if u!=release.MON),"Unrelated service changed")
                require(all(v==end_ids[k] for k,v in ids.items() if k!="monitor"),
                        "Unrelated authority generation changed")
                old,new = ids["monitor"],end_ids["monitor"]
                require(old["generation"]==new["generation"] and old["epochs"].keys()==new["epochs"].keys()
                        and all(old["epochs"][k]!=new["epochs"][k] for k in old["epochs"]),
                        "Monitor did not recover fresh epochs in same SDH")
                require(all(before["units"][k]==after["units"][k] for k in before["units"] if k!=release.MON),
                        "Network/SDH dependencies changed")
                release.idle_network()
                print(json.dumps({"result":("TD03_SAFETY_WSS_ACCEPTANCE_PASS" if result["within_proposed_100ms"]
                    else "TD03_SAFETY_WSS_TIMING_REVIEW"),
                    "initial_coverage":initial["value"],"loss_coverage":lost,
                    "monitor_recovered":True,"measurements":result,
                    "boot_id":Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
                    "hardware_commands":False,"physical_execution_enabled":False}),flush=True)
    finally:
        signal.signal(signal.SIGTERM,sigterm)


if __name__=="__main__":
    if len(sys.argv)>1 and sys.argv[1]=="--peer":
        peer_main()
    elif len(sys.argv)>1 and sys.argv[1]=="--cadence-peer":
        require(os.getuid()!=0 and len(sys.argv)==4,"Non-root cadence peer invocation required")
        pins=json.loads(sys.stdin.readline())
        asyncio.run(asyncio.wait_for(cadence_peer(sys.argv[2],sys.argv[3],pins),230))
    else:
        main()
