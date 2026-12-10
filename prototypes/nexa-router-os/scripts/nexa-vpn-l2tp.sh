#!/system/bin/busybox sh
# Nexa Router OS — stock xl2tpd helper (reuse vendor binary).
# Does not change SIM-lock or firmware. Requires authorized shell + approval
# before pointing at a real LNS.

set -eu

NEXA_ROOT="${NEXA_ROOT:-/data/nexa}"
VPN_DIR="$NEXA_ROOT/vpn"
# Offline 21.321 System/APP: xl2tpd-1.3.1 defaults to /etc/xl2tpd/xl2tpd.conf
# and starts PPP via /app/bin/pppd; System also ships /system/bin/pppc.
XL2TPD_BIN="${XL2TPD_BIN:-/system/bin/xl2tpd}"
PPPD_BIN="${PPPD_BIN:-/app/bin/pppd}"
STOCK_CONF_CANDIDATES="/etc/xl2tpd/xl2tpd.conf /etc/l2tp/l2tpd.conf"

usage() {
	echo "usage: $0 {prepare|status|note}" >&2
	echo "  prepare  write example xl2tpd.conf skeleton under $VPN_DIR" >&2
	echo "  status   show binary presence and any nexa vpn files" >&2
	echo "  note     print hardware-capability notes" >&2
}

cmd="${1:-status}"

case "$cmd" in
	prepare)
		mkdir -p "$VPN_DIR"
		cat > "$VPN_DIR/xl2tpd.conf.example" <<'EOF'
; Example only — do not enable without operator approval and a known LNS.
; Stock binary reads /etc/xl2tpd/xl2tpd.conf by default (xl2tpd-1.3.1).
; Prefer copying under /data/nexa/vpn and invoking:
;   xl2tpd -c /data/nexa/vpn/xl2tpd.conf
[global]
port = 1701

[lac nexa]
lns = 0.0.0.0
ppp debug = no
pppoptfile = /data/nexa/vpn/options.l2tpd.client
length bit = yes
EOF
		cat > "$VPN_DIR/options.l2tpd.client.example" <<'EOF'
ipcp-accept-local
ipcp-accept-remote
refuse-eap
noccp
noauth
idle 1800
mtu 1410
mru 1410
defaultroute
usepeerdns
debug
connect-delay 5000
EOF
		echo "nexa-vpn-l2tp: wrote examples under $VPN_DIR" >&2
		echo "nexa-vpn-l2tp: live SLT 21.333 WebUI reports vpn_enabled=0 / VPN APIs 100002" >&2
		echo "nexa-vpn-l2tp: stock APP still ships xl2tpd+pppd — use helpers after shell" >&2
		;;
	status)
		if [ -x "$XL2TPD_BIN" ]; then
			echo "xl2tpd:present:$XL2TPD_BIN"
		else
			echo "xl2tpd:missing"
		fi
		if [ -x "$PPPD_BIN" ]; then
			echo "pppd:present:$PPPD_BIN"
		else
			echo "pppd:missing:$PPPD_BIN"
		fi
		if [ -x /system/bin/pppc ]; then
			echo "pppc:present"
		else
			echo "pppc:missing"
		fi
		for conf in $STOCK_CONF_CANDIDATES; do
			if [ -f "$conf" ]; then
				echo "stock_conf:present:$conf"
			else
				echo "stock_conf:absent:$conf"
			fi
		done
		busybox ls -la "$VPN_DIR" 2>/dev/null || true
		;;
	note)
		cat <<'EOF'
Stock 21.321 image includes xl2tpd-1.3.1 (/system/bin/xl2tpd) + /app/bin/pppd
and /system/bin/pppc, plus L2TP WEBUI pages.
Default config paths in the binary: /etc/xl2tpd/xl2tpd.conf (and l2tp-secrets).
Live 21.333 reports vpn_enabled=0 and /api/vpn/* unsupported.
V2Ray/Xray are not in the extracted image.
Flash budget: userdata (~/data) is ~10 MiB; online is ~180 MiB.
A typical V2Ray ARM binary will not fit comfortably in userdata — prefer
stock xl2tpd, or stage under /online only after free-space checks and approval.
EOF
		;;
	*)
		usage
		exit 1
		;;
esac
