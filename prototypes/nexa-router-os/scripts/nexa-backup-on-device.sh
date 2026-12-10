#!/system/bin/busybox sh
# Read-only on-device config/identity snapshot after an authorized shell exists.
# Complements host --backup-inventory. Does not touch NV, SIM-lock, or flash.

set -eu

NEXA_ROOT="${NEXA_ROOT:-/data/nexa}"
OUT_DIR="${NEXA_BACKUP_DIR:-$NEXA_ROOT/backup/on-device}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ 2>/dev/null || echo local)"
DEST="$OUT_DIR/$STAMP"
mkdir -p "$DEST"

echo "nexa-backup-on-device: writing $DEST" >&2

{
	echo "nexa-backup-on-device $STAMP"
	echo "nexa_root=$NEXA_ROOT"
	[ -r /proc/gAppStartMode ] && echo "gAppStartMode=$(busybox cat /proc/gAppStartMode | busybox tr -d '\n\r')"
	busybox uname -a 2>/dev/null || true
	busybox df -k 2>/dev/null || true
} > "$DEST/identity.txt"

# Interfaces / routes (no secrets expected)
busybox ifconfig > "$DEST/ifconfig.txt" 2>/dev/null || true
busybox route -n > "$DEST/route.txt" 2>/dev/null || true

# Copy small stock config files if present (WEBUI static / runtime)
for f in \
	/app/webuilib/xml/operatorlist.xml \
	/etc/xl2tpd/xl2tpd.conf \
	/var/consolenum.flag
do
	if [ -f "$f" ]; then
		safe="$(echo "$f" | busybox sed 's#/#_#g')"
		busybox cp -f "$f" "$DEST/$safe" 2>/dev/null || true
	fi
done

# Prior Nexa logs
if [ -d "$NEXA_ROOT/log" ]; then
	mkdir -p "$DEST/nexa-log"
	busybox cp -f "$NEXA_ROOT/log/"*.txt "$DEST/nexa-log/" 2>/dev/null || true
fi

# Manifest
busybox ls -la "$DEST" > "$DEST/MANIFEST.txt" 2>/dev/null || true
echo "nexa-backup-on-device: done $DEST" >&2
echo "backup_dir=$DEST"
