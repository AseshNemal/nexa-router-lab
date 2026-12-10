# Read-only backup / export research (B310s-925)

## What stock WebUI can and cannot back up

| Mechanism | Observed | Firmware image? | Notes |
| --- | --- | --- | --- |
| Offline copy of matching `UPDATE.BIN` | Required | **Yes** (vendor package) | Only authentic rollback artifact once hashed |
| `/api/device/information` | Live GET (auth) | No | Identity, versions, IMEI/IMSI fields |
| `/config/global/config.xml` | Live GET | No | UI/global settings snapshot |
| `/config/webuicfg/config.xml` | Live GET | No | WebUI feature flags / filter limits |
| `/api/pb/pb-export` | Needs auth; error without | No | Phonebook only |
| `/api/sms/backup-sim` | Needs auth; error without | No | SMS convenience backup, not firmware |
| `/api/device/restore-status` | GET returns OK | No | Status probe only |
| Full NAND / Nvdload dump via WebUI | **Not observed** | — | No stock export of modem NV image |

Lab command (read-only snapshots under `.local/backups/`):

```sh
python3 -B -m routerlab --device huawei-b310s-925-slt-21.333 \
  --backup-inventory http://192.168.1.1/ --prompt-credentials
```

This explicitly marks `not_a_firmware_image_backup: true`.

## Installation / recovery interfaces (supported paths researched)

| Path | Status |
| --- | --- |
| WebUI local update (full package) | Supported by stock UI; not exercised |
| WebUI online update APIs | Present; configuration often auth-gated |
| WEBUI-only independent package | Not observed as official |
| Emergency USB / download mode | Community-reported; unverified on this unit |
| Custom software via signed full container | Blocked: signature strategy + matching 21.333 package missing |

Do not flash, downgrade, or install experimental splices until the live-matching package is verified and recovery gates pass.

## Rollback trap (verified)

`.local/firmware-acquire/.../21.333.01.32.1226/` previously held a
`reconstructed-unmodified.BIN` whose SHA-256 matched the **21.321** sample
(`97efdeb1…`). That file is **not** a live-matching rollback image. See
`ROLLBACK-WARNING.txt` beside it. Keep only a hash-verified
`B310s-925_UPDATE_21.333.01.32.1226.BIN` as the rollback artifact for the physical unit.

```sh
python3 -B -m routerlab --device huawei-b310s-925-slt-21.333 --rollback-readiness
python3 -B -m routerlab --device huawei-b310s-925-slt-21.333 \
  --register-rollback /absolute/path/to/B310s-925_UPDATE_21.333.01.32.1226.BIN
```

Scans `.local/` for candidate BINs, flags the known 21.321 digest as a trap, and
reports `rollback_image_ready: false` until a real matching package is registered
via `--register-rollback` (Balong parse + version/product identity; never flashes).
