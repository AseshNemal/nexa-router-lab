#!/system/bin/busybox sh
# Read-only networking helper status for Nexa admin httpd.
printf 'Content-Type: text/plain; charset=utf-8\r\n\r\n'

CGI_DIR="$(dirname "$0")"
ADMIN_DIR="$(dirname "$CGI_DIR")"
NEXA_ROOT="$(dirname "$ADMIN_DIR")"
BB="/system/bin/busybox"
[ -x "$BB" ] || BB="$(command -v busybox 2>/dev/null || echo busybox)"

echo "nexa-net-cgi"
echo "root=$NEXA_ROOT"
if [ -f "$NEXA_ROOT/log/install-net-verify.txt" ]; then
	echo "--- install-net-verify ---"
	"$BB" tail -n 30 "$NEXA_ROOT/log/install-net-verify.txt" 2>/dev/null || true
elif [ -f "$NEXA_ROOT/log/net-verify.txt" ]; then
	echo "--- net-verify ---"
	"$BB" tail -n 30 "$NEXA_ROOT/log/net-verify.txt" 2>/dev/null || true
else
	echo "net-verify=not-run"
fi
echo "--- ifaces ---"
("$BB" ifconfig 2>/dev/null || true) | ("$BB" head -n 50 2>/dev/null || true)
echo "--- routes ---"
("$BB" route -n 2>/dev/null || "$BB" ip route 2>/dev/null || true) | ("$BB" head -n 30 2>/dev/null || true)
exit 0
