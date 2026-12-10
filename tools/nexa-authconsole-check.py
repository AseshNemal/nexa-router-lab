#!/usr/bin/env python3
"""Check a known 8-char DATALOCK against an NV item 0x22 dump (offline).

Use before a Channel C UART attempt so a wrong guess is not burned on-device.
Does not contact the router. Does not search for passwords.

  python3 tools/nexa-authconsole-check.py --nv-bin /path/to/nv0x22.bin
  python3 tools/nexa-authconsole-check.py --nv-hex "$(cat nv0x22.hex)"
"""

from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

from routerlab.authconsole_proto import NV_LEN, password_matches_nv, salt_is_blank


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--nv-bin", type=Path, help="raw 128-byte NV item 0x22 dump")
    g.add_argument("--nv-hex", help="hex encoding of the 128-byte NV item")
    args = ap.parse_args()

    if args.nv_bin is not None:
        data = args.nv_bin.read_bytes()
    else:
        hx = "".join(args.nv_hex.split())
        data = bytes.fromhex(hx)

    if len(data) < NV_LEN:
        print(f"need >= {NV_LEN} bytes, got {len(data)}", file=sys.stderr)
        return 2

    nv = data[:NV_LEN]
    print(f"salt_blank={salt_is_blank(nv)}")
    pw = getpass.getpass("8-char DATALOCK (input hidden): ")
    try:
        ok = password_matches_nv(pw, nv)
    except ValueError as exc:
        print(f"invalid password: {exc}", file=sys.stderr)
        return 2

    if ok:
        print("MATCH — digest equals NV[0:32] under authconsole model")
        return 0
    print("NO MATCH — do not try this string on UART authconsole")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
