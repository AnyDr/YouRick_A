"""Load explicitly assigned static TEST data; never select sources at runtime."""
from collections.abc import Set
import json
from pathlib import Path
from types import MappingProxyType
from typing import Mapping

from app.data_registry import DataRegistry, reject_constant, unique_object
from app.data_state import DataRecord, Provenance, Source, Validity, make_record

FIXTURE_PATH = Path(__file__).resolve().parent / "config" / "test_data.json"
FIXTURE_SCHEMA_VERSION = 1


def load_test_fixture(
    registry: DataRegistry, *, live_ids: Set[str], path: Path = FIXTURE_PATH,
) -> Mapping[str, DataRecord]:
    """Fail atomically if any data is invalid or conflicts with assigned LIVE IDs.

    live_ids must come from the complete producer assignment configuration, NOT
    a list of currently reachable producers. There is deliberately no default
    and no fallback based on source health. This module does not perform source
    assignment, polling, or publish records into runtime state.
    """
    if not isinstance(live_ids, Set) or any(
        not isinstance(data_id, str) or data_id not in registry.entries
        for data_id in live_ids
    ):
        raise ValueError("LIVE assignments must be a set of registered Data IDs")
    with path.open(encoding="utf-8") as file:
        document = json.load(file, object_pairs_hook=unique_object, parse_constant=reject_constant)
    if not isinstance(document, dict) or set(document) != {"schema_version", "values"}:
        raise ValueError("Invalid TEST fixture header")
    if type(document["schema_version"]) is not int or document["schema_version"] != FIXTURE_SCHEMA_VERSION:
        raise ValueError("Unsupported TEST fixture schema version")
    values = document["values"]
    if not isinstance(values, dict):
        raise ValueError("TEST fixture values must be an object keyed by Data ID")
    conflicts = live_ids.intersection(values)
    if conflicts:
        raise ValueError("TEST conflicts with assigned LIVE IDs: " + ", ".join(sorted(conflicts)))
    records = {}
    for data_id, value in values.items():
        records[data_id] = make_record(
            registry, data_id, value=value,
            validity=Validity.VALID, source=Source.TEST,
            provenance=Provenance.FIXTURE, producer="fixture.static",
        )
    return MappingProxyType(records)
