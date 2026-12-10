import tempfile
import unittest
from pathlib import Path

from routerlab.analyze import analyze_extraction
from routerlab.extend import _parse_ptable_lengths, analyze_extension_surface
from routerlab.platforms.balong import classify_payload


class AnalyzeTests(unittest.TestCase):
    def test_classify_payloads(self) -> None:
        self.assertEqual(classify_payload("System", b"070701" + b"0" * 20)["format"], "CPIO newc")
        self.assertEqual(classify_payload("k", b"KERNEL" + b"\0" * 8)["format"], "Huawei KERNEL wrapper")
        self.assertEqual(classify_payload("v", b"VXWORKS" + b"\0" * 8)["format"], "VXWORKS-tagged image")

    def test_analyze_and_extension_on_empty_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp) / "run"
            run.mkdir()
            (run / "WEBUI.bin").write_bytes(b"070701trailer-placeholder"[:6] + b"0" * 10)
            # Provide a valid-enough tiny CPIO for classify only; analyze just reads bins.
            (run / "WEBUI.bin").write_bytes(b"070701" + b"0" * 20)
            (run / "Kernel_R11.bin").write_bytes(b"KERNEL" + b"\0" * 32)
            report = analyze_extraction(run)
            self.assertEqual(report["partitions"][0]["name"], "Kernel_R11")
            ext = analyze_extension_surface(run)
            self.assertEqual(ext["abi"]["arch"], "ARM")
            self.assertEqual(ext["simlock"]["authorized_unlock_status"], "unverified")

    def test_ptable_userdata_length_from_offline_sample(self) -> None:
        root = Path(__file__).resolve().parents[1]
        ptable = root / ".local" / "b310s-925-21.321.03.01.1226" / "M3Boot-ptable.bin"
        if not ptable.is_file():
            self.skipTest("offline extraction ptable not present")
        lengths = _parse_ptable_lengths(ptable)
        self.assertEqual(lengths.get("userdata"), 10 * 1024 * 1024)
        self.assertEqual(lengths.get("online"), 180 * 1024 * 1024)


if __name__ == "__main__":
    unittest.main()
