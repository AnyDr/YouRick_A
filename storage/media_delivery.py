"""Diagnostic JPEG read plane. No archive mutation, YCL image payload or Web file paths.

One independent Storage-owned render lane and one read-only cached descriptor.
SOCK_SEQPACKET carries a bounded Media ID and correlated metadata/SCM_RIGHTS,
not the original or image bytes. The browser receives JPEG through existing HTTPS.
"""
from array import array
from contextlib import contextmanager
import errno
import fcntl
import hashlib
import json
import os
import re
from pathlib import Path
import socket
import stat
import struct
import tempfile
from threading import Event, Thread

from libraries.ycl.transport import SharedAccess, _shared_path
from storage.reader import MediaReadError
from vision.capture_authority import uuid4_id, capture_scope

MAX_JPEG = 32 * 1024**2
NATIVE_SIZE = (4608, 2592)
RECIPE_ID = "L09_DIAGNOSTIC_VIEW_AHD_JPEG95@1"
PACKET_LIMIT = 1024
READ_TIMEOUT = 100
LIST_PACKET_LIMIT = 8192
_LIST_CURSOR = re.compile(r"([1-9][0-9]{0,18}):([0-9a-f-]{36})")

def _list_cursor(value):
    if value == "": return None
    match = _LIST_CURSOR.fullmatch(value)
    if not match or not uuid4_id(match[2]) or int(match[1]) >= 1 << 63:
        raise ValueError("invalid archive cursor")
    return int(match[1]), match[2]



def _peer_uid(sock):
    return struct.unpack("3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[1]


def _snapshot(reader, record, target):
    digest = hashlib.sha256()
    with reader.open_media(record.media_id) as opened, target.open("xb") as out:
        if opened.record != record:
            raise ValueError("media identity changed")
        for offset in range(0, record.expected_bytes, 256*1024):
            chunk = opened.read_at(offset, min(256*1024, record.expected_bytes-offset))
            digest.update(chunk)
            out.write(chunk)
    if digest.hexdigest() != record.expected_sha256:
        raise ValueError("source hash mismatch")


def _sources(reader, media_id):
    original = reader.get_media(media_id)
    c = original.capture_context
    if (original.kind != "WORKING" or original.extension != "dng" or original.camera_id != "CAM01"
            or not isinstance(c, dict) or c.get("namespace") != "LIVE"
            or c.get("material_purpose") != "TEST" or c.get("mission_id") is not None
            or c.get("original_media_id") != media_id or not uuid4_id(c.get("metadata_media_id"))
            or original.expected_bytes > 64*1024**2):
        raise MediaReadError("NOT_FOUND")
    meta = reader.get_media(c["metadata_media_id"])
    if (meta.kind != "WORKING" or meta.extension != "json" or meta.camera_id != original.camera_id
            or meta.frame_id != original.frame_id or meta.operation_id != original.operation_id
            or meta.capture_context != c or meta.expected_bytes > 64*1024
            or c["original"] != {"extension":"dng","bytes":original.expected_bytes,"sha256":original.expected_sha256}):
        raise MediaReadError("NOT_FOUND")
    receipt=reader.lookup_operation(c["request_id"],capture_scope(c["request_id"]))
    if (receipt["state"]!="COMMITTED" or receipt["receipt"]["original_media_id"]!=media_id
            or receipt["receipt"]["metadata_media_id"]!=meta.media_id
            or receipt["receipt"]["operation_id"]!=original.operation_id
            or receipt["receipt"]["frame_id"]!=original.frame_id):
        raise MediaReadError("NOT_FOUND")
    return original, meta


def render(reader, original, meta, stop):
    """Reuse qualified LibRaw/IM7 decode; diagnostic viewing recipe, not archival processing."""
    from vision import image_processing as engine
    with tempfile.TemporaryDirectory(prefix="yorik-diagnostic-view-") as directory:
        work=Path(directory)
        _snapshot(reader, original, work/"input.dng")
        _snapshot(reader, meta, work/"metadata.json")
        data=json.loads((work/"metadata.json").read_bytes())
        if data != original.capture_context:
            raise ValueError("sidecar/source context mismatch")
        size, wb=engine._context(data, namespace="LIVE")
        if size!=NATIVE_SIZE:
            raise ValueError("unexpected native geometry")
        engine._run(engine._raw_args(wb),work,stop=stop)
        # Reuse the native decode and actual observed colour gains; no
        # thumbnail or synthetic preview. No archive-format decision here.
        engine._read_file(work/"decoded.tiff",engine.OUTPUT_LIMIT)
        engine._run([engine.MAGICK,*engine.LIMITS,"TIFF:decoded.tiff","-colorspace","sRGB",
                     "-depth","8","-sampling-factor","4:4:4","-quality","95","JPEG:view.jpg"],work,stop=stop)
        actual=engine._run([engine.MAGICK,*engine.LIMITS,"JPEG:view.jpg","-format","%w|%h","info:"],work,stop=stop)
        if actual!="4608|2592":
            raise ValueError("JPEG native geometry mismatch")
        digest,count=engine._read_file(work/"view.jpg",MAX_JPEG)
        fd=os.open(work/"view.jpg",os.O_RDONLY|os.O_NOFOLLOW)
        try:
            if os.fstat(fd).st_size!=count or os.pread(fd,2,0)!=b"\xff\xd8" or os.pread(fd,2,count-2)!=b"\xff\xd9":
                raise ValueError("invalid rendered JPEG")
            return fd, {"media_id":original.media_id,"source_sha256":original.expected_sha256,
                        "metadata_sha256":meta.expected_sha256,"recipe":RECIPE_ID,
                        "bytes":count,"sha256":digest,"width":size[0],"height":size[1]}
        except BaseException:
            os.close(fd)
            raise


class MediaPlane:
    def __init__(self, path, access, web_uid, root, stop, volume_check, *, renderer=render):
        self.path=Path(path);self.access=access;self.web_uid=web_uid;self.root=root
        self.stop=stop;self.volume_check=volume_check;self.renderer=renderer
        self.close_event=Event();self.ready=Event();self.error=None;self.thread=None

    def _serve(self):
        from storage.reader import MediaReader
        fd=None; key=None; record=None; listener=None; identity=None; lock=None
        try:
            _shared_path(self.path,self.access,allow_absent=True)
            if os.getuid()!=self.access.owner:
                raise ValueError("Storage owner required")
            lock=os.open(self.path.with_name("media.lock"), os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
            info=os.fstat(lock)
            if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or stat.S_IMODE(info.st_mode)!=0o600:
                raise ValueError("invalid media lock")
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            if self.path.exists():
                old=self.path.lstat()
                with socket.socket(socket.AF_UNIX,socket.SOCK_SEQPACKET) as probe:
                    probe.settimeout(.2)
                    try:
                        probe.connect(str(self.path))
                    except OSError as e:
                        if e.errno!=errno.ECONNREFUSED: raise
                    else: raise ValueError("media endpoint active")
                if self.path.lstat()!=old: raise ValueError("media endpoint changed")
                self.path.unlink()
            listener=socket.socket(socket.AF_UNIX,socket.SOCK_SEQPACKET)
            listener.bind(str(self.path))
            os.chmod(self.path,0o660); _shared_path(self.path,self.access)
            node=self.path.lstat();identity=(node.st_dev,node.st_ino)
            listener.listen(1);listener.settimeout(.2);self.ready.set()
            while not self.stop.is_set() and not self.close_event.is_set():
                try: conn,_=listener.accept()
                except TimeoutError: continue
                with conn:
                    conn.settimeout(1)
                    try:
                        if _peer_uid(conn)!=self.web_uid: continue
                        request=conn.recv(PACKET_LIMIT+1).decode("ascii")
                        self.volume_check()
                        reader=MediaReader(self.root)
                        if request.startswith("list:"):
                            page=reader.diagnostic_page(_list_cursor(request[5:]))
                            reply=json.dumps(page,separators=(",",":")).encode()
                            if len(reply)>LIST_PACKET_LIMIT: raise ValueError("archive page exceeds bound")
                            conn.sendall(reply)
                            continue
                        if not uuid4_id(request): raise ValueError("invalid Media ID")
                        a,b=_sources(reader,request)
                        new_key=(a.media_id,a.expected_sha256,b.expected_sha256,RECIPE_ID)
                        if key!=new_key:
                            new_fd,new_record=self.renderer(reader,a,b,self.stop)
                            if fd is not None: os.close(fd)
                            fd,record,key=new_fd,new_record,new_key
                        if self.stop.is_set(): continue
                        conn.sendmsg([json.dumps(record,separators=(",",":")).encode()],
                                     [(socket.SOL_SOCKET,socket.SCM_RIGHTS,array("i",[fd]))])
                    except (OSError,ValueError,RuntimeError,KeyError,TypeError) as e:
                        # No archive mutation; one request fails locally. No paths or native tool output to Web.
                        print("DIAGNOSTIC_VIEW_UNAVAILABLE",type(e).__name__,str(e)[:160],flush=True)
                        try: conn.send(b'{"error":"UNAVAILABLE"}')
                        except OSError: pass
        except Exception as e:
            self.error=e
        finally:
            self.ready.set()
            if listener is not None: listener.close()
            if fd is not None: os.close(fd)
            if identity is not None:
                try:
                    n=self.path.lstat()
                    if (n.st_dev,n.st_ino)==identity: self.path.unlink()
                except FileNotFoundError: pass
            if lock is not None: os.close(lock)

    def __enter__(self):
        self.thread=Thread(target=self._serve,name="storage-diagnostic-view",daemon=True)
        self.thread.start()
        if not self.ready.wait(3) or self.error is not None:
            self.close_event.set()
            raise RuntimeError("media endpoint setup failed") from self.error
        return self

    def __exit__(self,*_):
        self.close_event.set()
        self.stop.set()
        self.thread.join(3)
        if self.thread.is_alive():
            raise RuntimeError("media worker did not stop")


@contextmanager
def open_view(path, access, media_id):
    """Web receives only a pinned diagnostic JPEG descriptor, never a path."""
    fds=[]
    try:
        if not uuid4_id(media_id): raise ValueError("invalid Media ID")
        _shared_path(Path(path),access)
        with socket.socket(socket.AF_UNIX,socket.SOCK_SEQPACKET) as sock:
            sock.settimeout(READ_TIMEOUT)
            sock.connect(str(path))
            if _peer_uid(sock)!=access.owner: raise ValueError("Storage peer UID mismatch")
            sock.sendall(media_id.encode("ascii"))
            width=array("i").itemsize
            data,anc,flags,_=sock.recvmsg(PACKET_LIMIT,socket.CMSG_SPACE(width),socket.MSG_CMSG_CLOEXEC)
            for level,kind,payload in anc:
                if level==socket.SOL_SOCKET and kind==socket.SCM_RIGHTS:
                    received=array("i");received.frombytes(payload[:len(payload)//width*width]);fds.extend(received)
            result=json.loads(data)
            if (flags & (socket.MSG_TRUNC|socket.MSG_CTRUNC) or len(fds)!=1 or result.get("media_id")!=media_id
                    or result.get("recipe")!=RECIPE_ID or (result.get("width"),result.get("height"))!=NATIVE_SIZE
                    or type(result.get("bytes"))!=int or not 0<result["bytes"]<=MAX_JPEG
                    or any(not isinstance(result.get(k),str) or not re.fullmatch(r"[a-f0-9]{64}",result[k])
                           for k in ("sha256","source_sha256","metadata_sha256"))):
                raise ValueError("invalid diagnostic view reply")
            fd=fds[0];info=os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_size!=result["bytes"]
                    or fcntl.fcntl(fd,fcntl.F_GETFL)&os.O_ACCMODE!=os.O_RDONLY):
                raise ValueError("unexpected view descriptor")
            yield fd,result
    finally:
        for fd in fds: os.close(fd)

def list_diagnostic(path, access, cursor=""):
    """Same Storage-owned, peer-authenticated plane; no file descriptor or path."""
    _list_cursor(cursor)
    _shared_path(Path(path),access)
    with socket.socket(socket.AF_UNIX,socket.SOCK_SEQPACKET) as sock:
        sock.settimeout(READ_TIMEOUT)
        sock.connect(str(path))
        if _peer_uid(sock)!=access.owner: raise ValueError("Storage peer UID mismatch")
        sock.sendall(("list:"+cursor).encode("ascii"))
        data,anc,flags,_=sock.recvmsg(LIST_PACKET_LIMIT,0)
        if anc or flags & (socket.MSG_TRUNC|socket.MSG_CTRUNC):
            raise ValueError("invalid archive page")
        result=json.loads(data)
        if not isinstance(result,dict) or set(result)!={"items","next_cursor"}:
            raise ValueError("invalid archive page")
        items=result["items"]
        if not isinstance(items,list) or len(items)>16:
            raise ValueError("invalid archive page")
        for item in items:
            if (not isinstance(item,dict) or set(item)!={"media_id","frame_id","camera_id","date","committed_ns","bytes","availability"}
                    or not uuid4_id(item["media_id"]) or not uuid4_id(item["frame_id"])
                    or item["camera_id"] not in ("CAM01","CAM02","CAM03","CAM04","CAM05")
                    or not isinstance(item["date"],str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",item["date"])
                    or not isinstance(item["committed_ns"],str) or _list_cursor(item["committed_ns"]+":"+item["media_id"]) is None
                    or type(item["bytes"]) is not int or item["bytes"]<=0
                    or item["availability"] not in ("VERIFIED","MISSING","CORRUPT","IO_ERROR","UNVERIFIED")):
                raise ValueError("invalid archive item")
        if result["next_cursor"] is not None:
            if not items or result["next_cursor"]!=items[-1]["committed_ns"]+":"+items[-1]["media_id"]:
                raise ValueError("invalid archive cursor")
        return result
