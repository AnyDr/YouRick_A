"""Role-specific read-only State projection; no command or lease authority."""
from app.gateways.data_gateway import DataUnavailable, LIVE_GROUPS
from app.sessions.preview import Role

# Approved read-only Data ID scope, independent of delivery cadence/grouping.
# New Data IDs require a separate owner decision, including new LIVE IDs in
# an existing group. Program and all TEST/unassigned data stay out of scope.
OBSERVER_DATA_IDS = frozenset({
    "system.safety.status", "system.identity.model", "system.uptime",
    "system.cpu.utilization", "system.cpu.cores", "system.cpu.temperature",
    "system.cpu.load_average", "system.cooling.fan_speed", "system.memory.total",
    "system.memory.available", "system.memory.swap.total", "system.memory.swap.free",
    "system.storage.total", "system.storage.free", "system.storage.used",
    "network.interfaces", "network.profile",
    *(f"camera.cam{i:02}.status" for i in range(1, 6)),
    "storage.service.status", "storage.service.capacity", "vision.configuration.capture_preset",
})


def observer_group_allowed(group: str) -> bool:
    ids = LIVE_GROUPS.get(group)
    return bool(ids) and all(data_id in OBSERVER_DATA_IDS for data_id in ids)
REGISTRY_PATH = "/api/v1/registry"
LEGACY_REGISTRY_PATH = "/api/v1/development/data/registry"
LEGACY_SNAPSHOT_PREFIX = "/api/v1/development/data/snapshot/"


def observer_rest_allowed(method: str, path: str) -> bool:
    return method == "GET" and (path in (REGISTRY_PATH, LEGACY_REGISTRY_PATH)
                                or path.startswith(LEGACY_SNAPSHOT_PREFIX)
                                and observer_group_allowed(path[len(LEGACY_SNAPSHOT_PREFIX):]))


def state_allowed(role: Role | None) -> bool:
    return role in (Role.INSPECTOR, Role.OBSERVER, Role.DEVELOPER)


def scoped_generation(generation: str, role: Role | None) -> str:
    # Not a second acquisition generation: this is a stable permission-view
    # identity. A role elevation must not revive the smaller Observer registry.
    return generation + "-observer" if role == Role.OBSERVER else generation


def registry_view(payload: dict, role: Role | None) -> dict:
    if role != Role.OBSERVER:
        return payload
    assignments = payload["assignments"]
    groups = [group for group in payload["groups"]
              if observer_group_allowed(group["id"])
              and tuple(group["data_ids"]) == LIVE_GROUPS[group["id"]]
              and all(assignments.get(id) == "LIVE" for id in group["data_ids"])]
    ids = {id for group in groups for id in group["data_ids"]}
    return {**payload, "preview_generation": scoped_generation(payload["preview_generation"], role),
            "registry": {**payload["registry"], "parameters": [
                entry for entry in payload["registry"]["parameters"] if entry["id"] in ids]},
            "assignments": {id: source for id, source in assignments.items() if id in ids},
            "groups": groups}


def snapshot_view(payload: dict, role: Role | None) -> dict:
    if role != Role.OBSERVER:
        return payload
    group = payload["group"]
    records = payload["records"]
    # Assignment is LIVE even before the first measurement. SDH represents
    # that fact with an empty uninitialized record, not a fabricated producer.
    def live_or_empty(record):
        return record["source"] == "LIVE" or (
            record["source"] is None and record["validity"] == "UNINITIALIZED"
            and all(record[key] is None for key in ("value", "producer", "provenance",
                     "measurement_time", "received_time", "age_ms", "received_age_ms")))
    if (not observer_group_allowed(group)
            or tuple(record["id"] for record in records) != LIVE_GROUPS[group]
            or not all(live_or_empty(record) for record in records)):
        raise DataUnavailable("Observer LIVE group unavailable")
    return {**payload, "preview_generation": scoped_generation(payload["preview_generation"], role)}


def media_record_allowed(role: Role | None, action: str, record=None) -> bool:
    # VISION-DEBT-01: no authoritative current Mission exists in Preview.
    # This is an explicit deny, not a substitute Mission/authority registry.
    # Replace the Observer deny with the server Mission scope at this point,
    # and keep original download forbidden. Never trust a browser Mission ID.
    return (role in (Role.INSPECTOR, Role.DEVELOPER)
            and action in ("metadata", "original", "thumbnail", "playback"))
