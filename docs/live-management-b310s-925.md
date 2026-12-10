# Live host-side management (B310s-925 21.333)

Primary lab direction: manage and diagnose the **physical** SLT Huawei B310s-925 without acquiring/flashing `21.333` firmware.

```sh
python3 -B -m routerlab --device huawei-b310s-925-slt-21.333 \
  --live-report http://192.168.1.1/ --prompt-credentials
```

Outputs under `.local/live/huawei-b310s-925-slt-21.333/` (`live-report.json`, `connectivity.json`, `api-inventory.json`).

## Connectivity findings (authenticated, no unlock)

| Field | Live value |
| --- | --- |
| Firmware | 21.333.01.32.1226 / WL1B310CM01 |
| SimLockEnable | `1` (remain 10) |
| SimState | `257` (SIM present/ready class) |
| ConnectionStatus | `902` disconnected |
| PLMN / operator | empty |
| LTE cell metrics (RSRP/PCI/band) | empty |
| NetworkMode | `03` |
| LTEBand mask | `7FFFFFFFFFFFFFFF` (software “All bands” selection — **not** RF hardware proof; CPE public listings remain B38/B40 TDD) |
| mobile dataswitch | `1` (on) |

**Assessment:** Carrier lock is confirmed. Inserted SIM IMSI maps to **Mobitel (413-01)** on an SLT-locked CPE — operator mismatch. Radio incompatibility with Mobitel is **not separately proven** (no cell metrics while locked). See [simlock-slt-b310s-925.md](simlock-slt-b310s-925.md).

## API inventory

115 paths probed from WebUI authority seed + connectivity endpoints: **66 supported**, 34 unsupported (`100001`/`100002`), remainder auth/error variants. Mutating paths (`verify-simlock`, `check-new-version`, `device/control`, upload) were not called.

## Shell / custom apps / backup

| Capability | Stock result |
| --- | --- |
| SSH / telnet / ADB | Ports closed |
| Independent embedded app install | Not available |
| Config/identity backup | Supported (XML + `/api/device/information`) |
| Firmware/NAND export | Not available |
| Rollback | Offline matching `UPDATE.BIN` required |

Custom embedded software on-device still implies a full Balong package path (blocked without 21.333 image + signatures). Practical path: **host-side** management over stock `/api`.

## Retained

- Offline `huawei-b310s-925-slt` (21.321) analysis/reconstruction tools
- `zlt-s50` adapter
