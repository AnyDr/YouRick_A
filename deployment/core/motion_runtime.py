"""Finite, root-fenced lifecycle for a paired Motion/SCH owner."""
from dataclasses import dataclass
import fcntl
import grp
import json
import os
from pathlib import Path
import pwd
import stat
import sys
import time
from uuid import UUID, uuid4

if __package__:
    from . import core_runtime as core
else:
    sys.path[:0] = ["/usr/local/libexec/yorik-core", "/usr/local/libexec/yorik-core/generated"]
    import core_runtime as core

RUN = Path("/run/yorik-motion")
SCH = Path("/run/yorik-sch")
IDS = {
    **{i: (core.MOTION_PRODUCERS[0], 2000) for i in
        ("power.battery.dji.soc", "power.battery.dji.voltage", "power.battery.dji.current", "power.battery.dji.temperature", "power.battery.dji.power",)},
    **{i: (core.MOTION_PRODUCERS[1], 500) for i in
        ("motion.velocity.x.measured", "motion.velocity.y.measured", "motion.yaw_rate.measured", "motion.wheel.fr.rpm.measured", "motion.wheel.fl.rpm.measured", "motion.wheel.rl.rpm.measured", "motion.wheel.rr.rpm.measured", "motion.wheels.esc", "motion.odometry.encoder_pose",)},
    **{i: (core.MOTION_PRODUCERS[2], 500) for i in
        ("motion.dji.imu.acceleration.x", "motion.dji.imu.angular_velocity.x", "motion.dji.imu.acceleration.y", "motion.dji.imu.angular_velocity.y", "motion.dji.imu.acceleration.z", "motion.dji.imu.angular_velocity.z", "motion.dji.attitude.roll", "motion.dji.attitude.pitch", "motion.dji.attitude.yaw",)},
    **{i: (core.MOTION_PRODUCERS[3], 2000) for i in
        ("motion.propulsion.status",)},
}
PHASES = {"PREPARED", "MOTION_READY", "SCH_RESERVED", "RETIRED"}
require = core.require


def ident(value):
    require(type(value) is str and UUID(value).version == 4 and str(UUID(value)) == value,
            "Invalid Motion UUID4")
    return value


@dataclass(frozen=True)
class Identity:
    uid: int
    writer: int
    command: int
    sch_uid: int
    sch_gid: int

    @classmethod
    def load(cls):
        m, s = (pwd.getpwnam(x) for x in ("yorik-motion", "yorik-sch"))
        writer = core.motion_writer_gid()
        command = grp.getgrnam("yorik-motion-command")
        require(m.pw_dir == "/nonexistent" and m.pw_shell == "/usr/sbin/nologin"
                and s.pw_uid > 0 and s.pw_gid > 0 and s.pw_uid != m.pw_uid
                and command.gr_gid > 0 and command.gr_gid != writer and not command.gr_mem
                and all(p.pw_gid != command.gr_gid for p in pwd.getpwall())
                and all(m.pw_name not in g.gr_mem for g in grp.getgrall())
                and all(p.pw_uid != m.pw_uid for p in pwd.getpwall() if p.pw_name != m.pw_name)
                and command.gr_gid not in {grp.getgrnam(n).gr_gid for n in core.GROUPS}
                and all(g.gr_name == command.gr_name for g in grp.getgrall() if g.gr_gid == command.gr_gid)
                and all(g.gr_name == "yorik-sdh-motion" for g in grp.getgrall() if g.gr_gid == writer)
                and s.pw_gid != writer, "Invalid Motion command identity")
        return cls(m.pw_uid, writer, command.gr_gid, s.pw_uid, s.pw_gid)


@dataclass(frozen=True)
class Pair:
    sch: str
    motion: str
    grant: core.Grant
    phase: str
    mode: str = "TELEMETRY_ONLY"

    @classmethod
    def parse(cls, body):
        keys = {"sch", "motion", "grant", "phase"}
        require(isinstance(body, dict) and (set(body) == keys or
                (set(body) == keys | {"mode"} and body["mode"] == "CONTROL"))
                and body["phase"] in PHASES, "Invalid Motion pair")
        sch, motion = ident(body["sch"]), ident(body["motion"])
        require(sch != motion, "Motion instances overlap")
        grant = core.Grant.parse(body["grant"], "motion")
        return cls(sch, motion, grant, body["phase"], body.get("mode", "TELEMETRY_ONLY"))

    def as_dict(self):
        body = dict(sch=self.sch, motion=self.motion, grant=self.grant.as_dict(), phase=self.phase)
        if self.mode == "CONTROL":
            body["mode"] = self.mode
        return body

    def advance(self, phase):
        return Pair(self.sch, self.motion, self.grant, phase, self.mode)


class Runtime:
    def __init__(self, base, identity, run=RUN, sch=SCH):
        self.base, self.ids, self.run, self.sch = base, identity, run, sch
        self.socket = run / "command/motion.sock"
        self.pair_path = run / "private/pair.json"
        self.launch_path = run / "launch.json"

    def layout(self):
        core.directory(self.run, 0, 0, 0o755)
        core.directory(self.run / "private", 0, 0, 0o700)
        core.directory(self.socket.parent, self.ids.uid, self.ids.command, 0o2750)
        core.directory(self.base.ipc / "motion", self.base.ids.sdh_uid, self.ids.writer, 0o2750)

    def load(self, optional=False):
        body = core.read_grant(self.pair_path, 0, optional=optional)
        return None if body is None else Pair.parse(body)

    def save(self, pair):
        core.write_grant(self.pair_path, 0, pair.as_dict())

    def status(self):
        return self.base.status(seconds=2, principal="motion")

    def current(self, pair):
        state = self.status()
        require(state.active and core.Grant.from_state(state, "motion") == pair.grant,
                "Motion producer epoch no longer current")

    def retire_current(self, pair, state):
        if state.active:
            require(pair is not None and core.Grant.from_state(state, "motion") == pair.grant,
                    "Unknown active Motion grant; explicit reconciliation required")
            return core.retire(self.base.admin(), state, "motion")
        return state

    def prepare(self):
        # Only the root supervisor selects the mode, before either grant exists.
        value = os.environ.get("YORIK_MOTION_CONTROL", "0")
        require(value in ("0", "1"), "Invalid Motion control configuration")
        mode = "CONTROL" if value == "1" else "TELEMETRY_ONLY"
        core.no_process(self.ids.uid)
        core.no_process(self.ids.sch_uid)
        prior = self.load(optional=True)
        state = self.retire_current(prior, self.status())
        grant = core.activate(self.base.admin(), state, "motion")
        pair = Pair(str(uuid4()), str(uuid4()), grant, "PREPARED", mode)
        self.save(pair)
        core.write_grant(self.launch_path, self.ids.writer, pair.as_dict())
        print("MOTION_PAIR_PREPARED", pair.motion, pair.mode, flush=True)

    def launch(self):
        groups = {self.ids.writer}
        logging = os.environ.get("YORIK_LOGGER_ENABLED", "0")
        require(logging in ("0", "1"), "Invalid Motion Logger configuration")
        if logging == "1":
            gid = grp.getgrnam("yorik-logger-motion").gr_gid
            require(gid > 0 and gid not in (self.ids.writer, self.ids.command),
                    "Invalid Motion Logger capability")
            groups.add(gid)
        self.base.actor(self.ids.uid, self.ids.writer, groups)
        self.layout()
        pair = Pair.parse(core.read_grant(self.launch_path, self.ids.writer))
        require(pair.phase == "PREPARED", "Invalid Motion launch phase")
        from libraries.ycl.transport import SharedAccess, reconcile_stale_endpoint
        reconcile_stale_endpoint(self.socket, access=SharedAccess(self.ids.uid, self.ids.command))
        binary = self.base.install / "bin/yorik_motion"
        mode = "--control-capable" if pair.mode == "CONTROL" else "--telemetry-only"
        os.execv(binary, [str(binary), mode, str(self.socket),
                         str(self.ids.command), pair.sch, pair.motion,
                         str(self.base.ipc / "motion/receiver.sock"), str(self.base.ids.sdh_uid),
                         str(self.ids.writer), pair.grant.generation, *(v for _, v in pair.grant.epochs)])

    def socket_ready(self):
        info = self.socket.lstat()
        require(stat.S_ISSOCK(info.st_mode) and info.st_uid == self.ids.uid
                and info.st_gid == self.ids.command and stat.S_IMODE(info.st_mode) == 0o660,
                "Unexpected Motion socket")

    @staticmethod
    def received(snapshot, grant, wire):
        if snapshot.generation != grant.generation:
            return False
        elapsed_ns = time.monotonic_ns() - snapshot.publication_monotonic_ns
        if elapsed_ns < 0:
            return False
        elapsed_ms = elapsed_ns / 1_000_000
        records = {r.id: r for r in snapshot.records}
        epochs = dict(grant.epochs)
        for key, (producer, max_age) in IDS.items():
            r = records.get(key)
            if (r is None or r.producer != producer or r.producer_generation != epochs[producer]
                    or r.source != wire.LIVE or r.validity not in (wire.VALID, wire.UNAVAILABLE)
                    or not r.HasField("producer_sequence") or r.producer_sequence <= 0
                    or not r.HasField("received_age_ms") or r.received_age_ms + elapsed_ms > max_age):
                return False
        return True

    def ready(self):
        import sdh_state_v1_pb2 as wire
        pair = self.load()
        require(pair.phase == "PREPARED", "Motion readiness out of order")
        deadline = time.monotonic() + 8
        last = None
        while time.monotonic() < deadline:
            try:
                self.current(pair)
                self.socket_ready()
                with self.base.snapshot_client() as client:
                    observed = self.received(client.sync(), pair.grant, wire)
            except Exception as error:
                last = error
                observed = False
            if observed:
                self.save(pair.advance("MOTION_READY"))
                # Launch ticket is one-shot. Native process already owns its copy.
                self.launch_path.unlink()
                print("MOTION_TELEMETRY_READY (not actuation ready)", pair.mode, flush=True)
                return
            time.sleep(.15)
        raise RuntimeError("Motion initial receipts unconfirmed") from last

    def inspect(self):
        """Current paired receipts only; no physical readiness assertion."""
        import sdh_state_v1_pb2 as wire
        pair = self.load()
        require(pair.phase == "SCH_RESERVED", "SCH pair not reserved")
        self.current(pair)
        self.socket_ready()
        with self.base.snapshot_client() as client:
            snapshot = client.sync()
        require(self.received(snapshot, pair.grant, wire), "Motion receipts not current")
        self.current(pair)
        records = {r.id: r for r in snapshot.records if r.id in IDS}
        return {"sch": pair.sch, "motion": pair.motion, "generation": pair.grant.generation,
                "mode": pair.mode,
                "epochs": dict(pair.grant.epochs),
                "validity": {key: wire.Validity.Name(r.validity) for key, r in records.items()},
                "producer_sequence": {key: r.producer_sequence for key, r in records.items()}}

    def reserve_sch(self):
        core.no_process(self.ids.sch_uid)
        core.directory(self.sch, 0, 0, 0o755)
        pair = self.load()
        require(pair.phase == "MOTION_READY", "Motion pair unavailable or already consumed")
        self.current(pair)
        self.socket_ready()
        self.save(pair.advance("SCH_RESERVED"))
        ticket = dict(sch=pair.sch, motion=pair.motion, uid=self.ids.uid, gid=self.ids.command)
        if pair.mode == "CONTROL":
            ticket["mode"] = pair.mode
        core.write_grant(self.sch / "motion.json", self.ids.sch_gid, ticket)

    def stopped(self):
        core.no_process(self.ids.uid)
        pair = self.load(optional=True)
        self.retire_current(pair, self.status())
        if pair is not None:
            self.save(pair.advance("RETIRED"))
        self.launch_path.unlink(missing_ok=True)
        core.directory(self.sch, 0, 0, 0o755)
        # No replacement can be prepared until both service UIDs are absent.
        # A failed SCH launch may have left its unconsumed role ticket.
        (self.sch / "motion.json").unlink(missing_ok=True)
        print("MOTION_EPOCH_RETIRED (not physical stop proof)", flush=True)

    def root_action(self, action):
        self.base.root()
        self.layout()
        # One finite root transition at a time; no producer can edit the lock.
        fd = os.open(self.run / "private/lifecycle.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "rb") as lock:
            require(stat.S_ISREG(os.fstat(lock.fileno()).st_mode), "Invalid lifecycle lock")
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            action()


def main():
    require(Path(__file__).resolve().parent == core.INSTALL, "Installed runtime required")
    require(core.motion_enabled(), "Motion lifecycle opt-in required")
    runtime = Runtime(core.Runtime(core.Identities.load()), Identity.load())
    actions = {"prepare": runtime.prepare, "ready": runtime.ready,
               "reserve-sch": runtime.reserve_sch, "stopped": runtime.stopped,
               "inspect": lambda: print(json.dumps(runtime.inspect()), flush=True)}
    require(len(sys.argv) == 2, "One Motion action required")
    if sys.argv[1] == "launch":
        runtime.launch()
    else:
        require(sys.argv[1] in actions, "Unknown Motion action")
        runtime.root_action(actions[sys.argv[1]])


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("MOTION_RUNTIME_FAILED:", type(error).__name__, str(error), file=sys.stderr, flush=True)
        sys.exit(1)
