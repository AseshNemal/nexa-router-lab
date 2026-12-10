#!/system/bin/busybox sh
# Read-only SIM / RF snapshot for Nexa admin httpd.
# Never submits SIM-lock codes or AT writes.
printf 'Content-Type: text/plain; charset=utf-8\r\n\r\n'

CGI_DIR="$(dirname "$0")"
ADMIN_DIR="$(dirname "$CGI_DIR")"
NEXA_ROOT="$(dirname "$ADMIN_DIR")"
BB="/system/bin/busybox"
[ -x "$BB" ] || BB="$(command -v busybox 2>/dev/null || echo busybox)"

echo "nexa-sim-cgi"
echo "root=$NEXA_ROOT"
if [ -x "$NEXA_ROOT/scripts/nexa-sim-snapshot.sh" ]; then
	NEXA_ROOT="$NEXA_ROOT" "$BB" sh "$NEXA_ROOT/scripts/nexa-sim-snapshot.sh" 2>/dev/null || true
elif [ -f "$NEXA_ROOT/log/sim-snapshot.txt" ]; then
	"$BB" cat "$NEXA_ROOT/log/sim-snapshot.txt" 2>/dev/null || true
else
	echo "sim_snapshot:not_run"
fi
if [ -x "$NEXA_ROOT/scripts/nexa-apn-prepare.sh" ]; then
	echo "--- apn ---"
	NEXA_ROOT="$NEXA_ROOT" "$BB" sh "$NEXA_ROOT/scripts/nexa-apn-prepare.sh" status 2>/dev/null || true
fi
echo "note=official_unlock_or_SLT_SIM_required_for_multi_operator_wan"
exit 0
