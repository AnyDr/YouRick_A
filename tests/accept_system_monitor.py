"""Isolated real Pi Linux System Monitor -> native SDH -> Python consumer.

No deployed service, physical control, network switch, capture or archive writes.
The separate native processes use only a private disposable IPC directory.
"""
import argparse
from contextlib import contextmanager
import json
import math
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import time
from uuid import uuid4

import sdh_state_v1_pb2 as wire
from libraries.sdh.client import SnapshotClient

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = json.loads((ROOT / "contracts/data_registry.json").read_text())
REV = REGISTRY["registry_revision"]
IDS = {p["id"] for p in REGISTRY["parameters"]}
COMPUTING = {p["id"] for p in REGISTRY["parameters"] if p["owner"] == "system.computing"
             and not p["id"].startswith("system.storage.")}
STORAGE = {p["id"] for p in REGISTRY["parameters"] if p["id"].startswith("system.storage.")}
NETWORK = {"network.interfaces"}
PROFILE = {"network.profile"}
GROUPS = (COMPUTING, STORAGE, NETWORK, PROFILE)
MONITOR_IDS = set.union(*GROUPS)
PRODUCERS = ("system.monitor.computing", "system.monitor.storage", "system.monitor.network", "network.management.profile")


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def generations():
    return tuple(str(uuid4()) for _ in GROUPS)


@contextmanager
def child(binary, *args):
    process = subprocess.Popen([str(binary), *map(str, args)], text=True,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        yield process
    finally:
        if process.poll() is None:
            process.kill()  # isolated child only; never a deployed process
        process.communicate()


def stop_clean(process, marker):
    check(process.poll() is None, f"process stopped before requested shutdown: {marker}")
    process.terminate()
    out, err = process.communicate(timeout=5)
    check(process.returncode == 0 and marker in out, f"clean stop failed: {out} {err}")
    print(out.strip(), flush=True)


def expected_failure(process, marker=None):
    out, err = process.communicate(timeout=5)
    check(process.returncode != 0 and "SYSTEM_MONITOR_FAILED:" in err
          and (marker is None or marker in err), f"expected fail-closed exit: {out} {err}")
    print(err.strip(), flush=True)


def wait_bound(process, root):
    until = time.monotonic() + 5
    while not all((root / p).is_socket() for p in ("receiver.sock", "snapshot.sock", "state.sock")):
        check(process.poll() is None and time.monotonic() < until, "SDH bind failed")
        time.sleep(.01)


def check_removed(root):
    check(not any((root / p).exists() for p in ("receiver.sock", "snapshot.sock", "state.sock")),
          "SDH endpoint cleanup")


def record(state, name):
    return next(r for r in state.records if r.id == name)


def sequence(state, ids):
    records = [record(state, name) for name in ids]
    sequences = {r.producer_sequence for r in records}
    check(len(sequences) == 1, "partial group sequence")
    receipts = {(r.HasField("received_utc_ns"), r.received_utc_ns) for r in records}
    check(len(receipts) == 1, "partial group receipt")
    return next(iter(sequences))


def wait_state(client, predicate, *, seconds=8, process=None):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        if process is not None and process.poll() is not None:
            out, err = process.communicate()
            raise AssertionError(f"monitor exited unexpectedly: {out} {err}")
        state = client.poll(100)
        if predicate(state):
            return state
    raise AssertionError("snapshot convergence timeout")


def pyvalue(value):
    kind = value.WhichOneof("kind")
    if kind == "object":
        items = value.object.entries
        result = {item.key: pyvalue(item.value) for item in items}
        check(len(result) == len(items), "duplicate object key")
        return result
    if kind == "array":
        return [pyvalue(item) for item in value.array.items]
    if kind == "null_value":
        check(value.null_value, "invalid null")
        return None
    check(kind in ("boolean", "integer", "real", "text"), "invalid value kind")
    return getattr(value, kind)


def observed(state, name):
    r = record(state, name)
    check(r.validity == wire.VALID and r.HasField("value"), f"required observation unavailable: {name}")
    return pyvalue(r.value)


def assert_initial(state):
    check(state.version == 0 and len(state.records) == len(IDS)
          and all(r.validity == wire.UNINITIALIZED for r in state.records), "initial snapshot")


def assert_ownership(state, ids):
    check(len(MONITOR_IDS) == 16 and len(COMPUTING) == 11 and len(STORAGE) == 3, "test group scope")
    for group, generation, producer in zip(GROUPS, ids, PRODUCERS):
        check(sequence(state, group) > 0, "missing publication")
        for name in group:
            r = record(state, name)
            check(r.source == wire.LIVE and r.producer_generation == generation and r.producer == producer
                  and r.validity in (wire.VALID, wire.UNKNOWN, wire.INVALID, wire.UNAVAILABLE)
                  and r.HasField("received_utc_ns") and r.HasField("received_age_ms")
                  and not r.HasField("measurement_utc_ns") and not r.HasField("age_ms"),
                  f"ownership/time/validity: {name}")
            check(r.HasField("value") == (r.validity == wire.VALID), "absence semantics")
    for name in IDS - MONITOR_IDS:
        check(record(state, name).validity == wire.UNINITIALIZED, f"unexpected producer of {name}")


def real_values(state):
    model = Path("/proc/device-tree/model").read_text().strip().strip("\x00")
    check(observed(state, "system.identity.model") == model, "model differs from Linux")
    uptime = float(Path("/proc/uptime").read_text().split()[0])
    measured_uptime = observed(state, "system.uptime")
    check(0 <= uptime - measured_uptime <= 5, "unexpected uptime discrepancy")
    cpu = observed(state, "system.cpu.utilization")
    cores = observed(state, "system.cpu.cores")
    check(0 <= cpu <= 100 and isinstance(cores, dict) and cores
          and all(v is None or 0 <= v <= 100 for v in cores.values()), "invalid CPU values")
    kernel_cores = {line.split()[0] for line in Path("/proc/stat").read_text().splitlines()
                    if line.startswith("cpu") and line.split()[0][3:].isdigit()}
    check(set(cores) == kernel_cores, "per-core IDs differ from Linux")
    check(record(state, "system.cpu.utilization").provenance == wire.CALCULATED
          and record(state, "system.cpu.cores").provenance == wire.CALCULATED, "CPU provenance")
    load = observed(state, "system.cpu.load_average")
    check(set(load) == {"1m", "5m", "15m"} and all(math.isfinite(v) and v >= 0 for v in load.values()),
          "load average")
    meminfo = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        p = line.split()
        if len(p) == 3 and p[2] == "kB":
            meminfo[p[0]] = int(p[1]) * 1024
    mem_total = observed(state, "system.memory.total")
    mem_available = observed(state, "system.memory.available")
    swap_total = observed(state, "system.memory.swap.total")
    swap_free = observed(state, "system.memory.swap.free")
    check(mem_total == meminfo["MemTotal:"] and 0 <= mem_available <= mem_total
          and swap_total == meminfo["SwapTotal:"] and 0 <= swap_free <= swap_total, "memory values")
    st = os.statvfs("/")
    total, free, used = (observed(state, "system.storage." + k) for k in ("total", "free", "used"))
    check(total == st.f_blocks * st.f_frsize and 0 <= free <= total
          and 0 <= used <= total - free, "root filesystem capacity")
    interfaces = observed(state, "network.interfaces")["interfaces"]
    names = {p.name for p in Path("/sys/class/net").iterdir()} - {"lo"}
    check(len(interfaces) == len(names) and {i["name"] for i in interfaces} == names
          and all(set(i) == {"name", "state", "ipv4", "wireless"}
                  and isinstance(i["wireless"], bool) for i in interfaces), "Linux interface projection")
    optional = {}
    # Do not silently PASS an unavailable value if the matching kernel sensor
    # is readable. Dynamic numerical equality is not asserted across samples.
    sensor_specs = (
        ("system.cpu.temperature", Path("/sys/class/thermal"), "thermal_zone*",
         "type", {"cpu-thermal", "cpu_thermal", "x86_pkg_temp"}, "temp"),
        ("system.cooling.fan_speed", Path("/sys/class/hwmon"), "hwmon*",
         "name", {"pwmfan", "rpi_fan", "pwm_fan"}, "fan1_input"),
    )
    for name, directory, pattern, identity_file, identities, reading_file in sensor_specs:
        r = record(state, name)
        for node in sorted(directory.glob(pattern)):
            try:
                if (node / identity_file).read_text().strip() not in identities:
                    continue
                reading = int((node / reading_file).read_text().strip())
                if (name.endswith("temperature") and reading >= -273150
                        or name.endswith("fan_speed") and reading >= 0):
                    check(r.validity == wire.VALID, f"readable sensor not published: {name}")
                break
            except (OSError, ValueError):
                continue
        check(r.provenance == wire.MEASURED, "physical sensor provenance")
        if r.validity == wire.VALID:
            v = pyvalue(r.value)
            check(math.isfinite(v) and (name.endswith("temperature") or type(v) is int and v >= 0),
                  "invalid sensor value")
            optional[name] = v
        else:
            optional[name] = wire.Validity.Name(r.validity)
    print(json.dumps({"observations": {"model": model, "uptime_s": measured_uptime,
          "cpu_percent": cpu, "memory_total_bytes": mem_total, "root_total_bytes": total,
          "interfaces": sorted(names), **optional}}, ensure_ascii=False), flush=True)


def stale_unchanged(before, after, ids):
    for name in ids:
        old, new = record(before, name), record(after, name)
        check(old.producer_sequence == new.producer_sequence and old.received_utc_ns == new.received_utc_ns,
              "receipt renewed without producer")
        check(new.validity == (wire.STALE if old.validity == wire.VALID else old.validity)
              and new.value == old.value, "expiry changed observed value or invented signal loss")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe", type=Path, required=True)
    parser.add_argument("--monitor", type=Path, required=True)
    args = parser.parse_args()
    probe, monitor = args.probe.resolve(strict=True), args.monitor.resolve(strict=True)
    checks = []
    with TemporaryDirectory(prefix="sdh-system-") as directory:
        root = Path(directory).resolve()
        source = generations()
        with child(probe, "--isolated-bench", root, *source) as hub:
            wait_bound(hub, root)
            with SnapshotClient(root, REV, IDS) as consumer:
                initial = consumer.sync()
                assert_initial(initial)
                generation = initial.generation
                with child(monitor, "--isolated-bench", root, generation, *source) as producer:
                    first = wait_state(consumer, lambda s: all(sequence(s, g) >= 1 for g in GROUPS),
                                       process=producer)
                    assert_ownership(first, source)
                    checks.append("REAL_PRODUCER_GROUP_OWNERSHIP")
                    # Between computing/network ticks, storage must not be re-stamped.
                    fast = wait_state(consumer, lambda s: sequence(s, COMPUTING) >= 3
                                      and sequence(s, NETWORK) >= 3, process=producer)
                    check(sequence(fast, STORAGE) == 1, "storage incorrectly follows 1 s polling")
                    real_values(fast)
                    profile = observed(fast, "network.profile")
                    check(set(profile) == {"active","confirmed","phase","status_revision"} and
                          profile["phase"] == "STABLE" and profile["active"] == profile["confirmed"],
                          "expected confirmed root profile in preflight")
                    checks.append("ROOT_PROFILE_SDH_PUBLICATION")
                    checks.append("LINUX_VALUES_AND_INDEPENDENT_CADENCE")
                    second_disk = wait_state(consumer, lambda s: sequence(s, STORAGE) >= 2,
                                             process=producer)
                    check(sequence(second_disk, COMPUTING) > sequence(fast, COMPUTING)
                          and sequence(second_disk, NETWORK) > sequence(fast, NETWORK), "group cadence stalled")
                    stop_clean(producer, "SYSTEM_MONITOR_CLEAN_STOP")
                    final = consumer.sync()
                    # No more producers; independent SDH timer must expire 1 s
                    # data at 3 s while the 5 s group remains valid up to 15 s.
                    fast_stale = wait_state(consumer, lambda s: record(s, "system.uptime").validity == wire.STALE
                                            and record(s, "network.interfaces").validity == wire.STALE
                                            and record(s, "network.profile").validity == wire.STALE, seconds=5)
                    stale_unchanged(final, fast_stale, COMPUTING | NETWORK | PROFILE)
                    check(record(fast_stale, "system.storage.total").validity == wire.VALID,
                          "storage incorrectly expired with computing")
                    disk_stale = wait_state(consumer,
                                             lambda s: record(s, "system.storage.total").validity == wire.STALE,
                                             seconds=16)
                    stale_unchanged(final, disk_stale, STORAGE)
                    check(disk_stale.version > final.version, "expiry not published")
                    checks.append("PRODUCER_LOSS_INDEPENDENT_FRESHNESS")
            stop_clean(hub, "SDH_SYSTEM_CLEAN_STOP")
        check_removed(root)

        # An operational source must not silently adopt a replacement SDH
        # generation or blindly retry an uncertain publication.
        fresh_source = generations()
        with child(probe, "--isolated-bench", root, *fresh_source) as hub:
            wait_bound(hub, root)
            with SnapshotClient(root, REV, IDS) as consumer:
                new = consumer.sync()
                assert_initial(new)
                check(new.generation != generation, "SDH generation did not change")
                with child(monitor, "--isolated-bench", root, generation, *source) as old:
                    expected_failure(old, "STALE_GENERATION")
                assert_initial(consumer.sync())
                checks.append("STALE_GENERATION_NO_REPLAY")
                with child(monitor, "--isolated-bench", root, new.generation, *fresh_source) as producer:
                    wait_state(consumer, lambda s: all(sequence(s, g) >= 1 for g in GROUPS),
                               process=producer)
                    stop_clean(hub, "SDH_SYSTEM_CLEAN_STOP")
                    expected_failure(producer)
                    checks.append("SDH_LOSS_FAIL_CLOSED")
        check_removed(root)
    for result in checks:
        print(result, "PASS")
    print(json.dumps({"result": "SYSTEM_MONITOR_SDH_PASS", "checks": checks,
                      "linux_os_observations": True, "actuator_commands": False}, indent=2))


if __name__ == "__main__":
    main()
