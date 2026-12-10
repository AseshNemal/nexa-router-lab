#!/bin/sh
# Build a stageable tarball of Nexa Router OS for transfer after an authorized shell exists.
# Run on the lab Mac from the repository root or this directory.

set -eu

ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
OUT_DIR="${1:-$ROOT/dist}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ 2>/dev/null || echo local)"
NAME="nexa-router-os-${STAMP}.tar.gz"

mkdir -p "$OUT_DIR"
# Ensure ARM probe is built when the toolchain is available.
# Keep make/check chatter on stderr so stdout remains the tarball path only.
if command -v clang >/dev/null 2>&1 && command -v arm-none-eabi-ld >/dev/null 2>&1; then
	make -C "$ROOT" arm-check >&2
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

STAGE="$TMP/nexa"
mkdir -p "$STAGE/bin" "$STAGE/scripts" "$STAGE/admin/www" "$STAGE/docs" "$STAGE/etc"
cp "$ROOT/README.md" "$STAGE/"
cp "$ROOT/etc/nexa.conf" "$STAGE/etc/"
cp "$ROOT/scripts/"*.sh "$STAGE/scripts/"
cp "$ROOT/admin/"*.sh "$STAGE/admin/"
if [ -d "$ROOT/admin/www" ]; then
	# Preserve cgi-bin/ and other nested admin assets.
	cp -R "$ROOT/admin/www/." "$STAGE/admin/www/"
fi
cp "$ROOT/docs/"*.md "$STAGE/docs/" 2>/dev/null || true
if [ -f "$ROOT/bin/nexa-probe-arm32" ]; then
	cp "$ROOT/bin/nexa-probe-arm32" "$STAGE/bin/"
fi

# Normalize scripts to LF and mark executable in the tarball metadata via tar.
find "$STAGE" -name '*.sh' -exec chmod 755 {} \;
chmod 755 "$STAGE/bin/"* 2>/dev/null || true

tar -czf "$OUT_DIR/$NAME" -C "$TMP" nexa
echo "$OUT_DIR/$NAME"
