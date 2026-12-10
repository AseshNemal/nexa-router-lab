"""Unit tests for diagd HDLC / cversion framing (offline-derived)."""

from __future__ import annotations

import unittest

from routerlab.diagd_proto import (
    CMD_AUTHVER,
    CMD_ACTIVE_SIMLOCK,
    CMD_SET_DATALOCK_EX_TELNET,
    HDLC_GOOD_FCS,
    RESP_OK,
    build_cversion_payload,
    build_telnet_unlock_payload,
    crc16_ppp,
    fcs_bytes,
    hdlc_frame,
    hdlc_unframe,
    parse_cversion_payload,
)


class DiagdProtoTests(unittest.TestCase):
    def test_fcs_residual_is_ppp_good(self) -> None:
        payload = build_cversion_payload(CMD_AUTHVER)
        body = payload + fcs_bytes(payload)
        self.assertEqual(crc16_ppp(body), HDLC_GOOD_FCS)

    def test_frame_roundtrip(self) -> None:
        payload = build_cversion_payload(CMD_AUTHVER, field=b"ping")
        frame = hdlc_frame(payload)
        self.assertEqual(frame[0], 0x7E)
        self.assertEqual(frame[-1], 0x7E)
        self.assertEqual(hdlc_unframe(frame), payload)

    def test_escape_flag_bytes(self) -> None:
        payload = bytes([0x46, 0x00]) + bytes(9) + bytes([0x7E, 0x7D, 0x41])
        payload = payload.ljust(32, b"\x00")
        frame = hdlc_frame(payload)
        self.assertIn(0x7D, frame[1:-1])
        self.assertEqual(hdlc_unframe(frame), payload)

    def test_telnet_unlock_layout(self) -> None:
        payload = build_telnet_unlock_payload("abcdefgh")
        self.assertEqual(payload[0], CMD_SET_DATALOCK_EX_TELNET)
        self.assertEqual(payload[1], 1)
        self.assertEqual(payload[11:19], b"abcdefgh")
        self.assertEqual(payload[19], 0)

    def test_password_length_enforced(self) -> None:
        with self.assertRaises(ValueError):
            build_telnet_unlock_payload("short")

    def test_forbidden_cmd_rejected(self) -> None:
        with self.assertRaises(ValueError):
            build_cversion_payload(CMD_ACTIVE_SIMLOCK)

    def test_parse_ok_response(self) -> None:
        raw = build_cversion_payload(CMD_SET_DATALOCK_EX_TELNET, field=RESP_OK, flag=0)
        parsed = parse_cversion_payload(raw)
        assert parsed is not None
        self.assertTrue(parsed.ok)
        self.assertEqual(parsed.text, "OK")


if __name__ == "__main__":
    unittest.main()
