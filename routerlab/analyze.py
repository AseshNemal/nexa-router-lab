"""Static architecture analysis of extracted firmware trees."""

from hashlib import sha256
from pathlib import Path
import re
import struct

from routerlab.platforms import balong

ELF_MACHINE = {0x28: "ARM", 0xB7: "AArch64", 0x03: "x86", 0x3E: "x86-64"}


def _elf_summary(path: Path) -> dict | None:
    data = path.read_bytes()[:64]
    if data[:4] != b"\x7fELF" or len(data) < 20:
        return None
    ei_class = data[4]
    ei_data = data[5]
    endian = "<" if ei_data == 1 else ">"
    machine = struct.unpack_from(endian + "H", data, 18)[0]
    e_type = struct.unpack_from(endian + "H", data, 16)[0]
    return {
        "class": "ELF32" if ei_class == 1 else "ELF64",
        "endian": "little" if ei_data == 1 else "big",
        "machine": ELF_MACHINE.get(machine, f"0x{machine:x}"),
        "type": {1: "REL", 2: "EXEC", 3: "DYN"}.get(e_type, str(e_type)),
        "bytes": path.stat().st_size,
    }


def _safe_rel(path: Path, root: Path) -> str:
    try:
        return str(path.relative_to(root))
    except ValueError:
        return path.name


def inspect_elf_tree(root: Path, limit: int = 40) -> list[dict]:
    found = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        summary = _elf_summary(path)
        if summary is None:
            continue
        summary["path"] = _safe_rel(path, root)
        found.append(summary)
        if len(found) >= limit:
            break
    return found


def inspect_startup(system_root: Path) -> dict:
    evidence = {}
    for rel in ("etc/autorun.sh", "etc/huawei_process_start", "etc/init.goldfish.sh"):
        path = system_root / rel
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        background = re.findall(r"^\s*([/\w.-]+)\s*&", text, re.M)
        evidence[rel] = {
            "bytes": len(text.encode()),
            "sha256": sha256(path.read_bytes()).hexdigest(),
            "background_services": background,
            "mentions_ld_library_path": "LD_LIBRARY_PATH" in text,
            "mentions_netmgrd": "netmgrd" in text,
            "mentions_syswatch": "syswatch" in text,
            "mentions_webserver": "webserver" in text,
        }
    return evidence


def analyze_extraction(run_dir: Path) -> dict:
    """Build an evidence-based architecture map from an extraction run directory."""
    if not run_dir.is_dir() or run_dir.is_symlink():
        raise ValueError("analysis requires a private extraction directory")
    report = {
        "schema_version": 1,
        "run_dir": run_dir.name,
        "partitions": [],
        "executables": {},
        "startup": {},
        "modifiability": [],
        "limitations": [
            "Static analysis only; binaries are never executed.",
            "Update-container offsets are not the live flash layout.",
            "Per-partition header extensions appear to carry integrity data; algorithm unverified.",
            "System CPIO extraction skips symlinks, so filesystem trees are lossy for System.",
        ],
    }
    for path in sorted(run_dir.glob("*.bin")):
        data = path.read_bytes()
        row = balong.classify_payload(path.stem, data)
        row["sha256"] = sha256(data).hexdigest()
        row["path"] = path.name
        report["partitions"].append(row)

    for tree_name in ("System", "APP", "WEBUI"):
        tree = run_dir / tree_name
        if tree.is_dir():
            report["executables"][tree_name] = inspect_elf_tree(tree)

    system = run_dir / "System"
    if system.is_dir():
        report["startup"] = inspect_startup(system)

    report["modifiability"] = [
        {
            "component": "WEBUI",
            "realistic": "high for static assets and config XML",
            "requires": ["CPIO repack", "regenerated partition header extension", "device acceptance unverified"],
        },
        {
            "component": "APP config XML",
            "realistic": "medium-high",
            "requires": ["CPIO repack", "header extension", "no runtime schema validation known"],
        },
        {
            "component": "APP/System ELF",
            "realistic": "low without matching ARM toolchain and ABI",
            "requires": ["arm ELF32 LE", "vendor libs such as libwebsdk.so / libplatform.so", "integrity checks unknown"],
        },
        {
            "component": "Kernel / modem / DSP / Fastboot",
            "realistic": "very low",
            "requires": ["opaque wrappers", "signatures", "no rebuild toolchain in phase 1"],
        },
        {
            "component": "Full UPDATE.BIN",
            "realistic": "blocked until signature algorithm and recovery are understood",
            "requires": ["offline validation", "unmodified round-trip", "authorized recovery procedure"],
        },
    ]
    return report
