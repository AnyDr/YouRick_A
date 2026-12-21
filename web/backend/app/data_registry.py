"""Shared registry reader and logical value validation; no data acquisition or authority."""
from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
from types import MappingProxyType
from typing import Mapping

REGISTRY_PATH = Path(__file__).resolve().parents[3] / "contracts" / "data_registry.json"
SCHEMA_VERSION = 1
MAX_SAFE_INTEGER = 2**53 - 1  # Browser JSON numbers must preserve exact integers.
IDENTIFIER = re.compile(r"[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+")
DATA_TYPES = frozenset({"boolean", "integer", "float", "string", "enum", "object"})
UPDATE_POLICIES = frozenset({"PERIODIC", "ON_CHANGE", "ON_DELTA", "ON_EVENT", "DISABLED"})
# This is a label, NOT an authorization check. Other policies require a later contract.
ACCESS_POLICIES = frozenset({"PREVIEW_READ"})
REQUIRED_FIELDS = frozenset({
    "id", "owner", "type", "unit", "update_policy", "update_interval_ms",
    "freshness_limit_ms", "access_policy", "schema_version",
})


def positive_integer(value: object) -> bool:
    return type(value) is int and 0 < value <= MAX_SAFE_INTEGER


def identifier(value: object) -> bool:
    return isinstance(value, str) and IDENTIFIER.fullmatch(value) is not None


def unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def reject_constant(value: str) -> None:
    raise ValueError(f"Non-JSON numeric constant: {value}")


def json_value(value: object) -> bool:
    """Accept only interoperable, finite JSON values, including nested arrays."""
    if value is None or type(value) in (str, bool):
        return True
    if type(value) is int:
        return abs(value) <= MAX_SAFE_INTEGER
    if type(value) is float:
        return math.isfinite(value)
    if type(value) is list:
        return all(json_value(item) for item in value)
    if type(value) is dict:
        return all(type(key) is str and json_value(item) for key, item in value.items())
    return False


@dataclass(frozen=True)
class DataRegistry:
    revision: int
    entries: Mapping[str, Mapping[str, object]]

    def validate_value(self, data_id: str, value: object) -> object:
        """Validate without coercion. Null means absence, not validity or permission."""
        if not isinstance(data_id, str) or data_id not in self.entries:
            raise ValueError(f"Unregistered Data ID: {data_id!r}")
        entry = self.entries[data_id]
        if value is None:
            return None
        kind = entry["type"]
        valid = (
            (kind == "boolean" and type(value) is bool)
            or (kind == "integer" and type(value) is int and json_value(value))
            or (kind == "float" and type(value) in (int, float) and json_value(value))
            or (kind == "string" and type(value) is str)
            or (kind == "enum" and type(value) is str and value in entry["enum_values"])
            or (kind == "object" and type(value) is dict and json_value(value))
        )
        if not valid:
            raise ValueError(f"{data_id}: expected {kind} or null")
        return value


def validate_entry(entry: object) -> Mapping[str, object]:
    if not isinstance(entry, dict):
        raise ValueError("Registry parameter must be an object")
    data_id = entry.get("id")
    fields = REQUIRED_FIELDS | ({"enum_values"} if entry.get("type") == "enum" else set())
    if set(entry) != fields:
        raise ValueError(f"{data_id!r}: missing or unexpected metadata fields")
    if not identifier(data_id) or not identifier(entry["owner"]):
        raise ValueError(f"{data_id!r}: invalid Data ID or owner")
    for field, allowed in (
        ("type", DATA_TYPES), ("update_policy", UPDATE_POLICIES),
        ("access_policy", ACCESS_POLICIES),
    ):
        if not isinstance(entry[field], str) or entry[field] not in allowed:
            raise ValueError(f"{data_id}: unsupported {field}")
    if type(entry["schema_version"]) is not int or entry["schema_version"] != SCHEMA_VERSION:
        raise ValueError(f"{data_id}: unsupported parameter schema version")
    unit = entry["unit"]
    if unit is not None and (not isinstance(unit, str) or not unit.strip()):
        raise ValueError(f"{data_id}: unit must be a nonempty string or null")
    for field in ("update_interval_ms", "freshness_limit_ms"):
        if entry[field] is not None and not positive_integer(entry[field]):
            raise ValueError(f"{data_id}: {field} must be a positive integer or null")
    if entry["update_policy"] == "PERIODIC" and (
        entry["update_interval_ms"] is None or entry["freshness_limit_ms"] is None
    ):
        raise ValueError(f"{data_id}: periodic parameters require both intervals")
    result = dict(entry)
    if entry["type"] == "enum":
        values = entry["enum_values"]
        if (not isinstance(values, list) or not values
                or not all(isinstance(v, str) and v.strip() for v in values)
                or len(set(values)) != len(values)):
            raise ValueError(f"{data_id}: enum_values must be unique nonempty strings")
        result["enum_values"] = tuple(values)
    return MappingProxyType(result)


def load_registry(path: Path = REGISTRY_PATH) -> DataRegistry:
    """Fail closed on malformed or unsupported metadata; no implicit defaults."""
    with path.open(encoding="utf-8") as file:
        document = json.load(file, object_pairs_hook=unique_object, parse_constant=reject_constant)
    if not isinstance(document, dict) or set(document) != {
        "schema_version", "registry_revision", "parameters"
    }:
        raise ValueError("Invalid registry header")
    if type(document["schema_version"]) is not int or document["schema_version"] != SCHEMA_VERSION:
        raise ValueError("Unsupported registry schema version")
    if not positive_integer(document["registry_revision"]):
        raise ValueError("Invalid registry revision")
    if not isinstance(document["parameters"], list) or not document["parameters"]:
        raise ValueError("Registry parameters must be a nonempty list")
    entries = {}
    for raw in document["parameters"]:
        entry = validate_entry(raw)
        data_id = entry["id"]
        if data_id in entries:
            raise ValueError(f"Duplicate Data ID: {data_id}")
        entries[data_id] = entry
    return DataRegistry(document["registry_revision"], MappingProxyType(entries))
