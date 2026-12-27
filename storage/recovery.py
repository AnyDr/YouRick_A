"""Cooperative recovery of affected local media; no automatic archive scan.

Run startup recovery on the catalogue owner before admitting new capture work.
Explicit full audit is a separate idle-time diagnostic, not a startup action.
Neither path can request a new exposure or delete an original.
"""

from collections import Counter
from datetime import date
import json
import os
from uuid import UUID

from storage.catalogue import Conflict, _diagnostic_camera
from storage.publication import (CHUNK_BYTES, IntegrityError, Publication,
                                 _managed_directory, verification_failure)

DEFAULT_RECORDS = 16
DEFAULT_BYTES = 16 * CHUNK_BYTES
MAX_SAMPLES = 16


class Recovery:
    """One bounded, resumable scan on the existing catalogue owner.

    Each step handles at most the configured record events and read bytes.
    Individual OS I/O/fsync or SQLite calls can block; no hard real-time claim.
    The caller must not run this alongside capture mutation, and must close
    the iterator before closing the Catalogue if a pass is interrupted.
    """

    def __init__(self, catalogue, *, full_audit=False, max_records=DEFAULT_RECORDS,
                 max_bytes=DEFAULT_BYTES):
        if type(max_records) is not int or max_records <= 0:
            raise ValueError("positive record limit required")
        if type(max_bytes) is not int or max_bytes < CHUNK_BYTES:
            raise ValueError("byte limit must allow one read chunk")
        self.catalogue = catalogue
        self.publication = Publication(catalogue)
        self.max_records = max_records
        self.max_bytes = max_bytes
        self.mode = ("FULL_AUDIT" if full_audit else
                     "STARTUP" if catalogue.needs_startup_recovery else "SKIPPED_CLEAN")
        self.counts = Counter()
        self.samples = []
        self.done = self.mode == "SKIPPED_CLEAN"
        self.complete = self.done
        self._scan_failed = False
        self._owns_scan = not self.done
        if self._owns_scan:
            if catalogue._recovery_active:
                raise Conflict("recovery already active")
            catalogue._recovery_active = True
        self._work = (None if self.done else
                      self._audit() if full_audit else self._startup())

    def _note(self, status, reference, detail=""):
        self.counts[status] += 1
        if status != "VERIFIED" and len(self.samples) < MAX_SAMPLES:
            self.samples.append({"status": status, "reference": reference[:256], "detail": detail[:256]})

    def _check(self, row, *, repair):
        try:
            if repair:
                result = yield from self.publication.recover_file_steps(row)
            else:
                yield from self.publication.verify_file_steps(row)
                result = "VERIFIED"
        except (OSError, IntegrityError) as exc:
            status, detail = verification_failure(exc)
            self.catalogue.record_availability(row["id"], status, detail)
            self._note(status, row["id"], detail)
            return False
        self.catalogue.record_availability(row["id"], "VERIFIED")
        self._note(result, row["id"])
        return True

    def _operation(self, operation):
        yield 0
        operation_id = operation["id"]
        after = ""
        all_verified = True
        count = 0
        while (row := self.catalogue.next_media(after, operation_id=operation_id)) is not None:
            after = row["id"]
            count += 1
            if not (yield from self._check(row, repair=True)):
                all_verified = False
        # Without a persisted seal, never infer that the registered set is complete.
        if operation["state"] == "ADMITTED":
            self._note("UNSEALED", operation_id)
            return
        if not count or not all_verified:
            self._note("INCOMPLETE_SET", operation_id)
            return
        seal = self.catalogue.set_record(operation_id)
        if seal is None:
            self._scan_failed = True
            self._note("CATALOGUE_ERROR", operation_id, "missing publication seal")
            return
        try:
            # Uses the same verified-set boundary as ordinary publication.
            # The receipt is persisted, not sent as an unsolicited ACK.
            yield from self.publication.commit_set_steps(operation_id, sorted(json.loads(seal["members"])))
        except (OSError, IntegrityError) as exc:
            self._note("INCOMPLETE_SET", operation_id, verification_failure(exc)[1])
            return
        self._note("RECONCILED_SET", operation_id)

    def _startup(self):
        for state in ("ADMITTED", "SEALED"):
            after = ""
            while (row := self.catalogue.next_operation(state, after)) is not None:
                after = row["id"]
                yield from self._operation(row)
        # A committed row may still be between SQL commit and final root sync.
        after = ""
        while (entry := self.catalogue.next_unsettled(after)) is not None:
            after = entry["operation_id"]
            yield from self._operation(self.catalogue.operation(after))
        # Staging is the only directory enumerated automatically.
        yield from self._scan_directory("staging", repair=True)

    def _audit(self):
        after = ""
        while (row := self.catalogue.next_media(after)) is not None:
            after = row["id"]
            yield from self._check(row, repair=False)
        for directory in ("staging", "working", "archive", "cache"):
            yield from self._scan_directory(directory, repair=False)
        if self.catalogue.diagnostic_layout:
            yield from self._scan_directory("TEST", repair=False)

    def _scan_directory(self, directory, *, repair):
        try:
            with self.publication._root() as root_fd, _managed_directory(root_fd, directory) as fd:
                with os.scandir(fd) as entries:
                    for entry in entries:
                        yield 0
                        # Only explicit full audit enumerates TEST, and only its
                        # two approved directory levels. Never recurse into an
                        # unknown directory, symlink or arbitrary depth.
                        if directory == "TEST":
                            try:
                                valid = date.fromisoformat(entry.name).isoformat() == entry.name
                            except ValueError:
                                valid = False
                            if valid and entry.is_dir(follow_symlinks=False):
                                yield from self._scan_directory(f"{directory}/{entry.name}", repair=False)
                            else:
                                self._note("ORPHAN", f"{directory}/{entry.name}")
                            continue
                        if directory.startswith("TEST/") and directory.count("/") == 1:
                            if _diagnostic_camera(entry.name) and entry.is_dir(follow_symlinks=False):
                                yield from self._scan_directory(f"{directory}/{entry.name}", repair=False)
                            else:
                                self._note("ORPHAN", f"{directory}/{entry.name}")
                            continue
                        if directory == "staging":
                            media_id = entry.name.removesuffix(".part")
                            try:
                                parsed = UUID(media_id)
                                canonical = (parsed.version == 4 and str(parsed) == media_id
                                             and entry.name == media_id + ".part")
                            except ValueError:
                                canonical = False
                            row = self.catalogue.media(media_id) if canonical else None
                        else:
                            row = self.catalogue.media_by_path(f"{directory}/{entry.name}")
                        if row is None:
                            self._note("ORPHAN", f"{directory}/{entry.name}")
                        elif directory == "staging":
                            if repair and row["state"] == "COMMITTED":
                                # Pending rows were handled in the operation pass.
                                yield from self._check(row, repair=True)
                            else:
                                self._note("STAGE_PRESENT", row["id"])
        except FileNotFoundError:
            # Managed directories are created lazily; absence is normal.
            pass
        except (OSError, IntegrityError) as exc:
            self._scan_failed = True
            self._note("SCAN_ERROR", directory, verification_failure(exc)[1])

    def step(self):
        records = read_bytes = 0
        if not self.done:
            try:
                while records < self.max_records and read_bytes <= self.max_bytes - CHUNK_BYTES:
                    event = next(self._work)
                    if event == 0:
                        records += 1
                    else:
                        read_bytes += event
            except StopIteration:
                self.done = True
                self.complete = not self._scan_failed
                try:
                    self.catalogue.record_recovery_report(
                        self.mode, self.complete, dict(self.counts), self.samples)
                    if self.complete and self.mode == "STARTUP":
                        self.catalogue._startup_recovery_complete()
                except BaseException:
                    self.complete = False
                    raise
                finally:
                    self.close()
            except BaseException:
                self.close()
                raise
        return {"mode": self.mode, "done": self.done, "complete": self.complete,
                "records": records, "read_bytes": read_bytes,
                "counts": dict(self.counts), "samples": list(self.samples)}

    def close(self):
        if self._work is not None:
            self._work.close()
            self._work = None
        if self._owns_scan:
            self.catalogue._recovery_active = False
            self._owns_scan = False
        self.done = True

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
