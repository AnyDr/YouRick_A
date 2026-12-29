"""Actual Web projections for the JS regression; no JSON fixture translation.
Wire enum stub is used only when generated Protobuf is absent in frontend-only
testing. On Pi the operational acceptance supplies actual native wire payloads.
"""
import json
import sys
import time
from datetime import datetime
from types import SimpleNamespace
from uuid import uuid4

from app.sessions.native_ownership import NativeOwnership
from app.sessions.permissions import registry_view, snapshot_view, Role
from app.gateways.data_gateway import DataGateway
from test_sdh_consumer import Source, frame, BASE


def control_payloads():
    states = ("FREE", "HELD", "INHIBITED", "TRANSFER_PENDING", "RESERVED")
    roles = ("NONE", "INSPECTOR", "DEVELOPER", "OBSERVER")
    try:
        import sch_command_v1_pb2 as wire
    except ModuleNotFoundError as e:
        if e.name != "sch_command_v1_pb2":
            raise
        # Frontend-only regression has no generated wire/client dependencies.
        # This fixture represents absence of a Power operation, never a receipt.
        def absent_operation(field):
            if field != "power_operation":
                raise ValueError(field)
            return False
        def unexpected_power(_):
            raise AssertionError("No Power operation was supplied")
        sys.modules["libraries.sch.client"] = SimpleNamespace(power_public=unexpected_power)
        wire = SimpleNamespace(OwnershipSnapshot=lambda **fields: SimpleNamespace(
                                   **fields, HasField=absent_operation),
                               OwnershipState=SimpleNamespace(Name=lambda x: states[x]),
                               TerminalRole=SimpleNamespace(Name=lambda x: roles[x]),
                               **{k: i for i, k in enumerate(states)},
                               **{k: i for i, k in enumerate(roles)})
        sys.modules["sch_command_v1_pb2"] = wire
    ids = {role: str(uuid4()) for role in roles[1:]}
    controls = []
    for state, subject in (("FREE","NONE"), ("HELD","INSPECTOR"), ("HELD","DEVELOPER"),
                           ("RESERVED","DEVELOPER"), ("TRANSFER_PENDING","DEVELOPER"),
                           ("INHIBITED","NONE")):
        v = wire.OwnershipSnapshot(state=getattr(wire,state), generation=str(uuid4()),
                            lease_id=str(uuid4()) if state=="HELD" else "",
                            subject_session_id=ids.get(subject,""),
                            subject_role=getattr(wire,subject) if subject!="NONE" else 0,
                            link_warning=False, reason="INITIAL", protection_active=False,
                            deadline_monotonic_ns=time.monotonic_ns()+179_000_000_000,
                            power_available=False, power_block_reason="POWER_UNAVAILABLE")
        for role in ("INSPECTOR","DEVELOPER"):
            controls.append(NativeOwnership.public(v, SimpleNamespace(session_id=ids[role]), True))
    return controls


def state_payloads():
    source = Source()
    g = DataGateway(sdh_consumer=source,
        clock=lambda:source.now, wall_clock=lambda:datetime.fromisoformat(BASE))
    records = []
    for role in Role:
        source.frame,source.available = None,False
        initial = []
        source.frame, source.available = frame(empty=True),True
        empty = [snapshot_view(g.snapshot(group),role) for group in ("computing","identity","safety","storage","storage_capacity","network","network_profile")]
        source.frame = frame(version=2)
        partial = [snapshot_view(g.snapshot(group),role) for group in ("computing","network","network_profile")]
        source.available = False
        lost = [snapshot_view(g.snapshot(group),role) for group in ("computing","network","network_profile")]
        records.append(dict(registry=registry_view(g.registry_payload(),role),
                            snapshots=initial+empty+partial+lost))
    return records


if __name__ == "__main__":
    print(json.dumps(dict(controls=control_payloads(),states=state_payloads())))
