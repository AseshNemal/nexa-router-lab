"""Reusable offline overlay workspace for non-deployable customization experiments."""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import shutil
import stat

from routerlab.cpio import MANIFEST_NAME, rebuild_newc_from_tree, upsert_regular_file
from routerlab.platforms import balong
from routerlab.trust import compare_payloads

NON_DEPLOYABLE = "NON-DEPLOYABLE"
MARKER = {
    "deployable": False,
    "reason": [
        "Cryptographic signature regeneration is not implemented.",
        "Device authenticity, compatibility and recovery gates are unverified.",
        "Experimental artifacts are for offline research only.",
    ],
}


def _copy_tree(source: Path, destination: Path) -> None:
    if destination.exists():
        raise FileExistsError(f"refusing to overwrite {destination}")
    shutil.copytree(source, destination, symlinks=True)


def create_experiment(base_run: Path, experiment: Path, partitions: tuple[str, ...] = ("WEBUI",)) -> dict:
    """Create an experiment workspace with separate overlay/work/experimental areas."""
    if experiment.exists():
        raise FileExistsError("experiment directory already exists")
    experiment.mkdir(mode=0o700, parents=True)
    (experiment / "overlay").mkdir(mode=0o700)
    (experiment / "work").mkdir(mode=0o700)
    (experiment / "experimental").mkdir(mode=0o700)
    (experiment / "reports").mkdir(mode=0o700)
    (experiment / NON_DEPLOYABLE).write_text(
        json.dumps(MARKER, indent=2) + "\n", encoding="utf-8"
    )
    meta = {
        "schema_version": 1,
        "deployable": False,
        "base_run": base_run.name,
        "partitions": list(partitions),
        "status": "created",
    }
    for name in partitions:
        source = base_run / name
        if not source.is_dir() or not (source / MANIFEST_NAME).is_file():
            raise ValueError(f"base run is missing materialized {name} tree with manifest")
        (experiment / "overlay" / name).mkdir(mode=0o700)
        _copy_tree(source, experiment / "work" / name)
        meta.setdefault("sources", {})[name] = {
            "tree": name,
            "payload_bin": f"{name}.bin",
            "original_sha256": sha256((base_run / f"{name}.bin").read_bytes()).hexdigest()
            if (base_run / f"{name}.bin").is_file()
            else None,
        }
    (experiment / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return meta


def seed_overlay_from_directory(experiment: Path, partition: str, overlay_source: Path) -> dict:
    """Copy files from a prototype overlay directory into experiment/overlay/<partition>."""
    target_root = experiment / "overlay" / partition
    if not target_root.is_dir():
        raise ValueError(f"experiment has no overlay slot for {partition}")
    copied = []
    # Prefer a WebApp subtree when present so docs/README stay out of firmware trees.
    root = overlay_source / "WebApp" if (overlay_source / "WebApp").is_dir() else overlay_source
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if path.name in {"README.md", "Makefile"} or path.name.startswith("."):
            continue
        rel = path.relative_to(overlay_source if root == overlay_source else overlay_source)
        if root != overlay_source:
            rel = Path("WebApp") / path.relative_to(root)
        dest = target_root / rel
        dest.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        dest.write_bytes(path.read_bytes())
        dest.chmod(0o600)
        copied.append(rel.as_posix())
    return {"partition": partition, "files": copied}


def apply_overlays(experiment: Path) -> dict:
    """Apply overlay files onto work trees and sync CPIO manifests."""
    meta = json.loads((experiment / "meta.json").read_text(encoding="utf-8"))
    changes = []
    for partition in meta["partitions"]:
        overlay_root = experiment / "overlay" / partition
        work_root = experiment / "work" / partition
        for path in sorted(overlay_root.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(overlay_root).as_posix()
            content = path.read_bytes()
            info = upsert_regular_file(work_root, rel, content, mode=stat.S_IFREG | 0o644)
            changes.append({"partition": partition, **info, "sha256": sha256(content).hexdigest()})
    report = {
        "schema_version": 1,
        "deployable": False,
        "file_changes": changes,
        "changed_files": len(changes),
    }
    (experiment / "reports" / "file-changes.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    meta["status"] = "overlay-applied"
    (experiment / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return report


def rebuild_experimental_partitions(experiment: Path, base_run: Path) -> dict:
    """Rebuild experimental CPIO payloads and offline CRC blocks; never mark deployable."""
    meta = json.loads((experiment / "meta.json").read_text(encoding="utf-8"))
    partition_reports = []
    for partition in meta["partitions"]:
        work = experiment / "work" / partition
        payload = rebuild_newc_from_tree(work, allow_size_updates=True)
        out = experiment / "experimental" / f"{partition}.bin"
        if out.exists():
            out.unlink()
        out.write_bytes(payload)
        out.chmod(0o600)
        original = base_run / f"{partition}.bin"
        comparison = compare_payloads(original, out, label=partition)

        # Offline CRC consistency: rebuild checksum block for the experimental payload
        # using the original partition header template from the base image extraction metadata
        # is unavailable here; synthesize with default blocksize 4096 for packaging research.
        blocksize = 4096
        checksum = balong.build_checksum_block(payload, blocksize)
        # Validate that recomputed CRCs match a freshly built block (self-consistency).
        words = len(checksum) // 2
        ok = True
        for index in range(words):
            start = index * blocksize
            chunk = payload[start:start + blocksize]
            stored = int.from_bytes(checksum[index * 2:(index + 1) * 2], "little")
            if balong.crc16(chunk) != stored:
                ok = False
                break
        crc_report = {
            "partition": partition,
            "blocksize": blocksize,
            "checksum_words": words,
            "checksum_sha256": sha256(checksum).hexdigest(),
            "self_consistent": ok,
            "cryptographic_signature_regenerated": False,
            "deployable": False,
        }
        (experiment / "experimental" / f"{partition}.crc16").write_bytes(checksum)
        partition_reports.append({
            "partition": partition,
            "experimental_payload": out.name,
            "comparison": comparison,
            "crc": crc_report,
        })
    report = {
        "schema_version": 1,
        "deployable": False,
        "partitions": partition_reports,
        "warning": "Experimental payloads are non-deployable. Signature metadata is not regenerated.",
    }
    (experiment / "reports" / "partition-changes.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    meta["status"] = "experimental-rebuilt"
    (experiment / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return report


def build_preview_from_experiment(experiment: Path, partition: str = "WEBUI") -> Path:
    """Create a localhost-ready preview tree from the experimental work tree."""
    from routerlab.webui import decompress_tree

    work = experiment / "work" / partition
    preview = experiment / "preview"
    if preview.exists():
        shutil.rmtree(preview)
    # Work trees may already contain uncompressed overlay HTML; copy then gunzip remaining.
    decompress_tree(work, preview)
    return preview
