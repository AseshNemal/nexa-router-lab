# SIM unlock feasibility & native execution (live B310s-925)

Evidence classes: **live authenticated read-only APIs**, **Mac USB enumeration**, **static firmware strings (21.321 APP/System)**, **OSS tool docs**, **public carrier/community claims**.  
Policy: no unlock-code submission, no remain-time consumption, no NV writes, no debug-mode switch, no flash.

Live probe artifact: `.local/live/huawei-b310s-925-slt-21.333/simlock-usb-probe.json`.

## 1. Actual SIM / operator compatibility (live)

| Observation | Value |
| --- | --- |
| Device | B310s-925 / WL1B310CM01 / 21.333.01.32.1226 |
| SimLockEnable | `1` (remain **10**) |
| simlockStatus (monitoring) | `1` |
| SimState | `257` (SIM present/ready class) |
| IMSI MCC/MNC | **413 / 01** → **Mobitel** (not SLT); reconfirmed authenticated |
| workmode | `NO SERVICE` |
| ConnectionStatus | `902` disconnected |
| PLMN / signal / band metrics | empty |
| mobile dataswitch | `1` (on) |

**Finding:** The inserted SIM is a **Mobitel** subscriber identity inside an **SLT-locked** CPE. Failure to attach is explained first by **carrier SIM lock**, not by “no SIM”. RF incompatibility with Mobitel FDD cannot be measured yet because the lock prevents usable registration/cell metrics.

### Multi-SIM hardware matrix (evidence classes)

| SIM class | Expectation after legitimate unlock | Evidence |
| --- | --- | --- |
| SLT fixed-wireless / SLT-authorized CPE SIM | **Best match** | Stock operatorlist **41312**; carrier SKU |
| Dialog HBB / LankaBell-class TDD | **Plausible** | Community + TDD B38/B40 public listings |
| Mobitel / Dialog / Hutch **phone** FDD SIMs | **Poor RF match** | CPE bands listed as **B38/B40 TDD**, not phone FDD B1/B3/B5/B8 |
| Live Mobitel 413-01 (current) | **Blocked by lock first** | SimLockEnable=1; no cell metrics yet |

Public listings (e.g. Data Plans LK): B310s-925 **B38, B40**. Offline WEBUI `setOnly4g.xml` marks **B310s-925=1**. Live serving band still unproven.

## 2. Stock SIM-lock mechanism

| Layer | Evidence |
| --- | --- |
| WebUI read | `GET /api/pin/simlock` → enable + remain times |
| WebUI write (not called) | `POST /api/pin/verify-simlock` + `simlockrequired.html` |
| Modem AT (in APP.bin strings) | `AT^SIMLOCK?`, `AT^SIMLOCK=0,%s`, `AT_ActiveSimlock` / `AT_DeactiveSimlock` |

Wrong WebUI codes are expected to decrement remain times (vendor behavior; not re-tested). Remain is still **10** — lab has not consumed attempts.

### Authorized procedures (only)

1. **SLT / SLTMobitel support** — hotline **1212** / `1212@slt.com.lk`; request unlock eligibility for **this IMEI** on the billed account; enter only a carrier-issued code in stock UI.
2. **Use an SLT-provisioned SIM** intended for this CPE (tests lock vs RF without unlocking).
3. Manufacturer path only if Huawei/SLT documents one for this SKU.

#### 1212 call sheet (operator)

Use `--carrier-unlock-checklist` (with `--prompt-credentials`) to print the
IMEI once on the TTY. Then tell SLT:

- Device: Huawei **B310s-925** / hardware **WL1B310CM01**
- Software: **21.333.01.32.1226**
- Account: (billed SLT account that owns the CPE)
- Request: official unlock eligibility / unlock code for this IMEI
- After a code arrives: enter it **only** in the stock WebUI SIM-lock page
- Do **not** try third-party codes (remain times currently **10**)
- After unlock, test with a **TDD fixed-wireless** SIM (B38/B40), not a random phone SIM

### Out of policy / high risk

- Third-party unlock firmware / paid codes / NV patches (`AT^NVWREX…` guides)
- Boot-shot USB loader unlocks (IMEI wipe / brick reports for B310s-925)
- Guessing codes against `/api/pin/verify-simlock`

## 3. Physical interfaces (this WL1B310CM01 unit)

| Check | Result |
| --- | --- |
| External USB **data** port | **None** on this closed CPE — do not assume a Mac↔router USB cable |
| Wi‑Fi / Ethernet WebUI `/api` | Available; **no** native app/shell install |
| LAN SSH/telnet/ADB / TCP 8023 | Closed on stock 21.333 |
| `/api/device/usb-tethering*` / `fastbootswitch` | `100002` unsupported |
| Case-open UART (`ttyAMA0`/`ttyHSL1` → `authconsole`) | **Supported path for shell** — see `.local/uart-bringup-b310s-925.md` |
| Internal USB gadget (`ttyHSUSB0` / `ttyGS*`) | Firmware-present; needs case-open pads / solder — not exterior |

**Practical implication:** Day-to-day management is Wi‑Fi WebUI only. Putting Nexa **on-device** needs case-open UART (then TFTP over the same Wi‑Fi), or a signed Balong flash path — not a software-only LAN install.

## 4. Open-source Balong tools (reuse, do not run destructively)

| Tool | Role | Fit here |
| --- | --- | --- |
| [forth32/balongflash](https://github.com/forth32/balongflash) | Parse/flash Balong UPDATE.BIN in download mode | Already referenced for **offline `-m` map**; live flash blocked |
| [forth32/balong-usbdload](https://github.com/forth32/balong-usbdload) | Emergency USB loader | Brick risk; B310s-925 brick reports exist; **do not use** without recovery plan |
| balong-toolkit docs | Debug-mode CGI + AT shell recipes | Requires mode switch / NV writes — **out of policy** |
| Salamek/huawei-lte-api | Host-side `/api` client | Aligns with current non-destructive host management |

## 5. Maintenance / recovery (stock vs community)

| Path | Status |
| --- | --- |
| WebUI local update | Supported by stock UI (`localupdate_enabled=1`); needs matching signed package |
| Config/identity backup | Supported (XML + device APIs); not a firmware dump |
| Factory restore | Destructive; not invoked |
| Multicast / USB loader / boot pins | Community-only; unverified; brick risk |

## 6. Native custom software without full firmware replace?

| Approach | Feasible on **this stock unit**? |
| --- | --- |
| Install APK/opkg/custom binary via WebUI | **No** stock app channel (`installsoftware` is PC Assistant only) |
| WEBUI-only package install | **No** official path |
| Shell (telnet/ssh/adb) on LAN | **No** (ports 22/23/5555 closed; **8023 closed**) |
| `diagd` → `busybox telnetd -p 8023 -l sh` | **Present in 21.321 APP**: 8-char **modem datalock** via `AT_SetDatalock*`, max 3 tries, then NV telnet switch + telnetd — **not enabled; not invoked**. Live unit matches short syswatch list (no `diagd`). Separately, `npdaemon` ebtables **DROP**s UDP/1280 on `wl0*` — Wi‑Fi cannot reach diagd even if started |
| `diagd` UDP control plane | HDLC-framed UDP server; Thumb bind site writes halfword `5` to `sin_port` (likely effective port **1280**); live LAN probes to 5/1280/common diag ports: **no response** |
| USB gadget / `diag_switch` / `port_bridge` | Maintenance path; not exposed on stock LAN management |
| Stock VPN feature | WEBUI + **`xl2tpd`/`pppc`** present offline; live `vpn_enabled=0`; `/api/vpn/*` unsupported; **no V2Ray** in image |
| Host-side Nexa over `/api` | **Yes** — practical, non-destructive |
| Modified System/APP inside full Balong package | Classic path; needs matching **21.333** image + flash + signatures — **blocked** for live deploy |

**Conclusion:** On stock 21.333 SLT firmware, **independent on-device native app execution is not available**. The least-invasive *candidate* for future approved native execution is the dormant **diagd telnetd:8023** path (still requires an explicit device-mode change). Full Nexa Router OS still needs either that gated shell or a signed Balong package with recovery.

## Feasibility summary

| Goal | Feasibility | Limitation |
| --- | --- | --- |
| Official unlock | **Plausible** via SLT 1212 for this IMEI | SLT does not publish a public unlock policy; code not obtained here |
| Use Mobitel phone SIM as-is | **Blocked** by SimLockEnable=1 | Operator mismatch (413-01 vs SLT lock) |
| Multi-operator after unlock | **Likely TDD-only** | Public listings: CPE bands **B38/B40**; offline WEBUI `operatorlist.xml` only **41312 SLT**; community: TDD FW SIMs (SLT / Dialog HBB / LankaBell-class), not arbitrary FDD phone SIMs; paid shops report post-unlock signal loss |
| Unofficial unlock firmware / NV scripts | **Out of policy** | Brick and IMEI-wipe reports; remain-time risk |
| USB Balong diagnostics now | **Not available** without hardware USB mode | No PCUI on Mac |
| On-device custom software | **Not over Wi‑Fi alone** | Needs case-open UART shell (then TFTP) or signed package; WebUI config restore cannot set telnet NV |
| WebUI config → shell | **No** | Captured config XML has no telnet/diagd fields; NV write is diagd-only |
| UART `authconsole` | **Needs 8-char DATALOCK** | NV `0x22` + SHA-256; not WebUI password; live `/api/device/datalock` = 100002 |
| Community datalock calculators | **Out of policy** | Same class as provider-restricted bypass; skip |
| Stock VPN / V2Ray | VPN UI present but **disabled/unsupported** live; V2Ray not in stock image | Needs shell + space under `/online` |
| Host-side control | **Available** | Non-destructive `/api` management |

## Practical next actions (ordered)

1. **Insert a known SLT (or SLT-authorized) SIM** and re-run `--live-report` — separates lock from RF with zero unlock attempts.
2. If multi-operator use is required: run
   `--carrier-unlock-checklist http://192.168.1.1/ --prompt-credentials`
   then **contact SLT 1212** with the printed IMEI; enter a carrier-issued code only via stock UI.
3. For on-device Nexa: open case + 3.3 V UART per `.local/uart-bringup-b310s-925.md`, then
   `scripts/nexa-fetch-install.sh` over Wi‑Fi TFTP (Channel C approval first).
4. Register a real **21.333** `UPDATE.BIN` for rollback before any flash path
   (`--register-rollback`); never flash the 21.321 research sample.
5. Do **not** expand unlock/flash tooling; do not consume SimLock remain times.
