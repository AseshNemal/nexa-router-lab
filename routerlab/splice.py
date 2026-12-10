"""Non-deployable WEBUI-only container splice dry-run."""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path

from routerlab.platforms import balong

WEBUI_CODE = 0x005B0000


def webui_only_dry_run(
    original_image: Path,
    experimental_webui_payload: Path,
    output_image: Path,
    report_path: Path,
) -> dict:
    """Splice an experimental WEBUI payload into a recorded update image for offline study."""
    if output_image.exists():
        raise FileExistsError("refusing to overwrite experimental image")
    data = original_image.read_bytes()
    payload = experimental_webui_payload.read_bytes()
    if not payload.startswith(b"070701"):
        raise ValueError("experimental WEBUI payload must be a CPIO newc archive")
    rebuilt, report = balong.splice_partition_payload(data, WEBUI_CODE, payload)
    output_image.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    output_image.write_bytes(rebuilt)
    output_image.chmod(0o600)
    marker = {
        "deployable": False,
        "artifact": output_image.name,
        "reason": report["warnings"],
    }
    (output_image.parent / "NON-DEPLOYABLE").write_text(
        json.dumps(marker, indent=2) + "\n", encoding="utf-8"
    )
    report.update({
        "written_image": str(output_image),
        "experimental_webui_sha256": sha256(payload).hexdigest(),
        "marker": "NON-DEPLOYABLE",
    })
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    report_path.chmod(0o600)
    report["written_report"] = str(report_path)
    return report
