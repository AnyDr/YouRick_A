"""Finite trusted hooks for the optional Registry 9 diagnostic services.

No disk formatting, fallback-root
or new transport. Root configuration stays on the Pi, outside Git.
"""
from dataclasses import dataclass
import grp
import json
import os
from pathlib import Path
import pwd
import re
import signal
import socket
import stat
import subprocess
import sys
import tempfile
from threading import Event
import time

INSTALL = Path("/usr/local/libexec/yorik-core")
SCH = Path("/usr/local/libexec/yorik-sch")
CONFIG = Path("/etc/yorik")
STORAGE_RUN = Path("/run/yorik-storage")
VISION_RUN = Path("/run/yorik-vision")
VISION_STATE = Path("/var/lib/yorik/vision")
ROOT = Path("/srv/yorik-data")
SPOOL = Path("/srv/yorik-spool")
RESERVE = 30 * 1024**3
FRAME = 64 * 1024**2
# Same bounds as the isolated two-reservation test; no public mutation in C6.
UNSETTLED = 2
SPOOL_BUDGET = UNSETTLED * FRAME
SPEC = {
    "storage": (("storage.service.status", "storage.service.status"),
                ("storage.service.capacity", "storage.service.capacity")),
    "vision": (("vision.camera.cam01", "camera.cam01.status"),
               ("vision.configuration", "vision.configuration.capture_preset")),
}
SHARED_GROUPS = ("yorik-storage-read", "yorik-storage-spool", "yorik-vision-preview", "yorik-storage-write", "yorik-storage-media")


def require(ok, label):
    if not ok:
        raise RuntimeError(label)


def trusted_directory(path):
    path = Path(path)
    require(path.is_absolute() and path.resolve(strict=True) == path, "Noncanonical directory")
    for p in (path, *path.parents):
        node = p.lstat()
        require(stat.S_ISDIR(node.st_mode) and node.st_uid == 0 and not node.st_mode & 0o22,
                "Untrusted directory: " + str(p))


def read_config(path):
    trusted_directory(path.parent)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        node = os.fstat(stream.fileno())
        require(stat.S_ISREG(node.st_mode) and node.st_uid == node.st_gid == 0
                and stat.S_IMODE(node.st_mode) == 0o644, "Invalid local config permissions")
        raw = stream.read(4097)
    require(len(raw) <= 4096, "Local config exceeds bound")
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, "Duplicate local config key")
            result[key] = value
        return result
    return json.loads(raw, object_pairs_hook=unique)


@dataclass(frozen=True)
class StorageConfig:
    data: Path
    spool: Path
    device: Path
    filesystem_uuid: str
    reserve_bytes: int
    max_unsettled: int
    spool_budget_bytes: int

    @classmethod
    def parse(cls, obj):
        require(isinstance(obj, dict) and set(obj) == {"data", "spool", "device", "filesystem_uuid",
                    "reserve_bytes", "max_unsettled", "spool_budget_bytes"}, "Invalid Storage config keys")
        for key in ("data", "spool", "device", "filesystem_uuid"):
            require(isinstance(obj[key], str), "Invalid Storage config type")
        data, spool, device = map(Path, (obj["data"], obj["spool"], obj["device"]))
        require(data.is_absolute() and spool.is_absolute() and data != spool
                and data not in spool.parents and spool not in data.parents
                and Path("/srv") in data.parents and Path("/srv") in spool.parents
                and ".." not in data.parts and ".." not in spool.parts,
                "Separate configured data/spool paths under /srv required")
        require(device.parent == Path("/dev/disk/by-id")
                and re.fullmatch(r"nvme-[A-Za-z0-9._+\-]+-part[1-9][0-9]*", device.name),
                "Stable physical NVMe partition by-id required")
        require(re.fullmatch(r"[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}", obj["filesystem_uuid"]),
                "Configured ext4 UUID required")
        reserve, unsettled, budget = (obj[k] for k in ("reserve_bytes", "max_unsettled", "spool_budget_bytes"))
        require(all(type(x) is int for x in (reserve, unsettled, budget))
                and reserve >= RESERVE and 1 <= unsettled <= UNSETTLED
                and unsettled * FRAME <= budget <= SPOOL_BUDGET, "Unexpected C6 diagnostic bounds")
        return cls(data, spool, device, obj["filesystem_uuid"].lower(), reserve, unsettled, budget)

    def device_identity(self):
        trusted_directory(self.device.parent)
        link = self.device.lstat()
        require(stat.S_ISLNK(link.st_mode) and link.st_uid == 0, "Configured NVMe identity unavailable")
        target = self.device.resolve(strict=True)
        node = target.stat()
        require(target.parent == Path("/dev") and re.fullmatch(r"nvme[0-9]+n[0-9]+p[1-9][0-9]*", target.name)
                and stat.S_ISBLK(node.st_mode) and node.st_uid == 0, "Configured NVMe partition unavailable")
        return target, node.st_rdev

    def verify_uuid(self):
        # Query the per-device udev record, never resolve the ambiguous
        # /dev/disk/by-uuid symlink or open raw media inside the service.
        target, device = self.device_identity()
        result = subprocess.run(["/usr/bin/udevadm", "info", "--query=property", "--name", str(target)],
                                capture_output=True, text=True, timeout=3, check=True)
        require(len(result.stdout) <= 16384, "Unexpected udev data size")
        properties = {}
        for line in result.stdout.splitlines():
            key, sep, value = line.partition("=")
            if sep:
                require(key not in properties, "Duplicate device property")
                properties[key] = value
        require(properties.get("ID_FS_UUID", "").lower() == self.filesystem_uuid
                and properties.get("ID_FS_TYPE") == "ext4"
                and self.device_identity() == (target, device), "Wrong NVMe filesystem")
        return device

    def verify_volume(self, *, allow_missing=False, spool_only=False):
        _, expected = self.device_identity()
        for configured in ((self.spool,) if spool_only else (self.data, self.spool)):
            path = configured
            trusted_directory(path.parent)
            try:
                node = path.lstat()
            except FileNotFoundError:
                require(allow_missing, "Configured volume path absent: " + str(path))
                path = path.parent
                node = path.lstat()
            require(stat.S_ISDIR(node.st_mode) and path.resolve(strict=True) == path
                    and node.st_dev == expected, "Wrong backing filesystem: " + str(path))
            # Storage reads the spool in its read-only mount namespace;
            # Vision separately verifies its own writable spool mount.
            if configured == self.data:
                require(not os.statvfs(path).f_flag & os.ST_RDONLY, "Storage filesystem read-only")


def vision_config(obj):
    require(isinstance(obj, dict) and set(obj) == {"camera_id", "provider_id", "device_id"}
            and obj["camera_id"] == "CAM01" and obj["provider_id"] == "picamera2"
            and isinstance(obj["device_id"], str)
            and 1 <= len(obj["device_id"]) <= 1024 and obj["device_id"].startswith("/base/")
            and not any(ord(c) < 32 or ord(c) == 127 for c in obj["device_id"]),
            "Exact configured CAM01 native binding required")
    return obj


def write_once(path, body):
    trusted_directory(path.parent)
    if path.exists() or path.is_symlink():
        require(read_config(path) == body, "Existing configuration differs; explicit maintenance required")
        return
    fd, temporary = tempfile.mkstemp(prefix=".peripheral-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            os.fchmod(stream.fileno(), 0o644)
            stream.write((json.dumps(body, indent=2) + "\n").encode())
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temporary, path, follow_symlinks=False)
        directory = os.open(path.parent, os.O_DIRECTORY | os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        Path(temporary).unlink(missing_ok=True)


class Watchdog:
    """systemd watchdog fed only by recent owner progress, not IPC activity."""
    def __init__(self, *, interval_cap_ns=None):
        address = os.environ.get("NOTIFY_SOCKET", "")
        usec = os.environ.get("WATCHDOG_USEC", "")
        require(address and usec.isdecimal() and int(usec) > 0, "systemd watchdog required")
        self.address = "\0" + address[1:] if address.startswith("@") else address
        self.interval_ns = int(usec) * 500
        if interval_cap_ns is not None:
            self.interval_ns=min(self.interval_ns,interval_cap_ns)
        self.last = 0

    def progress(self, observed_ns, freshness_ns):
        now = time.monotonic_ns()
        if (type(observed_ns) is not int or not 0 <= now-observed_ns < freshness_ns
                or now-self.last < self.interval_ns):
            return
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sender:
            sender.settimeout(.2)
            sender.sendto(b"WATCHDOG=1", self.address)
        self.last = now


class Runtime:
    def __init__(self, core, ops, sch):
        self.core, self.ops, self.sch = core, ops, sch
        c = core.ids
        self.groups = {name: grp.getgrnam(name) for name in SHARED_GROUPS}
        gids = {g.gr_gid for g in self.groups.values()}
        require(len(gids) == len(SHARED_GROUPS) and min(gids) > 0
                and not gids & {c.sdh_gid, c.reader_gid, c.admin_gid, c.writer_gid, c.safety_gid,
                                c.logic_gid, c.vision_gid, c.storage_gid}
                and not any(g.gr_mem for g in self.groups.values())
                and not any(p.pw_gid in gids for p in pwd.getpwall()), "Unexpected peripheral group membership")
        # No peripheral account/group may alias an existing SCH/Web capability.
        other_users = (pwd.getpwnam("yorik-sch"), pwd.getpwnam("yorik-web"))
        require(not {c.vision_uid, c.storage_uid} & {p.pw_uid for p in other_users},
                "Peripheral UID capability overlap")
        for name in ("yorik-sch", "yorik-web", "yorik-sch-admin", "yorik-sch-safety", "yorik-sch-logic", "yorik-sch-vision"):
            group = grp.getgrnam(name).gr_gid
            require(group not in gids | {c.sdh_gid,c.reader_gid,c.admin_gid,c.writer_gid,c.safety_gid,c.logic_gid,
                                          c.vision_gid,c.storage_gid}, "Peripheral GID capability overlap")
        require(self.sch.ids.capture_gid==grp.getgrnam("yorik-sch-vision").gr_gid,
                "Distinct SCH Vision capability required")

    def gid(self, name):
        return self.groups[name].gr_gid

    def actor_ids(self, principal):
        c = self.core.ids
        if principal == "storage":
            return c.storage_uid, c.storage_gid, {c.storage_gid, self.gid("yorik-storage-read"),
                                                 self.gid("yorik-storage-spool"),self.gid("yorik-storage-write"),self.gid("yorik-storage-media")}
        return c.vision_uid, c.vision_gid, {c.vision_gid, self.gid("yorik-storage-read"),
                    self.gid("yorik-storage-spool"), self.gid("yorik-vision-preview"),
                    self.gid("yorik-storage-write"), self.sch.ids.capture_gid,
                    grp.getgrnam("video").gr_gid, grp.getgrnam("render").gr_gid}

    def layout(self):
        c = self.core.ids
        for parent in (STORAGE_RUN, VISION_RUN):
            self.ops.directory(parent, 0, 0, 0o755)
        self.ops.directory(STORAGE_RUN/"read", c.storage_uid, self.gid("yorik-storage-read"), 0o2750)
        self.ops.directory(STORAGE_RUN/"write", c.storage_uid, self.gid("yorik-storage-write"), 0o2750)
        self.ops.directory(STORAGE_RUN/"media", c.storage_uid, self.gid("yorik-storage-media"), 0o2750)
        self.ops.directory(VISION_RUN/"control", c.vision_uid, c.vision_gid, 0o700)
        self.ops.directory(VISION_RUN/"preview", c.vision_uid, self.gid("yorik-vision-preview"), 0o2750)

    def storage_config(self):
        return StorageConfig.parse(read_config(CONFIG/"storage.json"))

    def data_layout(self, config):
        from storage.service import SpoolAccess, _spool_path
        c = self.core.ids
        config.verify_volume()
        self.ops.directory(config.data, c.storage_uid, c.storage_gid, 0o700)
        _spool_path(config.spool, SpoolAccess(c.vision_uid, self.gid("yorik-storage-spool")))

    def configure(self, device, uuid, camera):
        self.core.root()
        self.layout()
        c = self.core.ids
        self.ops.no_process(c.storage_uid)
        self.ops.no_process(c.vision_uid)
        storage = {"data": str(ROOT), "spool": str(SPOOL), "device": device, "filesystem_uuid": uuid,
                   "reserve_bytes": RESERVE, "max_unsettled": UNSETTLED, "spool_budget_bytes": SPOOL_BUDGET}
        vision = {"camera_id":"CAM01", "provider_id":"picamera2", "device_id":camera}
        config = StorageConfig.parse(storage)
        vision_config(vision)
        config.verify_uuid()
        config.verify_volume(allow_missing=True)
        if CONFIG.exists() or CONFIG.is_symlink():
            trusted_directory(CONFIG)
            require(CONFIG.stat().st_mode & 0o001, "Local config directory not traversable")
        for path, body in ((CONFIG/"storage.json", storage), (CONFIG/"vision.json", vision)):
            if path.exists() or path.is_symlink():
                require(read_config(path) == body, "Existing configuration differs")
        # Refuse an unexpected existing directory/config; never recursively
        # chown, migrate, format, mount or overwrite an earlier data root.
        directories = ((config.data,c.storage_uid,c.storage_gid,0o700),
                       (config.spool,c.vision_uid,self.gid("yorik-storage-spool"),0o2750))
        for path, uid, gid, mode in directories:
            if path.exists() or path.is_symlink():
                self.ops.directory(path, uid, gid, mode)
        for path, uid, gid, mode in directories:
            if not path.exists():
                config.verify_volume(allow_missing=True)
                os.mkdir(path, 0o700)
                os.chown(path, uid, gid)
                os.chmod(path, mode)
        self.data_layout(config)
        if not CONFIG.exists():
            CONFIG.mkdir(mode=0o755)
            CONFIG.chmod(0o755)
        trusted_directory(CONFIG)
        write_once(CONFIG/"storage.json", storage)
        write_once(CONFIG/"vision.json", vision)
        print("PERIPHERAL_CONFIGURATION_READY", flush=True)

    def path(self, principal):
        return self.core.run / (principal + ".json")

    def load(self, principal, optional=False):
        c = self.core.ids
        gid = c.storage_gid if principal == "storage" else c.vision_gid
        body = self.ops.read_grant(self.path(principal), gid, optional=optional)
        return None if body is None else self.ops.Grant.parse(body, principal)

    def capture_path(self):
        return self.core.run/"vision-sch.json"

    def capture_grant(self, optional=False):
        from libraries.sch.client import CaptureGrant
        from uuid import UUID
        record=self.ops.read_grant(self.capture_path(),self.core.ids.vision_gid,optional=optional)
        if record is None:
            return None
        require(isinstance(record,dict) and set(record)=={"generation","instance"}, "Invalid Vision SCH grant")
        for value in record.values():
            require(type(value) is str and UUID(value).version==4 and str(UUID(value))==value,
                    "Invalid Vision SCH grant UUID")
        return CaptureGrant(record["generation"],record["instance"],True)

    def capture_state(self, seconds=4):
        end=time.monotonic()+seconds
        last=None
        while time.monotonic()<end:
            try:
                return self.sch.capture_admin().status()
            except Exception as error:
                last=error
                time.sleep(.15)
        raise RuntimeError("SCH Vision lifecycle unavailable") from last

    def prepare(self, principal):
        self.core.root()
        self.layout()
        uid, gid, _ = self.actor_ids(principal)
        self.ops.no_process(uid)
        self.load(principal, optional=True)
        if principal=="vision":
            self.sch.root()
            self.capture_grant(optional=True)
            from ssm_runtime import sch_transition
            capture=self.capture_state()
            if capture.active:
                capture=sch_transition(self.sch.capture_admin(),capture,"retire")
            capture=sch_transition(self.sch.capture_admin(),capture,"activate")
            self.ops.write_grant(self.capture_path(),gid,{"generation":capture.generation,"instance":capture.instance})
        state = self.core.status(principal=principal)
        if state.active:
            state = self.ops.retire(self.core.admin(), state, principal)
        if principal == "storage":
            cfg = self.storage_config()
            cfg.verify_uuid()
            self.data_layout(cfg)
        else:
            vision_config(read_config(CONFIG/"vision.json"))
        grant = self.ops.activate(self.core.admin(), state, principal)
        self.ops.write_grant(self.path(principal), gid, grant.as_dict())
        print("PERIPHERAL_GRANT_READY", principal, grant.generation, flush=True)

    def producers(self, principal, grant):
        from libraries.sdh.producer import Producer
        from libraries.ycl.transport import SharedAccess
        c = self.core.ids
        gid = c.storage_gid if principal == "storage" else c.vision_gid
        epochs = dict(grant.epochs)
        producers = []
        try:
            for name, data_id in SPEC[principal]:
                producers.append(Producer(self.core.ipc/principal/"receiver.sock",
                    revision=self.core.revision, generation=grant.generation, epoch=epochs[name],
                    data_id=data_id, access=SharedAccess(c.sdh_uid, gid)))
            return tuple(producers)
        except BaseException:
            for p in producers:
                p.close()
            raise

    def launch(self, principal):
        from libraries.ycl.transport import SharedAccess, reconcile_stale_endpoint
        uid, gid, groups = self.actor_ids(principal)
        self.core.actor(uid, gid, groups)
        self.layout()
        grant = self.load(principal)
        watchdog = Watchdog(interval_cap_ns=2_000_000_000 if principal=="vision" else None)
        stop = Event()
        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, lambda *_: stop.set())
        c = self.core.ids
        from storage.service import SpoolAccess
        spool_access = SpoolAccess(c.vision_uid, self.gid("yorik-storage-spool"))
        read_access = SharedAccess(c.storage_uid, self.gid("yorik-storage-read"))
        write_access = SharedAccess(c.storage_uid, self.gid("yorik-storage-write"))
        write_endpoint = STORAGE_RUN/"write/write.sock"
        if principal == "storage":
            from storage.runtime import serve_capture
            config = self.storage_config()
            self.data_layout(config)
            endpoint = STORAGE_RUN/"read/read.sock"
            reconcile_stale_endpoint(endpoint, access=read_access)
            reconcile_stale_endpoint(write_endpoint, access=write_access)
            from storage.media_delivery import MediaPlane
            with MediaPlane(STORAGE_RUN/"media/media.sock", SharedAccess(c.storage_uid,self.gid("yorik-storage-media")),
                            pwd.getpwnam("yorik-web").pw_uid, config.data, stop,
                            lambda: self.data_layout(config)):
                serve_capture(config.data, config.spool, endpoint, write_endpoint,
                    reserve_bytes=config.reserve_bytes, max_unsettled=config.max_unsettled,
                    spool_budget_bytes=config.spool_budget_bytes, stop=stop,
                    spool_access=spool_access, read_access=read_access, write_access=write_access,
                    status_producers_factory=lambda: self.producers(principal, grant),
                    volume_check=lambda: self.data_layout(config), watchdog=watchdog.progress)
            return
        from vision.provider import CameraBinding
        from vision.providers.picamera2 import PROVIDER_ID, Picamera2Provider
        from vision.worker import CameraWorker, serve
        from storage.client import StorageClient
        from vision.storage_capture import CaptureStorage
        from vision.capture_profiles import operational_preset
        from vision.configuration import capture_selection
        from vision.sch_capture import CaptureAdapter
        cfg = vision_config(read_config(CONFIG/"vision.json"))
        require(cfg["provider_id"] == PROVIDER_ID, "Unexpected provider ID")
        binding = CameraBinding(cfg["camera_id"], cfg["provider_id"], cfg["device_id"])
        control = VISION_RUN/"control/worker.sock"
        preview = VISION_RUN/"preview/preview.sock"
        preview_access = SharedAccess(c.vision_uid, self.gid("yorik-vision-preview"))
        reconcile_stale_endpoint(control)
        reconcile_stale_endpoint(preview, access=preview_access)

        def create_storage(generation, observe):
            config = self.storage_config()
            config.verify_volume(spool_only=True)
            require(not os.statvfs(config.spool).f_flag & os.ST_RDONLY,"Vision spool read-only")
            client = StorageClient(STORAGE_RUN/"read", read_access=read_access,
                                   write_path=write_endpoint, write_access=write_access)
            return CaptureStorage(client, config.spool, generation, on_status=observe, spool_access=spool_access)

        def lookup(request_id, scope):
            with StorageClient(STORAGE_RUN/"read", read_access=read_access, read_only=True) as client:
                seen = client.status()
                return client.lookup(request_id, scope, generation=seen["generation"])

        selection_store = capture_selection(VISION_STATE)
        selection = None
        try:
            # Source of truth is the private durable revision on the configured
            # NVMe, never the default or an ephemeral terminal selection.
            trusted_directory(VISION_STATE.parent)
            _, device = self.storage_config().device_identity()
            require(VISION_STATE.stat().st_dev == device, "Configuration on wrong filesystem")
            selection = selection_store.restore(lambda value: bool(operational_preset(value)))
        except Exception as exc:
            print("VISION_CONFIGURATION_UNAVAILABLE:",str(exc)[:256],flush=True)

        worker = CameraWorker(None, binding, stop, provider_factory=Picamera2Provider,
                              preview_enabled=True, selection_store=selection_store, selection=selection,
                              storage_factory=create_storage, storage_lookup=lookup, retry_missing=True,
                              operational_capture=True)
        producer, config_producer = self.producers(principal, grant)
        try:
            self.sch.layout()
            adapter=CaptureAdapter(self.sch.capture,self.capture_grant(),
                SharedAccess(self.sch.ids.sch_uid,self.sch.ids.capture_gid))
            result = serve(control, worker, status_producer=producer, preview_path=preview,
                           preview_access=preview_access, supervised=True, watchdog=watchdog.progress,
                           capture_adapter=adapter, configuration_producer=config_producer)
        finally:
            producer.close()
            config_producer.close()
        require(result.state == "STOPPED", "Vision owner failed: " + str(result.error_code))

    def ready(self, principal):
        import sdh_state_v1_pb2 as wire
        self.core.root()
        grant = self.load(principal)
        if principal=="vision":
            require(self.capture_state()==self.capture_grant(),"Vision SCH grant changed")
        name, data_id = SPEC[principal][0]
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            try:
                state = self.core.status(seconds=2, principal=principal)
                require(state.active and self.ops.Grant.from_state(state, principal) == grant,
                        "Peripheral grant changed")
                with self.core.snapshot_client() as client:
                    frame = client.sync()
                record = next(r for r in frame.records if r.id == data_id)
                require(frame.generation == grant.generation and record.source == wire.LIVE
                        and record.producer == name and record.producer_generation == dict(grant.epochs)[name]
                        and record.validity == wire.VALID and record.HasField("producer_sequence"),
                        "No actual peripheral observation")
                print("PERIPHERAL_OBSERVED", principal, flush=True)
                return
            except Exception:
                time.sleep(.15)
        raise RuntimeError("Peripheral observation unconfirmed")

    def inspect(self):
        """One coherent read of the actual SDH evidence; no producer refresh."""
        import sdh_state_v1_pb2 as wire
        self.core.root()
        states = {p:self.core.status(seconds=2, principal=p) for p in SPEC}
        with self.core.snapshot_client() as client:
            snapshot = client.sync()
        require(all(state.sdh_generation == snapshot.generation for state in states.values()),
                "SDH generation changed during peripheral inspection")
        records = {r.id:r for r in snapshot.records}

        def public(data_id):
            r=records[data_id]
            value=None
            if r.HasField("value"):
                require(r.value.HasField("object"),"Unexpected diagnostic value")
                value={}
                for item in r.value.object.entries:
                    kind=item.value.WhichOneof("kind")
                    require(kind in ("null_value","boolean","integer","text") and item.key not in value,
                            "Unexpected diagnostic scalar")
                    value[item.key]=None if kind=="null_value" else getattr(item.value,kind)
            return {"validity":wire.Validity.Name(r.validity), "producer":r.producer or None,
                    "epoch":r.producer_generation or None,
                    "sequence":r.producer_sequence if r.HasField("producer_sequence") else None,
                    "value":value}

        result={"generation":snapshot.generation,
                "active":{p:state.active for p,state in states.items()},
                "records":{data_id:public(data_id) for names in SPEC.values() for _,data_id in names}}
        for i in range(2,6):
            row=public(f"camera.cam{i:02}.status")
            require(row["validity"]=="UNINITIALIZED" and row["value"] is None,
                    "Unimplemented camera has unexpected evidence")
        for principal,state in states.items():
            if state.active:
                grant=self.load(principal)
                require(self.ops.Grant.from_state(state,principal)==grant,"Peripheral grant changed")
                for name,data_id in SPEC[principal]:
                    row=result["records"][data_id]
                    if row["validity"]=="VALID":
                        require(row["producer"]==name and row["epoch"]==dict(grant.epochs)[name]
                                and row["sequence"],"Peripheral evidence epoch mismatch")
        return result

    def stopped(self, principal):
        self.core.root()
        uid = self.core.ids.storage_uid if principal == "storage" else self.core.ids.vision_uid
        self.ops.no_process(uid)
        if principal=="vision":
            from ssm_runtime import sch_transition
            capture=self.capture_grant(optional=True)
            if capture is not None:
                try:
                    state=self.capture_state(seconds=2)
                except RuntimeError:
                    print("VISION_SCH_RETIRE_DEFERRED",flush=True)
                else:
                    if state.active:
                        require(state==capture,"Replacement Vision SCH grant not retired")
                        sch_transition(self.sch.capture_admin(),state,"retire")
                self.capture_path().unlink(missing_ok=True)
        grant = self.load(principal, optional=True)
        if grant is None:
            return
        try:
            state = self.core.status(seconds=2, principal=principal)
        except RuntimeError:
            print("PERIPHERAL_RETIRE_DEFERRED", principal, flush=True)
        else:
            if state.active:
                require(self.ops.Grant.from_state(state, principal) == grant, "Replacement grant not retired")
                self.ops.retire(self.core.admin(), state, principal)
        self.path(principal).unlink(missing_ok=True)


def main():
    require(Path(__file__).resolve().parent == INSTALL, "Installed runtime required")
    sys.path[:0] = [str(INSTALL), str(INSTALL/"generated"), str(SCH), str(SCH/"generated")]
    import core_runtime
    import runtime as sch_runtime
    runtime = Runtime(core_runtime.Runtime(core_runtime.Identities.load()), core_runtime,
                      sch_runtime.Runtime(sch_runtime.Identities.load()))
    if len(sys.argv) == 5 and sys.argv[1] == "configure":
        runtime.configure(*sys.argv[2:])
        return
    if sys.argv[1:] == ["inspect"]:
        print(json.dumps(runtime.inspect()),flush=True)
        return
    require(len(sys.argv) == 3 and sys.argv[1] in SPEC
            and sys.argv[2] in ("prepare", "launch", "ready", "stopped"), "Invalid peripheral runtime action")
    getattr(runtime, sys.argv[2])(sys.argv[1])


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("PERIPHERAL_RUNTIME_FAILED:", type(error).__name__, str(error)[:512], file=sys.stderr, flush=True)
        sys.exit(1)
