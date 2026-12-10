# On-device path for Nexa Router OS

## Why stock cannot run this yet

Live 21.333 SLT unit:

- No SSH/telnet/ADB; TCP **8023** closed
- No custom-app install API; `installsoftware` is PC Assistant only
- `vpn_enabled=0` and `/api/vpn/*` unsupported on the live management plane
- `diagnosis_enabled=1` is **WebUI ping/traceroute only** — not `diagd` / shell
  (`/api/diagnosis/*` returns unsupported `100002` on this unit)
- `usb-tethering` / `fastbootswitch` APIs unsupported (`100002`); no PCUI USB today
- Authenticated authority.xml sweep (78 `/api/*` URIs): **no shell/telnet enable API**
- WEBUI `switchDebugMode` / `switchProjectMode` routes exist in `main.js` but require
  `g_feature.special_debug_page == 1`; live `webuicfg` does **not** enable that flag,
  and `/html/switchDebugMode.html` / `switchProjectMode.html` are **404** on this unit
- Host watcher after approval: `python3 tools/nexa-watch-shell.py --url http://192.168.1.1/`

Offline 21.321 System/APP evidence still matters for the future runtime:

- `syswatch` supervises `diagd` among other APP services
- `diagd` cversion unlock (static 21.321 Thumb analysis, **not invoked**):
  - Fail counter rejects after **3** wrong attempts (`Wait` / `too much wrong`)
  - Password field must be exactly **8 characters** at payload offset **11**
  - Validation is **`AT_SetDatalock` / `AT_SetDatalockEx`** (modem datalock), not a
    local IMEI hash inside `diagd`
  - Telnet path: cmd **`0x47`** with flag byte **`1`** → `AT_SetDatalockEx`, then
    NV item **15** (`TYPE_CPE_TELNET_SWITCH`) enable=1, `system("atproxy &")`, then
    `busybox telnetd -b <lan dhcps ip> -p 8023 -l sh &`
  - Response text at offset 11: `OK` / `Fail` / `Wait`
  - Framing: HDLC `0x7E` / escape `0x7D^0x20` + PPP FCS (good residual `0xF0B8`)
  - Host helpers: `routerlab/diagd_proto.py`, `tools/nexa-diagd-probe.py`
  - Requires explicit approval (`NEXA_APPROVE_DIAGD=1`) before any password send;
    do not guess passwords. SIM-lock AT cmds `0x42`/`0x43` are rejected by the framer.
- UDP side of `diagd` speaks that HDLC protocol; Thumb `main` explicitly starts the
  UDP server. Bind uses `sin_family=AF_INET`, stores host halfword `5` into
  `sin_port` without `htons` → wire port **1280**, `sin_addr` zeroed
  (**INADDR_ANY**). `listen`/`accept` have **no call sites** (TCP strings look
  dead).
- **`syswatch` may never launch `diagd`:** after `/proc/gAppStartMode` handling,
  an NV gate (`NV_Read(14)` / `NV_Read(15)` telnet-switch) selects a **short**
  APP list (`ats`/`webserver`/…) with **no `diagd`**, or a **long** list that
  includes it. Live LAN UDP silence with working HTTP matches the short list.
  Details: `.local/diagd-silence-analysis.md`. Channel A over Wi‑Fi/LAN stays
  blocked while diagd is not running. This unit has **no external USB data
  port**; remaining native-exec paths need **case-open UART** (`ttyHSL1` /
  `authconsole`) or invasive download-mode USB — see
  `.local/physical-channel-howto.md`.
- Stock VPN client stack includes **`xl2tpd`** + `pppc` and WEBUI L2TP settings;
  V2Ray/Xray binaries are **not** present in the extracted image
- busybox provides `httpd`, `wget`, `tftp`, `tar`, `iptables`, `ifconfig`, `nc`

## Flash budget (21.321 M3Boot-ptable)

| Partition | Size | Nexa relevance |
| --- | --- | --- |
| `userdata` (~`/data`) | **10 MiB** | Default install root — tight |
| `online` | **180 MiB** | Log/core area; overflow staging candidate after shell |
| `app` / `system` / `webui` | 25 / 100 / 48 MiB | Stock trees; do not overwrite without signed package |

## Staging reality (stock)

| Path | Result |
| --- | --- |
| HTTP `/data` | 404 on live unit despite webroot symlink |
| `/api/filemanager/upload` | Firmware local-update only (forbidden in lab live client) |
| SD card | Live `sdcard_enabled=0`, `SDCardStatus=0` (no media). WEBUI has `/sdcard/*` + `/html/sdcardsharing.html`; JS references file upload — **inactive without media + module enable** (settings change needs approval). Offline `mountsd.sh` mounts VFAT to `/mnt/sdcard`. System `autorun.sh` is **boot init**, not SD script exec. |
| Samba | Binary `smbd` present offline; live `sambashare_enabled=0` |
| USB gadget / `diag_switch` | Bridges modem ports to USB serial (`ttyHSUSB0` / `ttyGS*`) — maintenance, not LAN shell |
| `authconsole` | Local password console only; lockout after wrong tries → reboot |
| Device `busybox tftp` / `wget` | Available after shell — **preferred pull from Mac** |

## Intended install sequence (approval required)

Wi‑Fi alone cannot create a shell on this SKU. WebUI config XML
(`/config/global`, `/config/webuicfg`) has **no** telnet/NV switch fields;
`TYPE_CPE_TELNET_SWITCH` is only written inside `diagd` after datalock.
Use **case-open UART** first (`.local/uart-bringup-b310s-925.md`), then pull
Nexa over the same Wi‑Fi.

1. Complete backup inventory; register matching live **21.333** `UPDATE.BIN` if
   any flash/recovery path will be used later (`--register-rollback`).
2. Open case + 3.3 V UART → `authconsole` (Channel C). Password must be
   **exactly 8 chars** (NV `0x22` SHA-256 datalock) — WebUI `admin` will not
   work. Do not guess. (LAN `diagd` telnet is not listening on this unit.)
3. On the Mac: `scripts/build-stage-tarball.sh`, then
   `python3 tools/nexa-tftp-serve.py --root prototypes/nexa-router-os/dist --port 6969`.
4. On device (one shot):  
   `sh scripts/nexa-fetch-install.sh <mac_ip> 6969 nexa-router-os-….tar.gz`  
   Prefer `NEXA_ROOT=/online/nexa`. Equivalent: TFTP pull + `nexa-post-shell.sh`.
   Host preflight: `python3 -B -m routerlab --device huawei-b310s-925-slt-21.333 \
   --nexa-preflight http://192.168.1.1/`.
   See `docs/gated-execution-approval-b310s-925.md`.
5. Optionally start `admin/nexa-admin.sh start` on LAN-only `8088`
   (static `admin/www` + CGI `/cgi-bin/status.cgi`).
6. Add VPN: prefer stock `xl2tpd` (`scripts/nexa-vpn-l2tp.sh`) / WEBUI when enabled;
   for V2Ray, set `NEXA_ROOT=/online/nexa` and
   `NEXA_V2RAY_BIN=/path/to/arm-v2ray` then `scripts/nexa-v2ray.sh prepare`
   (refuses to copy when free space < 12 MiB; never downloads).

## RF / multi-SIM (hardware, not lock)

| Source | Claim |
| --- | --- |
| Public listings (Data Plans LK etc.) | B310s-925 CPE bands **B38 / B40** (TDD) |
| Offline WEBUI `operatorlist.xml` | Only PLMN **41312** (SLT) |
| Offline `setOnly4g.xml` | **B310s-925 = 1** (LTE-only SKU flag) |
| Live unit | `SimLockEnable=1`; no serving band / RSRP yet |

Expect **TDD fixed-wireless** SIMs after unlock (SLT / Dialog HBB / LankaBell-class).
Arbitrary FDD phone SIMs (e.g. Mobitel 413-01) are a poor RF match even if unlocked.

## Non-goals for this seed

- No NV writes, SIM unlock attempts, or firmware splice from these scripts
- No signature bypass
- No automatic start on boot until supervised integration with `syswatch` is designed
