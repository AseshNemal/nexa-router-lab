#!/usr/bin/env python3
"""Minimal read-only TFTP server for staging Nexa Router OS packages.

Serves files from a directory so the router can pull with busybox tftp after an
authorized shell exists. Default port 6969 avoids needing root for UDP/69.

Does not modify the router. Do not expose beyond the lab LAN.
"""

from __future__ import annotations

import argparse
import socket
from pathlib import Path


RRQ = 1
DATA = 3
ACK = 4
ERROR = 5
OPCODE_SIZE = 2
BLOCK_SIZE = 512


def _u16(value: int) -> bytes:
    return value.to_bytes(2, "big")


def _parse_rrq(packet: bytes) -> str | None:
    if len(packet) < 4 or int.from_bytes(packet[0:2], "big") != RRQ:
        return None
    parts = packet[2:].split(b"\0")
    if len(parts) < 2:
        return None
    try:
        return parts[0].decode("ascii")
    except UnicodeDecodeError:
        return None


def _send_error(sock: socket.socket, addr: tuple, code: int, message: str) -> None:
    payload = _u16(ERROR) + _u16(code) + message.encode("ascii", errors="replace") + b"\0"
    sock.sendto(payload, addr)


def serve(root: Path, host: str, port: int) -> None:
    root = root.resolve()
    if not root.is_dir():
        raise SystemExit(f"root is not a directory: {root}")

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((host, port))
    print(f"nexa-tftp-serve: read-only root={root} on {host}:{port}", flush=True)
    print("nexa-tftp-serve: Ctrl-C to stop", flush=True)

    while True:
        packet, addr = sock.recvfrom(516)
        name = _parse_rrq(packet)
        if name is None:
            _send_error(sock, addr, 4, "Illegal TFTP operation")
            continue
        # Prevent path escape.
        candidate = (root / Path(name).name).resolve()
        if not str(candidate).startswith(str(root)) or not candidate.is_file():
            _send_error(sock, addr, 1, "File not found")
            continue
        data = candidate.read_bytes()
        print(f"nexa-tftp-serve: RRQ {name} from {addr[0]} ({len(data)} bytes)", flush=True)
        block = 1
        offset = 0
        while True:
            chunk = data[offset : offset + BLOCK_SIZE]
            sock.sendto(_u16(DATA) + _u16(block) + chunk, addr)
            try:
                sock.settimeout(3.0)
                ack, ack_addr = sock.recvfrom(516)
            except socket.timeout:
                print(f"nexa-tftp-serve: timeout waiting ACK block {block}", flush=True)
                break
            finally:
                sock.settimeout(None)
            if ack_addr[0] != addr[0]:
                continue
            if len(ack) >= 4 and int.from_bytes(ack[0:2], "big") == ACK:
                if int.from_bytes(ack[2:4], "big") == block:
                    if len(chunk) < BLOCK_SIZE:
                        print(f"nexa-tftp-serve: completed {name}", flush=True)
                        break
                    block = (block + 1) & 0xFFFF
                    offset += BLOCK_SIZE
                    continue
            _send_error(sock, addr, 0, "Transfer aborted")
            break


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=Path("prototypes/nexa-router-os/dist"),
        help="directory to serve (default: prototypes/nexa-router-os/dist)",
    )
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=6969)
    args = parser.parse_args()
    try:
        serve(args.root, args.host, args.port)
    except KeyboardInterrupt:
        print("\nnexa-tftp-serve: stopped", flush=True)


if __name__ == "__main__":
    main()
