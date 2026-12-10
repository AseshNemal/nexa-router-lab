"""Loopback web control center for the physical Huawei B310s-925."""

import argparse
import ipaddress
import json
import re
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from getpass import getpass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlsplit
from xml.etree import ElementTree

from routerlab.devices import huawei_b310s_925_slt_21_333 as target
from routerlab.diagnostics import _request
from routerlab.live import HuaweiLiveSession


ASSETS = Path(__file__).with_name("control_center_ui")
QUERIES = {
    "router": ("/api/device/information", "Router information"),
    "connection": ("/api/monitoring/status", "Connection status"),
    "traffic": ("/api/monitoring/traffic-statistics", "Traffic counters"),
    "signal": ("/api/device/signal", "LTE radio"),
    "operator": ("/api/net/current-plmn", "Serving network"),
    "sim": ("/api/pin/status", "SIM status"),
    "lock": ("/api/pin/simlock", "Carrier lock"),
    "clients": ("/api/wlan/host-list", "Connected WLAN devices"),
    "wifi": ("/api/wlan/multi-basic-settings", "Wi-Fi profiles"),
    "secondary": ("/api/wlan/multi-switch-settings", "Secondary Wi-Fi switch"),
}
MANAGEMENT_CODES = {"100003", "125001", "125002", "125003"}
KEY_FIELDS = {"wifiwpapsk", "mixwifiwpapsk"} | {
    f"{key}{index}" for key in ("wifiwepkey", "wifiwep128key") for index in range(1, 5)
}
SSID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,31}\Z")
READ_TIMEOUT = 3
PUBLIC_IDENTITY = "/api/device/basic_information"


def _fields(node):
    return {child.tag.lower(): child.text or "" for child in node} if node is not None else {}


def _number(raw):
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _flag(raw):
    return {"0": False, "1": True}.get(raw)


def _ip(raw):
    try:
        address = ipaddress.ip_address(raw or "")
        return None if address.is_unspecified else str(address)
    except ValueError:
        return None


def _router_identity(fields):
    return (
        fields.get("devicename"),
        fields.get("hardwareversion"),
        fields.get("softwareversion"),
    )


def _is_target(fields):
    return _router_identity(fields) == (target.PRODUCT_NAME, target.HARDWARE_REVISION, target.VERSION)


def _rename_payload(profiles, index, name, secondary_state):
    """Follow the stock WLAN form and omit all unchanged authentication keys."""
    group = profiles.find("Ssids")
    rows = group.findall("Ssid") if group is not None else []
    by_index = {_fields(row).get("index"): row for row in rows}
    if len(rows) != 2 or set(by_index) != {"0", "1"} or secondary_state not in ("0", "1"):
        raise ValueError("This router did not return the expected two Wi-Fi profiles.")
    chosen = by_index[index].find("WifiSsid")
    if chosen is None:
        raise ValueError("The selected Wi-Fi profile is incomplete.")
    if chosen.text == name:
        return None
    if any(_fields(row).get("wifissid") == name for row in rows):
        raise ValueError("Another Wi-Fi profile already uses that name.")

    secondary_enabled = by_index["1"].find("WifiEnable")
    if secondary_enabled is None:
        raise ValueError("The second Wi-Fi profile is missing its enabled state.")
    secondary_enabled.text = secondary_state
    chosen.text = name
    for row in rows:
        for field in list(row):
            key = field.tag.lower()
            if key in KEY_FIELDS:
                row.remove(field)
            elif any(marker in key for marker in ("password", "secret", "token", "psk")):
                raise ValueError("An unexpected credential field prevented the Wi-Fi update.")
    request = ElementTree.Element("request")
    request.append(group)
    ElementTree.SubElement(request, "WifiRestart").text = "1"
    return request


class HuaweiControlCenter:
    def __init__(self, address, username, password):
        self.base_url = f"http://{address}/"
        self.address = address
        self.username = username
        self._password = password
        self._lock = threading.Lock()
        self._session = None
        self._position = 0
        self._cache = None
        self._cache_time = 0.0
        self._last_login = float("-inf")
        self._password_rejected = False

    def _probe_router(self):
        session = HuaweiLiveSession(self.base_url)
        try:
            identity = session.get(PUBLIC_IDENTITY, timeout=READ_TIMEOUT)
        except ValueError:
            return None, "wrong-gateway"
        data = identity.get("data") or {}
        fields = {key.lower(): value for key, value in data.items()}
        if (fields.get("devicename"), fields.get("softwareversion")) == (target.PRODUCT_NAME, target.VERSION):
            return session, None
        if identity.get("ok") or "HTTP Error 404" in identity.get("error", ""):
            return None, "wrong-gateway"
        return None, "unreachable"

    def _login(self, verified_session, now):
        if self._password_rejected or now - self._last_login < 12:
            return None
        self._last_login = now
        if verified_session.login(self.username, self._password):
            return verified_session
        self._password_rejected = any("108002" in error for error in verified_session.errors)
        return None

    def require_target(self):
        verified, _ = self._probe_router()
        if verified is None or self._session is None:
            raise ValueError("Connect to the Huawei and wait for the live connection before making changes.")
        data, _ = self._read(QUERIES["router"][0])
        if not self._session.authenticated or not _is_target(_fields(data)):
            raise ValueError("Sign-in failed or the router does not match B310s-925 / WL1B310CM01 / 21.333.01.32.1226.")

    def _read(self, path):
        try:
            _, body = _request(
                self._session.opener, self.base_url, path,
                token=self._session.token, timeout=READ_TIMEOUT,
            )
            if len(body) > 262144 or "<!DOCTYPE" in body.upper() or "<!ENTITY" in body.upper():
                return None, "Unexpected router response"
            reply = ElementTree.fromstring(body)
            if reply.tag == "response":
                return reply, None
            return None, reply.findtext("code") or "Unexpected router response"
        except (URLError, OSError, ValueError, ElementTree.ParseError):
            return None, "Unreachable"

    def _collect(self):
        with ThreadPoolExecutor(max_workers=5) as pool:
            return dict(zip(QUERIES, pool.map(self._read, (value[0] for value in QUERIES.values()))))

    def snapshot(self):
        with self._lock:
            now = time.monotonic()
            if self._cache is not None:
                interval = 8 if self._cache["connectionIssue"] else 1.5
                if now - self._cache_time < interval:
                    return self._cache
            verified, issue = self._probe_router()
            results = None
            if verified is None:
                self._session = None
            else:
                if self._session is None:
                    self._session = self._login(verified, now)
                if self._session is not None:
                    results = self._collect()
                    if results["router"][1] in MANAGEMENT_CODES:
                        self._session = self._login(verified, now)
                        results = self._collect() if self._session is not None else None
                if results is None:
                    issue = "password-rejected" if self._password_rejected else "sign-in-unavailable"
            if results is None:
                results = {key: (None, "Waiting for the Huawei router") for key in QUERIES}
            self._position += 1
            self._cache = self._serialize(results, issue)
            self._cache_time = time.monotonic()
            return self._cache

    def _serialize(self, results, issue):
        data = {key: _fields(result[0]) for key, result in results.items()}
        router, connection, traffic = (data[key] for key in ("router", "connection", "traffic"))
        radio, operator, sim, lock = (data[key] for key in ("signal", "operator", "sim", "lock"))
        prefix = (router.get("imsi") or "")[:5]
        hosts, _ = results["clients"]
        profiles, _ = results["wifi"]
        return {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "sequence": self._position,
            "authenticated": results["router"][0] is not None,
            "managementAvailable": _is_target(router),
            "connectionIssue": issue,
            "router": {
                "address": self.address,
                "model": router.get("devicename") or None,
                "hardware": router.get("hardwareversion") or None,
                "firmware": router.get("softwareversion") or None,
                "webUi": router.get("webuiversion") or None,
                "wanIp": _ip(router.get("wanipaddress")) or _ip(router.get("wanipv6address")),
            },
            "connection": {
                "code": connection.get("connectionstatus") or None,
                "mode": router.get("workmode") or None,
                "operator": operator.get("fullname") or operator.get("shortname") or None,
                "plmn": operator.get("numeric") or None,
                "wifiEnabled": _flag(connection.get("wifistatus")),
                "wifiClients": _number(connection.get("currentwifiuser")),
            },
            "traffic": {
                "down": _number(traffic.get("currentdownloadrate")),
                "up": _number(traffic.get("currentuploadrate")),
                "received": _number(traffic.get("totaldownload")),
                "sent": _number(traffic.get("totalupload")),
                "sessionSeconds": _number(traffic.get("currentconnecttime")),
            },
            "radio": {key: radio.get(key) or None for key in ("rsrp", "rsrq", "rssi", "sinr", "band", "pci", "cell_id")},
            "sim": {
                "stateCode": sim.get("simstate") or None,
                "pinAttempts": _number(sim.get("simpintimes")),
                "locked": _flag(lock.get("simlockenable")),
                "unlockAttempts": _number(lock.get("simlockremaintimes")),
                "homeNetwork": prefix if re.fullmatch(r"[0-9]{5}", prefix) else None,
            },
            "clients": None if hosts is None else self._clients(hosts),
            "wifi": None if profiles is None else self._wifi(profiles, data["secondary"]),
            "checks": [
                {"label": label, "ok": results[key][0] is not None, "detail": results[key][1]}
                for key, (_, label) in QUERIES.items() if key != "secondary"
            ],
        }

    @staticmethod
    def _clients(root):
        clients = []
        for row in root.findall(".//Host"):
            values = _fields(row)
            address = _ip(values.get("ipaddress"))
            if address or values.get("macaddress"):
                clients.append({
                    "id": values.get("macaddress") or address,
                    "name": values.get("hostname") or None,
                    "address": address,
                    "ssid": values.get("associatedssid") or None,
                    "seconds": _number(values.get("associatedtime")),
                })
        return clients

    @staticmethod
    def _wifi(root, secondary):
        rows = []
        for row in root.findall("./Ssids/Ssid"):
            values = _fields(row)
            index = values.get("index")
            if index not in {"0", "1"}:
                continue
            state = secondary.get("multissidstatus") if index == "1" else values.get("wifienable")
            rows.append({
                "index": index,
                "name": values.get("wifissid") or None,
                "enabled": _flag(state),
                "security": values.get("wifiauthmode") or None,
                "clients": _number(values.get("wifiassociatedstationnum")),
                "isolated": _flag(values.get("wifiisolate")),
            })
        return rows

    def action(self, action, params):
        with self._lock:
            self.require_target()
            if action == "wifi-name":
                index, name = params.get("index"), params.get("name")
                if index not in ("0", "1") or not isinstance(name, str) or not SSID_PATTERN.fullmatch(name) or name != name.rstrip():
                    raise ValueError("Use 1–32 letters, numbers, spaces, dots, underscores or hyphens, starting with a letter or number.")
                profiles, _ = self._read(QUERIES["wifi"][0])
                secondary, _ = self._read(QUERIES["secondary"][0])
                if profiles is None or secondary is None:
                    raise ValueError("The router did not return its Wi-Fi profiles.")
                request = _rename_payload(profiles, index, name, _fields(secondary).get("multissidstatus"))
                if request is None:
                    return "The Wi-Fi name is already saved."
                self._write(QUERIES["wifi"][0], request)
                return "Router accepted the Wi-Fi name. Reconnect if Wi-Fi restarts."
            if action == "reboot" and params.get("confirm") == "restart":
                request = ElementTree.Element("request")
                ElementTree.SubElement(request, "Control").text = "1"
                self._write("/api/device/control", request)
                return "Router accepted the restart. Live readings will return after it reconnects."
            raise ValueError("Unsupported action or missing confirmation.")

    def _write(self, path, request):
        self._cache = None
        try:
            _, body = _request(
                self._session.opener, self.base_url, path,
                data=ElementTree.tostring(request, encoding="utf-8", xml_declaration=True),
                token=self._session.token, content_type="application/x-www-form-urlencoded; charset=UTF-8",
                timeout=8,
            )
            reply = ElementTree.fromstring(body)
        except (URLError, OSError, ValueError, ElementTree.ParseError) as error:
            raise ValueError("The router response was interrupted. Check the current state before trying again.") from error
        if reply.tag != "response" or (reply.text or "").strip() != "OK":
            raise ValueError(f"Router rejected the change ({reply.findtext('code') or 'unknown response'}).")


def serve(router, port):
    nonce = secrets.token_urlsafe(24)
    static = {
        "/": ("index.html", "text/html; charset=utf-8"),
        "/control.css": ("control.css", "text/css; charset=utf-8"),
        "/control.js": ("control.js", "text/javascript; charset=utf-8"),
    }
    host = f"127.0.0.1:{port}"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def _reply(self, status, content, mime):
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
            self.end_headers()
            try:
                self.wfile.write(content)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def _json(self, status, data):
            self._reply(status, json.dumps(data).encode(), "application/json; charset=utf-8")

        def do_GET(self):
            if self.headers.get("Host") != host:
                return self._json(403, {"error": "Use the loopback Control Center address."})
            path = urlsplit(self.path).path
            if path == "/api/state":
                return self._json(200, {**router.snapshot(), "actionToken": nonce})
            if path in static:
                filename, mime = static[path]
                return self._reply(200, (ASSETS / filename).read_bytes(), mime)
            self._json(404, {"error": "Not found."})

        def do_POST(self):
            if self.headers.get("Host") != host or self.headers.get("Origin") != f"http://{host}":
                return self._json(403, {"error": "This action must come from the local Control Center."})
            if not secrets.compare_digest(self.headers.get("X-Nexa-Action", "").encode(), nonce.encode()):
                return self._json(403, {"error": "Refresh the Control Center before trying again."})
            if self.path not in {"/api/action/wifi-name", "/api/action/reboot"}:
                return self._json(404, {"error": "Unknown action."})
            size = _number(self.headers.get("Content-Length"))
            try:
                if size is None or not 0 < size <= 1024 or self.headers.get_content_type() != "application/json":
                    raise ValueError("Invalid action request.")
                params = json.loads(self.rfile.read(size))
                if not isinstance(params, dict):
                    raise ValueError("Invalid action request.")
                message = router.action(self.path.split("/")[-1], params)
            except ValueError as error:
                return self._json(400, {"error": str(error)})
            self._json(200, {"message": message})

    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        print(f"Nexa Router Control Center · http://{host}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--router", default="192.168.1.1", help="Private IPv4 address of the B310s-925")
    parser.add_argument("--username", default="admin")
    parser.add_argument("--port", type=int, default=8790)
    args = parser.parse_args()
    address = ipaddress.IPv4Address(args.router)
    if not address.is_private or address.is_loopback or address.is_unspecified or not 1024 <= args.port <= 65535:
        parser.error("Use the router's private LAN address and a localhost port from 1024 to 65535.")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", args.username):
        parser.error("Invalid router username.")
    router = HuaweiControlCenter(str(address), args.username, getpass("Router admin password: "))
    serve(router, args.port)


if __name__ == "__main__":
    main()
