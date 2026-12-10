#!/bin/sh
# Host-side check that a stage tarball contains the on-device proof surfaces.
# Does not touch the physical router.

set -eu

ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
TARBALL="${1:-}"

if [ -z "$TARBALL" ]; then
	TARBALL="$(ls -1t "$ROOT/dist"/nexa-router-os-*.tar.gz 2>/dev/null | head -1 || true)"
fi
if [ -z "$TARBALL" ] || [ ! -f "$TARBALL" ]; then
	echo "usage: $0 [path/to/nexa-router-os-*.tar.gz]" >&2
	exit 2
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
tar -xzf "$TARBALL" -C "$TMP"

PASS=0
FAIL=0
ok() { echo "PASS:$1"; PASS=$((PASS + 1)); }
bad() { echo "FAIL:$1"; FAIL=$((FAIL + 1)); }

need() {
	if [ -e "$TMP/nexa/$1" ]; then
		ok "$1"
	else
		bad "$1"
	fi
}

need "bin/nexa-probe-arm32"
need "scripts/nexa-bootstrap.sh"
if grep -Fqs 'nexa-startup.sh' "$TMP/nexa/scripts/nexa-bootstrap.sh"; then
	need "etc/nexa.conf"
	need "scripts/nexa-startup.sh"
fi
need "scripts/nexa-install.sh"
need "scripts/nexa-verify-on-device.sh"
need "scripts/nexa-vpn-l2tp.sh"
need "scripts/nexa-net-custom.sh"
need "scripts/nexa-net-verify.sh"
need "scripts/nexa-choose-root.sh"
need "scripts/nexa-v2ray.sh"
need "scripts/nexa-persist.sh"
need "scripts/nexa-post-shell.sh"
need "scripts/nexa-fetch-install.sh"
need "scripts/nexa-channel-c-bootstrap.sh"
need "scripts/nexa-sim-snapshot.sh"
need "scripts/nexa-backup-on-device.sh"
need "scripts/nexa-apn-prepare.sh"
need "scripts/nexa-status.sh"
need "admin/nexa-admin.sh"
need "admin/www/index.html"
need "admin/www/cgi-bin/status.cgi"
need "admin/www/cgi-bin/vpn.cgi"
need "admin/www/cgi-bin/net.cgi"
need "admin/www/cgi-bin/sim.cgi"

# Freestanding probe should be ARM ELF32
if command -v python3 >/dev/null 2>&1 && [ -f "$ROOT/../../tools/check-arm-elf.py" ]; then
	if python3 "$ROOT/../../tools/check-arm-elf.py" "$TMP/nexa/bin/nexa-probe-arm32" >/dev/null; then
		ok "probe_arm_elf"
	else
		bad "probe_arm_elf"
	fi
fi

echo "SUMMARY:pass=$PASS fail=$FAIL tarball=$TARBALL"
if [ "$FAIL" -gt 0 ]; then
	exit 1
fi
exit 0
