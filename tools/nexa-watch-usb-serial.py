#!/usr/bin/env python3
"""Watch the host for USB-UART / Huawei serial nodes (channel C).

Read-only. Does not open the port or send passwords.

Use when attaching a **3.3 V USB-UART** after case-open (preferred on this SKU
— no exterior USB data jack), or a soldered PCUI cable. Generic adapters often
appear as cu.usbserial-* / cu.SLAB_* / cu.wchusbserial*.

authconsole: password must be exactly 8 characters (NV 0x22 + SHA-256);
WebUI admin password will not work. Wrong tries → reboot.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

INTERESTING = re.compile(
    r"(usb|serial|usbmodem|usbserial|SLAB|Huawei|HUAWEI|wchusb|cu\.usb)",
    re.I,
)


def list_serial_nodes() -> list[str]:
    nodes: list[str] = []
    for pattern in ("/dev/cu.*", "/dev/tty.usb*", "/dev/tty.usbmodem*", "/dev/tty.HUAWEI*"):
        # Path.glob needs parent
        parent = Path("/dev")
        suffix = pattern.split("/")[-1]
        nodes.extend(str(p) for p in parent.glob(suffix))
    return sorted(set(nodes))


def classify(nodes: list[str]) -> dict:
    interesting = [n for n in nodes if INTERESTING.search(n)]
    boring = [n for n in nodes if n not in interesting]
    return {
        "interesting": interesting,
        "other": boring,
        "huawei_like": [n for n in interesting if re.search(r"huawei|12d1|usbmodem", n, re.I)],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=float, default=2.0)
    parser.add_argument(
        "--workspace",
        type=Path,
        default=None,
        help="write snapshot JSON under workspace (default <repo>/.local)",
    )
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[1]
    workspace = args.workspace or (repo / ".local")
    workspace.mkdir(mode=0o700, parents=True, exist_ok=True)

    previous: set[str] = set()
    while True:
        nodes = list_serial_nodes()
        info = classify(nodes)
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        added = sorted(set(nodes) - previous)
        removed = sorted(previous - set(nodes))
        report = {
            "schema_version": 1,
            "mode": "usb_serial_watch",
            "timestamp": now,
            "nodes": info,
            "added": added,
            "removed": removed,
            "policy": [
                "Read-only watch — does not open serial or submit passwords.",
                "authconsole wrong-password lockout requires device reboot.",
                "Requires explicit channel-C approval before interactive console use.",
            ],
            "offline_device_paths": [
                "/dev/ttyHSUSB0",
                "/dev/ttyHS0",
                "/dev/ttyHSL1",
                "/dev/appvcom",
                "ttyGS1 (gadget)",
            ],
        }
        out = workspace / "usb-serial-watch.json"
        out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        out.chmod(0o600)
        print(
            json.dumps(
                {
                    "timestamp": now,
                    "interesting": info["interesting"],
                    "huawei_like": info["huawei_like"],
                    "added": added,
                    "removed": removed,
                    "written": str(out),
                }
            )
        )
        sys.stdout.flush()
        if info["huawei_like"]:
            return 0
        if args.once:
            return 1 if not info["interesting"] else 0
        previous = set(nodes)
        time.sleep(args.interval)


if __name__ == "__main__":
    raise SystemExit(main())
