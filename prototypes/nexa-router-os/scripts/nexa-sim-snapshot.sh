#!/system/bin/busybox sh
# Read-only SIM / RF / lock clues after an authorized shell exists.
# Never calls verify-simlock, never writes NV, never submits unlock codes.
# Writes $NEXA_ROOT/log/sim-snapshot.txt for admin CGI / status.

set -eu

NEXA_ROOT="${NEXA_ROOT:-/data/nexa}"
LOG="$NEXA_ROOT/log"
mkdir -p "$LOG"
OUT="$LOG/sim-snapshot.txt"

{
	echo "nexa-sim-snapshot $(date -u +%Y-%m-%dT%H:%M:%SZ 2>/dev/null || echo unknown)"
	echo "policy=read_only_no_unlock"

	# Kernel / mode clues
	if [ -r /proc/gAppStartMode ]; then
		echo "gAppStartMode=$(busybox cat /proc/gAppStartMode 2>/dev/null | busybox tr -d '\n\r')"
	fi

	# Stock WEBUI operator allow-list (static file if present on live rootfs)
	for op in \
		/app/webuilib/xml/operatorlist.xml \
		/app/www/operatorlist.xml \
		/app/webroot/WebApp/common/config/operatorlist.xml \
		/online/operatorlist.xml
	do
		if [ -f "$op" ]; then
			echo "operatorlist_path=$op"
			# Print PLMN-ish tokens only (no huge dump)
			busybox grep -oE '[0-9]{5,6}' "$op" 2>/dev/null | busybox sort -u | while read -r plmn; do
				echo "operatorlist_plmn=$plmn"
			done
			break
		fi
	done

	# Band / 4G-only flags if present
	for f in /app/webuilib/xml/setOnly4g.xml /app/www/setOnly4g.xml; do
		if [ -f "$f" ]; then
			echo "setOnly4g_path=$f"
			busybox grep -E 'B310|4g|band' "$f" 2>/dev/null | busybox head -n 20 || true
			break
		fi
	done

	# Optional AT query via atcmd/atproxy if already present — query only.
	# Do not send AT^SIMLOCK=0 or any write form.
	ATBIN=""
	for c in /system/bin/atcmd /app/bin/atcmd /system/bin/atproxy; do
		if [ -x "$c" ]; then
			ATBIN="$c"
			break
		fi
	done
	if [ -n "$ATBIN" ] && [ "${NEXA_SIM_AT:-0}" = "1" ]; then
		echo "at_helper=$ATBIN"
		# Best-effort; ignore failures — helpers differ by build.
		echo "AT^SIMLOCK?" | "$ATBIN" 2>/dev/null | busybox head -n 5 || echo "at_simlock_query=failed"
		echo "AT+COPS?" | "$ATBIN" 2>/dev/null | busybox head -n 5 || echo "at_cops_query=failed"
		echo "AT^SYSINFOEX?" | "$ATBIN" 2>/dev/null | busybox head -n 5 || echo "at_sysinfo_query=failed"
	else
		echo "at_query=skipped (set NEXA_SIM_AT=1 to attempt read-only AT via stock helper)"
	fi

	echo "rf_expectation=TDD_B38_B40_fixed_wireless"
	echo "preferred_sims=SLT_41312,Dialog_HBB_TDD,LankaBell_class_TDD"
	echo "poor_match=FDD_phone_SIMs_e.g._Mobitel_41301"
} > "$OUT"

echo "nexa-sim-snapshot: wrote $OUT" >&2
busybox cat "$OUT" || cat "$OUT"
