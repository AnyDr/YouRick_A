"""Read-only HUD projection: SDH is the only LIVE State source."""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from threading import Lock
from time import monotonic_ns
from types import MappingProxyType
from uuid import uuid4

from app.data_registry import DataRegistry, SCHEMA_VERSION, load_registry
from app.gateways.sdh_consumer import evidence_key

# Delivery groups are not producer groups. Their policies and interval come
# from the canonical Registry; all IDs in each group must agree.
LIVE_GROUPS = MappingProxyType({
    "computing": (
        "system.uptime", "system.cpu.utilization", "system.cpu.cores",
        "system.cpu.temperature", "system.cpu.load_average", "system.cooling.fan_speed",
        "system.memory.available", "system.memory.swap.free",
    ),
    "identity": ("system.identity.model", "system.memory.total", "system.memory.swap.total"),
    "safety": ("system.safety.status",),
    "storage": ("system.storage.free", "system.storage.used"),
    "storage_capacity": ("system.storage.total",),
    "network": ("network.interfaces",),
    "network_profile": ("network.profile",),
    "program": ("robot.program.status",),
    "vision": tuple(f"camera.cam{i:02}.status" for i in range(1, 6)),
    "vision_configuration": ("vision.configuration.capture_preset",),
    "storage_service": ("storage.service.status",),
    "storage_service_capacity": ("storage.service.capacity",),
    "dji_battery": ("power.battery.dji.soc", "power.battery.dji.voltage", "power.battery.dji.current", "power.battery.dji.temperature", "power.battery.dji.power",),
    "motion_velocity": ("motion.velocity.x.measured", "motion.velocity.y.measured", "motion.yaw_rate.measured", "motion.wheel.fr.rpm.measured", "motion.wheel.fl.rpm.measured", "motion.wheel.rl.rpm.measured", "motion.wheel.rr.rpm.measured", "motion.wheels.esc", "motion.odometry.encoder_pose",),
    "motion_imu": ("motion.dji.imu.acceleration.x", "motion.dji.imu.angular_velocity.x", "motion.dji.imu.acceleration.y", "motion.dji.imu.angular_velocity.y", "motion.dji.imu.acceleration.z", "motion.dji.imu.angular_velocity.z", "motion.dji.attitude.roll", "motion.dji.attitude.pitch", "motion.dji.attitude.yaw",),
    "motion_diagnostics": ("motion.propulsion.status",),
})
LIVE_IDS = frozenset(data_id for ids in LIVE_GROUPS.values() for data_id in ids)
_GROUP_PRODUCERS = {
    "computing": "system.monitor.computing", "identity": "system.monitor.computing",
    "safety": "system.safety.monitor", "storage": "system.monitor.storage",
    "storage_capacity": "system.monitor.storage", "network": "system.monitor.network",
    "network_profile": "network.management.profile", "program": "robot.logic.program",
    "vision_configuration": "vision.configuration",
    "storage_service": "storage.service.status",
    "storage_service_capacity": "storage.service.capacity",
    "dji_battery": "motion.propulsion.battery",
    "motion_velocity": "motion.propulsion.velocity",
    "motion_imu": "motion.propulsion.imu",
    "motion_diagnostics": "motion.propulsion.diagnostics",
}
SDH_PRODUCERS = MappingProxyType({
    **{data_id: _GROUP_PRODUCERS[group]
       for group, ids in LIVE_GROUPS.items() if group != "vision" for data_id in ids},
    **{f"camera.cam{i:02}.status":
       f"vision.camera.cam{i:02}" if i < 5 else "vision.video.cam05" for i in range(1, 6)}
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
    sample_sequence: int = 0
    sdh_key: tuple | None = None


def utc_now():
    return datetime.now(timezone.utc)


class DataGateway:
    """One instance per preview process; consume SDH without local OS acquisition."""
    def __init__(
        self, *, sdh_consumer, registry: DataRegistry | None = None,
        clock=monotonic_ns, wall_clock=utc_now,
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

    def _sdh_snapshot(self, group):
        cache = self._groups[group]
        with cache.lock:
            frame, available, now = self._sdh.view()
            if frame is None:
                raise DataUnavailable("SDH initial snapshot unavailable")
            ids = LIVE_GROUPS[group]
            try:
                records = [frame.record(data_id, self.registry, now, available) for data_id in ids]
            except (ValueError, KeyError) as error:
                raise DataUnavailable("Invalid SDH projection") from error
            # Group-local evidence only; no unrelated SDH version or HTTP read
            # can create a new source receipt or advance the sample cursor.
            key = (evidence_key(frame, ids, available), tuple(r["validity"] for r in records))
            if key != cache.sdh_key:
                cache.sample_sequence += 1
                cache.sdh_key = key
            return cache.sample_sequence, records

    def storage_observation(self):
        """One coherent SDH frame for the unauthenticated boolean readiness check."""
        frame, available, now = self._sdh.view()
        if frame is None:
            raise DataUnavailable("SDH initial snapshot unavailable")
        ids = LIVE_GROUPS["storage_capacity"] + LIVE_GROUPS["storage"]
        try:
            return [frame.record(data_id, self.registry, now, available) for data_id in ids]
        except (ValueError, KeyError) as error:
            raise DataUnavailable("Invalid storage projection") from error

    def camera_availability(self):
        """Public coarse observation, not camera data or execution authority."""
        frame, available, now = self._sdh.view()
        if frame is None:
            return {"inspection":"UNKNOWN","course":"UNKNOWN","ready":None}
        records = [frame.record(i,self.registry,now,available) for i in LIVE_GROUPS["vision"]]
        def aggregate(rows):
            known=ready=0
            for row in rows:
                if (row["source"]!="LIVE" or row["validity"]!="VALID" or row["provenance"]!="REPORTED"
                        or not isinstance(row["value"],dict)):
                    continue
                value=row["value"]
                if type(value.get("owns_device")) is not bool or not isinstance(value.get("state"),str):
                    continue
                known+=1
                ready+=value["owns_device"] and value["state"]=="READY"
            return ("READY" if ready==len(rows) else "PARTIAL" if ready else "UNAVAILABLE" if known else "UNKNOWN",
                    ready if known else None)
        inspection, i = aggregate(records[:4])
        course, c = aggregate(records[4:])
        return {"inspection":inspection,"course":course,"ready":(i or 0)+(c or 0) if i is not None or c is not None else None}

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
