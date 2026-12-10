import tempfile
import unittest
from pathlib import Path
from struct import pack

from routerlab.acquire import (
    AcquireTarget,
    ONLINE_UPDATE_STATUS_NAMES,
    inspect_candidate_bytes,
    registration_snippet,
    verify_candidate_file,
    _is_paid_url,
)
from routerlab.platforms.balong import (
    MIN_HEADER_BYTES,
    PARTITION_MAGIC,
    PARTITION_TAG,
    build_checksum_block,
    rebuild_header,
)


def _partition(code: int, payload: bytes, version: bytes, blocksize: int = 16) -> bytes:
    header = bytearray(MIN_HEADER_BYTES)
    header[0:4] = pack("<I", PARTITION_MAGIC)
    header[8:12] = pack("<I", 1)
    header[12:20] = PARTITION_TAG
    header[20:24] = pack("<I", code)
    header[24:28] = pack("<I", len(payload))
    header[28:44] = b"2020.01.01\0\0\0\0\0\0"
    header[44:60] = b"00:00:00\0\0\0\0\0\0\0\0"
    header[60:92] = version.ljust(32, b"\0")[:32]
    checksum = build_checksum_block(payload, blocksize)
    header[94:98] = pack("<I", blocksize)
    return rebuild_header(bytes(header), checksum) + payload


def _image_with_markers(version: str, product: str, hardware: str) -> bytes:
    payload = (
        b"PAD" + product.encode() + b"|" + version.encode() + b"|" + hardware.encode() + b"PAD"
    )
    payload = payload.ljust(64, b"\0")
    prefix = bytes([0x0D]) + b"\0" * 0x5B
    part = _partition(0x00110000, payload, b":FW:" + version.encode()[:24])
    image = prefix + part
    image += b"\0" * ((-len(image)) % 4)
    return image


class AcquireTests(unittest.TestCase):
    def test_rejects_paid_hosts(self) -> None:
        self.assertTrue(_is_paid_url("https://www.unlockmyrouter.com/foo.bin"))
        self.assertFalse(_is_paid_url("http://update.hicloud.com:8180/TDS/data/files/x.BIN"))
        self.assertFalse(_is_paid_url("https://3ginfo.ru/downloads2204.html"))

    def test_online_update_status_13_is_querying_failed(self) -> None:
        self.assertEqual(ONLINE_UPDATE_STATUS_NAMES[13], "UPDATE_STATUS_QUERYING_FAILED")
        self.assertEqual(ONLINE_UPDATE_STATUS_NAMES[10], "UPDATE_STATUS_IDLE")
        self.assertEqual(ONLINE_UPDATE_STATUS_NAMES[14], "UPDATE_UP_TO_DATE")


    def test_verify_matching_candidate(self) -> None:
        target = AcquireTarget(
            device_id="test-device",
            product_name="B310s-925",
            software_version="21.333.01.32.1226",
            hardware_revision="WL1B310CM01",
            hardware_family="WL1B310CM",
            expected_filename="B310s-925_UPDATE_21.333.01.32.1226.BIN",
            release_aliases=("V200R001B333D01SP32C1226",),
        )
        data = _image_with_markers(
            "21.333.01.32.1226",
            "B310s-925",
            "WL1B310CM01",
        )
        report = inspect_candidate_bytes(data, target)
        self.assertTrue(report["balong_parse_ok"])
        self.assertTrue(report["all_header_crc_ok"])
        self.assertTrue(report["all_checksum_blocks_ok"])
        self.assertTrue(report["version_string_match"])
        self.assertTrue(report["product_name_present"])
        self.assertTrue(report["compatible"])
        snippet = registration_snippet(target, report)
        self.assertIsNotNone(snippet)
        self.assertEqual(snippet["size"], len(data))

    def test_reject_wrong_version(self) -> None:
        target = AcquireTarget(
            device_id="test-device",
            product_name="B310s-925",
            software_version="21.333.01.32.1226",
            hardware_revision="WL1B310CM01",
            hardware_family="WL1B310CM",
            expected_filename="B310s-925_UPDATE_21.333.01.32.1226.BIN",
        )
        data = _image_with_markers("21.321.03.01.1226", "B310s-925", "WL1B310CM")
        report = inspect_candidate_bytes(data, target)
        self.assertFalse(report["compatible"])
        self.assertFalse(report["version_string_match"])
        self.assertIsNone(registration_snippet(target, report))

    def test_verify_candidate_file_roundtrip(self) -> None:
        target = AcquireTarget(
            device_id="test-device",
            product_name="B310s-925",
            software_version="21.333.01.32.1226",
            hardware_revision="WL1B310CM01",
            hardware_family="WL1B310CM",
            expected_filename="B310s-925_UPDATE_21.333.01.32.1226.BIN",
        )
        data = _image_with_markers("21.333.01.32.1226", "B310s-925", "WL1B310CM01")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "candidate.BIN"
            path.write_bytes(data)
            report = verify_candidate_file(path, target)
            self.assertTrue(report["compatible"])
            self.assertEqual(report["bytes"], len(data))


if __name__ == "__main__":
    unittest.main()
