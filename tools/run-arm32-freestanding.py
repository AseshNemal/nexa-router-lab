#!/usr/bin/env python3
"""Emulate a freestanding ARM32 Linux ELF (write/exit syscalls only) via Unicorn.

Used to verify Nexa Router OS probe binaries on macOS without QEMU/Docker.
Not a substitute for on-device execution.
"""

from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path

from unicorn import Uc, UcError, UC_ARCH_ARM, UC_HOOK_INTR, UC_MODE_ARM
from unicorn.arm_const import (
    UC_ARM_REG_PC,
    UC_ARM_REG_R0,
    UC_ARM_REG_R1,
    UC_ARM_REG_R2,
    UC_ARM_REG_R7,
    UC_ARM_REG_SP,
)


SYS_EXIT = 1
SYS_WRITE = 4


def _load_elf(path: Path) -> tuple[int, list[tuple[int, bytes]], int]:
    data = path.read_bytes()
    if data[:4] != b"\x7fELF" or data[4] != 1 or data[5] != 1:
        raise ValueError("expected ELF32 little-endian")
    e_type, e_machine = struct.unpack_from("<HH", data, 16)
    if e_machine != 0x28:
        raise ValueError("expected ARM machine")
    e_entry = struct.unpack_from("<I", data, 24)[0]
    e_phoff = struct.unpack_from("<I", data, 28)[0]
    e_phentsize, e_phnum = struct.unpack_from("<HH", data, 42)
    loads: list[tuple[int, bytes]] = []
    for index in range(e_phnum):
        offset = e_phoff + index * e_phentsize
        p_type, p_offset, p_vaddr, _, p_filesz, p_memsz, _, _ = struct.unpack_from(
            "<IIIIIIII", data, offset
        )
        if p_type != 1:
            continue
        segment = bytearray(p_memsz)
        segment[:p_filesz] = data[p_offset : p_offset + p_filesz]
        loads.append((p_vaddr, bytes(segment)))
    if e_type not in (2, 3):
        raise ValueError(f"unsupported ELF type {e_type}")
    return e_entry, loads, e_type


def run_elf(path: Path, *, max_insn: int = 100_000) -> dict:
    entry, loads, _ = _load_elf(path)
    mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    # Map page-aligned regions covering all loads plus a stack.
    pages: set[int] = set()
    for vaddr, blob in loads:
        start = vaddr & ~0xFFF
        end = (vaddr + len(blob) + 0xFFF) & ~0xFFF
        for page in range(start, end, 0x1000):
            pages.add(page)
    stack_base = 0x78000000
    for page in range(stack_base, stack_base + 0x10000, 0x1000):
        pages.add(page)
    for page in sorted(pages):
        try:
            mu.mem_map(page, 0x1000)
        except UcError:
            pass
    for vaddr, blob in loads:
        mu.mem_write(vaddr, blob)

    mu.reg_write(UC_ARM_REG_SP, stack_base + 0x8000)
    mu.reg_write(UC_ARM_REG_PC, entry)

    stdout = bytearray()
    exited = {"code": None}

    def hook_intr(uc: Uc, intno: int, _user: object) -> None:
        # ARM Linux SVC / SWI
        nr = uc.reg_read(UC_ARM_REG_R7)
        arg0 = uc.reg_read(UC_ARM_REG_R0)
        arg1 = uc.reg_read(UC_ARM_REG_R1)
        arg2 = uc.reg_read(UC_ARM_REG_R2)
        if nr == SYS_WRITE and arg0 == 1:
            buf = uc.mem_read(arg1, arg2)
            stdout.extend(buf)
            uc.reg_write(UC_ARM_REG_R0, len(buf))
        elif nr == SYS_EXIT:
            exited["code"] = arg0 & 0xFFFFFFFF
            uc.emu_stop()
        else:
            raise RuntimeError(f"unsupported syscall {nr}")

    mu.hook_add(UC_HOOK_INTR, hook_intr)
    try:
        mu.emu_start(entry, 0, count=max_insn)
    except UcError as error:
        if exited["code"] is None:
            raise RuntimeError(f"emulation failed: {error}") from error

    return {
        "path": str(path),
        "entry": hex(entry),
        "exit_code": exited["code"],
        "stdout": stdout.decode("utf-8", errors="replace"),
        "stdout_bytes": len(stdout),
        "emulator": "unicorn-arm",
        "on_device": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("elf", type=Path)
    args = parser.parse_args()
    try:
        report = run_elf(args.elf)
    except Exception as error:  # noqa: BLE001 - CLI boundary
        print(f"run-arm32-freestanding failed: {error}", file=sys.stderr)
        raise SystemExit(1) from error
    import json

    print(json.dumps({k: v for k, v in report.items() if k != "stdout"}, indent=2))
    sys.stdout.write(report["stdout"])
    if report["exit_code"] not in (0, None):
        raise SystemExit(int(report["exit_code"]))


if __name__ == "__main__":
    main()
