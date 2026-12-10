# Working in Nexa Router Lab

Nexa Router Lab is a multi-vendor router research, diagnostics, firmware modification and custom embedded software platform. Current primary direction: **live SIM-lock / operator feasibility and non-destructive host-side management** of the physical Huawei B310s-925 (21.333 / WL1B310CM01), with secondary ZLT support. Do not expand dashboards, firmware-acquisition searches, or unlock/flash tooling. Never submit unlock codes or consume SimLock remain attempts without explicit approval.

Read the current implementation and evidence before changing behavior. Use the codebase knowledge graph for discovery when available and index the repository first if needed. Verify conclusions against the source files.

## Architecture

- Keep live host-side management in `routerlab/live.py` and diagnostics in `routerlab/diagnostics.py`.
- Keep shared offline analysis in `routerlab/` modules (`core.py`, `cpio.py`, `analyze.py`, `webui.py`, `package.py`, `extend.py`).
- Keep format-specific logic in `routerlab/platforms/` and model/carrier rules in `routerlab/devices/`.
- Register each device behind an explicit device ID. Reject unrecorded samples by size and SHA-256.
- Record source, hardware revision, verification limits and recovery notes with every supported sample.
- Prefer device adapters over new abstractions. Add a platform parser only when multiple devices share a format.

## Offline workflow

Useful commands from the repository root (Python 3.11+):

```sh
python3 -B -m routerlab --device huawei-b310s-925-slt /absolute/path/to/sample
python3 -B -m routerlab --device huawei-b310s-925-slt --extract RUN /absolute/path/to/update.BIN
python3 -B -m routerlab --device huawei-b310s-925-slt --analyze RUN
python3 -B -m routerlab --device huawei-b310s-925-slt --validate RUN
python3 -B -m routerlab --device huawei-b310s-925-slt --validate-image /absolute/path/to/update.BIN
python3 -B -m routerlab --device huawei-b310s-925-slt --reconstruct-image /absolute/path/to/out.BIN /absolute/path/to/update.BIN
python3 -B -m routerlab --device huawei-b310s-925-slt --rematerialize RUN
python3 -B -m routerlab --device huawei-b310s-925-slt --webui-inventory RUN
python3 -B -m routerlab --device huawei-b310s-925-slt --webui-preview RUN
python3 -B -m routerlab --device huawei-b310s-925-slt --extension-report RUN
python3 -B -m routerlab --device huawei-b310s-925-slt --customization-map RUN
python3 -B -m routerlab --device huawei-b310s-925-slt --trust-report RUN [/absolute/path/to/update.BIN]
python3 -B -m routerlab --device huawei-b310s-925-slt --experiment NAME --from-run RUN --seed-overlay prototypes/nexa-webui-overlay
python3 -B -m routerlab --device huawei-b310s-925-slt --experiment-apply NAME
python3 -B -m routerlab --device huawei-b310s-925-slt --experiment-preview NAME
python3 -B -m routerlab --device huawei-b310s-925-slt --deployment-readiness NAME
python3 -B -m routerlab --device huawei-b310s-925-slt --webui-splice NAME /absolute/path/to/update.BIN
python3 -B -m routerlab --device huawei-b310s-925-slt-21.333 --discover-router
python3 -B -m routerlab --device huawei-b310s-925-slt-21.333 --live-report http://192.168.1.1/ --prompt-credentials
python3 -B -m routerlab --device huawei-b310s-925-slt-21.333 --diagnose http://192.168.1.1/ --prompt-credentials
python3 -B -m routerlab --device huawei-b310s-925-slt-21.333 --backup-inventory http://192.168.1.1/ --prompt-credentials
python3 -B -m routerlab --device huawei-b310s-925-slt-21.333 --rollback-readiness
python3 -B -m routerlab --device huawei-b310s-925-slt-21.333 \
  --register-rollback /absolute/path/to/B310s-925_UPDATE_21.333.01.32.1226.BIN
python3 -B -m routerlab --device huawei-b310s-925-slt-21.333 --on-device-capabilities
python3 -B -m routerlab --device huawei-b310s-925-slt-21.333 \
  --nexa-preflight http://192.168.1.1/
python3 -B -m routerlab --device huawei-b310s-925-slt-21.333 \
  --carrier-unlock-checklist http://192.168.1.1/ --prompt-credentials
python3 tools/nexa-tftp-serve.py --root prototypes/nexa-router-os/dist --port 6969
python3 tools/nexa-watch-shell.py --url http://192.168.1.1/ --once
python3 tools/nexa-diagd-probe.py --host 192.168.1.1
python3 tools/nexa-watch-usb-serial.py --once
python3 tools/nexa-bringup.py
sh tools/nexa-channel-c-rehearsal.sh
sh tools/nexa-on-device-rehearsal.sh
python3 tools/nexa-sim-watch.py --url http://192.168.1.1/ --prompt-credentials
python3 -B -m routerlab --device huawei-b310s-925-slt /absolute/path/to/21.321/sample
python3 -B -m routerlab --device zlt-s50 --diagnose http://192.168.8.1/
python3 -B -m unittest discover -s tests -v
make -C prototypes/hello-nexa arm-check
make -C prototypes/nexa-router-os arm-check host-scripts-check
```

Gated on-device install requires explicit approval; see [docs/gated-execution-approval-b310s-925.md](docs/gated-execution-approval-b310s-925.md).

Device adapters live under `routerlab/devices/`. Live primary: `huawei-b310s-925-slt-21.333`. Offline historical sample: `huawei-b310s-925-slt` (21.321). Secondary CPE: `zlt-s50`. Prefer `--prompt-credentials` (TTY getpass) over pasting passwords into chat or shell history.

Balong per-partition bytes after the 98-byte `pheader` are CRC-16 checksum blocks (`blocksize` chunks), not signatures. Cryptographic signature blobs, when present, are embedded inside payloads and end with `0xffaaaffa`. Preserve them; do not invent signature bypass logic. Experimental overlays under `.local/experiments/` are always non-deployable.

## Safety boundaries

- Read firmware as data. Never modify the original firmware file.
- Never execute extracted proprietary binaries.
- Never flash the physical router, change live modem settings, or bypass signature verification without explicit approval.
- Do not generate a deployable modified firmware image until packaging, integrity checks and recovery are understood and approved.
- Keep proprietary firmware, extracted trees, credentials, private keys and generated reports out of Git. Use `.local/` for private working files.
- Commit only source, synthetic fixtures, prototypes and reviewed research summaries.
- Do not push or publish changes without approval.

## Verification

- Run relevant checks before claiming completion.
- Record what was actually verified, including host platform and sample digest when applicable.
- Distinguish verified facts, hypotheses and unverified runtime behavior in reports and docs.
