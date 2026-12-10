"""Optional read-only diagnostics against a local router management interface.

Supports:
- Huawei Balong stock WebUI XML `/api/*` (B310-class)
- CGI JSON `/cgi-bin/http.cgi` RequestCmd devices (ZLT S50-class)

All urllib traffic uses ProxyHandler({}) so system HTTP(S)_PROXY settings cannot
hijack LAN router requests. Login/auth is the only write-like operation.
"""

from __future__ import annotations

import base64
from http.client import RemoteDisconnected
from http.cookiejar import CookieJar
from pathlib import Path
import hashlib
import json
import re
import socket
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

_NET_ERRORS = (
    urllib.error.URLError,
    urllib.error.HTTPError,
    TimeoutError,
    RemoteDisconnected,
    ConnectionResetError,
    ConnectionAbortedError,
    OSError,
)

HUAWEI_READ_ONLY_GET = (
    "/api/device/information",
    "/api/device/basic_information",
    "/api/monitoring/status",
    "/api/monitoring/converged-status",
    "/api/pin/status",
    "/api/pin/simlock",
    "/api/wlan/basic-settings",
    "/api/net/current-plmn",
    "/api/dialup/mobile-dataswitch",
    "/api/user/state-login",
    "/api/online-update/configuration",
    "/api/online-update/status",
)

CGI_READ_ONLY_CMDS = (
    ("INIT_PAGE", 80),
    ("SYS_INFO", 0),
    ("DEVICE_VERSION_INFO", 43),
    ("GET_SYS_STATUS", 113),
    ("ROUTER_INFO", 133),
    ("QUERY_SIM_STATUS", 134),
    ("GET_DEVICE_NAME", 104),
)

SENSITIVE_KEYS = {
    "IMSI",
    "imsi",
    "module_imei",
    "imei",
    "IMEI",
    "Password",
    "password",
    "WifiPassword",
    "wifi_password",
    "sessionId",
}


def _direct_opener(jar: CookieJar | None = None) -> urllib.request.OpenerDirector:
    """Build an opener that never uses system HTTP proxies."""
    handlers: list = [urllib.request.ProxyHandler({})]
    if jar is not None:
        handlers.append(urllib.request.HTTPCookieProcessor(jar))
    return urllib.request.build_opener(*handlers)


def _xml_map(text: str) -> dict[str, str]:
    # Bounded tag extract; no entity expansion. Preserve original key casing and
    # also expose lowercase aliases so Huawei's mixed-case tags do not null out.
    if "<!ENTITY" in text.upper() or "<!DOCTYPE" in text.upper():
        raise ValueError("refusing XML with DTD/entity declarations")
    raw = {
        match.group(1): match.group(2)
        for match in re.finditer(r"<([A-Za-z0-9_]+)>([^<]*)</\1>", text)
    }
    aliased = dict(raw)
    for key, value in raw.items():
        aliased.setdefault(key.lower(), value)
        # Common Huawei canonical forms used by summary code.
        if key.lower() == "devicename":
            aliased.setdefault("DeviceName", value)
        elif key.lower() == "softwareversion":
            aliased.setdefault("SoftwareVersion", value)
        elif key.lower() == "hardwareversion":
            aliased.setdefault("HardwareVersion", value)
        elif key.lower() == "webuiversion":
            aliased.setdefault("WebUIVersion", value)
    return aliased


def _xml_get(data: dict, *names: str) -> str | None:
    for name in names:
        if name in data and data[name] not in (None, ""):
            return data[name]
        lower = name.lower()
        if lower in data and data[lower] not in (None, ""):
            return data[lower]
    return None


def _private_host_ok(base_url: str) -> str:
    parsed = urllib.parse.urlparse(base_url)
    if parsed.scheme != "http":
        raise ValueError("diagnostics allow HTTP only")
    host = (parsed.hostname or "").lower()
    if not (
        host in {"127.0.0.1", "localhost"}
        or host.startswith("192.168.")
        or host.startswith("10.")
        or re.fullmatch(r"172\.(1[6-9]|2\d|3[0-1])\.\d+\.\d+", host)
    ):
        raise ValueError("diagnostics only allow private LAN or loopback hosts")
    return host


def _request(
    opener: urllib.request.OpenerDirector,
    base: str,
    path: str,
    *,
    data: bytes | None = None,
    token: str | None = None,
    content_type: str | None = None,
    timeout: float = 8,
) -> tuple[int, str]:
    headers = {
        "User-Agent": "nexa-router-lab-diagnostics/0.1",
        "Referer": base.rstrip("/") + "/",
    }
    if token:
        headers["__RequestVerificationToken"] = token
    if content_type:
        headers["Content-Type"] = content_type
    request = urllib.request.Request(
        urllib.parse.urljoin(base.rstrip("/") + "/", path.lstrip("/")),
        data=data,
        headers=headers,
        method="POST" if data is not None else "GET",
    )
    with opener.open(request, timeout=timeout) as response:
        body = response.read().decode("utf-8", errors="replace")
        return int(getattr(response, "status", 200) or 200), body


def _redact(value):
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            if key in SENSITIVE_KEYS or key.lower() in {k.lower() for k in SENSITIVE_KEYS}:
                text = str(item)
                out[key] = f"{text[:2]}…({len(text)} chars)" if text else text
            else:
                out[key] = _redact(item)
        return out
    if isinstance(value, list):
        return [_redact(item) for item in value]
    return value


def _sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _huawei_encode_password(username: str, password: str, token: str, password_type: str) -> str:
    """Match stock WebUI login encoding (main.js)."""
    if str(password_type) == "4" and token:
        inner = base64.b64encode(_sha256_hex(password).encode("utf-8")).decode("ascii")
        outer = _sha256_hex(f"{username}{inner}{token}")
        return base64.b64encode(outer.encode("utf-8")).decode("ascii")
    return base64.b64encode(password.encode("utf-8")).decode("ascii")


def detect_management_surface(base_url: str, opener: urllib.request.OpenerDirector) -> dict:
    """Probe which management protocol the LAN device speaks. Read-only."""
    surface = {
        "html_title": None,
        "huawei_api": False,
        "cgi_http": False,
        "notes": [],
    }
    html_body = ""
    try:
        status, html_body = _request(opener, base_url, "/")
        match = re.search(r"<title>([^<]*)</title>", html_body, flags=re.I)
        surface["html_title"] = (match.group(1).strip() if match else "") or None
        surface["html_http_status"] = status
        if "csrf_token" in html_body or "SessionID" in html_body:
            surface["notes"].append("huawei-style csrf/session markers in HTML")
        if "vue.js" in html_body.lower() or "element.js" in html_body.lower():
            surface["notes"].append("Vue/Element WebUI assets observed")
    except _NET_ERRORS as error:
        surface["notes"].append(f"html: {error}")

    # CGI must return JSON with success+cmd — HTML/404 must not count as CGI.
    try:
        payload = json.dumps(
            {"cmd": 80, "method": "GET", "language": "en", "sessionId": ""}
        ).encode()
        status, body = _request(
            opener,
            base_url,
            "/cgi-bin/http.cgi",
            data=payload,
            content_type="application/json",
            timeout=4,
        )
        if status == 200:
            try:
                data = json.loads(body)
            except json.JSONDecodeError:
                data = None
            if isinstance(data, dict) and data.get("success") is True and "cmd" in data:
                surface["cgi_http"] = True
            else:
                surface["notes"].append("cgi response was not a RequestCmd JSON success body")
    except _NET_ERRORS as error:
        surface["notes"].append(f"cgi: {type(error).__name__}")

    # Always try Huawei SesTok when HTML looks Huawei-like or CGI is absent.
    look_huawei = ("csrf_token" in html_body) or (not surface["cgi_http"])
    if look_huawei:
        try:
            status, body = _request(opener, base_url, "/api/webserver/SesTokInfo", timeout=5)
            surface["huawei_api"] = status == 200 and ("TokInfo" in body or "SesInfo" in body)
        except _NET_ERRORS:
            try:
                status, body = _request(opener, base_url, "/api/webserver/token", timeout=5)
                surface["huawei_api"] = status == 200 and (
                    "__RequestVerificationToken" in body or "<token>" in body.lower()
                )
            except _NET_ERRORS as error:
                surface["notes"].append(f"huawei_api: {type(error).__name__}")
    return surface


def _csrf_tokens_from_html(html: str) -> list[str]:
    """Stock WebUI seeds g_requestVerificationToken from <meta name=csrf_token>."""
    return re.findall(
        r'<meta\s+name=["\']csrf_token["\']\s+content=["\']([^"\']+)["\']',
        html,
        flags=re.I,
    )


def _diagnose_huawei(
    opener: urllib.request.OpenerDirector,
    base_url: str,
    *,
    username: str | None,
    password: str | None,
    report: dict,
) -> None:
    tokens: list[str] = []
    password_type = "4"
    null_reasons: list[str] = []

    # Match browser bootstrap: HTML csrf meta tokens first, then SesTokInfo.
    try:
        _, html = _request(opener, base_url, "/")
        tokens.extend(_csrf_tokens_from_html(html))
        report["queries"]["/"] = {
            "http_status": 200,
            "data": {"csrf_token_count": str(len(tokens))},
        }
    except _NET_ERRORS as error:
        report["errors"].append(f"html bootstrap: {error}")

    try:
        _, ses = _request(opener, base_url, "/api/webserver/SesTokInfo")
        mapped = _xml_map(ses)
        tok = mapped.get("TokInfo") or mapped.get("__RequestVerificationToken")
        if tok:
            tokens.append(tok)
        report["queries"]["/api/webserver/SesTokInfo"] = {
            "http_status": 200,
            "data": {"TokInfo": "present" if tok else ""},
        }
    except (*_NET_ERRORS, ValueError) as error:
        report["errors"].append(f"SesTokInfo: {error}")

    token = tokens[0] if tokens else None

    try:
        _, state_body = _request(opener, base_url, "/api/user/state-login", token=token)
        state = _xml_map(state_body)
        report["queries"]["/api/user/state-login"] = {"http_status": 200, "data": state}
        password_type = state.get("password_type") or state.get("Password_type") or "4"
        # state-login may consume a token in some builds; keep remaining list.
        if tokens:
            tokens = tokens[1:] or tokens
            token = tokens[0] if tokens else token
    except (*_NET_ERRORS, ValueError) as error:
        report["errors"].append(f"state-login: {error}")

    if username is not None and password is not None:
        if not token:
            report["errors"].append("login aborted: missing request verification token")
            report["authenticated"] = False
            return
        # Re-read fresh csrf tokens immediately before login (browser behavior).
        try:
            _, html = _request(opener, base_url, "/")
            fresh = _csrf_tokens_from_html(html)
            if fresh:
                tokens = fresh
                token = tokens[0]
        except _NET_ERRORS:
            pass
        encoded = _huawei_encode_password(username, password, token, password_type)
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            f"<request><Username>{username}</Username>"
            f"<Password>{encoded}</Password>"
            f"<password_type>{password_type}</password_type></request>"
        )
        try:
            status, body = _request(
                opener,
                base_url,
                "/api/user/login",
                data=xml.encode(),
                token=token,
                content_type="application/x-www-form-urlencoded; charset=UTF-8",
            )
            ok = "<response>OK</response>" in body.replace(" ", "") or ">OK<" in body
            err = _xml_map(body) if "<error>" in body else {}
            report["login"] = {
                "http_status": status,
                "ok": ok,
                "error_code": err.get("code"),
                "password_type": password_type,
                "token_source": "csrf_meta" if token else None,
                "body_preview": body[:120],
            }
            report["authenticated"] = bool(ok)
            if not ok:
                report["errors"].append(
                    f"login rejected code={err.get('code')} "
                    "(108002=wrong password; verify credentials via --prompt-credentials)"
                )
            else:
                try:
                    _, ses = _request(opener, base_url, "/api/webserver/SesTokInfo")
                    token = _xml_map(ses).get("TokInfo") or token
                except (*_NET_ERRORS, ValueError):
                    pass
        except _NET_ERRORS as error:
            report["errors"].append(f"login: {error}")
            report["authenticated"] = False
            return
    else:
        report["authenticated"] = False

    for path in HUAWEI_READ_ONLY_GET:
        if path in report["queries"]:
            continue
        try:
            status, body = _request(opener, base_url, path, token=token)
            if "<error>" in body:
                err = _xml_map(body)
                report["queries"][path] = {
                    "http_status": status,
                    "error_code": err.get("code"),
                    "data": {},
                }
                if path == "/api/device/information" and err.get("code") == "100003":
                    null_reasons.append(
                        "/api/device/information returned 100003 (auth required); "
                        "identity falls back to /api/device/basic_information"
                    )
            else:
                try:
                    payload = _xml_map(body)
                except ValueError:
                    payload = {"raw": body[:200]}
                report["queries"][path] = {"http_status": status, "data": payload}
        except _NET_ERRORS as error:
            report["errors"].append(f"{path}: {error}")

    info = report["queries"].get("/api/device/information", {}).get("data", {}) or {}
    basic = report["queries"].get("/api/device/basic_information", {}).get("data", {}) or {}
    monitoring = report["queries"].get("/api/monitoring/status", {}).get("data", {}) or {}
    simlock = report["queries"].get("/api/pin/simlock", {}).get("data", {}) or {}
    pin = report["queries"].get("/api/pin/status", {}).get("data", {}) or {}

    device_name = _xml_get(info, "DeviceName") or _xml_get(basic, "DeviceName", "devicename")
    software = _xml_get(info, "SoftwareVersion") or _xml_get(basic, "SoftwareVersion")
    hardware = _xml_get(info, "HardwareVersion")
    webui = _xml_get(info, "WebUIVersion") or _xml_get(basic, "WebUIVersion")

    if not device_name:
        null_reasons.append("DeviceName missing from information and basic_information")
    if not software:
        null_reasons.append("SoftwareVersion missing from information and basic_information")
    if not hardware:
        null_reasons.append(
            "HardwareVersion only exposed by /api/device/information (requires admin login)"
        )

    def _canon(data: dict, keys: tuple[str, ...]) -> dict:
        return {key: _xml_get(data, key) for key in keys if _xml_get(data, key) is not None}

    wlan = report["queries"].get("/api/wlan/basic-settings", {}).get("data") or {}
    report["summary"] = {
        "protocol": "huawei_api",
        "device_name": device_name,
        "software_version": software,
        "hardware_version": hardware,
        "webui_version": webui,
        "connection_status": _xml_get(monitoring, "ConnectionStatus"),
        "signal_icon": _xml_get(monitoring, "SignalIcon"),
        "simlock_enable": _xml_get(simlock, "SimLockEnable"),
        "simlock_remain_times": _xml_get(simlock, "SimLockRemainTimes"),
        "simlock": _canon(simlock, ("SimLockEnable", "SimLockRemainTimes")),
        "pin_status": _canon(pin, ("SimState", "PinOptState", "SimPinTimes", "SimPukTimes")),
        "monitoring": _canon(
            monitoring,
            (
                "ConnectionStatus",
                "SignalIcon",
                "SignalStrength",
                "CurrentNetworkType",
                "simlockStatus",
                "WifiStatus",
                "CurrentWifiUser",
            ),
        ),
        "wlan": _canon(wlan, ("WifiSsid", "WifiMode", "WifiEnable", "WifiMaxAssoc")),
        "online_update": report["queries"].get("/api/online-update/configuration", {}).get("data"),
        "online_update_status": _canon(
            report["queries"].get("/api/online-update/status", {}).get("data") or {},
            ("CurrentComponentStatus", "DownloadProgress", "upgradetype"),
        ),
        "identity_null_reasons": null_reasons,
        "install_interfaces_observed": {
            "stock_webui_online_update_api": True,
            "stock_webui_local_update": "present_in_firmware_webui",
            "webui_only_independent_package": False,
            "online_update_configuration_auth_required": (
                report["queries"].get("/api/online-update/configuration", {}).get("error_code")
                == "100003"
            ),
        },
        "backup_interfaces_observed": {
            "keep_authenticated_update_bin": True,
            "device_config_export": "unverified_on_this_build",
            "status": "prefer offline SHA-256 authenticated UPDATE.BIN copy",
        },
    }


def _diagnose_cgi(
    opener: urllib.request.OpenerDirector,
    base_url: str,
    *,
    username: str | None,
    password: str | None,
    report: dict,
) -> None:
    session_id = ""
    report["authenticated"] = False

    if username is not None and password is not None:
        login_body = json.dumps(
            {
                "cmd": 100,
                "method": "POST",
                "language": "en",
                "sessionId": "",
                "username": username,
                "passwd": password,
            }
        ).encode()
        try:
            status, body = _request(
                opener,
                base_url,
                "/cgi-bin/http.cgi",
                data=login_body,
                content_type="application/json",
            )
            data = json.loads(body)
            session_id = str(data.get("sessionId") or "")
            report["login"] = {
                "http_status": status,
                "success": bool(data.get("success")),
                "message": data.get("message"),
            }
            report["authenticated"] = bool(data.get("success")) and bool(session_id)
            if not report["authenticated"]:
                report["errors"].append("cgi login did not return a session")
        except (*_NET_ERRORS, json.JSONDecodeError) as error:
            report["errors"].append(f"cgi login: {error}")
            report["authenticated"] = False

    for name, cmd in CGI_READ_ONLY_CMDS:
        payload = {
            "cmd": cmd,
            "method": "GET",
            "language": "en",
            "sessionId": session_id,
        }
        try:
            status, body = _request(
                opener,
                base_url,
                "/cgi-bin/http.cgi",
                data=json.dumps(payload).encode(),
                content_type="application/json",
                timeout=10,
            )
            try:
                data = json.loads(body)
            except json.JSONDecodeError:
                data = {"raw": body[:300]}
            report["queries"][f"cgi:{name}"] = {"http_status": status, "cmd": cmd, "data": data}
        except _NET_ERRORS as error:
            report["errors"].append(f"cgi:{name}: {error}")

    version = report["queries"].get("cgi:DEVICE_VERSION_INFO", {}).get("data", {})
    status = report["queries"].get("cgi:GET_SYS_STATUS", {}).get("data", {})
    router = report["queries"].get("cgi:ROUTER_INFO", {}).get("data", {})
    init = report["queries"].get("cgi:INIT_PAGE", {}).get("data", {})
    report["summary"] = {
        "protocol": "cgi_http",
        "device_name": status.get("idu_dev_type") or version.get("board_type") or router.get("board_type"),
        "software_version": version.get("real_fwversion") or router.get("real_fwversion"),
        "hardware_version": version.get("hwversion") or router.get("hwversion"),
        "webui_version": version.get("config_version") or router.get("fake_version"),
        "board_type": version.get("board_type") or status.get("board_type"),
        "build_date": version.get("build_date"),
        "connection": status.get("network_type_str") or router.get("network_type_str"),
        "signal_lvl": status.get("signal_lvl"),
        "sim_status": status.get("sim_status"),
        "lock_flags": {
            "lock_pin_flag": status.get("lock_pin_flag"),
            "lock_puk_flag": status.get("lock_puk_flag"),
            "lock_device_flag": status.get("lock_device_flag"),
            "lock_plmn_flag": status.get("lock_plmn_flag"),
            "sms_lock_sw": init.get("sms_lock_sw"),
            "lock_operator_list": init.get("lock_operator_list"),
        },
        "install_interfaces_observed": {
            "cgi_sys_update_cmd": 5,
            "cgi_update_partial_cmd": 106,
            "cgi_config_update_cmd": 184,
            "cgi_restore_default_cmd": 112,
            "xml_action_upload_mentioned_in_webui": True,
            "stock_huawei_api": False,
        },
        "backup_interfaces_observed": {
            "cgi_config_export_cmd": 180,
            "status": "endpoint_observed_in_webui_not_invoked",
        },
    }


def compare_live_to_sample(
    summary: dict, *, expected_device: str, expected_firmware: str, expected_hardware: str
) -> dict:
    from routerlab.devices import huawei_b310s_925_slt

    return huawei_b310s_925_slt.match_live_summary(
        {
            **summary,
            "device_name": summary.get("device_name") or "",
            "software_version": summary.get("software_version") or "",
            "hardware_version": summary.get("hardware_version") or "",
            "protocol": summary.get("protocol"),
        }
    )


def build_hardware_report(diagnose_report: dict, *, device_module) -> dict:
    summary = diagnose_report.get("summary") or {}
    comparison = device_module.match_live_summary(summary)
    primary = bool(getattr(device_module, "PRIMARY_TARGET", False))
    next_steps = []
    if primary and not comparison.get("compatible_with_offline_sample"):
        next_steps = [
            "Live B310 identity may still be useful even when firmware build differs from the offline sample.",
            "Keep deployment blocked until sample, recovery, and signature gates are satisfied.",
            "Use --prompt-credentials in a local TTY if HardwareVersion is still missing.",
        ]
    elif not primary and comparison.get("compatible_with_adapter_baseline"):
        next_steps = [
            "ZLT S50 diagnostics remain under --device zlt-s50.",
            "Primary customization target remains huawei-b310s-925-slt.",
        ]
    else:
        next_steps = [
            "Re-run --discover-router after connecting the intended device.",
            "Use --prompt-credentials in a local terminal for authenticated read-only queries.",
        ]

    simlock_enable = summary.get("simlock_enable") or (summary.get("simlock") or {}).get("SimLockEnable")
    return {
        "schema_version": 3,
        "mode": "read_only",
        "data_source": "real_device",
        "device_id": getattr(device_module, "DEVICE", None),
        "primary_target": primary,
        "deployable": False,
        "detection": diagnose_report.get("detection"),
        "routing": diagnose_report.get("routing"),
        "summary": _redact(summary),
        "comparison": comparison,
        "null_identity_analysis": {
            "reasons": summary.get("identity_null_reasons") or [],
            "root_cause": (
                "Previous nulls came from (1) probing the wrong LAN gateway / proxy path, "
                "(2) reading /api/device/information without admin auth (error 100003), and "
                "(3) case-sensitive XML keys missing lowercase aliases from basic_information."
            ),
        },
        "sim_lock_research": {
            "observed_flags": _redact(
                {
                    "SimLockEnable": simlock_enable,
                    "SimLockRemainTimes": summary.get("simlock_remain_times")
                    or (summary.get("simlock") or {}).get("SimLockRemainTimes"),
                    "pin_status": summary.get("pin_status"),
                    "lock_flags": summary.get("lock_flags"),
                }
            ),
            "authorized_paths": [
                "SLT / carrier customer support unlock eligibility for the billed IMEI",
                "Official unlock code entered only through stock SIM-lock UI when authorized",
            ],
            "lab_policy": (
                "Do not submit unlock codes or consume SimLockRemainTimes from this lab. "
                f"Observed remain times must stay untouched."
            ),
            "attempted_unlock": False,
        },
        "management_interfaces": {
            "observed_protocol": summary.get("protocol"),
            "install_interfaces": comparison.get("install_interfaces")
            or summary.get("install_interfaces_observed"),
            "backup_interfaces": comparison.get("backup_interfaces")
            or summary.get("backup_interfaces_observed"),
        },
        "recovery_notes": comparison.get("recovery_notes")
        or ["Recovery remains unverified on hardware."],
        "next_physical_steps": next_steps,
        "errors": diagnose_report.get("errors") or [],
        "authenticated": diagnose_report.get("authenticated"),
    }


def prompt_router_credentials() -> tuple[str, str]:
    """Read admin credentials via TTY getpass, or macOS secure dialog if no TTY."""
    import getpass

    if sys.stdin.isatty():
        username = input("Router admin username: ").strip()
        password = getpass.getpass("Router admin password (input hidden): ")
    elif sys.platform == "darwin":
        user_script = (
            'text returned of (display dialog "Nexa Router Lab: enter router admin username" '
            'default answer "admin" buttons {"Cancel","OK"} default button "OK")'
        )
        user_proc = subprocess.run(
            ["osascript", "-e", user_script],
            capture_output=True,
            text=True,
            check=False,
        )
        if user_proc.returncode != 0:
            raise ValueError("credential prompt cancelled")
        username = user_proc.stdout.strip()
        pass_script = (
            'text returned of (display dialog "Nexa Router Lab: enter router admin password" '
            'default answer "" with hidden answer buttons {"Cancel","OK"} default button "OK")'
        )
        pass_proc = subprocess.run(
            ["osascript", "-e", pass_script],
            capture_output=True,
            text=True,
            check=False,
        )
        if pass_proc.returncode != 0:
            raise ValueError("credential prompt cancelled")
        password = pass_proc.stdout.rstrip("\n")
    else:
        raise ValueError(
            "credential prompt requires an interactive terminal; "
            "run with --prompt-credentials in your Mac Terminal (do not paste passwords in chat)"
        )
    if not username or not password:
        raise ValueError("username and password are required for authenticated diagnostics")
    return username, password


def suggest_device_id(summary: dict, detection: dict) -> str | None:
    from routerlab.devices import DEVICES

    protocol = (summary or {}).get("protocol")
    if not protocol:
        if detection.get("huawei_api"):
            protocol = "huawei_api"
        elif detection.get("cgi_http"):
            protocol = "cgi_http"
    name = ((summary or {}).get("device_name") or (summary or {}).get("board_type") or "").upper()
    firmware = ((summary or {}).get("software_version") or "").strip()
    if not name:
        return None
    # Prefer exact firmware+product adapter matches before broader family IDs.
    for device_id, module in DEVICES.items():
        if getattr(module, "MANAGEMENT_PROTOCOL", None) != protocol:
            continue
        product = getattr(module, "PRODUCT_NAME", "").upper()
        version = getattr(module, "VERSION", None)
        if product and product in name and version and firmware == version:
            return device_id
    for device_id, module in DEVICES.items():
        if getattr(module, "MANAGEMENT_PROTOCOL", None) != protocol:
            continue
        product = getattr(module, "PRODUCT_NAME", "").upper()
        if product and product in name:
            return device_id
        if protocol == "cgi_http" and "S50" in name:
            return device_id
        if protocol == "huawei_api" and "B310" in name:
            return device_id
    return None


READONLY_BACKUP_GETS = (
    "/api/device/information",
    "/api/device/basic_information",
    "/api/device/restore-status",
    "/api/pin/simlock",
    "/api/pin/status",
    "/api/online-update/status",
    "/config/global/config.xml",
    "/config/webuicfg/config.xml",
)


def collect_readonly_backup_inventory(
    base_url: str,
    destination: Path,
    *,
    username: str | None = None,
    password: str | None = None,
    device_module=None,
) -> dict:
    """Capture read-only identity/config snapshots. Never calls unlock/update/restore writes."""
    destination = Path(destination)
    destination.mkdir(mode=0o700, parents=True, exist_ok=True)
    report = diagnose_router(
        base_url,
        username=username,
        password=password,
        device_module=device_module,
    )
    # Re-open a direct session for raw body capture of safe GET paths.
    jar = CookieJar()
    opener = _direct_opener(jar)
    try:
        _, html = _request(opener, base_url, "/")
        tokens = _csrf_tokens_from_html(html)
        token = tokens[0] if tokens else None
    except _NET_ERRORS:
        token = None
    captured = []
    for path in READONLY_BACKUP_GETS:
        try:
            status, body = _request(opener, base_url, path, token=token, timeout=8)
            safe_name = path.strip("/").replace("/", "__") or "root"
            out = destination / f"{safe_name}.txt"
            out.write_text(body, encoding="utf-8")
            out.chmod(0o600)
            captured.append({"path": path, "http_status": status, "bytes": len(body), "file": str(out)})
        except _NET_ERRORS as error:
            captured.append({"path": path, "error": f"{type(error).__name__}: {error}"})
    summary = {
        "schema_version": 1,
        "mode": "read_only",
        "deployable": False,
        "base_url": base_url,
        "authenticated": report.get("authenticated"),
        "device_summary": report.get("summary"),
        "captured": captured,
        "not_a_firmware_image_backup": True,
        "notes": [
            "This inventory is not a full NAND/firmware backup.",
            "Acquire and hash the matching UPDATE.BIN offline for rollback.",
            "SIM unlock endpoints were not invoked.",
        ],
    }
    meta = destination / "backup-inventory.json"
    meta.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    meta.chmod(0o600)
    summary["written"] = str(meta)
    return summary


def _local_ipv4_interfaces() -> list[dict]:
    """Best-effort macOS/BSD interface inventory for routing context."""
    rows: list[dict] = []
    try:
        proc = subprocess.run(["ifconfig"], capture_output=True, text=True, check=False)
        text = proc.stdout
    except OSError:
        return rows
    current = None
    for line in text.splitlines():
        if line and not line.startswith("\t") and not line.startswith(" "):
            current = line.split(":", 1)[0]
        elif current and "inet " in line and "inet6" not in line:
            parts = line.split()
            try:
                ip = parts[parts.index("inet") + 1]
            except (ValueError, IndexError):
                continue
            if ip.startswith("127."):
                continue
            rows.append({"ifname": current, "ipv4": ip})
    return rows


def _gateway_candidates_from_interfaces(interfaces: list[dict]) -> list[str]:
    urls: list[str] = []
    for row in interfaces:
        ip = row["ipv4"]
        octets = ip.split(".")
        if len(octets) == 4 and not ip.startswith("169.254."):
            # Common CPE gateway on same /24
            urls.append(f"http://{octets[0]}.{octets[1]}.{octets[2]}.1/")
    return urls


def discover_routers(candidates: list[str] | None = None) -> dict:
    """Probe LAN gateways on connected subnets; require positive identity (no false recommends)."""
    interfaces = _local_ipv4_interfaces()
    derived = _gateway_candidates_from_interfaces(interfaces)
    defaults = [
        "http://192.168.8.1/",
        "http://192.168.1.1/",
        "http://192.168.0.1/",
        "http://192.168.100.1/",
    ]
    urls: list[str] = []
    for url in (candidates or []) + derived + defaults:
        if url not in urls:
            urls.append(url)

    found = []
    for url in urls:
        try:
            host = _private_host_ok(url)
        except ValueError:
            continue
        jar = CookieJar()
        opener = _direct_opener(jar)
        entry: dict = {
            "base_url": url,
            "host": host,
            "reachable": False,
            "identified": False,
            "on_connected_subnet": any(
                host.rsplit(".", 1)[0] == row["ipv4"].rsplit(".", 1)[0] for row in interfaces
            ),
        }
        try:
            socket.create_connection((host, 80), timeout=2).close()
        except OSError as error:
            entry["error"] = f"tcp: {error}"
            found.append(entry)
            continue
        try:
            status, body = _request(opener, url, "/", timeout=4)
            entry["reachable"] = status in {200, 301, 302, 303, 307, 308} and len(body) > 0
            entry["http_status"] = status
            match = re.search(r"<title>([^<]*)</title>", body, flags=re.I)
            entry["html_title"] = (match.group(1).strip() if match else "") or None
        except _NET_ERRORS as error:
            entry["error"] = f"{type(error).__name__}: {error}"
            found.append(entry)
            continue

        detection = detect_management_surface(url, opener)
        entry["detection"] = {
            "huawei_api": detection.get("huawei_api"),
            "cgi_http": detection.get("cgi_http"),
            "notes": detection.get("notes"),
        }
        summary: dict = {"protocol": None}
        if detection.get("huawei_api"):
            try:
                _, basic = _request(opener, url, "/api/device/basic_information", timeout=5)
                mapped = _xml_map(basic)
                if mapped.get("error") or mapped.get("code"):
                    summary = {"protocol": "huawei_api"}
                else:
                    summary = {
                        "protocol": "huawei_api",
                        "device_name": _xml_get(mapped, "DeviceName", "devicename"),
                        "software_version": _xml_get(mapped, "SoftwareVersion"),
                        "webui_version": _xml_get(mapped, "WebUIVersion"),
                    }
            except (*_NET_ERRORS, ValueError):
                summary = {"protocol": "huawei_api"}
        elif detection.get("cgi_http"):
            try:
                payload = json.dumps(
                    {"cmd": 43, "method": "GET", "language": "en", "sessionId": ""}
                ).encode()
                _, body = _request(
                    opener,
                    url,
                    "/cgi-bin/http.cgi",
                    data=payload,
                    content_type="application/json",
                    timeout=5,
                )
                data = json.loads(body)
                if data.get("success") is True:
                    summary = {
                        "protocol": "cgi_http",
                        "device_name": data.get("board_type"),
                        "software_version": data.get("real_fwversion"),
                        "hardware_version": data.get("hwversion"),
                        "webui_version": data.get("config_version"),
                        "board_type": data.get("board_type"),
                    }
            except (*_NET_ERRORS, json.JSONDecodeError):
                summary = {"protocol": "cgi_http"}

        entry["summary"] = summary
        suggested = suggest_device_id(summary, detection)
        # Only recommend when we have a positive identity field — avoids protocol-only false positives.
        if suggested and (summary.get("device_name") or summary.get("board_type")):
            entry["identified"] = True
            entry["suggested_device_id"] = suggested
        else:
            entry["suggested_device_id"] = None
            if summary.get("protocol"):
                entry["notes"] = ["protocol detected but identity fields incomplete; not recommending"]
        found.append(entry)

    identified = [row for row in found if row.get("identified")]
    primary = next(
        (
            row
            for row in identified
            if row.get("suggested_device_id")
            in {"huawei-b310s-925-slt-21.333", "huawei-b310s-925-slt"}
        ),
        None,
    )
    # Prefer the live 21.333 adapter when both family IDs could apply.
    primary_333 = next(
        (row for row in identified if row.get("suggested_device_id") == "huawei-b310s-925-slt-21.333"),
        None,
    )
    if primary_333 is not None:
        primary = primary_333
    recommended = primary or (identified[0] if identified else None)
    return {
        "schema_version": 2,
        "mode": "read_only",
        "proxy_bypass": True,
        "routing": {
            "interfaces": interfaces,
            "notes": [
                "Candidates include .1 gateways on connected IPv4 subnets plus common defaults.",
                "Unreachable or identity-less hosts are never recommended.",
            ],
        },
        "candidates": found,
        "identified": identified,
        "primary_target_seen": primary is not None,
        "primary_target": primary,
        "recommended_device_id": (recommended or {}).get("suggested_device_id"),
        "recommended_url": (recommended or {}).get("base_url"),
    }


def diagnose_router(
    base_url: str,
    *,
    username: str | None = None,
    password: str | None = None,
    device_module=None,
    expected_device: str | None = None,
    expected_firmware: str | None = None,
    expected_hardware: str | None = None,
) -> dict:
    """Query a LAN router for identity and status. Never writes configuration."""
    from routerlab.devices import huawei_b310s_925_slt

    if device_module is None:
        device_module = huawei_b310s_925_slt

    _private_host_ok(base_url)
    jar = CookieJar()
    opener = _direct_opener(jar)
    try:
        _request(opener, base_url, "/")
    except _NET_ERRORS:
        pass

    report: dict = {
        "schema_version": 4,
        "mode": "read_only",
        "data_source": "real_device",
        "base_url": base_url,
        "device_id": getattr(device_module, "DEVICE", None),
        "primary_target": bool(getattr(device_module, "PRIMARY_TARGET", False)),
        "deployable_changes": False,
        "proxy_bypass": True,
        "routing": {"interfaces": _local_ipv4_interfaces()},
        "queries": {},
        "errors": [],
    }
    detection = detect_management_surface(base_url, opener)
    report["detection"] = detection

    # Prefer Huawei when both markers somehow appear; CGI 404s are not CGI.
    if detection.get("huawei_api"):
        _diagnose_huawei(opener, base_url, username=username, password=password, report=report)
    elif detection.get("cgi_http"):
        _diagnose_cgi(opener, base_url, username=username, password=password, report=report)
    else:
        report["authenticated"] = False
        report["errors"].append("no supported management protocol detected")
        report["summary"] = {"protocol": "unknown"}

    report["suggested_device_id"] = suggest_device_id(report.get("summary") or {}, detection)
    report["hardware_report"] = build_hardware_report(report, device_module=device_module)
    report["credentials_present"] = bool(username and password)
    report["credentials_stored"] = False
    return report


def dashboard_payload_from_report(report: dict | None) -> dict:
    if not report:
        return {
            "data_source": "unavailable",
            "mock": False,
            "real": False,
            "message": "No diagnostics report loaded",
        }
    summary = report.get("summary") or {}
    comparison = (report.get("hardware_report") or {}).get("comparison") or {}
    return {
        "data_source": "real_device",
        "mock": False,
        "real": True,
        "device_id": report.get("device_id"),
        "protocol": summary.get("protocol"),
        "device_name": summary.get("device_name"),
        "software_version": summary.get("software_version"),
        "hardware_version": summary.get("hardware_version"),
        "webui_version": summary.get("webui_version"),
        "connection": summary.get("connection") or summary.get("connection_status"),
        "signal_lvl": summary.get("signal_lvl") or summary.get("signal_icon"),
        "sim_status": summary.get("sim_status"),
        "lock_flags": {
            "SimLockEnable": summary.get("simlock_enable"),
            "SimLockRemainTimes": summary.get("simlock_remain_times"),
            **(summary.get("lock_flags") or {}),
            **(summary.get("simlock") or {}),
        },
        "compatible_with_offline_sample": comparison.get("compatible_with_offline_sample"),
        "compatible_with_adapter_baseline": comparison.get("compatible_with_adapter_baseline"),
        "verdict": comparison.get("verdict"),
        "authenticated": report.get("authenticated"),
    }
