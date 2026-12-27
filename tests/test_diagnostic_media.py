"""Diagnostic-only media scope and FD contract, with no camera or archive mutation."""
import hashlib
import os
from pathlib import Path
import tempfile
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

from libraries.ycl.transport import SharedAccess
from storage import media_delivery as media
from storage.reader import MediaReadError


class DiagnosticMediaTests(unittest.TestCase):
    def records(self):
        aid,bid,operation,frame=[str(uuid4()) for _ in range(4)]
        request=f"{uuid4()}:123456789:{uuid4()}"
        sha=hashlib.sha256(b"original").hexdigest()
        context={"namespace":"LIVE","material_purpose":"TEST","mission_id":None,
                 "original_media_id":aid,"metadata_media_id":bid,"request_id":request,
                 "original":{"extension":"dng","bytes":8,"sha256":sha}}
        a=SimpleNamespace(kind="WORKING",extension="dng",camera_id="CAM01",media_id=aid,
                          expected_bytes=8,expected_sha256=sha,operation_id=operation,
                          frame_id=frame,capture_context=context)
        b=SimpleNamespace(**{**vars(a),"extension":"json","media_id":bid,"expected_bytes":64,
                             "expected_sha256":hashlib.sha256(b"sidecar").hexdigest()})
        receipt={"original_media_id":aid,"metadata_media_id":bid,"frame_id":frame,"operation_id":operation}
        reader=SimpleNamespace(get_media={aid:a,bid:b}.__getitem__,
                               lookup_operation=lambda rid,scope:{"state":"COMMITTED","receipt":receipt})
        return a,b,reader,receipt

    def test_exact_live_diagnostic_receipt(self):
        a,b,reader,receipt=self.records()
        self.assertEqual(media._sources(reader,a.media_id),(a,b))
        a.capture_context["namespace"]="BENCH"
        with self.assertRaises(MediaReadError): media._sources(reader,a.media_id)
        a.capture_context["namespace"]="LIVE"
        a.capture_context["mission_id"]=str(uuid4())
        with self.assertRaises(MediaReadError): media._sources(reader,a.media_id)
        a.capture_context["mission_id"]=None
        receipt["frame_id"]=str(uuid4())
        with self.assertRaises(MediaReadError): media._sources(reader,a.media_id)

    def test_read_only_fd_and_cache(self):
        a,b,reader,_=self.records()
        data=b"\xff\xd8mock JPEG\xff\xd9"
        with tempfile.TemporaryDirectory() as work:
            folder=Path(work);source=folder/"sample";source.write_bytes(data)
            calls=[]
            def renderer(*args):
                calls.append(1)
                return os.open(source,os.O_RDONLY),{"media_id":a.media_id,"source_sha256":a.expected_sha256,
                    "metadata_sha256":b.expected_sha256,"recipe":media.RECIPE_ID,"bytes":len(data),
                    "sha256":hashlib.sha256(data).hexdigest(),"width":4608,"height":2592}
            # Real Unix socket + peer credentials + SCM_RIGHTS; DAC topology and
            # catalogue are fixtures here, physically checked by target probe.
            access=SharedAccess(os.getuid(),os.getgid());path=folder/"media.sock"
            with patch.object(media,"_shared_path"),patch("storage.reader.MediaReader",return_value=reader):
                with media.MediaPlane(path,access,os.getuid(),folder,Event(),lambda:None,renderer=renderer):
                    for _ in range(2):
                        with media.open_view(path,access,a.media_id) as (fd,view):
                            self.assertEqual(os.pread(fd,len(data),0),data)
                            with self.assertRaises(OSError): os.write(fd,b"x")
                        with self.assertRaises(OSError): os.fstat(fd)
                    self.assertEqual(calls,[1])
            self.assertFalse(path.exists())

    def test_list_same_peer_transport_without_descriptor(self):
        with tempfile.TemporaryDirectory() as work:
            folder=Path(work);path=folder/"media.sock";access=SharedAccess(os.getuid(),os.getgid())
            page={"items":[],"next_cursor":None}
            reader=SimpleNamespace(diagnostic_page=lambda cursor:page)
            with patch.object(media,"_shared_path"),patch("storage.reader.MediaReader",return_value=reader):
                with media.MediaPlane(path,access,os.getuid(),folder,Event(),lambda:None):
                    self.assertEqual(media.list_diagnostic(path,access),page)
                    with self.assertRaises(ValueError):media.list_diagnostic(path,access,"bogus")
