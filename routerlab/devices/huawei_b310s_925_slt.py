"""Device profile for the SLT Huawei B310s-925 research sample."""

from pathlib import Path
from hashlib import sha256

from routerlab.core import Sample, identify, inspect_zip, write_partition
from routerlab.cpio import extract_newc
from routerlab.platforms import balong

DEVICE = "huawei-b310s-925-slt"
PRODUCT_NAME = "B310s-925"
VERSION = "21.321.03.01.1226"
HARDWARE_REVISION = "WL1B310CM"
PLATFORM = "Balong Hi6921"
MANAGEMENT_PROTOCOL = "huawei_api"
# Historical offline research sample. Live primary target is huawei-b310s-925-slt-21.333.
PRIMARY_TARGET = False
HARDWARE_FAMILY = "WL1B310CM"
RELATED_LIVE_DEVICE = "huawei-b310s-925-slt-21.333"
MEMBER = f"full/B310s-925_UPDATE_{VERSION}.BIN"
IMAGE = Sample("update-image", 67692928, "97efdeb169590ce672cca6e7e3fc6be4e7067684d916d61e06534692a7d35c18")
SAMPLES = (
    IMAGE,
    Sample("online-update-zip", 39992790, "5a1ead930a09d0eee46cf44aae29165b8a973d17aadeeb9da20d19d1a5c0f584"),
    Sample("distribution-7z", 71576248, "2ca9af82c7581770fd6adf1109af43a7338ccb44d35f705dafa08127eafe3082"),
)

INSTALL_INTERFACES = {
    "stock_webui_online_update": True,
    "stock_webui_local_update": True,
    "webui_only_package": False,
    "status": "static_webui_evidence_full_package_expected",
}

BACKUP_INTERFACES = {
    "authenticated_update_bin_copy": "required_offline",
    "nv_export": "unverified",
    "status": "keep_SHA256_authenticated_UPDATE_BIN_before_any_write",
}

RECOVERY_NOTES = (
    "See docs/recovery-b310s-925.md — hardware recovery unverified in this lab.",
    "Preserve the recorded UPDATE.BIN (size + SHA-256) as rollback material.",
    "Do not flash experimental splices; cryptographic signature strategy remains unsolved.",
)


ON_DEVICE_RUNTIME = {
    "nexa_router_os_target": True,
    "arch": "armv7",
    "role": "offline_abi_and_ptable_reference_for_live_21.333",
    "stock_shell": False,
    "gated_shell_candidate": "diagd_telnet_8023",
    "userspace_seed": "prototypes/nexa-router-os",
    "userdata_mib": 10,
    "online_mib": 180,
    "preferred_vpn": "stock_xl2tpd",
    "rf_duplex": "TDD",
    "rf_bands_public": ("B38", "B40"),
    "stock_operatorlist_plmn": ("41312",),
    "do_not_flash_onto_live_21_333": True,
}


def expected_identity() -> dict:
    return {
        "device_id": DEVICE,
        "device_name": PRODUCT_NAME,
        "software_version": VERSION,
        "hardware_version": HARDWARE_REVISION,
        "management_protocol": MANAGEMENT_PROTOCOL,
        "platform": PLATFORM,
        "primary_target": PRIMARY_TARGET,
        "offline_sample_sha256": IMAGE.sha256,
        "offline_sample_bytes": IMAGE.size,
        "on_device_runtime": dict(ON_DEVICE_RUNTIME),
    }


def match_live_summary(summary: dict) -> dict:
    """Compare live diagnostics against the verified offline B310s-925 sample."""
    live_name = (summary.get("device_name") or "").strip()
    live_fw = (summary.get("software_version") or "").strip()
    live_hw = (summary.get("hardware_version") or "").strip()
    hw_family = live_hw.upper().startswith(HARDWARE_FAMILY.upper()) if live_hw else False
    matches = {
        "device_name": live_name.upper() == PRODUCT_NAME.upper() if live_name else False,
        "software_version": live_fw == VERSION if live_fw else False,
        "hardware_version": live_hw.upper() == HARDWARE_REVISION.upper() if live_hw else False,
        "hardware_family": hw_family,
        "management_protocol_huawei_api": summary.get("protocol") == MANAGEMENT_PROTOCOL,
    }
    same_product = matches["device_name"] and matches["management_protocol_huawei_api"]
    compatible = all(
        (
            matches["device_name"],
            matches["software_version"],
            matches["hardware_version"],
            matches["management_protocol_huawei_api"],
        )
    )
    if compatible:
        verdict = "MATCH: live device identity aligns with the offline 21.321 B310s-925 sample"
    elif same_product and live_fw and live_fw != VERSION:
        verdict = (
            "PARTIAL: live unit is B310s-925 on Huawei API, but firmware build "
            f"{live_fw} differs from offline sample {VERSION}; "
            f"use --device {RELATED_LIVE_DEVICE} for the live revision"
        )
    elif same_product:
        verdict = "PARTIAL: live unit appears to be B310s-925; hardware/firmware fields incomplete or mismatched"
    else:
        verdict = "MISMATCH: live LAN device is not the verified Huawei B310s-925 sample target"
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
        "same_product_family": same_product,
        "compatible_with_offline_sample": compatible,
        "offline_firmware_sample_registered": True,
        "verdict": verdict,
        "install_interfaces": INSTALL_INTERFACES,
        "backup_interfaces": BACKUP_INTERFACES,
        "recovery_notes": list(RECOVERY_NOTES),
    }


def inspect(path: Path) -> dict:
    sample = identify(path, SAMPLES)
    report = {
        "device": DEVICE,
        "firmware": VERSION,
        "platform": "Balong Hi6921",
        "kind": sample.kind,
        "bytes": sample.size,
        "sha256": sample.sha256,
    }
    if sample == IMAGE:
        report.update(balong.inspect_image(path, first_partition=0x5C, image_bytes=IMAGE.size))
    elif sample.kind == "online-update-zip":
        details = inspect_zip(path, MEMBER)
        if details["image_sha256"] != IMAGE.sha256:
            raise ValueError("ZIP payload differs from the recorded standalone image")
        report.update(details)
    return report


# Labels follow the upstream BalongFlash partition-code table.
PARTITIONS = {
    "0x00110000": ("Fastboot", "raw ARM boot image candidate", "Bootloader; exact boot order unverified"),
    "0x00200000": ("M3Boot_R11", "opaque binary", "M3 boot component inferred from partition label"),
    "0x00010000": ("M3Boot-ptable", "pTableHead table", "Partition metadata; live flash layout unverified"),
    "0x00090000": ("Kernel_R11", "Huawei KERNEL wrapper / ARM zImage", "Linux kernel"),
    "0x00220000": ("VxWorks_R11", "VXWORKS-tagged image", "Modem RTOS image; runtime role unverified"),
    "0x00230000": ("M3Image_R11", "M3IMAGE-tagged image", "M3 firmware component"),
    "0x00240000": ("DSP_R11", "DSP-tagged image", "DSP firmware component"),
    "0x00250000": ("Nvdload_R11", "nv-tagged records", "Nonvolatile configuration candidate; schema unverified"),
    "0x00590000": ("System", "CPIO newc", "Linux userspace / root filesystem content"),
    "0x005a0000": ("APP", "CPIO newc", "Router application services and configuration"),
    "0x005b0000": ("WEBUI", "CPIO newc", "Web interface assets and configuration"),
}

EVIDENCE = {
    "System": ("bin/busybox", "bin/linker", "etc/autorun.sh", "etc/huawei_process_start",
               "bin/dhcps", "bin/smbd", "bin/miniupnpd"),
    "APP": ("bin/webserver", "bin/router", "bin/pppd", "bin/atproxy", "bin/syswatch", "bin/cwmp"),
    "WEBUI": ("WebApp/common/css/main.css.gz", "WebApp/common/config/webserver/config.xml"),
}


def extract(path: Path, destination: Path, report: dict) -> None:
    if report["kind"] != IMAGE.kind:
        raise ValueError("extraction requires the recorded standalone update image")
    if tuple(row["code"] for row in report["partitions"]) != tuple(PARTITIONS):
        raise ValueError("partition chain differs from the recorded layout")
    if report["bytes_after_partition_chain"]:
        raise ValueError("unexpected bytes after the recorded partition chain")
    with path.open("rb") as source:
        image = source.read(IMAGE.size + 1)
    if sha256(image).hexdigest() != IMAGE.sha256:
        raise ValueError("firmware input changed after inspection")

    report["schema_version"] = 1
    report["hardware_revision_from_release_notes"] = "WL1B310CM"
    report["analysis_scope"] = "Static evidence from the supplied image. Runtime roles and flash layout are unverified."
    report["components"] = {}
    for row in report["partitions"]:
        name, image_format, purpose = PARTITIONS[row["code"]]
        offset = row["stored_payload_offset"]
        data = image[offset:offset + row["stored_payload_bytes"]]
        row.update(name=name, format=image_format, purpose=purpose)
        row["extracted_payload"] = write_partition(destination / f"{name}.bin", data)

        if image_format == "CPIO newc":
            archive = extract_newc(data, destination / name)
            entries = set(archive.get("files", []))
            row["filesystem"] = {
                "path": name,
                "regular_files": archive["regular_files"],
                "directories": archive["directories"],
                "symlinks": archive["symlinks"],
                "skipped_entries": archive["skipped_entries"],
                "manifest": archive["manifest"],
            }
            report["components"][name] = {
                "role": purpose,
                "evidence_paths": [entry for entry in EVIDENCE[name] if entry in entries],
                "symlink_count": archive["symlinks"],
            }
        elif name == "Kernel_R11":
            kernel, unpacked = balong.inspect_kernel(data, gzip_offset=22428)
            kernel["decompressed_image"] = write_partition(destination / "linux-kernel.raw", unpacked)
            report["components"]["Linux"] = kernel
    report["components"]["modem"] = {
        "inferred_role": "Modem and auxiliary core firmware",
        "evidence_partitions": ["VxWorks_R11", "M3Boot_R11", "M3Image_R11", "DSP_R11", "Nvdload_R11"],
        "application_evidence": ["APP/bin/atproxy", "APP/bin/pppd"],
    }
