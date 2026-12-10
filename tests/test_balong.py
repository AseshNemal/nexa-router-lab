import tempfile
import unittest
from pathlib import Path
from struct import pack

from routerlab.platforms.balong import (
    MIN_HEADER_BYTES,
    PARTITION_MAGIC,
    PARTITION_TAG,
    build_checksum_block,
    crc16,
    reconstruct_image,
    rebuild_header,
)


def make_partition(code: int, payload: bytes, blocksize: int = 16) -> bytes:
    header = bytearray(MIN_HEADER_BYTES)
    header[0:4] = pack("<I", PARTITION_MAGIC)
    header[8:12] = pack("<I", 1)
    header[12:20] = PARTITION_TAG
    header[20:24] = pack("<I", code)
    header[24:28] = pack("<I", len(payload))
    header[28:44] = b"2026.01.01\0\0\0\0\0\0"
    header[44:60] = b"00:00:00\0\0\0\0\0\0\0\0"
    header[60:92] = b":TEST:1.0\0" + b"\0" * 22
    header[94:98] = pack("<I", blocksize)
    checksum = build_checksum_block(payload, blocksize)
    return rebuild_header(bytes(header), checksum) + payload


class BalongTests(unittest.TestCase):
    def test_crc16_known_vector(self) -> None:
        # Empty buffer: init 0xffff then final bitwise NOT => 0.
        self.assertEqual(crc16(b""), 0)
        self.assertEqual(crc16(b"123456789"), 0x906E)

    def test_reconstruct_synthetic_image(self) -> None:
        prefix = bytes([0x0D]) + b"\0" * 0x5B
        part = make_partition(0x00110000, b"abcdefghijklmnop")
        image = prefix + part
        image += b"\0" * ((-len(image)) % 4)
        rebuilt, report = reconstruct_image(image)
        self.assertTrue(report["all_header_crc_ok"])
        self.assertTrue(report["all_checksum_blocks_ok"])
        self.assertTrue(report["exact_match"])
        self.assertEqual(rebuilt, image)

    def test_checksum_block_size(self) -> None:
        payload = b"x" * 40
        block = build_checksum_block(payload, 16)
        self.assertEqual(len(block), 6)


if __name__ == "__main__":
    unittest.main()
