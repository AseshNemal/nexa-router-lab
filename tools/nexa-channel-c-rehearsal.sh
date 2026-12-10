#!/bin/sh
# Host-only rehearsal of the post-UART Nexa install path (no router writes).
# Verifies stage tarball, dry-run install, optional V2Ray stage from .local.

set -eu
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

echo "nexa-channel-c-rehearsal: building stage" >&2
make -C prototypes/nexa-router-os host-scripts-check

echo "nexa-channel-c-rehearsal: install dry-run" >&2
make -C prototypes/nexa-router-os install-dry-run

DRY_BASE="$ROOT/.local/nexa-install-dry-run"
DRY="$DRY_BASE/install-root"
V2RAY_SRC="$ROOT/.local/v2ray-arm32/v2ray"
if [ -f "$V2RAY_SRC" ] && [ -d "$DRY" ] && [ -x "$DRY_BASE/bin/busybox" ]; then
	echo "nexa-channel-c-rehearsal: staging V2Ray into dry-run root" >&2
	# Use the dry-run fake busybox (df/cp) so host rehearsal matches on-device scripts.
	export PATH="$DRY_BASE/bin:$PATH"
	NEXA_ROOT="$DRY" NEXA_V2RAY_BIN="$V2RAY_SRC" NEXA_V2RAY_MIN_FREE_KIB=1 \
		"$DRY_BASE/bin/busybox" sh "$DRY/scripts/nexa-v2ray.sh" prepare
	NEXA_ROOT="$DRY" "$DRY_BASE/bin/busybox" sh "$DRY/scripts/nexa-v2ray.sh" status
	NEXA_ROOT="$DRY" "$DRY_BASE/bin/busybox" sh "$DRY/scripts/nexa-apn-prepare.sh" status || true
	NEXA_ROOT="$DRY" "$DRY_BASE/bin/busybox" sh "$DRY/scripts/nexa-backup-on-device.sh" || true
	test -f "$DRY/v2ray/v2ray" || {
		echo "nexa-channel-c-rehearsal: V2Ray binary missing after prepare" >&2
		exit 1
	}
fi

echo "nexa-channel-c-rehearsal: unit tests" >&2
python3 -B -m unittest tests.test_authconsole_proto tests.test_diagd_proto -v

echo "nexa-channel-c-rehearsal: bringup snapshot (no LAN scan)" >&2
python3 tools/nexa-bringup.py >/dev/null

# Ensure Channel C serve root has bootstrap + latest stage symlink.
python3 - <<'PY'
from pathlib import Path
import sys
sys.path.insert(0, "tools")
# Use bringup sync by invoking ensure path
from importlib.util import spec_from_loader, module_from_spec
# simpler: just run bringup once more was above; check files exist
root = Path(".local/tftp-channel-c")
need = ["nexa-channel-c-bootstrap.sh", "nexa-router-os-latest.tar.gz"]
missing = [n for n in need if not (root / n).exists()]
if missing:
    raise SystemExit(f"channel-c root missing: {missing}")
print(f"nexa-channel-c-rehearsal: serve root ok ({root})", flush=True)
PY

cat <<'EOF'
REHEARSAL:PASS (host-only)
Still required for on-device:
  1. Official 8-char DATALOCK (send .local/slt-1212-email-filled.txt yourself)
  2. Channel C approval + case-open 3.3V UART
  3. python3 tools/nexa-bringup.py --serve-http  then paste the short UART block
EOF
