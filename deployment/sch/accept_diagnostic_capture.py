"""One explicitly authorized real CAM01 shot through existing HTTPS / Control WSS.

Run root only as a supervisor for the non-root HTTPS client and read-only
Storage-owner verification. Never repeat an unconfirmed physical request.
"""
import asyncio
from contextlib import AsyncExitStack
import getpass
import json
import os
from pathlib import Path
import pwd
import ssl
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

HERE=Path(__file__).resolve().parent
REPO=HERE.parents[1]
sys.path.insert(0,str(HERE))
from common import CREDENTIALS, ENV, endpoint_env, properties, check, idle_network
from runtime import Endpoint

STATUS="/api/v1/development/capture/"


async def peer(origin,ca,pin):
    from websockets.asyncio.client import connect
    from accept_media_https import Client,SESSION
    from accept_capture_wss import Wire,state_sync,drain,heartbeat
    from accept_https import lease,required_record,require_peripheral_projection
    from app.protocol import CONTROL_SERVER_TYPES,STATE_SERVER_TYPES

    context=ssl.create_default_context(cafile=ca)
    client=Client(origin,context)
    async def open_wire(stack,who,channel):
        ws=await stack.enter_async_context(connect(origin.replace("https:","wss:")+"/ws/v1/"+channel,
            ssl=context,origin=origin,additional_headers={"Cookie":who.cookie()},
            open_timeout=4,close_timeout=1,proxy=None))
        return Wire(ws,STATE_SERVER_TYPES if channel=="state" else CONTROL_SERVER_TYPES)
    tasks=[]
    try:
        v=await asyncio.to_thread(client.json,SESSION+"/login",post={"pin":pin})
        check(v["role"]=="INSPECTOR","Inspector login not confirmed")
        async with AsyncExitStack() as stack:
            state=await open_wire(stack,client,"state")
            registry=(await asyncio.to_thread(client.json,"/api/v1/registry"))["payload"]
            check(registry["registry"]["registry_revision"]==9,"Unexpected Data Registry")
            frames=await state_sync(state,registry_groups=registry["groups"])
            require_peripheral_projection(frames)
            program=required_record(frames,"program","robot.program.status")
            check(program["source"]=="LIVE" and program["validity"]=="VALID" and
                  program["value"]["mode"]=="MAN" and program["value"]["program"]=="IDLE",
                  "Actual MAN/IDLE required")
            tasks.append(asyncio.create_task(drain(state)))
            control=await open_wire(stack,client,"control")
            await control.hello("control.hello")
            held=await control.exchange("control.bind",{"state_stream":state.stream},"control.snapshot")
            check(held["owned"] and held["owner_role"]=="INSPECTOR" and held["accepted"] and
                  not held["protection_active"] and not held["link_warning"],"Confirmed Inspector lease required")
            tasks.append(asyncio.create_task(heartbeat(control,lease(held))))
            # Negative authorization is checked only by a read; no second shot.
            observer=Client(origin,context)
            try:
                obs=await asyncio.to_thread(observer.json,SESSION+"/observe",post={})
                check(obs["role"]=="OBSERVER","Observer admission")
                dummy=f"{held['capture_clock']['sch_generation']}:{time.monotonic_ns()+4_000_000_000}:{uuid4()}"
                await asyncio.to_thread(observer.json,STATUS+dummy,status=403)
            finally:
                await asyncio.to_thread(observer.logout)
            # Same Pi monotonic domain in this target acceptance. An actual
            # browser in R04 uses its correlated server clock, not wall time.
            request=f"{held['capture_clock']['sch_generation']}:{time.monotonic_ns()+4_000_000_000}:{uuid4()}"
            command={"command_id":"camera.capture","request_id":request,**lease(held),
                     "camera_id":"CAM01","preset_id":"L09_DIAGNOSTIC","preset_revision":1}
            print("DIAGNOSTIC_CAPTURE_REQUEST",request,flush=True)
            sent=time.monotonic()
            receipt=await control.exchange("control.request",command,"control.receipt")
            check(receipt["request_id"]==request and receipt["namespace"]=="LIVE" and
                  receipt["state"] in ("QUEUED","DISPATCHED","PREPARING","EXECUTING","COMPLETED"),
                  "Capture admission not confirmed: "+str(receipt))
            # Bounded test-only status observation; no application polling,
            # automatic retransmission, repeated exposure or fresh Request ID.
            end=time.monotonic()+65
            while receipt["state"]!="COMPLETED":
                for task in tasks:
                    if task.done():
                        task.result()
                        raise RuntimeError("Acceptance stream ended")
                check(receipt["state"] in ("QUEUED","DISPATCHED","PREPARING","EXECUTING","UNCERTAIN"),
                      "Capture failed: "+str(receipt))
                check(time.monotonic()<end,"One-shot capture outcome unconfirmed; do NOT resubmit "+request)
                await asyncio.sleep(.5)
                receipt=await asyncio.to_thread(client.json,STATUS+request)
                check(receipt["request_id"]==request and receipt["namespace"]=="LIVE","Receipt identity")
            check(receipt.get("receipt") is not None,"Durable receipt missing")
            history=await asyncio.to_thread(client.json,STATUS+request)
            check(history==receipt,"Stable status-only receipt differs")
            print("DIAGNOSTIC_CAPTURE_SCH_RECEIPT",json.dumps(receipt),flush=True)
            print("DIAGNOSTIC_CAPTURE_DURATION_MS",round((time.monotonic()-sent)*1000,3),flush=True)
            end=time.monotonic()+5
            while time.monotonic()<end:
                sample=await asyncio.to_thread(client.json,"/api/v1/development/data/snapshot/vision")
                cam=next(r for r in sample["records"] if r["id"]=="camera.cam01.status")
                if (cam["source"]=="LIVE" and cam["validity"]=="VALID" and
                        cam["value"]["owns_device"] is True and cam["value"]["preview_state"]=="STREAMING"):
                    print("DIAGNOSTIC_CAMERA_PREVIEW_RESTORED",flush=True)
                    break
                await asyncio.sleep(.2)
            else:
                raise RuntimeError("Capture committed but actual preview restoration not confirmed")
            return receipt
    finally:
        for t in tasks:t.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
        await asyncio.to_thread(client.logout)


# Storage reader runs with its actual UID, not Web and not as root. The
# existing reader checks catalogue/path identity; bytes are hashed independently.
VERIFY=r"""
import hashlib,json,sys
sys.path[:0]=["/usr/local/libexec/yorik-core","/usr/local/libexec/yorik-core/generated"]
from storage.reader import MediaReader
from vision.capture_authority import capture_scope
view=json.load(sys.stdin)
receipt=view["receipt"];rid=view["request_id"]
r=MediaReader("/srv/yorik-data")
history=r.lookup_operation(rid,capture_scope(rid))
assert history["state"]=="COMMITTED" and history["operation_id"]==receipt["operation_id"]
h=history["receipt"]
assert all(h[k]==receipt[k] for k in ("operation_id","frame_id","original_media_id","metadata_media_id"))
assert h["members"]=={receipt["original_media_id"]:receipt["original_metadata_revision"],
                      receipt["metadata_media_id"]:receipt["sidecar_metadata_revision"]}
assert str(h["committed_ns"])==receipt["committed_realtime_ns"]
files=[]
sidecar=None
for name,ext in (("original_media_id","dng"),("metadata_media_id","json")):
    with r.open_media(receipt[name]) as opened:
        rec=opened.record
        assert rec.extension==ext and rec.frame_id==receipt["frame_id"] and rec.camera_id=="CAM01"
        digest=hashlib.sha256();offset=0;prefix=b""
        while offset<rec.expected_bytes:
            data=opened.read_at(offset)
            if not offset:prefix=data[:4]
            digest.update(data);offset+=len(data)
            if ext=="json":
                assert offset<=262144
                sidecar=(sidecar or b"")+data
        assert offset==rec.expected_bytes and digest.hexdigest()==rec.expected_sha256
        if ext=="dng":assert prefix in (b"II*\0",b"MM\0*") and offset>1000000
        files.append({"media_id":rec.media_id,"extension":ext,"bytes":offset,"sha256":digest.hexdigest()})
meta=json.loads(sidecar)
assert (meta["namespace"],meta["material_purpose"],meta["mission_id"],meta["request_id"])==("LIVE","TEST",None,rid)
assert meta["requested_profile"]["preset_id"]=="L09_DIAGNOSTIC" and meta["requested_profile"]["revision"]==1
assert meta["actual"]["af_focused"] is True
assert meta["original"]["bytes"]==files[0]["bytes"] and meta["original"]["sha256"]==files[0]["sha256"]
print(json.dumps({"result":"CAM01_DURABLE_DNG_JSON_PASS","request_id":rid,"files":files,
                  "material_purpose":"TEST","profile":"L09_DIAGNOSTIC@1"}))
"""


def main():
    check(os.getuid()==0 and len(sys.argv)==4 and sys.argv[3]=="--one-shot",
          "sudo accept_diagnostic_capture.py WEB_PYTHON GENERATED --one-shot")
    uid,gid=int(os.environ["SUDO_UID"]),int(os.environ["SUDO_GID"])
    check(uid>0,"Original developer required")
    idle_network()
    units=("yorik-sdh.service","yorik-system-monitor.service","yorik-sch.service","yorik-ssm.service",
           "yorik-robot-logic.service","yorik-web.service","yorik-vision.service","yorik-storage.service")
    before={u:properties(u,"MainPID","ActiveState") for u in units}
    check(all(v["ActiveState"]=="active" and int(v["MainPID"])>0 for v in before.values()),"Service not ready")
    origin=Endpoint.parse(endpoint_env(ENV.read_text())).origin
    pin=getpass.getpass("Inspector PIN: ")
    check(len(pin)==6 and pin.isascii() and pin.isdecimal(),"Invalid PIN format")
    with tempfile.TemporaryDirectory(prefix="yorik-capture-client-") as work:
        folder=Path(work);os.chown(folder,uid,gid)
        ca=folder/"ca.pem";ca.write_bytes((CREDENTIALS/"ca.pem").read_bytes());os.chown(ca,uid,gid);ca.chmod(0o600)
        env={"PATH":"/usr/bin:/bin","PYTHONPATH":":".join(map(str,(REPO,REPO/"web/backend",REPO/"web/tests",
             REPO/"tests",Path(sys.argv[2]).resolve(strict=True))))}
        try:
            result=subprocess.run([sys.argv[1],"-B",str(Path(__file__).resolve()),"--peer",origin,str(ca)],
                cwd=REPO,input=json.dumps(pin),text=True,check=False,timeout=100,
                user=uid,group=gid,extra_groups=[],env=env,stdout=subprocess.PIPE)
        except subprocess.TimeoutExpired as error:
            print((error.stdout or b"").decode(errors="replace"),flush=True)
            raise RuntimeError("One-shot outcome unconfirmed; do NOT resubmit") from error
        finally:
            del pin
        print(result.stdout,end="",flush=True)
        check(result.returncode==0,"One-shot peer failed; inspect any printed Request ID, do not repeat exposure")
        lines=[l for l in result.stdout.splitlines() if l.startswith("DIAGNOSTIC_CAPTURE_SCH_RECEIPT ")]
        check(len(lines)==1,"Exactly one SCH receipt required")
        view=json.loads(lines[0].split(" ",1)[1])
    storage=pwd.getpwnam("yorik-storage")
    verified=subprocess.run(["/usr/bin/python3","-I","-B","-c",VERIFY],input=json.dumps(view),
        text=True,check=True,timeout=20,user=storage.pw_uid,group=storage.pw_gid,extra_groups=[],
        cwd="/",env={"PATH":"/usr/bin:/bin","LC_ALL":"C"},stdout=subprocess.PIPE)
    print(verified.stdout,end="",flush=True)
    check(all(properties(u,"MainPID","ActiveState")==s for u,s in before.items()),
          "Service restarted during capture")
    idle_network()
    print("R03.C REAL DIAGNOSTIC CAPTURE PASS",flush=True)


if __name__=="__main__":
    if len(sys.argv)==4 and sys.argv[1]=="--peer":
        print(json.dumps(asyncio.run(asyncio.wait_for(peer(sys.argv[2],sys.argv[3],json.load(sys.stdin)),90))))
    else:
        main()
