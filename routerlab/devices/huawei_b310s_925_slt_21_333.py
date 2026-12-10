"""Live SLT Huawei B310s-925 revision 21.333.01.32.1226 (WL1B310CM01).

This adapter is separate from the older offline research sample
`huawei-b310s-925-slt` (21.321.03.01.1226 / WL1B310CM).

No authenticated offline UPDATE.BIN is registered yet. Live identity comes from
read-only authenticated diagnostics. Do not treat third-party download listings
as verified packages until size + SHA-256 are recorded from a trusted acquisition.
"""

from pathlib import Path

DEVICE = "huawei-b310s-925-slt-21.333"
PRODUCT_NAME = "B310s-925"
VERSION = "21.333.01.32.1226"
HARDWARE_REVISION = "WL1B310CM01"
HARDWARE_FAMILY = "WL1B310CM"
PLATFORM = "Balong Hi6921"
MANAGEMENT_PROTOCOL = "huawei_api"
PRIMARY_TARGET = True
RELATED_OFFLINE_SAMPLE_DEVICE = "huawei-b310s-925-slt"
SAMPLES = ()

# Marketing / release-string aliases seen in third-party listings (unverified).
RELEASE_ALIASES = (
    "V200R001B333D01SP32C1226",
    "B310s-925_UPDATE_21.333.01.32.1226.BIN",
)

INSTALL_INTERFACES = {
    "stock_webui_online_update": True,
    "stock_webui_local_update": True,
    "webui_only_package": False,
    "filemanager_upload_api": "/api/filemanager/upload",
    "status": "stock full-package local/online update expected; not exercised",
}

BACKUP_INTERFACES = {
    "authenticated_update_bin_copy": "required_once_package_acquired",
    "static_webui_config_xml_get": [
        "/config/global/config.xml",
        "/config/webuicfg/config.xml",
    ],
    "device_information_api": "/api/device/information",
    "phonebook_export_api": "/api/pb/pb-export",
    "sms_sim_backup_api": "/api/sms/backup-sim",
    "nv_export": "not_observed_as_stock_webui_feature",
    "full_nand_dump": "not_available_via_stock_webui",
    "status": (
        "Read-only: capture device identity + reachable config XML. "
        "pb-export/sms backup need auth and are not a firmware image backup."
    ),
}

RECOVERY_NOTES = (
    "Obtain an independently authenticated 21.333.01.32.1226 UPDATE.BIN before any write/recovery experiment.",
    "Community unlock-site packages are untrusted until hashed and provenance-checked.",
    "Stock recovery path remains WebUI local update with a matching signed full package; emergency USB paths unverified.",
    "Do not flash the older 21.321 sample onto this live unit without an approved downgrade/recovery plan.",
)

SIMLOCK_NOTES = (
    "Live unit reports SimLockEnable=1 with SimLockRemainTimes=10.",
    "Stock unlock UI posts to /api/pin/verify-simlock; wrong codes consume remain times.",
    "Authorized path: SLT/carrier unlock eligibility for the billed IMEI, or manufacturer process.",
    "Third-party unlock firmware/code vendors are out of lab policy; do not submit codes from this lab.",
)

FIRMWARE_ACQUISITION = {
    "status": "free_acquire_module_enabled",
    "expected_filename": "B310s-925_UPDATE_21.333.01.32.1226.BIN",
    "cli": (
        "python3 -B -m routerlab --device huawei-b310s-925-slt-21.333 --acquire-firmware"
    ),
    "free_channels": [
        {
            "source": "update.hicloud.com TDS",
            "claim": "official modem object store; historical G246/v83621 hosted 21.321 only",
            "authenticity": "official_when_reachable",
        },
        {
            "source": "ValdikSS hicloud manifest (gist)",
            "claim": "free historical TDS URL list; no 21.333.01.32.1226 entry observed",
            "authenticity": "manifest_only",
        },
        {
            "source": "3ginfo.ru",
            "claim": "free archive hosts 21.321.03.01.1226 SLT package; 21.333.01.32.1226 not listed",
            "authenticity": "public_free_archive",
        },
    ],
    "excluded_paid_channels": [
        "unlockmyrouter.com",
        "huaweiflashfiles.com",
        "easy-firmware.com",
        "halabtech.com",
    ],
    "router_backup_export": "stock APIs do not export installed UPDATE.BIN",
    "authenticated_update_probe": {
        "status": "UPDATE_STATUS_QUERYING_FAILED",
        "CurrentComponentStatus": 13,
        "url_list": "ERROR_UNKNOWN 100001 without check-new-version",
        "package_urls": False,
    },
    "blocker": (
        "Authenticated read-only APIs expose no package URLs or firmware export; "
        "free archives lack 21.333.01.32.1226. Use --acquire-from if a free BIN appears, "
        "otherwise continue live-API / offline-21.321 paths without flashing."
    ),
}


ON_DEVICE_RUNTIME = {
    "nexa_router_os_target": True,
    "arch": "armv7",
    "stock_shell": False,
    "gated_shell_candidate": "diagd_telnet_8023",
    "userspace_seed": "prototypes/nexa-router-os",
    "userdata_mib_from_related_ptable": 10,
    "preferred_vpn": "stock_xl2tpd",
    "v2ray_fit_userdata": "unlikely",
    "rf_duplex": "TDD",
    "rf_bands_public": ("B38", "B40"),
    "multi_sim_expectation": "tdd_fixed_wireless_after_unlock",
    "on_device_verify_script": "prototypes/nexa-router-os/scripts/nexa-verify-on-device.sh",
    "approval_doc": "docs/gated-execution-approval-b310s-925.md",
}


def expected_identity() -> dict:
    return {
        "device_id": DEVICE,
        "device_name": PRODUCT_NAME,
        "software_version": VERSION,
        "hardware_version": HARDWARE_REVISION,
        "hardware_family": HARDWARE_FAMILY,
        "management_protocol": MANAGEMENT_PROTOCOL,
        "platform": PLATFORM,
        "primary_target": PRIMARY_TARGET,
        "offline_sample_registered": False,
        "related_offline_sample_device": RELATED_OFFLINE_SAMPLE_DEVICE,
        "release_aliases": list(RELEASE_ALIASES),
        "on_device_runtime": dict(ON_DEVICE_RUNTIME),
    }


def _hardware_matches(live_hw: str) -> bool:
    if not live_hw:
        return False
    live = live_hw.upper()
    exact = HARDWARE_REVISION.upper()
    family = HARDWARE_FAMILY.upper()
    return live == exact or live.startswith(family)


def match_live_summary(summary: dict) -> dict:
    """Compare live diagnostics against this live-revision adapter."""
    live_name = (summary.get("device_name") or "").strip()
    live_fw = (summary.get("software_version") or "").strip()
    live_hw = (summary.get("hardware_version") or "").strip()
    matches = {
        "device_name": live_name.upper() == PRODUCT_NAME.upper() if live_name else False,
        "software_version": live_fw == VERSION if live_fw else False,
        "hardware_version": _hardware_matches(live_hw),
        "management_protocol_huawei_api": summary.get("protocol") == MANAGEMENT_PROTOCOL,
    }
    same_product = matches["device_name"] and matches["management_protocol_huawei_api"]
    compatible = all(matches.values())
    if compatible:
        verdict = (
            "MATCH: live device aligns with huawei-b310s-925-slt-21.333 "
            "(offline UPDATE.BIN still unregistered)"
        )
    elif same_product and live_fw == VERSION and not matches["hardware_version"]:
        verdict = "PARTIAL: firmware matches 21.333 but hardware string differs from WL1B310CM01"
    elif same_product:
        verdict = (
            "PARTIAL: B310s-925 on Huawei API, but firmware/hardware do not fully match "
            f"expected {VERSION} / {HARDWARE_REVISION}"
        )
    else:
        verdict = "MISMATCH: live device is not the SLT B310s-925 21.333 adapter target"

    return {
        "device_id": DEVICE,
        "expected": expected_identity(),
        "observed": {
            "device_name": live_name or None,
            "software_version": live_fw or None,
            "hardware_version": live_hw or None,
            "webui_version": summary.get("webui_version"),
            "management_protocol": summary.get("protocol"),
        },
        "matches": matches,
        "same_product_family": same_product,
        "compatible_with_offline_sample": False,
        "compatible_with_adapter_baseline": compatible,
        "offline_firmware_sample_registered": False,
        "firmware_acquisition": FIRMWARE_ACQUISITION,
        "verdict": verdict,
        "install_interfaces": INSTALL_INTERFACES,
        "backup_interfaces": BACKUP_INTERFACES,
        "recovery_notes": list(RECOVERY_NOTES),
        "simlock_notes": list(SIMLOCK_NOTES),
    }


def inspect(path: Path) -> dict:
    raise ValueError(
        "huawei-b310s-925-slt-21.333 has no registered offline firmware sample yet; "
        "place a verified UPDATE.BIN under acquisition workflow before inspect/extract"
    )


def extract(path: Path, destination: Path, report: dict) -> None:
    raise ValueError("offline extraction requires a registered 21.333.01.32.1226 sample")
