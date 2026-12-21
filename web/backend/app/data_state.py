"""Logical data state and freshness, independent of transport, devices and authority."""
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from enum import StrEnum
from time import monotonic_ns

from app.data_registry import DataRegistry, MAX_SAFE_INTEGER


class Validity(StrEnum):
    VALID = "VALID"
    STALE = "STALE"
    SIGNAL_LOST = "SIGNAL_LOST"
    UNKNOWN = "UNKNOWN"
    INVALID = "INVALID"
    UNAVAILABLE = "UNAVAILABLE"
    UNINITIALIZED = "UNINITIALIZED"


class Source(StrEnum):
    LIVE = "LIVE"
    TEST = "TEST"


class Provenance(StrEnum):
    MEASURED = "MEASURED"
    CALCULATED = "CALCULATED"
    REPORTED = "REPORTED"
    CONFIRMED_APPLIED = "CONFIRMED_APPLIED"
    FIXTURE = "FIXTURE"


_VALUE_STATES = frozenset({Validity.VALID, Validity.STALE, Validity.SIGNAL_LOST})


def utc_time(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("Timestamp must be timezone aware or null")
    return value.astimezone(timezone.utc)


def timestamp(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def nonnegative_integer(value: object) -> bool:
    return type(value) is int and value >= 0


@dataclass(frozen=True)
class DataRecord:
    """Construct via make_record; keep the local monotonic clock out of wire data."""

    data_id: str
    _value: object
    validity: Validity
    source: Source | None
    provenance: Provenance | None
    producer: str | None
    measurement_time: datetime | None
    received_time: datetime | None
    received_monotonic_ns: int | None
    measurement_age_at_receipt_ms: int | None

    @property
    def value(self) -> object:
        # Keep structured values isolated from input and consumer mutation.
        return deepcopy(self._value)

    def mark_signal_lost(self) -> "DataRecord":
        """An explicit producer-loss event latches loss in the replacement record."""
        if self.source is not Source.LIVE:
            raise ValueError("SIGNAL_LOST requires a configured LIVE source")
        return replace(self, validity=Validity.SIGNAL_LOST)

    def ages(self, now_ns: int) -> tuple[int | None, int | None]:
        if not nonnegative_integer(now_ns):
            raise ValueError("Expected local monotonic nanoseconds")
        if self.received_monotonic_ns is None:
            return None, None
        if now_ns < self.received_monotonic_ns:
            raise ValueError("Monotonic clock domain/epoch mismatch")
        received_age = (now_ns - self.received_monotonic_ns) // 1_000_000
        measure_age = self.measurement_age_at_receipt_ms
        if measure_age is not None:
            measure_age += received_age
        if received_age > MAX_SAFE_INTEGER or (measure_age is not None and measure_age > MAX_SAFE_INTEGER):
            raise ValueError("Age exceeds the exact JSON integer range")
        return measure_age, received_age

    def snapshot(
        self, registry: DataRegistry, *, now_ns: int | None = None,
        publication_time: datetime | None = None,
    ) -> dict:
        """Evaluate at read time. Neither publication nor heartbeat changes receipt."""
        entry = registry.entries.get(self.data_id)
        if entry is None:
            raise ValueError(f"Unregistered Data ID: {self.data_id}")
        measurement_age, received_age = self.ages(monotonic_ns() if now_ns is None else now_ns)
        validity = self.validity
        limit = entry["freshness_limit_ms"]
        # The receipt clock bounds silence when actual measurement age is unknown.
        # It never claims to establish the physical age of a remote measurement.
        effective_age = measurement_age if measurement_age is not None else received_age
        if (self.source is Source.LIVE and validity is Validity.VALID
                and limit is not None and effective_age is not None and effective_age >= limit):
            validity = Validity.STALE
        return {
            "id": self.data_id,
            "value": self.value,
            "validity": validity.value,
            "source": self.source.value if self.source is not None else None,
            "provenance": self.provenance.value if self.provenance is not None else None,
            "producer": self.producer,
            "measurement_time": timestamp(self.measurement_time),
            "received_time": timestamp(self.received_time),
            "publication_time": timestamp(utc_time(publication_time)),
            "age_ms": measurement_age,
            "received_age_ms": received_age,
        }


def make_record(
    registry: DataRegistry, data_id: str, *, value: object = None,
    validity: Validity = Validity.UNINITIALIZED, source: Source | None = None,
    provenance: Provenance | None = None, producer: str | None = None,
    measurement_time: datetime | None = None, received_time: datetime | None = None,
    received_monotonic_ns: int | None = None,
    measurement_age_at_receipt_ms: int | None = None,
) -> DataRecord:
    """Validate an explicit producer record; never infer authority or fabricate times.

    A producer/adapter supplies receipt clock for received LIVE values. Measurement
    age is optional and usable only when already established by that source.
    TEST assignment/allowlisting is a separate fixture-loader responsibility.
    """
    registry.validate_value(data_id, value)
    validity = Validity(validity)
    source = Source(source) if source is not None else None
    provenance = Provenance(provenance) if provenance is not None else None
    if producer is not None and (not isinstance(producer, str) or not producer.strip()):
        raise ValueError("Producer must be a nonempty string or null")
    if validity in (Validity.VALID, Validity.STALE) and value is None:
        raise ValueError(f"{validity} requires a value")
    if validity not in _VALUE_STATES and value is not None:
        raise ValueError(f"{validity} must not present a value")
    if source is None:
        if (provenance is not None or producer is not None or value is not None
                or validity in _VALUE_STATES):
            raise ValueError("An unassigned source cannot provide a value or signal loss")
    elif not producer:
        raise ValueError("An assigned source requires a producer")
    if source is Source.LIVE:
        if provenance is Provenance.FIXTURE or (value is not None and provenance is None):
            raise ValueError("LIVE values require non-fixture provenance")
        if value is not None and received_monotonic_ns is None:
            raise ValueError("LIVE values require the local receipt clock")
    if source is Source.TEST:
        if provenance is not Provenance.FIXTURE:
            raise ValueError("TEST requires FIXTURE provenance")
        if validity in (Validity.STALE, Validity.SIGNAL_LOST):
            raise ValueError("Static TEST data cannot become STALE or SIGNAL_LOST")
    if received_monotonic_ns is not None and not nonnegative_integer(received_monotonic_ns):
        raise ValueError("Receipt clock must be nonnegative monotonic nanoseconds")
    if measurement_age_at_receipt_ms is not None:
        if (not nonnegative_integer(measurement_age_at_receipt_ms)
                or measurement_age_at_receipt_ms > MAX_SAFE_INTEGER
                or received_monotonic_ns is None or value is None):
            raise ValueError("Measurement age requires a received value and known age")
    if source is not Source.LIVE and (
        measurement_time is not None or measurement_age_at_receipt_ms is not None
    ):
        raise ValueError("Only LIVE data may carry actual measurement time/age")
    if received_time is not None and received_monotonic_ns is None:
        raise ValueError("Receipt timestamp requires a local receipt clock")
    if validity is Validity.UNINITIALIZED and (
        received_monotonic_ns is not None or measurement_time is not None
    ):
        raise ValueError("Uninitialized data has not received a sample")
    return DataRecord(
        data_id, deepcopy(value), validity, source, provenance, producer,
        utc_time(measurement_time), utc_time(received_time),
        received_monotonic_ns, measurement_age_at_receipt_ms,
    )
