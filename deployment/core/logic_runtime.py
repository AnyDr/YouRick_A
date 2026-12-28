"""Finite systemd hooks for the sole operational Robot Logic executor."""
import json
import grp
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ssm_runtime import LaunchGrant, require, sch_transition, belongs_sch

CORE = Path("/usr/local/libexec/yorik-core")
SCH = Path("/usr/local/libexec/yorik-sch")
PRODUCER = "robot.logic.program"


class Runtime:
    def __init__(self, core, sch, ops):
        self.core, self.sch, self.ops = core, sch, ops
        self.path = core.run/"logic.json"
        c, s = core.ids, sch.ids
        require(c.sdh_uid == s.sdh_uid and c.reader_gid == s.reader_gid
                and len({c.sdh_uid,c.monitor_uid,c.ssm_uid,c.logic_uid,s.sch_uid,s.web_uid}) == 6
                and len({c.sdh_gid,c.reader_gid,c.admin_gid,c.writer_gid,c.safety_gid,c.logic_gid,
                         s.sch_gid,s.web_gid,s.admin_gid,s.safety_gid,s.logic_gid}) == 11,
                "Overlapping Robot Logic capabilities")

    def root(self):
        self.core.root()
        self.sch.root()

    def load(self, optional=False):
        body = self.ops.read_grant(self.path, self.core.ids.logic_gid, optional=optional)
        return None if body is None else LaunchGrant.parse(body)

    def sch_status(self, seconds=4):
        end = time.monotonic()+seconds
        last = None
        while time.monotonic()<end:
            try:
                return self.sch.logic_admin().status()
            except Exception as error:
                last = error
                time.sleep(.15)
        raise RuntimeError("SCH Robot Logic status unavailable") from last

    def prepare(self):
        self.root()
        self.ops.no_process(self.core.ids.logic_uid)
        self.load(optional=True)
        ds = self.core.status(principal="logic")
        cs = self.sch_status()
        d, c = self.core.admin(), self.sch.logic_admin()
        if ds.active:
            ds = self.ops.retire(d, ds, "logic")
        if cs.active:
            cs = sch_transition(c, cs, "retire")
        dg = self.ops.activate(d, ds, "logic")
        cg = sch_transition(c, cs, "activate")
        require(not cg.ready, "Replacement Robot Logic grant already ready")
        grant = LaunchGrant(dg.generation, dict(dg.epochs)[PRODUCER], cg.generation, cg.instance)
        self.ops.write_grant(self.path, self.core.ids.logic_gid, vars(grant))
        print("LOGIC_GRANTS_READY", grant.sdh_generation, grant.sch_generation, flush=True)

    def launch(self):
        c, s = self.core.ids, self.sch.ids
        groups = {c.logic_gid,s.logic_gid}
        if os.environ.get("YORIK_LOGGER_ENABLED") == "1":
            groups.add(grp.getgrnam("yorik-logger-logic").gr_gid)
        self.core.actor(c.logic_uid,c.logic_gid,groups)
        self.sch.layout()
        grant = self.load()
        binary = self.core.install/"bin/yorik_robot_logic"
        os.execv(binary, [str(binary),"--local",str(self.core.ipc),str(c.sdh_uid),
                         str(c.logic_gid),grant.epoch,grant.sdh_generation,
                         str(self.sch.logic),str(s.sch_uid),str(s.logic_gid),
                         grant.instance,grant.sch_generation])

    @staticmethod
    def matches_sdh(state, grant):
        return state.sdh_generation == grant.sdh_generation and dict(state.epochs) == {PRODUCER:grant.epoch}

    def inspect(self):
        self.root()
        grant = self.load()
        ds = self.core.status(seconds=2, principal="logic")
        cs = self.sch_status(seconds=2)
        require(ds.active and cs.active and cs.ready and self.matches_sdh(ds, grant)
                and belongs_sch(cs, grant), "Robot Logic grants not ready")
        import sdh_state_v1_pb2 as wire
        with self.core.snapshot_client() as client:
            snapshot = client.sync()
        require(snapshot.generation == grant.sdh_generation,"Robot Logic SDH changed")
        record = next(r for r in snapshot.records if r.id=="robot.program.status")
        require(record.source==wire.LIVE and record.validity==wire.VALID
                and record.producer==PRODUCER and record.producer_generation==grant.epoch
                and record.HasField("producer_sequence") and record.producer_sequence>0
                and record.value.HasField("object"),"Robot Logic state not current")
        v = {e.key:e.value for e in record.value.object.entries}
        require(v["namespace"].text=="LIVE" and v["logic_instance"].text==grant.instance
                and v["mode"].text in ("MAN","AUTO") and v["program"].text=="IDLE"
                and v["physical_execution_allowed"].HasField("boolean")
                and not v["physical_execution_allowed"].boolean
                and v["durable"].HasField("boolean") and not v["durable"].boolean,
                "Unexpected operational program state")
        return {**vars(grant),"mode":v["mode"].text,"program":v["program"].text,
                "revision":v["revision"].integer,"physical_execution_allowed":False}

    def ready(self):
        end = time.monotonic()+8
        last = None
        while time.monotonic()<end:
            try:
                print("ROBOT_LOGIC_SERVICE_READY",json.dumps(self.inspect()),flush=True)
                return
            except Exception as error:
                last = error
                time.sleep(.15)
        raise RuntimeError("Robot Logic readiness unconfirmed") from last

    def stopped(self):
        self.root()
        self.ops.no_process(self.core.ids.logic_uid)
        grant = self.load(optional=True)
        if grant is None:
            return
        errors = []
        for label,status,matches,retire in (
            ("SDH",lambda:self.core.status(seconds=2,principal="logic"),self.matches_sdh,
             lambda state:self.ops.retire(self.core.admin(),state,"logic")),
            ("SCH",lambda:self.sch_status(seconds=2),belongs_sch,
             lambda state:sch_transition(self.sch.logic_admin(),state,"retire")),
        ):
            try:
                state = status()
            except RuntimeError:
                print("LOGIC_RETIRE_DEFERRED:",label,"unavailable",flush=True)
                continue
            if state.active:
                if not matches(state,grant):
                    # A new generation is never retired by the old service.
                    errors.append(label+" replacement grant not retired")
                    continue
                try:
                    retire(state)
                except Exception as error:
                    errors.append(label+" retirement unconfirmed: "+type(error).__name__)
        require(not errors,"; ".join(errors))
        self.path.unlink(missing_ok=True)
        print("ROBOT_LOGIC_STOPPED_NO_PROCESS",flush=True)


def main():
    require(Path(__file__).resolve().parent==CORE,"Installed runtime required")
    sys.path[:0] = [str(CORE),str(CORE/"generated"),str(SCH),str(SCH/"generated")]
    import core_runtime
    import runtime as sch_runtime
    service = Runtime(core_runtime.Runtime(core_runtime.Identities.load()),
                      sch_runtime.Runtime(sch_runtime.Identities.load()),core_runtime)
    actions = {"check-layout":service.root,"prepare":service.prepare,"launch":service.launch,
               "ready":service.ready,"stopped":service.stopped,"inspect":lambda:print(json.dumps(service.inspect()))}
    require(len(sys.argv)==2 and sys.argv[1] in actions,"Unknown Robot Logic action")
    actions[sys.argv[1]]()


if __name__=="__main__":
    try:
        main()
    except Exception as error:
        print("ROBOT_LOGIC_RUNTIME_FAILED:",type(error).__name__,str(error),file=sys.stderr,flush=True)
        sys.exit(1)
