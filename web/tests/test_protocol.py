"""Isolated JSON contract checks; no endpoint or physical dispatch."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from app.data_registry import MAX_SAFE_INTEGER
from app.gateways.data_gateway import DataGateway
from app.protocol import (ErrorCode, MAX_DELTA_BYTES, MAX_MESSAGE_BYTES, MAX_STATE_REQUEST_BYTES, ProtocolError,
                          REST_TYPES, STATE_CLIENT_TYPES, STATE_SERVER_TYPES, decode_message,
                          encode_message, error_body, read_boot_id, valid_id)


class ProtocolTests(unittest.TestCase):
    def rejected(self, code, function, *args, **kwargs):
        with self.assertRaises(ProtocolError) as error:
            function(*args, **kwargs)
        self.assertEqual(error.exception.code, code)

    def test_rest_registry_preserves_canonical_gateway_payload(self):
        payload = DataGateway().registry_payload()
        raw = decode_message(encode_message("rest.registry", payload), allowed_types=REST_TYPES)
        self.assertEqual(raw, {"version": "1.0", "type": "rest.registry", "payload": payload})
        self.assertEqual(len(raw["payload"]["registry"]["parameters"]), 40)
        self.assertEqual(list(raw["payload"]["assignments"].values()).count("LIVE"), 16)
        self.assertEqual(list(raw["payload"]["assignments"].values()).count("TEST"), 24)

    def test_state_server_and_client_framing(self):
        for kind in STATE_SERVER_TYPES:
            raw = decode_message(encode_message(kind, {}, stream_id="stream-01", seq=1),
                                 allowed_types=STATE_SERVER_TYPES)
            self.assertEqual((raw["stream_id"], raw["seq"]), ("stream-01", 1))
        for kind in STATE_CLIENT_TYPES:
            raw = decode_message(encode_message(kind, {}, stream_id="stream-01"),
                                 allowed_types=STATE_CLIENT_TYPES)
            self.assertNotIn("seq", raw)

    def test_client_cannot_admit_server_or_control_message(self):
        for kind in STATE_SERVER_TYPES:
            text = encode_message(kind, {}, stream_id="s", seq=1)
            self.rejected(ErrorCode.UNSUPPORTED_TYPE, decode_message, text, allowed_types=STATE_CLIENT_TYPES)
        self.rejected(ErrorCode.INVALID_MESSAGE, encode_message, "control.request", {})
        command = encode_message("control.request", {}, stream_id="control-only")
        self.rejected(ErrorCode.UNSUPPORTED_TYPE, decode_message, command, allowed_types=STATE_CLIENT_TYPES)
        self.rejected(ErrorCode.UNSUPPORTED_TYPE, encode_message, "state.future", {})

    def test_version_compatibility(self):
        for version in ("1.0", "1.1", "1.123"):
            raw = {"version": version, "type": "rest.info", "payload": {}, "optional_future": 7}
            self.assertEqual(decode_message(json.dumps(raw), allowed_types=REST_TYPES), raw)
        for version in ("2.0", "0.9", "1", "01.0", "1.01", 1, None):
            self.rejected(ErrorCode.UNSUPPORTED_VERSION, decode_message,
                          json.dumps({"version": version, "type": "rest.info", "payload": {}}),
                          allowed_types=REST_TYPES)

    def test_required_fields_and_payload(self):
        for text in ('[]', 'null', 'true', '"x"', '{"version":"1.0","type":"rest.info"}',
                     '{"version":"1.0","type":"rest.info","payload":[]}'):
            self.rejected(ErrorCode.INVALID_MESSAGE, decode_message, text, allowed_types=REST_TYPES)
        self.rejected(ErrorCode.INVALID_MESSAGE, encode_message, "rest.info", None)

    def test_stream_fields(self):
        for seq in (None, 0, -1, True, 1.0, MAX_SAFE_INTEGER + 1):
            self.rejected(ErrorCode.INVALID_MESSAGE, encode_message, "state.snapshot", {}, stream_id="s", seq=seq)
        self.rejected(ErrorCode.INVALID_MESSAGE, encode_message, "state.snapshot", {}, seq=1)
        self.rejected(ErrorCode.INVALID_MESSAGE, encode_message, "state.subscribe", {})
        self.rejected(ErrorCode.INVALID_MESSAGE, encode_message, "state.subscribe", {}, stream_id="s", seq=1)
        self.rejected(ErrorCode.INVALID_MESSAGE, encode_message, "rest.info", {}, stream_id="s")
        self.rejected(ErrorCode.INVALID_MESSAGE, encode_message, "rest.info", {}, seq=1)
        self.assertEqual(decode_message(encode_message("state.delta", {}, stream_id="s", seq=MAX_SAFE_INTEGER),
                                        allowed_types=STATE_SERVER_TYPES)["seq"], MAX_SAFE_INTEGER)

    def test_opaque_ids(self):
        for invalid in (None, 42, "", "bad id", "x\n", "é", "x" * 129):
            self.assertFalse(valid_id(invalid))
        self.assertTrue(valid_id("stream:01-abc"))

    def test_strict_json(self):
        for payload in ('{"x":NaN}', '{"x":Infinity}', '{"x":1e999}', '{"x":9007199254740992}',
                        '{"x":1,"x":2}', '{"x":"\\ud800"}'):
            self.rejected(ErrorCode.INVALID_MESSAGE, decode_message,
                          '{"version":"1.0","type":"rest.info","payload":' + payload + '}',
                          allowed_types=REST_TYPES)
        for value in (float("nan"), float("inf"), MAX_SAFE_INTEGER + 1, {1: "x"}, "\ud800"):
            self.rejected(ErrorCode.INVALID_MESSAGE, encode_message, "rest.info", {"x": value})
        self.rejected(ErrorCode.INVALID_MESSAGE, decode_message, b"{}", allowed_types=REST_TYPES)
        self.rejected(ErrorCode.INVALID_MESSAGE, decode_message, "[" * 2000, allowed_types=REST_TYPES)

    def test_message_size_is_utf8_bytes_and_exact_boundary(self):
        for kind, limit in (("state.delta", MAX_DELTA_BYTES), ("state.snapshot", MAX_MESSAGE_BYTES)):
            base = encode_message(kind, {"v": ""}, stream_id="s", seq=1)
            n = limit - len(base.encode("utf-8"))
            text = encode_message(kind, {"v": "a" * n}, stream_id="s", seq=1)
            self.assertEqual(len(text.encode("utf-8")), limit)
            decode_message(text, allowed_types=STATE_SERVER_TYPES)
            self.rejected(ErrorCode.MESSAGE_TOO_LARGE, encode_message, kind, {"v": "a" * (n + 1)}, stream_id="s", seq=1)
            self.rejected(ErrorCode.MESSAGE_TOO_LARGE, decode_message, text + " ", allowed_types=STATE_SERVER_TYPES)
            self.rejected(ErrorCode.MESSAGE_TOO_LARGE, encode_message, kind, {"v": "é" * n}, stream_id="s", seq=1)
        self.rejected(ErrorCode.MESSAGE_TOO_LARGE, decode_message, "x" * (MAX_MESSAGE_BYTES + 1), allowed_types=REST_TYPES)

    def test_state_request_cap_before_parse_and_utf8_boundary(self):
        base = encode_message("state.subscribe", {"group": "test", "interval_ms": None, "optional": ""},
                              stream_id="s")
        room = MAX_STATE_REQUEST_BYTES - len(base.encode("utf-8"))
        value = "é" * (room // 2) + "a" * (room % 2)
        text = encode_message("state.subscribe", {"group": "test", "interval_ms": None, "optional": value},
                              stream_id="s")
        self.assertEqual(len(text.encode("utf-8")), MAX_STATE_REQUEST_BYTES)
        self.assertEqual(decode_message(text, allowed_types=STATE_CLIENT_TYPES)["payload"]["optional"], value)
        self.rejected(ErrorCode.MESSAGE_TOO_LARGE, decode_message, text + " ", allowed_types=STATE_CLIENT_TYPES)
        self.rejected(ErrorCode.MESSAGE_TOO_LARGE, decode_message, "x" * (MAX_STATE_REQUEST_BYTES + 1),
                      allowed_types=STATE_CLIENT_TYPES)
        self.rejected(ErrorCode.MESSAGE_TOO_LARGE, encode_message, "state.subscribe",
                      {"optional": value + "é", "group": "test", "interval_ms": None}, stream_id="s")

    def test_error_contract(self):
        for code in ErrorCode:
            error = error_body(code, "req-001")["error"]
            self.assertEqual(error["code"], code.value)
            self.assertTrue(error["message"])
            self.assertEqual(error["request_id"], "req-001")
        self.assertNotIn("request_id", error_body(ErrorCode.FORBIDDEN)["error"])
        self.rejected(ErrorCode.INVALID_MESSAGE, error_body, ErrorCode.INVALID_REQUEST, "bad id")
        with self.assertRaises(ValueError):
            error_body("UNREGISTERED")

    def test_boot_id_reads_actual_or_unknown(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "boot_id"
            self.assertIsNone(read_boot_id(path))
            path.write_text("bad\n")
            self.assertIsNone(read_boot_id(path))
            path.write_bytes(b"\xff")
            self.assertIsNone(read_boot_id(path))
            identifier = "9fef3395-e2d8-4e71-8efd-772f5c995ca0"
            path.write_text(identifier + "\n")
            self.assertEqual(read_boot_id(path), identifier)
            self.assertEqual(read_boot_id(path), identifier)


if __name__ == "__main__":
    unittest.main()
