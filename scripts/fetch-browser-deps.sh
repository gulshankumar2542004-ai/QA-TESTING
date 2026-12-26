#!/usr/bin/env bash
# Make Playwright's Chromium runnable on minimal Linux images without root.
#
# Why: many sandboxes/CI containers ship without libnss3, libgbm or the X11
# stack, and `playwright install-deps` needs sudo. This script downloads the
# Debian packages into ./runtime/sysroot using a non-root apt state directory.
# app/config.py then prepends that sysroot to LD_LIBRARY_PATH at startup.
#
# Usage: bash scripts/fetch-browser-deps.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APT_DIR="$ROOT/runtime/apt"
DEB_DIR="$ROOT/runtime/debs"
SYSROOT="$ROOT/runtime/sysroot"
mkdir -p "$APT_DIR"/{lists,cache,state} "$DEB_DIR" "$SYSROOT"

if [ ! -f "$APT_DIR/sources.list" ]; then
  printf 'deb [trusted=yes] http://archive.ubuntu.com/ubuntu noble main universe\ndeb [trusted=yes] http://archive.ubuntu.com/ubuntu noble-updates main universe\n' > "$APT_DIR/sources.list"
fi

OPTS=(
  "-o" "Dir::State::lists=$APT_DIR/lists"
  "-o" "Dir::Cache=$APT_DIR/cache"
  "-o" "Dir::State=$APT_DIR/state"
  "-o" "Dir::Etc::sourcelist=$APT_DIR/sources.list"
  "-o" "Dir::Etc::sourceparts=-"
  "-o" "APT::Get::List-Cleanup=0"
  "-o" "Debug::NoLocking=1"
)

PKGS=(
  libnss3 libnspr4 libgbm1 libdrm2 libxkbcommon0 libdbus-1-3
  libatk1.0-0t64 libatk-bridge2.0-0t64 libcups2t64 libasound2t64
  libx11-6 libxcomposite1 libxdamage1 libxfixes3 libxrandr2 libxext6
  libpango-1.0-0 libcairo2 fonts-liberation
)

echo "→ refreshing package index (non-root state dir)"
apt-get "${OPTS[@]}" update -qq || true

echo "→ resolving dependency closure"
apt-get "${OPTS[@]}" -s --no-install-recommends install "${PKGS[@]}" 2>/dev/null \
  | awk '/^Inst /{print $2}' | sort -u > "$DEB_DIR/packages.txt"

echo "→ downloading $(wc -l < "$DEB_DIR/packages.txt") packages"
(cd "$DEB_DIR" && xargs -a packages.txt -n 12 apt-get "${OPTS[@]}" download -qq) || true

echo "→ extracting into runtime/sysroot"
for deb in "$DEB_DIR"/*.deb; do
  [ -e "$deb" ] || continue
  dpkg-deb -x "$deb" "$SYSROOT"
done

echo "✓ done. Restart the server so LD_LIBRARY_PATH is applied."
