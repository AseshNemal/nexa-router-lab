#!/system/bin/busybox sh
# Nexa Router OS bootstrap — intended for an authorized on-device shell only.
# Uses stock busybox applets. Does not modify NV, SIM-lock, or firmware.

set -eu

SCRIPT_DIR="$(dirname "$0")"

# Resolve install root: honor NEXA_ROOT, else prefer /data then /online.
if [ -z "${NEXA_ROOT:-}" ]; then
	CHOOSE="$SCRIPT_DIR/nexa-choose-root.sh"
	if [ -x "$CHOOSE" ]; then
		chosen="$(busybox sh "$CHOOSE" | busybox awk -F= '/^root=/{print $2; exit}')"
		if [ -n "$chosen" ]; then
			NEXA_ROOT="$chosen"
		fi
	fi
	NEXA_ROOT="${NEXA_ROOT:-/data/nexa}"
fi
export NEXA_ROOT

busybox sh "$SCRIPT_DIR/nexa-startup.sh" "$NEXA_ROOT/etc/nexa.conf"
mkdir -p "$NEXA_ROOT/admin" "$NEXA_ROOT/vpn"

echo "nexa-bootstrap: identity written to $NEXA_ROOT/run/identity" >&2

# Prefer the freestanding probe if staged beside this script.
PROBE="$SCRIPT_DIR/../bin/nexa-probe-arm32"
if [ -x "$PROBE" ]; then
	"$PROBE" >> "$NEXA_ROOT/log/probe.log" 2>&1 || true
fi

VERIFY="$SCRIPT_DIR/nexa-verify-on-device.sh"
if [ -x "$VERIFY" ]; then
	"$VERIFY" >> "$NEXA_ROOT/log/bootstrap-verify.txt" 2>&1 || true
fi

echo "nexa-bootstrap: complete (non-persistent services not started)" >&2
