import json
import stat
import tempfile
import unittest
from pathlib import Path

from routerlab.cpio import extract_newc, rebuild_newc_from_tree
from routerlab.deploy import assess_deployment_readiness
from routerlab.overlay import apply_overlays, create_experiment, rebuild_experimental_partitions, seed_overlay_from_directory
from routerlab.trust import analyze_trust_chain, compare_payloads


def record(name: str, payload: bytes = b"", mode: int = stat.S_IFREG | 0o644, links: int = 1) -> bytes:
    raw_name = name.encode() + b"\0"
    fields = (1, mode, 0, 0, links, 0, len(payload), 0, 0, 0, 0, len(raw_name), 0)
    header = b"070701" + b"".join(f"{value:08X}".encode() for value in fields) + raw_name
    return header + (b"\0" * ((-len(header)) % 4)) + payload + (b"\0" * ((-len(payload)) % 4))


def archive(*records: bytes) -> bytes:
    return b"".join(records) + record("TRAILER!!!", mode=0, links=1)


class OverlayTests(unittest.TestCase):
    def test_experiment_overlay_rebuild_and_block_deploy(self) -> None:
        data = archive(
            record("WebApp", mode=stat.S_IFDIR | 0o755),
            record("WebApp/common", mode=stat.S_IFDIR | 0o755),
            record("WebApp/common/html", mode=stat.S_IFDIR | 0o755),
            record("WebApp/common/html/home.html", b"home"),
        )
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "run"
            base.mkdir()
            (base / "WEBUI.bin").write_bytes(data)
            extract_newc(data, base / "WEBUI")
            exp = Path(tmp) / "exp"
            create_experiment(base, exp, partitions=("WEBUI",))
            overlay = Path(tmp) / "overlay"
            page = overlay / "WebApp/common/html/nexa-info.html"
            page.parent.mkdir(parents=True)
            page.write_text("<html>nexa</html>", encoding="utf-8")
            seed_overlay_from_directory(exp, "WEBUI", overlay)
            applied = apply_overlays(exp)
            self.assertEqual(applied["changed_files"], 1)
            rebuilt = rebuild_experimental_partitions(exp, base)
            self.assertFalse(rebuilt["deployable"])
            self.assertTrue(rebuilt["partitions"][0]["crc"]["self_consistent"])
            self.assertFalse(rebuilt["partitions"][0]["comparison"]["identical"])
            experimental = (exp / "experimental/WEBUI.bin").read_bytes()
            self.assertIn(b"nexa", experimental)
            readiness = assess_deployment_readiness(experiment=exp, trust_report={"all_partition_crc_ok": True})
            self.assertTrue(readiness["blocked"])
            self.assertFalse(readiness["deployable"])

    def test_trust_report_marks_non_crypto_crc(self) -> None:
        report = analyze_trust_chain()
        mechanisms = {row["layer"]: row["cryptographic"] for row in report["layers"]}
        self.assertFalse(mechanisms["per_partition_payload_crc_block"])
        self.assertTrue(mechanisms["embedded_digital_signature"])
        self.assertFalse(report["deployable"])

    def test_compare_payloads(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            left = Path(tmp) / "a.bin"
            right = Path(tmp) / "b.bin"
            left.write_bytes(b"abc")
            right.write_bytes(b"abd")
            report = compare_payloads(left, right)
            self.assertFalse(report["identical"])
            self.assertFalse(report["deployable"])


if __name__ == "__main__":
    unittest.main()
