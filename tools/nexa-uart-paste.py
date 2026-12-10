#!/usr/bin/env python3
"""Print a short pasteable Channel C first-install snippet for the UART shell.

The Mac must already be serving HTTP/TFTP from .local/tftp-channel-c
(`python3 tools/nexa-bringup.py --serve-http`). This does not contact the router.
"""

from __future__ import annotations

import argparse
from pathlib import Path


def default_dist() -> Path:
    channel_c = Path(".local/tftp-channel-c")
    if (channel_c / "nexa-channel-c-bootstrap.sh").exists() or list(
        channel_c.glob("nexa-router-os-*.tar.gz")
    ):
        return channel_c
    return Path("prototypes/nexa-router-os/dist")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--mac-ip",
        required=True,
        help="Mac LAN/Wi-Fi address reachable from the router",
    )
    ap.add_argument("--tftp-port", type=int, default=6969)
    ap.add_argument("--http-port", type=int, default=8089)
    ap.add_argument(
        "--dist",
        type=Path,
        default=None,
        help="serve root (default: .local/tftp-channel-c if present)",
    )
    args = ap.parse_args()
    dist = (args.dist or default_dist()).resolve()
    print("# Paste into UART shell after Login success (Channel C approved).")
    print(f"# On Mac: python3 tools/nexa-bringup.py --mac-ip {args.mac_ip} --serve-http")
    print(f"# Root: {dist}")
    print()
    print("mkdir -p /online")
    print(
        f"busybox tftp -g -r nexa-channel-c-bootstrap.sh -l /online/boot.sh "
        f"{args.mac_ip} {args.tftp_port} || "
        f"busybox wget -O /online/boot.sh "
        f"http://{args.mac_ip}:{args.http_port}/nexa-channel-c-bootstrap.sh"
    )
    print(f"busybox sh /online/boot.sh {args.mac_ip}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
