"""Freeze approved Registry 11 candidate and exact Registry 10 rollback data.

Only staging and isolated no-CAN qualification. Never stop installed services,
change CAN, exchange installed files, create identities or grant authority here.
"""
import argparse
from contextlib import ExitStack
import fcntl
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import registry11_inventory as inv

from common import JOURNAL
from update_web import LIVE, digest, sync_tree

stage = inv.stage
require = stage.require
BUNDLE = Path("/var/lib/yorik-registry11-release")
WEB_PATHS = {"app": LIVE / "backend/app", "dist": LIVE / "frontend/dist"}
SCHEMA = 1


def can_configuration(can):
    """Stable administrative configuration, not carrier/counters/health."""
    config = can["linkinfo"]["info_data"]
    require(can["ifname"] == "can0" and can["linkinfo"]["info_kind"] == "can"
            and can["link_type"] == "can", "Unexpected CAN interface")
    return {"ifname": can["ifname"], "ifindex": can["ifindex"],
            "parentbus": can["parentbus"], "parentdev": can["parentdev"],
            "up": "UP" in can["flags"], "mtu": can["mtu"], "txqlen": can["txqlen"],
            "clock": config["clock"], "bittiming": config["bittiming"],
            "ctrlmode": sorted(config.get("ctrlmode", [])),
            "restart_ms": config["restart_ms"]}


def validate_can(config):
    require(config["up"] and config["mtu"] == 16 and config["txqlen"] == 128
            and config["clock"] == 40000000 and config["parentbus"] == "spi"
            and config["parentdev"] == "spi0.0" and not config["ctrlmode"]
            and config["restart_ms"] == 0
            and config["bittiming"] == {"bitrate": 1000000, "sample_point": "0.750",
                                        "tq": 25, "prop_seg": 14, "phase_seg1": 15,
                                        "phase_seg2": 10, "sjw": 5, "brp": 1},
            "Unexpected CAN0 setup; inspect before approving restart policy")


def stable(report):
    """The approval excludes only inspection commit and live sample counters."""
    require(set(report) == {"candidate", "inspection_head", "installed", "web",
                            "preserved", "units", "unit_files", "identities",
                            "motion", "can0"}, "Invalid inventory shape")
    result = {key: value for key, value in report.items()
              if key not in ("inspection_head", "motion", "can0")}
    result["motion"] = {key: report["motion"][key]
                        for key in ("sch", "motion", "generation", "epochs")}
    result["can0"] = can_configuration(report["can0"])
    validate_can(result["can0"])
    return result


def entries(build):
    # Fixed archive names; the receipt cannot invent source/destination paths.
    return {str(dest): {"name": f"{i:02d}-{dest.name}", "mode": mode}
            for i, (dest, (_, mode)) in enumerate(inv.release_files(build).items())}


def verify_bindings(baseline):
    # SCH MAN ingress extends the wire contract; its binding and client are
    # fixed exchange entries. All other installed generated modules remain
    # byte-identical to the candidate or staging fails closed.
    bindings = baseline["candidate"]["bindings"]
    for path, expected in baseline["preserved"].items():
        name = "web-generated/" + Path(path).name
        require(bindings.get(name) == expected,
                "Preserved generated binding differs: " + path)


def copy_tree(source, target, wanted, *, previous):
    require(digest(source, 0 if previous else None) == wanted,
            "Web tree source changed: " + str(source))

    def visit(src, dst):
        info = src.lstat()
        if stat.S_ISDIR(info.st_mode):
            if previous:
                require(stat.S_IMODE(info.st_mode) == 0o755,
                        "Unexpected installed Web directory mode: " + str(src))
            dst.mkdir(mode=0o755)
            for child in sorted(src.iterdir()):
                visit(child, dst / child.name)
        else:
            require(stat.S_ISREG(info.st_mode), "Nonregular Web artifact: " + str(src))
            if previous:
                require(stat.S_IMODE(info.st_mode) == 0o644,
                        "Unexpected installed Web file mode: " + str(src))
            stage.copy_verified(src, dst, 0o644, stage.sha(src, 0o644 if previous else None))
    visit(source, target)
    require(digest(target, 0) == wanted, "Web archive differs")
    sync_tree(target)


def freeze_qualification(build, baseline, tmp, *, sch_blob="8a3365fa35ddec7b78f94a61ebe091fafd2e9bc6"):
    frozen = tmp / "qualification"
    frozen.mkdir(mode=0o700)
    hashes = baseline["candidate"]["bindings"]
    for name in ("generated/ycl_transport_v1_pb2.py",
                 "generated/sdh_state_v1_pb2.py",
                 "generated/motion_command_v1_pb2.py"):
        target = frozen / name
        target.parent.mkdir(mode=0o700, exist_ok=True)
        stage.copy_verified(build / name, target, 0o644, hashes[name])
    for name, expected in (
        ("motion/yorik_motion_bridge_wire_tests", baseline["candidate"]["qualification"]),
        ("sdh/yorik_sdh", baseline["candidate"]["files"][str(inv.CORE / "bin/yorik_sdh")]),
    ):
        target = frozen / name
        target.parent.mkdir(mode=0o700, exist_ok=True)
        stage.copy_verified(build / name, target, 0o755, expected)
    # Verify exact generated modules before the root-side Python import.
    stage.verify_generated(frozen, tmp)
    # SCH is a changed schema. Reproduce the candidate from trusted source
    # independently, rather than weakening the retained-binding check.
    sch = inv.ROOT / "contracts/sch/v1"
    ycl = inv.ROOT / "contracts/ycl/v1"
    generated = tmp / "regenerated"
    stage.require(inv.blob((sch / "sch_command_v1.proto").read_bytes()) ==
                  sch_blob, "Unexpected SCH schema")
    stage.command("/usr/bin/protoc", "-I" + str(sch), "-I" + str(ycl),
                  "--python_out=" + str(generated), str(sch / "sch_command_v1.proto"))
    require(stage.sha(generated / "sch_command_v1_pb2.py") ==
            baseline["candidate"]["files"][str(inv.SCH_BINDING)],
            "Regenerated SCH binding differs")
    subprocess.run(["/usr/bin/python3", "-I", "-B",
                    str(inv.ROOT / "tests/accept_motion_capabilities.py"),
                    "--build", str(frozen)], check=True, timeout=90,
                   env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"})


def verify_bundle(bundle, data):
    require(set(data) == {"schema", "phase", "baseline", "approval", "archives",
                           "observed_can", "staging_head"}
            and data["schema"] == SCHEMA and data["phase"] == "STAGED"
            and stage.token(data["baseline"]) == data["approval"], "Invalid stage manifest")
    baseline = data["baseline"]
    require(can_configuration(data["observed_can"]) == baseline["can0"],
            "Archived CAN configuration differs")
    validate_can(baseline["can0"])
    scope = entries(Path("/unused"))
    require(data["archives"] == scope
            and set(scope) == set(baseline["installed"]) == set(baseline["candidate"]["files"]),
            "Unexpected archive file scope")
    for folder in ("previous", "candidate"):
        stage.trusted(bundle / folder)
        require(stat.S_IMODE((bundle / folder).lstat().st_mode) == 0o700,
                "Unexpected archive access")
        values = baseline["installed"] if folder == "previous" else baseline["candidate"]["files"]
        web = baseline["web"] if folder == "previous" else baseline["candidate"]["web"]
        require(set(p.name for p in (bundle / folder).iterdir()) ==
                {row["name"] for row in scope.values()} | {"web"},
                "Unexpected archive contents")
        for path, entry in scope.items():
            require(stage.sha(bundle / folder / entry["name"], entry["mode"]) == values[path],
                    "Archive file changed: " + path)
        require(set(p.name for p in (bundle / folder / "web").iterdir()) == set(WEB_PATHS),
                "Unexpected archived Web scope")
        for name in WEB_PATHS:
            require(digest(bundle / folder / "web" / name, 0) == web[name],
                    "Archive Web tree changed: " + name)


def acquire_lock(stack, path):
    stage.trusted(path.parent)
    fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW)
    lock = stack.enter_context(os.fdopen(fd, "rb"))
    info = os.fstat(lock.fileno())
    require(stat.S_ISREG(info.st_mode) and info.st_uid == info.st_gid == 0
            and not info.st_mode & 0o022, "Unexpected release lock: " + str(path))
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)


def prepare(build, approved_report, approved):
    require(os.getresuid() == (0, 0, 0), "sudo required")
    os.umask(0o022)
    wanted = stable(approved_report)
    require(stage.token(wanted) == approved, "Inventory approval mismatch")
    stage.trusted(BUNDLE.parent)
    with ExitStack() as locks:
        # Same order as the existing Web cutover.
        for path in (JOURNAL / "lock", stage.BUNDLE / "cutover.lock"):
            acquire_lock(locks, path)
        require(not os.path.lexists(BUNDLE), "Existing Registry 11 release; inspect first")
        observed = inv.inspect(build)
        baseline = stable(observed)
        require(baseline == wanted, "Installed baseline changed since inventory")
        verify_bindings(baseline)
        with tempfile.TemporaryDirectory(prefix=".yorik-registry11-stage-", dir=BUNDLE.parent) as temp:
            tmp = Path(temp)
            freeze_qualification(build, baseline, tmp)
            require(stable(inv.inspect(build)) == baseline, "Baseline changed during qualification")
            archive = tmp / "bundle"
            archive.mkdir(mode=0o700)
            scope = entries(build)
            for folder in ("previous", "candidate"):
                (archive / folder).mkdir(mode=0o700)
                (archive / folder / "web").mkdir(mode=0o700)
            for dest, (src, mode) in inv.release_files(build).items():
                name = scope[str(dest)]["name"]
                stage.copy_verified(dest, archive / "previous" / name, mode,
                                    baseline["installed"][str(dest)])
                stage.copy_verified(src, archive / "candidate" / name, mode,
                                    baseline["candidate"]["files"][str(dest)])
            for name, src in WEB_PATHS.items():
                copy_tree(src, archive / "previous/web" / name, baseline["web"][name], previous=True)
                copy_tree(inv.web_trees(build)[name], archive / "candidate/web" / name,
                          baseline["candidate"]["web"][name], previous=False)
            data = {"schema": SCHEMA, "phase": "STAGED", "baseline": baseline,
                    "approval": approved, "archives": scope, "observed_can": observed["can0"],
                    "staging_head": stage.checkout_head()}
            with (archive / "manifest.json").open("xb") as out:
                os.fchmod(out.fileno(), 0o600)
                out.write(stage.canonical(data))
                out.flush()
                os.fsync(out.fileno())
            for folder in ("previous/web", "candidate/web", "previous", "candidate", "."):
                stage.sync_dir(archive / folder)
            verify_bundle(archive, data)
            require(stable(inv.inspect(build)) == baseline and
                    stage.checkout_head() == data["staging_head"] and not os.path.lexists(BUNDLE),
                    "Baseline changed before staging")
            os.rename(archive, BUNDLE)
            stage.sync_dir(BUNDLE.parent)
    print("REGISTRY11_RELEASE_STAGED (installed services, files and CAN unchanged)")
    print(json.dumps({"phase": "STAGED", "approval": approved,
                      "release": str(BUNDLE), "can_restart_ms": 0}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("approval", "stage"))
    parser.add_argument("--inventory", required=True, type=Path)
    parser.add_argument("--build", type=Path)
    parser.add_argument("--approved-inventory")
    args = parser.parse_args()
    report = json.loads(stage.read_small(args.inventory, inv.LIMIT))
    if args.action == "approval":
        print(stage.token(stable(report)))
    else:
        require(args.build is not None and args.approved_inventory,
                "Build directory and explicit inventory digest required")
        prepare(args.build.resolve(strict=True), report, args.approved_inventory)


if __name__ == "__main__":
    main()
