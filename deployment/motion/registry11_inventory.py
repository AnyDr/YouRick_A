"""Registry 10 -> 11 candidate receipt and read-only installed inventory.

No staging, service mutation, network/CAN configuration, or physical commands.
Installed state is deliberately observed, not inferred from previous releases.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stage

sys.path.insert(0, str(stage.ROOT / "deployment/sch"))
from update_web import digest, inventory as web_inventory

ROOT, CORE, SCH, UNITS = stage.ROOT, stage.CORE, stage.SCH, stage.UNITS
REGISTRY = ROOT / "contracts/data_registry.json"
OLD_BLOB = "55de8c79e7242b089fd21d59b55ec2fcd3d0ec4a"
NEW_BLOB = "f237e7d2c2082b1daa12b3cbf6d482dcc26823f3"
REGISTRIES = (CORE / "data_registry.json", SCH / "contracts/data_registry.json")
SCH_BINDING = SCH / "generated/sch_command_v1_pb2.py"
SCH_CLIENT = SCH / "libraries/sch/client.py"
SCH_BINDING_KEY = "web-generated/sch_command_v1_pb2.py"
SCH_CLIENT_BLOB = "9507ae04a6ed327d79947ce5baaedc167bd40c61"
LIMIT = 256 * 1024
RECEIPT = "registry11-build.json"
# The initial target build passed; these release-only files may change.
INITIAL_BUILD_HEAD = "0987cedd16343015d91ebbf1aeea7331e77c9fc0"
INVENTORY_FIX_PATHS = {
    "deployment/motion/registry11_inventory.py",
    "tests/test_registry11_inventory.py",
    "deployment/motion/registry11_stage.py",
    "tests/test_registry11_stage.py",
    "docs/Build_Development/03_Propulsion/Developing.md",
}
FAMILIES = ("ycl", "sdh", "sch", "vision", "storage", "logger", "motion")
UNITS_ALL = (*stage.AFFECTED, stage.MOTION, *stage.PRESERVED)


def blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def policy_transition(old_raw, new_raw):
    stage.require(blob(old_raw) == OLD_BLOB and blob(new_raw) == NEW_BLOB,
                  "Unexpected Registry 10/11 revision content")
    old, new = json.loads(old_raw), json.loads(new_raw)
    old_ids = {row["id"] for row in old["parameters"]}
    new_ids = {row["id"] for row in new["parameters"]}
    stage.require(old["registry_revision"] == 10 and new["registry_revision"] == 11
                  and len(old_ids) == len(old["parameters"]) == 50
                  and len(new_ids) == len(new["parameters"]) == 70,
                  "Unexpected Registry revisions/cardinality")
    stage.require(old_ids < new_ids, "Existing Data ID removed")
    old["registry_revision"] = 11
    stage.require(old == {**new, "parameters": [
        row for row in new["parameters"] if row["id"] in old_ids]},
        "Existing Registry definitions changed")


def files(build):
    # Fixed paths; a receipt cannot specify an arbitrary destination.
    return {
        CORE / "bin/yorik_motion": (build / "motion/yorik_motion", 0o755),
        CORE / "bin/yorik_sdh": (build / "sdh/yorik_sdh", 0o755),
        CORE / "bin/yorik_system_monitor": (build / "monitor/yorik_system_monitor", 0o755),
        CORE / "bin/yorik_ssm": (build / "ssm/yorik_ssm", 0o755),
        CORE / "bin/yorik_robot_logic": (build / "logic/robot_logic_probe", 0o755),
        SCH / "bin/yorik_sch": (build / "sch/yorik_sch", 0o755),
        CORE / "core_runtime.py": (ROOT / "deployment/core/core_runtime.py", 0o644),
        CORE / "motion_runtime.py": (ROOT / "deployment/core/motion_runtime.py", 0o644),
        CORE / "ssm_runtime.py": (ROOT / "deployment/core/ssm_runtime.py", 0o644),
        CORE / "logic_runtime.py": (ROOT / "deployment/core/logic_runtime.py", 0o644),
        SCH / "runtime.py": (ROOT / "deployment/sch/runtime.py", 0o644),
        **{dest: (REGISTRY, 0o644) for dest in REGISTRIES},
    }


def release_files(build):
    # The original build receipt remains immutable. These two dependencies
    # already existed in the tested checkout/generated bindings but were
    # accidentally omitted from the installed exchange scope.
    return {**files(build), SCH_BINDING: (build / SCH_BINDING_KEY, 0o644),
            SCH_CLIENT: (ROOT / "libraries/sch/client.py", 0o644)}


def release_candidate(build, expected):
    candidate_files = dict(expected["files"])
    source = release_files(build)[SCH_CLIENT][0]
    stage.require(blob(source.read_bytes()) == SCH_CLIENT_BLOB, "Candidate SCH client differs")
    binding = expected["bindings"][SCH_BINDING_KEY]
    stage.require(stage.sha(build / SCH_BINDING_KEY) == binding, "Candidate SCH binding differs")
    candidate_files[str(SCH_BINDING)] = binding
    candidate_files[str(SCH_CLIENT)] = stage.sha(source)
    return {**expected, "files": candidate_files}


def web_trees(build):
    return {"app": build / "web/backend/app", "dist": build / "dist"}


def candidate_head(build):
    head = stage.checkout_head()
    built = stage.read_small(build / "source-head").strip()
    if built != head:
        # Keep the original receipt immutable. Only the known initial build
        # can survive this inspection-only correction; all other source
        # differences still require a fresh build.
        stage.require(built == INITIAL_BUILD_HEAD, "Build HEAD differs from checkout")
        git = ("git", "-c", "safe.directory=" + str(ROOT), "-C", str(ROOT))
        stage.command(*git, "merge-base", "--is-ancestor", built, head)
        changed = set(stage.command(*git, "diff", "--name-only", "--no-renames",
                                    built, head, "--").splitlines())
        stage.require(changed and changed <= INVENTORY_FIX_PATHS,
                      "Build source changed beyond inventory correction")
    return built


def candidate(build):
    head = candidate_head(build)
    stage.build_inventory(build)
    stage.require(blob(REGISTRY.read_bytes()) == NEW_BLOB, "Candidate Registry differs")
    values = {}
    for dest, (source, mode) in files(build).items():
        if mode == 0o755:
            stage.require(source.stat().st_size > 0 and source.stat().st_mode & 0o111,
                          "Missing executable: " + str(source))
        values[str(dest)] = stage.sha(source)
    trees = web_trees(build)
    stage.require((trees["app"] / "main.py").is_file() and
                  (trees["dist"] / "index.html").is_file() and
                  (trees["dist"] / "assets").is_dir(), "Incomplete Web build")
    generated = {}
    for folder, families in (("generated", ("ycl", "sdh", "motion")),
                             ("web-generated", FAMILIES)):
        names = {path.stem + "_pb2.py"
                 for family in families for path in (ROOT / "contracts" / family / "v1").glob("*.proto")}
        actual = {path.name for path in (build / folder).glob("*_pb2.py")}
        stage.require(names and actual == names, "Unexpected generated binding set: " + folder)
        for name in sorted(names):
            path = build / folder / name
            generated[str(path.relative_to(build))] = stage.sha(path)
    return {"head": head, "files": values,
            "web": {key: digest(path) for key, path in trees.items()},
            "qualification": stage.sha(build / "motion/yorik_motion_bridge_wire_tests"),
            "bindings": generated}


def receipt(build):
    stage.require(os.getuid() != 0, "Build receipt must not run as root")
    data = candidate(build)
    with (build / RECEIPT).open("x") as out:
        json.dump(data, out, sort_keys=True)
    print("REGISTRY11_SOURCE_CHECKS_COMPLETE (no CAN; target qualification still required)")


def inspect(build):
    import cutover as c

    stage.require(os.getresuid() == (0, 0, 0), "Read-only installed inventory requires sudo")
    expected = json.loads(stage.read_small(build / RECEIPT, LIMIT))
    stage.require(candidate(build) == expected, "Candidate changed since build receipt")
    c.other_fences()
    stage.require(not c.exists(c.MARK) and not c.exists(c.PERMIT), "Motion maintenance outstanding")
    stage.require(not c.exists(Path("/var/lib/yorik-registry11-release")),
                  "Registry 11 release already exists")
    # Use the actual installed revision and runtime, including its two-epoch pair.
    for path in REGISTRIES:
        stage.trusted(path.parent)
        stage.sha(path, 0o644)
        policy_transition(path.read_bytes(), REGISTRY.read_bytes())
    units = {unit: c.props(unit, *c.PROPERTIES) for unit in UNITS_ALL}
    stage.require(all(row["ActiveState"] == "active" for row in units.values()),
                  "Installed unit not active")
    unit_files = {}
    for unit, row in units.items():
        stage.require(row["FragmentPath"] == str(UNITS / unit), "Unexpected unit path: " + unit)
        for name in (row["FragmentPath"], *row["DropInPaths"].split()):
            path = Path(name)
            stage.trusted(path.parent)
            unit_files[name] = stage.sha(path, 0o644)
    stage.require(c.props("yorik-web-sch-qualification.service", "LoadState")["LoadState"] == "not-found",
                  "Qualification service present")
    identities = c.owner_checks()[1]()
    motion = c.motion_evidence(identities)
    stage.require(set(motion["epochs"]) == {"motion.propulsion.battery", "motion.propulsion.velocity"},
                  "Not the installed two-epoch Motion release")
    installed_files = {}
    for dest, (_, mode) in release_files(build).items():
        stage.trusted(dest.parent)
        installed_files[str(dest)] = stage.sha(dest, mode)
    preserved = {}
    for prefix in (CORE, SCH):
        folder = prefix / "generated"
        stage.trusted(folder)
        for path in sorted(folder.glob("*_pb2.py")):
            if path != SCH_BINDING:
                preserved[str(path)] = stage.sha(path, 0o644)
    # Command Registry is compiled into SCH (registry_generated.hpp).
    # No standalone installed command_registry.json belongs to this layout.
    # The SCH executable, changed binding and client are exchanged together.
    can = json.loads(stage.command("ip", "-j", "-details", "link", "show", "can0"))
    stage.require(len(can) == 1 and can[0]["ifname"] == "can0"
                  and can[0]["linkinfo"]["info_kind"] == "can", "CAN0 not found")
    # Do not require ERROR-ACTIVE here: the actual previous fault is evidence.
    # Retain exact netlink details for the later fenced configuration/rollback.
    data = {"candidate": release_candidate(build, expected), "inspection_head": stage.checkout_head(),
            "installed": installed_files, "web": web_inventory(),
            "preserved": preserved, "units": units, "unit_files": unit_files,
            "identities": identities, "motion": motion, "can0": can[0]}
    return data


def installed(build):
    print(json.dumps(inspect(build), sort_keys=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("receipt", "inspect"))
    parser.add_argument("--build", required=True, type=Path)
    args = parser.parse_args()
    build = args.build.resolve(strict=True)
    (receipt if args.action == "receipt" else installed)(build)


if __name__ == "__main__":
    main()
