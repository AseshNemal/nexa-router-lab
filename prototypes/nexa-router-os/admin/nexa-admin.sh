#!/system/bin/busybox sh
# Minimal on-device administration surface for Nexa Router OS.
# Serves static files with busybox httpd when explicitly started.
# Default bind: LAN bridge only. Not started by bootstrap automatically.

set -eu

NEXA_ROOT="${NEXA_ROOT:-/data/nexa}"
ADMIN_DIR="$NEXA_ROOT/admin"
WWW_SRC="$(dirname "$0")/www"
LISTEN_IP="${NEXA_LISTEN_IP:-192.168.1.1}"
LISTEN_PORT="${NEXA_ADMIN_PORT:-8088}"

mkdir -p "$ADMIN_DIR"

# Prefer packaged static www/; fall back to a generated page.
if [ -d "$WWW_SRC" ]; then
	busybox cp -f "$WWW_SRC/index.html" "$ADMIN_DIR/index.html" 2>/dev/null || cp -f "$WWW_SRC/index.html" "$ADMIN_DIR/index.html"
	busybox cp -f "$WWW_SRC/nexa.css" "$ADMIN_DIR/nexa.css" 2>/dev/null || cp -f "$WWW_SRC/nexa.css" "$ADMIN_DIR/nexa.css"
	if [ -d "$WWW_SRC/cgi-bin" ]; then
		mkdir -p "$ADMIN_DIR/cgi-bin"
		busybox cp -f "$WWW_SRC/cgi-bin/"* "$ADMIN_DIR/cgi-bin/" 2>/dev/null || \
			cp -f "$WWW_SRC/cgi-bin/"* "$ADMIN_DIR/cgi-bin/"
		chmod 755 "$ADMIN_DIR/cgi-bin/"* 2>/dev/null || true
	fi
else
	{
		echo "<!DOCTYPE html><html><head><meta charset=\"utf-8\"/><title>Nexa Router OS</title></head><body>"
		echo "<h1>Nexa Router OS</h1><pre>"
		if [ -f "$NEXA_ROOT/run/identity" ]; then
			busybox cat "$NEXA_ROOT/run/identity"
		else
			echo "stage=not-bootstrapped"
		fi
		echo "</pre></body></html>"
	} > "$ADMIN_DIR/index.html"
fi

# Publish latest status / verify snapshots if present.
if [ -f "$NEXA_ROOT/run/identity" ]; then
	busybox cp -f "$NEXA_ROOT/run/identity" "$ADMIN_DIR/identity.txt" 2>/dev/null || \
		cp -f "$NEXA_ROOT/run/identity" "$ADMIN_DIR/identity.txt"
fi
if [ -f "$NEXA_ROOT/log/bootstrap-status.txt" ]; then
	busybox cp -f "$NEXA_ROOT/log/bootstrap-status.txt" "$ADMIN_DIR/status.txt" 2>/dev/null || \
		cp -f "$NEXA_ROOT/log/bootstrap-status.txt" "$ADMIN_DIR/status.txt"
fi
for src in on-device-verify.txt bootstrap-verify.txt; do
	if [ -f "$NEXA_ROOT/log/$src" ]; then
		busybox cp -f "$NEXA_ROOT/log/$src" "$ADMIN_DIR/verify.txt" 2>/dev/null || \
			cp -f "$NEXA_ROOT/log/$src" "$ADMIN_DIR/verify.txt"
		break
	fi
done
for src in install-net-verify.txt net-verify.txt; do
	if [ -f "$NEXA_ROOT/log/$src" ]; then
		busybox cp -f "$NEXA_ROOT/log/$src" "$ADMIN_DIR/net-verify.txt" 2>/dev/null || \
			cp -f "$NEXA_ROOT/log/$src" "$ADMIN_DIR/net-verify.txt"
		break
	fi
done

case "${1:-status}" in
	start)
		echo "nexa-admin: starting busybox httpd on $LISTEN_IP:$LISTEN_PORT" >&2
		busybox httpd -f -p "$LISTEN_IP:$LISTEN_PORT" -h "$ADMIN_DIR" &
		echo $! > "$NEXA_ROOT/run/admin-httpd.pid"
		;;
	stop)
		if [ -f "$NEXA_ROOT/run/admin-httpd.pid" ]; then
			busybox kill "$(busybox cat "$NEXA_ROOT/run/admin-httpd.pid")" 2>/dev/null || true
			rm -f "$NEXA_ROOT/run/admin-httpd.pid"
		fi
		;;
	status|*)
		if [ -f "$NEXA_ROOT/run/admin-httpd.pid" ]; then
			echo "admin-httpd:pid=$(busybox cat "$NEXA_ROOT/run/admin-httpd.pid")"
		else
			echo "admin-httpd:stopped"
		fi
		echo "page=$ADMIN_DIR/index.html"
		echo "bind=$LISTEN_IP:$LISTEN_PORT"
		;;
esac
