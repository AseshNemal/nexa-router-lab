#!/system/bin/busybox sh
# Run on the B310s-925 only after an authorized shell exists.
# Assumes the stage tree is already extracted beside this script
# (or set STAGE_TGZ to a local tarball path).
# Does not touch NV, SIM-lock, or firmware partitions.

set -eu

SCRIPT_DIR="$(dirname "$0")"
STAGE_ROOT="$(dirname "$SCRIPT_DIR")"
if command -v busybox >/dev/null 2>&1; then
	SCRIPT_DIR="$(busybox sh -c "cd \"$SCRIPT_DIR\" && pwd")"
	STAGE_ROOT="$(busybox sh -c "cd \"$STAGE_ROOT\" && pwd")"
fi

if [ -n "${STAGE_TGZ:-}" ] && [ -f "$STAGE_TGZ" ]; then
	TMP="${NEXA_EXTRACT_DIR:-/online/nexa-stage}"
	mkdir -p "$TMP"
	busybox tar -xzf "$STAGE_TGZ" -C "$TMP"
	if [ -d "$TMP/nexa" ]; then
		STAGE_ROOT="$TMP/nexa"
	else
		STAGE_ROOT="$TMP"
	fi
fi

export NEXA_ROOT="${NEXA_ROOT:-}"
busybox sh "$STAGE_ROOT/scripts/nexa-install.sh"

# Opt-in LAN admin (disabled by default — bind risk).
if [ "${NEXA_START_ADMIN:-0}" = "1" ] && [ -x "$NEXA_ROOT/admin/nexa-admin.sh" ]; then
	busybox sh "$NEXA_ROOT/admin/nexa-admin.sh" start || true
fi

echo "nexa-post-shell: complete NEXA_ROOT=${NEXA_ROOT:-unset}" >&2
if [ -f "${NEXA_ROOT:-/data/nexa}/log/on-device-verify.txt" ]; then
	busybox tail -n 20 "$NEXA_ROOT/log/on-device-verify.txt" >&2 || true
fi
