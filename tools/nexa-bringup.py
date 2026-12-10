#!/usr/bin/env python3
"""Host bring-up for Nexa Router OS on the live B310s-925 (WL1B310CM01).

Default mode is **Channel C / UART-ready**: refresh the stage tarball, list
USB-UART adapters on the Mac, print a pasteable on-device install block, and
optionally serve HTTP (preferred for large V2Ray) and/or TFTP. It does **not**
LAN port-scan the router (those scans already failed on stock 21.333 and are
not repeated).

This unit has **no exterior USB data port**. Do not assume a Mac↔router USB
cable. Console needs case-open 3.3 V UART + a known **8-char DATALOCK** (not
WebUI admin). See .local/uart-bringup-b310s-925.md and
.local/datalock-request-sheet.md.
"""

from __future__ import annotations

import argparse
import json
import re
import socket
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INTERESTING = re.compile(
    r"(usb|serial|usbmodem|usbserial|SLAB|Huawei|HUAWEI|wchusb|cu\.usb|CP210|FTDI)",
    re.I,
)


def list_serial_nodes() -> list[str]:
    parent = Path("/dev")
    nodes: list[str] = []
    for suffix in ("cu.*", "tty.usb*", "tty.usbmodem*", "tty.HUAWEI*"):
        nodes.extend(str(p) for p in parent.glob(suffix))
    return sorted(set(nodes))


def classify(nodes: list[str]) -> dict:
    interesting = [n for n in nodes if INTERESTING.search(n)]
    return {
        "interesting": interesting,
        "other": [n for n in nodes if n not in interesting],
        "uart_adapter_like": [
            n
            for n in interesting
            if re.search(r"usbserial|SLAB|wchusb|CP210|FTDI|usbmodem", n, re.I)
        ],
    }


def local_lan_ip(peer: str = "192.168.1.1") -> str | None:
    """Best-effort Mac address on the LAN used to reach the router."""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect((peer, 80))
        ip = sock.getsockname()[0]
        sock.close()
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    return None


def prototype_dist() -> Path:
    return ROOT / "prototypes" / "nexa-router-os" / "dist"


def channel_c_root() -> Path:
    return ROOT / ".local" / "tftp-channel-c"


def latest_stage() -> Path | None:
    dist = prototype_dist()
    tarballs = sorted(dist.glob("nexa-router-os-*.tar.gz"), key=lambda p: p.stat().st_mtime)
    return tarballs[-1] if tarballs else None


def ensure_stage() -> Path | None:
    stage = latest_stage()
    build = ROOT / "prototypes" / "nexa-router-os" / "scripts" / "build-stage-tarball.sh"
    if stage is not None and stage.exists():
        return stage
    if build.exists():
        subprocess.check_call(["sh", str(build)], cwd=str(ROOT))
        return latest_stage()
    return None


def sync_channel_c_tftp(stage: Path) -> Path:
    """Mirror stage (+ bootstrap + optional v2ray) into a single serve root."""
    root = channel_c_root()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    dest = root / stage.name
    if not dest.exists() or dest.stat().st_mtime < stage.stat().st_mtime:
        dest.write_bytes(stage.read_bytes())
    latest = root / "nexa-router-os-latest.tar.gz"
    if latest.exists() or latest.is_symlink():
        latest.unlink()
    latest.symlink_to(stage.name)
    boot_src = (
        ROOT
        / "prototypes"
        / "nexa-router-os"
        / "scripts"
        / "nexa-channel-c-bootstrap.sh"
    )
    if boot_src.is_file():
        boot_dst = root / "nexa-channel-c-bootstrap.sh"
        boot_dst.write_text(boot_src.read_text(encoding="utf-8"), encoding="utf-8")
        boot_dst.chmod(0o755)
    v2ray_src = ROOT / ".local" / "v2ray-arm32" / "v2ray"
    if v2ray_src.is_file():
        v2ray_dst = root / "v2ray"
        if not v2ray_dst.exists() or v2ray_dst.stat().st_size != v2ray_src.stat().st_size:
            v2ray_dst.write_bytes(v2ray_src.read_bytes())
            v2ray_dst.chmod(0o755)
    return root


def print_uart_paste(
    mac_ip: str,
    tftp_port: int,
    http_port: int,
    stage: Path,
    serve_root: Path,
) -> None:
    v2ray = serve_root / "v2ray"
    print()
    print("# === paste into UART shell after Login success (Channel C approved) ===")
    print(
        f"# Mac: python3 tools/nexa-bringup.py --mac-ip {mac_ip} --serve-http"
        "   (preferred; also starts TFTP fallback)"
    )
    print(
        f"# Root: {serve_root}  stage={stage.stat().st_size}B"
        + (f"  v2ray={v2ray.stat().st_size}B" if v2ray.is_file() else "")
    )
    print("mkdir -p /online")
    print(
        f"busybox tftp -g -r nexa-channel-c-bootstrap.sh -l /online/boot.sh "
        f"{mac_ip} {tftp_port} || "
        f"busybox wget -O /online/boot.sh "
        f"http://{mac_ip}:{http_port}/nexa-channel-c-bootstrap.sh"
    )
    print(f"busybox sh /online/boot.sh {mac_ip}")
    print("# ======================================================================")
    print()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="192.168.1.1", help="router LAN IP (for Mac IP guess)")
    parser.add_argument(
        "--mac-ip",
        default=None,
        help="Mac LAN IP the router should pull from (default: auto-detect)",
    )
    parser.add_argument(
        "--serve-http",
        action="store_true",
        help="serve Channel C root over HTTP :8089 and TFTP :6969 (preferred)",
    )
    parser.add_argument("--serve-tftp", action="store_true", help="serve Channel C root over TFTP only")
    parser.add_argument("--tftp-port", type=int, default=6969)
    parser.add_argument("--http-port", type=int, default=8089)
    parser.add_argument(
        "--rebuild-stage",
        action="store_true",
        help="force rebuild of prototypes/nexa-router-os/dist tarball",
    )
    parser.add_argument("--workspace", type=Path, default=None)
    args = parser.parse_args()

    workspace = args.workspace or (ROOT / ".local")
    workspace.mkdir(mode=0o700, parents=True, exist_ok=True)

    if args.rebuild_stage:
        build = ROOT / "prototypes" / "nexa-router-os" / "scripts" / "build-stage-tarball.sh"
        subprocess.check_call(["sh", str(build)], cwd=str(ROOT))
    stage = ensure_stage()
    serve_root = sync_channel_c_tftp(stage) if stage is not None else None
    usb = classify(list_serial_nodes())
    mac_ip = args.mac_ip or local_lan_ip(args.host) or "MAC_LAN_IP"

    report: dict = {
        "schema_version": 3,
        "mode": "nexa_bringup_uart_ready",
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "router_host": args.host,
        "mac_ip": mac_ip,
        "usb_uart": usb,
        "stage_tarball": str(stage) if stage else None,
        "serve_root": str(serve_root) if serve_root else None,
        "http_port": args.http_port,
        "tftp_port": args.tftp_port,
        "lan_port_scan": "skipped_by_policy",
        "blockers": [],
        "next_steps": [],
        "policy": [
            "No exterior USB data port on this SKU — use case-open 3.3V UART.",
            "authconsole needs exactly 8-char DATALOCK (not WebUI admin).",
            "Do not guess passwords; do not run IMEI datalock calculators.",
            "LAN shell port scans are not repeated here.",
            "Prefer --serve-http for V2Ray-sized pulls; TFTP remains bootstrap fallback.",
        ],
    }

    if stage is None:
        report["blockers"].append("no_stage_tarball")
    if not usb["uart_adapter_like"] and not usb["interesting"]:
        report["blockers"].append("no_usb_uart_adapter_on_mac_yet")
    report["blockers"].append("needs_case_open_uart")
    report["blockers"].append("needs_known_8char_datalock")

    report["next_steps"] = [
        "If you lack the 8-char DATALOCK: .local/datalock-request-sheet.md (official only).",
        "Sign Channel C: docs/gated-execution-approval-b310s-925.md",
        "Open case + 3.3V USB-UART @ 115200: .local/uart-bringup-b310s-925.md",
        f"On Mac: python3 tools/nexa-bringup.py --mac-ip {mac_ip} --serve-http",
        "After Login success: paste the short UART block printed below.",
        "Optional rollback: register real 21.333 UPDATE.BIN (never flash 21.321).",
    ]

    out = workspace / "nexa-bringup.json"
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    out.chmod(0o600)
    print(json.dumps(report, indent=2))

    if stage is not None and serve_root is not None and mac_ip:
        print_uart_paste(
            str(mac_ip),
            args.tftp_port,
            args.http_port,
            stage,
            serve_root,
        )

    if args.serve_http or args.serve_tftp:
        if stage is None or serve_root is None:
            print("nexa-bringup: no stage tarball to serve", file=sys.stderr)
            return 2
        procs: list[subprocess.Popen] = []
        try:
            if args.serve_http or args.serve_tftp:
                procs.append(
                    subprocess.Popen(
                        [
                            sys.executable,
                            str(ROOT / "tools" / "nexa-tftp-serve.py"),
                            "--root",
                            str(serve_root),
                            "--port",
                            str(args.tftp_port),
                        ]
                    )
                )
            if args.serve_http:
                procs.append(
                    subprocess.Popen(
                        [
                            sys.executable,
                            str(ROOT / "tools" / "nexa-http-serve.py"),
                            "--root",
                            str(serve_root),
                            "--port",
                            str(args.http_port),
                        ]
                    )
                )
            print(
                f"nexa-bringup: serving {serve_root} "
                f"(tftp :{args.tftp_port}"
                + (f", http :{args.http_port}" if args.serve_http else "")
                + ") — Ctrl-C to stop",
                flush=True,
            )
            for p in procs:
                p.wait()
        except KeyboardInterrupt:
            for p in procs:
                p.terminate()
            return 0
        return 0 if all(p.returncode in (0, None, -15, -2) for p in procs) else 1

    # Exit 0 when the host side is prepared (stage exists); hardware gates remain.
    return 0 if stage is not None else 2


if __name__ == "__main__":
    raise SystemExit(main())
