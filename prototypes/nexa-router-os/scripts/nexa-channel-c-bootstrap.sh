#!/system/bin/busybox sh
# One-shot Channel C install after UART Login success.
# Pulls stage (+ optional v2ray) from the lab Mac, installs under /online/nexa,
# prepares V2Ray if the binary arrived, optionally starts LAN admin, verifies.
# Does not touch NV, SIM-lock, or firmware partitions.
#
# On Mac first:
#   python3 tools/nexa-bringup.py --mac-ip <this-mac> --serve-http
# On router (paste after Login success):
#   busybox tftp -g -r nexa-channel-c-bootstrap.sh -l /online/boot.sh <mac_ip> 6969
#   busybox sh /online/boot.sh <mac_ip>
# Prefer HTTP for the large v2ray binary; TFTP remains the bootstrap/tarball fallback.

set -eu

HOST="${1:-}"
HTTP_PORT="${NEXA_HTTP_PORT:-8089}"
TFTP_PORT="${NEXA_TFTP_PORT:-6969}"
REMOTE="${NEXA_REMOTE:-nexa-router-os-latest.tar.gz}"
DEST_DIR="${NEXA_FETCH_DIR:-/online}"
STAGE_TGZ="$DEST_DIR/nexa-stage.tgz"
V2RAY_TMP="$DEST_DIR/v2ray"
export NEXA_ROOT="${NEXA_ROOT:-/online/nexa}"
export NEXA_START_ADMIN="${NEXA_START_ADMIN:-1}"
# Prove LAN reachability back to the Mac that served the package.
export NEXA_NET_PING_HOST="${NEXA_NET_PING_HOST:-$HOST}"

if [ -z "$HOST" ]; then
	echo "usage: $0 <mac_lan_ip>" >&2
	exit 2
fi

mkdir -p "$DEST_DIR" "$NEXA_ROOT"
cd "$DEST_DIR"

pull_http() {
	name="$1"
	out="$2"
	url="http://$HOST:$HTTP_PORT/$name"
	echo "nexa-channel-c-bootstrap: wget $url -> $out" >&2
	if busybox wget -O "$out" "$url" 2>/dev/null; then
		return 0
	fi
	if wget -O "$out" "$url" 2>/dev/null; then
		return 0
	fi
	return 1
}

pull_tftp() {
	name="$1"
	out="$2"
	echo "nexa-channel-c-bootstrap: tftp $name from $HOST:$TFTP_PORT -> $out" >&2
	if busybox tftp -g -r "$name" -l "$out" "$HOST" "$TFTP_PORT" 2>/dev/null; then
		return 0
	fi
	if tftp -g -r "$name" -l "$out" "$HOST" "$TFTP_PORT" 2>/dev/null; then
		return 0
	fi
	return 1
}

pull() {
	name="$1"
	out="$2"
	if pull_http "$name" "$out" && [ -s "$out" ]; then
		return 0
	fi
	rm -f "$out"
	if pull_tftp "$name" "$out" && [ -s "$out" ]; then
		return 0
	fi
	return 1
}

if ! pull "$REMOTE" "$STAGE_TGZ"; then
	echo "nexa-channel-c-bootstrap: failed to pull $REMOTE (HTTP :$HTTP_PORT then TFTP :$TFTP_PORT)" >&2
	exit 1
fi
echo "nexa-channel-c-bootstrap: stage bytes=$(busybox wc -c < "$STAGE_TGZ" 2>/dev/null || wc -c < "$STAGE_TGZ")" >&2

# Best-effort V2Ray pull (large — HTTP strongly preferred).
if pull v2ray "$V2RAY_TMP"; then
	chmod 755 "$V2RAY_TMP"
	export NEXA_V2RAY_BIN="$V2RAY_TMP"
	echo "nexa-channel-c-bootstrap: v2ray bytes=$(busybox wc -c < "$V2RAY_TMP" 2>/dev/null || wc -c < "$V2RAY_TMP")" >&2
else
	echo "nexa-channel-c-bootstrap: v2ray not pulled (optional)" >&2
	rm -f "$V2RAY_TMP"
fi

export STAGE_TGZ
TMP="${NEXA_EXTRACT_DIR:-/online/nexa-stage}"
mkdir -p "$TMP"
busybox tar -xzf "$STAGE_TGZ" -C "$TMP"
POST=""
if [ -x "$TMP/nexa/scripts/nexa-post-shell.sh" ]; then
	POST="$TMP/nexa/scripts/nexa-post-shell.sh"
elif [ -x "$TMP/scripts/nexa-post-shell.sh" ]; then
	POST="$TMP/scripts/nexa-post-shell.sh"
fi
if [ -z "$POST" ]; then
	echo "nexa-channel-c-bootstrap: nexa-post-shell.sh missing after extract" >&2
	exit 1
fi

busybox sh "$POST"

if [ -n "${NEXA_V2RAY_BIN:-}" ] && [ -f "$NEXA_V2RAY_BIN" ] && [ -x "$NEXA_ROOT/scripts/nexa-v2ray.sh" ]; then
	NEXA_ROOT="$NEXA_ROOT" NEXA_V2RAY_BIN="$NEXA_V2RAY_BIN" \
		busybox sh "$NEXA_ROOT/scripts/nexa-v2ray.sh" prepare \
		> "$NEXA_ROOT/log/v2ray-prepare.txt" 2>&1 || true
fi

if [ -x "$NEXA_ROOT/scripts/nexa-net-verify.sh" ]; then
	NEXA_ROOT="$NEXA_ROOT" NEXA_NET_PING_HOST="$NEXA_NET_PING_HOST" \
		busybox sh "$NEXA_ROOT/scripts/nexa-net-verify.sh" \
		> "$NEXA_ROOT/log/channel-c-net-verify.txt" 2>&1 || true
fi
if [ -x "$NEXA_ROOT/scripts/nexa-verify-on-device.sh" ]; then
	NEXA_ROOT="$NEXA_ROOT" busybox sh "$NEXA_ROOT/scripts/nexa-verify-on-device.sh" || true
fi

echo "nexa-channel-c-bootstrap: done NEXA_ROOT=$NEXA_ROOT" >&2
if [ -f "$NEXA_ROOT/log/on-device-verify.txt" ]; then
	busybox tail -n 8 "$NEXA_ROOT/log/on-device-verify.txt" >&2 || true
fi
