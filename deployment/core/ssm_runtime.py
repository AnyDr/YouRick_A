"""Finite SSM systemd lifecycle hooks; trusted grant rotation, no new supervisor."""
from dataclasses import dataclass
import json
import grp
import os
from pathlib import Path
import sys
import time
from uuid import UUID

CORE = Path("/usr/local/libexec/yorik-core")
SCH = Path("/usr/local/libexec/yorik-sch")
PRODUCER = "system.safety.monitor"


def require(ok, label):
    if not ok:
        raise RuntimeError(label)


def ident(value):
    require(type(value) is str and UUID(value).version == 4 and str(UUID(value)) == value,
            "Invalid SSM grant identity")
    return value


@dataclass(frozen=True)
class LaunchGrant:
    sdh_generation: str
    epoch: str
    sch_generation: str
    instance: str

    @classmethod
    def parse(cls, body):
        require(isinstance(body, dict) and set(body) == set(cls.__dataclass_fields__),
                "Invalid SSM grant shape")
        return cls(**{k: ident(v) for k, v in body.items()})


def sch_transition(client, before, action):
    require(action in ("activate", "retire") and before.active == (action == "retire"),
            "Unexpected SSM grant transition")
    try:
        after = getattr(client, action)(before)
    except Exception:
        after = client.status(before.generation)
    require(after.generation == before.generation, "SCH generation changed")
    if action == "activate":
        require(after.active and after.instance != before.instance, "SSM activation unconfirmed")
        ident(after.instance)
    else:
        require(not after.active and after.instance == before.instance, "SSM retirement unconfirmed")
    return after


def belongs_sdh(state, grant):
    return (state.sdh_generation == grant.sdh_generation and
            dict(state.epochs) == {PRODUCER: grant.epoch})


def belongs_sch(state, grant):
    return (state.generation, state.instance) == (grant.sch_generation, grant.instance)


class Runtime:
    def __init__(self, core, sch, core_ops):
        self.core, self.sch, self.ops = core, sch, core_ops
        self.path = core.run/"ssm.json"
        c, s = core.ids, sch.ids
        require(c.sdh_uid == s.sdh_uid and c.reader_gid == s.reader_gid
                and len({c.sdh_uid, c.monitor_uid, c.ssm_uid, s.sch_uid, s.web_uid}) == 5
                and len({c.sdh_gid, c.reader_gid, c.admin_gid, c.writer_gid, c.safety_gid,
                         s.sch_gid, s.web_gid, s.admin_gid, s.safety_gid}) == 9,
                "Overlapping SSM service capabilities")

    def root(self):
        self.core.root()
        self.sch.root()

    def load(self, optional=False):
        body = self.ops.read_grant(self.path, self.core.ids.safety_gid, optional=optional)
        return None if body is None else LaunchGrant.parse(body)

    def save(self, grant):
        self.ops.write_grant(self.path, self.core.ids.safety_gid, vars(grant))

    def sch_status(self, seconds=6):
        end = time.monotonic()+seconds
        last = None
        while time.monotonic()<end:
            try:
                return self.sch.safety_admin().status()
            except Exception as error:
                last = error
                time.sleep(.15)
        raise RuntimeError("SCH SSM status unavailable") from last

    def prepare(self):
        self.root()
        self.ops.no_process(self.core.ids.ssm_uid)
        self.load(optional=True)
        # Clear both former grants only after the trusted process fence.
        # A partial activation cannot start SSM without a complete new grant.
        ds = self.core.status(principal="safety")
        cs = self.sch_status()
        d, c = self.core.admin(), self.sch.safety_admin()
        if ds.active:
            ds = self.ops.retire(d, ds, "safety")
        if cs.active:
            cs = sch_transition(c, cs, "retire")
        dg = self.ops.activate(d, ds, "safety")
        cg = sch_transition(c, cs, "activate")
        grant = LaunchGrant(dg.generation, dict(dg.epochs)[PRODUCER], cg.generation, cg.instance)
        self.save(grant)
        print("SSM_GRANTS_READY", grant.sdh_generation, grant.sch_generation, flush=True)

    def launch(self):
        c, s = self.core.ids, self.sch.ids
        groups = {c.safety_gid, c.reader_gid, s.safety_gid}
        if os.environ.get("YORIK_LOGGER_ENABLED") == "1":
            groups.add(grp.getgrnam("yorik-logger-ssm").gr_gid)
        self.core.actor(c.ssm_uid, c.safety_gid, groups)
        self.sch.layout()
        grant = self.load()
        binary = self.core.install/"bin/yorik_ssm"
        os.execv(binary, [str(binary), "--local", str(self.core.ipc), str(c.sdh_uid),
                         str(c.reader_gid), str(c.safety_gid), grant.sdh_generation, grant.epoch,
                         str(self.sch.safety), str(s.sch_uid), str(s.safety_gid),
                         grant.instance, grant.sch_generation])

    def inspect(self):
        self.root()
        grant = self.load()
        ds = self.core.status(seconds=2, principal="safety")
        cs = self.sch_status(seconds=2)
        require(ds.active and cs.active and belongs_sdh(ds, grant) and belongs_sch(cs, grant),
                "SSM grants not current")
        import sdh_state_v1_pb2 as wire
        with self.core.snapshot_client() as client:
            snapshot = client.sync()
        require(snapshot.generation == grant.sdh_generation, "SSM SDH changed")
        record = next(r for r in snapshot.records if r.id == "system.safety.status")
        require(record.source == wire.LIVE and record.validity == wire.VALID
                and record.producer == PRODUCER and record.producer_generation == grant.epoch
                and record.HasField("producer_sequence") and record.producer_sequence > 0
                and record.value.HasField("object"), "SSM observation not current")
        v = {e.key: e.value for e in record.value.object.entries}
        require(v["health"].HasField("text") and v["health"].text == "UNKNOWN"
                and v["physical_execution_allowed"].HasField("boolean")
                and not v["physical_execution_allowed"].boolean
                and v["sch_ack"].HasField("boolean") and v["sch_ack"].boolean,
                "SSM diagnostic restriction not confirmed")
        return {**vars(grant), "health": "UNKNOWN", "sch_ack": True,
                "physical_execution_allowed": False, "reason": v["reason"].text}

    def ready(self):
        end = time.monotonic()+8
        last = None
        while time.monotonic()<end:
            try:
                result = self.inspect()
                print("SSM_SERVICE_READY", json.dumps(result), flush=True)
                return
            except Exception as error:
                last = error
                time.sleep(.15)
        raise RuntimeError("SSM initial restriction unconfirmed") from last

    def stopped(self):
        self.root()
        self.ops.no_process(self.core.ids.ssm_uid)
        grant = self.load(optional=True)
        # A failed prepare may not have persisted both grants. Reconcile only
        # on next trusted prepare; don't retire an unrelated replacement.
        if grant is None:
            print("SSM_RETIRE_DEFERRED: no persisted launch grant", flush=True)
            return
        errors = []
        for label, status, matches, retire in (
            ("SDH", lambda: self.core.status(seconds=2, principal="safety"), belongs_sdh,
             lambda state: self.ops.retire(self.core.admin(), state, "safety")),
            ("SCH", lambda: self.sch_status(seconds=2), belongs_sch,
             lambda state: sch_transition(self.sch.safety_admin(), state, "retire")),
        ):
            try:
                state = status()
            except RuntimeError:
                print("SSM_RETIRE_DEFERRED:", label, "unavailable", flush=True)
                continue
            if state.active:
                if not matches(state, grant):
                    errors.append(label+" replacement grant not retired")
                    continue
                try:
                    retire(state)
                except Exception as error:
                    errors.append(label+" retirement unconfirmed: "+type(error).__name__)
        require(not errors, "; ".join(errors))
        self.path.unlink(missing_ok=True)
        print("SSM_STOPPED_NO_PROCESS", flush=True)


def main():
    require(Path(__file__).resolve().parent == CORE, "Installed runtime required")
    # Both root-owned trees are from the same coordinated release. Core owns
    # SDH/YCL imports, SCH supplies its client and additive native contract.
    sys.path[:0] = [str(CORE), str(CORE/"generated"), str(SCH), str(SCH/"generated")]
    import core_runtime
    import runtime as sch_runtime
    service = Runtime(core_runtime.Runtime(core_runtime.Identities.load()),
                      sch_runtime.Runtime(sch_runtime.Identities.load()), core_runtime)
    actions = {"check-layout": service.root, "prepare": service.prepare, "launch": service.launch, "ready": service.ready,
               "stopped": service.stopped, "inspect": lambda: print(json.dumps(service.inspect()))}
    require(len(sys.argv)==2 and sys.argv[1] in actions, "Unknown SSM runtime action")
    actions[sys.argv[1]]()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("SSM_RUNTIME_FAILED:", type(error).__name__, str(error), file=sys.stderr, flush=True)
        sys.exit(1)
