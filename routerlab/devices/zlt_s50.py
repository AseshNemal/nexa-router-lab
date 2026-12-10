"""Device adapter for observed ZLT S50 LAN CPE (CGI RequestCmd management).

This is a secondary adapter preserved from Phase 6 live diagnostics. It is not
the primary Nexa Router Lab customization target. No authenticated offline
firmware sample is registered for this device yet — identity fields below are
research baselines from read-only LAN observation only.
"""

from pathlib import Path

DEVICE = "zlt-s50"
PRODUCT_NAME = "ZLT S50"
# Observed live baselines (not SHA-256-authenticated offline samples).
VERSION = "1.11.6"
HARDWARE_REVISION = "TZ7.823.395"
CONFIG_BASELINE = "S50-SC001_3.0.16 + S50-SC001-UP_3.0.16"
PLATFORM = "Yocto SL8563-class (observed from WebUI strings; unverified silicon)"
MANAGEMENT_PROTOCOL = "cgi_http"
PRIMARY_TARGET = False
SAMPLES = ()

EVIDENCE = {
    "management": "/cgi-bin/http.cgi JSON RequestCmd",
    "webui": "Vue/Element assets; html/home.html; login.html",
    "observed_lan_mac_oui_note": "LAN MAC may use a Huawei OUI on some units; do not treat OUI alone as model proof",
}

INSTALL_INTERFACES = {
    "cgi_sys_update_cmd": 5,
    "cgi_update_partial_cmd": 106,
    "cgi_config_update_cmd": 184,
    "xml_action_upload_mentioned_in_webui": True,
    "stock_huawei_api": False,
    "status": "observed_in_webui_not_exercised",
}

BACKUP_INTERFACES = {
    "cgi_config_export_cmd": 180,
    "status": "endpoint_observed_in_webui_not_invoked",
}

RECOVERY_NOTES = (
    "No authenticated offline UPDATE.BIN sample is registered for zlt-s50.",
    "WebUI exposes SYS_UPDATE / UPDATE_PARTIAL / RESTORE_DEFAULT command IDs; none are invoked by this lab.",
    "Carrier/operator lock lists may appear in INIT_PAGE; do not submit unlock codes from this lab.",
    "B310 Balong splice/recovery assumptions do not transfer to this adapter.",
)


ON_DEVICE_RUNTIME = {
    "nexa_router_os_target": False,
    "arch": "unverified",
    "role": "secondary_live_diagnostics_only",
    "stock_shell": "unverified",
    "userspace_seed": None,
    "multi_model_support": {
        "status": "diagnostics_adapter_only",
        "reuse_b310_nexa_seed": False,
        "required_before_nexa_port": [
            "authenticated offline firmware sample (size + SHA-256)",
            "confirmed CPU/ABI and rootfs layout",
            "stock shell or signed install channel research",
            "separate approval package — do not reuse B310 diagd/8023 assumptions",
        ],
    },
    "note": "Do not reuse Balong Nexa install assumptions on ZLT without a verified sample.",
}


def expected_identity() -> dict:
    return {
        "device_id": DEVICE,
        "device_name": PRODUCT_NAME,
        "software_version": VERSION,
        "hardware_version": HARDWARE_REVISION,
        "webui_version": CONFIG_BASELINE,
        "management_protocol": MANAGEMENT_PROTOCOL,
        "platform": PLATFORM,
        "primary_target": PRIMARY_TARGET,
        "on_device_runtime": dict(ON_DEVICE_RUNTIME),
    }


def match_live_summary(summary: dict) -> dict:
    """Compare a live diagnostics summary against this adapter's baselines."""
    live_name = (summary.get("device_name") or summary.get("board_type") or "").strip()
    live_fw = (summary.get("software_version") or "").strip()
    live_hw = (summary.get("hardware_version") or "").strip()
    protocol_ok = summary.get("protocol") == MANAGEMENT_PROTOCOL
    name_ok = "S50" in live_name.upper() if live_name else False
    matches = {
        "device_family_s50": name_ok,
        "software_version_baseline": live_fw == VERSION if live_fw else False,
        "hardware_version_baseline": live_hw == HARDWARE_REVISION if live_hw else False,
        "management_protocol": protocol_ok,
    }
    compatible = matches["device_family_s50"] and protocol_ok
    return {
        "device_id": DEVICE,
        "expected": expected_identity(),
        "observed": {
            "device_name": live_name or None,
            "software_version": live_fw or None,
            "hardware_version": live_hw or None,
            "webui_version": summary.get("webui_version"),
            "management_protocol": summary.get("protocol"),
            "board_type": summary.get("board_type"),
        },
        "matches": matches,
        "compatible_with_adapter_baseline": compatible,
        "offline_firmware_sample_registered": False,
        "verdict": (
            "MATCH: live CGI device aligns with the zlt-s50 adapter baseline (no offline sample gate)"
            if compatible
            else "MISMATCH: live device does not match the zlt-s50 adapter baseline"
        ),
        "install_interfaces": INSTALL_INTERFACES,
        "backup_interfaces": BACKUP_INTERFACES,
        "recovery_notes": list(RECOVERY_NOTES),
    }


def inspect(path: Path) -> dict:
    raise ValueError(
        "zlt-s50 has no registered offline firmware samples; use --diagnose / --discover-router"
    )


def extract(path: Path, destination: Path, report: dict) -> None:
    raise ValueError("zlt-s50 offline extraction is not supported without a registered sample")
