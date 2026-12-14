#!/usr/bin/env bash
# Report whether a newer stable WebKitGTK release exists than our pin.
#   ./check-upstream.sh          # human output
#   ./check-upstream.sh --quiet  # exit 0 if up to date, 1 if a newer stable exists
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PIN="$(cat "$ROOT/PIN")"

# Stable = even minor (2.52, 2.54, ...); 2.53.x / 2.55.x are development.
LATEST="$(timeout 40 curl -fsSL https://webkitgtk.org/releases/ 2>/dev/null \
  | grep -oE 'webkitgtk-[0-9]+\.[0-9]+\.[0-9]+\.tar\.xz' \
  | sed 's/webkitgtk-//; s/\.tar\.xz//' | sort -uV \
  | awk -F. '$2 % 2 == 0' | tail -1)"

if [ "${1:-}" = "--quiet" ]; then
  [ -n "$LATEST" ] && [ "$LATEST" != "$PIN" ] && exit 1 || exit 0
fi
if [ "${1:-}" = "--latest" ]; then
  [ -n "$LATEST" ] || exit 1
  printf '%s\n' "$LATEST"
  exit 0
fi
echo "pinned:        $PIN"
echo "latest stable: ${LATEST:-<unknown>}"
if [ -n "$LATEST" ] && [ "$LATEST" != "$PIN" ]; then
  echo "-> update available: run ./rebase.sh $LATEST"
else
  echo "-> up to date"
fi
