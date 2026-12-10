import tempfile
import unittest
from pathlib import Path
from struct import pack

from routerlab.package import validate_cpio_roundtrip, validate_update_image
from routerlab.platforms.balong import PARTITION_MAGIC, PARTITION_TAG


def tiny_newc() -> bytes:
    name = b"a\0"
    fields = (1, 0o100644, 0, 0, 1, 0, 3, 0, 0, 0, 0, len(name), 0)
    header = b"070701" + b"".join(f"{value:08X}".encode() for value in fields) + name
    body = header + (b"\0" * ((-len(header)) % 4)) + b"xyz" + b"\0"
    trailer_name = b"TRAILER!!!\0"
    trailer_fields = (0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, len(trailer_name), 0)
    trailer = b"070701" + b"".join(f"{value:08X}".encode() for value in trailer_fields) + trailer_name
    trailer += b"\0" * ((-len(trailer)) % 4)
    return body + trailer


class PackageTests(unittest.TestCase):
    def test_cpio_roundtrip_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "WEBUI.bin"
            path.write_bytes(tiny_newc())
            result = validate_cpio_roundtrip(path)
            self.assertTrue(result["exact_match"])

    def test_validate_image_rejects_bad_size(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.bin"
            path.write_bytes(b"nope")
            with self.assertRaises(ValueError):
                validate_update_image(path, expected_sha256="0" * 64, expected_bytes=10)

    def test_balong_tag_required(self) -> None:
        # Minimal invalid image: magic without HWEW tag should fail inspect via validate path size gate first.
        header = bytearray(128)
        header[0:4] = pack("<I", 1)
        # Place a fake partition at 0x5c with wrong tag.
        offset = 0x5C
        header[offset:offset + 4] = pack("<I", PARTITION_MAGIC)
        header[offset + 4:offset + 8] = pack("<I", 98)
        header[offset + 8:offset + 12] = pack("<I", 1)
        header[offset + 12:offset + 20] = b"BADTAG!!"
        header[offset + 20:offset + 24] = pack("<I", 0x00110000)
        header[offset + 24:offset + 28] = pack("<I", 0)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.bin"
            data = bytes(header)
            path.write_bytes(data)
            from hashlib import sha256

            with self.assertRaises(ValueError):
                validate_update_image(path, sha256(data).hexdigest(), len(data), first_partition=0x5C)
            self.assertEqual(PARTITION_TAG, b"HWEW11.1")


if __name__ == "__main__":
    unittest.main()
