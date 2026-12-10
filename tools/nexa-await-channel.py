#!/usr/bin/env python3
"""Wait for a native-exec channel, then print the exact install commands.

Polls (read-only):
  - TCP 22/23/8023/5555 on the router
  - Host USB serial nodes (cu.usb* / Huawei-like)

Never sends passwords, never flashes. When a channel appears, rebuilds the
stage tarball check, optionally starts TFTP, and prints on-device commands.
"""

from __future__ import annotations

import argparse
import json
import socket
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.nexa_watch_usb_helpers import classify_serial_nodes, list_serial_nodes  # type: ignore


def _list_serial() -> list[str]:
    # Inline to avoid import path issues if helper module absent.
    nodes: list[str] = []
    parent = Path("/dev")
    for suffix in ("cu.*", "tty.usb*", "tty.usbmodem*", "tty.HUAWEI*"):
        nodes.extend(str(p) for p in parent.glob(suffix))
    return sorted(set(nodes))


def _interesting(nodes: list[str]) -> list[str]:
    import re

    pat = re.compile(r"(usb|usbmodem|usbserial|SLAB|Huawei|HUAWEI|wchusb)", re.I)
    return [n for n in nodes if pat.search(n)]


def probe_shell(host: str, ports: tuple[int, ...], timeout: float = 0.6) -> list[int]:
    open_ports: list[int] = []
    for port in ports:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        try:
            if sock.connect_ex((host, port)) == 0:
                open_ports.append(port)
        finally:
            sock.close()
    return open_ports


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="192.168.1.1")
    parser.add_argument("--interval", type=float, default=5.0)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--serve-tftp", action="store_true")
    parser.add_argument("--tftp-port", type=int, default=6969)
    args = parser.parse_args()

    ports = (22, 23, 8023, 5555)
    workspace = ROOT / ".local"
    workspace.mkdir(mode=0o700, parents=True, exist_ok=True)
    dist = ROOT / "prototypes" / "nexa-router-os" / "dist"

    print(
        f"nexa-await-channel: host={args.host} ports={list(ports)} "
        f"usb=yes interval={args.interval}s",
        flush=True,
    )
    print(
        "Waiting for shell TCP or Mac USB serial. "
        "Plug router USB→Mac if using Channel C.",
        flush=True,
    )

    while True:
        open_ports = probe_shell(args.host, ports)
        nodes = _list_serial()
        usb = _interesting(nodes)
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        payload = {
            "timestamp": stamp,
            "open_ports": open_ports,
            "usb_interesting": usb,
            "usb_all": nodes,
        }
        (workspace / "await-channel.json").write_text(
            json.dumps(payload, indent=2) + "\n", encoding="utf-8"
        )

        if open_ports or usb:
            print(f"{stamp} CHANNEL {payload}", flush=True)
            # Ensure stage exists
            subprocess.run(
                ["make", "-C", str(ROOT / "prototypes" / "nexa-router-os"), "host-scripts-check"],
                check=False,
            )
            tarballs = sorted(dist.glob("nexa-router-os-*.tar.gz"))
            latest = tarballs[-1] if tarballs else None
            print("\n=== Next commands ===", flush=True)
            if open_ports:
                print(f"# Shell TCP open: {open_ports}", flush=True)
                print(
                    f"# On Mac: python3 tools/nexa-tftp-serve.py "
                    f"--root prototypes/nexa-router-os/dist --port {args.tftp_port}",
                    flush=True,
                )
                if latest:
                    print(
                        f"# On device: tftp -g -r {latest.name} -l /online/nexa.tgz "
                        f"<mac-lan-ip> {args.tftp_port}",
                        flush=True,
                    )
                    print(
                        "# On device: cd /online && tar -xzf nexa.tgz && "
                        "STAGE_TGZ=/online/nexa.tgz sh nexa/scripts/nexa-post-shell.sh",
                        flush=True,
                    )
            if usb:
                print(f"# USB serial nodes: {usb}", flush=True)
                print(
                    "# Open a serial terminal (typically 115200 8N1), then authconsole.",
                    flush=True,
                )
                print(
                    "# Do NOT guess passwords. Explicit Channel C approval required.",
                    flush=True,
                )
                print(
                    f"# After shell: same TFTP + nexa-post-shell.sh as above "
                    f"(latest stage: {latest.name if latest else 'build first'}).",
                    flush=True,
                )
            if args.serve_tftp and latest:
                print(f"Starting TFTP on :{args.tftp_port} …", flush=True)
                os_exec = [
                    sys.executable,
                    str(ROOT / "tools" / "nexa-tftp-serve.py"),
                    "--root",
                    str(dist),
                    "--port",
                    str(args.tftp_port),
                ]
                raise SystemExit(subprocess.call(os_exec))
            return 0

        print(f"{stamp} waiting (shell closed, no CPE USB serial)", flush=True)
        if args.once:
            return 1
        time.sleep(max(1.0, args.interval))


if __name__ == "__main__":
    raise SystemExit(main())
