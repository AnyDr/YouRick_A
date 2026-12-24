"""V05.B.4: isolated Storage Service benchmark; never opens a camera.

Default mode requires a direct NVMe ext4 mount and retains its generated test
directory. --smoke is small, non-target validation, not NVMe qualification.
"""

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import resource
import shutil
import stat
import statistics
import subprocess
import sys
import tempfile
import time

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from storage.catalogue import Catalogue, DEFAULT_RESERVE
from storage.publication import Publication
from storage.recovery import Recovery

MIB = 1024**2
GIB = 1024**3
CAP_BYTES = 4 * GIB
META_BYTES = 4096
FRAME_COUNTS = (1, 4, 8)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def command(*args, cwd=None):
    try:
        # Keep available output such as systemctl's inactive state.
        result = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=5)
        return result.stdout.strip() or None
    except (OSError, subprocess.TimeoutExpired):
        return None


def mount_info(parent):
    raw = command("findmnt", "--json", "--target", str(parent),
                  "--output", "SOURCE,FSTYPE,TARGET")
    require(raw is not None, "cannot identify target filesystem")
    filesystems = json.loads(raw)["filesystems"]
    require(len(filesystems) == 1, "ambiguous target filesystem")
    return filesystems[0]


def verify_mount(parent, smoke):
    mount = mount_info(parent)
    if not smoke:
        source = mount["source"]
        require(mount["fstype"] == "ext4" and
                re.fullmatch(r"/dev/nvme\d+n\d+(p\d+)?", source) is not None,
                "target is not a direct NVMe ext4 mount; benchmark refused")
        device = os.stat(source)
        require(stat.S_ISBLK(device.st_mode) and device.st_rdev == parent.stat().st_dev,
                "NVMe source and target filesystem identity differ")
    return mount


def cpu_ticks():
    try:
        fields = Path("/proc/stat").read_text().splitlines()[0].split()
        if fields[0] == "cpu" and len(fields) >= 9:
            ticks = [int(x) for x in fields[1:9]]
            return sum(ticks), ticks[3], ticks[4]
    except (OSError, ValueError, IndexError):
        pass
    return None


def system_cpu(before, after):
    if before is None or after is None:
        return None
    total, idle, wait = (a - b for b, a in zip(before, after))
    if total <= 0 or min(idle, wait) < 0 or idle + wait > total:
        return None
    return {"busy_pct": round(100 * (total - idle - wait) / total, 2),
            "iowait_pct": round(100 * wait / total, 2)}


def mem_available_kib():
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1])
    except (OSError, ValueError, IndexError):
        pass
    return None


def snapshot(root):
    usage = shutil.disk_usage(root)
    return {
        "free_bytes": usage.free,
        "mem_available_kib": mem_available_kib(),
        "process_peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "temperature": command("vcgencmd", "measure_temp"),
        "throttled": command("vcgencmd", "get_throttled"),
        "web_service": command("systemctl", "is-active", "yorik-web.service"),
        "cpu_ticks": cpu_ticks(),
    }


def elapsed(start):
    return (time.perf_counter_ns() - start) / 1e6


def scan(cat):
    with Recovery(cat) as recovery:
        records = read_bytes = 0
        while True:
            result = recovery.step()
            records += result["records"]
            read_bytes += result["read_bytes"]
            if result["done"]:
                require(result["complete"], "recovery scan incomplete")
                return {**result, "records": records, "read_bytes": read_bytes}


def synthetic_metadata(frame_id):
    prefix = json.dumps({"synthetic": True, "frame_id": frame_id, "padding": ""})
    # Padding is outside the JSON document, legal JSON whitespace.
    require(len(prefix) <= META_BYTES, "metadata fixture too large")
    return prefix.encode("ascii").ljust(META_BYTES, b" ")


def register(cat, operation_id, frame_id, data, extension, digest):
    row = cat.register_media(operation_id, kind="WORKING", extension=extension,
                             expected_bytes=len(data), sha256=digest, frame_id=frame_id)
    cat.append_metadata(row["id"], {"synthetic": True, "telemetry": None}, expected_revision=0)
    return row


def benchmark_operation(cat, pub, count, repetition, size):
    payload_bytes = count * (size + META_BYTES)
    op_start = time.perf_counter_ns()
    cpu_start = time.process_time_ns()
    system_start = cpu_ticks()
    start = time.perf_counter_ns()
    op = cat.admit(f"bench-{count}-{repetition}", "nvme-bench",
                   {"synthetic": True, "frames": count}, payload_bytes)
    admission_ms = elapsed(start)
    require(op["created"], "unexpected duplicate admission")

    prep_ms = register_ms = publish_ms = 0.0
    rows = []
    for _ in range(count):
        start = time.perf_counter_ns()
        data = os.urandom(size)
        digest = hashlib.sha256(data).hexdigest()
        prep_ms += elapsed(start)
        start = time.perf_counter_ns()
        frame = cat.register_frame(op["id"], "BENCH", {"synthetic": True, "sensor_time": None})
        row = register(cat, op["id"], frame, data, "bin", digest)
        register_ms += elapsed(start)
        start = time.perf_counter_ns()
        pub.publish(row["id"], io.BytesIO(data))
        publish_ms += elapsed(start)
        rows.append(row)
        del data

        start = time.perf_counter_ns()
        metadata = synthetic_metadata(frame)
        digest = hashlib.sha256(metadata).hexdigest()
        prep_ms += elapsed(start)
        start = time.perf_counter_ns()
        row = register(cat, op["id"], frame, metadata, "json", digest)
        register_ms += elapsed(start)
        start = time.perf_counter_ns()
        pub.publish(row["id"], io.BytesIO(metadata))
        publish_ms += elapsed(start)
        rows.append(row)

    ids = [row["id"] for row in rows]
    start = time.perf_counter_ns()
    receipt = pub.commit_set(op["id"], ids)
    ack_ms = elapsed(start)
    wall_ms = elapsed(op_start)
    cpu_ms = (time.process_time_ns() - cpu_start) / 1e6
    syst_cpu = system_cpu(system_start, cpu_ticks())
    require(receipt["operation_id"] == op["id"] and receipt["members"] == dict.fromkeys(ids, 1),
            "wrong durable receipt")
    require(cat.operation(op["id"])["state"] == "COMMITTED", "operation not committed")
    require(cat.capacity()["reserved_bytes"] == 0, "reservation not released")
    active_ms = admission_ms + register_ms + publish_ms + ack_ms
    sample = {
        "frames": count, "repetition": repetition, "payload_bytes": payload_bytes,
        "operation_id": op["id"], "media_count": len(rows),
        "admission_ms": admission_ms, "input_prepare_ms": prep_ms, "registration_ms": register_ms,
        "publication_ms": publish_ms, "verification_commit_ack_ms": ack_ms,
        "storage_active_ms": active_ms, "wall_through_ack_ms": wall_ms,
        "effective_storage_mib_s": (payload_bytes / MIB) / (active_ms / 1000),
        "process_cpu_ms": cpu_ms, "process_cpu_pct_one_core": 100 * cpu_ms / wall_ms,
        "system_cpu": syst_cpu,
        "process_peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    }
    return sample, rows


def independent_verify(cat, rows, seen_ids, seen_inodes):
    count = byte_count = 0
    for row in rows:
        path = cat.root / row["relative_path"]
        info = path.stat(follow_symlinks=False)
        require(stat.S_ISREG(info.st_mode) and info.st_size == row["expected_bytes"],
                f"missing or wrong-size material: {row['id']}")
        with path.open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        require(actual == row["expected_sha256"], f"hash mismatch: {row['id']}")
        require(cat.media(row["id"])["state"] == "COMMITTED", "catalogue state mismatch")
        require(cat.availability(row["id"])["status"] == "VERIFIED", "missing verification observation")
        inode = (info.st_dev, info.st_ino)
        require(row["id"] not in seen_ids and inode not in seen_inodes and info.st_nlink == 1,
                "duplicate identity/inode or redundant link")
        seen_ids.add(row["id"])
        seen_inodes.add(inode)
        count += 1
        byte_count += info.st_size
    return count, byte_count


CRASH_PROGRAM = r"""
import hashlib, io, json, os, sys
from unittest.mock import patch
from storage.catalogue import Catalogue
from storage.publication import Publication
root, size, reserve = sys.argv[1:]
data = os.urandom(int(size))
cat = Catalogue(root, reserve_bytes=int(reserve))
op = cat.admit("benchmark-crash", "nvme-bench", {"synthetic": True}, len(data))
frame = cat.register_frame(op["id"], "BENCH", {"synthetic": True})
row = cat.register_media(op["id"], kind="WORKING", extension="bin",
                         expected_bytes=len(data), sha256=hashlib.sha256(data).hexdigest(),
                         frame_id=frame)
cat.append_metadata(row["id"], {"synthetic": True}, expected_revision=0)
cat.seal_set(op["id"], [row["id"]])
print(json.dumps({"operation": op["id"], "row": row}), flush=True)
# Exit after staged bytes are synced, before publishing a final name.
with patch("storage.publication.os.link", side_effect=lambda *a, **k: os._exit(23)):
    Publication(cat).publish(row["id"], io.BytesIO(data))
raise RuntimeError("interruption hook not reached")
"""


def dirty_recovery(root, size, reserve):
    child = subprocess.run([sys.executable, "-B", "-c", CRASH_PROGRAM,
                            str(root), str(size), str(reserve)], cwd=REPO,
                           capture_output=True, text=True, timeout=120)
    require(child.returncode == 23, f"crash fixture failed: {child.stderr[:500]}")
    evidence = json.loads(child.stdout)
    start = time.perf_counter_ns()
    cat = Catalogue(root, reserve_bytes=reserve)
    open_ms = elapsed(start)
    try:
        require(cat.previous_shutdown == "ACTIVE", "dirty marker not retained")
        start = time.perf_counter_ns()
        result = scan(cat)
        recovery_ms = elapsed(start)
        require(result["mode"] == "STARTUP" and result["counts"].get("RESTORED") == 1 and
                result["counts"].get("RECONCILED_SET") == 1, "expected recovery not observed")
        require(0 < result["read_bytes"] <= 2 * size, "unexpected archive reads during recovery")
        row = evidence["row"]
        op = evidence["operation"]
        require(cat.operation(op)["state"] == "COMMITTED", "recovered operation not committed")
        retry = cat.admit("benchmark-crash", "nvme-bench", {"synthetic": True}, size)
        require(retry["id"] == op and not retry["created"], "duplicate crash operation")
        require(cat.capacity()["reserved_bytes"] == 0 and
                cat.diagnostics()["unsettled_commits"] == 0, "unsettled recovery state")
        return cat, row, {"open_ms": open_ms, "recovery_ms": recovery_ms,
                          "read_bytes": result["read_bytes"], "counts": result["counts"]}
    except BaseException:
        cat.close()
        raise


def directory_bytes(root):
    total = 0
    seen = set()
    for path in root.rglob("*"):
        info = path.stat(follow_symlinks=False)
        key = (info.st_dev, info.st_ino)
        if key not in seen:
            total += info.st_blocks * 512
            seen.add(key)
    return total


def distributions(samples):
    metrics = ("admission_ms", "input_prepare_ms", "registration_ms", "publication_ms",
               "verification_commit_ack_ms", "storage_active_ms", "wall_through_ack_ms",
               "effective_storage_mib_s", "process_cpu_ms", "process_cpu_pct_one_core",
               "process_peak_rss_kib")
    output = {}
    for count in FRAME_COUNTS:
        group = [row for row in samples if row["frames"] == count]
        output[str(count)] = {}
        for metric in metrics:
            numbers = [row[metric] for row in group]
            output[str(count)][metric] = {
                "min": round(min(numbers), 3), "median": round(statistics.median(numbers), 3),
                "max": round(max(numbers), 3)}
        for metric in ("busy_pct", "iowait_pct"):
            numbers = [row["system_cpu"][metric] for row in group if row["system_cpu"] is not None]
            output[str(count)]["system_cpu_" + metric] = (
                {"min": round(min(numbers), 3), "median": round(statistics.median(numbers), 3),
                 "max": round(max(numbers), 3)} if numbers else None)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parent", required=True, type=Path,
                        help="existing directory outside repository; fresh private test directory created here")
    parser.add_argument("--smoke", action="store_true", help="small non-target test, not NVMe qualification")
    args = parser.parse_args()
    require(os.geteuid() != 0, "run as ordinary service user, not root")
    parent = args.parent.resolve(strict=True)
    require(parent.is_dir() and not parent.is_relative_to(REPO), "parent must be outside repository")
    mount = verify_mount(parent, args.smoke)
    size = 64 * 1024 if args.smoke else 24 * MIB
    repeats = 1 if args.smoke else 10
    reserve = 32 * MIB if args.smoke else DEFAULT_RESERVE
    planned = repeats * sum(FRAME_COUNTS) * (size + META_BYTES) + size
    require(planned < CAP_BYTES, "payload limit exceeded")
    require(shutil.disk_usage(parent).free >= reserve + CAP_BYTES,
            "insufficient space above configured reserve")
    root = Path(tempfile.mkdtemp(prefix="yorik-nvme-b4-", dir=parent))
    print(f"Test data retained at: {root}", flush=True)
    require(root.stat().st_dev == parent.stat().st_dev, "test root mount changed")
    before = snapshot(root)
    require(args.smoke or before["web_service"] == "active",
            "yorik-web is not active; baseline requirement not met")
    samples, rows = [], []
    cat = None
    try:
        cat = Catalogue(root, reserve_bytes=reserve)
        require(scan(cat)["mode"] == "STARTUP", "fresh root recovery expected")
        pub = Publication(cat)
        # Interleave profiles to limit drift from temperature or background load.
        for rep in range(1, repeats + 1):
            for count in FRAME_COUNTS:
                require(directory_bytes(root) + count * (size + META_BYTES) < CAP_BYTES,
                        "test allocation budget exhausted")
                sample, members = benchmark_operation(cat, pub, count, rep, size)
                samples.append(sample)
                rows.extend(members)
                print(f"{count} frames, run {rep}/{repeats}: "
                      f"storage={sample['storage_active_ms']:.1f} ms, "
                      f"ACK stage={sample['verification_commit_ack_ms']:.1f} ms", flush=True)
        measured = snapshot(root)
        require(args.smoke or measured["web_service"] == "active",
                "yorik-web not active at end of measured workload")
        seen_ids, seen_inodes = set(), set()
        verify_start = time.perf_counter_ns()
        verified_count, verified_bytes = independent_verify(cat, rows, seen_ids, seen_inodes)
        independent_verify_ms = elapsed(verify_start)
        require(verified_count == 2 * repeats * sum(FRAME_COUNTS) and
                verified_bytes == planned - size, "normal payload tally mismatch")
        require(cat.diagnostics()["pending_media"] == 0, "pending media after normal workload")
        start = time.perf_counter_ns()
        require(cat.clean_shutdown(), "clean shutdown marker refused")
        clean_shutdown_ms = elapsed(start)
        start = time.perf_counter_ns()
        cat = Catalogue(root, reserve_bytes=reserve)
        clean_open_ms = elapsed(start)
        start = time.perf_counter_ns()
        outcome = scan(cat)
        clean_recovery_ms = elapsed(start)
        require(cat.previous_shutdown == "CLEAN_SHUTDOWN" and outcome["mode"] == "SKIPPED_CLEAN"
                and outcome["records"] == outcome["read_bytes"] == 0, "clean startup scanned media")
        require(cat.clean_shutdown(), "second clean shutdown refused")
        require(directory_bytes(root) + size < CAP_BYTES, "recovery allocation budget exhausted")
        cat, recovered, recovery = dirty_recovery(root, size, reserve)
        n, b = independent_verify(cat, [recovered], seen_ids, seen_inodes)
        verified_count += n
        verified_bytes += b
        require(verified_bytes == planned, "total size mismatch")
        require(cat.diagnostics()["pending_media"] == 0 and cat.capacity()["reserved_bytes"] == 0,
                "unsettled media/reservations")
        # Count actual final names, not merely the IDs returned by the DB.
        names = {path.relative_to(root).as_posix()
                 for directory in ("working", "archive", "cache")
                 if (root / directory).exists() for path in (root / directory).iterdir()}
        expected = {row["relative_path"] for row in rows + [recovered]}
        require(names == expected and len(names) == verified_count, "unexpected final file names")
        catalogued_ids, committed_ops = set(), set()
        after_id = ""
        while (item := cat.next_media(after_id)) is not None:
            after_id = item["id"]
            catalogued_ids.add(after_id)
        after_id = ""
        while (item := cat.next_operation("COMMITTED", after_id)) is not None:
            after_id = item["id"]
            committed_ops.add(after_id)
        expected_ops = {sample["operation_id"] for sample in samples} | {recovered["operation_id"]}
        require(catalogued_ids == seen_ids and committed_ops == expected_ops,
                "unexpected catalogue media or operations")
        require(not list((root / "staging").iterdir()), "unexpected staging files")
        require(cat.clean_shutdown(), "final clean shutdown refused")
        allocated = directory_bytes(root)
        require(allocated < CAP_BYTES, "test directory exceeds allocated size cap")
        after = snapshot(root)
        require(args.smoke or after["web_service"] == "active",
                "yorik-web not active at end of checks")
        summary = {
            "result": "SMOKE_PASS" if args.smoke else "NVME_TEST_PASS",
            "git_head": command("git", "rev-parse", "HEAD", cwd=REPO),
            "python": sys.version.split()[0], "mount": mount, "test_root": str(root),
            "operations": len(samples), "normal_frames": repeats * sum(FRAME_COUNTS),
            "committed_operations_including_recovery": len(committed_ops),
            "pending_media": 0, "reserved_bytes": 0,
            "frame_payload_bytes": size, "metadata_payload_bytes": META_BYTES,
            "verified_files_including_recovery": verified_count,
            "verified_bytes_including_recovery": verified_bytes, "allocated_bytes": allocated,
            "before": before, "after_measured_workload": measured, "after_all_checks": after,
            "workload_system_cpu": system_cpu(before["cpu_ticks"], measured["cpu_ticks"]),
            "independent_verification_ms": round(independent_verify_ms, 3),
            "clean_shutdown_ms": round(clean_shutdown_ms, 3),
            "clean_startup": {"catalogue_open_ms": round(clean_open_ms, 3),
                              "recovery_ms": round(clean_recovery_ms, 3),
                              "records": outcome["records"], "read_bytes": outcome["read_bytes"]},
            "dirty_startup": recovery,
            "latency_distributions": distributions(samples),
            "limitations": ["synthetic bytes, not camera capture or codec timing",
                            "process exit, not hardware power loss",
                            "no cache eviction; normal OS page cache allowed"],
        }
        report = root / "report.json"
        with report.open("x", encoding="utf-8") as file:
            json.dump({"summary": summary, "samples": samples}, file, indent=2, allow_nan=False)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        print("=== B4 SUMMARY (copy from here) ===", flush=True)
        for key, value in {**summary, "report": str(report)}.items():
            print(f"{key}: {json.dumps(value, allow_nan=False)}")
    finally:
        if cat is not None:
            cat.close()


if __name__ == "__main__":
    main()
