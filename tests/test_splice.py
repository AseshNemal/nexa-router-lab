import tempfile
import unittest
from pathlib import Path
from struct import pack

from routerlab.platforms.balong import (
    MIN_HEADER_BYTES,
    PARTITION_MAGIC,
    PARTITION_TAG,
    build_checksum_block,
    parse_partitions,
    rebuild_header,
    splice_partition_payload,
)
from routerlab.diagnostics import diagnose_router
from routerlab.splice import webui_only_dry_run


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


class SpliceTests(unittest.TestCase):
    def test_webui_splice_preserves_other_partitions(self) -> None:
        prefix = bytes([0x0D]) + b"\0" * 0x5B
        fastboot = make_partition(0x00110000, b"BOOT" + b"\0" * 12)
        webui = make_partition(0x005B0000, b"070701" + b"OLD" + b"\0" * 9)
        image = prefix + fastboot
        image += b"\0" * ((-len(image)) % 4)
        image += webui
        image += b"\0" * ((-len(image)) % 4)
        new_payload = b"070701" + b"NEWWEB" + b"\0" * 6
        rebuilt, report = splice_partition_payload(image, 0x005B0000, new_payload)
        self.assertFalse(report["deployable"])
        self.assertTrue(report["all_header_crc_ok"])
        self.assertTrue(report["all_checksum_blocks_ok"])
        self.assertTrue(report["cryptographic_metadata_preserved"])
        untouched = [row for row in report["partitions"] if not row["replaced"]]
        self.assertTrue(all(row["payload_identical"] and row["header_identical"] for row in untouched))
        validated = parse_partitions(rebuilt)
        self.assertEqual(validated[-1].payload, new_payload)
        # Fastboot payload bytes unchanged.
        self.assertEqual(validated[0].payload, b"BOOT" + b"\0" * 12)

    def test_dry_run_writes_marker(self) -> None:
        prefix = bytes([0x0D]) + b"\0" * 0x5B
        webui = make_partition(0x005B0000, b"070701" + b"OLD" + b"\0" * 9)
        image = prefix + webui
        with tempfile.TemporaryDirectory() as tmp:
            original = Path(tmp) / "orig.bin"
            payload = Path(tmp) / "WEBUI.bin"
            out = Path(tmp) / "out.bin"
            report_path = Path(tmp) / "report.json"
            original.write_bytes(image)
            payload.write_bytes(b"070701" + b"NEW" + b"\0" * 9)
            report = webui_only_dry_run(original, payload, out, report_path)
            self.assertTrue(out.is_file())
            self.assertTrue((out.parent / "NON-DEPLOYABLE").is_file())
            self.assertFalse(report["deployable"])

    def test_diagnose_rejects_public_hosts(self) -> None:
        with self.assertRaises(ValueError):
            diagnose_router("http://example.com/")

    def test_compare_live_to_sample_mismatch(self) -> None:
        from routerlab.diagnostics import compare_live_to_sample
        from routerlab.devices import zlt_s50

        result = compare_live_to_sample(
            {
                "protocol": "cgi_http",
                "device_name": "ZLT S50",
                "software_version": "1.11.6",
                "hardware_version": "TZ7.823.395",
            },
            expected_device="B310s-925",
            expected_firmware="21.321.03.01.1226",
            expected_hardware="WL1B310CM",
        )
        self.assertFalse(result["compatible_with_offline_sample"])
        self.assertTrue("MISMATCH" in result["verdict"] or "PARTIAL" in result["verdict"])

        zlt = zlt_s50.match_live_summary(
            {
                "protocol": "cgi_http",
                "device_name": "ZLT S50",
                "software_version": "1.11.6",
                "hardware_version": "TZ7.823.395",
                "board_type": "ZLT S50",
            }
        )
        self.assertTrue(zlt["compatible_with_adapter_baseline"])
        self.assertEqual(zlt["device_id"], "zlt-s50")

    def test_live_21_333_adapter_matches_hardware(self) -> None:
        from routerlab.devices import huawei_b310s_925_slt_21_333

        result = huawei_b310s_925_slt_21_333.match_live_summary(
            {
                "protocol": "huawei_api",
                "device_name": "B310s-925",
                "software_version": "21.333.01.32.1226",
                "hardware_version": "WL1B310CM01",
                "webui_version": "17.100.09.00.03",
            }
        )
        self.assertTrue(result["compatible_with_adapter_baseline"])
        self.assertFalse(result["compatible_with_offline_sample"])
        self.assertFalse(result["offline_firmware_sample_registered"])
        self.assertEqual(result["device_id"], "huawei-b310s-925-slt-21.333")


if __name__ == "__main__":
    unittest.main()
