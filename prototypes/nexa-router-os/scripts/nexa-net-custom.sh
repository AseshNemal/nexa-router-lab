#!/system/bin/busybox sh
# Custom networking helpers for Nexa Router OS (post-shell).
# Reuses stock busybox iptables/ifconfig. No NV / SIM-lock / firmware writes.

set -eu

NEXA_ROOT="${NEXA_ROOT:-/data/nexa}"
NET_DIR="$NEXA_ROOT/net"

usage() {
	echo "usage: $0 {status|prepare-nat|note}" >&2
	echo "  status       show interfaces and filter table summary" >&2
	echo "  prepare-nat  write an example LAN NAT snippet (not applied)" >&2
	echo "  note         hardware / capability notes" >&2
}

cmd="${1:-status}"

case "$cmd" in
	status)
		busybox ifconfig 2>/dev/null || true
		echo "---"
		busybox ip route 2>/dev/null || busybox route -n 2>/dev/null || true
		echo "---"
		busybox iptables -t nat -L -n 2>/dev/null || echo "iptables-nat:unavailable"
		;;
	prepare-nat)
		mkdir -p "$NET_DIR"
		cat > "$NET_DIR/nat-masquerade.example.sh" <<'EOF'
#!/system/bin/busybox sh
# EXAMPLE ONLY — do not run without approval and a known uplink iface.
# Typical pattern after an L2TP PPP interface comes up:
#   WAN=ppp0
#   LAN=br0
# busybox iptables -t nat -A POSTROUTING -o "$WAN" -j MASQUERADE
# busybox iptables -A FORWARD -i "$LAN" -o "$WAN" -j ACCEPT
# busybox iptables -A FORWARD -i "$WAN" -o "$LAN" -m state --state RELATED,ESTABLISHED -j ACCEPT
echo "edit WAN/LAN then apply rules manually after approval" >&2
EOF
		chmod 755 "$NET_DIR/nat-masquerade.example.sh"
		echo "nexa-net-custom: wrote $NET_DIR/nat-masquerade.example.sh" >&2
		;;
	note)
		cat <<'EOF'
Custom networking on Hi6921 stock userspace:
- Prefer stock xl2tpd/pppc for VPN tunnels (scripts/nexa-vpn-l2tp.sh).
- busybox iptables is available for NAT/FORWARD once a tunnel iface exists.
- V2Ray/Xray: not in image; userdata (~10 MiB) is usually too small for a
  full proxy binary — stage under /online only after free-space + approval.
- Do not rewrite stock firewall until rollback and shell supervision are ready.
EOF
		;;
	*)
		usage
		exit 1
		;;
esac
