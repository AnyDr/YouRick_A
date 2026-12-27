"""Isolated native SCH camera channel acceptance, no hardware or installed units.

Explicit injected restrictions and receipts exercise wire fences only; this
does not qualify SSM evidence acquisition, Storage durability or real capture.
"""
import argparse
from contextlib import ExitStack
from pathlib import Path
import shutil
import tempfile
import time

from accept_robot_logic_live import LivePeer, directory, launch, bound, until
from accept_sdh_authority import unused_ids
import accept_sch_ipc as sch
from libraries.ycl.transport import LocalSubscriber, SharedAccess

wire = sch.wire


def scenario(binary):
    with ExitStack() as stack:
        root = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="yr-sch-cap-", dir="/run")))
        stage = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="yr-cap-bin-", dir="/var/tmp")))
        root.chmod(0o755)
        stage.chmod(0o755)
        sc, wa, ca, ss, lc, vc = unused_ids(6)
        for name, gid in (("web", wa), ("admin", ca), ("safety", ss), ("logic", lc), ("vision", vc)):
            directory(root / name, sc, gid, 0o2750)
        directory(root / "private", sc, sc, 0o700)
        shutil.copyfile(binary, stage / "sch")
        (stage / "sch").chmod(0o755)
        aid = sch.uuid()
        child = launch(stack, stage / "sch",
                       ["--operational-camera", root, wa, ca, aid, ss, lc, vc], sc, sc)
        bound(child, [root / x for x in ("admin/lifecycle.sock", "web/cmd.sock",
                                         "safety/restrictions.sock", "logic/exec.sock", "vision/exec.sock",
                                         "vision/work.sock")])

        def peer(path, instance, gid):
            p = LivePeer(root / path, instance, sc, gid)
            stack.callback(p.close)
            p.health()
            return p

        admin = peer("admin/lifecycle.sock", aid, ca)
        a = admin.call("adapter_lifecycle", wire.AdapterLifecycle(action=wire.ADAPTER_ACTIVATE)).adapter_status
        l = admin.call("logic_lifecycle", wire.LogicLifecycle(action=wire.ADAPTER_ACTIVATE)).logic_status
        s = admin.call("safety_lifecycle", wire.SafetyLifecycle(action=wire.ADAPTER_ACTIVATE)).safety_status
        c = admin.call("capture_lifecycle", wire.CaptureLifecycle(action=wire.ADAPTER_ACTIVATE)).capture_status
        cmd, logic, safety, vision = (peer("web/cmd.sock", a.adapter_instance, wa),
            peer("logic/exec.sock", l.instance, lc), peer("safety/restrictions.sock", s.instance, ss),
            peer("vision/exec.sock", c.instance, vc))
        sub = LocalSubscriber(root / "vision/work.sock", access=SharedAccess(sc, vc))
        stack.callback(sub.close)
        ref = tuple(sch.uuid() for _ in range(4))
        cmd.register(ref, wire.INSPECTOR)
        cmd.event(wire.BIND, ref)
        held = cmd.event(wire.SYNCHRONIZE, ref)
        sch.check(held.logical_authority, "held")
        seq = 0
        active=wire.ConfigurationValue(preset_id="L09_FAST",preset_revision=1,revision=1,request_id="PROVISION")
        observed=vision.call("configuration_observe",wire.ConfigurationObservation(active=active))
        sch.check(observed.configuration_observation.active==active,"restored preset observed")

        def pulse(manual=True, evidence=True):
            nonlocal seq
            seq += 1
            cmd.event(wire.HEARTBEAT, ref, heartbeat_sequence=seq)
            p = logic.call("logic_pulse", wire.LogicPulse(sequence=seq, observed_monotonic_ns=time.monotonic_ns(),
                                                        diagnostic_manual_idle=manual,program_idle=True))
            sch.check(p.logic_receipt.sequence == seq, "logic pulse")
            now = time.monotonic_ns()
            p = safety.call("safety_restriction", wire.SafetyRestriction(sequence=seq, observed_monotonic_ns=now,
                cause=wire.SafetyRestriction.HARDWARE_UNQUALIFIED,
                diagnostic_capture_evidence_until_monotonic_ns=now+2_000_000_000 if evidence else 0))
            sch.check(p.safety_receipt.sequence == seq, "scoped SSM pulse")

        def submit(code="OK"):
            deadline = time.monotonic_ns()+4_000_000_000
            req = wire.Submit(request_id=sch.request_id(cmd.generation, deadline), command_id="camera.capture",
                registry_revision=sch.REGISTRY["registry_revision"], start_by_monotonic_ns=deadline,
                context=wire.Context(session_id=held.subject_session_id, lease_id=held.lease_id, epoch=held.generation),
                capture=wire.Capture(camera_id="CAM01", preset_id=active.preset_id, preset_revision=active.preset_revision))
            return cmd.result("submit", req, code)

        pulse(manual=False)
        submit("MODE_DENIED")
        pulse(evidence=False)
        submit("SSM_RESTRICTED")
        pulse()
        deadline=time.monotonic_ns()+3_000_000_000
        denied=cmd.exchange(cmd.request("submit",wire.Submit(
            request_id=sch.request_id(cmd.generation,deadline),command_id="system.power",
            registry_revision=sch.REGISTRY["registry_revision"],start_by_monotonic_ns=deadline,
            context=wire.Context(session_id=held.subject_session_id,lease_id=held.lease_id,epoch=held.generation),
            power=wire.PowerRequest(action=wire.REBOOT))))
        sch.check(denied.header.result!=sch.ycl_wire.OK and not (root/"private/power.fence").exists(),
                  "isolated camera launcher cannot dispatch power")
        denied_network=cmd.exchange(cmd.request("submit",wire.Submit(
            request_id=sch.request_id(cmd.generation,deadline:=time.monotonic_ns()+3_000_000_000),
            command_id="network.profile",registry_revision=sch.REGISTRY["registry_revision"],
            start_by_monotonic_ns=deadline,
            context=wire.Context(session_id=held.subject_session_id,lease_id=held.lease_id,epoch=held.generation),
            network=wire.NetworkMaintenanceRequest(action=wire.NetworkMaintenanceRequest.SWITCH,
                value="standalone",status_revision="isolated"))))
        sch.check(denied_network.header.result!=sch.ycl_wire.OK and not (root/"private/network.fence").exists(),
                  "isolated camera launcher cannot dispatch network maintenance")
        choice=wire.Submit(request_id=sch.request_id(cmd.generation,deadline:=time.monotonic_ns()+3_000_000_000),
            command_id="vision.preset.select",registry_revision=sch.REGISTRY["registry_revision"],
            start_by_monotonic_ns=deadline,
            context=wire.Context(session_id=held.subject_session_id,lease_id=held.lease_id,epoch=held.generation),
            configuration=wire.ConfigurationSelection(preset_id="L05_AUTO",preset_revision=1,expected_revision=1))
        selected=cmd.result("submit",choice)
        sch.check(selected.operation.HasField("configuration") and not selected.operation.operational_capture,
                  "separate configuration domain")
        submit("CONFIGURATION_PENDING")
        op=vision.result("claim",wire.Claim()).operation
        identity=wire.OperationRef(request_id=op.request_id,operation_id=op.operation_id)
        bad=logic.exchange(logic.request("configuration_begin",identity))
        sch.check(bad.header.result!=sch.ycl_wire.OK,"configuration capability fence")
        vision.result("capture_prepare",identity,"EXECUTOR_FENCE")
        permit=vision.result("configuration_begin",identity)
        sch.check(permit.configuration_permit_until_monotonic_ns and
                  not permit.capture_prepare_until_monotonic_ns and not permit.capture_exposure_until_monotonic_ns,
                  "configuration permit only")
        vision.result("configuration_begin",identity,"BEGIN_DENIED")
        active=wire.ConfigurationValue(preset_id="L05_AUTO",preset_revision=1,revision=2,request_id=op.request_id)
        done=vision.result("configuration_report",wire.ConfigurationReport(operation=identity,
            disposition=wire.CONFIGURATION_APPLIED,active=active,reason="CONFIGURATION_COMMITTED"))
        sch.check(done.operation.state==wire.COMPLETED and done.operation.configuration_result==active,
                  "correlated configuration readback")
        sch.check(cmd.lookup(op.request_id).configuration_result==active,"operator result")
        print("SCH_CONFIGURATION_ISOLATED_WIRE_PASS hardware_commands=false synthetic_readback=true")
        accepted = submit()
        def wake():
            data = sub.receive(50)
            if data is None:
                return False
            msg = wire.CaptureNotice.FromString(data)
            return (msg.sch_generation == admin.generation and msg.instance == c.instance and
                    msg.active and msg.work_pending and msg.evidence_current)
        until(wake, 1.5)
        pulse()
        claim = vision.result("claim", wire.Claim())
        op = claim.operation
        sch.check(op.operation_id == accepted.operation.operation_id and op.operational_capture, "target claim")
        identity = wire.OperationRef(request_id=op.request_id, operation_id=op.operation_id)
        sch.check(not logic.result("claim", wire.Claim(), "NO_WORK").HasField("operation"), "distinct resource")
        for p in (cmd, logic):
            bad = p.exchange(p.request("capture_prepare", identity))
            sch.check(bad.header.result != sch.ycl_wire.OK, "wrong channel denied")
        storage = sch.uuid()
        begin = wire.OperationRef(request_id=op.request_id, operation_id=op.operation_id, storage_operation_id=storage)
        vision.result("begin", begin, "BEGIN_DENIED")
        prepared = vision.result("capture_prepare", identity)
        sch.check(prepared.capture_prepare_until_monotonic_ns and
                  not prepared.capture_exposure_until_monotonic_ns, "preparation only")
        vision.result("capture_prepare", identity, "PREPARE_DENIED")
        pulse()
        exposure = vision.result("begin", begin)
        sch.check(exposure.capture_exposure_until_monotonic_ns and
                  not exposure.capture_prepare_until_monotonic_ns, "one exposure permit")
        vision.result("begin", begin, "BEGIN_DENIED")
        vision.result("capture_report", wire.CaptureReport(operation=begin, disposition=wire.STORAGE_COMMITTED,
                      reason="STORAGE_COMMITTED"), "INVALID_STORAGE_RECEIPT")
        # No files or actual image: only a structurally valid synthetic wire
        # receipt injected into this disposable test, never production evidence.
        receipt = wire.StorageReceipt(operation_id=storage, frame_id=sch.uuid(), original_media_id=sch.uuid(),
            metadata_media_id=sch.uuid(), original_metadata_revision=1, sidecar_metadata_revision=1,
            committed_realtime_ns=time.time_ns())
        report = wire.CaptureReport(operation=begin, disposition=wire.STORAGE_COMMITTED,
                                   reason="STORAGE_COMMITTED", receipt=receipt)
        c0 = admin.call("capture_lifecycle", wire.CaptureLifecycle(
            action=wire.ADAPTER_RETIRE, expected_instance=c.instance)).capture_status
        c1 = admin.call("capture_lifecycle", wire.CaptureLifecycle(
            action=wire.ADAPTER_ACTIVATE, expected_instance=c0.instance)).capture_status
        new = peer("vision/exec.sock", c1.instance, vc)
        obs=new.call("configuration_observe",wire.ConfigurationObservation(active=active))
        sch.check(obs.configuration_observation.active==active,"restored active identity")
        bad = vision.exchange(vision.request("capture_report", report))
        sch.check(bad.error_code == "INSTANCE_FENCE", "retired grant denied")
        rec = new.result("claim", wire.Claim(), "RECONCILE")
        sch.check(rec.operation.capture_retired and not rec.capture_exposure_until_monotonic_ns, "read-only recovery")
        report.reconcile = True
        result = new.result("capture_report", report)
        sch.check(result.operation.state == wire.COMPLETED and result.operation.storage_receipt == receipt,
                  "exact receipt recovery")
        sch.check(cmd.lookup(op.request_id).state == wire.COMPLETED, "command result visible")
        print("SCH_CAPTURE_ISOLATED_WIRE_FENCES_PASS hardware_commands=false synthetic_receipt=true")


if __name__ == "__main__":
    import os
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sch", required=True, type=lambda p: Path(p).resolve(strict=True))
    args = parser.parse_args()
    if os.getuid() != 0:
        raise SystemExit("root isolated supervisor required")
    scenario(args.sch)
