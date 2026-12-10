# Nexa Router Lab

A local workbench for router diagnostics, firmware research, and custom embedded software development. The first research target is the Huawei B310s-925 (SLT), firmware 21.321.03.01.1226, on Balong Hi6921.

## Inspect a sample

Use Python 3.11 or newer from the repository root. The command takes an explicit device ID and an exact recorded sample, and prints JSON to stdout. Accepted inputs are the supplied distribution archive, the online-update ZIP, and the standalone update image.

```sh
python3 -B -m routerlab --device huawei-b310s-925-slt "/absolute/path/to/sample"
```

Keep originals in Downloads or another directory outside Git. Store working copies, reports and Ghidra projects under the ignored `.local/` directory. The inspection command opens files for reading and has no router transport.

## Extract firmware on macOS

Run from the repository root with the recorded standalone BIN. Python 3.11 or newer is the only dependency.

```sh
python3 -B -m routerlab --device huawei-b310s-925-slt \
    --extract b310s-925-analysis "/absolute/path/to/update.BIN"
```

The command writes 11 exact stored partition payloads, the decompressed kernel, three CPIO trees and `architecture.json` to `.local/b310s-925-analysis/`. Use a new run name each time. The report includes partition offsets, sizes, SHA-256 hashes, formats, and evidence for each role. CPIO extraction writes only regular files without execute permissions and directories. Links and special entries are recorded as metadata.

## Offline analysis commands

```sh
python3 -B -m routerlab --device huawei-b310s-925-slt --analyze b310s-925-analysis
python3 -B -m routerlab --device huawei-b310s-925-slt --validate b310s-925-analysis
python3 -B -m routerlab --device huawei-b310s-925-slt --validate-image "/absolute/path/to/update.BIN"
python3 -B -m routerlab --device huawei-b310s-925-slt --rematerialize b310s-925-analysis
python3 -B -m routerlab --device huawei-b310s-925-slt --webui-inventory b310s-925-analysis
python3 -B -m routerlab --device huawei-b310s-925-slt --customization-map b310s-925-analysis
python3 -B -m routerlab --device huawei-b310s-925-slt --extension-report b310s-925-analysis
python3 -B -m routerlab --device huawei-b310s-925-slt --trust-report b310s-925-analysis "/absolute/path/to/update.BIN"
python3 -B -m routerlab --device huawei-b310s-925-slt --experiment nexa-webui --from-run b310s-925-analysis --seed-overlay prototypes/nexa-webui-overlay
python3 -B -m routerlab --device huawei-b310s-925-slt --experiment-apply nexa-webui
python3 -B -m routerlab --device huawei-b310s-925-slt --experiment-preview nexa-webui
python3 -B -m routerlab --device huawei-b310s-925-slt --deployment-readiness nexa-webui
python3 -B -m routerlab --device huawei-b310s-925-slt --webui-splice nexa-webui "/absolute/path/to/update.BIN"
python3 -B -m routerlab --device huawei-b310s-925-slt --discover-router
python3 -B -m routerlab --device huawei-b310s-925-slt --diagnose http://192.168.8.1/ --prompt-credentials
python3 -B -m routerlab --device zlt-s50 --diagnose http://192.168.8.1/
python3 -B -m unittest discover -s tests -v
make -C prototypes/hello-nexa arm-check
make -C prototypes/nexa-router-os arm-check host-scripts-check
```

Device adapters: live primary `huawei-b310s-925-slt-21.333`, offline historical `huawei-b310s-925-slt` (21.321), secondary `zlt-s50`. On-device userspace seed: `prototypes/nexa-router-os` (not installed until an approved execution channel exists). `--webui-preview` / `--experiment-preview` serve local dashboards. When `.local/diagnostics-readonly.json` exists from `--diagnose`, preview exposes real read-only capture data at `/api/nexa/diagnostics` and labels mock vs real in the Nexa page. Prefer `--prompt-credentials` (TTY getpass) over chat/shell-history passwords. `--diagnose` / `--backup-inventory` never write router settings. `--webui-splice` builds a NON-DEPLOYABLE experimental container dry-run. See [Phase 6](docs/phase6-hardware-diagnostics.md), [21.333 acquisition](docs/firmware-21.333-acquisition.md), [SIM-lock](docs/simlock-slt-b310s-925.md), [backup/export](docs/backup-export-b310s-925.md), [recovery](docs/recovery-b310s-925.md).

See [firmware findings](docs/huawei-b310s-925-slt.md), [native tools and optional Lima fallback](docs/tools.md) and [architecture](docs/architecture.md).
