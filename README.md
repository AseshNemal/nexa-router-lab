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

See [firmware findings](docs/huawei-b310s-925-slt.md), [native tools and optional Lima fallback](docs/tools.md) and [architecture](docs/architecture.md).
