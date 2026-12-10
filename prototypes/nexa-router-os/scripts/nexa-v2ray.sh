#!/system/bin/busybox sh
# Optional V2Ray/Xray staging helper. Stock firmware has no V2Ray binary.
# Stages under NEXA_ROOT only when an operator-supplied ARM binary fits free
# space. Prefer /online/nexa (not 10 MiB userdata). Never downloads payloads.

set -eu

NEXA_ROOT="${NEXA_ROOT:-/data/nexa}"
V2RAY_DIR="$NEXA_ROOT/v2ray"
# Rough userdata-safe ceiling; force /online (or larger free space) for real bins.
# Default 40 MiB free — a static ARM v2ray binary is ~35 MiB; override if needed.
MIN_FREE_KIB="${NEXA_V2RAY_MIN_FREE_KIB:-40960}"
BIN_SRC="${NEXA_V2RAY_BIN:-}"

usage() {
	echo "usage: $0 {prepare|status|note}" >&2
	echo "  prepare  stage config skeleton; copy \$NEXA_V2RAY_BIN if set and space OK" >&2
	echo "  status   show staged files and free space" >&2
	echo "  note     print fit / policy notes" >&2
}

parent_avail_kib() {
	busybox df -k "$NEXA_ROOT" 2>/dev/null | busybox awk 'NR==2 {print $4; exit}'
}

cmd="${1:-status}"

case "$cmd" in
	prepare)
		mkdir -p "$V2RAY_DIR"
		cat > "$V2RAY_DIR/config.json.example" <<'EOF'
{
  "log": { "loglevel": "warning" },
  "inbounds": [],
  "outbounds": [
    {
      "protocol": "freedom",
      "tag": "direct"
    }
  ]
}
EOF
		avail="$(parent_avail_kib || echo 0)"
		case "$avail" in
			''|*[!0-9]*) avail=0 ;;
		esac
		if [ -n "$BIN_SRC" ]; then
			if [ ! -f "$BIN_SRC" ]; then
				echo "nexa-v2ray: NEXA_V2RAY_BIN not found: $BIN_SRC" >&2
				exit 1
			fi
			if [ "$avail" -lt "$MIN_FREE_KIB" ]; then
				echo "nexa-v2ray: refuse copy — need >= ${MIN_FREE_KIB} KiB free (have ${avail})" >&2
				echo "nexa-v2ray: set NEXA_ROOT=/online/nexa or free space, then retry" >&2
				exit 1
			fi
			busybox cp -f "$BIN_SRC" "$V2RAY_DIR/v2ray" 2>/dev/null || cp -f "$BIN_SRC" "$V2RAY_DIR/v2ray"
			chmod 755 "$V2RAY_DIR/v2ray"
			echo "nexa-v2ray: staged binary at $V2RAY_DIR/v2ray" >&2
		else
			echo "nexa-v2ray: wrote config example only (set NEXA_V2RAY_BIN to stage a binary)" >&2
		fi
		echo "nexa-v2ray: root=$NEXA_ROOT free_kib=$avail" >&2
		;;
	status)
		echo "root=$NEXA_ROOT"
		echo "dir=$V2RAY_DIR"
		avail="$(parent_avail_kib || echo unknown)"
		echo "parent_avail_kib=$avail"
		echo "min_free_kib=$MIN_FREE_KIB"
		if [ -x "$V2RAY_DIR/v2ray" ] || [ -f "$V2RAY_DIR/v2ray" ]; then
			echo "binary:present:$V2RAY_DIR/v2ray"
		else
			echo "binary:absent"
		fi
		if [ -f "$V2RAY_DIR/config.json" ]; then
			echo "config:present"
		elif [ -f "$V2RAY_DIR/config.json.example" ]; then
			echo "config:example_only"
		else
			echo "config:absent"
		fi
		busybox ls -la "$V2RAY_DIR" 2>/dev/null || true
		;;
	note)
		cat <<'EOF'
V2Ray/Xray are not present in the extracted 21.321 System/APP image.
Stock VPN path is xl2tpd (scripts/nexa-vpn-l2tp.sh) when vpn_enabled permits.
userdata (~/data) is ~10 MiB — a typical ARM V2Ray binary will not fit.
Lab host may keep a free v2fly linux-arm32-v7a build under
  .local/v2ray-arm32/v2ray  (see MANIFEST.json; ~36 MiB static ARM ELF32).
After shell + TFTP into /online:
  NEXA_ROOT=/online/nexa NEXA_V2RAY_BIN=/online/v2ray \
    sh scripts/nexa-v2ray.sh prepare
This helper never downloads binaries and never starts a tunnel without an
operator-supplied config.json (copy from config.json.example first).
EOF
		;;
	*)
		usage
		exit 1
		;;
esac
