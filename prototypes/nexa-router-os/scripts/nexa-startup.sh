#!/bin/sh
# Initialize the Nexa userspace under an explicit runtime directory.
set -eu

: "${NEXA_ROOT:?Set NEXA_ROOT to the Nexa runtime directory}"
if [ "$#" -ne 1 ]; then
	printf 'usage: NEXA_ROOT=directory sh %s profile\n' "$0" >&2
	exit 2
fi

profile=$1
name=
version=
welcome=
snapshot=

invalid_profile() {
	printf '%s: %s\n' "$profile" "$1" >&2
	exit 2
}

while IFS= read -r line || [ -n "$line" ]; do
	case "$line" in
		''|\#*) ;;
		name=*) name=${line#*=} ;;
		version=*) version=${line#*=} ;;
		welcome=*) welcome=${line#*=} ;;
		snapshot=*) snapshot=${line#*=} ;;
		*) invalid_profile "unknown setting: ${line%%=*}" ;;
	esac
done < "$profile"

# The existing status page can display identity as HTML text.
case "$name" in
	''|*[!a-zA-Z0-9._\ -]*) invalid_profile 'name must use letters, numbers, spaces, dots, underscores, or hyphens' ;;
esac
case "$version" in
	''|*[!a-zA-Z0-9._-]*) invalid_profile 'version must use letters, numbers, dots, underscores, or hyphens' ;;
esac
case "$snapshot" in
	on|off) ;;
	*) invalid_profile 'snapshot must be on or off' ;;
esac

run_tool() {
	if command -v busybox >/dev/null 2>&1; then
		busybox "$@"
	else
		"$@"
	fi
}

run_tool mkdir -p "$NEXA_ROOT/run" "$NEXA_ROOT/log"
if [ "$snapshot" = on ]; then
	{
		printf '=== Nexa system snapshot ===\nnexa_root=%s\n' "$NEXA_ROOT"
		run_tool uname -a 2>/dev/null || true
		run_tool cat /proc/version 2>/dev/null || true
		run_tool free 2>/dev/null || true
		run_tool df -h "$NEXA_ROOT" 2>/dev/null || true
		run_tool ifconfig 2>/dev/null || true
	} > "$NEXA_ROOT/log/bootstrap-status.txt"
else
	printf 'snapshot=off\n' > "$NEXA_ROOT/log/bootstrap-status.txt"
fi

if command -v mktemp >/dev/null 2>&1; then
	identity_tmp=$(mktemp "$NEXA_ROOT/run/identity.XXXXXX")
else
	identity_tmp=$(busybox mktemp "$NEXA_ROOT/run/identity.XXXXXX")
fi
trap 'rm -f "$identity_tmp"' EXIT
printf 'name=%s\nversion=%s\nstage=bootstrap\nroot=%s\nsnapshot=%s\n' \
	"$name" "$version" "$NEXA_ROOT" "$snapshot" > "$identity_tmp"
mv -f "$identity_tmp" "$NEXA_ROOT/run/identity"
printf '%s\n' "$welcome"
