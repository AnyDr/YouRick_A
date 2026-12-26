"""Explicit synthetic SDH view for isolated Web tests only, never a runtime source."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from time import monotonic_ns

from app.gateways.data_gateway import DataGateway, SDH_PRODUCERS
from app.gateways.sdh_consumer import Frame

VALUES = {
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
}


def utc_now():
    return datetime.now(timezone.utc)


def profile():
    return {"active": "development", "confirmed": "development", "phase": "STABLE"}


class FixtureSdh:
    """Synthetic periodic publications for transport tests, no OS access."""
    def __init__(self, *, clock=monotonic_ns, wall_clock=utc_now):
        self.clock = clock
        self.origin_ns = clock()
        self.origin_utc = wall_clock()
        self.values = deepcopy(VALUES)
        self.available = True
        self.closed = False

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
            value = self.values[data_id]
            provenance = (
                "CALCULATED" if data_id in ("system.cpu.utilization", "system.cpu.cores") else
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
        return Frame("isolated-sdh-fixture", tick+1, publication_ns, records), self.available and not self.closed, now


def fixture_gateway(*, clock=monotonic_ns, wall_clock=utc_now, source=None,
                    profile_reader=profile, **kwargs):
    if source is None:
        source = FixtureSdh(clock=clock, wall_clock=wall_clock)
    return DataGateway(sdh_consumer=source, clock=clock, wall_clock=wall_clock,
                       profile_reader=profile_reader, **kwargs)


if __name__ == "__main__":
    # Only the existing isolated preview-video acceptance uses this launcher.
    # Do not expose fake telemetry to a deployed or command-capable service.
    import os
    import sys
    from urllib.parse import urlsplit
    from unittest.mock import patch
    from app.serve import main

    origin = urlsplit(os.environ.get("YORIK_PREVIEW_ORIGIN", ""))
    if (sys.argv.count("--host") != 1
            or sys.argv[sys.argv.index("--host")+1] != "127.0.0.1"
            or origin.scheme != "https" or origin.hostname != "127.0.0.1"
            or os.environ.get("YORIK_PREVIEW_NETWORK") != "127.0.0.0/8"
            or any(os.environ.get(key) for key in ("YORIK_VISION_SOCKET", "YORIK_MEDIA_ROOT",
                       "YORIK_PREVIEW_ISOLATED_POWER", "YORIK_PREVIEW_NETWORK_MANAGEMENT",
                       "YORIK_SDH_ROOT"))):
        raise SystemExit("Synthetic SDH is restricted to isolated loopback preview acceptance")
    with patch("app.gateways.sdh_consumer.configured_consumer", side_effect=lambda *_: FixtureSdh()):
        main()
