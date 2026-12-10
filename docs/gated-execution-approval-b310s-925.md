# Gated on-device execution — approval package (B310s-925)

This is the concrete plan for running **Nexa Router OS** on the physical
SLT Huawei B310s-925. Nothing in this document authorizes action by itself.
Lab policy still requires **explicit operator approval** before any step that
changes device mode, NV, SIM-lock state, or flash contents.

## Current verified state

| Item | Value |
| --- | --- |
| Live firmware | 21.333.01.32.1226 / WL1B310CM01 |
| SIM lock | Enabled; remain times **10** (unchanged) |
| WAN | Disconnected (`ConnectionStatus=902`); no PLMN |
| Shell ports | 22/23/5555/8023 closed |
| Rollback image | **Not ready** (`--rollback-readiness` flags 21.321 traps only) |
| Nexa package | Stage tarball under `prototypes/nexa-router-os/dist/` (includes choose-root + V2Ray helpers) |
| Live shell re-probe (this lab) | TCP 22/23/5555/8023/8088/1280 **closed**; 80/443 open (`192.168.1.1`, 21.333.01.32.1226) |

## Goal dependency order

1. **Carrier / SIM** — SLT-authorized SIM *or* SLT-issued unlock code via stock UI  
   (`--carrier-unlock-checklist` helps gather IMEI; never guesses codes).
2. **Rollback artifact** — hash-verified matching `21.333` `UPDATE.BIN` offline.
3. **Execution channel** (choose one; all need approval):
   - **A. Prefer:** `diagd` cversion unlock → NV telnet switch → `telnetd :8023`  
     (8-char **modem datalock** via `AT_SetDatalock*`; max 3 failures).  
     **Caveat:** `syswatch` only starts `diagd` on its long APP list; NV14==0 or
     NV15==1 selects a short list **without** `diagd`. Live LAN UDP/1280 is
     silent (HTTP still up) — Channel A may be unavailable until `diagd` runs.
   - **B. Heavier:** signed full Balong package / USB download mode (case open,
     boot test points, often soldered USB). Community brick reports after loading
     stock `usbloader.bin` (erases NV); only consider patched **usblsafe**-class
     loaders with a full recovery plan — **not prepared in this lab yet**.
   - **C. Hardware UART (preferred here — no external USB data port):** open
     case + 3.3 V USB‑UART; try **115200 8N1** (`console=ttyAMA0,115200`);
     `authconsole` requires an **exactly 8-character** datalock (NV item
     `0x22` + SHA-256) — **not** the WebUI `admin` password. Wrong tries →
     reboot. Maint node `/dev/ttyHSL1` also in firmware. Runbook:
     `.local/uart-bringup-b310s-925.md`. Internal USB/PCUI is case-open /
     soldered only. Pinout on this board **unverified**.
   - **Note:** WEBUI `switchDebugMode` / `switchProjectMode` pages are **not**
     present on this 21.333 build (`special_debug_page` disabled).
4. **Multi-SIM expectation:** public listings for this CPE are **TDD B38/B40**;
   stock `operatorlist.xml` only **41312 SLT**. Prefer SLT / Dialog HBB /
   LankaBell-class TDD SIMs after unlock — not arbitrary FDD phone SIMs
   (e.g. Mobitel 413-01 may still show no service).
5. **Install Nexa** — Mac stages tarball; device pulls with `tftp`/`wget` into
   `/data/nexa` or `/online/nexa` (userdata only ~10 MiB).
6. **Verify** — `scripts/nexa-bootstrap.sh` (runs `nexa-verify-on-device.sh`),
   then `nexa-status.sh` / optional admin `:8088`.
7. **Networking** — stock `xl2tpd` (`nexa-vpn-l2tp.sh`) + optional
   `nexa-net-custom.sh` NAT skeleton; V2Ray only if space allows.

## Approval checklist (operator initials)

- [ ] I confirm this is my lab B310s-925 and I accept brick/unlock-attempt risk.
- [ ] Matching `21.333` rollback image is offline and hash-verified (or I accept
      proceeding without it — **not recommended**).
- [ ] Config/identity backup via `--backup-inventory` is stored under `.local/`.
- [ ] I approve **only** the checked channel below:
  - [ ] A: investigate/enable `diagd` telnet shell (NV write + datalock password)
  - [ ] B: flash/download-mode work with named package _________________
  - [ ] C: UART / USB-serial console investigation (case/USB access)
  - [ ] Neither yet — continue non-destructive research only
- [ ] I will not paste unlock/datalock passwords into chat or Git.

## Lab commands after approval

```sh
# before any write
python3 -B -m routerlab --device huawei-b310s-925-slt-21.333 --rollback-readiness
# if you have a free matching 21.333 UPDATE.BIN:
# python3 -B -m routerlab --device huawei-b310s-925-slt-21.333 \
#   --register-rollback /absolute/path/to/B310s-925_UPDATE_21.333.01.32.1226.BIN
python3 -B -m routerlab --device huawei-b310s-925-slt-21.333 \
  --backup-inventory http://192.168.1.1/ --prompt-credentials

# stage package on Mac (high-port TFTP; see tools/nexa-tftp-serve.py)
python3 tools/nexa-tftp-serve.py --root prototypes/nexa-router-os/dist --port 6969

# host preflight (read-only; never authorizes install)
python3 -B -m routerlab --device huawei-b310s-925-slt-21.333 \
  --nexa-preflight http://192.168.1.1/

# read-only diagd LAN probe (HDLC Authver/SN/status; never sends datalock password)
python3 tools/nexa-diagd-probe.py --host 192.168.1.1
python3 -B -m unittest tests.test_diagd_proto -v

# after approving channel A AND a probe reply exists:
# NEXA_APPROVE_DIAGD=1 python3 tools/nexa-diagd-probe.py --host 192.168.1.1 \
#   --i-approve-diagd-shell --attempt-cversion-unlock
# (sends cmd 0x47 flag=1, 8-char modem datalock at offset 11; max 3 fails)
python3 tools/nexa-watch-shell.py --url http://192.168.1.1/ --interval 5

# on device shell (only after approved execution channel exists)
# tftp -g -r nexa-router-os-….tar.gz -l /online/nexa.tgz <mac-ip> 6969
# cd /online && tar -xzf nexa.tgz && sh nexa/scripts/nexa-install.sh
```

## Explicit non-goals until approved

- No `/api/pin/verify-simlock` posts
- No NV writes, datalock attempts, or telnet enablement
- No flashing 21.321 onto this unit as “rollback”
