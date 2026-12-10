#!/usr/bin/env python3
"""Read-only SIM/operator snapshot for the live B310s-925.

Does not port-scan, does not call verify-simlock, does not change settings.
Useful after inserting an SLT (or other) SIM to separate lock vs RF.

  python3 tools/nexa-sim-watch.py --url http://192.168.1.1/ --prompt-credentials
"""

from __future__ import annotations

import argparse
import getpass
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from routerlab.live import HuaweiLiveSession  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--url", default="http://192.168.1.1/")
    ap.add_argument("--prompt-credentials", action="store_true")
    ap.add_argument("--username", default=None)
    ap.add_argument("--password", default=None)
    ap.add_argument(
        "--workspace",
        type=Path,
        default=ROOT / ".local" / "live" / "huawei-b310s-925-slt-21.333",
    )
    args = ap.parse_args()

    user = args.username
    pw = args.password
    if args.prompt_credentials:
        user = input("router user: ").strip() or "admin"
        pw = getpass.getpass("router password: ")

    session = HuaweiLiveSession(args.url, username=user, password=pw)
    simlock = session.get("/api/pin/simlock")
    pin = session.get("/api/pin/status")
    info = session.get("/api/device/information", redact=False)
    mon = session.get("/api/monitoring/status")
    dial = session.get("/api/dialup/mobile-dataswitch")

    info_data = info.get("data") or {}
    imsi = str(info_data.get("Imsi") or info_data.get("imsi") or "")
    report = {
        "schema_version": 1,
        "mode": "sim_watch_readonly",
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "authenticated": session.authenticated,
        "simlock": (simlock.get("data") or {}),
        "pin": (pin.get("data") or {}),
        "monitoring": (mon.get("data") or {}),
        "dataswitch": (dial.get("data") or {}),
        "inserted_sim": {
            "imsi_present": bool(imsi),
            "imsi_mcc": imsi[:3] if len(imsi) >= 3 else None,
            "imsi_mnc": imsi[3:5] if len(imsi) >= 5 else None,
            "operator_hint": (
                "SLT(41312)"
                if imsi.startswith("41312")
                else ("Mobitel(41301)" if imsi.startswith("41301") else "unknown/other")
            ),
            "imsi_redacted": True,
        },
        "policy": [
            "Never posts verify-simlock.",
            "Prefer SLT / TDD fixed-wireless SIMs after official unlock.",
        ],
    }
    args.workspace.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = args.workspace / "sim-watch.json"
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    path.chmod(0o600)
    print(json.dumps(report, indent=2))
    print(f"written={path}", file=sys.stderr)
    return 0 if session.authenticated else 1


if __name__ == "__main__":
    raise SystemExit(main())
