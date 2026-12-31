"""One coordinated installer for ordinary updates of the installed YORIK runtime.

No provisioning, Registry migration, unit/CAN/network change or arbitrary
destination/command. Existing fenced owner lifecycle remains authoritative.
"""
import argparse
from contextlib import ExitStack
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent / "motion"))
import kiss_release as legacy

r, c, inv, stage, require = legacy.r, legacy.c, legacy.inv, legacy.stage, legacy.require
release, f, incident = legacy.release, legacy.f, legacy.incident
ROOT = inv.ROOT
STORE = Path("/var/lib/yorik-releases")
LOGGER = incident.s.INSTALL
TERMINAL = {"APPLIED", "ROLLED_BACK", "CANCELLED"}
PHASES = TERMINAL | {"STAGED", "MAINTENANCE", "ROLLING_BACK"}
TOOL_PATHS = {"deployment/install.py", "deployment/release_manifest.json",
              "deployment/motion/cutover.py", "deployment/motion/registry11_cutover.py",
              "tests/test_installer.py", "DEPLOYMENT.md", "README.md", "docs/AGENTS.md",
              "MOTION_KISS_AUDIT.md", "docs/ENGINEERING_HISTORY.md",
              "docs/Build_Development/03_Propulsion/Developing.md"}
PROBES = {"motion/yorik_motion_log_tests", "sch/sch_motion_ingress_probe",
          "sch/sch_ownership_probe"}
NATIVE = {
    "motion": (inv.CORE / "bin/yorik_motion", "motion/yorik_motion"),
    "sch": (inv.SCH / "bin/yorik_sch", "sch/yorik_sch"),
    "sdh": (inv.CORE / "bin/yorik_sdh", "sdh/yorik_sdh"),
    "ssm": (inv.CORE / "bin/yorik_ssm", "ssm/yorik_ssm"),
    "monitor": (inv.CORE / "bin/yorik_system_monitor", "monitor/yorik_system_monitor"),
    "logic": (inv.CORE / "bin/yorik_robot_logic", "logic/robot_logic_probe"),
}
PROTO_NAMES = ("ycl_transport_v1", "sdh_state_v1", "sch_command_v1",
               "vision_worker_v1", "storage_service_v1", "logger_event_v1", "motion_command_v1")
# Existing runtime source locations, not arbitrary manifest paths. Shared
# sources select every installed copy; new destinations are never created.
SOURCES = {
    path: (inv.CORE / Path(path).name,) for path in (
        "deployment/core/core_runtime.py", "deployment/core/motion_runtime.py",
        "deployment/core/ssm_runtime.py", "deployment/core/logic_runtime.py",
        "deployment/core/peripheral_runtime.py")
}
SOURCES.update({"deployment/sch/runtime.py": (inv.SCH / "runtime.py",),
                "libraries/sch/client.py": (inv.SCH_CLIENT,),
                "libraries/configuration.py": (inv.CORE / "libraries/configuration.py",)})
for name in ("catalogue", "client", "protocol", "publication", "reader", "recovery",
             "runtime", "service", "media_delivery"):
    path = f"storage/{name}.py"
    SOURCES[path] = (inv.CORE / path, inv.SCH / path)
for name in ("__init__", "capture_authority", "capture_contract", "capture_execution",
             "capture_profiles", "configuration", "image_processing", "manager",
             "preview_protocol", "provider", "sch_capture", "storage_capture", "worker",
             "worker_protocol", "providers/__init__", "providers/picamera2"):
    path = f"vision/{name}.py"
    SOURCES[path] = (inv.CORE / path, inv.SCH / path)
for path in ("libraries/ycl/__init__.py", "libraries/ycl/protocol.py",
             "libraries/ycl/transport.py", "libraries/sdh/client.py",
             "libraries/sdh/lifecycle.py"):
    SOURCES[path] = (inv.CORE / path, inv.SCH / path, LOGGER / path)
for name in ("__init__", "live", "protocol", "runtime", "store"):
    path = f"logger/{name}.py"
    SOURCES[path] = (LOGGER / path,)
for name in ("launch.py", "read_ledger.py"):
    SOURCES["deployment/logger/" + name] = (LOGGER / name,)


def hexhash(value, length=64):
    return isinstance(value, str) and re.fullmatch(f"[0-9a-f]{{{length}}}", value) is not None


def release_id(value):
    require(isinstance(value, str) and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", value),
            "Invalid release ID")
    return value


def catalog(build):
    result = {key: [(dest, build / source, 0o755)] for key, (dest, source) in NATIVE.items()}
    for path, destinations in SOURCES.items():
        result[path] = [(dest, ROOT / path, 0o644) for dest in destinations]
    for name in PROTO_NAMES:
        file = name + "_pb2.py"
        result["binding/" + name] = [(base / "generated" / file,
                                      build / "web-generated" / file, 0o644)
                                     for base in (inv.CORE, inv.SCH, LOGGER)]
    return result


def validate_request(data):
    require(isinstance(data, dict) and set(data) == {"schema", "id", "source_head", "artifacts",
            "build_receipt", "artifact_hashes", "qualification_log", "qualification_marker", "probes"}
            and data["schema"] == 1, "Invalid release request")
    release_id(data["id"])
    require(hexhash(data["source_head"], 40) and hexhash(data["qualification_log"]),
            "Invalid release digest")
    keys = data["artifacts"]
    require(isinstance(keys, list) and keys and all(isinstance(k, str) for k in keys)
            and len(set(keys)) == len(keys)
            and set(keys) <= set(catalog(Path("/unused"))) | {"web"},
            "Unknown, duplicate or empty artifact selection")
    hashes = data["artifact_hashes"]
    require((hashes is None and hexhash(data["build_receipt"])) or
            (data["build_receipt"] is None and isinstance(hashes, dict) and
             set(hashes) == set(keys) and all(
                 (isinstance(v, dict) and set(v) == set(release.WEB_PATHS) and
                  all(hexhash(h) for h in v.values())) if k == "web" else hexhash(v)
                 for k, v in hashes.items())),
            "Invalid artifact receipt")
    require(isinstance(data["qualification_marker"], str) and
            0 < len(data["qualification_marker"]) <= 160 and "\n" not in data["qualification_marker"],
            "Invalid qualification marker")
    probes = data["probes"]
    require(isinstance(probes, dict) and set(probes) <= PROBES
            and all(hexhash(v) for v in probes.values()), "Invalid probe receipt")
    return data


def git(*args):
    return stage.command("git", "-c", "safe.directory=" + str(ROOT), "-C", str(ROOT), *args)


def checkout(source):
    head = stage.checkout_head()
    git("merge-base", "--is-ancestor", source, head)
    require(set(git("diff", "--name-only", "--no-renames", source, head).splitlines()) <= TOOL_PATHS,
            "Runtime/test source changed after qualification")
    return head


def artifact_hashes(build, keys):
    rows = catalog(build)
    return {key: ({name: release.digest(path) for name, path in inv.web_trees(build).items()}
                  if key == "web" else stage.sha(rows[key][0][1])) for key in keys}


def describe(build, ident, artifacts, marker, probes):
    source = stage.read_small(build / "source-head").strip()
    require(source == stage.checkout_head(), "Describe requires the tested checkout")
    require(set(artifacts) <= set(catalog(build)) | {"web"} and set(probes) <= PROBES,
            "Unknown artifact or qualification probe")
    return validate_request({"schema": 1, "id": ident, "source_head": source,
        "artifacts": artifacts, "build_receipt": None,
        "artifact_hashes": artifact_hashes(build, artifacts),
        "qualification_log": stage.sha(build / "qualification.log"),
        "qualification_marker": marker, "probes": {p: stage.sha(build / p) for p in probes}})


def regenerate(folder):
    folders = [ROOT / "contracts" / family / "v1" for family in inv.FAMILIES]
    stage.command("/usr/bin/protoc", *("-I" + str(p) for p in folders),
                  "--python_out=" + str(folder),
                  *(str(p) for root in folders for p in sorted(root.glob("*.proto"))))
    return {"web-generated/" + p.name: stage.sha(p) for p in folder.glob("*_pb2.py")}


def candidate(build, request):
    validate_request(request)
    checkout(request["source_head"])
    require(stage.read_small(build / "source-head").strip() == request["source_head"],
            "Build source differs")
    require(inv.blob(inv.REGISTRY.read_bytes()) == inv.NEW_BLOB, "Unsupported Registry migration")
    if request["artifact_hashes"] is not None:
        hashes = artifact_hashes(build, request["artifacts"])
        require(hashes == request["artifact_hashes"], "Selected artifacts changed")
        with tempfile.TemporaryDirectory(prefix="yorik-generated-check-") as tmp:
            bindings = regenerate(Path(tmp))
        for key, digest in hashes.items():
            if key.startswith("binding/"):
                require(bindings["web-generated/" + key.split("/")[1] + "_pb2.py"] == digest,
                        "Generated binding differs from qualified candidate")
        receipt = {"files": {str(NATIVE[k][0]): hashes[k] for k in hashes if k in NATIVE},
                   "bindings": bindings, "web": hashes.get("web", {})}
    else:
        # Import the already qualified Registry 11 candidate without rebuilding
        # it. New releases use describe's smaller selected-artifact receipt.
        stage.build_inventory(build)
        require(stage.sha(build / inv.RECEIPT) == request["build_receipt"], "Build receipt changed")
        receipt = json.loads(stage.read_small(build / inv.RECEIPT, inv.LIMIT))
        require(receipt["head"] == request["source_head"], "Unexpected build receipt source")
        require(receipt["files"] == {str(dest): stage.sha(src) for dest, (src, _) in inv.files(build).items()}
                and receipt["web"] == {k: release.digest(p) for k, p in inv.web_trees(build).items()}
                and receipt["qualification"] == stage.sha(build / "motion/yorik_motion_bridge_wire_tests"),
                "Build artifacts changed")
        bindings = {}
        for folder, families in (("generated", ("ycl", "sdh", "motion")), ("web-generated", inv.FAMILIES)):
            names = {p.stem + "_pb2.py" for family in families
                     for p in (ROOT / "contracts" / family / "v1").glob("*.proto")}
            require(names == {p.name for p in (build / folder).glob("*_pb2.py")}, "Generated set changed")
            bindings.update({folder + "/" + name: stage.sha(build / folder / name) for name in names})
        require(bindings == receipt["bindings"], "Generated binding changed")
    log = build / "qualification.log"
    # Bound evidence reads; this is an owner-provided qualification record,
    # not a cryptographic attestation by a trusted CI service.
    evidence = stage.read_small(log, 8 * 1024 * 1024)
    require(hashlib.sha256(evidence.encode("utf-8")).hexdigest() == request["qualification_log"]
            and evidence.splitlines()[-1:] ==
            [request["qualification_marker"]], "Qualification log differs or incomplete")
    require(all(stage.sha(build / name) == digest for name, digest in request["probes"].items()),
            "Qualification probe changed")
    return receipt


def installed_catalog(build):
    found = {}
    for key, rows in catalog(build).items():
        existing = [(dest, src, mode) for dest, src, mode in rows if c.exists(dest)]
        if existing:
            found[key] = existing
    return found


def select(build, request, receipt, installed):
    items = {}
    for key in request["artifacts"]:
        if key == "web":
            continue
        require(key in installed, "No installed destination for " + key)
        for dest, src, mode in installed[key]:
            if key in SOURCES:
                require(inv.blob(src.read_bytes()) == git("rev-parse", request["source_head"] + ":" + key),
                        "Source artifact differs: " + key)
                digest = stage.sha(src)
                if request["artifact_hashes"] is not None:
                    require(digest == request["artifact_hashes"][key], "Qualified source changed")
            elif key in NATIVE:
                digest = receipt["files"][str(dest)]
            else:
                digest = receipt["bindings"]["web-generated/" + dest.name]
            require(stage.sha(src) == digest and dest not in items, "Candidate artifact differs")
            items[dest] = (src, mode, digest)
    # Known native/IPC consumers must travel with a changed wire contract.
    coupled = {"binding/motion_command_v1": {"motion", "sch"},
               "binding/sch_command_v1": {"sch", "libraries/sch/client.py", "web"}}
    for key, dependencies in coupled.items():
        if key in request["artifacts"] and any(
                stage.sha(dest, mode) != items[dest][2] for dest, _, mode in installed[key]):
            require(dependencies <= set(request["artifacts"]), "Select wire consumers: " + key)
    # No generated protocol change may be silently left behind in any
    # installed consumer, including Logger's independent wire modules.
    for key, rows in installed.items():
        if key.startswith("binding/"):
            for dest, _, mode in rows:
                if dest not in items:
                    require(stage.sha(dest, mode) == receipt["bindings"]["web-generated/" + dest.name],
                            "Select changed installed binding: " + key)
    return items


def known(data, wanted):
    files, _ = r.hashes(data, wanted)
    return {**{p: (h, 0o644) for p, h in data["baseline"]["preserved"].items()},
            **{p: (h, 0o755) for p, h in data["retained_exec"].items()},
            **{p: (h, data["archives"][p]["mode"]) for p, h in files.items()}}


def check_known(values):
    for name, (digest, mode) in values.items():
        path = Path(name)
        stage.trusted(path.parent)
        require(stage.sha(path, mode) == digest, "Installed baseline differs: " + name)


def current():
    pointer = STORE / "manifest.json"
    if not c.exists(pointer):
        return None
    stage.trusted(STORE)
    stage.sha(pointer, 0o600)
    body = json.loads(stage.read_small(pointer))
    require(set(body) == {"id"}, "Invalid current release pointer")
    return load(STORE / release_id(body["id"]))


def parent():
    prior = current()
    if prior is None:
        # One-time handover of the already applied, immutable KISS release.
        # Subsequent releases rely on the current unified manifest, not on
        # replaying historical deployment code or rebasing the old archive.
        old = legacy.load()
        require(old["phase"] == "APPLIED", "Expected applied KISS parent")
        r.unit_layout(old, loaded=True, gated=False)
        r.verify_files(old, "new")
        legacy.preserved(old)
        folder, wanted = legacy.BUNDLE, "new"
    else:
        folder, old = prior
        require(old["phase"] in TERMINAL, "Previous transaction is not terminal")
        wanted = "new" if old["phase"] == "APPLIED" else "old"
        layout(old, loaded=True, gated=False)
        r.verify_files(old, wanted)
        preserved(old)
    values = known(old, wanted)
    check_known(values)
    return values, {"path": str(folder), "sha256": stage.sha(folder / "manifest.json", 0o600)}


def logger_selected(items):
    return any(LOGGER in dest.parents for dest in items)


def units(data):
    return (*r.STOP_ORDER, incident.LOGGER) if data["logger"] else r.STOP_ORDER


def layout(data, *, loaded, gated=None):
    if data["logger"]:
        # Logger's previously proven coordinated gate includes its owner.
        # No additions to permanent units in this ordinary release.
        incident.unit_layout({**data, "files": {}}, data, loaded=loaded, gated=gated)
    else:
        r.unit_layout(data, loaded=loaded, gated=gated)


def preserved(data):
    result = {}
    for unit in c.PRESERVED:
        if data["logger"] and unit == incident.LOGGER:
            continue
        row = c.props(unit, *c.PROPERTIES)
        # Logger is a live daemon; the two preserved boot/isolation units
        # are completed oneshots (RemainAfterExit), normally without a PID.
        pid_ok = int(row["MainPID"]) > 0 if unit == incident.LOGGER else row["MainPID"] == "0"
        require(row["ActiveState"] == "active" and pid_ok
                and all(row[k] == data["baseline"]["units"][unit][k]
                        for k in ("FragmentPath", "DropInPaths", "UnitFileState")),
                "Independent owner changed: " + unit)
        result[unit] = row
    check_known({**{p: (h, 0o644) for p, h in data["baseline"]["preserved"].items()},
                 **{p: (h, 0o755) for p, h in data["retained_exec"].items()}})
    require(r.can_now() == r.expected_can(data, "new"), "CAN configuration changed")
    return result


def camera_baseline(data):
    # Older frozen release archives implicitly required READY. Their hashes
    # and behavior remain intact; never rewrite a historical manifest.
    camera = data["baseline"].get("camera", "READY")
    require(camera in ("READY", "DEVICE_NOT_FOUND"), "Invalid CAM01 baseline")
    return camera


def inspect(build, request, receipt):
    head = checkout(request["source_head"])
    r.other_fences()
    require(not c.exists(r.MARK) and not c.exists(r.PERMIT), "Outstanding maintenance")
    values, parent_ref = parent()
    installed = installed_catalog(build)
    for rows in installed.values():
        for dest, _, mode in rows:
            stage.trusted(dest.parent)
            values.setdefault(str(dest), (stage.sha(dest, mode), mode))
    for base in (inv.CORE, inv.SCH, LOGGER):
        for path in (base / "generated").glob("*_pb2.py"):
            require(str(path) in values, "Untracked generated binding: " + str(path))
    check_known(values)
    for path in inv.REGISTRIES:
        require(inv.blob(path.read_bytes()) == inv.NEW_BLOB, "Installed Registry differs")
    items = select(build, request, receipt, installed)
    archives = {str(dest): {"name": f"{i:03d}-{dest.name}", "mode": mode}
                for i, (dest, (_, mode, _)) in enumerate(sorted(items.items(), key=lambda row: str(row[0])))}
    before_web = inv.web_inventory()
    after_web = receipt["web"] if "web" in request["artifacts"] else before_web
    before_units = f.current_units()
    unit_files = {name: stage.sha(Path(name), 0o644) for row in before_units.values()
                  for name in (row["FragmentPath"], *row["DropInPaths"].split())}
    identity = c.owner_checks()[1]()
    old = r.motion_evidence(identity, "new", control=True)
    camera = c.ready_peripherals(identity, allow_missing_camera=True)
    incident.verify_process_grants("new")
    can = r.can_now()
    require(can["restart_ms"] == 1000, "CAN restart policy differs")
    baseline_can = {**can, "restart_ms": 0}
    release.validate_can(baseline_can)
    retained = {p: (h, mode) for p, (h, mode) in values.items() if p not in archives}
    data = {"schema": 1, "phase": "STAGED", "id": request["id"], "head": head,
            "request": request, "parent": parent_ref, "logger": logger_selected(items),
            "archives": archives,
            "retained_exec": {p: h for p, (h, mode) in retained.items() if mode == 0o755},
            "baseline": {"units": before_units, "unit_files": unit_files, "identities": identity,
                "motion": f.pair(old), "can0": baseline_can, "camera": camera,
                "preserved": {p: h for p, (h, mode) in retained.items() if mode == 0o644},
                "installed": {p: values[p][0] for p in archives}, "web": before_web,
                "candidate": {"files": {str(p): h for p, (_, _, h) in items.items()}, "web": after_web}}}
    require(any(data["baseline"]["installed"][p] != h
                for p, h in data["baseline"]["candidate"]["files"].items())
            or before_web != after_web, "No artifact changes")
    layout(data, loaded=True, gated=False)
    r.verify_files(data, "old")
    preserved(data)
    return data, items


def web_changes(data):
    before, after = r.hashes(data, "old")[1], r.hashes(data, "new")[1]
    return {name for name in release.WEB_PATHS if before[name] != after[name]}


def verify_bundle(folder, data):
    stage.trusted(folder)
    require(stat.S_IMODE(folder.lstat().st_mode) == 0o700 and data["schema"] == 1
            and data["phase"] in PHASES and data["id"] == data["request"]["id"]
            and stage.token({k: v for k, v in data.items() if k not in ("phase", "approval")})
                == data["approval"], "Invalid release manifest")
    validate_request(data["request"])
    camera_baseline(data)
    permitted = {str(dest): mode for key in data["request"]["artifacts"] if key != "web"
                 for dest, _, mode in catalog(Path("/unused"))[key]}
    require(set(data["archives"]) <= set(permitted) and all(
        entry["mode"] == permitted[path] and entry["name"] == f"{i:03d}-{Path(path).name}"
        for i, (path, entry) in enumerate(sorted(data["archives"].items()))),
        "Unexpected frozen artifact scope")
    require(all(any(str(dest) in data["archives"] for dest, _, _ in catalog(Path("/unused"))[key])
                for key in data["request"]["artifacts"] if key != "web")
            and ("web" in data["request"]["artifacts"] or not web_changes(data)),
            "Missing selected artifact or unexpected Web scope")
    require(data["logger"] == logger_selected(map(Path, data["archives"])), "Logger scope differs")
    for slot, wanted in (("previous", "old"), ("candidate", "new")):
        dest = folder / slot
        stage.trusted(dest)
        files, web = r.hashes(data, wanted)
        require(set(files) == set(data["archives"]) and {p.name for p in dest.iterdir()} ==
                {row["name"] for row in data["archives"].values()} | {"web"}, "Archive inventory differs")
        for path, row in data["archives"].items():
            require(stage.sha(dest / row["name"], row["mode"]) == files[path], "Archive differs: " + path)
        require({p.name for p in (dest / "web").iterdir()} == web_changes(data), "Web archive scope differs")
        for name in web_changes(data):
            require(release.digest(dest / "web" / name, 0) == web[name], "Web archive differs")


def load(folder):
    stage.trusted(folder)
    stage.sha(folder / "manifest.json", 0o600)
    data = json.loads(stage.read_small(folder / "manifest.json", inv.LIMIT))
    require(folder.name == data["id"], "Archive identity differs")
    verify_bundle(folder, data)
    return folder, data


def prepare(build, request):
    require(not c.exists(STORE / request["id"]), "Release ID already exists")
    receipt = candidate(build, request)
    data, items = inspect(build, request, receipt)
    ledger = incident.s.ledger()
    require(bool(ledger["records"]), "Expected existing Logger receipts")
    data["ledger"] = ledger
    data["approval"] = stage.token({k: v for k, v in data.items() if k != "phase"})
    with tempfile.TemporaryDirectory(prefix=".staging-", dir=STORE) as temp:
        tmp = Path(temp)
        gen = tmp / "generated"
        gen.mkdir(mode=0o700)
        generated = regenerate(gen)
        for name, digest in receipt["bindings"].items():
            require(generated["web-generated/" + Path(name).name] == digest,
                    "Independent generated binding differs")
        folder = tmp / request["id"]
        folder.mkdir(mode=0o700)
        for slot, wanted in (("previous", "old"), ("candidate", "new")):
            dest = folder / slot
            dest.mkdir(mode=0o700)
            (dest / "web").mkdir(mode=0o700)
            files, web = r.hashes(data, wanted)
            for path, entry in data["archives"].items():
                src = Path(path) if wanted == "old" else items[Path(path)][0]
                stage.copy_verified(src, dest / entry["name"], entry["mode"], files[path])
            trees = release.WEB_PATHS if wanted == "old" else inv.web_trees(build)
            for name in web_changes(data):
                release.copy_tree(trees[name], dest / "web" / name, web[name], previous=wanted == "old")
            stage.sync_dir(dest / "web")
            stage.sync_dir(dest)
        f.save_manifest(folder, data)
        verify_bundle(folder, data)
        check, _ = inspect(build, request, candidate(build, request))
        require(check == {k: v for k, v in data.items() if k not in ("approval", "ledger")},
                "Baseline changed during staging")
        incident.s.verify_receipts(ledger)
        require(incident.s.ledger()["generation"] == ledger["generation"], "Logger generation changed")
        require(not c.exists(STORE / request["id"]), "Release ID occupied")
        os.rename(folder, STORE / request["id"])
        stage.sync_dir(STORE)
        f.save_manifest(STORE, {"id": request["id"]})
    print(json.dumps({"result": "YORIK_RELEASE_STAGED", "id": data["id"],
                      "approval": data["approval"],
                      "files": {name: {"old": data["baseline"]["installed"][name],
                                      "new": data["baseline"]["candidate"]["files"][name]}
                                for name in data["archives"]},
                      "web": {name: {"old": data["baseline"]["web"][name],
                                    "new": data["baseline"]["candidate"]["web"][name]}
                              for name in web_changes(data)},
                      "stopped_units": list(units(data)),
                      "camera_before": camera_baseline(data),
                      "source": request["source_head"], "actuation_qualified": False}))


def phase(folder, data, value):
    data["phase"] = value
    f.save_manifest(folder, data)
    print("YORIK_RELEASE_PHASE", value, flush=True)


def blocked(data):
    c.exact_file(r.MARK, r.marker(data))
    require(not c.exists(r.PERMIT), "Boot permit present")
    layout(data, loaded=True, gated=True)


def block(data):
    if not data["logger"]:
        r.block(data)
        return
    layout(data, loaded=False)
    c.remove_exact(r.PERMIT, r.marker(data))
    c.create_exact(r.MARK, r.marker(data))
    for unit in units(data):
        c.create_exact(r.gate_path(unit), r.GATE_BYTES)
    c.ctl("daemon-reload")
    blocked(data)


def stop(data, expected=None):
    if not data["logger"]:
        r.stop(data, expected, allow_control=True)
    else:
        incident.stop({**data, "files": {}}, data, expected)


def exchange(folder, data, wanted):
    # Reuse the proven file/tree exchange for the usual coordinated cohort.
    # It skips unchanged Web trees, so those need no archive copies.
    if not data["logger"]:
        r.exchange(data, wanted, bundle=folder)
        return
    blocked(data)
    c.absent()
    incident.logger_absent()
    r.verify_files(data, "known")
    target, target_web = r.hashes(data, wanted)
    archive = folder / ("candidate" if wanted == "new" else "previous")
    for name, entry in data["archives"].items():
        dest = Path(name)
        current_hash = stage.sha(dest, entry["mode"])
        if current_hash == target[name]:
            continue
        with tempfile.TemporaryDirectory(prefix=".yorik-exchange-", dir=dest.parent) as tmp:
            src = Path(tmp) / "file"
            stage.copy_verified(archive / entry["name"], src, entry["mode"], target[name])
            require(stage.sha(dest, entry["mode"]) == current_hash, "Destination changed")
            os.replace(src, dest)
            stage.sync_dir(dest.parent)
    for name, dest in release.WEB_PATHS.items():
        current_hash = release.digest(dest, 0)
        if current_hash == target_web[name]:
            continue
        with tempfile.TemporaryDirectory(prefix=".yorik-web-", dir=dest.parent) as tmp:
            tree = Path(tmp) / "tree"
            release.copy_tree(archive / "web" / name, tree, target_web[name], previous=True)
            require(release.digest(dest, 0) == current_hash, "Web destination changed")
            r.exchange_tree(dest, tree)
            stage.sync_dir(dest.parent)
            stage.sync_dir(Path(tmp))
    r.verify_files(data, wanted)


def start(data, previous):
    allow_missing_camera = camera_baseline(data) == "DEVICE_NOT_FOUND"
    if not data["logger"]:
        evidence = r.start(data, "new", previous, control=True,
                           allow_missing_camera=allow_missing_camera)
        generation = data["ledger"]["generation"]
    else:
        blocked(data)
        c.absent()
        incident.logger_absent()
        r.verify_files(data, "new")
        preserved(data)
        require(not c.exists(r.PAIR) and not any(c.exists(p) for p in r.TICKETS), "Stale Motion pair")
        c.create_exact(r.PERMIT, r.marker(data))
        c.ctl("start", incident.LOGGER)
        page = incident.wait_ledger(lambda p: p["generation"] != data["ledger"]["generation"])
        generation = page["generation"]
        incident.capabilities(sockets=True)
        incident.s.verify_receipts(data["ledger"])
        c.ctl("start", *reversed(r.STOP_ORDER), timeout=180)
        for unit in units(data):
            status = c.props(unit, "ActiveState", "MainPID")
            require(status["ActiveState"] == "active" and int(status["MainPID"]) > 0,
                    "Owner not active: " + unit)
        identity = c.owner_checks()[1]()
        for prior in (data["baseline"]["identities"], previous):
            if prior is not None:
                require(identity["monitor"]["generation"] != prior["monitor"]["generation"]
                        and identity["sch"]["generation"] != prior["sch"]["generation"]
                        and all(identity[n]["epoch"] != prior[n]["epoch"] for n in ("ssm", "logic")),
                        "Old owner generation survived")
        c.ready_peripherals(identity, allow_missing_camera=allow_missing_camera)
        evidence = r.motion_evidence(identity, "new", control=True)
        old = data["baseline"]["motion"]
        require(evidence["motion"] != old["motion"]
                and not set(evidence["epochs"].values()) & set(old["epochs"].values()),
                "Old Motion grants survived")
    incident.verify_process_grants("new")
    incident.wait_ledger(lambda p: p["generation"] == generation
                         and incident.motion_receipt(p, evidence["motion"]))
    incident.s.verify_receipts(data["ledger"])
    require(incident.s.ledger()["generation"] == generation, "Logger generation changed")
    r.verify_files(data, "new")
    return evidence


def apply(folder, data, approved, wanted):
    require(approved == data["approval"], "Explicit inventory approval required")
    require(wanted in ("old", "new") and
            (data["phase"] == "STAGED" if wanted == "new" else
             data["phase"] in {"MAINTENANCE", "APPLIED", "ROLLING_BACK"}), "Unexpected release phase")
    require(checkout(data["request"]["source_head"]) == data["head"]
            and stage.sha(Path(data["parent"]["path"]) / "manifest.json", 0o600)
                == data["parent"]["sha256"], "Staged source or parent changed")
    r.other_fences()
    r.verify_files(data, "known")
    keep = preserved(data)
    identity = old = None
    if wanted == "new":
        require(not c.exists(r.MARK) and not c.exists(r.PERMIT), "Unexpected staged fence")
        layout(data, loaded=True, gated=False)
        r.verify_files(data, "old")
        require(f.current_units() == data["baseline"]["units"], "Owner PIDs changed since staging")
        identity = c.owner_checks()[1]()
        old = r.motion_evidence(identity, "new", control=True)
        require(identity == data["baseline"]["identities"] and f.pair(old) == data["baseline"]["motion"],
                "Owner generations changed")
        camera = camera_baseline(data)
        require(c.ready_peripherals(identity, allow_missing_camera=camera == "DEVICE_NOT_FOUND") == camera,
                "CAM01 changed since staging; cancel and restage")
        incident.s.verify_receipts(data["ledger"])
        require(incident.s.ledger()["generation"] == data["ledger"]["generation"], "Logger generation changed")
    transition = "MAINTENANCE" if wanted == "new" else "ROLLING_BACK"
    phase(folder, data, transition)
    try:
        block(data)
        if wanted == "new":
            require(c.owner_checks()[1]() == identity, "Owner changed before stop")
        stop(data, old)
        r.verify_files(data, "old" if wanted == "new" else "known")
        require(preserved(data) == keep, "Independent owner changed before exchange")
        exchange(folder, data, wanted)
        view = deepcopy(data)
        files, web = r.hashes(data, wanted)
        view["baseline"]["candidate"] = {"files": files, "web": web}
        evidence = start(view, identity)
        require(preserved(view) == keep, "Independent owner changed")
        phase(folder, data, "APPLIED" if wanted == "new" else "ROLLED_BACK")
        c.remove_exact(r.MARK, r.marker(data))
        c.remove_exact(r.PERMIT, r.marker(data))
        for unit in units(data):
            c.remove_exact(r.gate_path(unit), r.GATE_BYTES)
        c.ctl("daemon-reload")
        layout(data, loaded=True, gated=False)
        print(json.dumps({"result": "YORIK_RELEASE_READY" if wanted == "new" else "YORIK_ROLLBACK_READY",
                          "motion": evidence, "actuation_qualified": False}))
    except BaseException:
        try:
            phase(folder, data, transition)
            block(data)
            stop(data)
        except Exception as error:
            print("YORIK_RELEASE_REFENCE_FAILED:", error, file=sys.stderr)
        raise
    finally:
        c.remove_exact(r.PERMIT, r.marker(data))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("describe", "stage", "status", "apply", "rollback", "cancel"))
    parser.add_argument("--build", type=Path)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--id")
    parser.add_argument("--artifacts", nargs="+")
    parser.add_argument("--marker")
    parser.add_argument("--probes", nargs="*", default=[])
    parser.add_argument("--approved-inventory")
    parser.add_argument("--bench-secured", action="store_true")
    args = parser.parse_args()
    if args.action == "describe":
        require(os.getuid() != 0 and args.build and args.id and args.artifacts and args.marker,
                "Describe requires normal user, build, ID, artifacts and marker")
        print(json.dumps(describe(args.build.resolve(strict=True), args.id, args.artifacts,
                                  args.marker, args.probes), indent=2))
        return
    require(os.getresuid() == (0, 0, 0), "sudo required")
    os.umask(0o022)
    with ExitStack() as locks:
        for path in (release.JOURNAL / "lock", stage.BUNDLE / "cutover.lock", r.BUNDLE / "cutover.lock"):
            release.acquire_lock(locks, path)
        if not c.exists(STORE):
            stage.trusted(STORE.parent)
            STORE.mkdir(mode=0o700)
            stage.sync_dir(STORE.parent)
        stage.trusted(STORE)
        require(stat.S_IMODE(STORE.lstat().st_mode) == 0o700, "Unexpected release store mode")
        if args.action == "stage":
            require(args.build and args.manifest, "Stage requires build and manifest")
            prepare(args.build.resolve(strict=True),
                    validate_request(json.loads(stage.read_small(args.manifest, 65536))))
            return
        current_release = current()
        require(current_release is not None, "No unified release")
        folder, data = current_release
        if args.action == "status":
            print(json.dumps({"id": data["id"], "phase": data["phase"], "approval": data["approval"],
                              "maintenance": c.exists(r.MARK), "boot_permit": c.exists(r.PERMIT)}))
        elif args.action == "cancel":
            require(data["phase"] == "STAGED" and args.approved_inventory == data["approval"]
                    and not c.exists(r.MARK) and not c.exists(r.PERMIT), "Cannot cancel active release")
            r.verify_files(data, "old")
            phase(folder, data, "CANCELLED")
        else:
            require(args.bench_secured and args.approved_inventory, "Bench and inventory approval required")
            apply(folder, data, args.approved_inventory, "new" if args.action == "apply" else "old")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("YORIK_RELEASE_FAILED:", type(error).__name__, str(error), file=sys.stderr)
        sys.exit(1)
