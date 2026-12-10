#!/system/bin/busybox sh
# Single on-device entry after the stage tarball is extracted.
# Intended only for an authorized shell. Copies/links this tree into the
# chosen NEXA_ROOT, runs bootstrap + verify. Does not touch NV, SIM-lock,
# or firmware.

set -eu

SCRIPT_DIR="$(dirname "$0")"
STAGE_ROOT="$(dirname "$SCRIPT_DIR")"
# Resolve to absolute paths when busybox realpath/pwd exist.
if command -v busybox >/dev/null 2>&1; then
	SCRIPT_DIR="$(busybox sh -c "cd \"$SCRIPT_DIR\" && pwd")"
	STAGE_ROOT="$(busybox sh -c "cd \"$STAGE_ROOT\" && pwd")"
fi

if [ -z "${NEXA_ROOT:-}" ]; then
	CHOOSE="$SCRIPT_DIR/nexa-choose-root.sh"
	if [ -x "$CHOOSE" ]; then
		chosen="$(busybox sh "$CHOOSE" | busybox awk -F= '/^root=/{print $2; exit}')"
		if [ -n "$chosen" ]; then
			NEXA_ROOT="$chosen"
		fi
	fi
	NEXA_ROOT="${NEXA_ROOT:-/data/nexa}"
fi
export NEXA_ROOT

echo "nexa-install: stage=$STAGE_ROOT -> root=$NEXA_ROOT" >&2

mkdir -p "$NEXA_ROOT"

# If we are already running from the install root, skip copy.
case "$STAGE_ROOT" in
	"$NEXA_ROOT"|"$NEXA_ROOT/")
		echo "nexa-install: already in install root" >&2
		;;
	*)
		# Copy tree pieces needed at runtime (preserve staged scripts/bin/admin).
		for part in bin scripts admin docs README.md; do
			if [ -e "$STAGE_ROOT/$part" ]; then
				busybox cp -a "$STAGE_ROOT/$part" "$NEXA_ROOT/" 2>/dev/null || \
					cp -R "$STAGE_ROOT/$part" "$NEXA_ROOT/"
			fi
		done
		;;
esac

# Seed the profile on first install. Keep the user's profile on later installs.
if [ ! -f "$NEXA_ROOT/etc/nexa.conf" ]; then
	mkdir -p "$NEXA_ROOT/etc"
	busybox cp "$STAGE_ROOT/etc/nexa.conf" "$NEXA_ROOT/etc/nexa.conf"
fi

chmod 755 "$NEXA_ROOT/scripts/"*.sh "$NEXA_ROOT/admin/"*.sh 2>/dev/null || true
chmod 755 "$NEXA_ROOT/bin/"* 2>/dev/null || true
chmod 755 "$NEXA_ROOT/admin/www/cgi-bin/"* "$NEXA_ROOT/admin/cgi-bin/"* 2>/dev/null || true
mkdir -p "$NEXA_ROOT/log" "$NEXA_ROOT/run"

# Publish admin www + cgi-bin before bootstrap verify so CGI checks see them.
if [ -x "$NEXA_ROOT/admin/nexa-admin.sh" ]; then
	NEXA_ROOT="$NEXA_ROOT" busybox sh "$NEXA_ROOT/admin/nexa-admin.sh" status \
		> "$NEXA_ROOT/log/admin-publish.txt" 2>&1 || true
fi
chmod 755 "$NEXA_ROOT/admin/cgi-bin/"* 2>/dev/null || true

NEXA_ROOT="$NEXA_ROOT" busybox sh "$NEXA_ROOT/scripts/nexa-bootstrap.sh"
NEXA_ROOT="$NEXA_ROOT" busybox sh "$NEXA_ROOT/scripts/nexa-status.sh" \
	> "$NEXA_ROOT/log/install-status.txt" 2>&1 || true
if [ -x "$NEXA_ROOT/scripts/nexa-net-verify.sh" ]; then
	NEXA_ROOT="$NEXA_ROOT" busybox sh "$NEXA_ROOT/scripts/nexa-net-verify.sh" \
		>> "$NEXA_ROOT/log/install-net-verify.txt" 2>&1 || true
fi
if [ -x "$NEXA_ROOT/scripts/nexa-sim-snapshot.sh" ]; then
	NEXA_ROOT="$NEXA_ROOT" busybox sh "$NEXA_ROOT/scripts/nexa-sim-snapshot.sh" \
		> "$NEXA_ROOT/log/sim-snapshot-run.txt" 2>&1 || true
fi
if [ -x "$NEXA_ROOT/scripts/nexa-backup-on-device.sh" ]; then
	NEXA_ROOT="$NEXA_ROOT" busybox sh "$NEXA_ROOT/scripts/nexa-backup-on-device.sh" \
		> "$NEXA_ROOT/log/backup-on-device.txt" 2>&1 || true
fi
if [ -x "$NEXA_ROOT/scripts/nexa-vpn-l2tp.sh" ]; then
	NEXA_ROOT="$NEXA_ROOT" busybox sh "$NEXA_ROOT/scripts/nexa-vpn-l2tp.sh" prepare \
		> "$NEXA_ROOT/log/vpn-prepare.txt" 2>&1 || true
fi
if [ -x "$NEXA_ROOT/scripts/nexa-apn-prepare.sh" ]; then
	NEXA_ROOT="$NEXA_ROOT" busybox sh "$NEXA_ROOT/scripts/nexa-apn-prepare.sh" prepare \
		> "$NEXA_ROOT/log/apn-prepare.txt" 2>&1 || true
fi
# Userspace boot-hook sketch only (no syswatch /system edits).
if [ -x "$NEXA_ROOT/scripts/nexa-persist.sh" ]; then
	NEXA_ROOT="$NEXA_ROOT" busybox sh "$NEXA_ROOT/scripts/nexa-persist.sh" prepare \
		> "$NEXA_ROOT/log/persist-prepare.txt" 2>&1 || true
fi

# Auto-stage V2Ray when operator already pulled a binary beside the install root.
if [ -z "${NEXA_V2RAY_BIN:-}" ]; then
	for cand in \
		"$NEXA_ROOT/bin/v2ray" \
		"/online/v2ray" \
		"/online/nexa/bin/v2ray" \
		"$STAGE_ROOT/../v2ray"
	do
		if [ -f "$cand" ]; then
			NEXA_V2RAY_BIN="$cand"
			break
		fi
	done
fi
if [ -n "${NEXA_V2RAY_BIN:-}" ] && [ -f "$NEXA_V2RAY_BIN" ] && \
	[ -x "$NEXA_ROOT/scripts/nexa-v2ray.sh" ]; then
	NEXA_ROOT="$NEXA_ROOT" NEXA_V2RAY_BIN="$NEXA_V2RAY_BIN" \
		busybox sh "$NEXA_ROOT/scripts/nexa-v2ray.sh" prepare \
		> "$NEXA_ROOT/log/v2ray-prepare.txt" 2>&1 || true
fi

if [ -f "$NEXA_ROOT/log/on-device-verify.txt" ]; then
	busybox tail -n 5 "$NEXA_ROOT/log/on-device-verify.txt" >&2 || true
elif [ -f "$NEXA_ROOT/log/bootstrap-verify.txt" ]; then
	busybox tail -n 5 "$NEXA_ROOT/log/bootstrap-verify.txt" >&2 || true
fi

echo "nexa-install: done root=$NEXA_ROOT" >&2
echo "nexa-install: optional admin: NEXA_ROOT=$NEXA_ROOT sh $NEXA_ROOT/admin/nexa-admin.sh start" >&2
echo "nexa-install: optional L2TP:  NEXA_ROOT=$NEXA_ROOT sh $NEXA_ROOT/scripts/nexa-vpn-l2tp.sh prepare" >&2
echo "nexa-install: optional V2Ray: NEXA_ROOT=/online/nexa NEXA_V2RAY_BIN=... sh $NEXA_ROOT/scripts/nexa-v2ray.sh prepare" >&2
echo "nexa-install: persist hook: NEXA_ROOT=$NEXA_ROOT sh $NEXA_ROOT/scripts/nexa-persist.sh status" >&2
