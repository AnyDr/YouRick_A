"""Offline BENCH processing owner: committed sources -> durable derivative set.

No capture, scheduler, archive policy or Web integration. The fixed private
workspace retains the exact prepared bytes across interrupted publication.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import subprocess
from uuid import uuid4

from storage.catalogue import Catalogue, Conflict, InsufficientSpace
from storage.publication import Publication, CHUNK_BYTES
from storage.reader import MediaReader
from storage.recovery import Recovery
from vision import image_processing as engine

SCOPE = "BENCH_PROCESSING"
WORKSPACE = ".bench-processing"
# Includes source snapshots, engine copies, native cache, output and publication.
TEMP_BUDGET = 2 * 1024**3
REPORT_LIMIT = 64 * 1024
FILES = (("derivative.tiff", "tiff", engine.OUTPUT_LIMIT),
         ("report.json", "json", REPORT_LIMIT))


def _encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write_marker(path, value):
    # No operation can be admitted before the ready marker and its files settle.
    temporary = path.with_suffix(".tmp")
    with temporary.open("xb") as stream:
        stream.write(_encoded(value))
        stream.flush()
        os.fsync(stream.fileno())
    os.link(temporary, path, follow_symlinks=False)
    temporary.unlink()
    _sync_dir(path.parent)


def _load_marker(path):
    engine._read_file(path, REPORT_LIMIT)
    return json.loads(path.read_bytes())


def _sources(reader, original_id, metadata_id):
    a, b = reader.get_media(original_id), reader.get_media(metadata_id)
    context = a.capture_context
    if (a.kind != "WORKING" or b.kind != "WORKING" or a.extension != "dng"
            or b.extension != "json" or a.frame_id is None or a.frame_id != b.frame_id
            or a.operation_id != b.operation_id or a.camera_id != b.camera_id
            or context is None or context != b.capture_context
            or a.expected_bytes > engine.RAW_LIMIT or b.expected_bytes > engine.META_LIMIT):
        raise ValueError("committed BENCH DNG/sidecar pair required")
    engine._context(context)
    if (context["original_media_id"], context["metadata_media_id"], context["frame_id"],
            context["operation_id"], context["original"]["sha256"], context["original"]["bytes"]) != (
            a.media_id, b.media_id, a.frame_id, a.operation_id, a.expected_sha256, a.expected_bytes):
        raise ValueError("capture context does not match catalogue identities")
    return a, b


def _snapshot(reader, record, destination=None):
    """Fresh bounded hash of the pinned managed file, not just its availability."""
    digest = hashlib.sha256()
    with reader.open_media(record.media_id) as source:
        if (source.record.expected_bytes, source.record.expected_sha256) != (
                record.expected_bytes, record.expected_sha256):
            raise Conflict("source identity changed")
        for offset in range(0, record.expected_bytes, CHUNK_BYTES):
            data = source.read_at(offset)
            digest.update(data)
            if destination is not None:
                destination.write(data)
    if digest.hexdigest() != record.expected_sha256:
        raise Conflict("source SHA-256 mismatch")


def _parameters(a, b):
    return {"schema": 1, "namespace": "BENCH", "type": "SINGLE_DNG_PROCESSING",
            "source": {"original_media_id": a.media_id, "metadata_media_id": b.media_id,
                       "frame_id": a.frame_id, "operation_id": a.operation_id},
            "original_sha256": a.expected_sha256, "metadata_sha256": b.expected_sha256,
            "recipe": engine.RECIPE}


def request_id(params):
    return "bench-processing:" + hashlib.sha256(_encoded(params)).hexdigest()


def _workspace(root, params):
    path = root / WORKSPACE
    if os.path.lexists(path):
        info = path.lstat()
        if (not stat.S_ISDIR(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o700
                or info.st_uid != os.getuid() or info.st_dev != root.stat().st_dev
                or _load_marker(path / "request.json") != params):
            raise Conflict("different or invalid retained BENCH workspace; reconcile first")
    return path


def _remove_workspace(path):
    shutil.rmtree(path)
    _sync_dir(path.parent)


def _verified_prepared(path, params, a):
    """Bind retained output to the exact source pair and immutable recipe."""
    report = _load_marker(path / "output/result/report.json")
    if (report["schema"] != 1 or report["namespace"] != "BENCH"
            or any(report[k] != params[k] for k in ("source", "original_sha256", "metadata_sha256", "recipe"))
            or report["originals_unchanged"] is not True
            or report["derivative"]["resolution"] != a.capture_context["configuration"]["resolution"]
            or report["derivative"]["bit_depth"] != 16
            or report["derivative"]["file"] != "derivative.tiff"):
        raise Conflict("prepared report provenance mismatch")
    entries = []
    for name, extension, limit in FILES:
        file = path / "output/result" / name
        digest, size = engine._read_file(file, limit)
        entries.append({"extension": extension, "sha256": digest, "bytes": size})
    if (entries[0]["sha256"], entries[0]["bytes"]) != (report["derivative"]["sha256"],
                                                       report["derivative"]["bytes"]):
        raise Conflict("prepared derivative differs from report")
    return entries


def _prepare(cat, reader, path, params, a, b):
    if cat.capacity()["admissible_bytes"] < TEMP_BUDGET:
        raise InsufficientSpace("BENCH processing workspace requires 2 GiB above reserve")
    if path.exists():
        # Recognized same-request scratch, never admitted and no ready marker.
        _remove_workspace(path)
    path.mkdir(mode=0o700)
    _sync_dir(path.parent)
    _write_marker(path / "request.json", params)
    try:
        for record, name in ((a, "input.dng"), (b, "input.json")):
            with (path / name).open("xb") as stream:
                _snapshot(reader, record, stream)
        if json.loads((path / "input.json").read_bytes()) != a.capture_context:
            raise Conflict("sidecar differs from recorded capture context")
        output = path / "output"
        output.mkdir(mode=0o700)
        engine.process_bench(path / "input.dng", path / "input.json", b.expected_sha256, output)
        for record in (a, b):
            _snapshot(reader, record)
        entries = _verified_prepared(path, params, a)
        for entry, (name, _, _) in zip(entries, FILES, strict=True):
            entry["id"] = str(uuid4())
            with (output / "result" / name).open("rb") as stream:
                os.fsync(stream.fileno())
        _sync_dir(output / "result")
        _sync_dir(output)
        for name in ("input.dng", "input.json"):
            (path / name).unlink()
        _write_marker(path / "ready.json", entries)
        return entries
    except Exception:
        # No catalogue operation exists yet; only scratch is removed.
        _remove_workspace(path)
        raise


def _recover(cat, known):
    # Never use this offline command to reconcile unrelated capture operations.
    allowed = known["id"] if known else None
    for state in ("ADMITTED", "SEALED"):
        row = cat.next_operation(state)
        if row and (row["id"] != allowed or cat.next_operation(state, row["id"])):
            raise Conflict("unrelated unresolved operation; reconcile separately")
    row = cat.next_unsettled()
    if row and (row["operation_id"] != allowed or cat.next_unsettled(row["operation_id"])):
        raise Conflict("unrelated unsettled commit; reconcile separately")
    with Recovery(cat) as recovery:
        while not recovery.done:
            recovery.step()
        if not recovery.complete:
            raise Conflict("storage recovery incomplete")


def _result(cat, op, params, replay):
    seal = cat.set_record(op["id"])
    ids = list(json.loads(seal["members"]))
    rows = [cat.media(mid) for mid in ids]
    if (len(rows) != 2 or {row["relative_path"].rsplit(".", 1)[-1] for row in rows} != {"tiff", "json"}
            or any(row["kind"] != "WORKING" or row["frame_id"] is not None for row in rows)):
        raise Conflict("unexpected processing set")
    for row in rows:
        extension = row["relative_path"].rsplit(".", 1)[-1]
        # Known-ID registration is read-only and also verifies the source links.
        cat.register_media(op["id"], kind="WORKING", extension=extension,
                           expected_bytes=row["expected_bytes"], sha256=row["expected_sha256"],
                           source_ids=(params["source"]["original_media_id"],
                                       params["source"]["metadata_media_id"]), media_id=row["id"])
        metadata = {**params, "role": "DERIVATIVE" if extension == "tiff" else "PROCESSING_REPORT"}
        revisions = cat.metadata(row["id"])
        if not revisions or json.loads(revisions[0]["payload"]) != metadata:
            raise Conflict("processing media metadata conflict")
    receipt = Publication(cat).commit_set(op["id"], ids)
    return {"result": "BENCH_DERIVATIVE_COMMITTED", "replay": replay,
            "request_id": op["request_id"], "source": params["source"],
            "receipt": receipt, "files": [cat.media(mid) for mid in ids]}


def process_catalogue(cat, original_id, metadata_id):
    """Run synchronously on the sole offline catalogue owner thread."""
    reader = MediaReader(cat.root)
    a, b = _sources(reader, original_id, metadata_id)
    params = _parameters(a, b)
    request = request_id(params)
    known = cat.operation_by_request(request)
    if known and (known["authority_scope"] != SCOPE or json.loads(known["parameters"]) != params):
        raise Conflict("processing request conflict")
    _recover(cat, known)
    if known:
        known = cat.operation(known["id"])
    if known and known["state"] == "COMMITTED" and cat.settled_receipt(known["id"]):
        result = _result(cat, known, params, True)
        # A previous commit may have completed before workspace cleanup.
        path = cat.root / WORKSPACE
        if os.path.lexists(path):
            info = path.lstat()
            if (not stat.S_ISDIR(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o700
                    or info.st_uid != os.getuid() or info.st_dev != cat.root.stat().st_dev):
                raise Conflict("invalid retained BENCH workspace")
            if _load_marker(path / "request.json") == params:
                _remove_workspace(path)
        return result
    path = _workspace(cat.root, params)
    if not (path / "ready.json").exists():
        if known:
            raise Conflict("unsettled processing operation without exact prepared bytes")
        entries = _prepare(cat, reader, path, params, a, b)
    else:
        entries = _load_marker(path / "ready.json")
        if ([{k: entry[k] for k in ("extension", "bytes", "sha256")} for entry in entries]
                != _verified_prepared(path, params, a)):
            raise Conflict("retained prepared bytes changed")
        for record in (a, b):
            _snapshot(reader, record)
    ids = [entry["id"] for entry in entries]
    op = cat.admit(request, SCOPE, params, sum(entry["bytes"] for entry in entries))
    if op["state"] == "ADMITTED":
        for entry in entries:
            mid = entry["id"]
            cat.register_media(op["id"], kind="WORKING", extension=entry["extension"],
                               expected_bytes=entry["bytes"], sha256=entry["sha256"],
                               source_ids=(a.media_id, b.media_id), media_id=mid)
            metadata = {**params, "role": "DERIVATIVE" if entry["extension"] == "tiff" else "PROCESSING_REPORT"}
            revisions = cat.metadata(mid)
            if not revisions:
                cat.append_metadata(mid, metadata, expected_revision=0)
            elif json.loads(revisions[0]["payload"]) != metadata:
                raise Conflict("processing media metadata conflict")
        cat.seal_set(op["id"], ids)
    elif op["state"] != "SEALED":
        raise Conflict("processing operation cannot be resumed")
    # Check registered identity also on SEALED retries; never replace partial
    # or corrupt stages. Recovery retains ambiguous bytes for reconciliation.
    if set(json.loads(cat.set_record(op["id"])["members"])) != set(ids):
        raise Conflict("prepared/registered set mismatch")
    publication = Publication(cat)
    for entry, (name, extension, _) in zip(entries, FILES, strict=True):
        row = cat.media(entry["id"])
        if (row is None or row["operation_id"] != op["id"] or row["expected_sha256"] != entry["sha256"]
                or row["expected_bytes"] != entry["bytes"] or row["relative_path"] != f"working/{entry['id']}.{extension}"):
            raise Conflict("prepared/registered media mismatch")
        with (path / "output/result" / name).open("rb") as stream:
            publication.publish(entry["id"], stream)
    result = _result(cat, op, params, not op["created"])
    _remove_workspace(path)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bench-root", required=True, help="existing isolated private BENCH catalogue")
    parser.add_argument("--original-id", required=True)
    parser.add_argument("--metadata-id", required=True)
    args = parser.parse_args()
    try:
        # Reject absent/invalid roots rather than silently initialize a catalogue.
        reader = MediaReader(args.bench_root)
        _sources(reader, args.original_id, args.metadata_id)
        with Catalogue(reader.root) as cat:
            result = process_catalogue(cat, args.original_id, args.metadata_id)
            if not cat.clean_shutdown():
                raise Conflict("catalogue clean shutdown not confirmed")
        print(json.dumps({**result, "clean_shutdown": True}, indent=2))
        return 0
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, sqlite3.Error, subprocess.SubprocessError) as exc:
        print(json.dumps({"result": "BENCH_DERIVATIVE_FAILED", "detail": str(exc)[:1024]}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
