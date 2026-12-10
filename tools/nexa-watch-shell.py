#!/usr/bin/env python3
"""Poll the live B310s for an approved native-exec shell channel.

Watches TCP 8023 (diagd telnetd target) plus stock 22/23/5555. Optionally
refreshes --nexa-preflight JSON. Never logs in, never posts unlock/NV/flash.

Ctrl-C to stop. Intended for use after operator approval while waiting for
telnetd to appear.
"""

from __future__ import annotations

import argparse
import json
import socket
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse


DEFAULT_PORTS = (22, 23, 8023, 5555)


def probe(host: str, port: int, timeout: float = 1.0) -> bool:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        return sock.connect_ex((host, port)) == 0
    except OSError:
        return False
    finally:
        sock.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--url",
        default="http://192.168.1.1/",
        help="router base URL (default http://192.168.1.1/)",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=5.0,
        help="seconds between probes (default 5)",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="probe once and exit (0 if any shell port open)",
    )
    parser.add_argument(
        "--preflight",
        action="store_true",
        help="also write .local/nexa-on-device-preflight.json each cycle",
    )
    parser.add_argument(
        "--workspace",
        type=Path,
        default=None,
        help="workspace dir (default <repo>/.local)",
    )
    args = parser.parse_args()

    host = urlparse(args.url).hostname or "192.168.1.1"
    repo = Path(__file__).resolve().parents[1]
    workspace = args.workspace or (repo / ".local")
    workspace.mkdir(mode=0o700, parents=True, exist_ok=True)
    out = workspace / "shell-watch.json"

    print(
        f"nexa-watch-shell: host={host} ports={list(DEFAULT_PORTS)} "
        f"interval={args.interval}s (Ctrl-C to stop)",
        flush=True,
    )

    while True:
        ports = {str(p): {"port": p, "open": probe(host, p)} for p in DEFAULT_PORTS}
        open_ports = [p for p, row in ports.items() if row["open"]]
        payload = {
            "schema_version": 1,
            "mode": "read_only_shell_watch",
            "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "host": host,
            "ports": ports,
            "execution_channel_open": bool(open_ports),
            "open_ports": [int(p) for p in open_ports],
            "policy": [
                "This watcher never authenticates, unlocks, or flashes.",
                "Open 8023 only indicates telnetd is listening — still requires approval context.",
            ],
        }
        if args.preflight:
            from routerlab.deploy import assess_nexa_on_device_preflight

            payload["preflight"] = assess_nexa_on_device_preflight(
                repo, workspace, router_url=args.url
            )
        out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        out.chmod(0o600)
        stamp = payload["timestamp"]
        if open_ports:
            print(f"{stamp} OPEN {open_ports} — written {out}", flush=True)
            if args.once:
                return 0
        else:
            print(f"{stamp} closed — written {out}", flush=True)
            if args.once:
                return 1
        time.sleep(max(0.5, args.interval))


if __name__ == "__main__":
    raise SystemExit(main())
