"""Static evidence for custom software and modular extension options."""

from pathlib import Path
import re
import struct


def _dynamic_needed(path: Path) -> list[str]:
    data = path.read_bytes()
    if data[:4] != b"\x7fELF" or data[4] != 1 or data[5] != 1:
        return []
    e_phoff = struct.unpack_from("<I", data, 28)[0]
    e_phentsize, e_phnum = struct.unpack_from("<HH", data, 42)
    dyn = None
    loads = []
    for index in range(e_phnum):
        offset = e_phoff + index * e_phentsize
        p_type, p_offset, p_vaddr, _, p_filesz, _, _, _ = struct.unpack_from("<IIIIIIII", data, offset)
        if p_type == 1:
            loads.append((p_vaddr, p_offset, p_filesz))
        elif p_type == 2:
            dyn = (p_offset, p_filesz)
    if dyn is None:
        return []

    def virt_to_file(virt: int) -> int | None:
        for vaddr, file_off, filesz in loads:
            if vaddr <= virt < vaddr + filesz:
                return file_off + (virt - vaddr)
        return None

    dyn_off, dyn_size = dyn
    strtab = None
    needed_offsets = []
    for index in range(0, dyn_size, 8):
        tag, value = struct.unpack_from("<II", data, dyn_off + index)
        if tag == 0:
            break
        if tag == 5:
            strtab = virt_to_file(value)
        elif tag == 1:
            needed_offsets.append(value)
    if strtab is None:
        return []
    names = []
    for needed in needed_offsets:
        start = strtab + needed
        end = data.find(b"\0", start)
        if end < 0:
            continue
        names.append(data[start:end].decode("ascii", errors="replace"))
    return names


def _parse_ptable_lengths(ptable: Path) -> dict[str, int]:
    """Extract partition length fields from a Balong M3Boot-ptable (48-byte entries)."""
    data = ptable.read_bytes()
    lengths: dict[str, int] = {}
    # Entries observed at 48-byte stride after the pTableHead banner.
    for offset in range(48, min(len(data), 1200), 48):
        raw_name = data[offset : offset + 16].split(b"\0", 1)[0]
        if not raw_name or not all(32 <= b < 127 for b in raw_name):
            continue
        name = raw_name.decode("ascii")
        if offset + 32 > len(data):
            break
        length = struct.unpack_from("<I", data, offset + 24)[0]
        if length:
            lengths[name] = length
    return lengths


def analyze_extension_surface(run_dir: Path) -> dict:
    """Summarize native ABI and authorized customization surfaces from static evidence."""
    app = run_dir / "APP"
    system = run_dir / "System"
    samples = []
    for rel in (
        "bin/atproxy",
        "bin/webserver",
        "bin/router",
        "bin/syswatch",
        "bin/npdaemon",
    ):
        path = app / rel
        if path.is_file():
            samples.append({
                "path": f"APP/{rel}",
                "needed": _dynamic_needed(path),
                "bytes": path.stat().st_size,
            })

    startup = {}
    process_start = system / "etc" / "huawei_process_start"
    if process_start.is_file():
        text = process_start.read_text(encoding="utf-8", errors="replace")
        startup = {
            "ld_library_path": re.search(r'LD_LIBRARY_PATH="([^"]+)"', text).group(1)
            if "LD_LIBRARY_PATH=" in text
            else None,
            "path": re.search(r'PATH="([^"]+)"', text).group(1) if 'PATH="' in text else None,
            "background_services": re.findall(r"^([/\w.-]+)\s*&", text, re.M),
            "launches_webserver_directly": "webserver" in text,
            "notes": [
                "netmgrd/syswatch likely supervise APP services; direct webserver launch is not in this script.",
                "Runtime mount layout (/system, /app, /data) is inferred and unverified on hardware.",
            ],
        }

    simlock = {
        "web_endpoints": [
            "/api/pin/simlock",
            "/api/pin/verify-simlock",
            "/api/pin/status",
            "/api/pin/operate",
        ],
        "ui_pages": ["html/simlockrequired.html"],
        "modem_strings_observed": ["AT^SIMLOCK"],
        "authorized_unlock_status": "unverified",
        "guidance": [
            "Evaluate carrier or manufacturer unlock procedures against the physical unit before any firmware change.",
            "Do not attempt signature bypass or unofficial unlock tooling in this lab phase.",
        ],
    }

    ptable_path = run_dir / "M3Boot-ptable.bin"
    flash_layout = {}
    if ptable_path.is_file():
        lengths = _parse_ptable_lengths(ptable_path)
        flash_layout = {
            "source": "M3Boot-ptable.bin",
            "entry_stride_bytes": 48,
            "lengths_bytes": lengths,
            "userdata_mib": round(lengths["userdata"] / (1024 * 1024), 2) if "userdata" in lengths else None,
            "online_mib": round(lengths["online"] / (1024 * 1024), 2) if "online" in lengths else None,
            "notes": [
                "userdata (~/data) is the natural Nexa install root but is only ~10 MiB on this ptable.",
                "online is ~180 MiB and is used for logs/cores in stock scripts; candidate overflow staging after shell.",
                "V2Ray ARM binaries often exceed userdata free space; prefer stock xl2tpd or stage under /online only after approval.",
            ],
        }

    staging = {
        "http_data_alias": "/data is symlinked to /app/webroot/data in huawei_process_start; live HTTP /data returned 404",
        "filemanager_upload": "/api/filemanager/upload is the local firmware update path — not an app store",
        "sdcard_upload": "/api/sdcard/fileupload present in webserver strings; live sdcard_enabled=0",
        "device_tftp_client": "busybox tftp applet linked in process start — device can pull from a Mac TFTP server after shell",
        "preferred_delivery_after_shell": [
            "Mac hosts TFTP/HTTP of prototypes/nexa-router-os dist tarball",
            "device pulls with busybox tftp/wget into /data/nexa or /online/nexa",
        ],
    }

    return {
        "schema_version": 1,
        "abi": {
            "arch": "ARM",
            "bits": 32,
            "endian": "little",
            "userspace": "ELF DYN/EXEC with Android-style linker evidence in System/bin/linker",
            "kernel": "Linux 3.4.5 (from decompressed Kernel_R11)",
        },
        "sample_binaries": samples,
        "startup": startup,
        "flash_layout": flash_layout,
        "staging": staging,
        "custom_software": {
            "prototype_path": "prototypes/nexa-router-os",
            "legacy_probe_path": "prototypes/hello-nexa",
            "webui_overlay_path": "prototypes/nexa-webui-overlay",
            "cross_compile_verified_host": "clang -target armv7-linux-gnueabi + arm-none-eabi-ld on macOS arm64",
            "runtime_target": "ELF32 little-endian ARM userspace with Android-style linker at System/bin/linker",
            "sysroot_requirements": [
                "Dynamic APP helpers need vendor libs: libplatform.so, libwebsdk.so, libc.so, libstdc++.so, libm.so",
                "Matching Bionic/vendor sysroot is not packaged in this lab; static freestanding builds avoid it for format checks only",
            ],
            "preferred_approach": (
                "Nexa Router OS userspace under /data/nexa via authorized shell, "
                "reusing busybox/xl2tpd; full firmware replace only if required"
            ),
            "stock_reuse": {
                "busybox_applets_observed": ["httpd", "telnetd", "wget", "tftp", "tar", "iptables", "nc"],
                "vpn_binaries_observed": ["System/bin/xl2tpd", "System/bin/pppc"],
                "v2ray_in_image": False,
                "v2ray_feasibility": (
                    "userdata partition ~10 MiB — likely too small for full V2Ray; "
                    "consider /online (~180 MiB) only after free-space verification on hardware"
                ),
            },
            "gated_execution_candidate": {
                "service": "APP/bin/diagd (supervised by syswatch)",
                "shell": "busybox telnetd -p 8023 -l sh after cversion unlock",
                "password": "exactly 8 chars; validated via AT_SetDatalock/Ex (modem datalock); max 3 failures",
                "udp_control": "HDLC-framed; bind analysis suggests port 1280; live LAN silent",
                "requires_approval": True,
            },
            "blockers": [
                "No authorized on-device execution path verified on the live unit.",
                "Vendor shared libraries are proprietary and required by APP services.",
                "Firmware packaging signatures block deployable modified images.",
            ],
        },
        "simlock": simlock,
    }
