"""Offline model of B310s-925 authconsole password verification.

Derived from static Thumb analysis of APP/bin/authconsole (21.321 sample):
NV_Read(0x22), optional salt at NV[64:128], SHA-256, memcmp to NV[0:32].

This module never talks to the router and never searches for passwords.
It only checks a *known* 8-character candidate against an operator-supplied
128-byte NV item dump (for example from an authorized maintenance export).
"""

from __future__ import annotations

import hashlib


NV_ITEM = 0x22
NV_LEN = 128
PASSWORD_LEN = 8


def normalize_password(password: str) -> bytes:
    raw = password.encode("ascii", errors="strict")
    if len(raw) != PASSWORD_LEN:
        raise ValueError(f"password must be exactly {PASSWORD_LEN} ASCII characters")
    if any(b < 0x20 or b > 0x7E for b in raw):
        raise ValueError("password must be printable ASCII")
    return raw


def salt_is_blank(nv_item: bytes) -> bool:
    if len(nv_item) < 96:
        raise ValueError("nv_item must be at least 96 bytes")
    return all(b == 0 for b in nv_item[64:96])


def expected_digest(password: str, nv_item: bytes) -> bytes:
    """Return the 32-byte digest authconsole would compare to nv_item[0:32]."""
    pw = normalize_password(password)
    if len(nv_item) < NV_LEN:
        raise ValueError(f"nv_item must be at least {NV_LEN} bytes")
    if salt_is_blank(nv_item):
        return hashlib.sha256(pw).digest()
    first = hashlib.sha256(pw).digest()
    material = first + nv_item[64:128]
    return hashlib.sha256(material).digest()


def password_matches_nv(password: str, nv_item: bytes) -> bool:
    digest = expected_digest(password, nv_item)
    return digest == nv_item[0:32]
