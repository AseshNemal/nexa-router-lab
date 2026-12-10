#!/bin/sh
# Host-side rehearsal for an approved on-device Nexa install.
# Does NOT flash, does NOT send datalock passwords, does NOT touch SIM-lock.
# Runs preflight + diagd probe + optional TFTP serve / shell watch.

set -eu

ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

URL="${NEXA_ROUTER_URL:-http://192.168.1.1/}"
HOST="$(printf '%s' "$URL" | sed -E 's#^[a-zA-Z]+://([^/:]+).*#\1#')"
TFTP_PORT="${NEXA_TFTP_PORT:-6969}"
WATCH=0
WATCH_USB=0
SERVE=0

usage() {
	echo "usage: $0 [--serve-tftp] [--watch-shell] [--watch-usb] [--url URL]" >&2
}

while [ "$#" -gt 0 ]; do
	case "$1" in
		--serve-tftp) SERVE=1 ;;
		--watch-shell) WATCH=1 ;;
		--watch-usb) WATCH_USB=1 ;;
		--url) URL="$2"; HOST="$(printf '%s' "$URL" | sed -E 's#^[a-zA-Z]+://([^/:]+).*#\1#')"; shift ;;
		-h|--help) usage; exit 0 ;;
		*) usage; exit 2 ;;
	esac
	shift
done

echo "nexa-rehearsal: preflight $URL" >&2
python3 -B -m routerlab --device huawei-b310s-925-slt-21.333 \
	--nexa-preflight "$URL" || true

echo "nexa-rehearsal: diagd probe $HOST" >&2
python3 tools/nexa-diagd-probe.py --host "$HOST" || true

echo "nexa-rehearsal: stage verify" >&2
make -C prototypes/nexa-router-os host-scripts-check

if [ "$SERVE" -eq 1 ]; then
	echo "nexa-rehearsal: TFTP :$TFTP_PORT (Ctrl-C to stop)" >&2
	python3 tools/nexa-tftp-serve.py --root prototypes/nexa-router-os/dist --port "$TFTP_PORT"
elif [ "$WATCH" -eq 1 ]; then
	echo "nexa-rehearsal: watching shell ports on $URL" >&2
	python3 tools/nexa-watch-shell.py --url "$URL"
elif [ "$WATCH_USB" -eq 1 ]; then
	echo "nexa-rehearsal: watching host USB serial (channel C attach)" >&2
	python3 tools/nexa-watch-usb-serial.py
else
	python3 tools/nexa-watch-usb-serial.py --once >/dev/null || true
	echo "nexa-rehearsal: done (add --serve-tftp, --watch-shell, or --watch-usb)" >&2
	echo "nexa-rehearsal: on-device still needs approval + shell + matching 21.333 BIN" >&2
fi
