"""Offline firmware inspection and extraction CLI."""

import argparse
import json
from pathlib import Path
import re
import shutil
from zipfile import BadZipFile

from routerlab.devices import huawei_b310s_925_slt

DEVICES = {huawei_b310s_925_slt.DEVICE: huawei_b310s_925_slt}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", required=True, choices=DEVICES)
    parser.add_argument("input", type=Path)
    parser.add_argument("--extract", metavar="RUN", help="extract to a new .local/RUN directory")
    args = parser.parse_args()
    try:
        device = DEVICES[args.device]
        report = device.inspect(args.input)
        if args.extract is not None:
            if report["kind"] != "update-image":
                raise ValueError("extraction requires the standalone update image")
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", args.extract):
                raise ValueError("start the run name with a letter or digit and use at most 64 ASCII letters, digits, dots, hyphens or underscores")
            workspace = Path(__file__).resolve().parents[1] / ".local"
            workspace.mkdir(mode=0o700, exist_ok=True)
            if workspace.is_symlink():
                raise ValueError(".local must be a private directory, not a symlink")
            destination = workspace / args.extract
            destination.mkdir(mode=0o700)
            try:
                device.extract(args.input, destination, report)
                (destination / "architecture.json").write_text(
                    json.dumps(report, indent=2) + "\n", encoding="utf-8"
                )
            except BaseException:
                shutil.rmtree(destination)
                raise
    except (OSError, ValueError, BadZipFile) as error:
        parser.exit(1, f"Inspection failed: {error}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
