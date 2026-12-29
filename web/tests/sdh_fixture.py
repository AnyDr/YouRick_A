"""Explicit synthetic SDH view for isolated Web tests only, never a runtime source."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from time import monotonic_ns

from app.gateways.data_gateway import DataGateway, LIVE_IDS, SDH_PRODUCERS
from app.gateways.sdh_consumer import Frame
from static_fixture import load_test_fixture

VALUES = {
    "power.battery.dji.voltage": 11.7,
    "power.battery.dji.current": -0.25,
    "power.battery.dji.temperature": 22.6,
    "power.battery.dji.power": -2.925,
    "motion.wheel.fr.rpm.measured": 0.0,
    "motion.wheel.fl.rpm.measured": 0.0,
    "motion.wheel.rl.rpm.measured": 0.0,
    "motion.wheel.rr.rpm.measured": 0.0,
    "motion.wheels.esc": {},
    "motion.odometry.encoder_pose": {},
    "motion.dji.imu.acceleration.x": 0.0,
    "motion.dji.imu.angular_velocity.x": 0.0,
    "motion.dji.imu.acceleration.y": 0.0,
    "motion.dji.imu.angular_velocity.y": 0.0,
    "motion.dji.imu.acceleration.z": 0.0,
    "motion.dji.imu.angular_velocity.z": 0.0,
    "motion.dji.attitude.roll": 0.0,
    "motion.dji.attitude.pitch": 0.0,
    "motion.dji.attitude.yaw": 0.0,
    "motion.propulsion.status": {},

    "system.safety.status": None,
    "power.battery.dji.soc": 69,
    "motion.velocity.x.measured": 0.18,
    "motion.velocity.y.measured": 0.0,
    "motion.yaw_rate.measured": 0.0,
    "robot.program.status": None,
    "system.identity.model": "Isolated SDH test",
    "system.uptime": 10.1,
    "system.cpu.utilization": 33.5,
    "system.cpu.cores": {"cpu0": 33.5},
    "system.cpu.temperature": 46.5,
    "system.cpu.load_average": {"1m": .2, "5m": .3, "15m": .4},
    "system.cooling.fan_speed": 0,
    "system.memory.total": 1000,
    "system.memory.available": 600,
    "system.memory.swap.total": 0,
    "system.memory.swap.free": 0,
    "system.storage.total": 1000,
    "system.storage.free": 700,
    "system.storage.used": 250,
    "network.interfaces": {"interfaces": []},
    "network.profile": {"active":"development","confirmed":"development","phase":"STABLE","status_revision":"1-2-3-4-5"},
}


def utc_now():
    return datetime.now(timezone.utc)


class FixtureSdh:
    """Synthetic periodic publications for transport tests, no OS access."""
    def __init__(self, *, clock=monotonic_ns, wall_clock=utc_now):
        self.clock = clock
        self.origin_ns = clock()
        self.origin_utc = wall_clock()
        self.values = deepcopy(VALUES)
        self.available = True
        self.closed = False
        self.watchers = {}
        self.receipts = {}

    def watch(self, ids, notify):
        self.watchers[notify] = frozenset(ids)
        return lambda: self.watchers.pop(notify)

    def publish_program(self, value, *, available=True):
        self.publish("robot.program.status", value, available=available)

    def publish(self, data_id, value, *, available=True):
        self.values[data_id] = value
        changed = self.available != available
        self.available = available
        self.receipts[data_id] = (self.clock(), utc_now().isoformat())
        for notify, ids in list(self.watchers.items()):
            if changed or data_id in ids:
                notify()

    def start(self):
        pass

    def close(self):
        self.closed = True

    def view(self):
        now = self.clock()
        tick = (now - self.origin_ns) // 1_000_000_000
        publication_ns = self.origin_ns + tick * 1_000_000_000
        timestamp = (self.origin_utc + timedelta(seconds=tick)).isoformat()
        records = {}
        for data_id, producer in SDH_PRODUCERS.items():
            if data_id not in self.values:
                records[data_id] = {"id": data_id, "value": None, "validity": "UNINITIALIZED",
                    "source": None, "provenance": None, "producer": None, "measurement_time": None,
                    "received_time": None, "publication_time": timestamp, "age_ms": None, "received_age_ms": None}
                continue
            value = self.values[data_id]
            provenance = (
                "CALCULATED" if data_id in ("system.cpu.utilization", "system.cpu.cores") or (producer == "motion.propulsion.velocity" and data_id != "motion.wheels.esc") or data_id == "power.battery.dji.power" else
                "MEASURED" if data_id in ("system.cpu.temperature", "system.cooling.fan_speed") else
                "REPORTED"
            )
            records[data_id] = {
                "id": data_id, "value": value,
                "validity": "UNKNOWN" if value is None else "VALID",
                "source": "LIVE", "provenance": provenance, "producer": producer,
                "measurement_time": None, "received_time": timestamp,
                "publication_time": timestamp, "age_ms": None, "received_age_ms": 0,
            }
        for data_id, (ns, stamp) in self.receipts.items():
            records[data_id].update(received_time=stamp,
                received_age_ms=max(0, publication_ns-ns)//1_000_000)
        return Frame("isolated-sdh-fixture", tick+1, publication_ns, records), self.available and not self.closed, now


class FixtureDataGateway(DataGateway):
    """Static protocol samples exist only in the isolated test harness."""
    def __init__(self, *, fixture_path=None, **kwargs):
        super().__init__(**kwargs)
        options = {} if fixture_path is None else {"path": fixture_path}
        self._fixture = load_test_fixture(self.registry, live_ids=LIVE_IDS, **options)

    def registry_payload(self):
        payload = super().registry_payload()
        payload["assignments"].update({data_id: "TEST" for data_id in self._fixture})
        payload["groups"].append({"id": "test", "mode": "STATIC", "interval_ms": None,
                                  "data_ids": list(self._fixture)})
        return payload

    def snapshot(self, group):
        if group != "test":
            return super().snapshot(group)
        now, published = self._clock(), self._wall_clock()
        return {"preview_generation": self.generation, "registry_revision": self.registry.revision,
                "group": group, "sample_sequence": 1,
                "records": [r.snapshot(self.registry, now_ns=now, publication_time=published)
                            for r in self._fixture.values()]}


def fixture_gateway(*, clock=monotonic_ns, wall_clock=utc_now, source=None, **kwargs):
    if source is None:
        source = FixtureSdh(clock=clock, wall_clock=wall_clock)
    return FixtureDataGateway(sdh_consumer=source, clock=clock, wall_clock=wall_clock, **kwargs)


if __name__ == "__main__":
    raise SystemExit("RETIRED: standalone synthetic HTTPS launcher; fixture import is for isolated tests only")
