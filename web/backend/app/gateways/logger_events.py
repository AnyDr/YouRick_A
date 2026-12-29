"""WEB-only bounded incident outbox. No IPC or disk access in the WSS loop."""
from dataclasses import dataclass
import logging
import os
from pathlib import Path
from queue import Empty, Queue
from threading import Event as Stop, Thread
from time import monotonic_ns, time_ns
from uuid import uuid4

LOG = logging.getLogger(__name__)
CAPACITY = 128
TIMEOUT_MS = 100
RETRY_SECONDS = 0.2
UTC_FLOOR = 1767225600_000000000
CLOCK_TOLERANCE = 50_000_000


def link_end_reason(reason, origin, peer_code):
    if origin == "state":
        return "STATE_FENCE"
    if reason in ("peer_disconnect", "WebSocketDisconnect"):
        return {1000:"PEER_NORMAL_CLOSE",1001:"PEER_GOING_AWAY",
                4101:"PEER_TIMEOUT",4102:"PEER_PROTOCOL_ERROR",
                4103:"PEER_TRANSPORT_ERROR",4104:"PEER_FENCE"}.get(
                    peer_code if type(peer_code) is int else None, "PEER_DISCONNECT")
    return {"native_unavailable":"NATIVE_UNAVAILABLE",
            "native_source_lost":"NATIVE_SOURCE_LOST",
            "native_reserved":"NATIVE_RESERVED",
            "protocol_error":"PROTOCOL_ERROR",
            "io_timeout":"IO_TIMEOUT",
            "authorization_or_protocol_fence":"AUTHORIZATION_OR_PROTOCOL_FENCE",
            "OSError":"TRANSPORT_ERROR"}.get(reason,"OTHER")


@dataclass(frozen=True)
class Observation:
    event_id: str
    observed: int
    utc: int | None
    code: str
    reason: str
    role: str
    operation_id: str
    severity: str


def utc_for(reference, observed, before, real, after):
    """Same conservative sampling/offset rules as native UTC; no UTC on a step."""
    if reference is None:
        return None
    offset, valid_from = reference
    if not (valid_from <= observed <= after and before <= after
            and after-before <= 1_000_000 and after-observed <= 1_000_000_000
            and UTC_FLOOR <= real < 2**63 and real > after):
        return None
    midpoint = before+(after-before)//2
    if abs(real-midpoint-offset) > CLOCK_TOLERANCE:
        return None
    result = real+observed-midpoint
    return result if UTC_FLOOR <= result < 2**63 else None


class _Transport:
    def __init__(self, instance):
        import grp
        import pwd
        import logger_event_v1_pb2 as wire
        import ycl_transport_v1_pb2 as ycl
        from libraries.ycl.transport import SharedAccess, LocalDealer
        from logger.protocol import make_request, validate_reply, event_to_wire
        from logger.store import Event, uuid_text
        owner = pwd.getpwnam("yorik-logger").pw_uid
        group = grp.getgrnam("yorik-logger-web").gr_gid
        if (os.getuid() == 0 or os.getuid() != os.geteuid() or owner in (0, os.getuid())
                or group == 0 or group not in {os.getgid(), *os.getgroups()}):
            raise RuntimeError("WEB Logger capability unavailable")
        self.boot = uuid_text(Path("/proc/sys/kernel/random/boot_id").read_text().strip(), v4=False)
        self.instance, self.generation = instance, None
        self.wire, self.ycl, self.Event = wire, ycl, Event
        self.request, self.validate, self.encode = make_request, validate_reply, event_to_wire
        self.dealer, self.access = LocalDealer, SharedAccess(owner,group)

    def _rpc(self, payload, generation=None):
        req = self.request(self.instance, payload, generation, TIMEOUT_MS)
        with self.dealer(Path("/run/yorik-logger/web/normal.sock"), hwm=1, access=self.access) as peer:
            reply = self.validate(peer.exchange(req.SerializeToString(), TIMEOUT_MS), req)
        if reply.header.result != self.ycl.OK:
            raise RuntimeError("Logger response rejected")
        return reply

    def send(self, item):
        # The same immutable Observation, UUID and boot/instance are reused
        # on any uncertain outcome. No new event is fabricated on reconnect.
        try:
            if self.generation is None:
                reply = self._rpc(self.wire.StatusRequest())
                if not reply.status.available:
                    raise RuntimeError("Logger unavailable")
                self.generation = reply.header.worker_generation
            event = self.Event(item.event_id,"LIVE","WEB",self.instance,self.boot,
                               item.observed,item.severity,"OBSERVED",item.code,item.role,
                               observed_utc_ns=item.utc,reason_code=item.reason,
                               operation_id=item.operation_id)
            response = self._rpc(self.wire.AppendRequest(event=self.encode(event)),self.generation).append
            if response.state == self.wire.COMMITTED:
                return "committed"
            if response.state in (self.wire.CAPACITY,self.wire.CONFLICT):
                return "refused"
            raise RuntimeError("Logger outcome uncertain")
        except Exception:
            self.generation = None
            raise


class WebEvents:
    """One bounded normal lane and a single worker. Link observations are not
    physical safety events; no critical records or periodic heartbeat samples."""
    def __init__(self, enabled=False, *, factory=_Transport):
        self.enabled, self._factory = enabled, factory
        self.instance = str(uuid4())
        self._queue = Queue(CAPACITY)
        self._stop = Stop()
        self._worker = None
        self._reference = None
        self.counts = dict(accepted=0,dropped=0,committed=0,refused=0,
                           uncertain_attempts=0,abandoned=0)

    def start(self):
        if not self.enabled or self._worker is not None:
            return
        try:
            self._worker = Thread(target=self._run,name="yorik-web-events",daemon=True)
            self._worker.start()
        except Exception:
            self._worker = None
            LOG.exception("WEB_LOGGER_SETUP_FAILED")

    def offer(self, code, reason, role, operation_id, severity="NOTICE"):
        if not self.enabled or self._worker is None or self._stop.is_set():
            return
        try:
            before = monotonic_ns()
            real, after = time_ns(), monotonic_ns()
            item = Observation(str(uuid4()),before,utc_for(self._reference,before,before,real,after),
                               code,reason,role,operation_id,severity)
            self._queue.put_nowait(item)
        except Exception:
            # Even local allocation/time/queue failure is diagnostic loss,
            # never a reason to interrupt WSS ownership or STOP processing.
            self.counts["dropped"] += 1
        else:
            self.counts["accepted"] += 1

    def close(self):
        if self._worker is not None:
            self._stop.set()
            self._worker.join(timeout=2)
            if self._worker.is_alive():
                LOG.error("WEB_LOGGER_WORKER_STOP_TIMEOUT")

    def _refresh_clock(self):
        # Conservative subset of native clock evidence: current-boot
        # timesyncd marker. No invented calendar time if absent; same boot
        # monotonic timestamps remain available for forensic correlation.
        before = monotonic_ns()
        real, after = time_ns(),monotonic_ns()
        if after-before > 1_000_000 or real < UTC_FLOOR or real <= after:
            self._reference = None
            return
        offset = real - (before+(after-before)//2)
        old = self._reference
        try:
            evidence = Path("/run/systemd/timesync/synchronized").is_file()
        except OSError:
            evidence = False
        if not evidence and not (old and abs(old[0]-offset)<=CLOCK_TOLERANCE):
            self._reference = None
        else:
            valid_from = old[1] if old and abs(old[0]-offset)<=CLOCK_TOLERANCE else after
            self._reference = offset,valid_from

    def _run(self):
        pending = transport = None
        next_clock = next_report = 0
        prior = None
        available = None
        try:
            while not self._stop.is_set():
                now = monotonic_ns()
                if now >= next_clock:
                    self._refresh_clock()
                    next_clock = now+1_000_000_000
                if now >= next_report:
                    report = available,tuple(self.counts.items())
                    if report != prior:
                        LOG.info("LOGGER_SOURCE source=WEB instance=%s last_contact=%s %s",
                                 self.instance,available,self.counts)
                        prior=report
                    next_report = now+30_000_000_000
                if pending is None:
                    try:
                        pending=self._queue.get(timeout=0.25)
                    except Empty:
                        continue
                try:
                    if transport is None:
                        transport=self._factory(self.instance)
                    outcome=transport.send(pending)
                    if outcome not in ("committed","refused"):
                        raise RuntimeError("Invalid Logger outcome")
                    self.counts[outcome]+=1
                    pending=None
                    available="OK"
                except Exception:
                    self.counts["uncertain_attempts"]+=1
                    if available!="UNAVAILABLE":
                        LOG.warning("LOGGER_SOURCE source=WEB instance=%s last_contact=UNAVAILABLE",
                                    self.instance,exc_info=True)
                    available="UNAVAILABLE"
                    self._stop.wait(RETRY_SECONDS)
        finally:
            self.counts["abandoned"]+=(pending is not None)+self._queue.qsize()
            LOG.info("LOGGER_SOURCE source=WEB instance=%s final=1 %s",self.instance,self.counts)
