import importlib.util
import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
NEXA_OS = ROOT / "prototypes" / "nexa-router-os"


def _load_runner():
    path = ROOT / "tools" / "run-arm32-freestanding.py"
    spec = importlib.util.spec_from_file_location("run_arm32_freestanding", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class RunArm32Tests(unittest.TestCase):
    def test_nexa_probe_emulates(self) -> None:
        try:
            import unicorn  # noqa: F401
        except ImportError:
            self.skipTest("unicorn not installed")
        elf = NEXA_OS / "bin" / "nexa-probe-arm32"
        if not elf.is_file():
            self.skipTest("nexa-probe-arm32 not built")
        runner = _load_runner()
        report = runner.run_elf(elf)
        self.assertEqual(report["exit_code"], 0)
        self.assertIn("Nexa Router OS probe", report["stdout"])
        self.assertFalse(report["on_device"])

    def test_stage_verify_script_passes_latest_tarball(self) -> None:
        script = NEXA_OS / "scripts" / "nexa-verify-stage.sh"
        self.assertTrue(script.is_file())
        dist = NEXA_OS / "dist"
        tarballs = sorted(dist.glob("nexa-router-os-*.tar.gz")) if dist.is_dir() else []
        if not tarballs:
            self.skipTest("no stage tarball in dist/")
        proc = subprocess.run(
            ["sh", str(script), str(tarballs[-1])],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("fail=0", proc.stdout)


if __name__ == "__main__":
    unittest.main()
