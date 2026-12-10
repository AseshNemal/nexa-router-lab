#!/system/bin/busybox sh
# Read-only VPN helper status for Nexa admin httpd.
printf 'Content-Type: text/plain; charset=utf-8\r\n\r\n'

CGI_DIR="$(dirname "$0")"
ADMIN_DIR="$(dirname "$CGI_DIR")"
NEXA_ROOT="$(dirname "$ADMIN_DIR")"
BB="/system/bin/busybox"
[ -x "$BB" ] || BB="$(command -v busybox 2>/dev/null || echo busybox)"

echo "nexa-vpn-cgi"
echo "root=$NEXA_ROOT"
if [ -x "$NEXA_ROOT/scripts/nexa-vpn-l2tp.sh" ]; then
	NEXA_ROOT="$NEXA_ROOT" "$BB" sh "$NEXA_ROOT/scripts/nexa-vpn-l2tp.sh" status 2>/dev/null || true
else
	echo "l2tp_helper:missing"
fi
if [ -x "$NEXA_ROOT/scripts/nexa-v2ray.sh" ]; then
	NEXA_ROOT="$NEXA_ROOT" "$BB" sh "$NEXA_ROOT/scripts/nexa-v2ray.sh" status 2>/dev/null || true
else
	echo "v2ray_helper:missing"
fi
echo "note=helpers_prepare_only;_no_tunnel_start_from_cgi"
exit 0
