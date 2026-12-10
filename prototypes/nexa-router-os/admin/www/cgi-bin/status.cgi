#!/system/bin/busybox sh
# Busybox httpd CGI — live on-device status for Nexa Router OS admin UI.
# Read-only. No NV/SIM/firmware changes.
# Installed path: $NEXA_ROOT/admin/cgi-bin/status.cgi

CGI_DIR="$(dirname "$0")"
ADMIN_DIR="$(dirname "$CGI_DIR")"
NEXA_ROOT="$(dirname "$ADMIN_DIR")"
BB="/system/bin/busybox"
if [ ! -x "$BB" ]; then
	BB="$(command -v busybox 2>/dev/null || echo busybox)"
fi

printf 'Content-Type: text/plain; charset=utf-8\r\n\r\n'

echo "nexa-admin-cgi status"
echo "root=$NEXA_ROOT"
if [ -f "$NEXA_ROOT/run/identity" ]; then
	"$BB" cat "$NEXA_ROOT/run/identity" 2>/dev/null || cat "$NEXA_ROOT/run/identity"
else
	echo "stage=not-bootstrapped"
fi

echo "--- exec channel clues ---"
if [ -r /proc/gAppStartMode ]; then
	echo "gAppStartMode=$("$BB" cat /proc/gAppStartMode 2>/dev/null | "$BB" tr -d '\n')"
else
	echo "gAppStartMode=unreadable"
fi
if "$BB" pidof diagd >/dev/null 2>&1; then
	echo "diagd=running"
else
	echo "diagd=not_running"
fi

echo "--- verify ---"
if [ -f "$NEXA_ROOT/log/on-device-verify.txt" ]; then
	"$BB" tail -n 15 "$NEXA_ROOT/log/on-device-verify.txt" 2>/dev/null || tail -n 15 "$NEXA_ROOT/log/on-device-verify.txt"
elif [ -f "$NEXA_ROOT/log/bootstrap-verify.txt" ]; then
	"$BB" tail -n 15 "$NEXA_ROOT/log/bootstrap-verify.txt" 2>/dev/null || tail -n 15 "$NEXA_ROOT/log/bootstrap-verify.txt"
else
	echo "verify=not-run"
fi

echo "--- net ---"
if [ -f "$NEXA_ROOT/log/net-verify.txt" ]; then
	"$BB" tail -n 15 "$NEXA_ROOT/log/net-verify.txt" 2>/dev/null || tail -n 15 "$NEXA_ROOT/log/net-verify.txt"
elif [ -f "$NEXA_ROOT/log/install-net-verify.txt" ]; then
	"$BB" tail -n 15 "$NEXA_ROOT/log/install-net-verify.txt" 2>/dev/null || tail -n 15 "$NEXA_ROOT/log/install-net-verify.txt"
else
	echo "net-verify=not-run"
fi

echo "--- ifaces ---"
("$BB" ifconfig 2>/dev/null || ifconfig 2>/dev/null || true) | ("$BB" head -n 40 2>/dev/null || head -n 40) || true

echo "--- vpn helpers ---"
if [ -x /system/bin/xl2tpd ] || command -v xl2tpd >/dev/null 2>&1; then
	echo "xl2tpd:present"
else
	echo "xl2tpd:absent"
fi
if [ -f "$NEXA_ROOT/v2ray/v2ray" ]; then
	echo "v2ray:staged"
else
	echo "v2ray:absent"
fi

echo "--- sim/rf clues (read-only) ---"
# Prefer existing Nexa snapshots; never call verify-simlock or AT unlock cmds.
if [ -f "$NEXA_ROOT/log/sim-snapshot.txt" ]; then
	"$BB" cat "$NEXA_ROOT/log/sim-snapshot.txt" 2>/dev/null || true
else
	echo "sim_snapshot=absent"
fi
if [ -r /proc/uptime ]; then
	echo "uptime_s=$("$BB" awk '{print $1}' /proc/uptime 2>/dev/null)"
fi
# Stock operatorlist is static; report presence only.
if [ -f /app/webuilib/xml/operatorlist.xml ] || [ -f /app/www/operatorlist.xml ]; then
	echo "operatorlist_xml=present"
else
	echo "operatorlist_xml=unseen"
fi

exit 0
