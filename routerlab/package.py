"""Offline Balong package validation, reconstruction and CPIO round-trips."""

from hashlib import sha256
from pathlib import Path

from routerlab.cpio import rebuild_newc_from_tree, roundtrip_newc
from routerlab.platforms import balong


def validate_update_image(path: Path, expected_sha256: str, expected_bytes: int, first_partition: int = 0x5C) -> dict:
    """Validate container structure and CRC blocks for a recorded sample."""
    size = path.stat().st_size
    if size != expected_bytes:
        raise ValueError("image size does not match the recorded sample")
    data = path.read_bytes()
    digest = sha256(data).hexdigest()
    if digest != expected_sha256:
        raise ValueError("image digest does not match the recorded sample")
    layout = balong.inspect_image(path, first_partition=first_partition, image_bytes=expected_bytes)
    rebuilt, reconstruction = balong.reconstruct_image(data, first_partition=first_partition)
    prefix = data[:first_partition]
    return {
        "schema_version": 2,
        "image_sha256": digest,
        "image_bytes": size,
        "prefix_sha256": sha256(prefix).hexdigest(),
        "prefix_nonzero_bytes": sum(1 for value in prefix if value),
        "dload_id": layout.get("dload_id"),
        "partition_count": len(layout["partitions"]),
        "bytes_after_partition_chain": layout["bytes_after_partition_chain"],
        "header_tag": "HWEW11.1",
        "partitions": layout["partitions"],
        "reconstruction": reconstruction,
        "rebuilt_sha256": sha256(rebuilt).hexdigest(),
        "signature_status": {
            "image_prefix_signature": "not present in first 0x5c bytes for this sample",
            "payload_checksum_blocks": "CRC-16 verified for all partitions",
            "embedded_cryptographic_signatures": reconstruction["embedded_signatures"],
            "deployable_modified_firmware": "blocked until signature regeneration is understood",
        },
    }


def validate_cpio_roundtrip(partition_bin: Path) -> dict:
    """Prove parse→repack equivalence for one CPIO partition payload."""
    data = partition_bin.read_bytes()
    if not data.startswith(b"070701"):
        raise ValueError("partition is not a CPIO newc archive")
    rebuilt, stats = roundtrip_newc(data)
    return {
        "path": partition_bin.name,
        "sha256_original": sha256(data).hexdigest(),
        "sha256_repacked": sha256(rebuilt).hexdigest(),
        **stats,
    }


def validate_filesystem_roundtrip(partition_bin: Path, tree: Path) -> dict:
    """Prove filesystem tree + manifest can rebuild the original CPIO bytes."""
    original = partition_bin.read_bytes()
    rebuilt = rebuild_newc_from_tree(tree)
    return {
        "path": partition_bin.name,
        "tree": tree.name,
        "sha256_original": sha256(original).hexdigest(),
        "sha256_rebuilt": sha256(rebuilt).hexdigest(),
        "exact_match": rebuilt == original,
        "bytes": len(original),
    }


def validate_extraction_roundtrips(run_dir: Path) -> dict:
    memory_results = []
    filesystem_results = []
    for name in ("System.bin", "APP.bin", "WEBUI.bin"):
        path = run_dir / name
        if path.is_file():
            memory_results.append(validate_cpio_roundtrip(path))
        tree = run_dir / name.removesuffix(".bin")
        if path.is_file() and tree.is_dir() and (tree / "cpio-manifest.json").is_file():
            filesystem_results.append(validate_filesystem_roundtrip(path, tree))
    return {
        "schema_version": 2,
        "memory_results": memory_results,
        "filesystem_results": filesystem_results,
        "all_exact": all(row["exact_match"] for row in memory_results + filesystem_results),
        "notes": [
            "Memory round-trip validates parse→repack against original partition bytes.",
            "Filesystem round-trip uses cpio-manifest.json plus materialized files/symlinks.",
            "Balong payload CRC-16 blocks are checksums; embedded 0xffaaaffa blobs are cryptographic signatures and are preserved, not regenerated.",
        ],
    }
