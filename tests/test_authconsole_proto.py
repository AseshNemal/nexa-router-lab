"""Unit tests for offline authconsole password digest model."""

from __future__ import annotations

import hashlib
import unittest

from routerlab.authconsole_proto import (
    expected_digest,
    password_matches_nv,
    salt_is_blank,
)


class AuthconsoleProtoTests(unittest.TestCase):
    def test_blank_salt_is_sha256_password(self) -> None:
        nv = bytes(128)
        pw = "abcdefgh"
        dig = expected_digest(pw, nv)
        self.assertEqual(dig, hashlib.sha256(pw.encode()).digest())
        self.assertTrue(salt_is_blank(nv))

    def test_blank_salt_match_when_digest_stored(self) -> None:
        pw = "Test1234"
        dig = hashlib.sha256(pw.encode()).digest()
        nv = dig + bytes(96)
        self.assertTrue(password_matches_nv(pw, nv))
        self.assertFalse(password_matches_nv("Test1235", nv))

    def test_salted_path(self) -> None:
        pw = "Salted01"
        salt = bytes(range(64))
        first = hashlib.sha256(pw.encode()).digest()
        dig = hashlib.sha256(first + salt).digest()
        nv = dig + bytes(32) + salt  # [0:32]=dig, [32:64]=pad, [64:128]=salt
        self.assertFalse(salt_is_blank(nv))
        self.assertEqual(expected_digest(pw, nv), dig)
        self.assertTrue(password_matches_nv(pw, nv))

    def test_rejects_wrong_length(self) -> None:
        nv = bytes(128)
        with self.assertRaises(ValueError):
            expected_digest("admin", nv)  # WebUI password — too short
        with self.assertRaises(ValueError):
            expected_digest("123456789", nv)


if __name__ == "__main__":
    unittest.main()
