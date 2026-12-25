"""Explicit offline BENCH batch scheduler on the sole Catalogue owner.

No capture integration or autonomous startup. SIGTERM to the runner PID pauses
at the next job boundary; an interrupted native call may instead fail that job.
"""

import argparse
from contextlib import closing
import json
import os
import signal
import sqlite3
import stat
import time
from threading import Event

from storage.catalogue import Catalogue, Conflict, PROCESSING_SCHEMA_VERSION
from storage.reader import MediaReader
from vision import processing_catalogue as processing

MAX_PENDING = 1024
# Keep terminal evidence; backpressure instead of silently deleting history.
MAX_RECORDS = 4096
STATUS_SAMPLE = 20


class Scheduler:
    """All queue transitions use the existing owner connection and transactions."""

    def __init__(self, cat):
        if cat.schema_version != PROCESSING_SCHEMA_VERSION:
            raise Conflict("explicit BENCH scheduler init required")
        self.cat = cat
        self.reader = MediaReader(cat.root)
        self._mode()  # refuse missing control row

    def _mode(self):
        row = self.cat._one("SELECT mode FROM processing_control WHERE singleton=1")
        if row is None:
            raise Conflict("missing processing control record")
        return row["mode"]

    def _set_mode(self, mode):
        with self.cat._transaction():
            if self.cat._db.execute("UPDATE processing_control SET mode=? WHERE singleton=1", (mode,)).rowcount != 1:
                raise Conflict("missing processing control record")

    def _job(self, key):
        return self.cat._one("SELECT * FROM processing_jobs WHERE request_id=?", (key,))

    def _first(self, state):
        return self.cat._one("SELECT * FROM processing_jobs WHERE state=? ORDER BY sequence LIMIT 1", (state,))

    def _identity(self, original_id, metadata_id):
        a, b = processing._sources(self.reader, original_id, metadata_id)
        params = processing._parameters(a, b)
        return processing.request_id(params), processing._encoded(params).decode()

    def enqueue(self, original_id, metadata_id):
        key, params = self._identity(original_id, metadata_id)
        with self.cat._transaction():
            known = self._job(key)
            if known:
                if (known["original_id"], known["metadata_id"], known["parameters"]) != (original_id, metadata_id, params):
                    raise Conflict("processing job identity conflict")
                return {**known, "created": False}
            pending, total = self.cat._db.execute("""SELECT COUNT(CASE WHEN state IN
                ('QUEUED','PROCESSING','FAILED') THEN 1 END), COUNT(*) FROM processing_jobs""").fetchone()
            if pending >= MAX_PENDING or total >= MAX_RECORDS:
                raise Conflict("processing queue capacity reached")
            self.cat._db.execute("""INSERT INTO processing_jobs
                (request_id,original_id,metadata_id,parameters,state,attempts,updated_ns,error)
                VALUES (?,?,?,?,'QUEUED',0,?,'')""", (key, original_id, metadata_id, params, time.time_ns()))
            return {**self._job(key), "created": True}

    def retry(self, key):
        with self.cat._transaction():
            row = self._job(key)
            if row is None or row["state"] != "FAILED":
                raise Conflict("only a failed job may be explicitly retried")
            self.cat._db.execute("UPDATE processing_jobs SET state='QUEUED',updated_ns=? WHERE request_id=?", (time.time_ns(), key))
            return self._job(key)

    def pause(self):
        self._set_mode("PAUSED")

    def _known_operation(self, job):
        op = self.cat.operation_by_request(job["request_id"])
        if op and (op["authority_scope"] != processing.SCOPE or
                   processing._encoded(json.loads(op["parameters"])).decode() != job["parameters"]):
            raise Conflict("processing operation identity conflict")
        return op

    def _pending_owner(self):
        """Never recover or skip over another operation with retained data."""
        op = self.cat.next_operation("ADMITTED") or self.cat.next_operation("SEALED")
        if op is None:
            unsettled = self.cat.next_unsettled()
            op = self.cat.operation(unsettled["operation_id"]) if unsettled else None
        if op is None:
            return None
        job = self._job(op["request_id"])
        if job is None or self._known_operation(job) != op or job["state"] == "COMPLETED":
            raise Conflict("unrelated unresolved operation; reconcile separately")
        return job

    def _workspace_owner(self):
        path = self.cat.root / processing.WORKSPACE
        if not os.path.lexists(path):
            return None
        # First reject non-private/non-regular workspace before reading any marker.
        info = path.lstat()
        if (not stat.S_ISDIR(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o700
                or info.st_uid != os.getuid() or info.st_dev != self.cat.root.stat().st_dev):
            raise Conflict("invalid retained BENCH workspace")
        params = processing._load_marker(path / "request.json")
        job = self._job(processing.request_id(params))
        if job is None or processing._encoded(params).decode() != job["parameters"]:
            raise Conflict("unrelated retained BENCH workspace; reconcile separately")
        return job

    def _execute(self, job):
        if self._identity(job["original_id"], job["metadata_id"]) != (job["request_id"], job["parameters"]):
            raise Conflict("queued source or recipe identity changed")
        result = processing.process_catalogue(self.cat, job["original_id"], job["metadata_id"])
        op = self._known_operation(job)
        if (result["request_id"] != job["request_id"] or op is None
                or self.cat.settled_receipt(op["id"]) != result["receipt"]):
            raise Conflict("processing returned without matching durable receipt")
        return result

    def _complete(self, job, result):
        with self.cat._transaction():
            changed = self.cat._db.execute("""UPDATE processing_jobs SET state='COMPLETED',
                operation_id=?,updated_ns=?,error='' WHERE sequence=? AND state='PROCESSING'""",
                (result["receipt"]["operation_id"], time.time_ns(), job["sequence"])).rowcount
            if changed != 1:
                raise Conflict("processing completion transition rejected")

    def _fail(self, job, exc):
        with self.cat._transaction():
            changed = self.cat._db.execute("""UPDATE processing_jobs SET state='FAILED',
                updated_ns=?,error=? WHERE sequence=? AND state='PROCESSING'""",
                (time.time_ns(), f"{type(exc).__name__}: {exc}"[:1024], job["sequence"])).rowcount
            if changed != 1:
                raise Conflict("processing failure transition rejected")

    def reconcile(self):
        """At owner startup, reconcile evidence, never launch native processing."""
        self.pause()
        active = self._first("PROCESSING")
        pending = self._pending_owner()
        if active and pending and active["request_id"] != pending["request_id"]:
            raise Conflict("unrelated pending operation during interrupted job")
        owner = active or pending
        processing._recover(self.cat, self._known_operation(owner) if owner else None)
        workspace = self._workspace_owner()
        if active and workspace and active["request_id"] != workspace["request_id"]:
            raise Conflict("different workspace during interrupted job")
        if active is None:
            return
        op = self._known_operation(active)
        if op and self.cat.settled_receipt(op["id"]):
            # This exact path can only verify/replay an existing committed set.
            try:
                result = self._execute(active)
            except Exception as exc:
                self._fail(active, exc)
            else:
                self._complete(active, result)
            return
        with self.cat._transaction():
            changed = self.cat._db.execute("""UPDATE processing_jobs SET state='QUEUED',
                updated_ns=?,error='INTERRUPTED; explicit run required'
                WHERE sequence=? AND state='PROCESSING'""", (time.time_ns(), active["sequence"])).rowcount
            if changed != 1:
                raise Conflict("interrupted job transition rejected")

    def _claim(self):
        # The previous job's storage evidence has priority over FIFO. If the
        # job failed, an explicit retry is needed before other jobs can run.
        pending, workspace = self._pending_owner(), self._workspace_owner()
        owners = [job for job in (pending, workspace) if job is not None]
        if owners and any(job["request_id"] != owners[0]["request_id"] for job in owners):
            raise Conflict("inconsistent retained processing evidence")
        with self.cat._transaction():
            if self._mode() != "RUNNING":
                raise Conflict("scheduler not running")
            job = owners[0] if owners else self._first("QUEUED")
            if job is None:
                return None
            if job["state"] != "QUEUED":
                raise Conflict("retained processing evidence requires explicit retry or reconciliation")
            changed = self.cat._db.execute("""UPDATE processing_jobs SET state='PROCESSING',
                attempts=attempts+1,updated_ns=?,error='' WHERE sequence=? AND state='QUEUED'""",
                (time.time_ns(), job["sequence"])).rowcount
            if changed != 1:
                raise Conflict("processing claim rejected")
            return self._job(job["request_id"])

    def run(self, stop, *, max_jobs=MAX_PENDING, emit=lambda event: None):
        if type(max_jobs) is not int or not 1 <= max_jobs <= MAX_PENDING:
            raise ValueError("invalid job execution limit")
        if self._first("PROCESSING") is not None:
            raise Conflict("reconcile interrupted job first")
        done = 0
        self._set_mode("RUNNING")
        try:
            while done < max_jobs and not stop.is_set():
                job = self._claim()
                if job is None:
                    break
                emit({"event": "PROCESSING", "request_id": job["request_id"], "attempts": job["attempts"],
                      "counts": self._counts()})
                started = time.monotonic_ns()
                try:
                    result = self._execute(job)
                except Exception as exc:
                    self._fail(job, exc)
                    emit({"event": "FAILED", "job": self._job(job["request_id"]),
                          "counts": self._counts(), "elapsed_ms": (time.monotonic_ns() - started) / 1e6})
                    return False
                self._complete(job, result)
                done += 1
                emit({"event": "COMPLETED", "request_id": job["request_id"],
                      "receipt": result["receipt"], "replay": result["replay"],
                      "counts": self._counts(), "elapsed_ms": (time.monotonic_ns() - started) / 1e6})
            return True
        finally:
            self.pause()

    def _counts(self):
        counts = {state: 0 for state in ("QUEUED", "PROCESSING", "COMPLETED", "FAILED")}
        counts.update(dict(self.cat._db.execute("SELECT state,COUNT(*) FROM processing_jobs GROUP BY state")))
        return counts

    def status(self):
        counts = self._counts()
        rows = [dict(row) for row in self.cat._db.execute("SELECT * FROM processing_jobs ORDER BY sequence LIMIT ?", (STATUS_SAMPLE,))]
        return {"mode": self._mode(), "counts": counts, "pending_limit": MAX_PENDING,
                "record_limit": MAX_RECORDS, "remaining": counts["QUEUED"] + counts["PROCESSING"],
                "outstanding": counts["QUEUED"] + counts["PROCESSING"] + counts["FAILED"],
                "jobs_sample": rows, "sample_limit": STATUS_SAMPLE,
                "last_failed": self.cat._one("SELECT * FROM processing_jobs WHERE state='FAILED' ORDER BY updated_ns DESC LIMIT 1")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bench-root", required=True, help="existing isolated private BENCH catalogue")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init", help="explicit additive schema-3 to schema-4 migration")
    commands.add_parser("status")
    commands.add_parser("pause", help="idle pause; during run send SIGTERM to runner PID")
    enqueue = commands.add_parser("enqueue")
    enqueue.add_argument("--original-id", required=True)
    enqueue.add_argument("--metadata-id", required=True)
    retry = commands.add_parser("retry")
    retry.add_argument("--request-id", required=True)
    run = commands.add_parser("run", aliases=["resume"])
    run.add_argument("--max-jobs", type=int, default=MAX_PENDING)
    args = parser.parse_args()
    stop = Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    try:
        reader = MediaReader(args.bench_root)
        db_path = reader.root / "catalogue.sqlite3"
        if db_path.is_symlink() or not db_path.is_file():
            raise Conflict("existing BENCH catalogue required")
        if args.command != "init":
            # Refuse an uninitialized scheduler without opening a writer or
            # changing the existing capture catalogue's session marker.
            with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)) as db:
                if db.execute("PRAGMA user_version").fetchone()[0] != PROCESSING_SCHEMA_VERSION:
                    raise Conflict("explicit BENCH scheduler init required")
        with Catalogue(reader.root, migrate_v3=args.command == "init") as cat:
            scheduler = Scheduler(cat)
            scheduler.reconcile()
            ok, job = True, None
            if args.command == "enqueue":
                job = scheduler.enqueue(args.original_id, args.metadata_id)
            elif args.command == "retry":
                job = scheduler.retry(args.request_id)
            elif args.command in ("run", "resume"):
                print(json.dumps({"event": "RUNNER_STARTED", "pid": os.getpid()}), flush=True)
                ok = scheduler.run(stop, max_jobs=args.max_jobs,
                                   emit=lambda event: print(json.dumps(event), flush=True))
            elif args.command == "pause":
                scheduler.pause()
            status = scheduler.status()
            clean = cat.clean_shutdown()
        print(json.dumps({"result": "BENCH_SCHEDULER_OK" if ok and clean else "BENCH_SCHEDULER_INCOMPLETE",
                          "job": job, "status": status, "clean_shutdown": clean}, indent=2))
        return 0 if ok and clean else 1
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, sqlite3.Error) as exc:
        print(json.dumps({"result": "BENCH_SCHEDULER_FAILED", "detail": str(exc)[:1024]}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
