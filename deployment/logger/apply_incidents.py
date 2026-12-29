"""Consume the frozen incident-Logger release under the existing maintenance fence.

No drive request or CAN configuration. Rollback restores the producer artifacts
but retains the additive Logger reader, routes and groups: durable new-source
receipts cannot be read by the older wire/store.
"""
import argparse
from contextlib import ExitStack
import grp
import json
import os
from pathlib import Path
import pwd
import re
import stat
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stage_incidents as s

stable, r, c, inv, stage, require = s.stable, s.r, s.c, s.inv, s.stage, s.require
LOGGER = "yorik-logger.service"
STOP = (*r.STOP_ORDER, LOGGER)
SCOPE = ("sch", "ssm", "logic", "read", "motion", "web")
PHASES = {"STAGED", "MAINTENANCE", "EXCHANGED", "STARTING", "APPLIED",
          "ROLLING_BACK", "ROLLED_BACK"}
TOOLS = {"deployment/logger/apply_incidents.py", "tests/test_logger_incidents_apply.py",
         "logger/Developing.md", "docs/ENGINEERING_HISTORY.md"}


def load():
    stage.trusted(s.BUNDLE)
    path = s.BUNDLE / "manifest.json"
    stage.sha(path, 0o600)
    data = json.loads(stage.read_small(path, inv.LIMIT))
    require(data["phase"] in PHASES, "Unknown incident release phase")
    s.verify_bundle(s.BUNDLE, {**data, "phase": "STAGED"})
    return data


def phase(data, value):
    require(value in PHASES, "Unknown incident release phase")
    stable.f.save_manifest(s.BUNDLE, {**data, "phase": value})
    data["phase"] = value
    print(s.LABEL + "_PHASE", value, flush=True)


def checkout(data):
    head = stage.checkout_head()
    if head != data["head"]:
        git = ("git", "-c", "safe.directory=" + str(inv.ROOT), "-C", str(inv.ROOT))
        stage.command(*git, "merge-base", "--is-ancestor", data["head"], head)
        changed = set(stage.command(*git, "diff", "--name-only", "--no-renames",
                                    data["head"], head, "--").splitlines())
        require(changed and changed <= TOOLS, "Checkout differs beyond incident cutover tooling")


def parent(data):
    prior = stable.i.load(stable.BUNDLE)
    require(prior["phase"] == "APPLIED" and stage.sha(
        stable.BUNDLE / "manifest.json", 0o600) == data["baseline"]["parent"],
        "Stabilization archive changed")
    return prior


def server_file(name):
    path = Path(name)
    return (s.INSTALL in path.parents or path in (Path("/etc/sysusers.d/yorik-logger.conf"),
                                                 Path("/etc/tmpfiles.d/yorik-logger.conf")))


def target_key(name, wanted):
    require(wanted in ("new", "rollback"), "Unknown incident release target")
    return "new" if wanted == "new" or server_file(name) else "old"


def verify_files(data, wanted):
    current = s.snapshot(s.entries(Path("/unused")))
    for name, row in data["files"].items():
        keys = ("old", "new") if wanted == "known" else (
            "old" if wanted == "old" else target_key(name, wanted),)
        require(current[name] in tuple(row[k] for k in keys), "Unexpected artifact: " + name)
    return current


def retained_tree(root, ignored):
    result = {}
    def visit(path):
        relative = str(path.relative_to(root))
        if relative in ignored:
            return
        info = path.lstat()
        require(info.st_uid == info.st_gid == 0 and not info.st_mode & 0o022,
                "Untrusted retained Web artifact: " + str(path))
        if stat.S_ISDIR(info.st_mode):
            result[relative] = "directory"
            for child in path.iterdir():
                visit(child)
        else:
            require(stat.S_ISREG(info.st_mode), "Unexpected retained Web artifact: " + str(path))
            result[relative] = stage.sha(path, 0o644)
    visit(root)
    return result


def retained(data, prior):
    old, web = r.hashes(prior, "new")
    for name, digest in old.items():
        if name not in data["files"]:
            require(stage.sha(Path(name), prior["archives"][name]["mode"]) == digest,
                    "Retained installed file changed: " + name)
    for name, digest in {**prior["baseline"]["preserved"],
                         **data["baseline"]["common_bindings"]}.items():
        require(stage.sha(Path(name), 0o644) == digest, "Retained binding changed: " + name)
    app = stable.release.WEB_PATHS["app"]
    ignored = {str(Path(name).relative_to(app)) for name in data["files"] if app in Path(name).parents}
    require(retained_tree(app, ignored) == retained_tree(stable.BUNDLE / "candidate/web/app", ignored)
            and stable.release.digest(stable.release.WEB_PATHS["dist"], 0) == web["dist"],
            "Retained Web release changed")
    require(r.can_now() == data["baseline"]["can"], "CAN configuration changed")
    for unit in c.PRESERVED:
        if unit != LOGGER:
            require(c.props(unit, *c.PROPERTIES) == data["baseline"]["units"][unit],
                    "Independent unit changed: " + unit)


def unit_layout(data, prior, *, loaded, gated=None):
    units = data["baseline"]["units"]
    hashes = prior["baseline"]["unit_files"]
    require(set(units) == set(inv.UNITS_ALL), "Unexpected unit scope")
    for unit, before in units.items():
        fragment = Path(before["FragmentPath"])
        require(fragment == inv.UNITS / unit, "Unexpected unit fragment")
        base = set(before["DropInPaths"].split())
        added = {name for name in data["files"] if Path(name).parent == inv.UNITS / (unit + ".d")}
        for name in (str(fragment), *base):
            path = Path(name)
            stage.trusted(path.parent)
            require(stage.sha(path, 0o644) == hashes[name], "Retained unit file changed: " + name)
            if unit in STOP:
                require(not re.search(r"^\s*Condition[^=\n]*=\s*\|", path.read_text(), re.M),
                        "Existing trigger condition incompatible with release fence")
        gate = r.gate_path(unit)
        optional = {str(gate)} if unit in STOP else set()
        if unit in STOP:
            require(all(Path(p).name < r.GATE for p in base | added),
                    "Later drop-in can override fence")
            if c.exists(gate):
                c.exact_file(gate, r.GATE_BYTES)
            if gated is not None:
                require(c.exists(gate) == gated, "Unexpected maintenance gate: " + unit)
        actual = c.props(unit, *c.PROPERTIES)
        wanted = base | {p for p in added | optional if c.exists(Path(p))}
        observed = set(actual["DropInPaths"].split())
        require(actual["FragmentPath"] == str(fragment) and
                actual["UnitFileState"] == before["UnitFileState"] and
                (observed == wanted if loaded else base <= observed <= base | added | optional),
                "Unknown unit layout: " + unit)
        folder = inv.UNITS / (unit + ".d")
        if c.exists(folder):
            stage.trusted(folder)
            require(all(str(p) in base | added | optional for p in folder.iterdir()),
                    "Unknown local drop-in: " + unit)


def block(data, prior):
    verify_files(data, "known")
    unit_layout(data, prior, loaded=False)
    c.remove_exact(r.PERMIT, r.marker(data))
    c.create_exact(r.MARK, r.marker(data))
    for unit in STOP:
        c.create_exact(r.gate_path(unit), r.GATE_BYTES)
    c.ctl("daemon-reload")
    verify_blocked(data, prior)
    print(s.LABEL + "_FENCED", flush=True)


def verify_blocked(data, prior):
    c.exact_file(r.MARK, r.marker(data))
    require(not c.exists(r.PERMIT), "Boot-local permit still present")
    unit_layout(data, prior, loaded=True, gated=True)


def logger_absent():
    info = c.props(LOGGER, "ActiveState", "MainPID", "ControlPID")
    require(info["ActiveState"] in ("inactive", "failed") and
            info["MainPID"] == info["ControlPID"] == "0", "Logger still present")
    uid = pwd.getpwnam("yorik-logger").pw_uid
    require(uid > 0, "Invalid Logger UID")
    c.owner_checks()[2](uid)


def stop(data, prior, expected=None):
    verify_blocked(data, prior)
    for unit in r.STOP_ORDER:
        c.ctl("stop", unit)
    c.absent()
    r.clear_retired_pair(expected, allow_control=True)
    c.ctl("stop", LOGGER)
    logger_absent()


def exchange(data, prior, wanted):
    verify_blocked(data, prior)
    c.absent()
    logger_absent()
    current = verify_files(data, "known")
    for name, row in data["files"].items():
        dest = Path(name)
        stage.trusted(dest.parent)
        key = target_key(name, wanted)
        desired = row[key]
        if current[name] == desired:
            continue
        def observed():
            return stage.sha(dest, row["mode"]) if c.exists(dest) else None
        if desired is None:
            require(observed() == current[name], "Destination changed")
            dest.unlink()
            stage.sync_dir(dest.parent)
        else:
            archive = s.BUNDLE / ("candidate" if key == "new" else "previous") / row["name"]
            with tempfile.TemporaryDirectory(prefix=".logger-incident-exchange-", dir=dest.parent) as tmp:
                candidate = Path(tmp) / "file"
                stage.copy_verified(archive, candidate, row["mode"], desired)
                require(observed() == current[name], "Destination changed")
                os.replace(candidate, dest)
                stage.sync_dir(dest.parent)
    verify_files(data, wanted)


def group_ids():
    groups = {name: grp.getgrnam("yorik-logger-" + name).gr_gid for name in SCOPE}
    owner = pwd.getpwnam("yorik-logger")
    require(owner.pw_uid > 0 and owner.pw_gid == grp.getgrnam("yorik-logger").gr_gid
            and min(groups.values()) > 0 and len(set(groups.values()) | {owner.pw_gid}) == len(SCOPE) + 1,
            "Logger group identities overlap")
    for name in ("motion", "web"):
        gid = groups[name]
        require(not grp.getgrnam("yorik-logger-" + name).gr_mem and
                all(g.gr_gid != gid or g.gr_name == "yorik-logger-" + name for g in grp.getgrall())
                and all(p.pw_gid != gid for p in pwd.getpwall()), "Unexpected writer membership")
    return owner, groups


def provision():
    old = {name: grp.getgrnam("yorik-logger-" + name).gr_gid for name in SCOPE[:4]}
    owner_before = pwd.getpwnam("yorik-logger")
    stage.command("systemd-sysusers", "/etc/sysusers.d/yorik-logger.conf")
    owner, groups = group_ids()
    require(owner.pw_uid == owner_before.pw_uid and owner.pw_gid == owner_before.pw_gid and
            all(groups[k] == v for k, v in old.items()), "Existing Logger identities changed")
    stage.command("systemd-tmpfiles", "--create", "/etc/tmpfiles.d/yorik-logger.conf")


def capabilities(*, sockets=False):
    owner, groups = group_ids()
    if sockets:
        for name, gid in groups.items():
            parent = Path("/run/yorik-logger") / name
            info = parent.lstat()
            require(stat.S_ISDIR(info.st_mode) and info.st_uid == owner.pw_uid
                    and info.st_gid == gid and stat.S_IMODE(info.st_mode) == 0o2750,
                    "Unexpected Logger directory capability")
            for lane in (("read",) if name == "read" else ("normal", "critical")):
                info = (parent / (lane + ".sock")).lstat()
                require(stat.S_ISSOCK(info.st_mode) and info.st_uid == owner.pw_uid
                        and info.st_gid == gid and stat.S_IMODE(info.st_mode) == 0o660,
                        "Unexpected Logger socket capability")
    return owner, groups


def verify_process_grants(wanted):
    owner, groups = capabilities(sockets=True)
    grants = {"yorik-sch.service": {groups["sch"]}, "yorik-ssm.service": {groups["ssm"]},
              "yorik-robot-logic.service": {groups["logic"]}, "yorik-web.service": {groups["read"]},
              LOGGER: {owner.pw_gid}}
    if wanted == "new":
        grants["yorik-web.service"].add(groups["web"])
        grants["yorik-motion.service"] = {groups["motion"]}
    all_groups = set(groups.values()) | {owner.pw_gid}
    for unit in STOP:
        pid = c.props(unit, "MainPID")["MainPID"]
        require(int(pid) > 0, "Missing owner: " + unit)
        fields = dict(line.split(":", 1) for line in Path("/proc", pid, "status").read_text().splitlines()
                      if ":" in line)
        effective = set(map(int, (fields["Gid"] + fields["Groups"]).split()))
        require(effective & all_groups == grants.get(unit, set()) and
                c.props(unit, "MainPID")["MainPID"] == pid, "Unexpected Logger grant: " + unit)


def wait_ledger(predicate, seconds=30):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            page = s.ledger()
            if c.props(LOGGER, "ActiveState")["ActiveState"] == "active" and predicate(page):
                return page
        except (ValueError, subprocess.SubprocessError):
            pass
        time.sleep(0.25)
    raise RuntimeError("Logger readiness or receipt deadline")


def motion_receipt(page, instance):
    return any(row["source"] == "MOTION" and row["instance"] == instance and
               row["code"] == "MOTION_PHASE" for row in page["records"])


def start(data, prior, wanted):
    verify_blocked(data, prior)
    verify_files(data, wanted)
    retained(data, prior)
    c.absent()
    logger_absent()
    require(not c.exists(r.PAIR) and not any(c.exists(p) for p in r.TICKETS), "Stale Motion pair")
    c.create_exact(r.PERMIT, r.marker(data))
    c.ctl("start", LOGGER)
    page = wait_ledger(lambda p: p["generation"] != data["ledger"]["generation"])
    capabilities(sockets=True)
    s.verify_receipts(data["ledger"])
    c.ctl("start", *reversed(r.STOP_ORDER), timeout=180)
    for unit in STOP:
        status = c.props(unit, "ActiveState", "MainPID")
        require(status["ActiveState"] == "active" and int(status["MainPID"]) > 0,
                "Owner not active: " + unit)
    identity = c.owner_checks()[1]()
    old_identity = data["baseline"]["identities"]
    require(identity["monitor"]["generation"] != old_identity["monitor"]["generation"] and
            identity["sch"]["generation"] != old_identity["sch"]["generation"] and
            all(identity[n]["epoch"] != old_identity[n]["epoch"] for n in ("ssm", "logic")),
            "Old owner generation survived")
    c.ready_peripherals(identity)
    motion = r.motion_evidence(identity, "new", control=True)
    require(motion["motion"] != data["baseline"]["motion"]["motion"] and
            not set(motion["epochs"].values()) & set(data["baseline"]["motion"]["epochs"].values()),
            "Old Motion grants survived")
    verify_process_grants(wanted)
    if wanted == "new":
        generation = page["generation"]
        page = wait_ledger(lambda p: p["generation"] == generation and
                           motion_receipt(p, motion["motion"]))
    s.verify_receipts(data["ledger"])
    require(s.ledger()["generation"] == page["generation"], "Logger generation changed during acceptance")
    retained(data, prior)
    verify_files(data, wanted)
    return {"generation": page["generation"], "motion": motion,
            "motion_event": wanted == "new",
            "web_event": "PENDING_OWNER_CONNECTION" if wanted == "new" else "DISABLED",
            "previous_receipts": len(data["ledger"]["records"])}


def finish(data, prior, wanted):
    phase(data, "APPLIED" if wanted == "new" else "ROLLED_BACK")
    c.remove_exact(r.MARK, r.marker(data))
    c.remove_exact(r.PERMIT, r.marker(data))
    for unit in STOP:
        c.remove_exact(r.gate_path(unit), r.GATE_BYTES)
    c.ctl("daemon-reload")
    unit_layout(data, prior, loaded=True, gated=False)


def apply(data, approved, wanted):
    require(approved == data["approval"], "Explicit inventory approval required")
    require(wanted in ("new", "rollback") and
            (data["phase"] == "STAGED" if wanted == "new" else data["phase"] not in ("STAGED", "ROLLED_BACK")),
            "Unexpected incident release phase")
    checkout(data)
    prior = parent(data)
    r.other_fences()
    retained(data, prior)
    verify_files(data, "known")
    expected = None
    if wanted == "new":
        require(s.baseline(s.entries(Path("/unused"))) == data["baseline"],
                "Staged baseline changed; inspect before exchange")
        s.verify_receipts(data["ledger"])
        expected = data["baseline"]["motion"]
    phase(data, "MAINTENANCE" if wanted == "new" else "ROLLING_BACK")
    try:
        block(data, prior)
        stop(data, prior, expected)
        exchange(data, prior, wanted)
        provision()
        c.ctl("daemon-reload")
        verify_blocked(data, prior)
        phase(data, "EXCHANGED")
        phase(data, "STARTING")
        result = start(data, prior, wanted)
        finish(data, prior, wanted)
    except BaseException:
        # Keep a partial exchange fenced. Never restart on failure.
        try:
            phase(data, "MAINTENANCE" if wanted == "new" else "ROLLING_BACK")
            block(data, prior)
            stop(data, prior)
        except Exception as error:
            print(s.LABEL + "_REFENCE_FAILED:", error, file=sys.stderr)
        raise
    finally:
        c.remove_exact(r.PERMIT, r.marker(data))
    print(json.dumps({"result": s.LABEL + ("_READY" if wanted == "new" else "_PRODUCERS_ROLLED_BACK"),
                      **result, "actuation_qualified": False}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("status", "apply", "rollback"))
    parser.add_argument("--approved-inventory")
    parser.add_argument("--bench-secured", action="store_true")
    args = parser.parse_args()
    require(os.getresuid() == (0, 0, 0), "sudo required")
    os.umask(0o022)
    with ExitStack() as locks:
        for path in (stable.release.JOURNAL / "lock", stage.BUNDLE / "cutover.lock",
                     r.BUNDLE / "cutover.lock"):
            stable.release.acquire_lock(locks, path)
        data = load()
        if args.action == "status":
            print(json.dumps({"phase": data["phase"], "approval": data["approval"],
                              "maintenance": c.exists(r.MARK), "boot_permit": c.exists(r.PERMIT)}))
        else:
            require(args.bench_secured and args.approved_inventory, "Bench and inventory approval required")
            apply(data, args.approved_inventory, "new" if args.action == "apply" else "rollback")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(s.LABEL + "_FAILED:", type(error).__name__, str(error), file=sys.stderr)
        sys.exit(1)
