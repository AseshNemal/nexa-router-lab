#!/system/bin/busybox sh
# Pick an install root that fits the Balong flash budget.
# Prefer existing NEXA_ROOT; otherwise /data/nexa when free space allows,
# else /online/nexa (180 MiB partition on 21.321 ptable). Never writes NV.

set -eu

MIN_KIB="${NEXA_MIN_FREE_KIB:-2048}"
DEFAULT_DATA="${NEXA_DATA_ROOT:-/data/nexa}"
DEFAULT_ONLINE="${NEXA_ONLINE_ROOT:-/online/nexa}"

avail_kib() {
	# df -k output: Filesystem 1K-blocks Used Available Use% Mounted
	path="$1"
	busybox df -k "$path" 2>/dev/null | busybox awk 'NR==2 {print $4; exit}'
}

mount_exists() {
	path="$1"
	# Accept path if parent mount is readable (stock may lack /online until mounted).
	[ -d "$path" ] || [ -d "$(dirname "$path")" ]
}

report() {
	root="$1"
	reason="$2"
	echo "root=$root"
	echo "reason=$reason"
	avail="$(avail_kib "$(dirname "$root")" 2>/dev/null || echo unknown)"
	echo "parent_avail_kib=$avail"
}

# Explicit override always wins.
if [ -n "${NEXA_ROOT:-}" ]; then
	report "$NEXA_ROOT" "env_NEXA_ROOT"
	exit 0
fi

data_ok=0
online_ok=0
data_avail="$(avail_kib /data 2>/dev/null || echo 0)"
online_avail="$(avail_kib /online 2>/dev/null || echo 0)"

case "$data_avail" in
	''|*[!0-9]*) data_avail=0 ;;
esac
case "$online_avail" in
	''|*[!0-9]*) online_avail=0 ;;
esac

if mount_exists "$DEFAULT_DATA" && [ "$data_avail" -ge "$MIN_KIB" ]; then
	data_ok=1
fi
if mount_exists "$DEFAULT_ONLINE" && [ "$online_avail" -ge "$MIN_KIB" ]; then
	online_ok=1
fi

# Prefer /data when it has room; userdata is only ~10 MiB so large payloads
# (V2Ray) should set NEXA_ROOT=/online/nexa explicitly or rely on fallback.
if [ "$data_ok" -eq 1 ]; then
	report "$DEFAULT_DATA" "data_has_${data_avail}kib_free"
	exit 0
fi
if [ "$online_ok" -eq 1 ]; then
	report "$DEFAULT_ONLINE" "data_insufficient_online_has_${online_avail}kib_free"
	exit 0
fi

# Last resort: still emit /data/nexa so bootstrap can create a tree and fail
# loudly on space rather than inventing a third layout.
report "$DEFAULT_DATA" "fallback_data_space_unverified"
exit 0
