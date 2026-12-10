"""Huawei Balong diagd UDP framing (offline 21.321 APP/bin/diagd).

Derived from Thumb analysis of gen_hdlc_packet / parse_hdlc_packet /
diagd_cversion_unlock. Live 21.333 has so far returned no LAN replies; this
module is for host-side framing once an endpoint is responsive.

Policy: do not use SIM-lock AT command bytes (0x42/0x43) for unlock/bypass.
Telnet enable is cmd 0x47 with flag byte 1 — gated by tools, never guessed.
"""

from __future__ import annotations

from dataclasses import dataclass

HDLC_FLAG = 0x7E
HDLC_ESCAPE = 0x7D
HDLC_XOR = 0x20
HDLC_GOOD_FCS = 0xF0B8
CRC_INIT = 0xFFFF

# Payload layout: bytes[0]=cmd, bytes[1]=flag, bytes[2:11] reserved/zero,
# bytes[11:]=NUL-terminated ASCII field (password or response text).
PAYLOAD_FIELD_OFFSET = 11
PASSWORD_LEN = 8
DEFAULT_PAYLOAD_SIZE = 32  # diagd_cversion_init_resp stores len=32

# Read-only / identity cmds (no datalock attempt).
CMD_QRY_SIMLOCK_STATUS = 0x41  # AT_QrySimlockStatus — status string only
CMD_QRY_SIMLOCK_DATA = 0x42  # AT_QrySimlockData — DO NOT use for bypass tooling
CMD_ACTIVE_SIMLOCK = 0x43  # AT_ActiveSimlock — forbidden in this lab client
CMD_DEACTIVE_RELATED = 0x44  # present in family; do not expose
CMD_SN = 0x46  # AT_sn
CMD_AUTHVER = 0x48  # AT_Authver

# Password / shell cmds (burn fail counter / write NV — gated).
CMD_SET_DATALOCK = 0x40  # AT_SetDatalock only
CMD_SET_DATALOCK_EX_TELNET = 0x47  # AT_SetDatalockEx; flag==1 → NV telnet + telnetd

READONLY_PROBE_CMDS = (CMD_AUTHVER, CMD_SN, CMD_QRY_SIMLOCK_STATUS)
FORBIDDEN_CMDS = (CMD_QRY_SIMLOCK_DATA, CMD_ACTIVE_SIMLOCK, CMD_DEACTIVE_RELATED)

RESP_OK = b"OK"
RESP_FAIL = b"Fail"
RESP_WAIT = b"Wait"
RESP_TEST = b"TEST"
RESP_ERROR_PWD = b"ERROR PWD"


def _crc_table() -> list[int]:
    poly = 0x8408
    table: list[int] = []
    for i in range(256):
        c = i
        for _ in range(8):
            c = (c >> 1) ^ poly if c & 1 else c >> 1
        table.append(c)
    return table


_CRC_TABLE = _crc_table()


def crc16_ppp(data: bytes, init: int = CRC_INIT) -> int:
    """Reflected CRC-16 (PPP/HDLC); matches diagd gen_hdlc table."""
    crc = init
    for byte in data:
        crc = _CRC_TABLE[(crc ^ byte) & 0xFF] ^ (crc >> 8)
    return crc & 0xFFFF


def fcs_bytes(payload: bytes) -> bytes:
    fcs = (~crc16_ppp(payload)) & 0xFFFF
    return bytes((fcs & 0xFF, (fcs >> 8) & 0xFF))


def _stuff(data: bytes) -> bytes:
    out = bytearray()
    for byte in data:
        if byte in (HDLC_FLAG, HDLC_ESCAPE):
            out.append(HDLC_ESCAPE)
            out.append(byte ^ HDLC_XOR)
        else:
            out.append(byte)
    return bytes(out)


def hdlc_frame(payload: bytes) -> bytes:
    """Flag + stuffed(payload || FCS_le) + flag."""
    body = payload + fcs_bytes(payload)
    return bytes([HDLC_FLAG]) + _stuff(body) + bytes([HDLC_FLAG])


def hdlc_unframe(frame: bytes) -> bytes | None:
    """Return payload (without FCS) if frame CRC residual is good."""
    if len(frame) < 4 or frame[0] != HDLC_FLAG or frame[-1] != HDLC_FLAG:
        return None
    raw = bytearray()
    escape = False
    for byte in frame[1:-1]:
        if escape:
            raw.append(byte ^ HDLC_XOR)
            escape = False
        elif byte == HDLC_ESCAPE:
            escape = True
        elif byte == HDLC_FLAG:
            return None
        else:
            raw.append(byte)
    if len(raw) < 2:
        return None
    if crc16_ppp(bytes(raw)) != HDLC_GOOD_FCS:
        return None
    return bytes(raw[:-2])


def build_cversion_payload(
    cmd: int,
    *,
    field: bytes = b"",
    flag: int = 0,
    size: int = DEFAULT_PAYLOAD_SIZE,
) -> bytes:
    if not 0 <= cmd <= 0xFF:
        raise ValueError("cmd out of range")
    if cmd in FORBIDDEN_CMDS:
        raise ValueError(f"cmd 0x{cmd:02x} is forbidden by lab policy")
    if len(field) > size - PAYLOAD_FIELD_OFFSET - 1:
        raise ValueError("field too long for payload")
    buf = bytearray(size)
    buf[0] = cmd & 0xFF
    buf[1] = flag & 0xFF
    buf[PAYLOAD_FIELD_OFFSET : PAYLOAD_FIELD_OFFSET + len(field)] = field
    return bytes(buf)


def build_telnet_unlock_payload(password: str) -> bytes:
    if len(password) != PASSWORD_LEN:
        raise ValueError(f"password must be exactly {PASSWORD_LEN} characters")
    if any(ord(ch) < 0x20 or ord(ch) > 0x7E for ch in password):
        raise ValueError("password must be printable ASCII")
    return build_cversion_payload(
        CMD_SET_DATALOCK_EX_TELNET,
        field=password.encode("ascii"),
        flag=1,
    )


@dataclass(frozen=True)
class CversionResponse:
    cmd: int
    flag: int
    text: str
    raw: bytes

    @property
    def ok(self) -> bool:
        return self.text == RESP_OK.decode()

    @property
    def wait_locked(self) -> bool:
        return self.text == RESP_WAIT.decode()


def parse_cversion_payload(payload: bytes) -> CversionResponse | None:
    if len(payload) <= PAYLOAD_FIELD_OFFSET:
        return None
    field = payload[PAYLOAD_FIELD_OFFSET:].split(b"\x00", 1)[0]
    try:
        text = field.decode("ascii", errors="replace")
    except Exception:
        text = ""
    return CversionResponse(
        cmd=payload[0],
        flag=payload[1] if len(payload) > 1 else 0,
        text=text,
        raw=payload,
    )
