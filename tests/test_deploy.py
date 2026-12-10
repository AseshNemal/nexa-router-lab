import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from routerlab.deploy import (
    KNOWN_OFFLINE_21_321_SHA256,
    assess_nexa_on_device_preflight,
    assess_rollback_readiness,
    register_rollback_image,
)


class DeployTests(unittest.TestCase):
    def test_nexa_preflight_reports_stage_and_blockers(self) -> None:
        repo = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            report = assess_nexa_on_device_preflight(repo, Path(tmp))
        self.assertFalse(report["deployable"])
        self.assertFalse(report["on_device_install_authorized"])
        self.assertIn("rollback_image_not_ready", report["blockers"])
        # Stage tarball from the real repo should satisfy package presence when dist/ exists.
        dist = repo / "prototypes" / "nexa-router-os" / "dist"
        if dist.is_dir() and any(dist.glob("nexa-router-os-*.tar.gz")):
            self.assertTrue(report["stage_package"]["ok"], report["stage_package"])
            self.assertIn("scripts/nexa-install.sh", report["stage_package"]["present"])

    def test_register_rollback_rejects_21_321_trap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            payload = b"NEXA-TRAP-REGISTER" * 80000
            path = root / "trap.BIN"
            path.write_bytes(payload)
            digest = hashlib.sha256(payload).hexdigest()
            report = register_rollback_image(
                root,
                path,
                offline_sample_sha256=digest,
            )
            self.assertFalse(report["registered"])
            self.assertFalse(report["rollback_image_ready"])
            self.assertIn("21.321", report["reason"])

    def test_rollback_readiness_accepts_registry_entry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            acquire = root / "firmware-acquire" / "huawei-b310s-925-slt-21.333" / "21.333.01.32.1226"
            acquire.mkdir(parents=True)
            payload = b"NEXA-REGISTERED-ROLLBACK" * 90000
            path = acquire / "B310s-925_UPDATE_21.333.01.32.1226.BIN"
            path.write_bytes(payload)
            digest = hashlib.sha256(payload).hexdigest()
            registry = root / "rollback-registry.json"
            registry.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "entries": [
                            {
                                "device_id": "huawei-b310s-925-slt-21.333",
                                "software_version": "21.333.01.32.1226",
                                "path": str(path),
                                "bytes": len(payload),
                                "sha256": digest,
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            report = assess_rollback_readiness(root)
            self.assertTrue(report["rollback_image_ready"])
            self.assertGreaterEqual(report["acceptable_count"], 1)

    def test_rollback_readiness_flags_21_321_trap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            acquire = root / "firmware-acquire" / "trap"
            acquire.mkdir(parents=True)
            # Minimal file large enough to be scanned, contents hash to a fake
            # value unless we inject the known digest via a stub path name check.
            payload = b"NEXA-TRAP-TEST" * 80000
            path = acquire / "NOT-21.333-is-21.321-reconstructed-unmodified.BIN"
            path.write_bytes(payload)
            digest = hashlib.sha256(payload).hexdigest()
            report = assess_rollback_readiness(
                root,
                offline_sample_sha256=digest,
            )
            self.assertFalse(report["rollback_image_ready"])
            self.assertGreaterEqual(report["trap_count"], 1)
            self.assertTrue(
                any(row["matches_known_21_321_sample"] for row in report["candidates"])
            )

    def test_known_offline_digest_constant(self) -> None:
        self.assertEqual(len(KNOWN_OFFLINE_21_321_SHA256), 64)


if __name__ == "__main__":
    unittest.main()
