"""Finite trusted lifecycle hooks; SCH logical authority and dedicated Web."""
from dataclasses import dataclass
import grp
import ipaddress
import json
import os
from pathlib import Path
import pwd
import stat
import subprocess
import sys
import tempfile
import time
from uuid import UUID, uuid4

INSTALL = Path("/usr/local/libexec/yorik-sch")
RUN = Path("/run/yorik-sch")
CREDENTIALS = Path("/etc/yorik-web/credentials")
SERVICE_CREDENTIALS = Path("/run/credentials/yorik-web.service")
NETWORK_KEYS = ("YORIK_PREVIEW_HOST", "YORIK_PREVIEW_ORIGIN", "YORIK_PREVIEW_NETWORK")


@dataclass(frozen=True)
class Endpoint:
    host: str
    origin: str
    network: str

    @classmethod
    def parse(cls, env):
        host, origin, subnet = (env[k] for k in NETWORK_KEYS)
        ip = ipaddress.IPv4Address(host)
        network = ipaddress.IPv4Network(subnet)
        require(str(ip) == host and str(network) == subnet and
                network.is_private and ip in network and not ip.is_loopback and
                not ip.is_multicast and not ip.is_unspecified and
                ip not in (network.network_address, network.broadcast_address) and
                origin == f"https://{host}:8000", "Invalid operational HTTPS endpoint")
        return cls(host, origin, subnet)


def require(ok, label):
    if not ok:
        raise RuntimeError(label)


def directory(path, uid, gid, mode):
    info = path.lstat()
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == uid and info.st_gid == gid
            and stat.S_IMODE(info.st_mode) == mode, f"Unexpected directory: {path}")


def no_process(uid, proc=Path("/proc")):
    for entry in proc.iterdir():
        if not entry.name.isdecimal():
            continue
        try:
            status = (entry / "status").read_bytes()
        except (FileNotFoundError, ProcessLookupError):
            continue
        line = next((v for v in status.splitlines() if v.startswith(b"Uid:")), b"")
        uids = [int(x) for x in line.split()[1:]]
        require(len(uids) == 4 and uid not in uids, "Previous service UID still present or unverified")


@dataclass(frozen=True)
class Identities:
    sch_uid: int
    sch_gid: int
    web_uid: int
    web_gid: int
    admin_gid: int
    sdh_uid: int
    reader_gid: int
    safety_gid: int
    logic_gid: int = 0
    capture_gid: int = 0

    @classmethod
    def load(cls):
        sch, web, sdh = (pwd.getpwnam(x) for x in ("yorik-sch", "yorik-web", "yorik-sdh"))
        sch_g, web_g, admin, read, safety, logic, capture = (grp.getgrnam(x) for x in
            ("yorik-sch", "yorik-web", "yorik-sch-admin", "yorik-sdh-read", "yorik-sch-safety", "yorik-sch-logic", "yorik-sch-vision"))
        gids = (sch_g.gr_gid, web_g.gr_gid, admin.gr_gid, read.gr_gid, safety.gr_gid, logic.gr_gid, capture.gr_gid)
        uids = (sch.pw_uid, web.pw_uid, sdh.pw_uid)
        require(min(*gids, *uids) > 0 and len(set(gids)) == 7 and len(set(uids)) == 3,
                "Overlapping capability identities")
        require((sch.pw_gid, web.pw_gid) == gids[:2], "Unexpected primary groups")
        require(all(p.pw_dir == "/nonexistent" and p.pw_shell == "/usr/sbin/nologin"
                    for p in (sch, web)), "Unexpected service account")
        require(not any(g.gr_mem for g in (sch_g, web_g, admin, safety, logic, capture)), "Unexpected group members")
        for p in pwd.getpwall():
            if p.pw_gid in (safety.gr_gid, logic.gr_gid, capture.gr_gid):
                raise RuntimeError("SCH safety group cannot be a primary identity")
            if p.pw_gid in gids[:3]:
                require(p.pw_name in (sch.pw_name, web.pw_name), "Unrelated primary group")
        for g in grp.getgrall():
            require(not (set(g.gr_mem) & {sch.pw_name, web.pw_name}), "Unexpected supplementary group")
        return cls(sch.pw_uid, gids[0], web.pw_uid, gids[1], gids[2], sdh.pw_uid, gids[3], gids[4], gids[5], gids[6])


def ident(value):
    require(type(value) is str and UUID(value).version == 4 and str(UUID(value)) == value,
            "Invalid canonical UUID4")
    return value


def transition(client, state, action):
    """One mutating exchange and at most one status-only reconciliation."""
    require(action in ("activate", "retire") and state.active == (action == "retire"),
            "Unexpected prior adapter state")
    try:
        result = getattr(client, action)(state)
    except Exception:
        result = client.status(state.generation)
    require(result.generation == state.generation, "SCH generation changed")
    if action == "activate":
        require(result.active and not result.fault and result.instance != state.instance,
                "Activation unconfirmed")
        ident(result.instance)
    else:
        require(not result.active and not result.fault and result.instance == state.instance,
                "Retirement unconfirmed")
    return result


class Runtime:
    def __init__(self, ids, run=RUN, install=INSTALL):
        self.ids, self.run, self.install = ids, run, install
        self.cmd = run/"web/cmd.sock"
        self.ownership_notice = self.cmd.with_name("ownership.sock")
        self.lifecycle = run/"admin/lifecycle.sock"
        self.safety = run/"safety/restrictions.sock"
        self.logic = run/"logic/exec.sock"
        self.capture = run/"vision/exec.sock"

    def layout(self):
        directory(self.run, 0, 0, 0o755)
        directory(self.run/"private", self.ids.sch_uid, self.ids.sch_gid, 0o700)
        directory(self.run/"web", self.ids.sch_uid, self.ids.web_gid, 0o2750)
        directory(self.run/"admin", self.ids.sch_uid, self.ids.admin_gid, 0o2750)
        directory(self.run/"safety", self.ids.sch_uid, self.ids.safety_gid, 0o2750)
        directory(self.run/"logic", self.ids.sch_uid, self.ids.logic_gid, 0o2750)
        if self.ids.capture_gid:
            directory(self.run/"vision", self.ids.sch_uid, self.ids.capture_gid, 0o2750)

    def root(self):
        require(os.getresuid() == (0, 0, 0), "Trusted root hook required")
        self.layout()

    def actor(self, uid, gid, groups):
        require(os.getresuid() == (uid,)*3 and os.getresgid() == (gid,)*3
                and set(os.getgroups()) | {gid} == set(groups), "Unexpected process credentials")
        self.layout()

    def write(self, name, body, gid):
        fd, tmp = tempfile.mkstemp(prefix=".grant-", dir=self.run)
        try:
            with os.fdopen(fd, "w") as stream:
                os.fchown(stream.fileno(), 0, gid)
                os.fchmod(stream.fileno(), 0o640)
                json.dump(body, stream)
            os.replace(tmp, self.run/name)
        finally:
            Path(tmp).unlink(missing_ok=True)

    def read(self, name, gid):
        fd = os.open(self.run/name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            require(stat.S_ISREG(info.st_mode) and info.st_uid == 0 and info.st_gid == gid
                    and stat.S_IMODE(info.st_mode) == 0o640, "Invalid grant permissions")
            blob = stream.read(4097)
        require(len(blob) <= 4096, "Grant oversized")
        return json.loads(blob)

    def admin(self):
        from libraries.sch.client import LifecycleClient
        from libraries.ycl.transport import SharedAccess
        instance = ident(self.read("admin.json", self.ids.sch_gid))
        return LifecycleClient(self.lifecycle, instance, SharedAccess(self.ids.sch_uid, self.ids.admin_gid), namespace="LIVE")

    def safety_admin(self):
        from libraries.sch.client import SafetyLifecycleClient
        from libraries.ycl.transport import SharedAccess
        instance = ident(self.read("admin.json", self.ids.sch_gid))
        return SafetyLifecycleClient(self.lifecycle, instance, SharedAccess(self.ids.sch_uid, self.ids.admin_gid), namespace="LIVE")

    def logic_admin(self):
        from libraries.sch.client import LogicLifecycleClient
        from libraries.ycl.transport import SharedAccess
        instance = ident(self.read("admin.json", self.ids.sch_gid))
        return LogicLifecycleClient(self.lifecycle, instance, SharedAccess(self.ids.sch_uid, self.ids.admin_gid))

    def capture_admin(self):
        from libraries.sch.client import CaptureLifecycleClient
        from libraries.ycl.transport import SharedAccess
        instance = ident(self.read("admin.json", self.ids.sch_gid))
        return CaptureLifecycleClient(self.lifecycle, instance, SharedAccess(self.ids.sch_uid, self.ids.admin_gid))

    def status(self, seconds=6):
        end = time.monotonic()+seconds
        last = None
        while time.monotonic() < end:
            try:
                return self.admin().status()
            except Exception as error:
                last = error
                time.sleep(.15)
        raise RuntimeError("SCH status unavailable") from last

    def grant(self):
        record = self.read("web.json", self.ids.web_gid)
        require(isinstance(record, dict) and set(record) == {"generation", "instance"}, "Invalid grant")
        return {k: ident(v) for k, v in record.items()}

    def motion_grant(self):
        record = self.read("motion.json", self.ids.sch_gid)
        keys = {"sch", "motion", "uid", "gid"}
        require(isinstance(record, dict) and (set(record) == keys or
                (set(record) == keys | {"mode"} and record["mode"] == "CONTROL")),
                "Invalid SCH Motion grant")
        ident(record["sch"])
        ident(record["motion"])
        require(record["sch"] != record["motion"] and type(record["uid"]) is int
                and type(record["gid"]) is int and record["uid"] > 0
                and record["uid"] not in (self.ids.sch_uid, self.ids.web_uid, self.ids.sdh_uid)
                and record["gid"] > 0 and record["gid"] not in
                (self.ids.sch_gid, self.ids.web_gid, self.ids.admin_gid, self.ids.reader_gid,
                 self.ids.safety_gid, self.ids.logic_gid, self.ids.capture_gid)
                and record["uid"] == pwd.getpwnam("yorik-motion").pw_uid
                and record["gid"] == grp.getgrnam("yorik-motion-command").gr_gid,
                "Invalid SCH Motion capability")
        return record

    @staticmethod
    def motion_enabled():
        return os.environ.get("YORIK_MOTION_ENABLED") == "1"

    def sch_prepare(self):
        self.root()
        no_process(self.ids.sch_uid)
        if self.motion_enabled():
            subprocess.run(["/usr/bin/python3", "-I", "-B",
                            "/usr/local/libexec/yorik-core/motion_runtime.py", "reserve-sch"],
                           check=True, timeout=5)
        self.write("admin.json", str(uuid4()), self.ids.sch_gid)

    def sch(self):
        groups = {self.ids.sch_gid}
        if os.environ.get("YORIK_LOGGER_ENABLED") == "1":
            groups.add(grp.getgrnam("yorik-logger-sch").gr_gid)
        motion = self.motion_grant() if self.motion_enabled() else None
        if motion:
            groups.add(motion["gid"])
        self.actor(self.ids.sch_uid, self.ids.sch_gid, groups)
        from libraries.ycl.transport import reconcile_stale_endpoint, SharedAccess
        for name in ("protect.sock", "exec.sock", "protect-exec.sock"):
            reconcile_stale_endpoint(self.run/"private"/name)
        for path, group in ((self.cmd, self.ids.web_gid), (self.ownership_notice, self.ids.web_gid),
                            (self.lifecycle, self.ids.admin_gid), (self.safety, self.ids.safety_gid),
                            (self.logic, self.ids.logic_gid),
                            (self.capture, self.ids.capture_gid), (self.capture.with_name("work.sock"), self.ids.capture_gid)):
            reconcile_stale_endpoint(path, access=SharedAccess(self.ids.sch_uid, group))
        instance = ident(self.read("admin.json", self.ids.sch_gid))
        binary = self.install/"bin/yorik_sch"
        require(self.ids.capture_gid > 0, "Vision capability not configured")
        mode = "--operational-camera-power"
        extra = []
        if motion:
            mode += "-motion"
            if motion.get("mode") == "CONTROL":
                mode += "-control"
            extra = ["/run/yorik-motion/command/motion.sock", str(motion["uid"]),
                     str(motion["gid"]), motion["sch"], motion["motion"]]
        os.execv(binary, [str(binary), mode, str(self.run), str(self.ids.web_gid),
                         str(self.ids.admin_gid), instance, str(self.ids.safety_gid), str(self.ids.logic_gid), str(self.ids.capture_gid), *extra])

    def sch_ready(self):
        self.root()
        state = self.status()
        if self.motion_enabled():
            require(state.generation == self.motion_grant()["sch"], "SCH Motion generation mismatch")
        safety = self.safety_admin().status(state.generation)
        logic = self.logic_admin().status(state.generation)
        camera = self.capture_admin().status(state.generation)
        require(not camera.active and not camera.instance and not logic.active and not logic.ready and not logic.instance
                and not state.active and not state.instance and not state.fault
                and not safety.active and not safety.instance, "SCH cold start not empty")
        if self.motion_enabled():
            # Native SCH already holds the pinned pair. No reusable launch ticket.
            (self.run / "motion.json").unlink()
        print("SCH_SERVICE_READY", state.generation, flush=True)

    def web_prepare(self):
        self.root()
        no_process(self.ids.web_uid)
        state = self.status()
        if state.active:
            state = transition(self.admin(), state, "retire")
        state = transition(self.admin(), state, "activate")
        self.write("web.json", {"generation": state.generation, "instance": state.instance}, self.ids.web_gid)
        print("SCH_WEB_GRANT_READY", state.generation, flush=True)

    def web(self):
        preview_gid=grp.getgrnam("yorik-vision-preview").gr_gid
        media_gid=grp.getgrnam("yorik-storage-media").gr_gid
        logger_read = os.environ.get("YORIK_LOGGER_READ_ENABLED") == "1"
        groups = {self.ids.web_gid, self.ids.reader_gid, preview_gid, media_gid}
        if logger_read:
            logger_gid = grp.getgrnam("yorik-logger-read").gr_gid
            logger_uid = pwd.getpwnam("yorik-logger").pw_uid
            require(logger_gid > 0 and logger_uid > 0 and logger_gid not in groups,
                    "Invalid Logger read capability")
            groups.add(logger_gid)
        writer = os.environ.get("YORIK_LOGGER_WEB_ENABLED", "0")
        require(writer in ("0", "1"), "Invalid WEB Logger configuration")
        if writer == "1":
            require(logger_read, "WEB Logger writer requires existing read configuration")
            writer_gid = grp.getgrnam("yorik-logger-web").gr_gid
            require(writer_gid > 0 and writer_gid not in groups,
                    "Invalid WEB Logger write capability")
            groups.add(writer_gid)
        self.actor(self.ids.web_uid, self.ids.web_gid, groups)
        grant = self.grant()
        endpoint = Endpoint.parse(os.environ)
        require(os.environ.get("CREDENTIALS_DIRECTORY") == str(SERVICE_CREDENTIALS),
                "Systemd Web credentials required")
        credential_dir = SERVICE_CREDENTIALS
        for name in ("server.pem", "server.key", "preview-pin.json", "developer-pin.json"):
            require((credential_dir/name).is_file() and os.access(credential_dir/name, os.R_OK),
                    "Missing service credential: "+name)
        # Explicit environment: never inherit legacy endpoints, credential path,
        # PYTHONPATH, power/network enable flags or owner home.
        os.environ.clear()
        os.environ.update({
            "PATH": "/usr/bin:/bin", "HOME": "/nonexistent",
            "YORIK_PREVIEW_ORIGIN": endpoint.origin, "YORIK_PREVIEW_NETWORK": endpoint.network,
            "YORIK_SCH_SOCKET": str(self.cmd), "YORIK_SCH_GENERATION": grant["generation"],
            "YORIK_SCH_ADAPTER_INSTANCE": grant["instance"],
            "YORIK_SCH_OWNER_UID": str(self.ids.sch_uid), "YORIK_SCH_WEB_GID": str(self.ids.web_gid),
            "YORIK_DATA_SOURCE": "SDH", "YORIK_SDH_ROOT": "/run/yorik-core/ipc",
            "YORIK_PREVIEW_SOCKET": "/run/yorik-vision/preview/preview.sock",
            "YORIK_VISION_PREVIEW_UID": str(pwd.getpwnam("yorik-vision").pw_uid),
            "YORIK_VISION_PREVIEW_GID": str(preview_gid),
            "YORIK_MEDIA_SOCKET": "/run/yorik-storage/media/media.sock",
            "YORIK_MEDIA_UID": str(pwd.getpwnam("yorik-storage").pw_uid),
            "YORIK_MEDIA_GID": str(media_gid),
            "YORIK_SDH_UID": str(self.ids.sdh_uid), "YORIK_SDH_READ_GID": str(self.ids.reader_gid),
        })
        os.environ.update({"YORIK_SCH_REQUIRED": "1", "YORIK_SCH_NAMESPACE": "LIVE", "CREDENTIALS_DIRECTORY": str(credential_dir)})
        sys.path[:0] = [str(self.install/"deps"), str(self.install/"web/backend")]
        if writer == "1":
            os.environ["YORIK_LOGGER_WEB_ENABLED"] = "1"
        if logger_read:
            os.environ.update({"YORIK_LOGGER_OWNER_UID": str(logger_uid),
                               "YORIK_LOGGER_READ_GID": str(logger_gid)})
            # Reuse the installed root-owned Logger contract/validator without
            # a duplicate wire implementation or database permission.
            sys.path.extend(["/usr/local/libexec/yorik-logger"])
            # Resolve the shared Logger wire from its owner; staging verifies the
            # common YCL binding is identical to the existing SCH binding.
            sys.path.insert(0, "/usr/local/libexec/yorik-logger/generated")
        from app.serve import main
        sys.argv = ["app.serve", "--host", endpoint.host, "--port", "8000",
                    "--ssl-certfile", str(credential_dir/"server.pem"),
                    "--ssl-keyfile", str(credential_dir/"server.key")]
        main()

    def web_ready(self):
        self.root()
        import ssl
        from urllib.request import build_opener, HTTPSHandler, ProxyHandler
        grant = self.grant()
        origin = Endpoint.parse(os.environ).origin
        ca = CREDENTIALS/"ca.pem"
        context = ssl.create_default_context(cafile=str(ca))
        opener = build_opener(ProxyHandler({}), HTTPSHandler(context=context))
        end = time.monotonic()+8
        last = None
        while time.monotonic() < end:
            try:
                with opener.open(origin+"/api/v1/development/session", timeout=1) as response:
                    body = json.load(response)
                state = self.admin().status(grant["generation"])
                require(body["state"] == "AUTH_REQUIRED" and body["hardware_dispatch"] is False
                        and state.active and not state.fault and state.instance == grant["instance"],
                        "Web readiness mismatch")
                print("SCH_WEB_SERVICE_READY", state.generation, flush=True)
                return
            except Exception as error:
                last = error
                time.sleep(.2)
        raise RuntimeError("Dedicated HTTPS readiness unconfirmed") from last

    def web_stopped(self):
        self.root()
        no_process(self.ids.web_uid)
        try:
            state = self.status(seconds=2)
        except RuntimeError:
            print("SCH_WEB_RETIRE_DEFERRED: SCH unavailable; no process; next activation fenced", flush=True)
            return
        try:
            grant = self.grant()
        except FileNotFoundError:
            # Failed activation before grant persistence. No old Web UID.
            grant = None
        if state.active:
            require(grant is None or (state.generation, state.instance) ==
                    (grant["generation"], grant["instance"]), "Different active grant; not retired")
            transition(self.admin(), state, "retire")
        (self.run/"web.json").unlink(missing_ok=True)
        print("SCH_WEB_GRANT_RETIRED", flush=True)

    def inspect(self):
        self.root()
        state = self.status()
        return dict(generation=state.generation, instance=state.instance, active=state.active, fault=state.fault)


def main():
    require(Path(__file__).resolve().parent == INSTALL, "Installed runtime required")
    sys.path[:0] = [str(INSTALL), str(INSTALL/"generated")]
    runtime = Runtime(Identities.load())
    actions = {"sch-prepare": runtime.sch_prepare, "sch": runtime.sch, "sch-ready": runtime.sch_ready,
               "web-prepare": runtime.web_prepare,
               "web-operational": runtime.web, "web-operational-ready": runtime.web_ready,
               "web-stopped": runtime.web_stopped, "inspect": lambda: print(json.dumps(runtime.inspect()))}
    require(len(sys.argv) == 2 and sys.argv[1] in actions, "Unknown runtime action")
    actions[sys.argv[1]]()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("SCH_RUNTIME_FAILED:", type(error).__name__, str(error), file=sys.stderr, flush=True)
        sys.exit(1)
