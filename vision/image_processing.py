"""Isolated single-DNG BENCH processing. No camera, catalogue or Web writes."""

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile
import time
from uuid import UUID

RECIPE = {"id": "L12_AHD_CHROMA_USM", "revision": 1, "demosaic": "AHD",
          "gamma": [2.4, 12.92], "highlight_mode": 0, "auto_brightness": False,
          "brightness": 1, "colour_space": "sRGB", "chroma_sigma_px": 1.2,
          "luma_usm": "0x0.8+0.65+0.012", "output": "TIFF_RGB16_ZIP"}
RAW_LIMIT = 64 * 1024**2
META_LIMIT = 64 * 1024
OUTPUT_LIMIT = 128 * 1024**2
MAX_PIXELS = 16_000_000
RAW = "/usr/bin/dcraw_emu"
MAGICK = "/usr/bin/magick-im7.q16"
PRLIMIT = "/usr/bin/prlimit"
LIMITS = ["-limit", "thread", "2", "-limit", "memory", "384MiB",
          "-limit", "map", "512MiB", "-limit", "disk", "512MiB",
          "-limit", "width", "8192", "-limit", "height", "8192"]


def _read_file(path, limit, destination=None):
    """Hash regular source bytes without following the final symlink."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as src:
        info = os.fstat(src.fileno())
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= limit:
            raise ValueError("invalid or oversized input file")
        digest, total = hashlib.sha256(), 0
        while (chunk := src.read(1024**2)):
            total += len(chunk)
            if total > limit:
                raise ValueError("input exceeded size limit")
            digest.update(chunk)
            if destination is not None:
                destination.write(chunk)
        if total != info.st_size:
            raise ValueError("input changed while reading")
        return digest.hexdigest(), total


def _context(data, *, namespace="BENCH"):
    if (namespace not in ("BENCH", "LIVE") or data["schema"] != 1 or data["namespace"] != namespace
            or data["mission_id"] is not None or (namespace=="LIVE" and data.get("material_purpose")!="TEST")):
        raise ValueError("only qualified schema-1 originals in the selected namespace are supported")
    for key in ("original_media_id", "metadata_media_id", "frame_id", "operation_id"):
        if str(UUID(data[key])) != data[key]:
            raise ValueError("invalid source identity")
    original = data["original"]
    if (original["extension"] != "dng" or type(original["bytes"]) is not int
            or not 0 < original["bytes"] <= RAW_LIMIT
            or not re.fullmatch(r"[a-f0-9]{64}", original["sha256"])):
        raise ValueError("invalid DNG evidence")
    size = data["configuration"]["resolution"]
    if (not isinstance(size, list) or len(size) != 2
            or any(type(v) is not int or not 0 < v <= 8192 for v in size)
            or size[0] * size[1] > MAX_PIXELS):
        raise ValueError("unsupported image geometry")
    actual = data["actual"]
    wb = actual["colour_gains"]
    if (actual["validity"]["colour_gains"] != "OBSERVED" or not isinstance(wb, list)
            or len(wb) != 2 or any(type(v) not in (int, float) or not math.isfinite(v)
                                   or not 0 < v <= 32 for v in wb)):
        raise ValueError("observed white balance required")
    return tuple(size), (wb[0], wb[1])


def _run(args, work, *, stop=None):
    # Native children are isolated from the camera process, with bounded output,
    # address space, CPU, wall time and OpenMP concurrency. No shell expansion.
    env = {**os.environ, "OMP_NUM_THREADS": "2", "MAGICK_THREAD_LIMIT": "2",
           "MAGICK_TEMPORARY_PATH": str(work)}
    log = work / "tool.log"
    with log.open("wb") as out:
        argv = [PRLIMIT, "--as=1610612736", "--fsize=134217728", "--cpu=90", "--", *args]
        if stop is None:
            result = subprocess.run(argv, cwd=work, env=env, stdout=out, stderr=subprocess.STDOUT, timeout=120)
        else:
            with subprocess.Popen(argv, cwd=work, env=env, stdout=out, stderr=subprocess.STDOUT) as result:
                deadline = time.monotonic() + 30
                try:
                    while True:
                        if stop.is_set() or time.monotonic() >= deadline:
                            raise RuntimeError("diagnostic render stopped or expired")
                        try:
                            result.wait(timeout=.25)
                            break
                        except subprocess.TimeoutExpired:
                            continue
                finally:
                    if result.poll() is None:
                        result.kill()
                        result.wait()
    with log.open("rb") as out:
        if log.stat().st_size > 8192:
            out.seek(-8192, os.SEEK_END)
        message = out.read(8192).decode("utf-8", errors="replace").strip()
    if result.returncode:
        raise RuntimeError(f"{Path(args[0]).name} failed ({result.returncode}): {message[-1024:]}")
    return message


def _raw_args(wb):
    return [RAW, "-q", "3", "-6", "-W", "-b", "1", "-H", "0", "-o", "1",
            "-g", "2.4", "12.92", "-t", "0", "-r", str(wb[0]), "1", str(wb[1]), "1",
            "-T", "-Z", "decoded.tiff", "input.dng"]


def _filter_args():
    # Explicit RGB channel assignment is required for a three-channel combine.
    return [MAGICK, *LIMITS, "TIFF:decoded.tiff", "-colorspace", "YCbCr", "-separate",
            "(", "-clone", "0", "-unsharp", RECIPE["luma_usm"], ")",
            "(", "-clone", "1", "-blur", "0x1.2", ")",
            "(", "-clone", "2", "-blur", "0x1.2", ")", "-delete", "0-2",
            "-set", "colorspace", "sRGB", "-channel", "RGB", "-combine", "+channel",
            "-set", "colorspace", "YCbCr", "-colorspace", "sRGB", "-type", "TrueColor",
            "-depth", "16", "-compress", "Zip", "TIFF:result/derivative.tiff"]


def _verify_tiff(work, name, size):
    # Full native decode, not just header inspection. Exactly one RGB16 frame.
    actual = _run([MAGICK, *LIMITS, "TIFF:" + name, "-format",
                   "%w|%h|%z|%[colorspace]|%[channels]\\n", "info:"], work)
    fields = actual.split("|")
    if (len(fields) != 5 or fields[:4] != [str(size[0]), str(size[1]), "16", "sRGB"]
            or fields[4].split()[0:1] != ["srgb"]):
        raise ValueError(f"unexpected decoded TIFF geometry/depth/channels: {actual[:200]}")


def process_bench(original, metadata, metadata_sha256, output_root):
    """Process a hash-pinned DNG/sidecar pair into a new private BENCH result."""
    original, metadata = Path(original), Path(metadata)
    root = Path(output_root).absolute()
    info = root.lstat()
    if (root.resolve(strict=True) != root or not stat.S_ISDIR(info.st_mode)
            or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700
            or any(root.iterdir())):
        raise ValueError("output directory must be new, empty, private and canonical")
    if not re.fullmatch(r"[a-f0-9]{64}", metadata_sha256):
        raise ValueError("expected metadata SHA-256 required")
    start = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="stage-", dir=root) as tmp:
        work = Path(tmp)
        with (work / "metadata.json").open("xb") as out:
            meta_hash, _ = _read_file(metadata, META_LIMIT, out)
        if meta_hash != metadata_sha256:
            raise ValueError("metadata SHA-256 mismatch")
        data = json.loads((work / "metadata.json").read_bytes())
        size, wb = _context(data)
        with (work / "input.dng").open("xb") as out:
            source_hash, source_bytes = _read_file(original, RAW_LIMIT, out)
        if (source_hash, source_bytes) != (data["original"]["sha256"], data["original"]["bytes"]):
            raise ValueError("original SHA-256/size mismatch")
        versions = {pkg: _run(["/usr/bin/dpkg-query", "-W", "-f=${Version}", pkg], work)
                    for pkg in ("libraw-bin", "libraw23t64", "imagemagick-7.q16")}
        before_decode = time.perf_counter()
        raw_args = _raw_args(wb)
        _run(raw_args, work)
        _read_file(work / "decoded.tiff", OUTPUT_LIMIT)
        _verify_tiff(work, "decoded.tiff", size)
        after_decode = time.perf_counter()
        result = work / "result"
        result.mkdir(mode=0o700)
        filter_args = _filter_args()
        _run(filter_args, work)
        output_hash, output_bytes = _read_file(result / "derivative.tiff", OUTPUT_LIMIT)
        _verify_tiff(work, "result/derivative.tiff", size)
        after_filter = time.perf_counter()
        if (_read_file(original, RAW_LIMIT) != (source_hash, source_bytes)
                or _read_file(metadata, META_LIMIT)[0] != meta_hash):
            raise ValueError("source changed during processing")
        report = {"schema": 1, "namespace": "BENCH", "recipe": RECIPE,
                  "source": {key: data[key] for key in ("original_media_id", "metadata_media_id",
                                                        "frame_id", "operation_id")},
                  "original_sha256": source_hash, "metadata_sha256": meta_hash,
                  "observed_colour_gains": list(wb), "native_package_versions": versions,
                  "native_arguments": [raw_args, filter_args], "originals_unchanged": True,
                  "derivative": {"file": "derivative.tiff", "sha256": output_hash,
                                 "bytes": output_bytes, "resolution": list(size), "bit_depth": 16},
                  "timings_ms": {"decode_and_verify": (after_decode-before_decode)*1000,
                                 "filter_and_verify": (after_filter-after_decode)*1000,
                                 "total": (time.perf_counter()-start)*1000}}
        (result / "report.json").write_text(json.dumps(report, indent=2, allow_nan=False)+"\n")
        result.rename(root / "result")
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original", required=True)
    parser.add_argument("--metadata", required=True)
    parser.add_argument("--metadata-sha256", required=True)
    parser.add_argument("--output-root", required=True)
    args = parser.parse_args()
    try:
        report = process_bench(args.original, args.metadata, args.metadata_sha256, args.output_root)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError) as exc:
        print(json.dumps({"result": "PROCESSING_FAILED", "detail": str(exc)[:1024]}))
        return 1
    print(json.dumps({"result": "BENCH_PROCESSING_COMPLETE", **report}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
