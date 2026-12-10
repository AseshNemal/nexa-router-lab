#!/system/bin/busybox sh
# Read-only Nexa Router OS status dump for an authorized on-device shell.

set -eu

NEXA_ROOT="${NEXA_ROOT:-/data/nexa}"

echo "Nexa Router OS status"
echo "root=$NEXA_ROOT"
if [ -f "$NEXA_ROOT/run/identity" ]; then
	busybox cat "$NEXA_ROOT/run/identity"
else
	echo "stage=not-bootstrapped"
fi

echo "--- host ---"
busybox uname -a 2>/dev/null || true
busybox free 2>/dev/null || true

echo "--- networking helpers present ---"
for cmd in ifconfig route iptables xl2tpd pppc wget tftp tar; do
	if busybox which "$cmd" >/dev/null 2>&1 || [ -x "/system/bin/$cmd" ] || [ -x "/app/bin/$cmd" ]; then
		echo "present:$cmd"
	else
		echo "missing:$cmd"
	fi
done

echo "--- optional v2ray ---"
if [ -f "$NEXA_ROOT/v2ray/v2ray" ]; then
	echo "v2ray_binary:staged"
else
	echo "v2ray_binary:absent (optional; see nexa-v2ray.sh)"
fi

echo "--- rf class (public / static) ---"
echo "cpe_duplex=TDD"
echo "cpe_bands_public=B38,B40"
echo "prefer_sim=SLT_or_TDD_fixed_wireless"

echo "--- exec channel clues ---"
if [ -r /proc/gAppStartMode ]; then
	echo "gAppStartMode=$(cat /proc/gAppStartMode 2>/dev/null | busybox tr -d '\n')"
else
	echo "gAppStartMode=unreadable"
fi
if busybox pidof diagd >/dev/null 2>&1; then
	echo "diagd=running"
elif busybox ps 2>/dev/null | busybox grep -q '[d]iagd'; then
	echo "diagd=running"
else
	echo "diagd=not_running"
fi
if busybox netstat -uln 2>/dev/null | busybox grep -q ':1280'; then
	echo "udp_1280=listen"
else
	echo "udp_1280=not_seen"
fi

echo "--- verify ---"
if [ -f "$NEXA_ROOT/log/on-device-verify.txt" ]; then
	busybox tail -n 20 "$NEXA_ROOT/log/on-device-verify.txt" 2>/dev/null || true
elif [ -f "$NEXA_ROOT/log/bootstrap-verify.txt" ]; then
	busybox tail -n 20 "$NEXA_ROOT/log/bootstrap-verify.txt" 2>/dev/null || true
else
	echo "verify=not-run (scripts/nexa-verify-on-device.sh)"
fi

echo "--- nexa logs ---"
if [ -d "$NEXA_ROOT/log" ]; then
	busybox ls -la "$NEXA_ROOT/log" 2>/dev/null || true
fi
