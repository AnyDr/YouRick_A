"""Registry 11 coordinated telemetry-only exchange and explicit rollback.

Root-owned maintenance fence, exact old/new artifacts, no actuation authority.
Only CAN0 restart-ms changes; all CAN owners must be absent during configuration.
"""
import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parent))
import registry11_stage as release
import cutover as c
from update_web import exchange as exchange_tree

stage, inv, require = release.stage, release.inv, release.require
BUNDLE, UNITS = release.BUNDLE, inv.UNITS
MARK = UNITS / ".yorik-registry11-maintenance"
PERMIT = Path("/run/.yorik-registry11-release-permit")
GATE = "90-yorik-registry11-maintenance.conf"
GATE_BYTES = (f"[Unit]\nConditionPathExists=|!{MARK}\nConditionPathExists=|{PERMIT}\n").encode()
PAIR = Path("/run/yorik-motion/private/pair.json")
TICKETS = (Path("/run/yorik-motion/launch.json"), Path("/run/yorik-sch/motion.json"))
STOP_ORDER = c.STOP_ORDER
PHASES = {"STAGED", "MAINTENANCE", "EXCHANGED", "STARTING", "APPLIED",
          "ROLLING_BACK", "RESTORED", "ROLLBACK_STARTING", "ROLLED_BACK"}
NEW_RESTART_MS = 1000
OLD_GROUPS = {"motion.propulsion.battery", "motion.propulsion.velocity"}
NEW_GROUPS = OLD_GROUPS | {"motion.propulsion.imu", "motion.propulsion.diagnostics"}
CUTOVER_PATHS = {"deployment/motion/registry11_cutover.py",
                 "deployment/motion/cutover.py",
                 "tests/test_registry11_cutover.py",
                 "docs/Build_Development/03_Propulsion/Developing.md"}


def marker(data):
    return (data["approval"] + "\n").encode()


def gate_path(unit):
    return UNITS / (unit + ".d") / GATE


def load():
    stage.trusted(BUNDLE)
    require(stat.S_IMODE(BUNDLE.lstat().st_mode) == 0o700, "Unexpected release access")
    path = BUNDLE / "manifest.json"
    stage.sha(path, 0o600)
    data = json.loads(stage.read_small(path, inv.LIMIT))
    require(data["phase"] in PHASES, "Unknown release phase")
    release.verify_bundle(BUNDLE, {**data, "phase": "STAGED"})
    return data


def phase(data, value):
    require(value in PHASES, "Unknown release phase")
    body = {**data, "phase": value}
    with tempfile.NamedTemporaryFile(dir=BUNDLE, prefix=".manifest-", delete=False) as out:
        path = Path(out.name)
        os.fchmod(out.fileno(), 0o600)
        out.write(stage.canonical(body))
        out.flush()
        os.fsync(out.fileno())
    try:
        os.replace(path, BUNDLE / "manifest.json")
        stage.sync_dir(BUNDLE)
    finally:
        path.unlink(missing_ok=True)
    data["phase"] = value
    print("REGISTRY11_RELEASE_PHASE", value, flush=True)


def checkout(data):
    current = stage.checkout_head()
    staged = data["staging_head"]
    if current != staged:
        git = ("git", "-c", "safe.directory=" + str(inv.ROOT), "-C", str(inv.ROOT))
        stage.command(*git, "merge-base", "--is-ancestor", staged, current)
        changed = set(stage.command(*git, "diff", "--name-only", "--no-renames",
                                    staged, current, "--").splitlines())
        require(changed and changed <= CUTOVER_PATHS, "Checkout differs beyond cutover tooling")


def other_fences():
    require(not any(p != MARK for p in UNITS.glob(".yorik-*-maintenance")),
            "Other maintenance marker exists")
    require(not c.exists(c.PERMIT) and not any(c.exists(Path("/run/yorik-sch/private") / p)
            for p in ("power.fence", "network.fence")), "Other maintenance permit/fence present")
    c.owner_checks()[0]()
    require(c.props("yorik-web-sch-qualification.service", "LoadState")["LoadState"] == "not-found",
            "Qualification unit present")


def unit_layout(data, *, loaded, gated=None):
    before = data["baseline"]["units"]
    hashes = data["baseline"]["unit_files"]
    require(set(before) == set(inv.UNITS_ALL), "Invalid unit scope")
    recorded = {p for row in before.values()
                for p in (row["FragmentPath"], *row["DropInPaths"].split())}
    require(recorded == set(hashes), "Unit file inventory differs")
    for unit, row in before.items():
        fragment = Path(row["FragmentPath"])
        require(fragment == UNITS / unit, "Unexpected unit fragment")
        base = set(row["DropInPaths"].split())
        for name in (str(fragment), *base):
            path = Path(name)
            stage.trusted(path.parent)
            require(stage.sha(path, 0o644) == hashes[name], "Unit changed: " + name)
            if unit in STOP_ORDER:
                require(not re.search(r"^\s*Condition[^=\n]*=\s*\|", path.read_text(), re.M),
                        "Existing trigger condition incompatible with release fence")
        gate = gate_path(unit)
        optional = {str(gate)} if unit in STOP_ORDER else set()
        if unit in STOP_ORDER:
            require(all(Path(p).name < GATE for p in base), "Later drop-in can override fence")
            if c.exists(gate):
                c.exact_file(gate, GATE_BYTES)
            if gated is not None:
                require(c.exists(gate) == gated, "Unexpected maintenance gate: " + unit)
        current = c.props(unit, *c.PROPERTIES)
        actual = set(current["DropInPaths"].split())
        wanted = base | {p for p in optional if c.exists(Path(p))}
        require(current["FragmentPath"] == str(fragment) and
                current["UnitFileState"] == row["UnitFileState"] and
                (actual == wanted if loaded else base <= actual <= base | optional),
                "Unknown unit layout: " + unit)
        folder = UNITS / (unit + ".d")
        if c.exists(folder):
            stage.trusted(folder)
            require(all(str(p) in base | optional for p in folder.iterdir()),
                    "Unknown local drop-in: " + unit)


def block(data):
    unit_layout(data, loaded=False)
    c.remove_exact(PERMIT, marker(data))
    c.create_exact(MARK, marker(data))
    for unit in STOP_ORDER:
        c.create_exact(gate_path(unit), GATE_BYTES)
    c.ctl("daemon-reload")
    verify_blocked(data)
    print("REGISTRY11_MAINTENANCE_FENCED", flush=True)


def verify_blocked(data):
    c.exact_file(MARK, marker(data))
    require(not c.exists(PERMIT), "Boot-local permit still present")
    unit_layout(data, loaded=True, gated=True)


def preserved(data):
    before = data["baseline"]["units"]
    current = {unit: c.props(unit, *c.PROPERTIES) for unit in c.PRESERVED}
    for unit, row in current.items():
        require(row["ActiveState"] == "active" and
                all(row[key] == before[unit][key]
                    for key in ("FragmentPath", "DropInPaths", "UnitFileState")),
                "Preserved service layout changed: " + unit)
    require(int(current[c.PRESERVED[0]]["MainPID"]) > 0, "Logger owner missing")
    for name, expected in data["baseline"]["preserved"].items():
        path = Path(name)
        stage.trusted(path.parent)
        require(stage.sha(path, 0o644) == expected, "Preserved binding changed: " + name)
    return current


def hashes(data, wanted):
    base = data["baseline"]
    if wanted == "old":
        return base["installed"], base["web"]
    require(wanted == "new", "Unknown release target")
    return base["candidate"]["files"], base["candidate"]["web"]


def verify_files(data, wanted):
    old, old_web = hashes(data, "old")
    new, new_web = hashes(data, "new")
    for name, entry in data["archives"].items():
        path = Path(name)
        stage.trusted(path.parent)
        actual = stage.sha(path, entry["mode"])
        accepted = (old[name], new[name]) if wanted == "known" else (hashes(data, wanted)[0][name],)
        require(actual in accepted, "Unexpected installed artifact: " + name)
    current_web = inv.web_inventory()
    for name, path in release.WEB_PATHS.items():
        stage.trusted(path.parent)
        actual = current_web[name]
        accepted = (old_web[name], new_web[name]) if wanted == "known" else (hashes(data, wanted)[1][name],)
        require(actual in accepted, "Unexpected installed Web tree: " + name)


def exchange(data, wanted, *, bundle=None):
    verify_blocked(data)
    c.absent()
    verify_files(data, "known")
    target, target_web = hashes(data, wanted)
    archive = (BUNDLE if bundle is None else bundle) / ("candidate" if wanted == "new" else "previous")
    for name, entry in data["archives"].items():
        dest = Path(name)
        current = stage.sha(dest, entry["mode"])
        if current == target[name]:
            continue
        with tempfile.TemporaryDirectory(prefix=".registry11-exchange-", dir=dest.parent) as tmp:
            candidate = Path(tmp) / "file"
            stage.copy_verified(archive / entry["name"], candidate, entry["mode"], target[name])
            require(stage.sha(dest, entry["mode"]) == current, "Destination changed during exchange")
            os.replace(candidate, dest)
            stage.sync_dir(dest.parent)
    for name, dest in release.WEB_PATHS.items():
        current = release.digest(dest, 0)
        if current == target_web[name]:
            continue
        # Same-filesystem local temporary tree; immutable rollback remains
        # in BUNDLE. No missing or mixed tree is exposed during exchange.
        with tempfile.TemporaryDirectory(prefix=".registry11-web-", dir=inv.SCH) as tmp:
            tree = Path(tmp) / "tree"
            release.copy_tree(archive / "web" / name, tree, target_web[name], previous=True)
            require(release.digest(dest, 0) == current, "Web destination changed")
            exchange_tree(dest, tree)
            stage.sync_dir(dest.parent)
            stage.sync_dir(Path(tmp))
    verify_files(data, wanted)


def can_now():
    values = json.loads(stage.command("ip", "-j", "-details", "link", "show", "can0"))
    require(len(values) == 1, "CAN0 not found")
    return release.can_configuration(values[0])


def expected_can(data, wanted):
    require(wanted in ("old", "new"), "Unknown CAN target")
    return {**data["baseline"]["can0"], "restart_ms": NEW_RESTART_MS if wanted == "new" else 0}


def known_can(data, current):
    # A failed interrupted link reconfiguration may leave administrative DOWN.
    # No other timing/mode/identity change is accepted in either direction.
    require(current["restart_ms"] in (0, NEW_RESTART_MS)
            and {**current, "restart_ms": 0, "up": True} == data["baseline"]["can0"],
            "Unexpected CAN0 configuration; manual inspection required")


def configure_can(data, wanted):
    verify_blocked(data)
    c.absent()
    current = can_now()
    target = expected_can(data, wanted)
    known_can(data, current)
    if current != target:
        stage.command("ip", "link", "set", "dev", "can0", "down")
        stage.command("ip", "link", "set", "dev", "can0", "type", "can",
                      "restart-ms", str(target["restart_ms"]))
        stage.command("ip", "link", "set", "dev", "can0", "up")
    require(can_now() == target, "CAN0 configuration not confirmed")
    print("REGISTRY11_CAN_RESTART_MS", target["restart_ms"], flush=True)


def uuid4(value):
    try:
        return isinstance(value, str) and UUID(value).version == 4 and str(UUID(value)) == value
    except (ValueError, TypeError, AttributeError):
        return False


def retired_pair(body, expected=None, *, allow_control=False):
    keys = {"sch", "motion", "grant", "phase"}
    require((set(body) == keys or (allow_control and set(body) == keys | {"mode"}
                                   and body["mode"] == "CONTROL")) and body["phase"] == "RETIRED"
            and uuid4(body["sch"]) and uuid4(body["motion"]) and body["sch"] != body["motion"],
            "Motion pair was not explicitly retired")
    grant = body["grant"]
    epochs = grant["epochs"]
    require(set(grant) == {"generation", "epochs"} and uuid4(grant["generation"])
            and set(epochs) in (OLD_GROUPS, NEW_GROUPS)
            and all(uuid4(v) for v in epochs.values()) and len(set(epochs.values())) == len(epochs),
            "Unknown retired Motion grant")
    if expected is not None:
        require({"sch": body["sch"], "motion": body["motion"], **grant} ==
                {key: expected[key] for key in ("sch", "motion", "generation", "epochs")},
                "Retired pair differs from the observed owner")


def clear_retired_pair(expected=None, *, allow_control=False):
    # The old and new Pair.parse contracts intentionally reject each other's
    # producer set. Only discard a retired ephemeral pair after all owners
    # (including the old SDH) are gone. Never replay a launch ticket.
    c.absent()
    require(not any(c.exists(p) for p in TICKETS), "Stale Motion launch ticket")
    if c.exists(PAIR):
        stage.trusted(PAIR.parent)
        stage.sha(PAIR, 0o640)
        body = json.loads(stage.read_small(PAIR))
        retired_pair(body, expected, allow_control=allow_control)
        PAIR.unlink()
        stage.sync_dir(PAIR.parent)
    else:
        require(expected is None, "Expected retired Motion pair missing")


def stop(data, expected=None, *, allow_control=False):
    verify_blocked(data)
    for unit in STOP_ORDER:
        c.ctl("stop", unit)
    c.absent()
    clear_retired_pair(expected, allow_control=allow_control)


def motion_evidence(identity, wanted, *, control=False):
    options = {"control": True} if control else {}
    evidence = c.motion_evidence(identity, motion_argv_size=15 if wanted == "new" else 13, **options)
    groups = NEW_GROUPS if wanted == "new" else OLD_GROUPS
    require(set(evidence["epochs"]) == groups
            and len(evidence["validity"]) == (24 if wanted == "new" else 4)
            and set(evidence["validity"]) == set(evidence["producer_sequence"])
            and all(n > 0 for n in evidence["producer_sequence"].values())
            and all(v in ("VALID", "UNAVAILABLE") for v in evidence["validity"].values()),
            "Unexpected Motion telemetry receipts")
    return evidence


def start(data, wanted, previous, *, control=False, allow_missing_camera=False):
    verify_blocked(data)
    c.absent()
    verify_files(data, wanted)
    require(can_now() == expected_can(data, wanted), "CAN0 configuration changed before start")
    require(not c.exists(PAIR) and not any(c.exists(p) for p in TICKETS), "Old Motion pair survived")
    c.create_exact(PERMIT, marker(data))
    c.ctl("start", *reversed(STOP_ORDER), timeout=180)
    for unit in STOP_ORDER:
        status = c.props(unit, "ActiveState", "MainPID")
        require(status["ActiveState"] == "active" and int(status["MainPID"]) > 0,
                "Owner not active: " + unit)
    identity = c.owner_checks()[1]()
    old_identity = data["baseline"]["identities"]
    for prior in (old_identity, previous):
        if prior is not None:
            require(identity["monitor"]["generation"] != prior["monitor"]["generation"]
                    and identity["sch"]["generation"] != prior["sch"]["generation"]
                    and all(identity[n]["epoch"] != prior[n]["epoch"] for n in ("ssm", "logic")),
                    "Old owner generation survived")
    c.ready_peripherals(identity, allow_missing_camera=allow_missing_camera)
    evidence = motion_evidence(identity, wanted, **({"control": True} if control else {}))
    old = data["baseline"]["motion"]
    require(evidence["motion"] != old["motion"]
            and not set(evidence["epochs"].values()) & set(old["epochs"].values()),
            "Old Motion grants survived")
    preserved(data)
    verify_files(data, wanted)
    return evidence


def finish(data, wanted):
    phase(data, "APPLIED" if wanted == "new" else "ROLLED_BACK")
    c.remove_exact(MARK, marker(data))
    c.remove_exact(PERMIT, marker(data))
    for unit in STOP_ORDER:
        c.remove_exact(gate_path(unit), GATE_BYTES)
    c.ctl("daemon-reload")
    unit_layout(data, loaded=True, gated=False)


def refence(data):
    try:
        block(data)
        # No automatic rollback or restart. If a candidate started partially,
        # stop it under the fence; a failed retirement requires inspection.
        stop(data)
    except Exception as error:
        print("REGISTRY11_REFENCE_FAILED:", error, file=sys.stderr, flush=True)


def apply(data, approved):
    require(data["phase"] == "STAGED" and approved == data["approval"], "Staged approval required")
    checkout(data)
    other_fences()
    require(not c.exists(MARK) and not c.exists(PERMIT), "Unexpected staged fence")
    unit_layout(data, loaded=True, gated=False)
    verify_files(data, "old")
    keep = preserved(data)
    require({unit: c.props(unit, *c.PROPERTIES) for unit in inv.UNITS_ALL} ==
            data["baseline"]["units"], "Staged owner PIDs changed")
    identity = c.owner_checks()[1]()
    old = motion_evidence(identity, "old")
    require(identity == data["baseline"]["identities"]
            and {k: old[k] for k in ("sch", "motion", "generation", "epochs")} ==
            data["baseline"]["motion"], "Staged owner generation changed")
    c.ready_peripherals(identity)
    require(can_now() == expected_can(data, "old"), "Staged CAN setup changed")
    phase(data, "MAINTENANCE")
    try:
        block(data)
        require(c.owner_checks()[1]() == identity, "Owner changed before stop")
        verify_files(data, "old")
        stop(data, old)
        require(preserved(data) == keep, "Preserved owner changed")
        exchange(data, "new")
        configure_can(data, "new")
        phase(data, "EXCHANGED")
        phase(data, "STARTING")
        evidence = start(data, "new", identity)
        require(preserved(data) == keep, "Preserved owner changed")
        other_fences()
        finish(data, "new")
        print(json.dumps({"result": "REGISTRY11_TELEMETRY_RELEASE_READY",
                          "motion": evidence, "can_restart_ms": NEW_RESTART_MS}))
    except BaseException:
        refence(data)
        raise
    finally:
        c.remove_exact(PERMIT, marker(data))


def rollback(data, approved):
    require(approved == data["approval"] and data["phase"] != "ROLLED_BACK",
            "Rollback approval required")
    if data["phase"] != "STAGED":
        c.remove_exact(PERMIT, marker(data))
    checkout(data)
    other_fences()
    if data["phase"] == "STAGED":
        verify_files(data, "old")
        unit_layout(data, loaded=True, gated=False)
        require(not c.exists(MARK) and not c.exists(PERMIT)
                and can_now() == expected_can(data, "old"), "Unexpected staged state")
        phase(data, "ROLLED_BACK")
        return
    verify_files(data, "known")
    keep = preserved(data)
    known_can(data, can_now())
    prior = None
    if data["phase"] == "APPLIED" and all(c.props(u, "ActiveState")["ActiveState"] == "active"
                                         for u in STOP_ORDER):
        try:
            prior = c.owner_checks()[1]()
        except (RuntimeError, OSError, subprocess.CalledProcessError):
            # A broken operational view does not authorize movement or
            # prohibit an explicitly fenced rollback on the restrained bench.
            prior = None
    phase(data, "ROLLING_BACK")
    try:
        block(data)
        stop(data)
        require(preserved(data) == keep, "Preserved owner changed")
        exchange(data, "old")
        configure_can(data, "old")
        phase(data, "RESTORED")
        phase(data, "ROLLBACK_STARTING")
        evidence = start(data, "old", prior)
        require(preserved(data) == keep, "Preserved owner changed")
        other_fences()
        finish(data, "old")
        print(json.dumps({"result": "REGISTRY11_ROLLBACK_READY", "motion": evidence,
                          "can_restart_ms": 0}))
    except BaseException:
        refence(data)
        raise
    finally:
        c.remove_exact(PERMIT, marker(data))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("status", "apply", "rollback"))
    parser.add_argument("--approved-inventory")
    parser.add_argument("--bench-secured", action="store_true",
                        help="Attest chassis restrained, wheels clear, sole CAN owner, local stop available")
    args = parser.parse_args()
    require(os.getresuid() == (0, 0, 0), "sudo required")
    os.umask(0o022)
    stage.trusted(BUNDLE)
    with ExitStack() as locks:
        if args.action != "status":
            for path in (release.JOURNAL / "lock", stage.BUNDLE / "cutover.lock"):
                release.acquire_lock(locks, path)
        lock = BUNDLE / "cutover.lock"
        fd = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        os.close(fd)
        release.acquire_lock(locks, lock)
        data = load()
        if args.action == "status":
            print(json.dumps({"phase": data["phase"], "approval": data["approval"],
                              "maintenance": c.exists(MARK), "boot_permit": c.exists(PERMIT),
                              "can0": can_now()}, indent=2))
            return
        require(args.bench_secured and args.approved_inventory, "Explicit bench and inventory approval required")
        (apply if args.action == "apply" else rollback)(data, args.approved_inventory)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("REGISTRY11_CUTOVER_FAILED:", type(error).__name__, str(error), file=sys.stderr)
        sys.exit(1)
