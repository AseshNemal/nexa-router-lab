#!/usr/bin/env python3
"""Read-only / gated probe for Huawei Balong diagd (B310s-925).

Default mode only sends benign HDLC cversion probes (Authver / SN / simlock
status) and never submits a datalock password. Live lab units have so far
returned no UDP replies (service likely not bound on LAN until an approved
mode change).

Unlock mode is intentionally hard-gated:
  NEXA_APPROVE_DIAGD=1
  --i-approve-diagd-shell
  password via getpass (never argv)

Even then, this tool refuses to send a password unless a probe reply was seen
in the same run (avoids burning the 3-strike datalock counter into the void).
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import socket
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from routerlab.diagd_proto import (  # noqa: E402
    CMD_SET_DATALOCK_EX_TELNET,
    READONLY_PROBE_CMDS,
    build_cversion_payload,
    build_telnet_unlock_payload,
    hdlc_frame,
    hdlc_unframe,
    parse_cversion_payload,
)

# Offline 21.321 analysis: Thumb writes halfword 5 into sin_port → effective UDP 1280.
DEFAULT_UDP_PORTS = (1280, 5, 7, 1024, 3721)
DEFAULT_TCP_PORTS = (1280, 3721, 8023, 2222, 3333)


def probe_udp(host: str, ports: tuple[int, ...], timeout: float) -> list[dict]:
    rows: list[dict] = []
    payloads: list[tuple[str, bytes]] = [
        ("empty_flags", bytes([0x7E, 0x7E])),
        ("hdlc_empty", hdlc_frame(b"")),
    ]
    for cmd in READONLY_PROBE_CMDS:
        payloads.append((f"cversion_0x{cmd:02x}", hdlc_frame(build_cversion_payload(cmd))))

    for port in ports:
        row: dict = {"port": port, "replies": []}
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(timeout)
        try:
            for name, payload in payloads:
                try:
                    sock.sendto(payload, (host, port))
                    data, addr = sock.recvfrom(4096)
                    decoded = None
                    inner = hdlc_unframe(data) if data[:1] == b"\x7e" else None
                    if inner is not None:
                        parsed = parse_cversion_payload(inner)
                        if parsed is not None:
                            decoded = {"cmd": parsed.cmd, "text": parsed.text}
                    row["replies"].append(
                        {
                            "probe": name,
                            "from": f"{addr[0]}:{addr[1]}",
                            "bytes": len(data),
                            "head_hex": data[:32].hex(),
                            "decoded": decoded,
                        }
                    )
                    break
                except TimeoutError:
                    continue
                except OSError as error:
                    row["error"] = str(error)
                    break
        finally:
            sock.close()
        row["responsive"] = bool(row["replies"])
        rows.append(row)
    return rows


def probe_tcp(host: str, ports: tuple[int, ...], timeout: float) -> list[dict]:
    rows: list[dict] = []
    for port in ports:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        try:
            open_ = sock.connect_ex((host, port)) == 0
            banner = None
            if open_:
                try:
                    sock.sendall(hdlc_frame(build_cversion_payload(READONLY_PROBE_CMDS[0])))
                    banner = sock.recv(256).hex()
                except OSError:
                    banner = None
            rows.append({"port": port, "open": open_, "banner_hex": banner})
        finally:
            sock.close()
    return rows


def send_unlock_udp(host: str, port: int, password: str, timeout: float) -> dict:
    frame = hdlc_frame(build_telnet_unlock_payload(password))
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(timeout)
    try:
        sock.sendto(frame, (host, port))
        data, addr = sock.recvfrom(4096)
    except TimeoutError:
        return {"ok": False, "error": "timeout", "cmd": CMD_SET_DATALOCK_EX_TELNET}
    except OSError as error:
        return {"ok": False, "error": str(error), "cmd": CMD_SET_DATALOCK_EX_TELNET}
    finally:
        sock.close()
        password = ""  # noqa: F841

    inner = hdlc_unframe(data) if data[:1] == b"\x7e" else None
    parsed = parse_cversion_payload(inner) if inner else None
    return {
        "ok": bool(parsed and parsed.ok),
        "from": f"{addr[0]}:{addr[1]}",
        "text": parsed.text if parsed else None,
        "wait_locked": bool(parsed and parsed.wait_locked),
        "head_hex": data[:32].hex(),
        "cmd": CMD_SET_DATALOCK_EX_TELNET,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="192.168.1.1")
    parser.add_argument("--timeout", type=float, default=0.8)
    parser.add_argument(
        "--workspace",
        type=Path,
        default=None,
        help="write report under workspace (default <repo>/.local)",
    )
    parser.add_argument(
        "--i-approve-diagd-shell",
        action="store_true",
        help="required together with NEXA_APPROVE_DIAGD=1 for unlock mode",
    )
    parser.add_argument(
        "--attempt-cversion-unlock",
        action="store_true",
        help="gated: prompt for 8-char modem datalock and send only if probe replies exist",
    )
    args = parser.parse_args()

    workspace = args.workspace or (ROOT / ".local")
    workspace.mkdir(mode=0o700, parents=True, exist_ok=True)

    http_liveness = probe_tcp(args.host, (80, 443, 8080), min(args.timeout, 1.0))
    host_up = any(r.get("open") for r in http_liveness)

    udp = probe_udp(args.host, DEFAULT_UDP_PORTS, args.timeout)
    tcp = probe_tcp(args.host, DEFAULT_TCP_PORTS, args.timeout)
    any_udp = any(r.get("responsive") for r in udp)
    any_tcp = any(r.get("open") for r in tcp)

    report = {
        "schema_version": 2,
        "mode": "diagd_probe",
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "host": args.host,
        "host_http_up": host_up,
        "http_liveness": http_liveness,
        "udp": udp,
        "tcp": tcp,
        "udp_responsive": any_udp,
        "tcp_open": any_tcp,
        "unlock_attempted": False,
        "wire_format": {
            "transport": "UDP HDLC (0x7E / escape 0x7D) + PPP FCS (residual 0xF0B8)",
            "default_port_hypothesis": 1280,
            "payload": "cmd@0 flag@1 field@11 (8-char password for unlock)",
            "telnet_cmd": "0x47 flag=1 → AT_SetDatalockEx + NV15 + busybox telnetd :8023",
            "readonly_cmds": [f"0x{c:02x}" for c in READONLY_PROBE_CMDS],
        },
        "policy": [
            "Default mode never submits datalock passwords.",
            "Unlock requires NEXA_APPROVE_DIAGD=1 and --i-approve-diagd-shell.",
            "Password attempts are refused when no probe reply is observed.",
            "Wrong datalock passwords can trip a 3-strike wait lock — do not guess.",
            "SIM-lock AT bytes 0x42/0x43 are rejected by the framer (lab policy).",
        ],
    }

    if args.attempt_cversion_unlock:
        approved = os.environ.get("NEXA_APPROVE_DIAGD") == "1" and args.i_approve_diagd_shell
        if not approved:
            report["unlock_refused"] = "missing NEXA_APPROVE_DIAGD=1 and/or --i-approve-diagd-shell"
            print("nexa-diagd-probe: unlock refused (approval gates)", file=sys.stderr)
        elif not any_udp:
            report["unlock_refused"] = "no diagd UDP probe reply — refusing password send"
            print("nexa-diagd-probe: no responsive diagd UDP endpoint; not sending password", file=sys.stderr)
        else:
            password = getpass.getpass("diagd modem datalock (8 chars, not logged): ")
            try:
                responsive_port = next(r["port"] for r in udp if r.get("responsive"))
                result = send_unlock_udp(args.host, responsive_port, password, args.timeout)
                report["unlock_attempted"] = True
                report["unlock_result"] = {
                    k: v for k, v in result.items() if k != "password"
                }
                print(
                    json.dumps(
                        {
                            "unlock_attempted": True,
                            "ok": result.get("ok"),
                            "text": result.get("text"),
                            "wait_locked": result.get("wait_locked"),
                        }
                    ),
                    file=sys.stderr,
                )
            except ValueError as error:
                report["unlock_refused"] = str(error)
                print(f"nexa-diagd-probe: {error}", file=sys.stderr)
            finally:
                password = ""  # noqa: F841

    out = workspace / "diagd-probe.json"
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    out.chmod(0o600)
    print(
        json.dumps(
            {
                "written": str(out),
                "host_http_up": host_up,
                "udp_responsive": any_udp,
                "tcp_open_ports": [r["port"] for r in tcp if r.get("open")],
                "unlock_attempted": report["unlock_attempted"],
                "unlock_refused": report.get("unlock_refused"),
            },
            indent=2,
        )
    )
    if any_udp or any_tcp:
        return 0
    return 0 if host_up else 2


if __name__ == "__main__":
    raise SystemExit(main())
