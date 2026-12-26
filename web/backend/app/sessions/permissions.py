"""Role-specific read-only State projection; no command or lease authority."""
from app.gateways.data_gateway import DataUnavailable, LIVE_GROUPS
from app.sessions.preview import Role

# Explicit approved current LIVE groups. New groups require a permission decision.
OBSERVER_GROUPS = frozenset({"computing", "storage", "network"})
REGISTRY_PATH = "/api/v1/registry"
LEGACY_REGISTRY_PATH = "/api/v1/development/data/registry"
LEGACY_SNAPSHOT_PREFIX = "/api/v1/development/data/snapshot/"


def observer_rest_allowed(method: str, path: str) -> bool:
    return method == "GET" and (path in (REGISTRY_PATH, LEGACY_REGISTRY_PATH)
                                or path.startswith(LEGACY_SNAPSHOT_PREFIX)
                                and path[len(LEGACY_SNAPSHOT_PREFIX):] in OBSERVER_GROUPS)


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
              if group["id"] in OBSERVER_GROUPS and group["mode"] == "PERIODIC"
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
    if (group not in OBSERVER_GROUPS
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
