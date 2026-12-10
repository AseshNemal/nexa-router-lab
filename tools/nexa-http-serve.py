#!/usr/bin/env python3
"""Minimal read-only HTTP file server for Channel C staging.

Serves files from a directory so the router can pull with busybox wget after an
authorized shell exists. Prefer this over TFTP for large payloads (e.g. ARM
V2Ray ~35 MiB). Default port 8089.

Does not modify the router. Do not expose beyond the lab LAN.
"""

from __future__ import annotations

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class ReadOnlyHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, directory: str | None = None, **kwargs):
        super().__init__(*args, directory=directory, **kwargs)

    def list_directory(self, path):  # type: ignore[override]
        self.send_error(403, "Directory listing disabled")
        return None

    def log_message(self, fmt: str, *args) -> None:
        print(f"nexa-http-serve: {self.address_string()} {fmt % args}", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, required=True, help="directory to serve")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8089)
    args = ap.parse_args()
    root = args.root.resolve()
    if not root.is_dir():
        raise SystemExit(f"root is not a directory: {root}")

    handler = partial(ReadOnlyHandler, directory=str(root))
    httpd = ThreadingHTTPServer((args.host, args.port), handler)
    print(f"nexa-http-serve: read-only root={root} on {args.host}:{args.port}", flush=True)
    print("nexa-http-serve: Ctrl-C to stop", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("nexa-http-serve: stopped", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
