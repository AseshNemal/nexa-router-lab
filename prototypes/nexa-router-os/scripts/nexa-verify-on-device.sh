#!/system/bin/busybox sh
# Prove Nexa Router OS seed is present and runnable on the physical device.
# Run only after an authorized shell exists. Writes a machine-readable report.

set -eu

NEXA_ROOT="${NEXA_ROOT:-/data/nexa}"
REPORT="$NEXA_ROOT/log/on-device-verify.txt"
PASS=0
FAIL=0

mkdir -p "$NEXA_ROOT/log" "$NEXA_ROOT/run"

ok() {
	echo "PASS:$1" | busybox tee -a "$REPORT"
	PASS=$((PASS + 1))
}

bad() {
	echo "FAIL:$1" | busybox tee -a "$REPORT"
	FAIL=$((FAIL + 1))
}

: > "$REPORT"
echo "nexa-verify-on-device $(date 2>/dev/null || echo unknown-time)" | busybox tee -a "$REPORT"

if [ -f "$NEXA_ROOT/run/identity" ]; then
	ok "identity_file"
else
	bad "identity_file_missing_run_bootstrap"
fi

PROBE="$NEXA_ROOT/bin/nexa-probe-arm32"
if [ ! -x "$PROBE" ]; then
	# staged tree layout from tarball
	PROBE="$(dirname "$0")/../bin/nexa-probe-arm32"
fi
if [ -x "$PROBE" ]; then
	OUT="$("$PROBE" 2>&1 || true)"
	echo "$OUT" >> "$REPORT"
	case "$OUT" in
		*"Nexa Router OS probe"*) ok "probe_runs" ;;
		*) bad "probe_output_unexpected" ;;
	esac
else
	bad "probe_binary_missing"
fi

if [ -f "$NEXA_ROOT/admin/index.html" ] || [ -f "$(dirname "$0")/../admin/www/index.html" ]; then
	ok "admin_assets_present"
else
	bad "admin_assets_missing"
fi
SCRIPTS="$(dirname "$0")"
need_script() {
	if [ -x "$SCRIPTS/$1" ] || [ -x "$NEXA_ROOT/scripts/$1" ]; then
		ok "$2"
	else
		bad "$2_missing"
	fi
}

cgi_present() {
	name="$1"
	if [ -f "$NEXA_ROOT/admin/cgi-bin/$name" ] || \
		[ -f "$NEXA_ROOT/admin/www/cgi-bin/$name" ] || \
		[ -f "$(dirname "$0")/../admin/www/cgi-bin/$name" ]; then
		return 0
	fi
	return 1
}
if cgi_present status.cgi; then ok "admin_cgi_status_present"; else bad "admin_cgi_status_missing"; fi
if cgi_present vpn.cgi; then ok "admin_cgi_vpn_present"; else bad "admin_cgi_vpn_missing"; fi
if cgi_present net.cgi; then ok "admin_cgi_net_present"; else bad "admin_cgi_net_missing"; fi
if cgi_present sim.cgi; then ok "admin_cgi_sim_present"; else bad "admin_cgi_sim_missing"; fi

if [ -x /system/bin/xl2tpd ] || [ -x /system/bin/pppc ] || [ -x /app/bin/pppd ] || \
	command -v xl2tpd >/dev/null 2>&1 || command -v pppc >/dev/null 2>&1 || command -v pppd >/dev/null 2>&1; then
	ok "stock_l2tp_binaries_present"
else
	bad "stock_l2tp_binaries_missing"
fi

need_script "nexa-vpn-l2tp.sh" "vpn_helper_script"
need_script "nexa-net-custom.sh" "net_custom_helper_script"
need_script "nexa-net-verify.sh" "net_verify_helper_script"
need_script "nexa-install.sh" "install_entry_script"
need_script "nexa-choose-root.sh" "choose_root_helper_script"
need_script "nexa-v2ray.sh" "v2ray_helper_script"
need_script "nexa-persist.sh" "persist_helper_script"
need_script "nexa-post-shell.sh" "post_shell_helper_script"
need_script "nexa-fetch-install.sh" "fetch_install_helper_script"
need_script "nexa-sim-snapshot.sh" "sim_snapshot_helper_script"
need_script "nexa-backup-on-device.sh" "backup_on_device_helper_script"
need_script "nexa-apn-prepare.sh" "apn_prepare_helper_script"

# Optional binary — absence is OK on stock; record presence only.
if [ -f "$NEXA_ROOT/v2ray/v2ray" ]; then
	ok "v2ray_binary_staged"
else
	ok "v2ray_binary_optional_absent"
fi

# Install-time artifacts (soft: record, do not fail cold verify before install extras)
if [ -f "$NEXA_ROOT/log/sim-snapshot.txt" ]; then
	ok "sim_snapshot_log"
else
	ok "sim_snapshot_log_optional_absent"
fi
if [ -d "$NEXA_ROOT/backup/on-device" ]; then
	ok "on_device_backup_dir"
else
	ok "on_device_backup_dir_optional_absent"
fi
if [ -d "$NEXA_ROOT/net/apn" ]; then
	ok "apn_prepare_dir"
else
	ok "apn_prepare_dir_optional_absent"
fi
if [ -d "$NEXA_ROOT/vpn" ]; then
	ok "vpn_prepare_dir"
else
	ok "vpn_prepare_dir_optional_absent"
fi
case "$NEXA_ROOT" in
	/online/*|/data/*)
		ok "install_root_layout"
		;;
	*)
		# Host dry-run may install under .local/; allow only when explicitly opted in.
		if [ "${NEXA_ALLOW_HOST_ROOT:-0}" = "1" ]; then
			ok "install_root_host_dry_run"
		else
			bad "install_root_unexpected:$NEXA_ROOT"
		fi
		;;
esac

# Busybox applets required for Channel C staging/admin (verified present in
# offline 21.321 System/bin/busybox applet table).
for applet in httpd wget tftp tar; do
	if busybox which "$applet" >/dev/null 2>&1 || \
		busybox "$applet" --help >/dev/null 2>&1 || \
		busybox 2>&1 | busybox grep -q "$applet"; then
		ok "busybox_$applet"
	else
		bad "busybox_$applet"
	fi
done

echo "--- goal_requirement_notes ---" | busybox tee -a "$REPORT"
echo "NOTE:on_device_userspace=proven_if_SUMMARY_fail_0" | busybox tee -a "$REPORT"
echo "NOTE:multi_operator_wan=requires_official_unlock_or_SLT_SIM" | busybox tee -a "$REPORT"
echo "NOTE:v2ray_runtime=optional_needs_binary_under_online" | busybox tee -a "$REPORT"
echo "NOTE:rollback_bin=host_side_21.333_UPDATE_not_verified_here" | busybox tee -a "$REPORT"

echo "SUMMARY:pass=$PASS fail=$FAIL" | busybox tee -a "$REPORT"
if [ "$FAIL" -gt 0 ]; then
	exit 1
fi
exit 0
