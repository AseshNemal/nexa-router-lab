#!/system/bin/busybox sh
# Pull the Nexa stage tarball from the lab Mac over Wi‑Fi/LAN TFTP, then install.
# Run ONLY after an authorized UART (or other) shell exists.
# Does not touch NV, SIM-lock, or firmware partitions.
#
# Prefer Channel C one-shot when available:
#   sh nexa-channel-c-bootstrap.sh <mac_lan_ip>
# On the Mac first:
#   python3 tools/nexa-bringup.py --serve-http
#
# On the router:
#   sh nexa-fetch-install.sh <mac_lan_ip> [tftp_port] [remote_filename]
# Example:
#   sh /online/nexa/scripts/nexa-fetch-install.sh 192.168.1.100

set -eu

HOST="${1:-}"
PORT="${2:-6969}"
REMOTE="${3:-nexa-router-os-latest.tar.gz}"
DEST_DIR="${NEXA_FETCH_DIR:-/online}"
STAGE_TGZ="${DEST_DIR}/nexa-stage.tgz"

if [ -z "$HOST" ]; then
	echo "usage: $0 <mac_lan_ip> [port=6969] [remote_tarball_name]" >&2
	echo "  Prefer: busybox sh nexa-channel-c-bootstrap.sh <mac_lan_ip>" >&2
	exit 2
fi

mkdir -p "$DEST_DIR"
cd "$DEST_DIR"

echo "nexa-fetch-install: tftp get $REMOTE from $HOST:$PORT -> $STAGE_TGZ" >&2

# Busybox tftp clients vary; try the common non-interactive forms.
fetched=0
if busybox tftp -g -r "$REMOTE" -l "$STAGE_TGZ" "$HOST" "$PORT" 2>/dev/null; then
	fetched=1
elif tftp -g -r "$REMOTE" -l "$STAGE_TGZ" "$HOST" "$PORT" 2>/dev/null; then
	fetched=1
elif busybox tftp -g -r "$REMOTE" -l "$STAGE_TGZ" "$HOST" 2>/dev/null; then
	# Some builds ignore custom port; server must be on 69.
	fetched=1
fi

if [ "$fetched" -ne 1 ] || [ ! -s "$STAGE_TGZ" ]; then
	echo "nexa-fetch-install: TFTP pull failed (check Mac IP, Wi‑Fi, serve port, filename)" >&2
	exit 1
fi

echo "nexa-fetch-install: got $(busybox wc -c < "$STAGE_TGZ" 2>/dev/null || wc -c < "$STAGE_TGZ") bytes" >&2

SCRIPT_DIR="$(dirname "$0")"
# Prefer the post-shell helper from the extracted tree after unpack.
export STAGE_TGZ
export NEXA_ROOT="${NEXA_ROOT:-/online/nexa}"
export NEXA_START_ADMIN="${NEXA_START_ADMIN:-0}"

# Unpack enough to find nexa-post-shell.sh, then let it drive install.
TMP="${NEXA_EXTRACT_DIR:-/online/nexa-stage}"
mkdir -p "$TMP"
busybox tar -xzf "$STAGE_TGZ" -C "$TMP"
POST=""
if [ -x "$TMP/nexa/scripts/nexa-post-shell.sh" ]; then
	POST="$TMP/nexa/scripts/nexa-post-shell.sh"
elif [ -x "$SCRIPT_DIR/nexa-post-shell.sh" ]; then
	POST="$SCRIPT_DIR/nexa-post-shell.sh"
fi
if [ -z "$POST" ]; then
	echo "nexa-fetch-install: nexa-post-shell.sh missing after extract" >&2
	exit 1
fi

# Already extracted — hand STAGE_ROOT via running post-shell with STAGE_TGZ unset
# but tree present; or re-use STAGE_TGZ path (post-shell re-extracts — OK).
busybox sh "$POST"
echo "nexa-fetch-install: finished NEXA_ROOT=${NEXA_ROOT:-unset}" >&2
