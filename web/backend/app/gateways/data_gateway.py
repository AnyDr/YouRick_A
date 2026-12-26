"""Read-only HUD projection; SDH telemetry and the independent Network Management profile."""
from dataclasses import dataclass, field
from datetime import datetime, timezone
import logging
from threading import Lock
from time import monotonic_ns
from types import MappingProxyType
from uuid import uuid4

from app.api.network import profile_status
from app.data_registry import DataRegistry, SCHEMA_VERSION, load_registry
from app.data_state import DataRecord, Provenance, Source, Validity, make_record
from app.gateways.sdh_consumer import evidence_key

LOG = logging.getLogger(__name__)
LIVE_GROUPS = MappingProxyType({
    "computing": (
        "system.identity.model", "system.uptime", "system.cpu.utilization",
        "system.cpu.cores", "system.cpu.temperature", "system.cpu.load_average",
        "system.cooling.fan_speed", "system.memory.total", "system.memory.available",
        "system.memory.swap.total", "system.memory.swap.free",
        "system.safety.status", # same HUD cadence; independently owned by SSM
    ),
    "storage": ("system.storage.total", "system.storage.free", "system.storage.used"),
    "network": ("network.interfaces", "network.profile"),
    "program": ("robot.program.status",),
})
LIVE_IDS = frozenset(data_id for ids in LIVE_GROUPS.values() for data_id in ids)
SDH_PRODUCERS = MappingProxyType({
    data_id: ("system.safety.monitor" if data_id == "system.safety.status" else
              "robot.logic.program" if data_id == "robot.program.status" else "system.monitor." + group)
    for group, ids in LIVE_GROUPS.items() for data_id in ids if data_id != "network.profile"
})


class DataUnavailable(RuntimeError):
    """The preview gateway/group cannot provide trustworthy data."""


class UnknownGroup(ValueError):
    """Not a configured data group."""


@dataclass
class GroupCache:
    interval_ms: int | None
    mode: str
    lock: Lock = field(default_factory=Lock)
    records: tuple[DataRecord, ...] | None = None
    last_attempt_ns: int | None = None
    failed: bool = False
    sample_sequence: int = 0
    sdh_key: tuple | None = None


def utc_now():
    return datetime.now(timezone.utc)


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


class DataGateway:
    """One instance per preview process; consume SDH without local OS acquisition."""
    def __init__(
        self, *, sdh_consumer, registry: DataRegistry | None = None,
        clock=monotonic_ns, wall_clock=utc_now, profile_reader=None,
    ):
        if sdh_consumer is None:
            raise ValueError("Explicit SDH consumer required")
        self.registry = registry if registry is not None else load_registry()
        self.generation = uuid4().hex  # Preview process identity, NOT robot Boot ID.
        self._clock = clock
        self._wall_clock = wall_clock
        self._groups = {}
        for group, ids in LIVE_GROUPS.items():
            entries = [self.registry.entries[data_id] for data_id in ids]
            intervals = {entry["update_interval_ms"] for entry in entries}
            modes = {entry["update_policy"] for entry in entries}
            if len(modes) != 1 or len(intervals) != 1:
                raise ValueError("Mixed LIVE group policy: " + group)
            mode, interval = modes.pop(), intervals.pop()
            if not ((mode == "PERIODIC" and interval is not None) or
                    (mode == "ON_CHANGE" and interval is None)):
                raise ValueError("Unsupported LIVE group policy: " + group)
            self._groups[group] = GroupCache(interval, mode)
        self._assignments = {
            data_id: ("LIVE" if data_id in LIVE_IDS else None)
            for data_id in self.registry.entries
        }
        self._sdh = sdh_consumer
        self._profile_reader = profile_reader or profile_status

    def watch(self, group, notify):
        if self._groups[group].mode != "ON_CHANGE":
            raise ValueError("Not an event-driven group")
        return self._sdh.watch(LIVE_GROUPS[group], notify)

    def start(self):
        self._sdh.start()

    def close(self):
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
                {"id": group, "mode": state.mode, "interval_ms": state.interval_ms,
                 "data_ids": list(LIVE_GROUPS[group])}
                for group, state in self._groups.items()
            ],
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

    def _sdh_snapshot(self, group):
        cache = self._groups[group]
        with cache.lock:
            now = self._clock()
            # Network Management still owns the verified profile. Read only
            # that redacted view; OS interface acquisition belongs to SDH.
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
            # Source identity/receipt evidence belongs to this group, not
            # to unrelated global SDH updates or announcement timestamps.
            # The legacy Network root-view sample remains distinct until TD-05.
            ids = tuple(data_id for data_id in LIVE_GROUPS[group] if data_id in SDH_PRODUCERS)
            key = (evidence_key(frame, ids, available), cache.last_attempt_ns,
                   tuple(r["validity"] for r in records))
            if key != cache.sdh_key:
                cache.sample_sequence += 1
                cache.sdh_key = key
            return cache.sample_sequence, records

    def snapshot(self, group):
        if group in self._groups:
            sequence, records = self._sdh_snapshot(group)
        else:
            raise UnknownGroup(group)
        return {
            "preview_generation": self.generation,
            "registry_revision": self.registry.revision,
            "group": group,
            "sample_sequence": sequence,
            "records": records,
        }
