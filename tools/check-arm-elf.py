#!/usr/bin/env python3
"""Offline ELF validation for the ARM32 Nexa prototype."""

from __future__ import annotations

import argparse
from pathlib import Path
import struct
import sys


def inspect_elf(path: Path) -> dict:
    data = path.read_bytes()
    if data[:4] != b"\x7fELF":
        raise ValueError("not an ELF file")
    ei_class, ei_data = data[4], data[5]
    if ei_class != 1 or ei_data != 1:
        raise ValueError("expected ELF32 little-endian")
    e_type, e_machine = struct.unpack_from("<HH", data, 16)
    e_entry = struct.unpack_from("<I", data, 24)[0]
    e_phoff = struct.unpack_from("<I", data, 28)[0]
    e_phentsize, e_phnum = struct.unpack_from("<HH", data, 42)
    segments = []
    dynamic = False
    for index in range(e_phnum):
        offset = e_phoff + index * e_phentsize
        p_type, p_offset, p_vaddr, _, p_filesz, p_memsz, p_flags, _ = struct.unpack_from(
            "<IIIIIIII", data, offset
        )
        segments.append({
            "type": p_type,
            "offset": p_offset,
            "vaddr": p_vaddr,
            "filesz": p_filesz,
            "memsz": p_memsz,
            "flags": p_flags,
        })
        if p_type == 2:
            dynamic = True
    return {
        "path": str(path),
        "bytes": len(data),
        "class": "ELF32",
        "endian": "little",
        "type": {1: "REL", 2: "EXEC", 3: "DYN"}.get(e_type, str(e_type)),
        "machine": "ARM" if e_machine == 0x28 else hex(e_machine),
        "entry": hex(e_entry),
        "segments": len(segments),
        "dynamically_linked": dynamic,
        "matches_target_userspace_class": e_machine == 0x28 and ei_class == 1 and ei_data == 1,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("elf", type=Path)
    args = parser.parse_args()
    try:
        report = inspect_elf(args.elf)
    except (OSError, ValueError) as error:
        print(f"ELF check failed: {error}", file=sys.stderr)
        raise SystemExit(1) from error
    import json

    print(json.dumps(report, indent=2))
    if not report["matches_target_userspace_class"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
