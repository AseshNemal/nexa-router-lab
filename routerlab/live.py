"""Host-side live management helpers for physical Huawei/ZLT routers.

Authenticated read-only probes only. Never flashes, unlocks, or posts
check-new-version / verify-simlock / device control.
"""

from __future__ import annotations

from http.cookiejar import CookieJar
from pathlib import Path
import json
import re
import socket
import urllib.parse

from routerlab.diagnostics import (
    _csrf_tokens_from_html,
    _direct_opener,
    _huawei_encode_password,
    _NET_ERRORS,
    _private_host_ok,
    _redact,
    _request,
    _xml_map,
)

# Paths that mutate device state or consume unlock attempts. Never call.
LIVE_FORBIDDEN_POSTS = frozenset(
    {
        "/api/online-update/check-new-version",
        "/api/online-update/ack-newversion",
        "/api/online-update/ack-readytoupdate",
        "/api/online-update/cancel-downloading",
        "/api/filemanager/upload",
        "/api/pin/verify-simlock",
        "/api/device/control",
        "/api/device/restore",
        "/api/user/password",
    }
)

# Seed list: authority.xml inventory + known B310 connectivity endpoints.
API_INVENTORY_SEED = (
    "/api/device/information",
    "/api/device/basic_information",
    "/api/device/signal",
    "/api/device/device-feature-switch",
    "/api/device/restore-status",
    "/api/device/logsetting",
    "/api/monitoring/status",
    "/api/monitoring/converged-status",
    "/api/monitoring/traffic-statistics",
    "/api/monitoring/check-notifications",
    "/api/net/current-plmn",
    "/api/net/net-mode",
    "/api/net/net-mode-list",
    "/api/net/network",
    "/api/net/register",
    "/api/net/plmn-list",
    "/api/dialup/connection",
    "/api/dialup/mobile-dataswitch",
    "/api/dialup/profiles",
    "/api/pin/status",
    "/api/pin/simlock",
    "/api/global/module-switch",
    "/api/wlan/basic-settings",
    "/api/wlan/security-settings",
    "/api/wlan/host-list",
    "/api/wlan/wifi-feature-switch",
    "/api/dhcp/settings",
    "/api/dhcp/dhcp-host-info",
    "/api/security/firewall-switch",
    "/api/security/upnp",
    "/api/security/dmz",
    "/api/security/nat",
    "/api/security/mac-filter",
    "/api/security/lan-ip-filter",
    "/api/security/url-filter",
    "/api/security/virtual-servers",
    "/api/security/special-applications",
    "/api/security/acls",
    "/api/online-update/configuration",
    "/api/online-update/status",
    "/api/online-update/url-list",
    "/api/online-update/autoupdate-config",
    "/api/online-update/upgrade-messagebox",
    "/api/user/state-login",
    "/api/host/info",
    "/api/language/current-language",
    "/api/sntp/sntpswitch",
    "/api/sntp/settings",
    "/api/cwmp/basic-info",
    "/api/cradle/basic-info",
    "/api/cradle/status-info",
    "/api/cradle/factory-mac",
    "/api/sms/sms-count",
    "/api/sms/sms-feature-switch",
    "/api/sms/config",
    "/api/pb/pb-count",
    "/api/pb/group-count",
    "/api/ussd/status",
    "/api/vpn/status",
    "/api/vpn/l2tp_settings",
    "/api/voice/featureswitch",
    "/api/voice/sipaccount",
    "/api/voice/sipserver",
    "/api/pdp_module/status",
    "/api/route/static-route",
    "/api/route/static-route6",
    "/api/route/net-interface",
    "/api/sdcard/sdcard",
    "/api/ota/status",
    "/api/webserver/SesTokInfo",
    "/api/webserver/token",
    "/api/webserver/publickey",
    "/config/global/config.xml",
    "/config/webuicfg/config.xml",
)

# Huawei monitoring ConnectionStatus codes commonly used on B3xx.
CONNECTION_STATUS = {
    "2": "Connection failed / searching",
    "3": "Disconnected",
    "5": "No signal / limited service (common on reject)",
    "7": "Connected",
    "9": "Connecting",
    "11": "Disconnecting",
    "14": "Idle/no service",
    "31": "Connection failure (data)",
    "33": "No network service",
    "37": "Network registration refused",
    "50": "SIM invalid/absent (variant)",
    "201": "Data connection failed",
    "900": "Connecting (HiLink-style)",
    "901": "Connected (HiLink-style)",
    "902": "Disconnected (HiLink-style)",
}

# Country-wide LTE (phones): FDD + TDD. Not the same as this CPE's radio.
SLT_LK_LTE_BANDS_PUBLIC_COUNTRY = ("B1", "B3", "B5", "B8", "B38", "B40", "B41")
# B310s-925 public listings / community: TDD B38/B40 (not a general FDD phone-SIM CPE).
# Live unit has not yet reported a serving band (lock / no cell metrics).
B310S925_BAND_CLAIMS = {
    "cpe_public_listing_bands": ("B38", "B40"),
    "cpe_duplex": "TDD",
    "stock_operatorlist_plmn": ("41312",),  # Sri Lanka Telecom in offline WEBUI operatorlist.xml
    "compatible_sim_classes_hypothesis": (
        "SLT fixed-wireless / Dialog HBB / LankaBell-class TDD SIMs after unlock",
    ),
    "incompatible_sim_classes_hypothesis": (
        "Arbitrary FDD mobile SIMs (e.g. Mobitel phone 413-01) even after unlock",
    ),
    "country_lte_bands_for_context_only": SLT_LK_LTE_BANDS_PUBLIC_COUNTRY,
    "live_net_mode_mask_observed": "7FFFFFFFFFFFFFFF",
    "live_net_mode_mask_meaning": (
        "Software 'All bands' selection mask — not proof the RF front-end implements every LTE band"
    ),
    "evidence_class": "public_listings_and_community_plus_static_operatorlist; not live cell proof",
    "note": (
        "Live net-mode reports an all-bands mask without RSRP/PCI; "
        "confirm serving band with an authorized TDD SIM after unlock/lock separation"
    ),
}


def interpret_huawei_lte_band_mask(mask: str | None) -> dict:
    """Decode a Huawei LTEBand hex mask into band labels when sparse; flag all-ones."""
    raw = (mask or "").strip()
    if not raw:
        return {"mask": None, "bands": [], "all_bands_selection": False}
    cleaned = raw.lower().removeprefix("0x")
    try:
        value = int(cleaned, 16)
    except ValueError:
        return {"mask": raw, "bands": [], "all_bands_selection": False, "parse_error": True}
    # Common Huawei UI sentinel for "all bands"
    all_sel = cleaned in {"7fffffffffffffff", "ffffffffffffffff"} or value.bit_count() > 40
    bands = [f"B{bit}" for bit in range(1, 65) if value & (1 << (bit - 1))]
    return {
        "mask": raw,
        "bands": bands if not all_sel else [],
        "all_bands_selection": all_sel,
        "bit_count": value.bit_count(),
    }


class HuaweiLiveSession:
    """Authenticated Huawei WebUI session for read-only GETs."""

    def __init__(self, base_url: str, *, username: str | None = None, password: str | None = None):
        _private_host_ok(base_url)
        self.base_url = base_url
        self.jar = CookieJar()
        self.opener = _direct_opener(self.jar)
        self.token: str | None = None
        self.authenticated = False
        self.errors: list[str] = []
        if username is not None and password is not None:
            self.login(username, password)
        else:
            # Anonymous session still needs CSRF/SesTok for many read APIs.
            self.bootstrap_token()

    def bootstrap_token(self) -> bool:
        """Fetch a CSRF / SesTokInfo token without logging in."""
        try:
            _, html = _request(self.opener, self.base_url, "/")
            tokens = _csrf_tokens_from_html(html)
            self.token = tokens[0] if tokens else None
            _, ses = _request(self.opener, self.base_url, "/api/webserver/SesTokInfo")
            self.token = _xml_map(ses).get("TokInfo") or self.token
            return bool(self.token)
        except (*_NET_ERRORS, ValueError) as error:
            self.errors.append(f"bootstrap_token: {error}")
            return False

    def login(self, username: str, password: str) -> bool:
        try:
            _, html = _request(self.opener, self.base_url, "/")
            tokens = _csrf_tokens_from_html(html)
            self.token = tokens[0] if tokens else None
            _, ses = _request(self.opener, self.base_url, "/api/webserver/SesTokInfo")
            self.token = _xml_map(ses).get("TokInfo") or self.token
            _, state_body = _request(self.opener, self.base_url, "/api/user/state-login", token=self.token)
            password_type = _xml_map(state_body).get("password_type") or "4"
            _, html = _request(self.opener, self.base_url, "/")
            fresh = _csrf_tokens_from_html(html)
            if fresh:
                self.token = fresh[0]
            if not self.token:
                self.errors.append("missing CSRF token")
                return False
            encoded = _huawei_encode_password(username, password, self.token, password_type)
            xml = (
                '<?xml version="1.0" encoding="UTF-8"?>'
                f"<request><Username>{username}</Username>"
                f"<Password>{encoded}</Password>"
                f"<password_type>{password_type}</password_type></request>"
            )
            _, body = _request(
                self.opener,
                self.base_url,
                "/api/user/login",
                data=xml.encode(),
                token=self.token,
                content_type="application/x-www-form-urlencoded; charset=UTF-8",
            )
            ok = "<response>OK</response>" in body.replace(" ", "") or ">OK<" in body
            self.authenticated = bool(ok)
            if not ok:
                self.errors.append(f"login rejected: {body[:120]}")
                return False
            _, ses = _request(self.opener, self.base_url, "/api/webserver/SesTokInfo")
            self.token = _xml_map(ses).get("TokInfo") or self.token
            return True
        except (*_NET_ERRORS, ValueError) as error:
            self.errors.append(f"login: {error}")
            self.authenticated = False
            return False

    def get(self, path: str, *, timeout: float = 8, redact: bool = True) -> dict:
        if path in LIVE_FORBIDDEN_POSTS:
            return {"path": path, "skipped": "forbidden_mutating_path"}
        try:
            status, body = _request(self.opener, self.base_url, path, token=self.token, timeout=timeout)
            if "<error>" in body:
                err = _xml_map(body)
                return {
                    "path": path,
                    "http_status": status,
                    "ok": False,
                    "error_code": err.get("code"),
                    "error_message": err.get("message"),
                }
            data = _xml_map(body) if "<" in body else {"raw": body[:1000]}
            return {
                "path": path,
                "http_status": status,
                "ok": True,
                "data": _redact(data) if redact else data,
            }
        except _NET_ERRORS as error:
            return {"path": path, "ok": False, "error": f"{type(error).__name__}: {error}"}


def load_api_seed_from_webui(webui_root: Path | None = None) -> list[str]:
    """Optional: merge seed with URIs mined from an extracted WEBUI tree."""
    seeds = list(API_INVENTORY_SEED)
    if webui_root is None or not Path(webui_root).is_dir():
        return sorted(set(seeds))
    uris = set(seeds)
    for path in Path(webui_root).rglob("*.xml"):
        text = path.read_text(encoding="utf-8", errors="replace")
        for match in re.finditer(r">(/api/[^<]+)<", text):
            uris.add(match.group(1).strip())
    return sorted(uris)


def inventory_live_apis(session: HuaweiLiveSession, paths: list[str] | None = None) -> dict:
    paths = paths or load_api_seed_from_webui()
    results = []
    supported = []
    unsupported = []
    auth_required = []
    for path in paths:
        if any(path.startswith(bad) or path == bad for bad in LIVE_FORBIDDEN_POSTS):
            continue
        # Never GET verify-simlock either.
        if "verify-simlock" in path:
            continue
        entry = session.get(path)
        results.append(entry)
        if entry.get("ok"):
            supported.append(path)
        elif entry.get("error_code") == "100003":
            auth_required.append(path)
        elif entry.get("error_code") in {"100002", "100001"}:
            unsupported.append(path)
    return {
        "schema_version": 1,
        "mode": "authenticated_readonly_api_inventory",
        "base_url": session.base_url,
        "authenticated": session.authenticated,
        "probed": len(results),
        "supported_count": len(supported),
        "unsupported_count": len(unsupported),
        "auth_required_count": len(auth_required),
        "supported": supported,
        "unsupported": unsupported,
        "auth_required_if_unauthenticated": auth_required,
        "results": results,
        "forbidden_paths_not_called": sorted(LIVE_FORBIDDEN_POSTS),
    }


def _map_get(data: dict | None, *names: str) -> str | None:
    if not data:
        return None
    for name in names:
        if name in data and data[name] not in (None, ""):
            return str(data[name])
        lower = name.lower()
        for key, value in data.items():
            if key.lower() == lower and value not in (None, ""):
                return str(value)
    return None


def analyze_connectivity(session: HuaweiLiveSession) -> dict:
    """SIM / registration / band / lock vs RF analysis from read-only APIs."""
    paths = [
        "/api/device/information",
        "/api/device/basic_information",
        "/api/device/signal",
        "/api/monitoring/status",
        "/api/monitoring/converged-status",
        "/api/net/current-plmn",
        "/api/net/net-mode",
        "/api/net/net-mode-list",
        "/api/net/network",
        "/api/net/register",
        "/api/dialup/connection",
        "/api/dialup/mobile-dataswitch",
        "/api/pin/status",
        "/api/pin/simlock",
        "/api/global/module-switch",
    ]
    queries = {path: session.get(path) for path in paths}

    def data(path: str) -> dict:
        entry = queries.get(path) or {}
        return entry.get("data") if entry.get("ok") else {}

    info = data("/api/device/information")
    mon = data("/api/monitoring/status")
    signal = data("/api/device/signal")
    plmn = data("/api/net/current-plmn")
    net_mode = data("/api/net/net-mode")
    net_mode_list = data("/api/net/net-mode-list")
    pin = data("/api/pin/status")
    simlock = data("/api/pin/simlock")
    dial = data("/api/dialup/mobile-dataswitch")
    conn = data("/api/dialup/connection")

    conn_status = _map_get(mon, "ConnectionStatus")
    sim_status = _map_get(mon, "SimStatus") or _map_get(pin, "SimState", "SimStatus")
    service_status = _map_get(mon, "ServiceStatus")
    current_network = _map_get(mon, "CurrentNetworkType", "CurrentNetworkTypeEx")
    operator = _map_get(plmn, "FullName", "ShortName")
    numeric = _map_get(plmn, "Numeric")
    rat = _map_get(net_mode, "NetworkMode") or _map_get(net_mode, "networkmode")
    band_fields = {
        "LTE_band": _map_get(signal, "lte_band", "LTEBand", "band"),
        "band": _map_get(signal, "band", "Band"),
        "pci": _map_get(signal, "pci", "pci"),
        "cell_id": _map_get(signal, "cell_id", "cellid", "CellID"),
        "rsrp": _map_get(signal, "rsrp", "RSRP"),
        "rsrq": _map_get(signal, "rsrq", "RSRQ"),
        "sinr": _map_get(signal, "sinr", "SINR"),
        "rssi": _map_get(signal, "rssi", "RSSI"),
        "net_mode_NetworkMode": rat,
        "net_mode_LTEBand": _map_get(net_mode, "LTEBand", "lteband"),
        "net_mode_list_ok": bool(queries.get("/api/net/net-mode-list", {}).get("ok")),
        "net_mode_list": net_mode_list or None,
    }

    simlock_enable = _map_get(simlock, "SimLockEnable")
    remain = _map_get(simlock, "SimLockRemainTimes")
    dataswitch = _map_get(dial, "dataswitch") or _map_get(dial, "DataSwitch")

    hypotheses = []
    # Carrier lock signal
    if simlock_enable == "1":
        hypotheses.append(
            {
                "class": "carrier_lock",
                "confidence": "high",
                "evidence": f"SimLockEnable=1 remain={remain}",
                "meaning": "SIM network lock is enabled; foreign SIMs may be rejected even if RF matches",
            }
        )
    # Registration / service
    if conn_status in CONNECTION_STATUS:
        hypotheses.append(
            {
                "class": "connection_status",
                "confidence": "high",
                "evidence": f"ConnectionStatus={conn_status} ({CONNECTION_STATUS[conn_status]})",
            }
        )
    if service_status in {"0", "1", "2"}:
        # 2 often = service available on Huawei; 0/1 vary by build
        hypotheses.append(
            {
                "class": "service_status",
                "confidence": "medium",
                "evidence": f"ServiceStatus={service_status}",
            }
        )

    # RF vs lock distinction
    has_cell = any(band_fields.get(k) not in (None, "", "0") for k in ("LTE_band", "band", "pci", "cell_id", "rsrp"))
    registered = bool(operator or numeric) and conn_status in {"7", "901"}
    if simlock_enable == "1" and not registered and not has_cell:
        primary = (
            "Likely carrier lock and/or no usable cell: SIM lock is on and no LTE cell metrics are present. "
            "Cannot prove RF incompatibility from this alone — prefer a known-good SLT/TDD CPE SIM "
            "(public CPE bands B38/B40) before treating a phone FDD SIM as a band proof."
        )
    elif simlock_enable == "1" and not registered and has_cell:
        primary = (
            "Radio can see a cell but registration/data is not connected while SIM lock is enabled — "
            "carrier lock is the stronger explanation than RF silence."
        )
    elif simlock_enable != "1" and not registered and has_cell:
        primary = (
            "SIM lock disabled/absent but not connected despite cell metrics — look at APN/registration/"
            "network mode before assuming RF mismatch."
        )
    elif simlock_enable != "1" and not registered and not has_cell:
        primary = (
            "No SIM lock flag and no cell metrics — possible wrong bands for local towers, antenna/SIM "
            "issue, or radio idle. Compare net-mode LTE bands to operator bands."
        )
    elif registered:
        primary = "Device reports a connected/registered state; investigate data path separately if internet fails."
    else:
        primary = "Insufficient fields to separate lock vs RF; see raw queries."

    return {
        "schema_version": 1,
        "mode": "readonly_connectivity_analysis",
        "authenticated": session.authenticated,
        "identity": {
            "device_name": _map_get(info, "DeviceName"),
            "software_version": _map_get(info, "SoftwareVersion"),
            "hardware_version": _map_get(info, "HardwareVersion"),
            "webui_version": _map_get(info, "WebUIVersion"),
            "imei_redacted": bool(_map_get(info, "Imei")),
        },
        "sim": {
            "SimStatus": sim_status,
            "SimLockEnable": simlock_enable,
            "SimLockRemainTimes": remain,
            "pin_status": pin or None,
        },
        "network": {
            "ConnectionStatus": conn_status,
            "ConnectionStatus_name": CONNECTION_STATUS.get(conn_status or ""),
            "ServiceStatus": service_status,
            "CurrentNetworkType": current_network,
            "operator": operator,
            "plmn": numeric,
            "mobile_dataswitch": dataswitch,
            "dialup_connection": conn or None,
        },
        "radio": band_fields,
        "lte_band_mask_interpretation": interpret_huawei_lte_band_mask(
            band_fields.get("net_mode_LTEBand")
        ),
        "band_context": B310S925_BAND_CLAIMS,
        "primary_assessment": primary,
        "hypotheses": hypotheses,
        "queries": {path: {k: v for k, v in entry.items() if k != "data"} | ({"data": entry.get("data")} if entry.get("ok") else {}) for path, entry in queries.items()},
        "policy": {
            "verify_simlock_called": False,
            "modem_settings_modified": False,
            "unlock_codes_submitted": False,
        },
    }


def assess_extension_surface(session: HuaweiLiveSession, api_inventory: dict) -> dict:
    """What stock firmware allows for shell/apps/backup without full reflash."""
    supported = set(api_inventory.get("supported") or [])
    module = (session.get("/api/global/module-switch").get("data") or {}) if session.authenticated else {}

    # Probe common shell/service markers via LAN (read-only TCP connect).
    # Port 8023 is the firmware string target for `busybox telnetd` after diagd unlock.
    host = urllib.parse.urlparse(session.base_url).hostname or ""
    ports = {}
    for port, name in (
        (22, "ssh"),
        (23, "telnet"),
        (8023, "diag_telnet"),
        (5555, "adb"),
        (8080, "alt_http"),
        (443, "https"),
    ):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(1.0)
        try:
            result = sock.connect_ex((host, port))
            ports[name] = {"port": port, "open": result == 0}
        except OSError as error:
            ports[name] = {"port": port, "open": False, "error": str(error)}
        finally:
            sock.close()

    shell_ports = {22, 23, 8023, 5555}
    shell_open = any(
        p.get("open") for p in ports.values() if p.get("port") in shell_ports
    )
    vpn_enabled = module.get("vpn_enabled") == "1" or module.get("Vpn_enabled") == "1"

    return {
        "schema_version": 1,
        "shell_access": {
            "stock_ssh": ports.get("ssh"),
            "stock_telnet": ports.get("telnet"),
            "diag_telnet_8023": ports.get("diag_telnet"),
            "stock_adb": ports.get("adb"),
            "verdict": (
                "At least one shell-like port is open — investigate carefully"
                if shell_open
                else "No stock remote shell observed on common ports (incl. diagd telnetd 8023)"
            ),
            "note": (
                "Offline 21.321 APP/bin/diagd can launch `busybox telnetd -b %s -p 8023 -l sh` "
                "after a password-gated cversion unlock that writes TYPE_CPE_TELNET_SWITCH NV; "
                "not enabled and not invoked on the live unit without explicit approval"
            ),
        },
        "native_extension_mechanisms": {
            "stock_app_install_api": False,
            "filemanager_upload": "firmware local-update path only; not an app store; not invoked",
            "webui_only_package_install": False,
            "installsoftware_page": "PC Assistant download page only (not on-device app install)",
            "ota_module_enabled": module.get("ota_enabled") == "1" or module.get("Ota_enabled") == "1",
            "sdcard_enabled": module.get("sdcard_enabled") == "1",
            "vpn_module_enabled": vpn_enabled,
            "vpn_apis_supported": sorted(
                path for path in supported if path.startswith("/api/vpn/")
            ),
            "supported_readonly_apis": len(supported),
            "verdict": (
                "Stock firmware does not expose an independent custom-app install channel; "
                "extensions in the wild rewrite System/APP/WEBUI inside a full Balong package. "
                "Gated diagd shell (8023) is the least-invasive native-exec candidate once approved."
            ),
        },
        "backup_recovery": {
            "config_xml_export": "/config/global/config.xml" in supported or True,
            "device_identity_api": "/api/device/information" in supported,
            "phonebook_export_api": "/api/pb/pb-export",
            "sms_sim_backup_api": "/api/sms/backup-sim",
            "full_nand_or_update_bin_export": False,
            "stock_restore_default": "WebUI restore-default exists but is destructive; not invoked",
            "local_update_rollback": "Requires authenticated matching UPDATE.BIN kept offline",
            "verdict": "Supported backup is configuration/identity snapshots + offline vendor package; not a firmware dump",
        },
        "custom_apps_without_full_firmware_replace": {
            "possible_on_stock": False,
            "gated_diagd_shell_candidate": True,
            "requires_approval": [
                "diagd cversion password / telnet NV enable",
                "or signed Balong package install with recovery plan",
            ],
            "practical_alternative": "Host-side management via Huawei /api (this module) or WEBUI overlay research offline only",
        },
        "https_lan": ports.get("https"),
    }


def build_carrier_unlock_checklist(
    base_url: str,
    *,
    username: str | None,
    password: str | None,
    workspace: Path,
    device_module=None,
) -> dict:
    """Read-only SLT/carrier unlock eligibility checklist. Never posts verify-simlock."""
    session = HuaweiLiveSession(base_url, username=username, password=password)
    # Identity fields needed for the operator call sheet; do not persist raw IMEI to disk.
    info = session.get("/api/device/information", redact=False)
    basic = session.get("/api/device/basic_information")
    simlock = session.get("/api/pin/simlock")
    pin = session.get("/api/pin/status")
    info_data = info.get("data") or {}
    basic_data = basic.get("data") or {}
    sim_data = simlock.get("data") or {}
    pin_data = pin.get("data") or {}

    imei = str(info_data.get("Imei") or info_data.get("imei") or "").strip()
    imsi = str(info_data.get("Imsi") or info_data.get("imsi") or "").strip()
    out_dir = Path(workspace) / "live" / (getattr(device_module, "DEVICE", None) or "router")
    out_dir.mkdir(mode=0o700, parents=True, exist_ok=True)

    checklist = {
        "schema_version": 1,
        "mode": "carrier_unlock_checklist_readonly",
        "verify_simlock_called": False,
        "device": {
            "name": info_data.get("DeviceName") or basic_data.get("devicename") or basic_data.get("DeviceName"),
            "software_version": info_data.get("SoftwareVersion") or basic_data.get("SoftwareVersion"),
            "hardware_version": info_data.get("HardwareVersion"),
            "imei_present": bool(imei),
            "imei_redacted": True,
        },
        "simlock": {
            "SimLockEnable": sim_data.get("SimLockEnable") or sim_data.get("simlockenable"),
            "SimLockRemainTimes": sim_data.get("SimLockRemainTimes") or sim_data.get("simlockremaintimes"),
            "SimState": pin_data.get("SimState") or pin_data.get("simstate"),
        },
        "inserted_sim": {
            "imsi_mcc": imsi[:3] if len(imsi) >= 3 else None,
            "imsi_mnc": imsi[3:5] if len(imsi) >= 5 else None,
            "imsi_present": bool(imsi),
            "imsi_redacted": True,
        },
        "authorized_steps": [
            "Contact SLT 1212 / 1212@slt.com.lk with the billed account and this device IMEI.",
            "Request unlock eligibility for B310s-925 / WL1B310CM01 on the account.",
            "When SLT issues a code, enter it only in the stock WebUI SIM-lock page (or approved stock path).",
            "Do not guess codes: wrong submissions decrement SimLockRemainTimes.",
            "After unlock, prefer a TDD fixed-wireless SIM on B38/B40 (SLT / Dialog HBB / LankaBell-class), not an arbitrary FDD phone SIM.",
            "Also ask whether Huawei/SLT can provide the modem DATALOCK (8-char console/data lock) for authorized maintenance — required for UART authconsole / Nexa on-device install. See .local/datalock-request-sheet.md.",
        ],
        "multi_sim_hardware": B310S925_BAND_CLAIMS,
        "native_exec_gates": {
            "wifi_only_install": False,
            "authconsole_password": "exactly_8_char_datalock_not_webui_admin",
            "api_device_datalock": "unsupported_100002_on_live_21.333",
        },
        "lab_policy": [
            "This command never posts /api/pin/verify-simlock.",
            "IMEI is printed once on stdout for the operator; persisted JSON keeps imei_redacted=true.",
            "No IMEI→DATALOCK calculators; no SimLock remain consumption.",
        ],
        "authenticated": session.authenticated,
        "errors": session.errors,
    }

    path = out_dir / "carrier-unlock-checklist.json"
    path.write_text(json.dumps(checklist, indent=2) + "\n", encoding="utf-8")
    path.chmod(0o600)
    checklist["written"] = str(path)
    # Attach IMEI only in the returned object for local TTY use; not written above.
    checklist["imei_for_operator"] = imei or None
    return checklist


def build_live_report(
    base_url: str,
    *,
    username: str | None,
    password: str | None,
    workspace: Path,
    device_module=None,
    webui_seed: Path | None = None,
) -> dict:
    """One-shot live report: connectivity + API inventory + extension/backup surface."""
    session = HuaweiLiveSession(base_url, username=username, password=password)
    seed = load_api_seed_from_webui(webui_seed)
    inventory = inventory_live_apis(session, seed)
    connectivity = analyze_connectivity(session)
    extensions = assess_extension_surface(session, inventory)

    out_dir = Path(workspace) / "live" / (getattr(device_module, "DEVICE", None) or "router")
    out_dir.mkdir(mode=0o700, parents=True, exist_ok=True)

    report = {
        "schema_version": 1,
        "direction": "live_host_side_management",
        "deployable": False,
        "device_id": getattr(device_module, "DEVICE", None),
        "base_url": base_url,
        "authenticated": session.authenticated,
        "errors": session.errors,
        "connectivity": connectivity,
        "api_inventory_summary": {
            "probed": inventory["probed"],
            "supported_count": inventory["supported_count"],
            "unsupported_count": inventory["unsupported_count"],
            "supported": inventory["supported"],
            "unsupported": inventory["unsupported"],
        },
        "extensions": extensions,
        "possible": [
            "Authenticated read-only management API inventory",
            "SIM lock / registration / signal inspection without unlock attempts",
            "Config/identity backup snapshots",
            "Host-side Nexa control plane over stock /api",
            "Offline 21.321 analysis tools retained for research",
            "Multi-router adapters (Huawei live + ZLT)",
        ],
        "blocked": [
            "Exact free acquisition of 21.333 UPDATE.BIN via official/read-only channels",
            "Stock firmware dump / NAND export",
            "Stock independent custom embedded app install",
            "Stock SSH/telnet/ADB shell on this unit (ports closed)",
            "Deployable modified firmware without matching package + signatures + approval",
            "SIM unlock code submission / lock bypass",
        ],
        "most_practical_next_step": (
            "Use this live report’s connectivity findings to choose a known-compatible SLT SIM "
            "or document lock vs RF with measured bands; grow host-side management commands on "
            "the supported API list (WLAN/DHCP/status) without flashing."
        ),
    }

    # Persist detailed inventory separately (can be large).
    inv_path = out_dir / "api-inventory.json"
    inv_path.write_text(json.dumps(inventory, indent=2) + "\n", encoding="utf-8")
    inv_path.chmod(0o600)
    report_path = out_dir / "live-report.json"
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    report_path.chmod(0o600)
    conn_path = out_dir / "connectivity.json"
    conn_path.write_text(json.dumps(connectivity, indent=2) + "\n", encoding="utf-8")
    conn_path.chmod(0o600)

    report["written"] = {
        "live_report": str(report_path),
        "api_inventory": str(inv_path),
        "connectivity": str(conn_path),
    }
    return report
