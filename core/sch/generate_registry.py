"""Compile the canonical, deliberately small R02.C command registry."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from vision.capture_profiles import OPERATIONAL_PRESETS


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate registry key: {key}")
        result[key] = value
    return result


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def render(path):
    data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_object)
    require(type(data) is dict and set(data) == {"registry_revision", "commands"}
            and type(data["registry_revision"]) is int
            and 1 <= data["registry_revision"] <= 2**32-1, "registry revision")
    commands = data["commands"]
    require(type(commands) is list and len(commands) == 6
            and all(type(c) is dict for c in commands), "R02.C command set")
    by_id = {c.get("id"): c for c in commands}
    require(set(by_id) == {"camera.capture", "motion.stop", "program.transition", "system.power", "vision.preset.select", "network.profile"}, "R02.C command IDs")
    capture, stop, program = by_id["camera.capture"], by_id["motion.stop"], by_id["program.transition"]
    common = {"id", "schema_version", "target", "type", "parameters", "allowed_sources",
              "allowed_roles", "allowed_modes", "lease_required", "required_capabilities",
              "preconditions", "priority", "execution_policy", "admission_window_ms",
              "execution_timeout_ms", "confirmation_policy"}
    power = by_id["system.power"]
    config = by_id["vision.preset.select"]
    network = by_id["network.profile"]
    for c in (capture, stop, program, power, config, network):
        require(set(c) == common and type(c["schema_version"]) is int
                and c["schema_version"] == 1, "command fields/schema")
        require(type(c["admission_window_ms"]) is int and 1 <= c["admission_window_ms"] <= 5000
                and type(c["execution_timeout_ms"]) is int
                and 1 <= c["execution_timeout_ms"] <= 60000, "bounded timing")
    # These are implemented policy variants, not an extensible DSL. Refuse an
    # unsupported change instead of advertising policy the native core ignores.
    require(capture["target"] == "camera" and capture["type"] == "DISCRETE_ACTION"
            and capture["allowed_sources"] == ["OPERATOR"]
            and capture["allowed_roles"] == ["INSPECTOR", "DEVELOPER"]
            and capture["allowed_modes"] == ["MAN"] and capture["lease_required"] is True
            and capture["required_capabilities"] == ["camera.capture"]
            and capture["preconditions"] == ["CURRENT_AUTHORITY", "TARGET_READY", "PROFILE_READY",
                                             "NO_PROTECTIVE_INHIBIT"]
            and capture["priority"] == "P2" and capture["execution_policy"] == "BOUNDED_FIFO"
            and capture["confirmation_policy"] == "DURABLE_STORAGE_RECEIPT", "capture policy")
    require(stop["target"] == "motion" and stop["type"] == "PROTECTIVE_ACTION"
            and stop["allowed_sources"] == ["PROTECTION"] and stop["allowed_roles"] == []
            and stop["allowed_modes"] == [] and stop["lease_required"] is False
            and stop["required_capabilities"] == []
            and stop["preconditions"] == ["TRUSTED_PROTECTIVE_CHANNEL"]
            and stop["priority"] == {"PROTECTIVE": "P1", "EMERGENCY": "P0"}
            and stop["execution_policy"] == "LATCHED_PRIORITY"
            and stop["confirmation_policy"] == "VERIFIED_STOP"
            and stop["parameters"] == {"trigger": {"type": "enum",
                                                    "values": ["PROTECTIVE", "EMERGENCY"]}},
            "protective policy")
    require(program == {
        "id": "program.transition", "schema_version": 1, "target": "robot.logic",
        "type": "DISCRETE_ACTION", "parameters": {
            "action": {"type": "enum", "values": ["SELECT_MAN", "SELECT_AUTO", "START", "PAUSE", "RESUME", "FINISH"]},
            "expected_revision": {"type": "uint64", "minimum": 1, "maximum": 9007199254740991},
            "expected_logic_instance": {"type": "uuid"}},
        "allowed_sources": ["OPERATOR"], "allowed_roles": ["INSPECTOR", "DEVELOPER"],
        "allowed_modes": ["MAN", "AUTO"], "lease_required": True,
        "required_capabilities": ["robot.logic"],
        "preconditions": ["CURRENT_AUTHORITY", "TARGET_READY", "NO_PROTECTIVE_INHIBIT"],
        "priority": "P2", "execution_policy": "BOUNDED_FIFO", "admission_window_ms": 5000,
        "execution_timeout_ms": 5000, "confirmation_policy": "LOGICAL_STATE_RESULT"}, "program policy")
    require(type(program["parameters"]["expected_revision"]["minimum"]) is int and
            type(program["parameters"]["expected_revision"]["maximum"]) is int, "program revision type")
    require(power == {
        "id": "system.power", "schema_version": 1, "target": "system",
        "type": "MAINTENANCE_ACTION", "parameters": {
            "action": {"type": "enum", "values": ["SHUTDOWN", "REBOOT"]}},
        "allowed_sources": ["OPERATOR"], "allowed_roles": ["INSPECTOR", "DEVELOPER"],
        "allowed_modes": ["MAN", "AUTO"], "lease_required": True,
        "required_capabilities": ["system.power.bench"],
        "preconditions": ["CURRENT_AUTHORITY", "PROGRAM_IDLE", "NO_UNSETTLED_OPERATIONS", "STORAGE_SETTLED"],
        "priority": "P2", "execution_policy": "BOOT_SCOPED_LATCH",
        "admission_window_ms": 5000, "execution_timeout_ms": 10000,
        "confirmation_policy": "OS_REQUEST_ACCEPTANCE"}, "power policy")
    require(config == {
        "id": "vision.preset.select", "schema_version": 1, "target": "camera",
        "type": "DISCRETE_ACTION", "parameters": {
            "preset_id": {"type": "identifier", "max_length": 128},
            "preset_revision": {"type": "uint32", "minimum": 1, "maximum": 4294967295},
            "expected_revision": {"type": "uint64", "minimum": 1, "maximum": 9007199254740991}},
        "allowed_sources": ["OPERATOR"], "allowed_roles": ["INSPECTOR", "DEVELOPER"],
        "allowed_modes": ["MAN", "AUTO"], "lease_required": True,
        "required_capabilities": ["vision.configuration"],
        "preconditions": ["CURRENT_AUTHORITY", "PROGRAM_IDLE", "CONFIGURATION_READY",
                          "NO_UNSETTLED_DEPENDENT_OPERATIONS", "NO_PROTECTIVE_INHIBIT"],
        "priority": "P2", "execution_policy": "BOUNDED_FIFO", "admission_window_ms": 5000,
        "execution_timeout_ms": 5000, "confirmation_policy": "PERSISTED_CONFIG_REVISION"},
        "configuration policy")
    require(all(type(config["parameters"][p][k]) is int for p,k in (
        ("preset_id","max_length"),("preset_revision","minimum"),("preset_revision","maximum"),
        ("expected_revision","minimum"),("expected_revision","maximum"))), "configuration numeric type")
    require(network == {
        "id": "network.profile", "schema_version": 1, "target": "network",
        "type": "MAINTENANCE_ACTION", "parameters": {
            "action": {"type": "enum", "values": ["SWITCH", "CONFIRM"]},
            "value": {"type": "identifier", "max_length": 36},
            "status_revision": {"type": "identifier", "max_length": 256}},
        "allowed_sources": ["OPERATOR"], "allowed_roles": ["DEVELOPER"],
        "allowed_modes": ["MAN", "AUTO"], "lease_required": True,
        "required_capabilities": ["network.transaction"],
        "preconditions": ["CURRENT_AUTHORITY", "PROGRAM_IDLE", "NO_UNSETTLED_OPERATIONS",
                          "STORAGE_SETTLED", "CURRENT_NETWORK_STATUS"],
        "priority": "P2", "execution_policy": "ONE_SHOT_ROOT_TRANSACTION",
        "admission_window_ms": 5000, "execution_timeout_ms": 5000,
        "confirmation_policy": "ROOT_TRANSACTION_STATUS"}, "network policy")
    params = capture["parameters"]
    require(type(params) is dict and set(params) == {"camera_id", "preset_id", "preset_revision"},
            "capture parameters")
    for p in (params["camera_id"], params["preset_id"]):
        require(type(p) is dict and set(p) == {"type", "max_length"}
                and p["type"] == "identifier" and type(p["max_length"]) is int
                and 1 <= p["max_length"] <= 128, "identifier spec")
    rev = params["preset_revision"]
    require(type(rev) is dict and set(rev) == {"type", "minimum", "maximum"}
            and rev["type"] == "uint32" and type(rev["minimum"]) is int
            and type(rev["maximum"]) is int
            and 1 <= rev["minimum"] <= rev["maximum"] <= 2**32-1, "revision range")
    raw = json.dumps(data, ensure_ascii=True, separators=(",", ":"), sort_keys=True)
    require(len(raw) < 8192, "registry wire budget")
    # JSON double encoding is a valid C++ literal for the validated ASCII schema.
    return "\n".join([
        "// Generated; do not edit.", "#pragma once", "#include <cstdint>", "#include <array>", "#include <string_view>",
        "namespace yorik::sch::registry {",
        f"inline constexpr std::uint32_t revision = {data['registry_revision']}u;",
        f"inline constexpr char json[] = {json.dumps(raw)};",
        f"inline constexpr char capture_id[] = {json.dumps(capture['id'])};",
        f"inline constexpr char capture_target[] = {json.dumps(capture['target'])};",
        f"inline constexpr char program_target[] = {json.dumps(program['target'])};",
        "inline constexpr std::array normal_targets{" +
        ", ".join("std::string_view{" + json.dumps(target) + "}" for target in
                  sorted({c["target"] for c in commands if c["type"] == "DISCRETE_ACTION"})) + "};",
        f"inline constexpr char program_id[] = {json.dumps(program['id'])};",
        f"inline constexpr auto program_window_ms = {program['admission_window_ms']}u;",
        f"inline constexpr auto program_timeout_ms = {program['execution_timeout_ms']}u;",
        "struct PresetIdentity { std::string_view id; std::uint32_t revision; };",
        "inline constexpr std::array configuration_presets{" +
        ", ".join("PresetIdentity{" + json.dumps(p.profile.preset_id) + ", " +
                  str(p.profile.revision) + "u}" for p in OPERATIONAL_PRESETS) + "};",
        f"inline constexpr char configuration_id[] = {json.dumps(config['id'])};",
        f"inline constexpr auto configuration_window_ms = {config['admission_window_ms']}u;",
        f"inline constexpr auto configuration_timeout_ms = {config['execution_timeout_ms']}u;",
        f"inline constexpr char power_id[] = {json.dumps(power['id'])};",
        f"inline constexpr auto power_window_ms = {power['admission_window_ms']}u;",
        f"inline constexpr auto power_timeout_ms = {power['execution_timeout_ms']}u;",
        f"inline constexpr char stop_id[] = {json.dumps(stop['id'])};",
        f"inline constexpr auto camera_max = {params['camera_id']['max_length']}u;",
        f"inline constexpr auto preset_max = {params['preset_id']['max_length']}u;",
        f"inline constexpr auto revision_min = {rev['minimum']}u;",
        f"inline constexpr auto revision_max = {rev['maximum']}u;",
        f"inline constexpr auto capture_window_ms = {capture['admission_window_ms']}u;",
        f"inline constexpr auto stop_window_ms = {stop['admission_window_ms']}u;",
        f"inline constexpr auto capture_timeout_ms = {capture['execution_timeout_ms']}u;",
        f"inline constexpr auto stop_timeout_ms = {stop['execution_timeout_ms']}u;",
        "} // namespace yorik::sch::registry", ""])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.write_text(render(args.registry), encoding="utf-8")
