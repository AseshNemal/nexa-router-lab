#!/usr/bin/env python3
"""Compatibility wrapper. Prefer: python3 -B -m routerlab --device ... --extract RUN IMAGE."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from routerlab.devices import huawei_b310s_925_slt


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Deprecated wrapper around routerlab extraction. Use python3 -B -m routerlab."
    )
    parser.add_argument("image", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
        "--device",
        choices=[huawei_b310s_925_slt.DEVICE],
        default=huawei_b310s_925_slt.DEVICE,
    )
    args = parser.parse_args()
    print(
        "firmware_extract.py is retained for compatibility; prefer python3 -B -m routerlab",
        file=sys.stderr,
    )
    device = huawei_b310s_925_slt
    report = device.inspect(args.image)
    if report["kind"] != "update-image":
        parser.exit(1, "Extraction stopped: standalone update image required\n")
    args.output.mkdir(mode=0o700, parents=False, exist_ok=False)
    try:
        device.extract(args.image, args.output, report)
        (args.output / "architecture.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )
    except (OSError, ValueError) as error:
        parser.exit(1, f"Extraction stopped: {error}\n")
    print(f"Extracted {len(report['partitions'])} partitions; report: {args.output / 'architecture.json'}")


if __name__ == "__main__":
    main()
