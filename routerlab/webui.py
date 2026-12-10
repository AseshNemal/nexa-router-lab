"""Offline WebUI decompression, API inventory, and mock preview."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import gzip
import json
import re
import shutil

GET_AJAX = re.compile(r"""getAjaxData\(\s*['"]([^'"]+)['"]""")
SAVE_AJAX = re.compile(r"""saveAjaxData\(\s*['"]([^'"]+)['"]""")
LITERAL_API = re.compile(r"""['"](/api/[^'"]+)['"]""")
AJAX_URL = re.compile(r"""url\s*:\s*['"](\.\./)?(api/[^'"]+)['"]""")


def decompress_tree(source: Path, destination: Path) -> dict:
    """Copy a WebUI tree while gunzipping *.gz files into sibling paths without .gz."""
    if destination.exists():
        raise FileExistsError("WebUI preview destination already exists")
    destination.mkdir(mode=0o700, parents=False)
    counts = {"copied": 0, "decompressed": 0, "skipped": 0}
    for path in sorted(source.rglob("*")):
        rel = path.relative_to(source)
        target = destination / rel
        if path.is_dir():
            target.mkdir(parents=True, exist_ok=True, mode=0o700)
            continue
        if not path.is_file():
            counts["skipped"] += 1
            continue
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if path.suffix == ".gz":
            out = target.with_suffix("")
            with gzip.open(path, "rb") as src, out.open("xb") as dst:
                shutil.copyfileobj(src, dst)
            out.chmod(0o600)
            counts["decompressed"] += 1
        else:
            with path.open("rb") as src, target.open("xb") as dst:
                shutil.copyfileobj(src, dst)
            target.chmod(0o600)
            counts["copied"] += 1
    return counts


def _normalize_api(path: str) -> str:
    path = path.strip()
    if path.startswith("api/"):
        path = "/" + path
    if not path.startswith("/"):
        path = "/" + path
    if path.startswith("/api/") or path.startswith("/config/") or path.startswith("/html/"):
        return path
    if path.startswith("/user/") or path.startswith("/device/") or path.startswith("/monitoring/"):
        return "/api" + path
    return path


def _read_text_maybe_gzip(path: Path) -> str:
    raw = path.read_bytes()
    if path.suffix == ".gz" or raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    return raw.decode("utf-8", errors="replace")


def inventory_apis(webui_root: Path) -> dict:
    """Build an API inventory from JS assets and authority.xml."""
    js_root = webui_root / "WebApp" / "common" / "js"
    authority = webui_root / "WebApp" / "common" / "config" / "webserver" / "authority.xml"
    endpoints: dict[str, dict] = {}

    def touch(path: str, method: str, source: str) -> None:
        key = _normalize_api(path)
        if "+" in key or " " in key:
            return
        row = endpoints.setdefault(
            key,
            {"path": key, "methods": set(), "js_sources": set(), "acl": set()},
        )
        row["methods"].add(method)
        row["js_sources"].add(source)

    if js_root.is_dir():
        for path in sorted(js_root.glob("*.js*")):
            text = _read_text_maybe_gzip(path)
            rel = str(path.relative_to(webui_root))
            for match in GET_AJAX.findall(text):
                touch(match, "GET", rel)
            for match in SAVE_AJAX.findall(text):
                touch(match, "POST", rel)
            for match in LITERAL_API.findall(text):
                touch(match, "GET", rel)
            for _, match in AJAX_URL.findall(text):
                touch(match, "GET", rel)

    acl_counts = {}
    if authority.is_file():
        # Bounded text parse of trusted local firmware XML; no external entities.
        text = authority.read_text(encoding="utf-8", errors="replace")
        for list_match in re.finditer(
            r"<([A-Za-z0-9_]+_list)>(.*?)</\1>",
            text,
            flags=re.S,
        ):
            tag = list_match.group(1)
            body = list_match.group(2)
            uris = re.findall(r"<uri>\s*([^<]+?)\s*</uri>", body)
            acl_counts[tag] = len(uris)
            for uri in uris:
                key = _normalize_api(uri)
                row = endpoints.setdefault(
                    key,
                    {"path": key, "methods": set(), "js_sources": set(), "acl": set()},
                )
                row["acl"].add(tag)
                if "post" in tag:
                    row["methods"].add("POST")
                elif "get" in tag or "visited" in tag:
                    row["methods"].add("GET")

    inventory = []
    for path in sorted(endpoints):
        row = endpoints[path]
        inventory.append({
            "path": path,
            "methods": sorted(row["methods"]),
            "js_sources": sorted(row["js_sources"])[:12],
            "acl": sorted(row["acl"]),
        })
    auth_profile = {
        "session_cookie": "SessionID",
        "csrf_header": "__RequestVerificationToken",
        "token_endpoint": "/api/webserver/token",
        "publickey_endpoint": "/api/webserver/publickey",
        "login_endpoint": "/api/user/login",
        "login_state_endpoint": "/api/user/state-login",
        "simlock_status_endpoint": "/api/pin/simlock",
        "simlock_verify_endpoint": "/api/pin/verify-simlock",
        "notes": [
            "Auth and SIM-lock behavior are inferred from static WebUI/JS and authority.xml.",
            "Do not treat encoded passwords in webserver/config.xml as confirmed live credentials.",
        ],
    }
    return {
        "schema_version": 1,
        "endpoint_count": len(inventory),
        "authority_lists": acl_counts,
        "auth_profile": auth_profile,
        "endpoints": inventory,
    }


MOCK_RESPONSES = {
    "/api/user/state-login": """<?xml version="1.0" encoding="UTF-8"?>
<response>
<Username></Username>
<State>0</State>
<password_type>4</password_type>
</response>
""",
    "/api/webserver/token": """<?xml version="1.0" encoding="UTF-8"?>
<response>
<__RequestVerificationToken>local-preview-token</__RequestVerificationToken>
</response>
""",
    "/api/webserver/publickey": """<?xml version="1.0" encoding="UTF-8"?>
<response>
<encpubkeyn></encpubkeyn>
<encpubkeye></encpubkeye>
</response>
""",
    "/api/pin/status": """<?xml version="1.0" encoding="UTF-8"?>
<response>
<SimState>1</SimState>
<PinState>0</PinState>
</response>
""",
    "/api/pin/simlock": """<?xml version="1.0" encoding="UTF-8"?>
<response>
<SimLockEnable>0</SimLockEnable>
<SimLockRemainTimes>10</SimLockRemainTimes>
</response>
""",
    "/api/monitoring/converged-status": """<?xml version="1.0" encoding="UTF-8"?>
<response>
<ConnectionStatus>901</ConnectionStatus>
<SignalIcon>3</SignalIcon>
<CurrentNetworkTypeEx>19</CurrentNetworkTypeEx>
<WanIPAddress>10.64.12.40</WanIPAddress>
</response>
""",
    "/api/monitoring/status": """<?xml version="1.0" encoding="UTF-8"?>
<response>
<ConnectionStatus>901</ConnectionStatus>
<SignalStrength>3</SignalStrength>
<CurrentNetworkType>19</CurrentNetworkType>
<WanIPAddress>10.64.12.40</WanIPAddress>
</response>
""",
    "/api/device/information": """<?xml version="1.0" encoding="UTF-8"?>
<response>
<DeviceName>B310s-925</DeviceName>
<SoftwareVersion>21.321.03.01.1226</SoftwareVersion>
<HardwareVersion>WL1B310CM</HardwareVersion>
<WebUIVersion>local-preview</WebUIVersion>
</response>
""",
    "/api/wlan/basic-settings": """<?xml version="1.0" encoding="UTF-8"?>
<response>
<WifiSsid>Nexa-Lab-Mock</WifiSsid>
<WifiMode>b/g/n</WifiMode>
</response>
""",
    "/api/net/current-plmn": """<?xml version="1.0" encoding="UTF-8"?>
<response>
<FullName>Mock Carrier</FullName>
<ShortName>MOCK</ShortName>
</response>
""",
    "/api/dialup/mobile-dataswitch": """<?xml version="1.0" encoding="UTF-8"?>
<response>
<dataswitch>1</dataswitch>
</response>
""",
}


def _default_xml(path: str) -> bytes:
    body = MOCK_RESPONSES.get(path)
    if body is None:
        body = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            f"<response><mock>true</mock><path>{path}</path></response>\n"
        )
    return body.encode()


def serve_preview(
    root: Path,
    host: str = "127.0.0.1",
    port: int = 8765,
    *,
    diagnostics_report: Path | None = None,
) -> None:
    """Serve a decompressed WebUI tree with mock /api responses. Localhost only.

    When diagnostics_report points at a prior --diagnose JSON file, expose it at
    /api/nexa/diagnostics as real-device data. Mock /api/* responses stay labeled mock.
    """
    common = root / "WebApp" / "common"
    if not common.is_dir():
        raise ValueError("preview root must contain WebApp/common")
    # Prefer an inventory beside the preview root when present.
    inventory_path = root.parent / "webui-api-inventory.json"
    inventory_paths = set()
    if inventory_path.is_file():
        inventory_paths = {
            row.get("path", "")
            for row in json.loads(inventory_path.read_text(encoding="utf-8")).get("endpoints", [])
        }

    real_payload = None
    if diagnostics_report is not None and diagnostics_report.is_file():
        from routerlab.diagnostics import dashboard_payload_from_report

        real_payload = dashboard_payload_from_report(
            json.loads(diagnostics_report.read_text(encoding="utf-8"))
        )

    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, body: bytes, content_type: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Nexa-Data-Source", "real_device" if real_payload else "mock")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802
            path = self.path.split("?", 1)[0]
            if path in {"/", "/index.html"}:
                path = "/html/index.html"
            if path == "/api/nexa/diagnostics":
                body = json.dumps(
                    real_payload
                    or {
                        "data_source": "mock",
                        "mock": True,
                        "real": False,
                        "message": "No real diagnostics attached; showing mock mode",
                    },
                    indent=2,
                ).encode()
                self._send(200, body, "application/json; charset=utf-8")
                return
            if path.startswith("/api/"):
                body = _default_xml(path)
                # Keep mock XML explicit so the dashboard can label sources.
                if path in MOCK_RESPONSES:
                    text = body.decode()
                    if "<mock>" not in text:
                        text = text.replace(
                            "<response>",
                            "<response><mock>true</mock><data_source>mock</data_source>",
                            1,
                        )
                        body = text.encode()
                elif path in inventory_paths:
                    body = (
                        '<?xml version="1.0" encoding="UTF-8"?>\n'
                        f"<response><mock>true</mock><data_source>mock</data_source>"
                        f"<inventoried>true</inventoried><path>{path}</path></response>\n"
                    ).encode()
                self._send(200, body, "application/xml; charset=utf-8")
                return
            rel = path.lstrip("/")
            candidates = [
                common / rel,
                common / rel.replace("html/", "html/", 1),
            ]
            if rel.startswith("config/"):
                candidates.append(common / rel)
            for candidate in candidates:
                if candidate.is_file():
                    data = candidate.read_bytes()
                    ctype = "application/octet-stream"
                    if candidate.suffix == ".html":
                        ctype = "text/html; charset=utf-8"
                    elif candidate.suffix == ".js":
                        ctype = "application/javascript; charset=utf-8"
                    elif candidate.suffix == ".css":
                        ctype = "text/css; charset=utf-8"
                    elif candidate.suffix == ".xml":
                        ctype = "application/xml; charset=utf-8"
                    elif candidate.suffix in {".png", ".gif", ".jpg", ".jpeg"}:
                        ctype = f"image/{candidate.suffix.lstrip('.')}"
                    self._send(200, data, ctype)
                    return
            self._send(404, b"not found\n", "text/plain; charset=utf-8")

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            if length > 1_000_000:
                self._send(413, b"too large\n", "text/plain; charset=utf-8")
                return
            _ = self.rfile.read(length)
            path = self.path.split("?", 1)[0]
            if path == "/api/user/login":
                body = (
                    b'<?xml version="1.0" encoding="UTF-8"?>\n'
                    b"<response>OK</response>\n"
                )
            else:
                body = _default_xml(path)
            self._send(200, body, "application/xml; charset=utf-8")

        def log_message(self, format: str, *args) -> None:  # noqa: A003
            return

    server = ThreadingHTTPServer((host, port), Handler)
    print(
        json.dumps(
            {
                "preview": f"http://{host}:{port}/html/nexa-info.html",
                "index": f"http://{host}:{port}/html/index.html",
                "root": str(root),
                "data_source": "real_device" if real_payload else "mock",
                "diagnostics_endpoint": f"http://{host}:{port}/api/nexa/diagnostics",
            }
        )
    )
    server.serve_forever()
