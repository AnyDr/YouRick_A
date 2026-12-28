"""Root-only operational Logger inspection; no append or state mutation."""
import argparse
import grp
import json
import os
from pathlib import Path
import pwd
import sys
from uuid import uuid4

INSTALL = Path("/usr/local/libexec/yorik-logger")


def main():
    if os.getresuid() != (0, 0, 0) or Path(__file__).resolve() != INSTALL / "read_ledger.py":
        raise SystemExit("installed root-only Logger inspection required")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--event-id")
    args = parser.parse_args()
    sys.path[:0] = [str(INSTALL), str(INSTALL / "generated")]
    import logger_event_v1_pb2 as w
    import ycl_transport_v1_pb2 as ycl
    from libraries.ycl.transport import LocalDealer, SharedAccess
    from logger.protocol import make_request, validate_reply
    owner = pwd.getpwnam("yorik-logger").pw_uid
    group = grp.getgrnam("yorik-logger-read").gr_gid
    instance = str(uuid4())

    def rpc(payload, generation=None):
        req = make_request(instance, payload, generation, 1000)
        with LocalDealer(Path("/run/yorik-logger/read/read.sock"), hwm=1,
                         access=SharedAccess(owner, group)) as dealer:
            reply = validate_reply(dealer.exchange(req.SerializeToString(), 1000), req)
        if reply.header.result != ycl.OK:
            raise RuntimeError("Logger response not OK")
        return reply

    def record(r):
        e = r.event
        if e.namespace != w.LIVE:
            raise RuntimeError("non-LIVE record on operational read endpoint")
        return {"event_id": e.event_id, "sequence": r.receipt.sequence, "sha256": r.receipt.sha256,
                "source": w.Source.Name(e.source), "instance": e.producer_instance,
                "namespace": w.Namespace.Name(e.namespace), "severity": w.Severity.Name(e.severity),
                "phase": w.Phase.Name(e.phase), "code": e.code, "reason": e.reason_code}

    status = rpc(w.StatusRequest())
    s = status.status
    generation = status.header.worker_generation
    if not s.available or (s.normal_limit, s.critical_limit, s.max_db_bytes) != (20000, 5000, 819462144):
        raise RuntimeError("operational Logger status unavailable or incorrect quotas")
    out = {"generation": generation,
           "status": {key: getattr(s, key) for key in ("available", "normal_count", "critical_count",
                         "normal_limit", "critical_limit", "max_db_bytes", "rejected_capacity",
                         "rejected_conflict", "uncertain_writes")}}
    if args.event_id:
        r = rpc(w.LookupRequest(event_id=args.event_id), generation).lookup
        if r.state != w.FOUND:
            raise RuntimeError("receipt not available")
        out["records"] = [record(r.record)]
    else:
        page = rpc(w.PageRequest(limit=16), generation).page
        if not page.available:
            raise RuntimeError("Logger page unavailable")
        out["records"] = [record(r) for r in page.records]
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
