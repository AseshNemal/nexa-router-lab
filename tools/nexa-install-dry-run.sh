#!/bin/sh
# Host dry-run of the on-device install entry without touching the router.
# Builds a fake busybox + stock L2TP stubs so scripts can run under macOS/Linux.

set -eu

ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
NEXA_OS="$ROOT/prototypes/nexa-router-os"
OUT="${1:-$ROOT/.local/nexa-install-dry-run}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ 2>/dev/null || echo local)"

rm -rf "$OUT"
mkdir -p "$OUT/fake-root/system/bin" "$OUT/fake-root/app/bin" "$OUT/stage" "$OUT/bin"

# Fake busybox that implements applets used by Nexa scripts.
cat > "$OUT/bin/busybox" <<'EOF'
#!/bin/sh
cmd="$1"
shift || true
case "$cmd" in
	sh) exec /bin/sh "$@" ;;
	tee) exec tee "$@" ;;
	cat) exec cat "$@" ;;
	cp) exec cp "$@" ;;
	ls) exec ls "$@" ;;
	mkdir) exec mkdir "$@" ;;
	chmod) exec chmod "$@" ;;
	kill) exec kill "$@" ;;
	grep) exec grep "$@" ;;
	awk) exec awk "$@" ;;
	sed) exec sed "$@" ;;
	tail) exec tail "$@" ;;
	uname) exec uname "$@" ;;
	free) echo "Mem: fake" ;;
	df)
		# Report plenty of free KiB on /data and /online for choose-root.
		if [ "${1:-}" = "-k" ]; then
			echo "Filesystem 1K-blocks Used Available Use% Mounted"
			echo "fake 102400 1024 101376 1% ${2:-/}"
		else
			echo "Filesystem Size Used Avail Use% Mounted"
			echo "fake 100M 1M 99M 1% ${2:-/}"
		fi
		;;
	ifconfig) echo "br0: fake" ;;
	which) command -v "$@" ;;
	httpd) echo "busybox httpd stub"; exit 0 ;;
	wget|tftp|tar|iptables|route|nc)
		echo "busybox $cmd stub"
		exit 0
		;;
	--help|help|"")
		echo "busybox fake: httpd wget tftp tar iptables ifconfig nc"
		;;
	*)
		# Some scripts call `busybox applet --help` for presence checks.
		echo "busybox:$cmd"
		;;
esac
EOF
chmod 755 "$OUT/bin/busybox"

# Stock VPN binary stubs expected by verify.
: > "$OUT/fake-root/system/bin/xl2tpd"
: > "$OUT/fake-root/system/bin/pppc"
: > "$OUT/fake-root/app/bin/pppd"
chmod 755 "$OUT/fake-root/system/bin/xl2tpd" "$OUT/fake-root/system/bin/pppc" "$OUT/fake-root/app/bin/pppd"

# Stage latest tarball (build if needed).
TARBALL="$(ls -1t "$NEXA_OS/dist"/nexa-router-os-*.tar.gz 2>/dev/null | head -1 || true)"
if [ -z "$TARBALL" ]; then
	TARBALL="$(sh "$NEXA_OS/scripts/build-stage-tarball.sh")"
fi
tar -xzf "$TARBALL" -C "$OUT/stage"

# Device scripts use #!/system/bin/busybox — map that path into the dry-run tree.
mkdir -p "$OUT/system/bin"
ln -sf "$OUT/bin/busybox" "$OUT/system/bin/busybox"
# Also expose under the absolute path the shebang expects when we bind via PREFIX.
mkdir -p "$OUT/prefix/system/bin"
ln -sf "$OUT/bin/busybox" "$OUT/prefix/system/bin/busybox"

rewrite_shebangs() {
	dir="$1"
	find "$dir" -type f \( -name '*.sh' -o -name '*.cgi' \) -print0 2>/dev/null | while IFS= read -r -d '' f; do
		# Force host execution through our busybox wrapper.
		sed -i.bak '1s|^#!.*busybox.*|#!'"$OUT/bin/busybox"' sh|' "$f" 2>/dev/null || \
			sed -i '' '1s|^#!.*busybox.*|#!'"$OUT/bin/busybox"' sh|' "$f"
		rm -f "$f.bak"
	done
}
rewrite_shebangs "$OUT/stage/nexa"

export PATH="$OUT/bin:$OUT/fake-root/system/bin:$OUT/fake-root/app/bin:$PATH"
export NEXA_ROOT="$OUT/install-root"
mkdir -p "$NEXA_ROOT"

# Point choose-root at writable host paths via env.
export NEXA_DATA_ROOT="$OUT/install-root"
export NEXA_ONLINE_ROOT="$OUT/install-root-online"
export NEXA_ROOT="$OUT/install-root"
export NEXA_ALLOW_HOST_ROOT=1

run_bb() {
	"$OUT/bin/busybox" sh "$@"
}

# Host cannot execute ARM ELF — stub probe before install/verify.
cat > "$OUT/stage/nexa/bin/nexa-probe-arm32" <<'EOF'
#!/bin/sh
echo "Nexa Router OS probe (host dry-run stub)"
EOF
chmod 755 "$OUT/stage/nexa/bin/nexa-probe-arm32"

run_bb "$OUT/stage/nexa/scripts/nexa-install.sh"
rewrite_shebangs "$NEXA_ROOT"

# Ensure stub probe survives install copy and re-verify cleanly.
cat > "$NEXA_ROOT/bin/nexa-probe-arm32" <<'EOF'
#!/bin/sh
echo "Nexa Router OS probe (host dry-run stub)"
EOF
chmod 755 "$NEXA_ROOT/bin/nexa-probe-arm32"
rewrite_shebangs "$NEXA_ROOT"

NEXA_ROOT="$NEXA_ROOT" run_bb "$NEXA_ROOT/scripts/nexa-verify-on-device.sh" \
	> "$NEXA_ROOT/log/dry-run-verify.txt" 2>&1 || true

REPORT="$OUT/dry-run-report.txt"
{
	echo "nexa-install-dry-run $STAMP"
	echo "tarball=$TARBALL"
	echo "root=$NEXA_ROOT"
	echo "--- identity ---"
	cat "$NEXA_ROOT/run/identity" 2>/dev/null || echo "missing identity"
	echo "--- verify ---"
	tail -n 30 "$NEXA_ROOT/log/dry-run-verify.txt" 2>/dev/null || true
	echo "--- tree ---"
	find "$NEXA_ROOT" -type f | sort
} > "$REPORT"

echo "$REPORT"
if grep -q "SUMMARY:pass=" "$NEXA_ROOT/log/dry-run-verify.txt" && \
   grep -q "fail=0" "$NEXA_ROOT/log/dry-run-verify.txt"; then
	echo "DRY-RUN:PASS" >&2
	exit 0
fi
echo "DRY-RUN:FAIL" >&2
exit 1
