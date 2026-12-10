#!/system/bin/busybox sh
# Prepare APN / dial-up notes after an official SIM unlock (or SLT SIM).
# Does not call WebUI unlock APIs, does not write NV, does not change live APN
# unless NEXA_APN_APPLY=1 and stock tools are present (still no SIM-lock writes).

set -eu

NEXA_ROOT="${NEXA_ROOT:-/data/nexa}"
APN_DIR="$NEXA_ROOT/net/apn"
mkdir -p "$APN_DIR"

usage() {
	echo "usage: $0 {prepare|status|note}" >&2
}

cmd="${1:-prepare}"

case "$cmd" in
	prepare)
		cat > "$APN_DIR/profiles.example.txt" <<'EOF'
# Example only — fill from the operator after official unlock / SLT SIM.
# Prefer stock WebUI Mobile Network / APN pages when available.
#
# profile=slt-fw
# plmn=41312
# apn= (carrier-provided)
# ip_type=IPV4V6
# auth=NONE
# bands=TDD_B38_B40
#
# profile=dialog-hbb-tdd
# plmn=
# apn=
# bands=TDD_B38_B40
#
# Avoid arbitrary FDD phone APNs (e.g. Mobitel 413-01) on this CPE class.
EOF
		cat > "$APN_DIR/README.txt" <<'EOF'
After SimLockEnable=0 (official code) or with an SLT-authorized SIM:
1. Prefer stock WebUI to set APN / connect.
2. Record working values here for Nexa status / backup.
3. scripts/nexa-net-verify.sh proves LAN helpers; WAN needs a registered cell.
4. Never submit verify-simlock from Nexa scripts.
EOF
		echo "nexa-apn-prepare: wrote examples under $APN_DIR" >&2
		;;
	status)
		echo "root=$NEXA_ROOT"
		echo "dir=$APN_DIR"
		busybox ls -la "$APN_DIR" 2>/dev/null || true
		if [ -r /proc/gAppStartMode ]; then
			echo "gAppStartMode=$(busybox cat /proc/gAppStartMode | busybox tr -d '\n\r')"
		fi
		;;
	note)
		cat <<'EOF'
B310s-925 (SLT SKU) stock operatorlist is PLMN 41312.
Public RF class: TDD B38/B40. Post-unlock multi-operator is TDD fixed-wireless
first; FDD phone SIMs remain a poor match.
EOF
		;;
	*)
		usage
		exit 1
		;;
esac
