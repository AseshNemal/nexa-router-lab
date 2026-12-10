"""Offline firmware trust-chain analysis. Does not bypass signatures."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path

from routerlab.platforms import balong


def analyze_trust_chain(image_path: Path | None = None, run_dir: Path | None = None) -> dict:
    """Describe CRC vs cryptographic authentication using verified sample evidence."""
    report = {
        "schema_version": 1,
        "deployable": False,
        "layers": [
            {
                "layer": "update_container_prefix",
                "role": "dload_id / file type byte in first 0x5c bytes",
                "mechanism": "metadata",
                "cryptographic": False,
                "verified_on_sample": True,
                "notes": "Almost entirely zero aside from dload_id; not a signature block.",
            },
            {
                "layer": "per_partition_header_crc",
                "role": "integrity of 98-byte Balong pheader",
                "mechanism": "CRC-16 (BalongFlash util.c)",
                "cryptographic": False,
                "verified_on_sample": True,
            },
            {
                "layer": "per_partition_payload_crc_block",
                "role": "integrity of stored partition payload in blocksize chunks",
                "mechanism": "CRC-16 words after pheader",
                "cryptographic": False,
                "verified_on_sample": True,
                "notes": "Required for consistent packaging; not equivalent to authentication.",
            },
            {
                "layer": "embedded_digital_signature",
                "role": "cryptographic authentication presented during download-mode update",
                "mechanism": "blob ending with 0xffaaaffa inside selected payloads; BalongFlash ^SIGNVER flow",
                "cryptographic": True,
                "verified_on_sample": True,
                "notes": (
                    "On this sample the Fastboot payload embeds the signature region. "
                    "Coverage of other partitions is not independently proven; treat whole-image "
                    "acceptance as signature-gated and unverified for modified WebUI/APP alone."
                ),
            },
            {
                "layer": "runtime_webui_app_files",
                "role": "files inside WEBUI/APP CPIO archives",
                "mechanism": "no separate per-file signature observed in static evidence",
                "cryptographic": False,
                "verified_on_sample": "static_only",
                "independent_integrity_requirements": {
                    "package_level": "WEBUI/APP payloads still carry Balong CRC-16 blocks when packaged",
                    "file_level_signature": "not observed",
                    "runtime_checks": "unverified",
                },
            },
        ],
        "policy": [
            "CRC validation proves packaging integrity, not authenticity.",
            "Cryptographic signature metadata must be preserved and never stripped or forged.",
            "Experimental overlays remain non-deployable until authenticity and recovery gates pass.",
        ],
    }

    if image_path is not None and image_path.is_file():
        data = image_path.read_bytes()
        records = balong.parse_partitions(data)
        report["image_sha256"] = sha256(data).hexdigest()
        report["embedded_signatures"] = [
            {
                "code": f"0x{record.code:08x}",
                "bytes": record.embedded_signature_bytes,
                "pubkey_hash": record.embedded_signature_pubkey_hash,
            }
            for record in records
            if record.embedded_signature_bytes
        ]
        report["all_partition_crc_ok"] = all(
            record.header_crc_ok and record.checksum_block_ok for record in records
        )

    if run_dir is not None:
        report["run_dir"] = run_dir.name
        for name in ("WEBUI.bin", "APP.bin", "System.bin", "Fastboot.bin"):
            path = run_dir / name
            if path.is_file():
                payload = path.read_bytes()
                sign_size, pubkey = balong.signature_info(payload)
                report.setdefault("partition_payloads", []).append({
                    "path": name,
                    "sha256": sha256(payload).hexdigest(),
                    "bytes": len(payload),
                    "embedded_signature_bytes": sign_size,
                    "embedded_signature_pubkey_hash": pubkey,
                })
    return report


def compare_payloads(original: Path, experimental: Path, *, label: str | None = None) -> dict:
    """File-level offline comparison of original vs experimental partition payloads."""
    left = original.read_bytes()
    right = experimental.read_bytes()
    same = left == right
    left_sig, left_hash = balong.signature_info(left)
    right_sig, right_hash = balong.signature_info(right)
    return {
        "schema_version": 1,
        "label": label or f"{original.name}->{experimental.name}",
        "original_path": str(original),
        "experimental_path": str(experimental),
        "original_sha256": sha256(left).hexdigest(),
        "experimental_sha256": sha256(right).hexdigest(),
        "original_bytes": len(left),
        "experimental_bytes": len(right),
        "identical": same,
        "byte_delta": len(right) - len(left),
        "original_signature_bytes": left_sig,
        "experimental_signature_bytes": right_sig,
        "signature_metadata_preserved": left_sig == right_sig and left_hash == right_hash,
        "deployable": False,
        "notes": [
            "Comparison is offline only.",
            "Preserved signature metadata does not imply device acceptance of a modified image.",
        ],
    }
