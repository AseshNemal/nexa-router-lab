# Phase 6: physical router diagnostics

Read-only LAN investigation against whatever gateway is reachable from the MacBook. Credentials are never written into source or Git; diagnostics JSON stays under `.local/`.

## Commands

Primary live workflow (see [live-management-b310s-925.md](live-management-b310s-925.md)):

```sh
python3 -B -m routerlab --device huawei-b310s-925-slt-21.333 \
  --live-report http://192.168.1.1/ --prompt-credentials
python3 -B -m routerlab --device huawei-b310s-925-slt-21.333 --discover-router
python3 -B -m routerlab --device huawei-b310s-925-slt-21.333 --diagnose http://192.168.1.1/ --prompt-credentials
python3 -B -m routerlab --device zlt-s50 --diagnose http://192.168.8.1/
```

Use `--prompt-credentials` in a local Terminal so username/password are read via getpass. Do not paste credentials into chat or commit them.

Outputs (private):

- `.local/router-discovery.json`
- `.local/diagnostics-readonly.json`
- `.local/hardware-compatibility.json`

Preview serves `/api/nexa/diagnostics` from the diagnostics file when present and labels mock vs real in the Nexa dashboard.

## Device adapters

| Device ID | Role | Management |
| --- | --- | --- |
| `huawei-b310s-925-slt-21.333` | Live primary (21.333.01.32.1226 / WL1B310CM01) | Huawei `/api/*` |
| `huawei-b310s-925-slt` | Offline historical sample (21.321.03.01.1226) | Huawei `/api/*` |
| `zlt-s50` | Secondary live-diagnostics adapter | `/cgi-bin/http.cgi` |

See also [21.333 acquisition](firmware-21.333-acquisition.md), [SIM-lock](simlock-slt-b310s-925.md), [backup/export](backup-export-b310s-925.md).

## Protocol detection

| Surface | Meaning |
| --- | --- |
| Huawei `/api/*` XML | Expected for stock B310s-925 Balong WebUI |
| `/cgi-bin/http.cgi` JSON `RequestCmd` | ZLT S50-class CPE (separate adapter) |

## Live B310 notes (Phase 6)

- Prefer `http://192.168.1.1/` when the MacBook Wi-Fi client address is on `192.168.1.0/24`.
- urllib uses `ProxyHandler({})` so system HTTP proxies cannot hijack LAN calls.
- Discovery only recommends hosts with positive identity fields (no protocol-only false positives).
- `/api/device/basic_information` works without admin login and exposes DeviceName / SoftwareVersion / WebUIVersion.
- `/api/device/information` (HardwareVersion) needs admin login; error `100003` without auth.
- Login uses stock type-4 encoding and CSRF meta tokens; `108002` means wrong username/password.
- SIM lock may be enabled (`SimLockEnable=1`); do not consume unlock attempts.

## Safety

- GET/read-only queries only, plus login when credentials are supplied
- No firmware upload, restore, unlock code submission, AT writes, or setting changes
- Offline B310 recovery/install assumptions do not transfer to other product families
