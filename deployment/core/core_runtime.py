"""Finite systemd lifecycle hooks; no persistent Python supervisor.

Installed root-owned under /usr/local/libexec/yorik-core. The native launch paths
exec native binaries as the dedicated non-root service users. Root-only hooks
access the lifecycle endpoint; a launch grant is never producer-writable.
"""
from dataclasses import dataclass
import grp
import json
import os
from pathlib import Path
import pwd
import stat
import sys
import tempfile
import time

INSTALL = Path("/usr/local/libexec/yorik-core")
RUN = Path("/run/yorik-core")
PRODUCERS = ("system.monitor.computing", "system.monitor.storage", "system.monitor.network",
             "network.management.profile")
SAFETY_PRODUCERS = ("system.safety.monitor",)
LOGIC_PRODUCERS = ("robot.logic.program",)
VISION_PRODUCERS = ("vision.camera.cam01", "vision.configuration")
STORAGE_PRODUCERS = ("storage.service.status", "storage.service.capacity")
MOTION_PRODUCERS = ("motion.propulsion.battery", "motion.propulsion.velocity",
                    "motion.propulsion.imu", "motion.propulsion.diagnostics")
PRINCIPAL_PRODUCERS = {"system": PRODUCERS, "safety": SAFETY_PRODUCERS, "logic": LOGIC_PRODUCERS,
                       "vision": VISION_PRODUCERS, "storage": STORAGE_PRODUCERS, "motion": MOTION_PRODUCERS}
USERS = ("yorik-sdh", "yorik-monitor", "yorik-ssm", "yorik-logic", "yorik-vision", "yorik-storage")
GROUPS = ("yorik-sdh", "yorik-sdh-read", "yorik-sdh-admin", "yorik-sdh-system",
          "yorik-sdh-safety", "yorik-sdh-logic", "yorik-sdh-vision", "yorik-sdh-storage")
GRANT_BYTES = 4096


def require(ok, label):
    if not ok:
        raise RuntimeError(label)


@dataclass(frozen=True)
class Identities:
    sdh_uid: int
    sdh_gid: int
    monitor_uid: int
    reader_gid: int
    admin_gid: int
    writer_gid: int
    ssm_uid: int
    safety_gid: int
    logic_uid: int
    logic_gid: int
    vision_uid: int
    vision_gid: int
    storage_uid: int
    storage_gid: int

    @classmethod
    def load(cls):
        users = tuple(pwd.getpwnam(n) for n in USERS)
        sdh, monitor, ssm, logic, vision, storage = users
        groups = [grp.getgrnam(n) for n in GROUPS]
        gids = [g.gr_gid for g in groups]
        require(min(u.pw_uid for u in users) > 0
                and len({u.pw_uid for u in users}) == len(users)
                and all(g > 0 for g in gids) and len(set(gids)) == len(GROUPS),
                "Core identity overlap")
        require(sdh.pw_gid == gids[0] and monitor.pw_gid == gids[3] and ssm.pw_gid == gids[4] and logic.pw_gid == gids[5]
                and vision.pw_gid == gids[6] and storage.pw_gid == gids[7],
                "Unexpected core primary group")
        for user in users:
            require(user.pw_dir == "/nonexistent" and user.pw_shell == "/usr/sbin/nologin",
                    "Unexpected core service account")
        require(all(not g.gr_mem for g in groups), "Unexpected core group membership")
        for user in pwd.getpwall():
            if user.pw_gid in gids:
                require(user.pw_name in USERS, "Unrelated primary group")
        for group in grp.getgrall():
            require(not (set(USERS) & set(group.gr_mem)),
                    "Unexpected service supplementary groups")
        return cls(sdh.pw_uid, gids[0], monitor.pw_uid, gids[1], gids[2], gids[3], ssm.pw_uid, gids[4], logic.pw_uid, gids[5],
                   vision.pw_uid, gids[6], storage.pw_uid, gids[7])

    def endpoints(self, ipc):
        return ((ipc / "read/snapshot.sock", self.reader_gid),
                (ipc / "read/state.sock", self.reader_gid),
                (ipc / "admin/lifecycle.sock", self.admin_gid),
                (ipc / "system/receiver.sock", self.writer_gid),
                (ipc / "safety/receiver.sock", self.safety_gid),
                (ipc / "logic/receiver.sock", self.logic_gid),
                (ipc / "vision/receiver.sock", self.vision_gid),
                (ipc / "storage/receiver.sock", self.storage_gid))


def motion_enabled():
    return os.environ.get("YORIK_MOTION_ENABLED") == "1"


def motion_writer_gid():
    group = grp.getgrnam("yorik-sdh-motion")
    user = pwd.getpwnam("yorik-motion")
    require(group.gr_gid > 0 and group.gr_gid not in {grp.getgrnam(n).gr_gid for n in GROUPS}
            and not group.gr_mem and user.pw_gid == group.gr_gid and user.pw_uid > 0
            and all(p.pw_name == user.pw_name for p in pwd.getpwall() if p.pw_gid == group.gr_gid),
            "Invalid Motion writer identity")
    return group.gr_gid


def directory(path, uid, gid, mode):
    info = path.lstat()
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == uid and info.st_gid == gid
            and stat.S_IMODE(info.st_mode) == mode, "Unexpected directory: " + str(path))


def no_process(uid, proc=Path("/proc")):
    """Independent confirmation in addition to systemd's serialized unit jobs."""
    for entry in proc.iterdir():
        if not entry.name.isdecimal():
            continue
        try:
            status = (entry / "status").read_bytes()
        except (FileNotFoundError, ProcessLookupError):
            continue
        line = next((line for line in status.splitlines() if line.startswith(b"Uid:")), None)
        require(line is not None, "Cannot verify process UID")
        uids = [int(value) for value in line.split()[1:]]
        require(len(uids) == 4 and uid not in uids, "Previous Monitor identity still present")


@dataclass(frozen=True)
class Grant:
    generation: str
    epochs: tuple

    @classmethod
    def from_state(cls, state, principal="system"):
        producers = PRINCIPAL_PRODUCERS[principal]
        require(state.principal == principal and set(dict(state.epochs)) == set(producers)
                and len(state.epochs) == len(producers), "Unexpected producer group")
        return cls(state.sdh_generation, tuple((p, dict(state.epochs)[p]) for p in producers))

    def as_dict(self):
        return {"generation": self.generation, "epochs": dict(self.epochs)}

    @classmethod
    def parse(cls, body, principal="system"):
        from libraries.ycl.protocol import _valid_id
        producers = PRINCIPAL_PRODUCERS[principal]
        require(isinstance(body, dict) and set(body) == {"generation", "epochs"}
                and _valid_id(body["generation"]) and isinstance(body["epochs"], dict)
                and set(body["epochs"]) == set(producers)
                and all(_valid_id(x) for x in body["epochs"].values())
                and len(set(body["epochs"].values())) == len(producers), "Invalid launch grant")
        return cls(body["generation"], tuple((p, body["epochs"][p]) for p in producers))


def retire(client, state, principal="system"):
    """One explicit transition; lost ACK reconciled by STATUS, never replay."""
    old = Grant.from_state(state, principal)
    require(state.active, "Cannot retire inactive group")
    try:
        result = client.lost(state)
    except Exception:
        result = client.status(principal)
    require(not result.active and Grant.from_state(result, principal) == old, "Retirement unconfirmed")
    return result


def activate(client, state, principal="system"):
    old = Grant.from_state(state, principal)
    require(not state.active, "Previous producer epoch is active")
    try:
        result = client.activate(state)
    except Exception:
        result = client.status(principal)
    new = Grant.from_state(result, principal)
    require(result.active and new.generation == old.generation
            and not set(dict(new.epochs).values()) & set(dict(old.epochs).values()),
            "Activation unconfirmed")
    return new


def read_grant(path, gid, *, optional=False):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        if optional:
            return None
        raise
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_uid == 0
                and info.st_gid == gid and stat.S_IMODE(info.st_mode) == 0o640,
                "Unexpected launch grant permissions")
        data = stream.read(GRANT_BYTES+1)
    require(len(data) <= GRANT_BYTES, "Launch grant too large")
    body = json.loads(data)
    require(body is not None, "Invalid launch grant")
    return body


def write_grant(path, gid, body):
    # Caller validates former grant and root-owned parent before mutation.
    fd, tmp = tempfile.mkstemp(prefix=".grant-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            os.fchown(stream.fileno(), 0, gid)
            os.fchmod(stream.fileno(), 0o640)
            json.dump(body, stream)
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


class Runtime:
    def __init__(self, identities, run=RUN, install=INSTALL):
        self.ids = identities
        self.run, self.install = run, install
        self.ipc = run / "ipc"
        self.grant_path = run / "monitor.json"
        registry = json.loads((install / "data_registry.json").read_text())
        self.revision = registry["registry_revision"]
        self.all_ids = {entry["id"] for entry in registry["parameters"]}
        require(self.revision==11 and {"system.safety.status", "robot.program.status",
                "storage.service.status", "storage.service.capacity", "vision.configuration.capture_preset",
                *(f"camera.cam{i:02}.status" for i in range(1, 6))} <= self.all_ids,
                "Operational Core requires Data Registry revision 11")
        self.producer_ids = {entry["id"]: ("system.monitor.storage" if entry["id"].startswith("system.storage.")
                             else "system.monitor.computing") for entry in registry["parameters"]
                             if entry["owner"] == "system.computing"}
        self.producer_ids["network.interfaces"] = "system.monitor.network"
        self.producer_ids["network.profile"] = "network.management.profile"
        require(set(self.producer_ids) <= self.all_ids, "Registry producer mismatch")

    def layout(self):
        directory(self.run, 0, 0, 0o755)
        directory(self.ipc, 0, 0, 0o755)
        for group, gid in (("read", self.ids.reader_gid), ("admin", self.ids.admin_gid),
                           ("system", self.ids.writer_gid), ("safety", self.ids.safety_gid), ("logic", self.ids.logic_gid),
                           ("vision", self.ids.vision_gid), ("storage", self.ids.storage_gid)):
            directory(self.ipc / group, self.ids.sdh_uid, gid, 0o2750)

    def root(self):
        require(os.getuid() == os.geteuid() == 0, "Trusted root hook required")
        self.layout()

    def actor(self, uid, gid, groups=None):
        require(os.getresuid() == (uid,) * 3 and os.getresgid() == (gid,) * 3
                and set(os.getgroups()) | {gid} == ({gid} if groups is None else set(groups)), "Unexpected service process credentials")
        self.layout()

    def admin(self):
        from libraries.sdh.lifecycle import LifecycleClient
        from libraries.ycl.transport import SharedAccess
        return LifecycleClient(self.ipc, self.revision, SharedAccess(self.ids.sdh_uid, self.ids.admin_gid))

    def snapshot_client(self):
        from libraries.sdh.client import SnapshotClient
        from libraries.ycl.transport import SharedAccess
        return SnapshotClient(self.ipc, self.revision, self.all_ids,
                              access=SharedAccess(self.ids.sdh_uid, self.ids.reader_gid))

    def status(self, seconds=6, principal="system"):
        end = time.monotonic() + seconds
        last = None
        while time.monotonic() < end:
            try:
                state = self.admin().status(principal)
                Grant.from_state(state, principal)
                return state
            except Exception as error:
                last = error
                time.sleep(.15)
        raise RuntimeError("SDH status unavailable") from last

    def load_grant(self, *, optional=False):
        body = read_grant(self.grant_path, self.ids.writer_gid, optional=optional)
        return None if body is None else Grant.parse(body)

    def save_grant(self, grant):
        self.load_grant(optional=True)
        write_grant(self.grant_path, self.ids.writer_gid, grant.as_dict())

    def sdh(self):
        self.actor(self.ids.sdh_uid, self.ids.sdh_gid)
        from libraries.ycl.transport import SharedAccess, reconcile_stale_endpoint
        endpoints = self.ids.endpoints(self.ipc)
        extra = []
        if motion_enabled():
            gid = motion_writer_gid()
            directory(self.ipc / "motion", self.ids.sdh_uid, gid, 0o2750)
            endpoints += ((self.ipc / "motion/receiver.sock", gid),)
            extra.append(str(gid))
        for path, group in endpoints:
            outcome = reconcile_stale_endpoint(path, access=SharedAccess(self.ids.sdh_uid, group))
            print("SDH_ENDPOINT", path.name, outcome, flush=True)
        binary = self.install / "bin/yorik_sdh"
        os.execv(binary, [str(binary), "--local", str(self.ipc), str(self.ids.reader_gid),
                         str(self.ids.admin_gid), str(self.ids.writer_gid), str(self.ids.safety_gid), str(self.ids.logic_gid),
                         str(self.ids.vision_gid), str(self.ids.storage_gid), *extra])

    def sdh_ready(self):
        self.root()
        states = [self.status(principal=p) for p in PRINCIPAL_PRODUCERS
                  if p != "motion" or motion_enabled()]
        require(all(not state.active for state in states)
                and len({state.sdh_generation for state in states}) == 1,
                "New SDH must start with inactive producer epochs")
        print("SDH_SERVICE_READY", states[0].sdh_generation, flush=True)

    def monitor_prepare(self):
        self.root()
        no_process(self.ids.monitor_uid)
        self.load_grant(optional=True)
        state = self.status()
        client = self.admin()
        if state.active:
            state = retire(client, state)
        grant = activate(client, state)
        self.save_grant(grant)
        print("MONITOR_EPOCH_GRANTED", grant.generation, flush=True)

    def monitor(self):
        self.actor(self.ids.monitor_uid, self.ids.writer_gid)
        grant = self.load_grant()
        binary = self.install / "bin/yorik_system_monitor"
        os.execv(binary, [str(binary), "--local", str(self.ipc), str(self.ids.sdh_uid),
                         str(self.ids.writer_gid), grant.generation, *(g for _, g in grant.epochs)])

    def measured(self, snapshot, grant):
        import sdh_state_v1_pb2 as wire
        ids = dict(grant.epochs)
        records = {r.id: r for r in snapshot.records}
        return snapshot.generation == grant.generation and all(
            records[data_id].producer == producer and records[data_id].producer_generation == ids[producer]
            and records[data_id].source == wire.LIVE
            and records[data_id].validity not in (wire.UNINITIALIZED, wire.STALE, wire.SIGNAL_LOST)
            and records[data_id].HasField("producer_sequence") and records[data_id].producer_sequence > 0
            for data_id, producer in self.producer_ids.items())

    def monitor_ready(self):
        self.root()
        grant = self.load_grant()
        end = time.monotonic()+8
        last = None
        while time.monotonic() < end:
            try:
                with self.snapshot_client() as client:
                    if self.measured(client.sync(), grant):
                        print("MONITOR_SERVICE_READY", grant.generation, flush=True)
                        return
            except Exception as error:
                last = error
            time.sleep(.15)
        raise RuntimeError("Monitor initial batches unconfirmed") from last

    def monitor_stopped(self):
        self.root()
        no_process(self.ids.monitor_uid)
        grant = self.load_grant(optional=True)
        state = self.status(seconds=2)
        actual = Grant.from_state(state)
        if grant is not None and actual != grant:
            # Old process exit cannot retire a different active epoch.
            require(not state.active, "Monitor epoch changed; retirement unconfirmed")
        elif state.active:
            # If activation was uncertain before saving a grant, systemd has
            # confirmed no Monitor UID process; explicitly retire observed epoch.
            retire(self.admin(), state)
        self.grant_path.unlink(missing_ok=True)
        print("MONITOR_EPOCH_RETIRED" if actual == grant else "MONITOR_NO_CURRENT_GRANT", flush=True)

    def inspect(self):
        self.root()
        state = self.status(seconds=2)
        grant = Grant.from_state(state)
        with self.snapshot_client() as client:
            snapshot = client.sync()
        require(snapshot.generation == grant.generation, "SDH changed during inspection")
        import sdh_state_v1_pb2 as wire
        return {"generation": grant.generation, "epochs": dict(grant.epochs), "active": state.active,
                "observed": self.measured(snapshot, grant),
                "validity": {r.id: wire.Validity.Name(r.validity) for r in snapshot.records
                             if r.id in self.producer_ids}}


def main():
    require(Path(__file__).resolve().parent == INSTALL, "Installed runtime required")
    # -I ignores caller PYTHONPATH and user site; all privileged imports come
    # from the installed root-owned tree or system Python.
    sys.path[:0] = [str(INSTALL), str(INSTALL / "generated")]
    identities = Identities.load()
    runtime = Runtime(identities)
    require(len(sys.argv) == 2, "One core runtime action required")
    actions = {"check-layout": runtime.root, "sdh": runtime.sdh, "sdh-ready": runtime.sdh_ready,
               "monitor-prepare": runtime.monitor_prepare, "monitor": runtime.monitor,
               "monitor-ready": runtime.monitor_ready, "monitor-stopped": runtime.monitor_stopped,
               "inspect": lambda: print(json.dumps(runtime.inspect()), flush=True)}
    require(sys.argv[1] in actions, "Unknown core runtime action")
    actions[sys.argv[1]]()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("CORE_RUNTIME_FAILED:", type(error).__name__, str(error), file=sys.stderr, flush=True)
        sys.exit(1)
