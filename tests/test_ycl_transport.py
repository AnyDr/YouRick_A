"""Actual private Unix IPC, typed Protobuf and failure tests; no camera."""

import os
import stat
from pathlib import Path
from queue import Queue
from tempfile import TemporaryDirectory
from threading import Event, Thread, current_thread
import time
import unittest
from uuid import uuid4
from unittest.mock import Mock
from types import SimpleNamespace

import zmq
import ycl_transport_v1_pb2 as wire

from libraries.ycl.protocol import (HealthClient, ProtocolError, make_health_request,
                                     respond_health, validate_health_reply)
from libraries.ycl.transport import (MAX_MESSAGE_BYTES, LocalDealer, LocalRouter,
                                     RoutedMessage, TransportError, SharedAccess, _Socket)


class WireTests(unittest.TestCase):
    def setUp(self):
        self.source = str(uuid4())
        self.generation = str(uuid4())

    def request(self):
        return make_health_request(self.source, 1000)

    def reply(self, request):
        return wire.Reply.FromString(respond_health(request.SerializeToString(),
                                                     self.generation))

    def test_roundtrip(self):
        request = self.request()
        reply = validate_health_reply(respond_health(request.SerializeToString(),
                                                      self.generation), request)
        self.assertEqual(reply.header.result, wire.OK)
        self.assertEqual(reply.header.worker_generation, self.generation)
        self.assertFalse(request.header.HasField("expected_worker_generation"))

    def test_version_rejected(self):
        request = self.request()
        request.header.protocol_version = 2
        self.assertEqual(self.reply(request).header.result, wire.UNSUPPORTED_VERSION)

    def test_expired_deadline(self):
        request = self.request()
        request.header.deadline_monotonic_ns = 1
        self.assertEqual(self.reply(request).header.result, wire.DEADLINE_EXPIRED)

    def test_excessive_deadline(self):
        request = self.request()
        request.header.deadline_monotonic_ns = time.monotonic_ns() + 60_000_000_000
        self.assertEqual(self.reply(request).header.result, wire.INVALID_REQUEST)

    def test_generation_fence(self):
        request = make_health_request(self.source, 1000, expected_generation=str(uuid4()))
        reply = validate_health_reply(respond_health(request.SerializeToString(),
                                                      self.generation), request)
        self.assertEqual(reply.header.result, wire.STALE_GENERATION)
        self.assertFalse(reply.HasField("health"))

    def test_invalid_generation(self):
        request = self.request()
        request.header.expected_worker_generation = ""
        self.assertEqual(self.reply(request).header.result, wire.INVALID_REQUEST)

    def test_missing_payload(self):
        request = self.request()
        request.ClearField("health")
        self.assertEqual(self.reply(request).header.result, wire.INVALID_REQUEST)

    def test_missing_header_and_malformed(self):
        for data in (b"\x12\x00", b"\x80", b"", b"x" * (MAX_MESSAGE_BYTES + 1)):
            with self.subTest(data_length=len(data)), self.assertRaises(ProtocolError):
                respond_health(data, self.generation)

    def test_invalid_identity_dropped(self):
        request = self.request()
        request.header.correlation_id = "client-controlled-invalid-id"
        with self.assertRaises(ProtocolError):
            self.reply(request)

    def test_wrong_correlation(self):
        request = self.request()
        reply = self.reply(request)
        reply.header.correlation_id = str(uuid4())
        with self.assertRaises(ProtocolError):
            validate_health_reply(reply.SerializeToString(), request)

    def test_unknown_result(self):
        request = self.request()
        reply = self.reply(request)
        reply.header.result = 999
        with self.assertRaises(ProtocolError):
            validate_health_reply(reply.SerializeToString(), request)

    def test_wrong_generation_on_success(self):
        request = make_health_request(self.source, 1000, expected_generation=self.generation)
        reply = self.reply(request)
        reply.header.worker_generation = str(uuid4())
        with self.assertRaises(ProtocolError):
            validate_health_reply(reply.SerializeToString(), request)

    def test_error_with_payload_rejected(self):
        request = self.request()
        reply = self.reply(request)
        reply.header.result = wire.INVALID_REQUEST
        with self.assertRaises(ProtocolError):
            validate_health_reply(reply.SerializeToString(), request)

    def test_shared_router_requires_configured_server_uid(self):
        # Must fail before creating a context or touching the endpoint.
        access = SharedAccess(max(1, os.getuid()+1), max(1, os.getgid()+1))
        with self.assertRaisesRegex(ValueError, "IPC_BIND_OWNER_REQUIRED"):
            LocalRouter("/nonexistent/shared/endpoint.sock", access=access)


class FramingTests(unittest.TestCase):
    """Deterministic bounded-framing checks independent of native Unix sockets."""

    def make_socket(self, frames):
        frames = list(frames)
        fake = Mock()
        fake.recv.side_effect = lambda **_: frames.pop(0)
        fake.getsockopt.side_effect = lambda _: bool(frames)
        owner = _Socket.__new__(_Socket)
        owner._thread = current_thread()
        owner._socket = fake
        owner._context = None
        return owner, fake

    def test_exact_framing(self):
        owner, fake = self.make_socket([b"route", b"body"])
        self.assertEqual(owner._read(2), [b"route", b"body"])
        self.assertEqual(fake.recv.call_count, 2)

    def test_missing_part_rejected(self):
        owner, fake = self.make_socket([b"route"])
        with self.assertRaises(TransportError) as error:
            owner._read(2)
        self.assertEqual(error.exception.code, "INVALID_FRAMING")
        self.assertEqual(fake.recv.call_count, 1)

    def test_short_extra_parts_discarded(self):
        owner, fake = self.make_socket([b"route", b"body", b"extra"])
        with self.assertRaises(TransportError) as error:
            owner._read(2)
        self.assertEqual(error.exception.code, "INVALID_FRAMING")
        self.assertEqual(fake.recv.call_count, 3)
        fake.close.assert_not_called()

    def test_unbounded_parts_retire_after_eight_extra(self):
        owner, fake = self.make_socket([b"x"] * 500)
        with self.assertRaises(TransportError) as error:
            owner._read(2)
        self.assertEqual(error.exception.code, "FRAMING_LIMIT")
        self.assertEqual(fake.recv.call_count, 10)
        fake.close.assert_called_once_with(linger=0)

    def test_unroutable_first_frame_does_not_retire(self):
        router = LocalRouter.__new__(LocalRouter)
        router._thread = current_thread()
        router._context = router._lock = router._bound_identity = None
        router._socket = Mock()
        router._socket.send.side_effect = zmq.ZMQError(zmq.EHOSTUNREACH)
        with self.assertRaises(TransportError) as error:
            router.reply(RoutedMessage(b"route", b"request"), b"reply")
        self.assertEqual(error.exception.code, "ROUTE_UNAVAILABLE")
        self.assertIsNotNone(router._socket)

    def test_failed_second_frame_retires(self):
        router = LocalRouter.__new__(LocalRouter)
        router._thread = current_thread()
        router._context = router._lock = router._bound_identity = None
        fake = router._socket = Mock()
        fake.send.side_effect = [None, zmq.ZMQError(zmq.EAGAIN)]
        with self.assertRaises(TransportError) as error:
            router.reply(RoutedMessage(b"route", b"request"), b"reply")
        self.assertEqual(error.exception.code, "SEND_FAILED")
        self.assertIsNone(router._socket)
        fake.close.assert_called_once_with(linger=0)


class EndpointCleanupTests(unittest.TestCase):
    def make_router(self, info, identity=(42, 17)):
        router = LocalRouter.__new__(LocalRouter)
        router._thread = current_thread()
        router._socket = Mock()
        router._context = None
        router._lock = os.open(os.devnull, os.O_RDONLY)
        router._bound_identity = identity
        router.path = Mock()
        if isinstance(info, Exception):
            router.path.lstat.side_effect = info
        else:
            router.path.lstat.return_value = info
        self.addCleanup(router.close)
        return router

    def socket_info(self, *, device=42, inode=17, mode=stat.S_IFSOCK):
        return SimpleNamespace(st_dev=device, st_ino=inode,
                               st_mode=mode | 0o700, st_uid=os.getuid())

    def test_owned_socket_removed_before_lock_release(self):
        router = self.make_router(self.socket_info())
        lock = router._lock
        router.path.unlink.side_effect = lambda: os.fstat(lock)
        router.close()
        router.path.unlink.assert_called_once_with()
        with self.assertRaises(OSError):
            os.fstat(lock)
        self.assertIsNone(router._bound_identity)

    def test_no_cleanup_if_failed_bind(self):
        router = self.make_router(self.socket_info(), identity=None)
        router.close()
        router.path.lstat.assert_not_called()
        router.path.unlink.assert_not_called()

    def test_already_removed_socket_is_clean(self):
        router = self.make_router(FileNotFoundError())
        router.close()
        router.path.unlink.assert_not_called()

    def test_replaced_endpoint_not_removed(self):
        for info in (self.socket_info(inode=18), self.socket_info(device=43),
                     self.socket_info(mode=stat.S_IFREG)):
            with self.subTest(info=info):
                router = self.make_router(info)
                lock = router._lock
                with self.assertRaises(TransportError) as err:
                    router.close()
                self.assertEqual(err.exception.code, "ENDPOINT_CHANGED")
                router.path.unlink.assert_not_called()
                with self.assertRaises(OSError):
                    os.fstat(lock)


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory(prefix="ycl-")
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "probe.sock"
        self.ready = Queue()
        self.errors = Queue()
        self.release_server = Event()

    def server(self, handler):
        def run():
            try:
                with LocalRouter(self.path) as router:
                    self.ready.put(True)
                    handler(router)
                    self.release_server.wait(5)
            except BaseException as exc:
                self.errors.put(exc)
                self.ready.put(False)
        thread = Thread(target=run)
        thread.start()
        self.addCleanup(thread.join, 6)
        self.addCleanup(self.release_server.set)
        if not self.ready.get(timeout=3):
            raise self.errors.get()
        return thread

    def finish(self, thread):
        self.release_server.set()
        thread.join(6)
        self.assertFalse(thread.is_alive())
        if not self.errors.empty():
            raise self.errors.get()

    def test_actual_health_exchange(self):
        generation = str(uuid4())
        def handle(router):
            message = router.receive(2000)
            router.reply(message, respond_health(message.payload, generation))
        thread = self.server(handle)
        client = HealthClient(self.path)
        try:
            reply = client.probe(2000)
            self.assertEqual(reply.header.result, wire.OK)
            self.assertEqual(reply.header.worker_generation, generation)
        finally:
            client.close()
        self.finish(thread)

    def test_unavailable_timeout_and_retire(self):
        with LocalDealer(self.path) as dealer:
            with self.assertRaises(TransportError) as err:
                dealer.exchange(b"x", 100)
            self.assertEqual(err.exception.code, "SEND_TIMEOUT")
            with self.assertRaises(TransportError) as err:
                dealer.exchange(b"x", 100)
            self.assertEqual(err.exception.code, "CLOSED")

    def test_lost_reply_no_replay_then_explicit_reconnect(self):
        seen = []
        def handle(router):
            seen.append(router.receive(2000).payload)
            # Do not reply. A new explicit client is permitted later.
            message = router.receive(3000)
            seen.append(message.payload)
            router.reply(message, b"ack")
        thread = self.server(handle)
        with LocalDealer(self.path) as dealer:
            with self.assertRaises(TransportError) as err:
                dealer.exchange(b"first", 300)
            self.assertEqual(err.exception.code, "REPLY_TIMEOUT")
        with LocalDealer(self.path) as dealer:
            self.assertEqual(dealer.exchange(b"second", 2000), b"ack")
        self.finish(thread)
        self.assertEqual(seen, [b"first", b"second"])

    def test_disconnected_route_does_not_close_router(self):
        with LocalRouter(self.path) as router:
            with self.assertRaises(TransportError) as err:
                router.reply(RoutedMessage(b"unknown-route", b"x"), b"reply")
            self.assertEqual(err.exception.code, "ROUTE_UNAVAILABLE")
            self.assertIsNone(router.receive(0))

    def test_restart_generation_fence(self):
        old = str(uuid4())
        new = str(uuid4())
        def handle(generation):
            def run(router):
                message = router.receive(2000)
                router.reply(message, respond_health(message.payload, generation))
            return run
        thread = self.server(handle(old))
        client = HealthClient(self.path)
        try:
            self.assertEqual(client.probe(2000).header.worker_generation, old)
        finally:
            client.close()
        self.finish(thread)
        self.release_server = Event()
        thread = self.server(handle(new))
        client = HealthClient(self.path)
        try:
            reply = client.probe(2000, expected_generation=old)
            self.assertEqual(reply.header.result, wire.STALE_GENERATION)
            self.assertEqual(reply.header.worker_generation, new)
        finally:
            client.close()
        self.finish(thread)

    def test_idle_receive_timeout(self):
        with LocalRouter(self.path) as router:
            self.assertIsNone(router.receive(20))

    def test_duplicate_router_fenced_and_clean_rebind(self):
        with LocalRouter(self.path):
            with self.assertRaises(TransportError) as err:
                LocalRouter(self.path)
            self.assertEqual(err.exception.code, "ENDPOINT_OWNED")
            self.assertTrue(self.path.is_socket())
        self.assertFalse(self.path.exists())
        with LocalRouter(self.path) as router:
            self.assertIsNone(router.receive(0))

    def test_nonprivate_parent_and_existing_file(self):
        self.path.parent.chmod(0o755)
        with self.assertRaises(ValueError):
            LocalRouter(self.path)
        self.path.parent.chmod(0o700)
        self.path.write_bytes(b"keep")
        with self.assertRaises(ValueError):
            LocalRouter(self.path)
        self.assertEqual(self.path.read_bytes(), b"keep")

    def test_stale_socket_not_replaced(self):
        import socket
        with socket.socket(socket.AF_UNIX) as native:
            native.bind(str(self.path))
        inode = self.path.stat().st_ino
        with self.assertRaises(TransportError) as err:
            LocalRouter(self.path)
        self.assertEqual(err.exception.code, "ENDPOINT_EXISTS")
        self.assertEqual(self.path.stat().st_ino, inode)

    def test_invalid_size_and_timeout(self):
        with LocalDealer(self.path) as dealer:
            for data in (b"", b"x" * (MAX_MESSAGE_BYTES + 1), "not binary"):
                with self.assertRaises(TransportError):
                    dealer.exchange(data, 100)
            with self.assertRaises(ValueError):
                dealer.exchange(b"x", 5001)

    def test_exact_message_limit(self):
        payload = b"x" * MAX_MESSAGE_BYTES
        def handle(router):
            request = router.receive(2000)
            self.assertEqual(request.payload, payload)
            router.reply(request, payload)
        thread = self.server(handle)
        with LocalDealer(self.path) as dealer:
            self.assertEqual(dealer.exchange(payload, 2000), payload)
        self.finish(thread)

    def test_oversize_receive_rejected(self):
        def handle(router):
            self.assertIsNone(router.receive(600))
        thread = self.server(handle)
        ctx = zmq.Context()
        sock = ctx.socket(zmq.DEALER)
        try:
            sock.setsockopt(zmq.LINGER, 0)
            sock.setsockopt(zmq.IMMEDIATE, 1)
            sock.setsockopt(zmq.SNDTIMEO, 1000)
            sock.connect("ipc://" + str(self.path))
            sock.send(b"x" * (MAX_MESSAGE_BYTES + 1))
            self.finish(thread)
        finally:
            sock.close(0)
            ctx.term()

    def test_multipart_rejected_then_valid(self):
        def handle(router):
            with self.assertRaises(TransportError) as err:
                router.receive(2000)
            self.assertEqual(err.exception.code, "INVALID_FRAMING")
            request = router.receive(2000)
            router.reply(request, b"ack")
        thread = self.server(handle)
        ctx = zmq.Context()
        sock = ctx.socket(zmq.DEALER)
        try:
            sock.setsockopt(zmq.LINGER, 0)
            sock.setsockopt(zmq.RCVTIMEO, 2000)
            sock.connect("ipc://" + str(self.path))
            sock.send_multipart([b"one", b"two"])
            sock.send(b"valid")
            self.assertEqual(sock.recv(), b"ack")
        finally:
            sock.close(0)
            ctx.term()
        self.finish(thread)

    def test_excessive_parts_retire_endpoint(self):
        def handle(router):
            with self.assertRaises(TransportError) as err:
                router.receive(2000)
            self.assertEqual(err.exception.code, "FRAMING_LIMIT")
            with self.assertRaises(TransportError):
                router.receive(0)
        thread = self.server(handle)
        ctx = zmq.Context()
        sock = ctx.socket(zmq.DEALER)
        try:
            sock.setsockopt(zmq.LINGER, 0)
            sock.setsockopt(zmq.IMMEDIATE, 1)
            sock.setsockopt(zmq.SNDTIMEO, 1000)
            sock.connect("ipc://" + str(self.path))
            sock.send_multipart([b"x"] * 20)
            self.finish(thread)
        finally:
            sock.close(0)
            ctx.term()

    def test_wrong_thread(self):
        with LocalRouter(self.path) as router:
            codes = []
            def foreign():
                try:
                    router.receive(0)
                except TransportError as exc:
                    codes.append(exc.code)
            thread = Thread(target=foreign)
            thread.start()
            thread.join(2)
            self.assertEqual(codes, ["WRONG_THREAD"])


if __name__ == "__main__":
    unittest.main()
