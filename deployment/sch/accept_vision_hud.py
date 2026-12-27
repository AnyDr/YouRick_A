"""Read-only R04 hardware probe using the exact Web kernel identity.

Render an already committed DNG, verify full JPEG decode and read-only
preview. No PIN, no capture, no catalogue mutation; browser acceptance
remains the owner's single Photo action.
"""
import grp
import json
import os
import pwd
import subprocess
import sys

MEDIA_ID="b85328f5-ea1f-4fea-80a1-192f62b8a029"
SOURCE_SHA="f8d65f8b79c9343d9cf2134db1ac05ef6140d7dbc11fd81875f25de14fd9e34a"
WEB= "/usr/local/libexec/yorik-sch"

CODE=r'''
import hashlib,io,json,os,sys,time
from pathlib import Path
from PIL import Image
sys.path[:0]=[sys.argv[1],sys.argv[1]+"/generated",sys.argv[1]+"/deps"]
from libraries.ycl.transport import SharedAccess
from vision.preview_protocol import PreviewClient
from storage.media_delivery import open_view
import vision_worker_v1_pb2 as wire
import ycl_transport_v1_pb2 as ycl

client=PreviewClient("/run/yorik-vision/preview/preview.sock",access=SharedAccess(int(sys.argv[2]),int(sys.argv[3])))
try:
    generation=client.discover().header.worker_generation
    old=None;frames=0;limit=time.monotonic()+8
    while frames<2 and time.monotonic()<limit:
        reply=client.latest(expected_generation=generation,known=old)
        if reply.header.result!=ycl.OK: raise RuntimeError("preview read rejected")
        observation=reply.observation
        if observation.availability==wire.PREVIEW_FRAME:
            with Image.open(io.BytesIO(observation.jpeg)) as image:
                assert image.size==(640,360)
                image.load()
            old=(observation.generation,observation.sequence);frames+=1
        time.sleep(.15)
    assert frames==2,"two decoded LIVE preview frames required"
finally:
    client.close()
print("R04_WEB_READ_ONLY_PREVIEW_PASS",flush=True)
with open_view("/run/yorik-storage/media/media.sock",SharedAccess(int(sys.argv[4]),int(sys.argv[5])),sys.argv[6]) as (fd,view):
    assert view["source_sha256"]==sys.argv[7],"original changed"
    data=os.pread(fd,view["bytes"],0)
    assert len(data)==view["bytes"] and hashlib.sha256(data).hexdigest()==view["sha256"]
    with Image.open(io.BytesIO(data)) as image:
        assert image.format=="JPEG" and image.size==(4608,2592)
        image.load()
    print("R04_WEB_NATIVE_JPEG_PASS",json.dumps(view),flush=True)
'''


def main():
    if os.getuid()!=0: raise RuntimeError("Run using sudo")
    web=pwd.getpwnam("yorik-web")
    uid=lambda name: pwd.getpwnam(name).pw_uid
    gid=lambda name: grp.getgrnam(name).gr_gid
    groups=[gid(x) for x in ("yorik-sdh-read","yorik-vision-preview","yorik-storage-media")]
    subprocess.run(["/usr/bin/python3","-I","-B","-c",CODE,WEB,str(uid("yorik-vision")),str(groups[1]),
                    str(uid("yorik-storage")),str(groups[2]),MEDIA_ID,SOURCE_SHA],
                   user=web.pw_uid,group=web.pw_gid,extra_groups=groups,check=True,timeout=125,
                   cwd="/",env={"PATH":"/usr/bin:/bin","HOME":"/nonexistent"})
    print("R04_READ_ONLY_HARDWARE_PASS; browser Photo acceptance remains",flush=True)


if __name__=="__main__": main()
