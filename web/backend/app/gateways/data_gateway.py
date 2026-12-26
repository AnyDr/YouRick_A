"""Read-only HUD projection; explicit legacy or SDH source, never fallback."""
from dataclasses import dataclass, field
from datetime import datetime, timezone
import logging
import math
from threading import Lock
from time import monotonic_ns
from types import MappingProxyType
from uuid import uuid4

from app.api import computing, network
from app.data_registry import DataRegistry, SCHEMA_VERSION, load_registry
from app.data_state import DataRecord, Provenance, Source, Validity, make_record
from app.test_fixture import load_test_fixture

LOG = logging.getLogger(__name__)
LIVE_GROUPS = MappingProxyType({
    "computing": (
        "system.identity.model", "system.uptime", "system.cpu.utilization",
        "system.cpu.cores", "system.cpu.temperature", "system.cpu.load_average",
        "system.cooling.fan_speed", "system.memory.total", "system.memory.available",
        "system.memory.swap.total", "system.memory.swap.free",
    ),
    "storage": ("system.storage.total", "system.storage.free", "system.storage.used"),
    "network": ("network.interfaces", "network.profile"),
})
LIVE_IDS = frozenset(data_id for ids in LIVE_GROUPS.values() for data_id in ids)
SDH_PRODUCERS = MappingProxyType({
    data_id: "system.monitor." + group
    for group, ids in LIVE_GROUPS.items() for data_id in ids if data_id != "network.profile"
})


class DataUnavailable(RuntimeError):
    """The preview gateway/group cannot provide trustworthy data."""


class UnknownGroup(ValueError):
    """Not a configured data group."""


@dataclass
class GroupCache:
    interval_ms: int
    lock: Lock = field(default_factory=Lock)
    records: tuple[DataRecord, ...] | None = None
    last_attempt_ns: int | None = None
    failed: bool = False
    sample_sequence: int = 0
    sdh_key: tuple | None = None


def utc_now():
    return datetime.now(timezone.utc)


def number(value):
    return type(value) is int or (type(value) is float and math.isfinite(value))


def nonnegative_number(value):
    return number(value) and value >= 0


def normalize_fan(value):
    if value is None:
        return None
    if not nonnegative_number(value) or int(value) != value:
        raise ValueError("Non-integer or invalid fan RPM")
    return int(value)


def normalize_load(value):
    if value is None:
        return None
    if not isinstance(value, list) or len(value) != 3 or not all(nonnegative_number(v) for v in value):
        raise ValueError("Invalid load averages")
    return dict(zip(("1m", "5m", "15m"), value))


def normalize_network(value):
    if value is None:
        return None
    if not isinstance(value, list) or len(value) > 32:
        raise ValueError("Invalid interface collection")
    names = set()
    for item in value:
        if (not isinstance(item, dict) or set(item) != {"name", "state", "ipv4", "wireless"}
                or not isinstance(item["name"], str) or not item["name"]
                or item["name"] in names or type(item["wireless"]) is not bool
                or any(item[k] is not None and not isinstance(item[k], str) for k in ("state", "ipv4"))):
            raise ValueError("Invalid network interface")
        names.add(item["name"])
    return {"interfaces": value}


def normalize_profile(value):
    if value is None:
        return None
    profiles = ("development", "standalone", "office")
    if (not isinstance(value, dict) or set(value) != {"active", "confirmed", "phase"}
            or value["active"] not in profiles
            or value["confirmed"] not in (*profiles, None)
            or value["phase"] not in ("STABLE", "PENDING", "TRANSITION", "RECOVERY")
            or (value["phase"] == "STABLE" and value["active"] != value["confirmed"])):
        raise ValueError("Invalid network profile")
    return value


def cpu_counters(raw):
    """Validate raw cumulative Linux counters before deriving percentages."""
    if raw is None or raw == {}:
        return None
    if not isinstance(raw, dict):
        raise ValueError("Invalid CPU counters")
    result = {}
    for key, value in raw.items():
        if (not isinstance(key, str) or not (key == "cpu" or
                (key.startswith("cpu") and key[3:].isdigit()))
                or not isinstance(value, dict)
                or type(value.get("total")) is not int or type(value.get("idle")) is not int
                or not 0 <= value["idle"] <= value["total"]):
            raise ValueError("Invalid CPU counter")
        result[key] = (value["total"], value["idle"])
    return result


def cpu_percent(before, after):
    total = after[0] - before[0]
    idle = after[1] - before[1]
    if total < 0 or idle < 0:
        return Validity.UNINITIALIZED, None
    if total == 0:
        return (Validity.UNKNOWN if idle == 0 else Validity.INVALID), None
    if idle > total:
        return Validity.INVALID, None
    return Validity.VALID, 100.0 * ((total - idle) / total)


class DataGateway:
    """One instance per preview process; group locks serialize bounded acquisition."""
    def __init__(
        self, *, registry: DataRegistry | None = None, fixture_path=None,
        computing_reader=None, storage_reader=None, network_reader=None,
        clock=monotonic_ns, wall_clock=utc_now, sdh_consumer=None, profile_reader=None,
    ):
        self.registry = registry if registry is not None else load_registry()
        self.generation = uuid4().hex  # Preview process identity, NOT robot Boot ID.
        self._clock = clock
        self._wall_clock = wall_clock
        self._readers = {
            "computing": computing_reader or (lambda: computing.snapshot(include_storage=False)),
            "storage": storage_reader or computing.root_storage,
            "network": network_reader or network.snapshot,
        } if sdh_consumer is None else {}
        self._groups = {}
        for group, ids in LIVE_GROUPS.items():
            entries = [self.registry.entries[data_id] for data_id in ids]
            intervals = {entry["update_interval_ms"] for entry in entries}
            if (len(intervals) != 1 or None in intervals
                    or any(entry["update_policy"] != "PERIODIC" for entry in entries)):
                raise ValueError("Preview LIVE group requires one periodic update interval: " + group)
            self._groups[group] = GroupCache(intervals.pop())
        options = {} if fixture_path is None else {"path": fixture_path}
        self._fixture = load_test_fixture(self.registry, live_ids=LIVE_IDS, **options)
        self._assignments = {
            data_id: ("LIVE" if data_id in LIVE_IDS else "TEST" if data_id in self._fixture else None)
            for data_id in self.registry.entries
        }
        self._previous_cpu = None  # Only the preceding cumulative counter set.
        self._sdh = sdh_consumer
        self._profile_reader = profile_reader or network.profile_status

    def start(self):
        if self._sdh is not None:
            self._sdh.start()

    def close(self):
        if self._sdh is not None:
            self._sdh.close()

    def registry_payload(self):
        return {
            "preview_generation": self.generation,
            "registry": {
                "schema_version": SCHEMA_VERSION,
                "registry_revision": self.registry.revision,
                "parameters": [dict(entry) for entry in self.registry.entries.values()],
            },
            "assignments": dict(self._assignments),
            "groups": [
                {"id": group, "mode": "PERIODIC", "interval_ms": state.interval_ms,
                 "data_ids": list(LIVE_GROUPS[group])}
                for group, state in self._groups.items()
            ] + [{"id": "test", "mode": "STATIC", "interval_ms": None, "data_ids": list(self._fixture)}],
        }

    def _record(self, data_id, value, provenance, producer, ns, received, validity=None):
        state = validity if validity is not None else (Validity.UNKNOWN if value is None else Validity.VALID)
        if state is Validity.UNINITIALIZED:
            return make_record(self.registry, data_id, validity=state, source=Source.LIVE,
                               provenance=provenance, producer=producer)
        try:
            return make_record(self.registry, data_id, value=value, validity=state,
                               source=Source.LIVE, provenance=provenance, producer=producer,
                               received_time=received, received_monotonic_ns=ns)
        except ValueError:
            # Rejected values must not be visible as observations.
            return make_record(self.registry, data_id, validity=Validity.INVALID,
                               source=Source.LIVE, provenance=provenance, producer=producer,
                               received_time=received, received_monotonic_ns=ns)

    def _normalized(self, data_id, value, provenance, producer, ns, received, normalizer):
        try:
            value = normalizer(value)
        except (ValueError, TypeError, OverflowError):
            return self._record(data_id, None, provenance, producer, ns, received, Validity.INVALID)
        return self._record(data_id, value, provenance, producer, ns, received)

    def _cpu_records(self, raw, ns, received):
        try:
            current = cpu_counters(raw)
        except ValueError:
            current = None
            base_state = Validity.INVALID
        else:
            base_state = Validity.UNKNOWN if current is None else Validity.UNINITIALIZED
        before = self._previous_cpu
        self._previous_cpu = current
        states = {}
        if current is not None and before is not None:
            # A reset invalidates the entire previous baseline, not just one core.
            if any(c[0] < before[k][0] or c[1] < before[k][1]
                   for k, c in current.items() if k in before):
                before = None
            if before is not None:
                for key, after in current.items():
                    states[key] = cpu_percent(before[key], after) if key in before else (Validity.UNINITIALIZED, None)
        if any(state is Validity.INVALID for state, _ in states.values()):
            # An impossible delta leaves no trustworthy baseline for the next sample.
            self._previous_cpu = None
        total_state, total = states.get("cpu", (base_state if not states else Validity.UNKNOWN, None))
        cores = {key: value for key, (state, value) in states.items() if key != "cpu"}
        core_states = [state for key, (state, _) in states.items() if key != "cpu"]
        if Validity.INVALID in core_states:
            core_state, cores = Validity.INVALID, None
        elif core_states and any(state is Validity.VALID for state in core_states):
            core_state = Validity.VALID  # Unavailable individual core values stay null.
        elif core_states and all(state is Validity.UNINITIALIZED for state in core_states):
            core_state, cores = Validity.UNINITIALIZED, None
        else:
            core_state, cores = (base_state if not states else Validity.UNKNOWN), None
        return (
            self._record("system.cpu.utilization", total, Provenance.CALCULATED, "linux.cpu", ns, received, total_state),
            self._record("system.cpu.cores", cores, Provenance.CALCULATED, "linux.cpu", ns, received, core_state),
        )

    def _computing_records(self, raw, ns, received):
        if not isinstance(raw, dict):
            raise DataUnavailable("Invalid computing source snapshot")
        def direct(id, value, producer, provenance=Provenance.REPORTED):
            return self._record(id, value, provenance, producer, ns, received)
        model = raw.get("model")
        uptime = raw.get("uptime_seconds")
        uptime_state = Validity.INVALID if uptime is not None and not nonnegative_number(uptime) else None
        records = [
            direct("system.identity.model", model if not isinstance(model, str) or model.strip() else None, "linux.model"),
            self._record("system.uptime", None if uptime_state else uptime, Provenance.REPORTED,
                         "linux.uptime", ns, received, uptime_state),
            *self._cpu_records(raw.get("cpu_times"), ns, received),
            direct("system.cpu.temperature", raw.get("temperature_c"), "linux.thermal", Provenance.MEASURED),
            self._normalized("system.cpu.load_average", raw.get("load_average"), Provenance.REPORTED, "linux.load", ns, received, normalize_load),
            self._normalized("system.cooling.fan_speed", raw.get("fan_rpm"), Provenance.MEASURED, "linux.hwmon", ns, received, normalize_fan),
        ]
        memory = raw.get("memory")
        for id, key in (
            ("system.memory.total", "total_bytes"), ("system.memory.available", "available_bytes"),
            ("system.memory.swap.total", "swap_total_bytes"), ("system.memory.swap.free", "swap_free_bytes"),
        ):
            value = memory.get(key) if isinstance(memory, dict) else None
            state = Validity.INVALID if (memory is not None and not isinstance(memory, dict)) or (
                value is not None and (type(value) is not int or value < 0)) else None
            if isinstance(memory, dict) and key in ("available_bytes", "swap_free_bytes"):
                total = memory.get("total_bytes" if key == "available_bytes" else "swap_total_bytes")
                if type(value) is int and type(total) is int and value > total:
                    state = Validity.INVALID
            records.append(self._record(id, None if state else value, Provenance.REPORTED, "linux.memory", ns, received, state))
        return tuple(records)

    def _storage_records(self, raw, ns, received):
        records = []
        for id, field in (
            ("system.storage.total", "total_bytes"), ("system.storage.free", "free_bytes"),
            ("system.storage.used", "used_bytes"),
        ):
            value = raw.get(field) if isinstance(raw, dict) else None
            state = Validity.INVALID if (raw is not None and not isinstance(raw, dict)) or (
                value is not None and (type(value) is not int or value < 0)) else None
            if isinstance(raw, dict) and field != "total_bytes":
                total = raw.get("total_bytes")
                if type(value) is int and type(total) is int and value > total:
                    state = Validity.INVALID
            records.append(self._record(id, None if state else value, Provenance.REPORTED, "linux.filesystem", ns, received, state))
        return tuple(records)

    def _network_records(self, raw, ns, received):
        if not isinstance(raw, dict):
            raise DataUnavailable("Invalid network source snapshot")
        return (self._normalized("network.interfaces", raw.get("interfaces"), Provenance.REPORTED,
                                 "linux.network", ns, received, normalize_network),
                self._normalized("network.profile", raw.get("profile"), Provenance.REPORTED,
                                 "network.management", ns, received, normalize_profile))

    def _live_snapshot(self, group):
        cache = self._groups[group]
        with cache.lock:
            now = self._clock()
            due = cache.last_attempt_ns is None or now - cache.last_attempt_ns >= cache.interval_ms * 1_000_000
            if due:
                try:
                    raw = self._readers[group]()
                    received_ns, received = self._clock(), self._wall_clock()
                    normalize = {
                        "computing": self._computing_records, "storage": self._storage_records,
                        "network": self._network_records,
                    }[group]
                    records = normalize(raw, received_ns, received)
                    if tuple(r.data_id for r in records) != LIVE_GROUPS[group]:
                        raise DataUnavailable("Incomplete LIVE group")
                    cache.records, cache.failed = records, False
                    cache.sample_sequence += 1
                except Exception:
                    if not cache.failed:
                        LOG.exception("Preview data acquisition failed: %s", group)
                    cache.records, cache.failed = None, True
                    if group == "computing":
                        self._previous_cpu = None
                finally:
                    cache.last_attempt_ns = self._clock()
            if cache.failed or cache.records is None:
                raise DataUnavailable("LIVE group unavailable")
            published_ns, published = self._clock(), self._wall_clock()
            return cache.sample_sequence, [r.snapshot(self.registry, now_ns=published_ns, publication_time=published) for r in cache.records]

    def _sdh_snapshot(self, group):
        cache = self._groups[group]
        with cache.lock:
            now = self._clock()
            # Network Management still owns the verified profile. Read only
            # that redacted view, never network.snapshot() or OS interfaces.
            if group == "network" and (cache.last_attempt_ns is None or
                    now - cache.last_attempt_ns >= cache.interval_ms * 1_000_000):
                try:
                    raw = self._profile_reader()
                    cache.records = (self._normalized("network.profile", raw, Provenance.REPORTED,
                        "network.management", self._clock(), self._wall_clock(), normalize_profile),)
                except Exception:
                    if not cache.failed:
                        LOG.exception("Network profile view unavailable")
                    cache.records = (self._record("network.profile", None, Provenance.REPORTED,
                        "network.management", self._clock(), self._wall_clock(), Validity.UNKNOWN),)
                    cache.failed = True
                else:
                    cache.failed = False
                cache.last_attempt_ns = self._clock()
            frame, available, now = self._sdh.view()
            if frame is None and group != "network":
                raise DataUnavailable("SDH initial snapshot unavailable")
            records = []
            for data_id in LIVE_GROUPS[group]:
                if data_id == "network.profile":
                    records.append(cache.records[0].snapshot(self.registry, now_ns=now,
                                                             publication_time=self._wall_clock()))
                elif frame is None:
                    records.append(make_record(self.registry, data_id).snapshot(self.registry, now_ns=now))
                else:
                    try:
                        records.append(frame.record(data_id, self.registry, now, available))
                    except (ValueError, KeyError) as error:
                        raise DataUnavailable("Invalid SDH projection") from error
            # Web view sequence never resets on SDH restart. Only new source
            # publication, loss/recovery, profile refresh or validity change
            # advances it. The source receipt/publication times remain intact.
            key = (None if frame is None else (frame.generation, frame.version, frame.publication_ns),
                   available, cache.last_attempt_ns, tuple(r["validity"] for r in records))
            if key != cache.sdh_key:
                cache.sample_sequence += 1
                cache.sdh_key = key
            return cache.sample_sequence, records

    def snapshot(self, group):
        if group == "test":
            sequence = 1  # Static fixture has one sample per generation.
            now, published = self._clock(), self._wall_clock()
            records = [r.snapshot(self.registry, now_ns=now, publication_time=published)
                       for r in self._fixture.values()]
        elif group in self._groups:
            sequence, records = (self._sdh_snapshot(group) if self._sdh is not None
                                 else self._live_snapshot(group))
        else:
            raise UnknownGroup(group)
        return {
            "preview_generation": self.generation,
            "registry_revision": self.registry.revision,
            "group": group,
            "sample_sequence": sequence,
            "records": records,
        }
