"""Coordinated KISS B6 release over the applied incident-Logger release.

Only the three affected native binaries, SCH client, installed changed
bindings and Web trees are exchanged. Reuse the existing maintenance fence
and owner lifecycle. No CAN configuration, Logger restart or drive command.
"""
import argparse
from contextlib import ExitStack
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "logger"))
import apply_incidents as incident

r, c, inv, stage, require = incident.r, incident.c, incident.inv, incident.stage, incident.require
release, f = r.release, incident.stable.f
ROOT = inv.ROOT
BUNDLE = Path("/var/lib/yorik-motion-kiss-release")
BUILD_HEAD = "9495a41f7f6933cbe23452e81f6a075b05cf1e1f"
IPC_HEAD = "cff034a4162296afd7573e010c440a9936ea09b7"
INCIDENT_HEAD = "61399c785be1a30e35ccb8a30ecba5f7e3f84df8"
TOOLS = {"deployment/motion/kiss_release.py", "tests/test_motion_kiss_release.py",
         "MOTION_KISS_AUDIT.md"}
LABEL = "MOTION_KISS_RELEASE"
PHASES = {"STAGED", "MAINTENANCE", "APPLIED", "ROLLING_BACK", "ROLLED_BACK"}
BINARIES = {
    inv.CORE / "bin/yorik_motion": "motion/yorik_motion",
    inv.CORE / "bin/yorik_ssm": "ssm/yorik_ssm",
    inv.SCH / "bin/yorik_sch": "sch/yorik_sch",
}
BINDINGS = {base / "generated" / name
            for base in (inv.CORE, inv.SCH)
            for name in ("motion_command_v1_pb2.py", "sch_command_v1_pb2.py")}
REQUIRED = set(BINARIES) | {inv.SCH_CLIENT, inv.SCH_BINDING}


def checkout():
    head = stage.checkout_head()
    git = ("git", "-c", "safe.directory=" + str(ROOT), "-C", str(ROOT))
    stage.command(*git, "merge-base", "--is-ancestor", IPC_HEAD, head)
    require(set(stage.command(*git, "diff", "--name-only", "--no-renames", IPC_HEAD, head).splitlines()) <= TOOLS,
            "Runtime/test source changed after IPC qualification")
    require(stage.command(*git, "diff", "--name-only", "--no-renames", BUILD_HEAD, IPC_HEAD)
            == "web/tests/accept_sch_web.py", "Unexpected qualification-only correction")
    return head


def candidate(build):
    # Reuse the immutable build receipt; the proven checkout delta is only
    # the test correction and this release tooling/audit. Never rewrite source-head.
    checkout()
    require(stage.read_small(build / "source-head").strip() == BUILD_HEAD, "Unexpected build HEAD")
    stage.build_inventory(build)
    receipt = json.loads(stage.read_small(build / inv.RECEIPT, inv.LIMIT))
    require(receipt["head"] == BUILD_HEAD and inv.blob(inv.REGISTRY.read_bytes()) == inv.NEW_BLOB,
            "Unexpected receipt or Registry")
    require(receipt["files"] == {str(dest): stage.sha(src) for dest, (src, _) in inv.files(build).items()}
            and receipt["web"] == {name: release.digest(path) for name, path in inv.web_trees(build).items()}
            and receipt["qualification"] == stage.sha(build / "motion/yorik_motion_bridge_wire_tests"),
            "Build artifacts changed after source checks")
    bindings = {}
    for folder, families in (("generated", ("ycl", "sdh", "motion")), ("web-generated", inv.FAMILIES)):
        names = {p.stem + "_pb2.py" for family in families
                 for p in (ROOT / "contracts" / family / "v1").glob("*.proto")}
        require(names == {p.name for p in (build / folder).glob("*_pb2.py")}, "Generated scope changed")
        bindings.update({folder + "/" + name: stage.sha(build / folder / name) for name in names})
    require(bindings == receipt["bindings"], "Generated binding changed")
    extra = {name: stage.sha(build / name) for name in (
        "motion/yorik_motion_log_tests", "sch/sch_motion_ingress_probe", "sch/sch_ownership_probe")}
    require(stage.read_small(build / "kiss-extra.sha256").splitlines() ==
            [f"{digest}  {name}" for name, digest in extra.items()], "IPC probe build receipt changed")
    return receipt


def parent():
    current = incident.load()
    require(current["phase"] == "APPLIED" and current["head"] == INCIDENT_HEAD,
            "Expected applied incident release")
    prior = incident.parent(current)
    return current, prior, stage.sha(incident.s.BUNDLE / "manifest.json", 0o600)


def known_files(current, prior):
    old, _ = r.hashes(prior, "new")
    known = {name: (digest, prior["archives"][name]["mode"]) for name, digest in old.items()}
    for name, digest in {**prior["baseline"]["preserved"], **current["baseline"]["common_bindings"]}.items():
        known[name] = (digest, 0o644)
    for name, row in current["files"].items():
        known[name] = (row["new"], row["mode"])
    return known


def sources(build, known):
    paths = {Path(p) for p in known}
    require(REQUIRED <= paths, "Missing installed KISS dependency")
    generated = {p for p in BINDINGS if p in paths}
    # The applied archives determine which generated bindings exist. Do not
    # install unused new files or leave an untracked old binding in place.
    require({p for p in BINDINGS if c.exists(p)} == generated, "Untracked changed binding")
    return {**{p: (build / name, 0o755) for p, name in BINARIES.items()},
            inv.SCH_CLIENT: (ROOT / "libraries/sch/client.py", 0o644),
            **{p: (build / "web-generated" / p.name, 0o644) for p in sorted(generated)}}


def scope(paths):
    require(REQUIRED <= set(paths) <= REQUIRED | BINDINGS, "Unexpected KISS exchange scope")
    return {str(p): {"name": f"{i:02d}-{p.name}", "mode": 0o755 if p in BINARIES else 0o644}
            for i, p in enumerate(sorted(paths))}


def inspect(build, receipt):
    r.other_fences()
    require(not c.exists(r.MARK) and not c.exists(r.PERMIT), "Outstanding maintenance")
    current, prior, digest = parent()
    incident.verify_files(current, "new")
    incident.retained(current, prior)
    incident.unit_layout(current, prior, loaded=True, gated=False)
    known = known_files(current, prior)
    items = sources(build, known)
    archives = scope(items)
    candidate_files = {str(p): stage.sha(src) for p, (src, _) in items.items()}
    for p in BINARIES:
        require(candidate_files[str(p)] == receipt["files"][str(p)], "Candidate binary changed: " + str(p))
    for p in set(items) & BINDINGS:
        require(candidate_files[str(p)] == receipt["bindings"]["web-generated/" + p.name],
                "Candidate binding changed: " + str(p))
    git = ("git", "-c", "safe.directory=" + str(ROOT), "-C", str(ROOT))
    client = items[inv.SCH_CLIENT][0].read_bytes()
    require(inv.blob(client) == stage.command(*git, "rev-parse", BUILD_HEAD + ":libraries/sch/client.py")
            and hashlib.sha256(client).hexdigest() == candidate_files[str(inv.SCH_CLIENT)],
            "Candidate SCH client changed")
    app = release.WEB_PATHS["app"]
    retained = {name: (sha, mode) for name, (sha, mode) in known.items()
                if name not in archives and app not in Path(name).parents}
    # These unchanged deployed executables are not in the last stabilization
    # exchange scope. Snapshot their actual installed bytes for non-regression.
    for p in (inv.CORE / "bin/yorik_sdh", inv.CORE / "bin/yorik_system_monitor",
              inv.CORE / "bin/yorik_robot_logic"):
        retained.setdefault(str(p), (stage.sha(p, 0o755), 0o755))
    for path in (inv.CORE / "generated", inv.SCH / "generated"):
        for p in path.glob("*_pb2.py"):
            require(str(p) in known, "Untracked installed binding: " + str(p))
    for name, (sha, mode) in retained.items():
        p = Path(name)
        if p.name.endswith("_pb2.py"):
            require(receipt["bindings"].get("web-generated/" + p.name) == sha,
                    "Retained generated binding differs: " + name)
    units = f.current_units()
    unit_files = {name: stage.sha(Path(name), 0o644) for row in units.values()
                  for name in (row["FragmentPath"], *row["DropInPaths"].split())}
    identity = c.owner_checks()[1]()
    old = r.motion_evidence(identity, "new", control=True)
    c.ready_peripherals(identity)
    incident.verify_process_grants("new")
    can = r.can_now()
    require(can["restart_ms"] == 1000, "CAN restart policy differs")
    baseline_can = {**can, "restart_ms": 0}
    release.validate_can(baseline_can)
    base = {"units": units, "unit_files": unit_files, "identities": identity, "motion": f.pair(old),
            "can0": baseline_can, "preserved": {p: sha for p, (sha, mode) in retained.items() if mode == 0o644},
            "installed": {p: known[p][0] for p in archives}, "web": inv.web_inventory(),
            "candidate": {"files": candidate_files,
                          "web": receipt["web"]}}
    data = {"schema": 1, "phase": "STAGED", "head": checkout(), "build_head": BUILD_HEAD,
            "ipc_head": IPC_HEAD, "parent": digest, "baseline": base, "archives": archives,
            "retained_exec": {p: sha for p, (sha, mode) in retained.items() if mode == 0o755}}
    require(all(mode in (0o644, 0o755) for _, mode in retained.values()), "Unknown retained mode")
    r.unit_layout(data, loaded=True, gated=False)
    r.verify_files(data, "old")
    preserved(data)
    return data, items


def preserved(data):
    keep = r.preserved(data)
    for name, digest in data["retained_exec"].items():
        require(stage.sha(Path(name), 0o755) == digest, "Retained executable changed: " + name)
    require(r.can_now() == r.expected_can(data, "new"), "CAN configuration changed")
    return keep


def verify_bundle(folder, data):
    stage.trusted(folder)
    require(stat.S_IMODE(folder.lstat().st_mode) == 0o700 and data["schema"] == 1
            and data["phase"] in PHASES and data["build_head"] == BUILD_HEAD and data["ipc_head"] == IPC_HEAD
            and data["archives"] == scope({Path(p) for p in data["archives"]})
            and stage.token({k: v for k, v in data.items() if k not in ("phase", "approval")}) == data["approval"],
            "Invalid KISS archive manifest")
    for key, wanted in (("previous", "old"), ("candidate", "new")):
        files, web = r.hashes(data, wanted)
        dest = folder / key
        stage.trusted(dest)
        require(stat.S_IMODE(dest.lstat().st_mode) == 0o700 and set(files) == set(data["archives"]),
                "Invalid archived scope")
        require({p.name for p in dest.iterdir()} ==
                {row["name"] for row in data["archives"].values()} | {"web"}, "Unexpected archive entries")
        for path, entry in data["archives"].items():
            require(stage.sha(dest / entry["name"], entry["mode"]) == files[path], "Archive differs: " + path)
        for name in release.WEB_PATHS:
            require(release.digest(dest / "web" / name, 0) == web[name], "Archived Web differs")


def prepare(build):
    require(not c.exists(BUNDLE), "KISS archive already exists")
    receipt = candidate(build)
    data, items = inspect(build, receipt)
    ledger = incident.s.ledger()
    require(bool(ledger["records"]), "Expected existing Logger receipts")
    data["ledger"] = ledger
    data["approval"] = stage.token({k: v for k, v in data.items() if k != "phase"})
    stage.trusted(BUNDLE.parent)
    with tempfile.TemporaryDirectory(prefix=".motion-kiss-", dir=BUNDLE.parent) as temp:
        tmp = Path(temp)
        # Regenerate all protobuf artifacts independently. The source and
        # cross-principal IPC tests already passed on these immutable builds.
        gen = tmp / "generated"
        gen.mkdir(mode=0o700)
        folders = [ROOT / "contracts" / family / "v1" for family in inv.FAMILIES]
        stage.command("/usr/bin/protoc", *("-I" + str(p) for p in folders),
                      "--python_out=" + str(gen), *(str(p) for folder in folders for p in sorted(folder.glob("*.proto"))))
        for name, sha in receipt["bindings"].items():
            require(stage.sha(gen / Path(name).name) == sha, "Generated mismatch: " + name)
        folder = tmp / "bundle"
        folder.mkdir(mode=0o700)
        for key, wanted in (("previous", "old"), ("candidate", "new")):
            dest = folder / key
            dest.mkdir(mode=0o700)
            (dest / "web").mkdir(mode=0o700)
            files, web = r.hashes(data, wanted)
            for path, entry in data["archives"].items():
                src = Path(path) if wanted == "old" else items[Path(path)][0]
                stage.copy_verified(src, dest / entry["name"], entry["mode"], files[path])
            trees = release.WEB_PATHS if wanted == "old" else inv.web_trees(build)
            for name, src in trees.items():
                release.copy_tree(src, dest / "web" / name, web[name], previous=wanted == "old")
            stage.sync_dir(dest / "web")
            stage.sync_dir(dest)
        f.save_manifest(folder, data)
        verify_bundle(folder, data)
        check, _ = inspect(build, candidate(build))
        require(check == {k: v for k, v in data.items() if k not in ("approval", "ledger")}
                and not c.exists(BUNDLE), "Baseline changed during staging")
        incident.s.verify_receipts(ledger)
        require(incident.s.ledger()["generation"] == ledger["generation"], "Logger generation changed")
        os.rename(folder, BUNDLE)
        stage.sync_dir(BUNDLE.parent)
    print(LABEL + "_STAGED (installed files, services, ledger and CAN unchanged)")
    print(json.dumps({"phase": "STAGED", "approval": data["approval"], "files": sorted(data["archives"]),
                      "web": list(release.WEB_PATHS), "build_head": BUILD_HEAD, "ipc_head": IPC_HEAD}))


def load():
    stage.trusted(BUNDLE)
    stage.sha(BUNDLE / "manifest.json", 0o600)
    data = json.loads(stage.read_small(BUNDLE / "manifest.json", inv.LIMIT))
    verify_bundle(BUNDLE, data)
    return data


def phase(data, value):
    data["phase"] = value
    f.save_manifest(BUNDLE, data)
    print(LABEL + "_PHASE", value, flush=True)


def apply(data, approved, wanted):
    require(approved == data["approval"], "Explicit inventory approval required")
    require(wanted in ("old", "new") and
            (data["phase"] == "STAGED" if wanted == "new" else data["phase"] in PHASES - {"STAGED", "ROLLED_BACK"}),
            "Unexpected KISS release phase")
    require(checkout() == data["head"] and parent()[2] == data["parent"], "Staged source or parent changed")
    r.other_fences()
    r.verify_files(data, "known")
    keep = preserved(data)
    identity, old = None, None
    if wanted == "new":
        require(not c.exists(r.MARK) and not c.exists(r.PERMIT), "Unexpected staged fence")
        r.unit_layout(data, loaded=True, gated=False)
        r.verify_files(data, "old")
        require(f.current_units() == data["baseline"]["units"], "Owner PIDs changed since staging")
        identity = c.owner_checks()[1]()
        old = r.motion_evidence(identity, "new", control=True)
        require(identity == data["baseline"]["identities"] and f.pair(old) == data["baseline"]["motion"],
                "Owner generations changed")
        c.ready_peripherals(identity)
        incident.s.verify_receipts(data["ledger"])
        require(incident.s.ledger()["generation"] == data["ledger"]["generation"], "Logger generation changed")
    transition = "MAINTENANCE" if wanted == "new" else "ROLLING_BACK"
    phase(data, transition)
    try:
        r.block(data)
        if wanted == "new":
            require(c.owner_checks()[1]() == identity, "Owner changed before stop")
        r.stop(data, old, allow_control=True)
        r.verify_files(data, "old" if wanted == "new" else "known")
        require(preserved(data) == keep, "Independent owner changed before exchange")
        r.exchange(data, wanted, bundle=BUNDLE)
        view = deepcopy(data)
        files, web = r.hashes(data, wanted)
        view["baseline"]["candidate"] = {"files": files, "web": web}
        evidence = r.start(view, "new", identity, control=True)
        require(preserved(view) == keep, "Independent owner changed")
        incident.verify_process_grants("new")
        if wanted == "new":
            incident.wait_ledger(lambda p: p["generation"] == data["ledger"]["generation"]
                                 and incident.motion_receipt(p, evidence["motion"]))
            incident.s.verify_receipts(data["ledger"])
        phase(data, "APPLIED" if wanted == "new" else "ROLLED_BACK")
        c.remove_exact(r.MARK, r.marker(data))
        c.remove_exact(r.PERMIT, r.marker(data))
        for unit in r.STOP_ORDER:
            c.remove_exact(r.gate_path(unit), r.GATE_BYTES)
        c.ctl("daemon-reload")
        r.unit_layout(data, loaded=True, gated=False)
        print(json.dumps({"result": LABEL + ("_READY" if wanted == "new" else "_ROLLBACK_READY"),
                          "motion": evidence, "actuation_qualified": False}))
    except BaseException:
        try:
            phase(data, transition)
            r.block(data)
            r.stop(data, allow_control=True)
        except Exception as error:
            print(LABEL + "_REFENCE_FAILED:", error, file=sys.stderr)
        raise
    finally:
        c.remove_exact(r.PERMIT, r.marker(data))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("stage", "status", "apply", "rollback"))
    parser.add_argument("--build", type=Path)
    parser.add_argument("--approved-inventory")
    parser.add_argument("--bench-secured", action="store_true")
    args = parser.parse_args()
    require(os.getresuid() == (0, 0, 0), "sudo required")
    os.umask(0o022)
    with ExitStack() as locks:
        for path in (release.JOURNAL / "lock", stage.BUNDLE / "cutover.lock", r.BUNDLE / "cutover.lock"):
            release.acquire_lock(locks, path)
        if args.action == "stage":
            require(args.build is not None, "Build directory required")
            prepare(args.build.resolve(strict=True))
        else:
            data = load()
            if args.action == "status":
                print(json.dumps({"phase": data["phase"], "approval": data["approval"],
                                  "maintenance": c.exists(r.MARK), "boot_permit": c.exists(r.PERMIT)}))
            else:
                require(args.bench_secured and args.approved_inventory, "Bench and inventory approval required")
                apply(data, args.approved_inventory, "new" if args.action == "apply" else "old")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(LABEL + "_FAILED:", type(error).__name__, str(error), file=sys.stderr)
        sys.exit(1)
