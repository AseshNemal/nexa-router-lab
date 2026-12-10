# Firmware acquisition: B310s-925 21.333.01.32.1226

Live unit identity (authenticated diagnostics):

| Field | Value |
| --- | --- |
| Model | B310s-925 |
| Hardware | WL1B310CM01 |
| Firmware | 21.333.01.32.1226 |
| WebUI | 17.100.09.00.03 |

Device adapter: `huawei-b310s-925-slt-21.333` (separate from offline `huawei-b310s-925-slt` / 21.321.03.01.1226).

## Acquisition module

```sh
python3 -B -m routerlab --device huawei-b310s-925-slt-21.333 --acquire-firmware
python3 -B -m routerlab --device huawei-b310s-925-slt-21.333 --acquire-firmware \
  --router-url http://192.168.1.1/ --prompt-credentials
python3 -B -m routerlab --device huawei-b310s-925-slt-21.333 \
  --acquire-from /absolute/path/to/free-download.bin
```

Reports land under `.local/firmware-acquire/`. Paid unlock shops are refused. `check-new-version` / ack / upload are never called.

## Authenticated management API (new evidence)

Admin login succeeded. Read-only online-update GETs:

| Endpoint | Result |
| --- | --- |
| `/api/online-update/configuration` | `autoUpdateInterval=1`, `server_force_enable=1` — **no package URL** |
| `/api/online-update/status` | `CurrentComponentStatus=13`, `TotalComponents=0`, `DownloadProgress=0` |
| `/api/monitoring/check-notifications` | `OnlineUpdateStatus=13` |
| `/api/online-update/url-list` | error `100001` (`ERROR_UNKNOWN`) |
| `/api/online-update/autoupdate-config` | `auto_update=0`, `ui_download=0` |
| `/api/global/module-switch` | `ota_enabled=0` |

Stock `update.js` maps **13 → `UPDATE_STATUS_QUERYING_FAILED`**. `url-list` is only populated after a successful `check-new-version` (POST), which lab policy forbids. Static CWMP `UpdateURL` default in extracted WEBUI is empty. **No supported read-only firmware export** of the installed `UPDATE.BIN`.

Full capture: `.local/firmware-acquire/.../authenticated-update-metadata.json`.
Reconfirmed 2026-12-06: `.local/live/huawei-b310s-925-slt-21.333/online-update-readonly.json`
(same: no URL without forbidden `check-new-version`; local Downloads still only 21.321).

## Free / OSS channels (non-repeated dead probes)

Already exhausted without a reachable 21.333 object: hicloud TDS G246/v83621, ValdikSS manifest, 3ginfo.ru free SLT page (21.321 only).

Additional tooling reviewed (acquisition-relevant, not re-probed):

| Tool | Role vs this unit |
| --- | --- |
| Salamek/huawei-lte-api | Same OnlineUpdate surface we probed; cannot invent URLs without check |
| pearlxcore/Huawei-WEBUI-Mod | Needs a local BIN to extract WEBUI |
| Huawei-LTE-routers-mods kitchen | Ports mods onto an unpacked original tree — still needs that tree |
| balongflash / qhuaweiflash | Offline split/repack only |

Community free mirrors (4pda registration, etc.) remain possible later via `--acquire-from`; no verified free direct URL for `21.333.01.32.1226` is known.

## Verdict

Exact installed firmware **cannot** be acquired through supported free/official/read-only methods available today. Do not register `SAMPLES` for 21.333 yet.

## Alternative development paths (no complete 21.333 image)

| Path | Needs 21.333 BIN? | Notes |
| --- | --- | --- |
| Live Phase 6 diagnostics / dashboard / backup inventory on the physical unit | No | Available now |
| Offline WEBUI overlays, CPIO, splice dry-run, CRC packaging on verified **21.321** sample | No | Keep as historical reference; **do not flash onto live 21.333** |
| Host-side Nexa software using stock Huawei `/api` | No | Custom UX without router firmware rewrite |
| Live vs 21.321 API/config surface diff | No | Static+live comparison without package |
| Import free community package later + verify | Yes | Only path to register offline 21.333 sample |
| Deployable modified firmware for live unit | Yes | Also blocked on signature/recovery gates |

## Version-diff status

Binary/partition diff remains blocked until a verified 21.333 package exists. Known live-vs-offline deltas: firmware `21.333.01.32.1226` vs `21.321.03.01.1226`; hardware `WL1B310CM01` vs `WL1B310CM`; WebUI live `17.100.09.00.03`.
