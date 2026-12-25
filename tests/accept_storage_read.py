"""D.2.1 read-only target acceptance using an already captured CAM01 bench pair."""

import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import time

from storage.catalogue import MAX_JSON_BYTES
from storage.publication import CHUNK_BYTES
from storage.reader import MediaReader


def index_snapshot(root, ids):
    # Independent read-only observation, never establish a writer session.
    with closing(sqlite3.connect((root / "catalogue.sqlite3").as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        session = db.execute("SELECT * FROM storage_session").fetchone()
        rows = [db.execute("SELECT * FROM media WHERE id=?", (media_id,)).fetchone()
                for media_id in ids]
        availability = [db.execute("SELECT * FROM media_availability WHERE media_id=?",
                                   (media_id,)).fetchone() for media_id in ids]
        counts = {table: db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                  for table in ("operations", "frames", "media", "reservations", "unsettled_commits")}
        return session, rows, availability, counts


def verify(reader, media_id, expected_hash, *, json_sidecar=False):
    start = time.perf_counter_ns()
    record = reader.get_media(media_id)
    assert record.expected_sha256 == expected_hash
    assert record.availability == "VERIFIED"
    assert record.extension == ("json" if json_sidecar else "dng")
    digest = hashlib.sha256()
    offset = 0
    sidecar = bytearray() if json_sidecar else None
    if json_sidecar:
        assert record.expected_bytes <= MAX_JSON_BYTES
    with reader.open_media(media_id) as opened:
        assert opened.record == record
        while offset < record.expected_bytes:
            data = opened.read_at(offset, CHUNK_BYTES)
            assert data
            digest.update(data)
            offset += len(data)
            if sidecar is not None:
                sidecar.extend(data)
        assert not opened.read_at(offset)
    assert offset == record.expected_bytes
    assert digest.hexdigest() == expected_hash
    return record, {"media_id": media_id, "bytes": offset, "sha256": digest.hexdigest(),
                    "metadata_revision": record.metadata_revision,
                    "sealed_metadata_revision": record.sealed_metadata_revision,
                    "recorded_availability": record.availability,
                    "elapsed_through_hash_ms": (time.perf_counter_ns() - start) / 1e6}, sidecar


def accept(root, original_id, metadata_id, original_sha, metadata_sha):
    root = Path(root).expanduser().absolute()
    if root.parent != Path.home().resolve() or not root.name.startswith("yorik-cam01-"):
        raise ValueError("use only an existing isolated CAM01 bench root")
    reader = MediaReader(root)
    ids = (original_id, metadata_id)
    before = index_snapshot(root, ids)
    assert before[0][1] == "CLEAN_SHUTDOWN" and before[3]["reservations"] == 0
    assert before[3]["unsettled_commits"] == 0
    original, first, _ = verify(reader, original_id, original_sha)
    metadata, second, sidecar = verify(reader, metadata_id, metadata_sha, json_sidecar=True)
    assert original.operation_id == metadata.operation_id
    assert original.frame_id is not None and original.frame_id == metadata.frame_id
    assert original.camera_id == metadata.camera_id == "CAM01"
    context = json.loads(sidecar)
    assert context == original.capture_context == metadata.capture_context
    assert context == original.metadata == metadata.metadata
    assert context["namespace"] == "BENCH" and context["mission_id"] is None
    assert context["original_media_id"] == original_id and context["metadata_media_id"] == metadata_id
    assert context["original"]["sha256"] == original_sha
    assert context["original"]["bytes"] == original.expected_bytes
    after = index_snapshot(root, ids)
    assert before == after, "catalogue logical state changed during read acceptance"
    return {"result": "STORAGE_READ_TARGET_PASS", "root": str(root),
            "operation_id": original.operation_id, "frame_id": original.frame_id,
            "camera_id": original.camera_id, "files": [first, second],
            "storage_marker": after[0][1], "catalogue_counts": after[3],
            "catalogue_logical_state_unchanged": True, "capture_context_matches": True,
            "limitations": ["existing files only; independent hash for acceptance",
                            "no camera access, Web routes, new media or archive scan"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True)
    parser.add_argument("--original-id", required=True)
    parser.add_argument("--metadata-id", required=True)
    parser.add_argument("--original-sha256", required=True)
    parser.add_argument("--metadata-sha256", required=True)
    args = parser.parse_args()
    print(json.dumps(accept(args.root, args.original_id, args.metadata_id,
                            args.original_sha256, args.metadata_sha256), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
