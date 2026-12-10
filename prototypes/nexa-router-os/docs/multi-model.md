# Multi-model support (Nexa Router OS seed)

| Device ID | Role | Nexa userspace seed |
| --- | --- | --- |
| `huawei-b310s-925-slt-21.333` | Live primary | **Yes** — this tree (`prototypes/nexa-router-os`) |
| `huawei-b310s-925-slt` | Offline 21.321 research sample | Same Balong seed; never flash onto live 21.333 |
| `zlt-s50` | Secondary live diagnostics | **No** — adapter only (`routerlab/devices/zlt_s50.py`) |

## ZLT S50 gate (before any port)

Do **not** reuse B310 `diagd` / UART / Balong TFTP assumptions. Required first:

1. Authenticated offline firmware sample (size + SHA-256)
2. Confirmed CPU/ABI and rootfs layout
3. Stock shell or signed install channel research
4. Separate gated-approval package

Until then, ZLT work stays host-side `--diagnose` / live CGI observation.
