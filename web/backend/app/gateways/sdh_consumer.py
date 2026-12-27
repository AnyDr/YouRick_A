"""One read-only SDH connection owner and bounded latest-state projection.

Only this thread touches the YCL client. Request handlers never wait for IPC,
and an unavailable source never starts a second (OS or TEST) producer.
"""
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import logging
import re
from pathlib import Path
from threading import Event, Lock, Thread
from time import monotonic_ns

from app.data_registry import MAX_SAFE_INTEGER

LOG = logging.getLogger(__name__)
UTC_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def utc_ns(value):
    return (UTC_EPOCH + timedelta(microseconds=value // 1000)).isoformat()


def wire_value(value, depth=0):
    if depth > 16:
        raise ValueError("SDH value nesting limit")
    kind = value.WhichOneof("kind")
    if kind == "null_value" and value.null_value:
        return None
    if kind in ("boolean", "integer", "real", "text"):
        return getattr(value, kind)
    if kind == "array":
        return [wire_value(item, depth + 1) for item in value.array.items]
    if kind == "object":
        result = {}
        for entry in value.object.entries:
            if entry.key in result:
                raise ValueError("Duplicate SDH object key")
            result[entry.key] = wire_value(entry.value, depth + 1)
        return result
    raise ValueError("Invalid SDH value")


@dataclass(frozen=True)
class Frame:
    generation: str
    version: int
    publication_ns: int
    records: dict  # private; copied on projection, never returned directly
    # Keep wire producer epoch/sequence internally, not new public DataRecord
    # fields. Receipt times alone are not unique evidence of a source restart.
    producer_evidence: dict = field(default_factory=dict)

    def record(self, data_id, registry, now_ns, available):
        record = deepcopy(self.records[data_id])
        elapsed = max(0, now_ns - self.publication_ns) // 1_000_000
        for key in ("age_ms", "received_age_ms"):
            if record[key] is not None:
                record[key] += elapsed
                if record[key] > MAX_SAFE_INTEGER:
                    raise ValueError("SDH age outside JSON integer range")
        if not available and record["source"] == "LIVE":
            record["validity"] = "SIGNAL_LOST"
        elif record["validity"] == "VALID":
            age = record["age_ms"] if record["age_ms"] is not None else record["received_age_ms"]
            limit = registry.entries[data_id]["freshness_limit_ms"]
            if age is not None and limit is not None and age >= limit:
                record["validity"] = "STALE"
        return record


def valid_profile(value):
    """Only the agreed public root-view fields may cross the State boundary."""
    profiles = ("development", "standalone", "office")
    return (isinstance(value, dict) and set(value) == {"active", "confirmed", "phase", "status_revision"}
            and value["confirmed"] in (*profiles, None)
            and isinstance(value["status_revision"], str)
            and re.fullmatch(r"[0-9a-f]{1,16}(?:-[0-9a-f]{1,16}){4}", value["status_revision"]) is not None
            and ((value["phase"] == "TRANSITION" and value["active"] is None)
                 or (value["phase"] == "STABLE" and value["active"] in profiles
                     and value["active"] == value["confirmed"])
                 or (value["phase"] in ("PENDING", "RECOVERY") and value["active"] in profiles)))


def _uint(value):
    return type(value) is int and 0 <= value <= MAX_SAFE_INTEGER


def _error_code(value):
    return value is None or (isinstance(value, str) and re.fullmatch(r"[A-Z0-9_]{1,128}", value) is not None)


def valid_diagnostic(data_id, value):
    """Only bounded public status/capacity fields; no paths, IDs or error detail."""
    if not isinstance(value, dict):
        return False
    if data_id == "vision.configuration.capture_preset":
        from vision.capture_profiles import operational_preset
        if set(value) != {"preset_id","preset_revision","configuration_revision","revision"} or not all(
                _uint(value[k]) and value[k]>0 for k in ("preset_revision","configuration_revision","revision")):
            return False
        try:
            operational_preset(f"{value['preset_id']}@{value['preset_revision']}")
            return True
        except ValueError:
            return False
    if data_id.startswith("camera.cam"):
        return (set(value) == {"state", "capture_ready", "owns_device", "preview_state",
                               "model", "error_code", "revision"}
                and value["state"] in ("UNAVAILABLE", "INITIALIZING", "READY", "BUSY", "ERROR", "STOPPING")
                and type(value["capture_ready"]) is bool
                and (value["owns_device"] is None or type(value["owns_device"]) is bool)
                and value["preview_state"] in ("STOPPED", "STARTING", "STREAMING", "PAUSED", "STOPPING", "ERROR")
                and (value["model"] is None or isinstance(value["model"], str)
                     and 0 < len(value["model"]) <= 256 and value["model"].isprintable())
                and _error_code(value["error_code"]) and _uint(value["revision"]) and value["revision"] > 0)
    if data_id == "storage.service.status":
        return (set(value) == {"state", "writer_ready", "writable", "unresolved_count",
                               "capacity_state", "error_code", "revision"}
                and value["state"] in ("STARTING", "RECOVERING", "READY", "WRITING", "STOPPING", "FAILED")
                and type(value["writer_ready"]) is bool
                and (not value["writer_ready"] or value["state"] == "READY")
                and (value["writable"] is None or type(value["writable"]) is bool)
                and (value["unresolved_count"] is None or _uint(value["unresolved_count"]))
                and value["capacity_state"] in (None, "NORMAL", "WARNING", "CRITICAL")
                and _error_code(value["error_code"]) and _uint(value["revision"]) and value["revision"] > 0)
    if data_id == "storage.service.capacity":
        fields = {"total_bytes", "free_bytes", "reserved_bytes", "reserve_bytes", "admissible_bytes"}
        return (set(value) == fields | {"pressure"} and all(_uint(value[key]) for key in fields)
                and 0 <= value["free_bytes"] <= value["total_bytes"] and value["total_bytes"] > 0
                and value["admissible_bytes"] == max(0, value["free_bytes"] - value["reserved_bytes"] - value["reserve_bytes"])
                and value["pressure"] == ("CRITICAL" if (value["total_bytes"] - value["free_bytes"]) * 100 >= value["total_bytes"] * 90
                    else "WARNING" if (value["total_bytes"] - value["free_bytes"]) * 100 >= value["total_bytes"] * 80 else "NORMAL"))
    return False


def project_snapshot(snapshot, registry, producers, wire):
    """SnapshotClient has fenced the generation and wire envelope; validate JSON."""
    if snapshot.store_mode != wire.LIVE or snapshot.registry_revision != registry.revision:
        raise ValueError("Unexpected SDH source or registry")
    records = {}
    producer_evidence = {}
    publication_time = utc_ns(snapshot.publication_utc_ns)
    for record in snapshot.records:
        if record.id not in producers:
            continue  # SDH has the whole registry; only approved Monitor IDs go to HUD.
        if record.id in records:
            raise ValueError("Duplicate SDH Data ID")
        validity = wire.Validity.Name(record.validity)
        source = wire.Source.Name(record.source) if record.source else None
        provenance = wire.Provenance.Name(record.provenance) if record.provenance else None
        if validity == "UNINITIALIZED":
            if source is not None or record.producer or provenance is not None:
                raise ValueError("Invalid SDH initial record")
        elif source != "LIVE" or record.producer != producers[record.id] or provenance == "FIXTURE":
            raise ValueError("Unexpected SDH producer")
        value = wire_value(record.value) if record.HasField("value") else None
        if record.id == "network.profile" and (value is not None or validity == "VALID") and not valid_profile(value):
            # Reject extra/private fields without poisoning unrelated OS groups.
            # Native producer normally performs the same structural redaction.
            value, validity = None, "INVALID"
        if (record.id.startswith("camera.cam") or record.id.startswith("storage.service.") or record.id == "vision.configuration.capture_preset") and (
                value is not None or validity == "VALID") and not valid_diagnostic(record.id, value):
            value, validity = None, "INVALID"
        registry.validate_value(record.id, value)
        ages = {name: getattr(record, name) if record.HasField(name) else None
                for name in ("age_ms", "received_age_ms")}
        if any(age is not None and age > MAX_SAFE_INTEGER for age in ages.values()):
            raise ValueError("SDH age outside JSON integer range")
        producer_evidence[record.id] = (
            record.producer_generation or None,
            record.producer_sequence if record.HasField("producer_sequence") else None)
        records[record.id] = {
            "id": record.id, "value": value, "validity": validity, "source": source,
            "provenance": provenance, "producer": record.producer or None,
            "measurement_time": utc_ns(record.measurement_utc_ns) if record.HasField("measurement_utc_ns") else None,
            "received_time": utc_ns(record.received_utc_ns) if record.HasField("received_utc_ns") else None,
            "publication_time": publication_time, **ages,
        }
    if set(records) != set(producers):
        raise ValueError("Incomplete SDH projection")
    return Frame(snapshot.generation, snapshot.version, snapshot.publication_monotonic_ns, records, producer_evidence)


def evidence_key(frame, ids, connected):
    # Age and aggregate publication time are NOT new source evidence.
    return (connected, None if frame is None else frame.generation,
            () if frame is None else tuple(
                (frame.producer_evidence.get(data_id),
                 tuple(frame.records[data_id][key] for key in
                       ("value", "validity", "source", "producer", "provenance",
                        "measurement_time", "received_time")))
                for data_id in ids))


class SdhConsumer:
    """One bounded reader, latest frame only, no command/lifecycle endpoints."""

    def __init__(self, client_factory, projector, *, max_age_ns, clock=monotonic_ns):
        self._factory, self._project = client_factory, projector
        self._max_age_ns, self._clock = max_age_ns, clock
        self._lock, self._stop = Lock(), Event()
        self._frame, self._connected = None, False
        self._thread = None
        self._watchers = {}

    def watch(self, ids, notify):
        """One bounded notification per actual source change; callback must not block."""
        token = object()
        with self._lock:
            self._watchers[token] = (tuple(ids), notify, evidence_key(self._frame, ids, self._connected))
        def remove():
            with self._lock:
                self._watchers.pop(token, None)
        return remove

    def _notify_locked(self):
        for token, (ids, notify, previous) in self._watchers.items():
            current = evidence_key(self._frame, ids, self._connected)
            if current != previous:
                self._watchers[token] = (ids, notify, current)
                notify()

    def start(self):
        with self._lock:
            if self._thread is not None or self._stop.is_set():
                raise RuntimeError("SDH consumer already started or closed")
            self._thread = Thread(target=self._run, name="sdh-consumer", daemon=True)
            self._thread.start()

    def close(self):
        self._stop.set()
        with self._lock:
            self._connected = False
            self._notify_locked()
            thread = self._thread
        if thread is not None:
            thread.join(3.0)  # 200 ms poll + bounded 1 s read-only sync + cleanup
            if thread.is_alive():
                LOG.error("SDH consumer shutdown exceeded deadline")
                raise RuntimeError("SDH consumer shutdown timeout")

    def view(self):
        with self._lock:
            frame = self._frame
            now_ns = self._clock()
            available = (self._connected and not self._stop.is_set() and frame is not None
                         and 0 <= now_ns - frame.publication_ns < self._max_age_ns)
            return frame, available, now_ns

    def _run(self):
        failed = False
        while not self._stop.is_set():
            client = None
            try:
                client = self._factory()
                snapshot = client.sync()
                while not self._stop.is_set():
                    frame = self._project(snapshot)
                    with self._lock:
                        old = self._frame
                        # Preserve the read fence even across a replacement
                        # SnapshotClient. Both publications use this host's
                        # monotonic clock for the lifetime of the Web process.
                        if old is not None and (frame.publication_ns < old.publication_ns or
                                frame.generation == old.generation and frame.version < old.version):
                            raise ValueError("SDH publication regression")
                        self._frame, self._connected = frame, True
                        self._notify_locked()
                    if failed:
                        LOG.info("SDH read recovered")
                    failed = False
                    snapshot = client.poll(200)
            except Exception as error:
                if not failed:
                    LOG.warning("SDH read unavailable: %s", type(error).__name__)
                failed = True
            finally:
                with self._lock:
                    self._connected = False
                    self._notify_locked()
                if client is not None:
                    try:
                        client.close()
                    except Exception:
                        LOG.error("SDH reader cleanup failed")
                        # Do not open a replacement over unresolved ownership.
                        return
            self._stop.wait(.25)


def configured_consumer(registry, producers, environ):
    """Explicit local read endpoint; imports wire dependencies when the reader is configured."""
    if environ.get("YORIK_DATA_SOURCE", "SDH") != "SDH":
        raise ValueError("Unsupported data source; SDH required")
    from libraries.sdh.client import SnapshotClient, MAX_PUBLICATION_AGE_NS
    from libraries.ycl.transport import SharedAccess
    import sdh_state_v1_pb2 as wire

    root = Path(environ.get("YORIK_SDH_ROOT", ""))
    if not root.is_absolute() or ".." in root.parts or root == Path("/"):
        raise ValueError("Explicit absolute SDH root required")

    def identity(name):
        raw = environ.get(name, "")
        if not raw.isascii() or not raw.isdecimal() or not 0 < int(raw) < 2**32 - 1:
            raise ValueError("Explicit positive SDH identity required: " + name)
        return int(raw)

    access = SharedAccess(identity("YORIK_SDH_UID"), identity("YORIK_SDH_READ_GID"))
    return SdhConsumer(lambda: SnapshotClient(root, registry.revision, registry.entries, access=access),
                       lambda snapshot: project_snapshot(snapshot, registry, producers, wire),
                       max_age_ns=MAX_PUBLICATION_AGE_NS)
