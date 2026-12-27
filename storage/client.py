"""Explicit Storage client. Independent read/mutation sockets; never retry implicitly."""
from pathlib import Path
from uuid import uuid4

import storage_service_v1_pb2 as wire
import ycl_transport_v1_pb2 as ycl

from libraries.ycl.transport import LocalDealer
from libraries.ycl.protocol import ProtocolError
from storage.protocol import READ, make_request, validate_reply


class StorageClient:
    def __init__(self, ipc, *, read_access=None, read_only=False, write_path=None, write_access=None):
        self.ipc = Path(ipc)
        self.read_access, self.read_only = read_access, read_only
        if (write_path is None) != (write_access is None) or (read_only and write_path is not None):
            raise ValueError("explicit shared write capability required")
        self.write_path = Path(write_path) if write_path is not None else self.ipc / "write.sock"
        self.write_access = write_access
        self.instance = str(uuid4())
        self._sockets = {}

    def exchange(self, payload, *, generation=None, timeout_ms=1000):
        request = make_request(self.instance, payload, generation, timeout_ms)
        name = "read" if request.WhichOneof("payload") in READ else "write"
        if name == "write" and self.read_only:
            raise ProtocolError("STORAGE_MUTATION_DISABLED")
        if name not in self._sockets:
            self._sockets[name] = LocalDealer(self.ipc / "read.sock" if name == "read" else self.write_path,
                                              hwm=1, access=self.read_access if name == "read" else self.write_access)
        socket = self._sockets[name]
        try:
            return validate_reply(socket.exchange(request.SerializeToString(), timeout_ms), request)
        except Exception:
            # Explicit future exchange may reconnect; never repeat this request.
            self._sockets.pop(name)
            socket.close()
            raise

    def status(self, *, timeout_ms=1000):
        response = self.exchange(wire.StatusRequest(), timeout_ms=timeout_ms)
        if response.header.result != ycl.OK:
            raise ProtocolError("STORAGE_STATUS_REJECTED")
        return {"generation": response.header.worker_generation,
                "writer_ready": response.status.writer_ready}

    def _operation(self, payload, generation, timeout_ms):
        response = self.exchange(payload, generation=generation, timeout_ms=timeout_ms)
        if response.header.result != ycl.OK:
            raise ProtocolError(ycl.ResultCode.Name(response.header.result))
        op = response.operation
        result = {"request_id": op.request_id, "state": wire.OperationState.Name(op.state)}
        if op.created:
            result["created"] = True
        if op.HasField("operation_id"):
            result["operation_id"] = op.operation_id
        if op.HasField("receipt"):
            r = op.receipt
            result["receipt"] = {"operation_id": r.operation_id, "members": dict(r.members),
                                 "committed_ns": r.committed_ns, "frame_id": r.frame_id,
                                 "original_media_id": r.original_media_id,
                                 "metadata_media_id": r.metadata_media_id}
        return result

    def admit(self, request_id, authority_scope, camera_id, preset_id, preset_revision, *, generation):
        return self._operation(wire.AdmitRequest(request_id=request_id, authority_scope=authority_scope,
                               camera_id=camera_id, preset_id=preset_id, preset_revision=preset_revision),
                               generation, 5000)

    def commit(self, request_id, authority_scope, operation_id, frame_id, original, metadata, *, generation):
        return self._operation(wire.CommitRequest(request_id=request_id, authority_scope=authority_scope,
                               operation_id=operation_id, frame_id=frame_id,
                               original=wire.SpoolReference(**vars(original)),
                               metadata=wire.SpoolReference(**vars(metadata))), generation, 5000)

    def cancel_unused(self, request_id, authority_scope, operation_id, executor_generation, reason, *, generation):
        return self._operation(wire.CancelUnusedRequest(request_id=request_id, authority_scope=authority_scope,
                               operation_id=operation_id, executor_generation=executor_generation,
                               reason=reason, confirmed_unstarted=True), generation, 5000)

    def lookup(self, request_id, authority_scope, *, generation):
        return self._operation(wire.LookupRequest(request_id=request_id, authority_scope=authority_scope),
                               generation, 1000)

    def close(self):
        for socket in self._sockets.values():
            socket.close()
        self._sockets.clear()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
