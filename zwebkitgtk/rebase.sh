#!/usr/bin/env bash
# Import a new upstream WebKitGTK release and re-apply the fork's paged-media patch series.
#   ./rebase.sh 2.54.5
# Steps: fetch+checksum the tarball, extract, apply patches/series/*.patch,
# report conflicts. Building/verify are separate (see build.sh / the test suite).
#
# NOTE: do not use `git apply` here. The extraction lives inside this git
# checkout, so git discovers the enclosing repository and `git apply --3way`
# can return success while writing nothing (it has no matching index blobs) —
# which reports every patch as "ok" on a tree that was never patched. GNU
# patch with --fuzz=0 is used instead: it fails loudly and leaves .rej files.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VER="${1:?usage: rebase.sh <webkitgtk-version>  e.g. 2.54.5}"

CACHE="$ROOT/cache"; mkdir -p "$CACHE"
TB="$CACHE/webkitgtk-$VER.tar.xz"
if [ ! -f "$TB" ]; then
  echo "downloading webkitgtk-$VER.tar.xz ..."
  curl -fsSL -o "$TB" "https://webkitgtk.org/releases/webkitgtk-$VER.tar.xz"
fi
SHA="$(sha256sum "$TB" | cut -d' ' -f1)"
grep -q "$SHA" "$ROOT/SHA256SUMS" || echo "$SHA  webkitgtk-$VER.tar.xz" >> "$ROOT/SHA256SUMS"
echo "sha256: $SHA"

WORK="$ROOT/build/webkitgtk-$VER"
rm -rf "$WORK"; mkdir -p "$ROOT/build"
tar xJf "$TB" -C "$ROOT/build"

echo "applying the paged-media patch series ..."
status=0
applied=0
for p in "$ROOT"/patches/series/*.patch; do
  if ( cd "$WORK" && patch -p1 -s --forward --fuzz=0 < "$p" >/dev/null ); then
    applied=$((applied + 1))
    echo "  ok   $(basename "$p")"
  else
    echo "  CONFLICT $(basename "$p") -> resolve under $WORK"
    status=1
  fi
done

rejects="$(find "$WORK" -name '*.rej' | wc -l | tr -d ' ')"
echo "applied $applied patch(es), $rejects reject(s)"

echo "$VER" > "$ROOT/PIN.new"
echo
echo "next:"
echo "  1. resolve conflicts (rejects under $WORK, see the .rej/.orig files)"
echo "  2. regenerate the series for the new base (see UPSTREAM.md)"
echo "  3. build + test:  BUILD_DIR=$WORK ninja -j8   (or ./build.sh with WEBKIT=$VER)"
echo "  4. on green:  mv PIN.new PIN; tag fork 'zwebkitgtk-$VER-r1' (a new upstream base starts at r1)"
[ "$rejects" -eq 0 ] || exit 1
exit $status
