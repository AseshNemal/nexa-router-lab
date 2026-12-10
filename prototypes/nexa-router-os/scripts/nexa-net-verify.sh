#!/system/bin/busybox sh
# Read-only networking proof for Nexa Router OS on an authorized shell.
# Does not change routes/firewall. Records LAN/WAN helper presence + optional
# ping when NEXA_NET_PING_HOST is set.

set -eu

NEXA_ROOT="${NEXA_ROOT:-/data/nexa}"
REPORT="$NEXA_ROOT/log/net-verify.txt"
PASS=0
FAIL=0

mkdir -p "$NEXA_ROOT/log"

ok() {
	echo "PASS:$1" | busybox tee -a "$REPORT"
	PASS=$((PASS + 1))
}

bad() {
	echo "FAIL:$1" | busybox tee -a "$REPORT"
	FAIL=$((FAIL + 1))
}

: > "$REPORT"
echo "nexa-net-verify $(date 2>/dev/null || echo unknown-time)" | busybox tee -a "$REPORT"

# Core networking tools (busybox applets and/or separate /system/bin tools).
# Offline 21.321: ifconfig/route are busybox applets; iptables is /system/bin/iptables.
for applet in ifconfig route; do
	if busybox which "$applet" >/dev/null 2>&1 || [ -x "/system/bin/$applet" ] || \
		busybox "$applet" --help >/dev/null 2>&1 || busybox 2>&1 | busybox grep -q "$applet"; then
		ok "applet_$applet"
	else
		bad "applet_$applet"
	fi
done
if [ -x /system/bin/iptables ] || busybox which iptables >/dev/null 2>&1 || \
	busybox iptables --help >/dev/null 2>&1; then
	ok "tool_iptables"
else
	bad "tool_iptables"
fi

# At least one bridge/LAN-looking interface
IFACES="$(busybox ifconfig 2>/dev/null || true)"
echo "$IFACES" >> "$REPORT"
case "$IFACES" in
	*br0*|*eth0*|*wl0*|*wlan0*|*usb0*)
		ok "lan_iface_present"
		;;
	*)
		bad "lan_iface_missing"
		;;
esac

# Stock L2TP preferred VPN path
if [ -x /system/bin/xl2tpd ] || [ -x /app/bin/pppd ] || command -v xl2tpd >/dev/null 2>&1; then
	ok "stock_l2tp_stack"
else
	bad "stock_l2tp_stack"
fi

# Optional V2Ray binary (absence is not a hard fail for base networking)
if [ -f "$NEXA_ROOT/v2ray/v2ray" ]; then
	ok "v2ray_binary_staged"
else
	ok "v2ray_optional_absent"
fi

# Optional reachability check (off by default)
if [ -n "${NEXA_NET_PING_HOST:-}" ]; then
	if busybox ping -c 1 -W 3 "$NEXA_NET_PING_HOST" >/dev/null 2>&1; then
		ok "ping_$NEXA_NET_PING_HOST"
	else
		bad "ping_$NEXA_NET_PING_HOST"
	fi
else
	ok "ping_skipped_set_NEXA_NET_PING_HOST"
fi

echo "SUMMARY:pass=$PASS fail=$FAIL" | busybox tee -a "$REPORT"
if [ "$FAIL" -gt 0 ]; then
	exit 1
fi
exit 0
