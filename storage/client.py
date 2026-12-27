"""Explicit Storage client. Independent read/mutation sockets; never retry implicitly."""
from pathlib import Path
from uuid import uuid4

from libraries.ycl.transport import LocalDealer
from storage.protocol import READ, make_request, validate_reply


class StorageClient:
    def __init__(self, ipc):
        self.ipc = Path(ipc)
        self.instance = str(uuid4())
        self._sockets = {}

    def exchange(self, payload, *, generation=None, timeout_ms=1000):
        request = make_request(self.instance, payload, generation, timeout_ms)
        name = "read" if request.WhichOneof("payload") in READ else "write"
        if name not in self._sockets:
            self._sockets[name] = LocalDealer(self.ipc / (name + ".sock"), hwm=1)
        socket = self._sockets[name]
        try:
            return validate_reply(socket.exchange(request.SerializeToString(), timeout_ms), request)
        except Exception:
            # Explicit future exchange may reconnect; never repeat this request.
            self._sockets.pop(name)
            socket.close()
            raise

    def close(self):
        for socket in self._sockets.values():
            socket.close()
        self._sockets.clear()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
