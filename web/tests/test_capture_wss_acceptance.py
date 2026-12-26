"""Acceptance client validation against scripted WSS and real fake-provider catalogue."""
from dataclasses import asdict
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock

from accept_capture_wss import Wire, capture, state_sync, verify_pair
from app.protocol import STATE_CLIENT_TYPES, STATE_SERVER_TYPES, decode_message, encode_message
from storage.reader import MediaReader
from test_vision_capture_execution import Harness


class AcceptanceTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_state_envelope_sync(self):
        messages = [encode_message("state.hello", {}, stream_id="test-stream", seq=1)]
        for idx, group in enumerate(("test","computing","identity","safety","storage","storage_capacity","network","network_profile")):
            messages += [encode_message("state.subscription", {"group": group}, stream_id="test-stream", seq=2+idx*2),
                         encode_message("state.snapshot", {"group": group}, stream_id="test-stream", seq=3+idx*2)]
        socket = AsyncMock()
        socket.recv.side_effect = messages
        state = Wire(socket, STATE_SERVER_TYPES)
        await state_sync(state)
        request = [decode_message(call.args[0], allowed_types=STATE_CLIENT_TYPES) for call in socket.send.await_args_list]
        self.assertEqual([x["payload"]["group"] for x in request], ["test","computing","identity","safety","storage","storage_capacity","network","network_profile"])

    async def test_sequence_gap_rejected(self):
        socket = AsyncMock()
        socket.recv.side_effect = [encode_message("state.hello", {}, stream_id="test-stream", seq=1),
                                   encode_message("state.heartbeat", {}, stream_id="test-stream", seq=3)]
        state = Wire(socket, STATE_SERVER_TYPES)
        await state.hello("state.hello")
        with self.assertRaises(AssertionError):
            await state.receive()

    async def test_unsettled_outcome_never_replayed(self):
        from uuid import uuid4
        rid = str(uuid4())
        control = Mock(exchange=AsyncMock(return_value={"state": "RECEIVED", "request_id": rid}))
        client = Mock(json=Mock(return_value={"request_id": rid, "namespace": "BENCH", "state": "UNCERTAIN"}))
        with self.assertRaises(AssertionError):
            await capture(control, client, {"generation": "epoch", "lease_id": "lease"}, rid, Path("/unused"))
        self.assertEqual(control.exchange.await_count, 1)
        self.assertEqual(control.exchange.call_args.args[1]["request_id"], rid)

    def test_receipt_pair_and_wrong_revision(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            harness = Harness(root)
            try:
                obs = harness.complete(harness.intent())
                receipt = asdict(obs.receipt)
                receipt["committed_realtime_ns"] = str(receipt["committed_realtime_ns"])
                status = {"request_id": obs.request_id, "operation_id": obs.operation_id,
                          "state": "COMPLETED", "receipt": receipt}
                records, hashes, context = verify_pair(MediaReader(root), status)
                self.assertEqual(len(records), 2)
                self.assertEqual(context["request_id"], obs.request_id)
                self.assertEqual(len(hashes), 2)
                bad = {**status, "receipt": {**receipt, "sidecar_metadata_revision": 999}}
                with self.assertRaises(AssertionError):
                    verify_pair(MediaReader(root), bad)
            finally:
                harness.close()


class HistoricalLookupTests(unittest.TestCase):
    def response(self, code, payload):
        import io
        import json
        from email.message import Message
        response = io.BytesIO(json.dumps(payload).encode())
        response.code = code
        response.headers = Message()
        response.headers["Content-Type"] = "application/json"
        response.headers["Cache-Control"] = "no-store"
        return response

    def test_pending_then_exact_receipt(self):
        from accept_capture_recovery import historical_status
        expected = {"request_id": "known", "namespace": "BENCH", "state": "COMPLETED", "receipt": {"id": 1}}
        pending = {"request_id": "known", "namespace": "BENCH", "state": "BUSY", "error_code": "LOOKUP_PENDING"}
        client = Mock(open=Mock(side_effect=[self.response(409, pending), self.response(200, expected)]))
        result, history = historical_status(client, expected)
        self.assertEqual(result, expected)
        self.assertEqual([x["state"] for x in history], ["BUSY", "COMPLETED"])
        self.assertTrue(all(call.args == ("/api/v1/development/capture/known",) and not call.kwargs
                            for call in client.open.call_args_list))

    def test_unknown_or_wrong_receipt_fails_closed(self):
        from accept_capture_recovery import historical_status
        expected = {"request_id": "known", "namespace": "BENCH", "state": "COMPLETED", "receipt": {"id": 1}}
        for code, payload in ((404, expected), (503, expected),
                              (200, {**expected, "request_id": "wrong"}),
                              (200, {**expected, "receipt": {"id": 2}}),
                              (409, {**expected, "state": "BUSY", "error_code": "LOOKUP_FAILED"})):
            with self.subTest(code=code, payload=payload):
                client = Mock(open=Mock(return_value=self.response(code, payload)))
                with self.assertRaises(AssertionError):
                    historical_status(client, expected)
                self.assertEqual(client.open.call_count, 1)
