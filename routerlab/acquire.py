"""Free firmware acquisition with provenance verification.

Searches official Huawei TDS/hicloud paths, public free archives, historical
manifests, and authenticated read-only router update metadata. Downloads only
to `.local/`. Never triggers online update, flash, settings changes, or SIM unlock.

Paid unlock / premium firmware shops are explicitly excluded.
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from http.cookiejar import CookieJar
from pathlib import Path
import json
import re
import ssl
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile

from routerlab.diagnostics import (
    _csrf_tokens_from_html,
    _direct_opener,
    _huawei_encode_password,
    _NET_ERRORS,
    _private_host_ok,
    _request,
    _xml_map,
)
from routerlab.platforms import balong

SCHEMA_VERSION = 1
USER_AGENT = "nexa-router-lab-acquire/0.1"

# Endpoints that start download / upgrade flows. Never call these.
FORBIDDEN_ROUTER_PATHS = frozenset(
    {
        "/api/online-update/check-new-version",
        "/api/online-update/ack-newversion",
        "/api/online-update/ack-readytoupdate",
        "/api/online-update/cancel-downloading",
        "/api/filemanager/upload",
        "/api/pin/verify-simlock",
        "/api/device/restore",
        "/api/device/control",
    }
)

# Read-only online-update GETs (huawei-lte-api OnlineUpdate.* without check/ack).
READONLY_UPDATE_GETS = (
    "/api/online-update/configuration",
    "/api/online-update/status",
    "/api/online-update/url-list",
    "/api/online-update/autoupdate-config",
    "/api/online-update/upgrade-messagebox",
    "/api/monitoring/check-notifications",
)

# From stock update.js (B310-class WebUI).
ONLINE_UPDATE_STATUS_NAMES = {
    10: "UPDATE_STATUS_IDLE",
    11: "UPDATE_STATUS_QUERYING",
    12: "UPDATE_NEWVERSION_FOUND",
    13: "UPDATE_STATUS_QUERYING_FAILED",
    14: "UPDATE_UP_TO_DATE",
    20: "UPDATE_DOWNLOAD_FAILED",
    30: "UPDATE_DOWNLOAD_PROGRESSING",
    31: "UPDATE_DOWNLOAD_PENDING",
    40: "UPDATE_DOWNLOAD_COMPLETE",
    50: "UPDATE_READYTO_UPDATE",
    60: "UPDATE_PROGRESSING",
    70: "UPDATE_FAILED_HAVEDATA",
    80: "UPDATE_FAILED_NODATA",
    90: "UPDATE_SUCCESSFUL_HAVEDATA",
    100: "UPDATE_SUCCESSFUL_NODATA",
}

PAID_HOST_MARKERS = (
    "unlockmyrouter",
    "huaweiflashfiles",
    "easy-firmware.com",
    "newunlockcode",
    "halabtech.com",
)

VALDIKSS_MANIFEST_URL = (
    "https://gist.githubusercontent.com/ValdikSS/"
    "f0f0d5ab9444b74ffedb7a41572bbbb5/raw"
)

# Path templates reused by ValdikSS-style modem TDS objects.
TDS_HOSTS = (
    "http://update.hicloud.com:8180",
    "http://update2.hicloud.com:8180",
)

TDS_PREFIXES = (
    "/TDS/data/files/p9/s91/G246/g0",
    "/TDS/data/files/p9/s91/G245/g0",
    "/TDS/data/files/p9/s92/G247/g0",
    "/TDS/data/files/p9/s43/G134/g1",
    "/TDS/data/files/p9/s93/G249/g0",
)

THREE_GINFO_PAGES = (
    "https://3ginfo.ru/downloads2204.html",  # known free SLT 21.321 listing
    "https://3ginfo.ru/downloads2203.html",
    "https://3ginfo.ru/downloads2205.html",
    "https://3ginfo.ru/downloads2449.html",
)


@dataclass(frozen=True)
class AcquireTarget:
    device_id: str
    product_name: str
    software_version: str
    hardware_revision: str
    hardware_family: str
    expected_filename: str
    release_aliases: tuple[str, ...] = ()


def target_from_device(device_module) -> AcquireTarget:
    aliases = tuple(getattr(device_module, "RELEASE_ALIASES", ()) or ())
    expected = getattr(device_module, "FIRMWARE_ACQUISITION", {}) or {}
    filename = expected.get("expected_filename") or (
        f"{device_module.PRODUCT_NAME}_UPDATE_{device_module.VERSION}.BIN"
    )
    return AcquireTarget(
        device_id=device_module.DEVICE,
        product_name=device_module.PRODUCT_NAME,
        software_version=device_module.VERSION,
        hardware_revision=getattr(device_module, "HARDWARE_REVISION", ""),
        hardware_family=getattr(device_module, "HARDWARE_FAMILY", "")
        or getattr(device_module, "HARDWARE_REVISION", ""),
        expected_filename=filename,
        release_aliases=aliases,
    )


def _ssl_context() -> ssl.SSLContext:
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def _http(
    url: str,
    *,
    method: str = "GET",
    data: bytes | None = None,
    headers: dict | None = None,
    timeout: float = 25,
    max_bytes: int | None = 256 * 1024,
) -> tuple[int | None, dict[str, str], bytes]:
    hdr = {"User-Agent": USER_AGENT}
    if headers:
        hdr.update(headers)
    request = urllib.request.Request(url, data=data, headers=hdr, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout, context=_ssl_context()) as resp:
            body = resp.read() if max_bytes is None else resp.read(max_bytes)
            return int(getattr(resp, "status", 200) or 200), {k: v for k, v in resp.headers.items()}, body
    except urllib.error.HTTPError as error:
        try:
            body = error.read(max_bytes or 4096)
        except Exception:
            body = b""
        return int(error.code), {k: v for k, v in (error.headers or {}).items()}, body
    except Exception as error:
        return None, {}, f"{type(error).__name__}: {error}".encode()


def _is_paid_url(url: str) -> bool:
    lower = url.lower()
    return any(marker in lower for marker in PAID_HOST_MARKERS)


def workspace_acquire_dir(workspace: Path, target: AcquireTarget) -> Path:
    path = workspace / "firmware-acquire" / target.device_id / target.software_version
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


def fetch_valdikss_manifest(cache_path: Path | None = None) -> list[str]:
    """Return absolute hicloud TDS URLs from the public ValdikSS free manifest."""
    if cache_path and cache_path.is_file():
        text = cache_path.read_text(encoding="utf-8", errors="replace")
    else:
        status, _, body = _http(VALDIKSS_MANIFEST_URL, max_bytes=2_000_000)
        if status != 200:
            return []
        text = body.decode("utf-8", errors="replace")
        if cache_path is not None:
            cache_path.write_text(text, encoding="utf-8")
            cache_path.chmod(0o600)
    urls = []
    for match in re.finditer(r"https?://update(?:2)?\.hicloud\.com:8180/\S+", text):
        url = match.group(0).rstrip("\\").rstrip()
        if " " in url:
            url = url.split(" ", 1)[0]
        urls.append(url)
    return urls


def filter_manifest_urls(urls: list[str], target: AcquireTarget) -> list[str]:
    needles = {
        target.expected_filename.lower(),
        target.software_version.lower(),
        target.product_name.lower(),
    }
    needles.update(alias.lower() for alias in target.release_aliases if "UPDATE" in alias.upper() or ".BIN" in alias.upper())
    out = []
    for url in urls:
        lower = url.lower()
        if any(n and n in lower for n in needles):
            if target.software_version.lower() in lower or target.expected_filename.lower() in lower:
                out.append(url)
    # Prefer exact filename matches first.
    exact = [u for u in out if target.expected_filename.lower() in u.lower()]
    return exact or out


def build_tds_candidates(target: AcquireTarget, version_ids: list[int] | None = None) -> list[str]:
    """Construct free official-style TDS object URLs for HEAD/GET probing."""
    vids = version_ids or [
        83621,
        *range(83600, 83700),
        *range(85000, 85200),
        *range(90000, 90200),
        *range(95000, 95200),
        *range(100000, 100100),
        *range(110000, 110050),
    ]
    # De-dupe while preserving order.
    seen: set[int] = set()
    ordered: list[int] = []
    for vid in vids:
        if vid not in seen:
            seen.add(vid)
            ordered.append(vid)
    names = (
        target.expected_filename,
        "changelog.xml",
        "filelist.xml",
    )
    urls: list[str] = []
    for host in TDS_HOSTS:
        for prefix in TDS_PREFIXES:
            for vid in ordered:
                for folder in ("f1", "f2"):
                    for name in names:
                        urls.append(f"{host}{prefix}/v{vid}/{folder}/full/{name}")
    return urls


def probe_url(url: str, *, timeout: float = 12) -> dict:
    if _is_paid_url(url):
        return {"url": url, "skipped": "paid_or_unlock_host"}
    status, headers, body = _http(url, method="HEAD", timeout=timeout, max_bytes=256)
    if status in (405, 501) or status is None:
        status, headers, body = _http(
            url,
            method="GET",
            headers={"Range": "bytes=0-63"},
            timeout=timeout,
            max_bytes=128,
        )
    result = {
        "url": url,
        "http_status": status,
        "content_length": headers.get("Content-Length") or headers.get("content-length"),
        "content_type": headers.get("Content-Type") or headers.get("content-type"),
        "reachable": bool(status and 200 <= status < 300),
    }
    if body and status and 200 <= status < 300:
        result["head_sha256"] = sha256(body).hexdigest()
        result["head_preview_hex"] = body[:16].hex()
    elif body and status is None:
        result["error"] = body.decode("utf-8", errors="replace")
    return result


def search_3ginfo(target: AcquireTarget) -> list[dict]:
    """Scrape free 3ginfo.ru listings for matching firmware names (no download yet)."""
    hits: list[dict] = []
    pages = list(THREE_GINFO_PAGES)
    # Nearby download IDs around the known 21.321 page often host sibling B310 builds.
    for download_id in range(2195, 2215):
        pages.append(f"https://3ginfo.ru/downloads{download_id}.html")
    for download_id in (2448, 2449, 2450):
        pages.append(f"https://3ginfo.ru/downloads{download_id}.html")
    seen_pages: set[str] = set()
    for page in pages:
        if page in seen_pages:
            continue
        seen_pages.add(page)
        status, _, body = _http(page, max_bytes=800_000, timeout=15)
        if status != 200:
            # Keep noise low: only record misses for primary pages.
            if page in THREE_GINFO_PAGES:
                hits.append({"source": "3ginfo.ru", "page": page, "http_status": status})
            continue
        text = body.decode("utf-8", errors="replace")
        version_hit = target.software_version in text
        filename_hit = target.expected_filename in text
        product_hit = target.product_name in text
        if not (version_hit or filename_hit or (product_hit and "21.333" in target.software_version and "21.333" in text)):
            # Still record the known 21.321 page so operators see free historical coverage.
            if page.endswith("downloads2204.html") and product_hit:
                hits.append(
                    {
                        "source": "3ginfo.ru",
                        "page": page,
                        "http_status": status,
                        "version_mentioned": version_hit,
                        "filename_mentioned": filename_hit,
                        "product_mentioned": product_hit,
                        "note": "free historical SLT package page (not the live 21.333 build)",
                        "candidate_links": [],
                    }
                )
            continue
        page_hits = []
        for match in re.finditer(r'href="([^"]+)"', text):
            href = match.group(1)
            abs_url = urllib.parse.urljoin(page, href)
            if _is_paid_url(abs_url):
                continue
            lower = href.lower()
            if any(
                token in lower
                for token in ("download.php", "getfile", "file=", ".bin", ".zip", ".7z")
            ):
                page_hits.append(abs_url)
        # 3ginfo often uses /download.php?view.<id> for the actual free file fetch.
        view_id = re.search(r"downloads(\d+)\.html", page)
        if view_id and (version_hit or filename_hit):
            page_hits.append(f"https://3ginfo.ru/download.php?view.{view_id.group(1)}")
        # Direct file URLs sometimes appear as plain text.
        for match in re.finditer(r"https?://[^\s\"'<>]+(?:\.BIN|\.bin|\.zip|\.7z)", text):
            abs_url = match.group(0)
            if not _is_paid_url(abs_url):
                page_hits.append(abs_url)
        hits.append(
            {
                "source": "3ginfo.ru",
                "page": page,
                "http_status": status,
                "version_mentioned": version_hit,
                "filename_mentioned": filename_hit,
                "product_mentioned": product_hit,
                "candidate_links": sorted(set(page_hits))[:40],
            }
        )
    return hits


def probe_router_update_metadata(
    base_url: str,
    *,
    username: str | None = None,
    password: str | None = None,
) -> dict:
    """Authenticated read-only online-update GETs. Never posts check/ack/upload."""
    _private_host_ok(base_url)
    base = base_url
    jar = CookieJar()
    opener = _direct_opener(jar)
    report: dict = {
        "schema_version": SCHEMA_VERSION,
        "base_url": base,
        "authenticated": False,
        "forbidden_paths_not_called": sorted(FORBIDDEN_ROUTER_PATHS),
        "queries": {},
        "errors": [],
        "download_urls": [],
        "firmware_export_supported": False,
        "notes": [
            "Stock WebUI backup/export does not provide the installed UPDATE.BIN.",
            "url-list is read-only; check-new-version is intentionally never invoked.",
        ],
    }
    token = None
    try:
        _, html = _request(opener, base, "/")
        tokens = _csrf_tokens_from_html(html)
        token = tokens[0] if tokens else None
        _, ses = _request(opener, base, "/api/webserver/SesTokInfo")
        tok = _xml_map(ses).get("TokInfo")
        if tok:
            token = tok
        _, state_body = _request(opener, base, "/api/user/state-login", token=token)
        state = _xml_map(state_body)
        password_type = state.get("password_type") or "4"
        if username is not None and password is not None and token:
            _, html = _request(opener, base, "/")
            fresh = _csrf_tokens_from_html(html)
            if fresh:
                token = fresh[0]
            encoded = _huawei_encode_password(username, password, token, password_type)
            xml = (
                '<?xml version="1.0" encoding="UTF-8"?>'
                f"<request><Username>{username}</Username>"
                f"<Password>{encoded}</Password>"
                f"<password_type>{password_type}</password_type></request>"
            )
            _, body = _request(
                opener,
                base,
                "/api/user/login",
                data=xml.encode(),
                token=token,
                content_type="application/x-www-form-urlencoded; charset=UTF-8",
            )
            ok = "<response>OK</response>" in body.replace(" ", "") or ">OK<" in body
            report["authenticated"] = bool(ok)
            if ok:
                _, ses = _request(opener, base, "/api/webserver/SesTokInfo")
                token = _xml_map(ses).get("TokInfo") or token
            else:
                report["errors"].append("login rejected")
                return report
        else:
            report["authenticated"] = False
    except (*_NET_ERRORS, ValueError) as error:
        report["errors"].append(f"auth bootstrap: {error}")
        return report

    for path in READONLY_UPDATE_GETS:
        if path in FORBIDDEN_ROUTER_PATHS:
            continue
        try:
            status, body = _request(opener, base, path, token=token, timeout=10)
            mapped = _xml_map(body) if ("<" in body) else {"raw": body[:500]}
            entry = {"http_status": status, "data": mapped}
            if "<error>" in body:
                entry["error_code"] = mapped.get("code")
            report["queries"][path] = entry
            # Harvest any URL-looking values without following upgrade flows.
            for value in mapped.values():
                if isinstance(value, str) and value.startswith("http") and "hicloud" in value.lower():
                    if not _is_paid_url(value):
                        report["download_urls"].append(value)
        except _NET_ERRORS as error:
            report["queries"][path] = {"error": f"{type(error).__name__}: {error}"}
    report["download_urls"] = sorted(set(report["download_urls"]))
    status_data = (report["queries"].get("/api/online-update/status") or {}).get("data") or {}
    try:
        status_code = int(status_data.get("CurrentComponentStatus") or status_data.get("currentcomponentstatus") or -1)
    except ValueError:
        status_code = -1
    url_err = (report["queries"].get("/api/online-update/url-list") or {}).get("error_code")
    notify = (report["queries"].get("/api/monitoring/check-notifications") or {}).get("data") or {}
    report["interpretation"] = {
        "CurrentComponentStatus": status_code,
        "CurrentComponentStatus_name": ONLINE_UPDATE_STATUS_NAMES.get(status_code),
        "OnlineUpdateStatus": notify.get("OnlineUpdateStatus") or notify.get("onlineupdatestatus"),
        "url_list_error_code": url_err,
        "url_list_error_name": "ERROR_UNKNOWN" if url_err == "100001" else None,
        "package_urls_available": bool(report["download_urls"]),
        "firmware_export_supported": False,
        "note": (
            "url-list is only meaningful after a successful check-new-version, "
            "which this lab never invokes. Status 13 means querying failed."
        ),
    }
    return report


def _extract_update_bin_from_zip(archive: Path, destination: Path, expected_name: str) -> Path | None:
    with zipfile.ZipFile(archive) as zf:
        members = [info for info in zf.infolist() if not info.is_dir()]
        preferred = [
            info
            for info in members
            if info.filename.rstrip("/").endswith(expected_name)
            or expected_name.lower() in info.filename.lower()
        ]
        candidates = preferred or [
            info for info in members if info.filename.upper().endswith(".BIN")
        ]
        if not candidates:
            return None
        info = max(candidates, key=lambda item: item.file_size)
        out = destination / Path(info.filename).name
        with zf.open(info) as src, out.open("wb") as dst:
            while True:
                chunk = src.read(1024 * 1024)
                if not chunk:
                    break
                dst.write(chunk)
        out.chmod(0o600)
        return out


def inspect_candidate_bytes(data: bytes, target: AcquireTarget) -> dict:
    """Structural + identity checks for a Balong UPDATE.BIN candidate."""
    digest = sha256(data).hexdigest()
    result: dict = {
        "sha256": digest,
        "bytes": len(data),
        "balong_parse_ok": False,
        "all_header_crc_ok": False,
        "all_checksum_blocks_ok": False,
        "version_string_match": False,
        "product_name_present": False,
        "hardware_family_present": False,
        "release_alias_present": False,
        "partition_versions": [],
        "embedded_signatures": [],
        "compatible": False,
        "reasons": [],
    }
    # Quick magic: Balong partition chain usually starts at 0x5c.
    try:
        records = balong.parse_partitions(data, first_partition=0x5C)
        result["balong_parse_ok"] = True
        result["partition_count"] = len(records)
        result["all_header_crc_ok"] = all(record.header_crc_ok for record in records)
        result["all_checksum_blocks_ok"] = all(record.checksum_block_ok for record in records)
        versions = [record.version for record in records]
        result["partition_versions"] = versions
        result["embedded_signatures"] = [
            {
                "bytes": record.embedded_signature_bytes,
                "pubkey_hash": record.embedded_signature_pubkey_hash,
            }
            for record in records
            if record.embedded_signature_bytes
        ]
        version_bytes = target.software_version.encode()
        product_bytes = target.product_name.encode()
        family_bytes = (target.hardware_family or target.hardware_revision or "").encode()
        alias_bytes = [alias.encode() for alias in target.release_aliases]
        for record in records:
            payload = record.payload
            # Prefer full partition payloads (APP/WEBUI hold identity strings).
            if version_bytes in payload or target.software_version in record.version:
                result["version_string_match"] = True
            if product_bytes in payload:
                result["product_name_present"] = True
            if family_bytes and family_bytes in payload:
                result["hardware_family_present"] = True
            for alias in alias_bytes:
                if alias in payload:
                    result["release_alias_present"] = True
                    break
    except ValueError as error:
        result["reasons"].append(f"balong_parse: {error}")
        return result

    # Fallback scan of image ends/middle for containers that parse but stash strings oddly.
    if not (
        result["version_string_match"]
        and result["product_name_present"]
        and (result["hardware_family_present"] or not target.hardware_family)
    ):
        haystacks = [data[: min(len(data), 2_000_000)]]
        if len(data) > 4_000_000:
            mid = len(data) // 2
            haystacks.append(data[mid : mid + 2_000_000])
        haystacks.append(data[max(0, len(data) - 2_000_000) :])
        blob = b"".join(haystacks)
        if target.software_version.encode() in blob:
            result["version_string_match"] = True
        if target.product_name.encode() in blob:
            result["product_name_present"] = True
        family = (target.hardware_family or target.hardware_revision or "").encode()
        if family and family in blob:
            result["hardware_family_present"] = True
        for alias in target.release_aliases:
            if alias.encode() in blob:
                result["release_alias_present"] = True
                break

    if not result["version_string_match"]:
        result["reasons"].append("software version string not found in image")
    if not result["product_name_present"]:
        result["reasons"].append("product name not found in image")
    if not result["all_header_crc_ok"] or not result["all_checksum_blocks_ok"]:
        result["reasons"].append("Balong CRC verification failed")
    if not result["balong_parse_ok"]:
        result["reasons"].append("not a Balong UPDATE.BIN chain")

    result["compatible"] = bool(
        result["balong_parse_ok"]
        and result["all_header_crc_ok"]
        and result["all_checksum_blocks_ok"]
        and result["version_string_match"]
        and result["product_name_present"]
    )
    return result


def verify_candidate_file(path: Path, target: AcquireTarget) -> dict:
    data = path.read_bytes()
    report = inspect_candidate_bytes(data, target)
    report["path"] = str(path)
    report["expected"] = {
        "device_id": target.device_id,
        "product_name": target.product_name,
        "software_version": target.software_version,
        "hardware_revision": target.hardware_revision,
        "expected_filename": target.expected_filename,
    }
    return report


def download_candidate(url: str, destination: Path, *, timeout: float = 120) -> dict:
    if _is_paid_url(url):
        return {"url": url, "error": "refusing paid/unlock host", "downloaded": False}
    destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if destination.exists():
        return {
            "url": url,
            "path": str(destination),
            "downloaded": False,
            "skipped": "already_exists",
            "bytes": destination.stat().st_size,
            "sha256": sha256(destination.read_bytes()).hexdigest(),
        }
    status, headers, body = _http(url, timeout=timeout, max_bytes=None)
    if not status or status >= 400:
        return {
            "url": url,
            "downloaded": False,
            "http_status": status,
            "error": body[:200].decode("utf-8", errors="replace"),
        }
    destination.write_bytes(body)
    destination.chmod(0o600)
    return {
        "url": url,
        "path": str(destination),
        "downloaded": True,
        "http_status": status,
        "bytes": len(body),
        "sha256": sha256(body).hexdigest(),
        "content_type": headers.get("Content-Type") or headers.get("content-type"),
    }


def import_local_candidate(
    source: Path,
    dest_dir: Path,
    target: AcquireTarget,
) -> dict:
    """Copy a free local download into `.local` and verify it."""
    source = Path(source)
    if not source.is_file():
        raise ValueError(f"candidate not found: {source}")
    dest_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    staged = dest_dir / source.name
    if staged.resolve() != source.resolve():
        staged.write_bytes(source.read_bytes())
        staged.chmod(0o600)
    artifact = staged
    extracted = None
    if zipfile.is_zipfile(staged):
        extracted = _extract_update_bin_from_zip(staged, dest_dir, target.expected_filename)
        if extracted is not None:
            artifact = extracted
    verification = verify_candidate_file(artifact, target)
    return {
        "source": str(source),
        "staged": str(staged),
        "artifact": str(artifact),
        "extracted_from_zip": str(extracted) if extracted else None,
        "verification": verification,
        "registerable": bool(verification.get("compatible")),
    }


def registration_snippet(target: AcquireTarget, verification: dict) -> dict | None:
    if not verification.get("compatible"):
        return None
    return {
        "kind": "update-image",
        "size": verification["bytes"],
        "sha256": verification["sha256"],
        "device_id": target.device_id,
        "software_version": target.software_version,
        "note": "Add to device SAMPLES only after human review of provenance.",
    }


def acquire_firmware(
    device_module,
    workspace: Path,
    *,
    router_url: str | None = None,
    username: str | None = None,
    password: str | None = None,
    local_candidate: Path | None = None,
    max_tds_probes: int = 120,
    download: bool = True,
) -> dict:
    """Run free acquisition + verification for a device adapter target."""
    target = target_from_device(device_module)
    out_dir = workspace_acquire_dir(workspace, target)
    report: dict = {
        "schema_version": SCHEMA_VERSION,
        "mode": "free_acquisition_only",
        "deployable": False,
        "device_id": target.device_id,
        "target": {
            "product_name": target.product_name,
            "software_version": target.software_version,
            "hardware_revision": target.hardware_revision,
            "expected_filename": target.expected_filename,
            "release_aliases": list(target.release_aliases),
        },
        "workspace": str(out_dir),
        "paid_sources_excluded": list(PAID_HOST_MARKERS),
        "forbidden_router_actions": sorted(FORBIDDEN_ROUTER_PATHS),
        "backup_export_is_firmware_image": False,
        "manifest_hits": [],
        "archive_search": [],
        "tds_probes": [],
        "router_metadata": None,
        "downloads": [],
        "imports": [],
        "best_candidate": None,
        "registration": None,
        "status": "not_found",
    }

    # 1) Historical free manifest.
    manifest_cache = out_dir / "valdikss-manifest.txt"
    urls = fetch_valdikss_manifest(manifest_cache)
    report["manifest_hits"] = filter_manifest_urls(urls, target)
    report["manifest_url_count"] = len(urls)

    # 2) Free public archive index (3ginfo).
    report["archive_search"] = search_3ginfo(target)

    # 3) Construct + probe official TDS candidates (limited).
    constructed = []
    for url in report["manifest_hits"]:
        constructed.append(url)
    # Prefer exact filename constructions around known SLT path family.
    exact_name_urls = [
        u
        for u in build_tds_candidates(
            target,
            version_ids=[83621, *range(83621, 83721), *range(90000, 90040)],
        )
        if u.endswith(target.expected_filename)
    ]
    for url in exact_name_urls:
        if url not in constructed:
            constructed.append(url)
    # Also probe changelog.xml beside historical v83621 — if live, scan for 21.333 names.
    changelog_seeds = [
        f"{host}{prefix}/v{vid}/f1/full/changelog.xml"
        for host in TDS_HOSTS[:1]
        for prefix in TDS_PREFIXES[:1]
        for vid in (83621, *range(83622, 83700), *range(90000, 90030))
    ]
    for url in changelog_seeds:
        if url not in constructed:
            constructed.append(url)
    probes = []
    for url in constructed[:max_tds_probes]:
        probes.append(probe_url(url))
    report["tds_probes"] = probes
    # If any changelog is live, fetch and look for the target filename / version.
    for probe in list(probes):
        if not probe.get("reachable") or not str(probe.get("url", "")).endswith("changelog.xml"):
            continue
        status, _, body = _http(probe["url"], max_bytes=200_000)
        if status != 200:
            continue
        text = body.decode("utf-8", errors="replace")
        probe["changelog_mentions_target"] = target.software_version in text or target.expected_filename in text
        if probe["changelog_mentions_target"]:
            sibling = probe["url"].rsplit("/", 1)[0] + "/" + target.expected_filename
            sibling_probe = probe_url(sibling)
            report["tds_probes"].append(sibling_probe)
            probes.append(sibling_probe)
    reachable = [
        p
        for p in probes
        if p.get("reachable") and str(p.get("url", "")).lower().endswith((".bin", ".zip"))
    ]

    # 4) Optional authenticated read-only router metadata.
    if router_url:
        report["router_metadata"] = probe_router_update_metadata(
            router_url, username=username, password=password
        )
        for url in report["router_metadata"].get("download_urls") or []:
            if url not in constructed:
                probe = probe_url(url)
                report["tds_probes"].append(probe)
                if probe.get("reachable"):
                    reachable.append(probe)

    # 5) Local free candidate import.
    if local_candidate is not None:
        imported = import_local_candidate(Path(local_candidate), out_dir, target)
        report["imports"].append(imported)
        if imported.get("registerable"):
            report["best_candidate"] = imported
            report["registration"] = registration_snippet(target, imported["verification"])
            report["status"] = "verified_local_candidate"

    # 6) Download reachable free URLs and verify.
    if download:
        for probe in reachable:
            url = probe["url"]
            name = Path(urllib.parse.urlparse(url).path).name or target.expected_filename
            dest = out_dir / name
            dl = download_candidate(url, dest)
            report["downloads"].append(dl)
            if not dl.get("path"):
                continue
            path = Path(dl["path"])
            artifact = path
            if zipfile.is_zipfile(path):
                extracted = _extract_update_bin_from_zip(path, out_dir, target.expected_filename)
                if extracted is not None:
                    artifact = extracted
            verification = verify_candidate_file(artifact, target)
            package = {
                "url": url,
                "artifact": str(artifact),
                "verification": verification,
                "registerable": bool(verification.get("compatible")),
                "provenance": {
                    "source_class": "official_tds" if "hicloud.com" in url else "public_free_archive",
                    "source_url": url,
                    "paid": False,
                },
            }
            report["downloads"][-1]["package"] = package
            if package["registerable"] and report["best_candidate"] is None:
                report["best_candidate"] = package
                report["registration"] = registration_snippet(target, verification)
                report["status"] = "verified_download"

    if report["best_candidate"] is None:
        any_mention = any(
            item.get("filename_mentioned") or item.get("version_mentioned")
            for item in report["archive_search"]
            if isinstance(item, dict)
        )
        if reachable:
            report["status"] = "reachable_but_unverified"
        elif report["manifest_hits"] or any_mention:
            report["status"] = "listed_but_not_downloadable"
        else:
            report["status"] = "not_found_on_free_channels"

    provenance_path = out_dir / "acquisition-report.json"
    provenance_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    provenance_path.chmod(0o600)
    report["written"] = str(provenance_path)
    return report
