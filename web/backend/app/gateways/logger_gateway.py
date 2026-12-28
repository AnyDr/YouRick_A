"""Bounded read-only LIVE Logger consumer. No direct database access."""
import asyncio
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4


class LoggerUnavailable(RuntimeError):
    pass


def parse_cursor(value):
    if value is None:
        return None
    if not value.isascii() or not value.isdecimal() or len(value) > 19:
        raise ValueError("invalid cursor")
    number = int(value)
    if not 1 <= number <= (1 << 63) - 1 or str(number) != value:
        raise ValueError("invalid cursor")
    return number


class LoggerGateway:
    def __init__(self, owner=None, group=None):
        self.owner, self.group = owner, group
        self._task = None

    def _read(self, cursor, developer):
        # Optional capability: import only on demand; missing Logger must
        # never prevent session, State, Control or media startup.
        import logger_event_v1_pb2 as w
        import ycl_transport_v1_pb2 as ycl
        from libraries.ycl.transport import LocalDealer, SharedAccess
        from logger.protocol import make_request, validate_reply, event_from_wire

        instance = str(uuid4())

        def rpc(payload, generation=None):
            req = make_request(instance, payload, generation, 700)
            with LocalDealer(Path("/run/yorik-logger/read/read.sock"), hwm=1,
                             access=SharedAccess(self.owner, self.group)) as peer:
                reply = validate_reply(peer.exchange(req.SerializeToString(), 700), req)
            if reply.header.result != ycl.OK:
                raise LoggerUnavailable("read rejected")
            return reply

        status = rpc(w.StatusRequest())
        s = status.status
        if not s.available or (s.normal_limit, s.critical_limit, s.max_db_bytes) != (20000, 5000, 819462144):
            raise LoggerUnavailable("Logger status unavailable")
        generation = status.header.worker_generation
        request = w.PageRequest(limit=16)
        if cursor is not None:
            request.before_sequence = cursor
        page = rpc(request, generation).page
        if not page.available:
            raise LoggerUnavailable("Logger page unavailable")
        rows = []
        for r in page.records:
            event = event_from_wire(r.event)
            if event.namespace != "LIVE":
                raise LoggerUnavailable("wrong namespace")
            row = asdict(event)
            # Decimal strings preserve protobuf uint64 precision in JS.
            row["sequence"] = str(r.receipt.sequence)
            row["observed_monotonic_ns"] = str(event.observed_monotonic_ns)
            row["observed_utc_ns"] = str(event.observed_utc_ns) if event.observed_utc_ns is not None else None
            row.pop("namespace")
            if developer:
                row["sha256"] = r.receipt.sha256
            else:
                for key in ("producer_instance", "boot_id", "request_id", "operation_id", "condition_id"):
                    row.pop(key)
            rows.append(row)
        return {"generation": generation, "records": rows,
                "next_before_sequence": str(page.next_before_sequence) if page.HasField("next_before_sequence") else None,
                "status": {key: getattr(s, key) for key in (
                    "normal_count", "critical_count", "normal_limit", "critical_limit",
                    "rejected_capacity", "rejected_conflict", "uncertain_writes")}}

    async def page(self, cursor, developer):
        if not self.owner or not self.group or self._task is not None and not self._task.done():
            raise LoggerUnavailable("Logger unavailable or busy")
        # Exactly one bounded worker at a time, even on HTTP cancellation.
        self._task = asyncio.create_task(asyncio.to_thread(self._read, cursor, developer))
        self._task.add_done_callback(lambda task: None if task.cancelled() else task.exception())
        try:
            return await asyncio.shield(self._task)
        except Exception as exc:
            raise LoggerUnavailable("Logger read unavailable") from exc
