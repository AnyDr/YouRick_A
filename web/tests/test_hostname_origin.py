"""Fixed hostname and current numeric endpoint share strict admission, not authority."""
import os
import unittest
from unittest.mock import Mock, patch

from starlette.requests import Request
from starlette.websockets import WebSocket
from app.sessions.preview import PreviewAccess

IP = "192.168.10.1:8000"
DNS = "yorik-a.local:8000"

class HostnameOriginTests(unittest.TestCase):
    def setUp(self):
        with patch.dict(os.environ, {"YORIK_PREVIEW_ORIGIN": "https://"+IP,
                "YORIK_PREVIEW_NETWORK": "192.168.10.0/24", "YORIK_SCH_REQUIRED": "1"}), \
                patch("app.sessions.preview.read_verifier", return_value=(b"salt", b"hash")):
            self.access = PreviewAccess(native=Mock(available=True))

    def scope(self, host, origin, *, socket=False, client="192.168.10.2", duplicate=False):
        headers=[(b"host",host.encode()),(b"origin",origin.encode())]
        if duplicate:
            headers.append((b"host",host.encode()))
        scope={"type":"websocket" if socket else "http", "scheme":"wss" if socket else "https",
               "path":"/", "headers":headers, "client":(client,1234), "server":("192.168.10.1",8000)}
        if not socket:
            scope["method"]="POST"
            return Request(scope)
        async def unused(*args):
            raise AssertionError("Unexpected socket I/O")
        return WebSocket(scope,unused,unused)

    def test_exact_same_origin_only(self):
        for host in (IP,DNS):
            self.assertTrue(self.access.post_allowed(self.scope(host,"https://"+host)))
            self.assertTrue(self.access.allows_state_socket(self.scope(host,"https://"+host,socket=True)))
        for host,origin in ((DNS,IP),(IP,DNS),("evil.local:8000",DNS),
                            ("yorik-a.local:8001","yorik-a.local:8001")):
            self.assertFalse(self.access.post_allowed(self.scope(host,"https://"+origin)))
            self.assertFalse(self.access.allows_state_socket(self.scope(host,"https://"+origin,socket=True)))

    def test_subnet_and_duplicate_host(self):
        for kwargs in ({"client":"192.168.11.2"},{"duplicate":True}):
            self.assertFalse(self.access.post_allowed(self.scope(DNS,"https://"+DNS,**kwargs)))
            self.assertFalse(self.access.allows_state_socket(self.scope(DNS,"https://"+DNS,socket=True,**kwargs)))
        self.access.hostname_alias=False
        self.assertFalse(self.access.post_allowed(self.scope(DNS,"https://"+DNS)))
