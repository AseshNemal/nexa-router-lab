#!/system/bin/busybox sh
# Persistence helper for Nexa Router OS after an authorized shell exists.
# Does NOT modify /system or APP partitions. Writes only under NEXA_ROOT.
# Full syswatch supervision requires an approved signed package or documented
# NV/config change — this script only prepares a local boot hook sketch.

set -eu

NEXA_ROOT="${NEXA_ROOT:-/data/nexa}"
HOOK_DIR="$NEXA_ROOT/persist"
HOOK="$HOOK_DIR/nexa-boot.sh"

usage() {
	echo "usage: $0 {prepare|status|note}" >&2
}

cmd="${1:-status}"

case "$cmd" in
	prepare)
		mkdir -p "$HOOK_DIR"
		cat > "$HOOK" <<EOF
#!/system/bin/busybox sh
# Nexa boot hook — invoke manually or from an approved supervisor entry.
NEXA_ROOT="$NEXA_ROOT"
export NEXA_ROOT
if [ -x "\$NEXA_ROOT/scripts/nexa-status.sh" ]; then
	"\$NEXA_ROOT/scripts/nexa-status.sh" > "\$NEXA_ROOT/log/boot-status.txt" 2>&1 || true
fi
# Admin httpd is opt-in (LAN bind). Uncomment only after approval:
# [ -x "\$NEXA_ROOT/admin/nexa-admin.sh" ] && "\$NEXA_ROOT/admin/nexa-admin.sh" start
EOF
		chmod 755 "$HOOK"
		cat > "$HOOK_DIR/README.txt" <<EOF
Nexa persistence (userspace only)
================================
This directory holds a boot hook sketch. Stock syswatch supervises APP services
(diagd, webserver, ...). Adding Nexa to syswatch requires either:

1) An approved shell + a carefully reviewed local init append (brick risk), or
2) A signed Balong package that installs a supervised unit (channel B).

Until then, after each reboot with an authorized shell:

  sh $HOOK

or re-run: sh $NEXA_ROOT/scripts/nexa-install.sh
EOF
		echo "nexa-persist: wrote $HOOK" >&2
		echo "nexa-persist: see $HOOK_DIR/README.txt" >&2
		;;
	status)
		if [ -x "$HOOK" ]; then
			echo "boot_hook:present:$HOOK"
		else
			echo "boot_hook:absent"
		fi
		busybox ls -la "$HOOK_DIR" 2>/dev/null || true
		;;
	note)
		cat <<'EOF'
Stock 21.321 syswatch starts: led, ats, webserver, atproxy, multiupg, device,
router, update, sms, voice, cwmp, sysguard, diagd, memcheck, ...
Nexa must not replace those binaries. Prefer a late userspace hook under
/data/nexa or /online/nexa after shell exists. Automatic start on boot stays
disabled until supervised integration is explicitly approved.
EOF
		;;
	*)
		usage
		exit 1
		;;
esac
