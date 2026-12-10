# Nexa Router OS (userspace seed)

On-device custom software for the Huawei B310s-925 Balong Hi6921, built to reuse
stock `busybox`, `xl2tpd`, and Linux networking rather than replacing the full
firmware on day one.

## Customize your build

Edit `etc/nexa.conf` to give your build a name, version, and welcome message.
Set `snapshot=off` to skip the system snapshot at startup. Use one `key=value`
per line. The profile is read as text, so values need no quotes or shell syntax.

From the repository root, run:

```sh
make -C prototypes/nexa-router-os preview
```

The preview runs the same `nexa-startup.sh` used by the router bootstrap. It
prints your welcome message, the generated identity, and the snapshot result.
It uses a temporary directory and reports the computer running the preview.
To try a separate profile, pass `PROFILE=/absolute/path/to/nexa.conf`.

To package your edits after previewing, run:

```sh
sh prototypes/nexa-router-os/scripts/build-stage-tarball.sh
```

The archive contains the Nexa userspace, profile, and ARM32 probe when built.
Installation requires a supported execution channel on the router. On first
install, Nexa seeds its profile under the chosen root, typically
`/data/nexa/etc/nexa.conf`. Later installs keep that copy so you can maintain
your own settings. The Huawei kernel and BusyBox provide the runtime that would
load Nexa's startup script.

## Contents

| Path | Role |
| --- | --- |
| `etc/nexa.conf` | Editable name, version, welcome message, and snapshot setting |
| `scripts/nexa-startup.sh` | Shared macOS preview and router userspace initialization |
| `nexa_probe_freestanding.c` | Static ARM32 identity probe (offline ABI check) |
| `scripts/nexa-install.sh` | Single on-device entry: copy → bootstrap → verify |
| `scripts/nexa-bootstrap.sh` | Creates `/data/nexa` tree, snapshot, runs verify |
| `scripts/nexa-status.sh` | Read-only capability dump |
| `scripts/nexa-verify-on-device.sh` | PASS/FAIL proof of probe/admin/VPN surfaces |
| `scripts/nexa-vpn-l2tp.sh` | Stock `xl2tpd` / `pppc` helper |
| `scripts/nexa-v2ray.sh` | Optional V2Ray/Xray stage (space-gated; no download) |
| `scripts/nexa-choose-root.sh` | Pick `/data/nexa` vs `/online/nexa` by free space |
| `scripts/nexa-net-custom.sh` | iptables NAT skeleton (example only) |
| `scripts/nexa-net-verify.sh` | PASS/FAIL LAN/VPN helper networking proof |
| `scripts/nexa-persist.sh` | Userspace boot-hook sketch (no syswatch edits) |
| `scripts/nexa-post-shell.sh` | Single post-shell entry (optional `STAGE_TGZ=`) |
| `scripts/nexa-fetch-install.sh` | On-device TFTP pull + install (after first tree) |
| `scripts/nexa-sim-snapshot.sh` | Read-only SIM/RF clues (no unlock) |
| `scripts/nexa-backup-on-device.sh` | On-device identity/config snapshot after shell |
| `scripts/build-stage-tarball.sh` | Stageable `dist/*.tar.gz` for TFTP pull |
| `docs/multi-model.md` | B310 primary vs ZLT secondary gates |
| `admin/nexa-admin.sh` | Optional LAN-only busybox `httpd` status page |
| `admin/www/cgi-bin/status.cgi` | Live status CGI for busybox httpd |

First UART install paste (host): `python3 tools/nexa-uart-paste.py --mac-ip …`  
Runbook: `.local/uart-bringup-b310s-925.md` (Wi‑Fi alone cannot create a shell).

## Host checks (macOS)

```sh
make -C prototypes/nexa-router-os arm-check
make -C prototypes/nexa-router-os host-scripts-check
make -C prototypes/nexa-router-os install-dry-run   # fake busybox install under .local/
python3 -B -m routerlab --device huawei-b310s-925-slt-21.333 \
  --nexa-preflight http://192.168.1.1/
# Optional: emulate freestanding probe syscalls (requires `pip install unicorn`)
python3 tools/run-arm32-freestanding.py prototypes/nexa-router-os/bin/nexa-probe-arm32
```

## Install gate

Nothing here is copied to the physical router until:

1. A legitimate unlock / operator path is resolved as needed.
2. Config backup + matching rollback image exist.
3. An execution channel is available (case-open UART `authconsole`, approved
   `diagd` shell if it ever listens, or signed package).
4. You give explicit approval for the on-device change.

See `docs/on-device-path.md`.
