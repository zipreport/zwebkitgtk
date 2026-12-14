#!/usr/bin/env bash
# Build the pinned WebKitGTK source in Docker. Reproducible, no host root.
#   ./build.sh              # GTK4=OFF (4.1 ABI, matches the engine)
#   GTK4=ON ./build.sh      # 6.0 ABI
#   DEBUG=1 ./build.sh      # start a persistent container with the tree mounted
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
WEBKIT="$(cat "$HERE/PIN")"
TARBALL="cache/webkitgtk-${WEBKIT}.tar.xz"
GTK4="${GTK4:-OFF}"
JOBS="${JOBS:-8}"

if [ ! -f "$HERE/$TARBALL" ]; then
  echo "missing $TARBALL; fetching..." >&2
  mkdir -p "$HERE/cache"
  curl -fsSL -o "$HERE/$TARBALL" "https://webkitgtk.org/releases/webkitgtk-${WEBKIT}.tar.xz"
fi

# Verify the pinned tarball (supply-chain).
if [ -f "$HERE/SHA256SUMS" ]; then
  expected="$(grep "  $(basename "$TARBALL")\$" "$HERE/SHA256SUMS" | awk '{print $1}')"
  if [ -z "$expected" ]; then
    echo "no checksum pinned for $TARBALL in SHA256SUMS" >&2
    exit 1
  fi
  actual="$(sha256sum "$HERE/$TARBALL" | awk '{print $1}')"
  if [ "$actual" != "$expected" ]; then
    echo "checksum mismatch for $TARBALL" >&2
    exit 1
  fi
fi

if [ "${DEBUG:-0}" = "1" ]; then
  # Persistent container so configure/build can be iterated and logged.
  docker rm -f webkit-build 2>/dev/null || true
  docker run -d --name webkit-build \
    -v "$HERE/$TARBALL:/cache/$(basename "$TARBALL"):ro" \
    -v "$HERE/build:/build" \
    ubuntu:24.04 sleep infinity
  echo "container 'webkit-build' running; exec into it, e.g.:"
  echo "  docker exec -it webkit-build bash"
  exit 0
fi

REVISION="${ZWEBKIT_REVISION:-$(git -C "$ROOT" describe --tags --always 2>/dev/null || echo dev)}"
docker build -f "$HERE/Dockerfile" --build-arg GTK4="$GTK4" --build-arg WEBKIT="$WEBKIT" \
  --build-arg JOBS="$JOBS" --build-arg ZWEBKIT_REVISION="$REVISION" \
  -t "zwebkitgtk:${WEBKIT}-gtk4-${GTK4}" "$ROOT"
echo "built image zwebkitgtk:${WEBKIT}-gtk4-${GTK4} (revision ${REVISION})"
