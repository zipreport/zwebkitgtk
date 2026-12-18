#!/usr/bin/env bash
# Run the fork's paged-media tests against the fork's build image.
#   ./test.sh                                  # the whole suite
#   ./test.sh render/test_golden.py ...        # single modules (paths relative to tests/)
#   ./test.sh --mutations --check-patches      # do the C++ mutation patches apply? (host only)
#   ./test.sh --mutations --with-cpp [ARGS]    # run the C++ mutants (hours)
#   BASE_IMAGE=ghcr.io/zipreport/zwebkitgtk:2.54.5-r4 ./test.sh
#   WEBKIT_SANDBOX=1 ./test.sh                  # with WebKit's bubblewrap sandbox on
#     (a privileged container: seccomp/apparmor unconfined, SYS_ADMIN, NET_ADMIN)
# Needs a Docker daemon that can see this checkout's path (it is bind-mounted):
# not a remote DOCKER_HOST, not docker-in-docker.
# The container runs as root: WEBPRINT_UPDATE_GOLDEN=1 writes root-owned files
# into tests/fixtures/golden/ (fix with: sudo chown -R "$USER" zwebkitgtk/tests/fixtures).
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PIN="$(cat "$HERE/PIN")"
MODE="${1:-}"

usage() { echo "usage: $0 [render/test_x.py ...] | --mutations (--check-patches | --with-cpp [ARGS])" >&2; exit 2; }

case "$MODE" in
  --mutations) ;;
  -*) usage ;;
esac

if [ "$MODE" = "--mutations" ] && [[ " $* " == *" --check-patches "* ]]; then
  SRC="${WEBPRINT_FORK_SRC:-$HERE/..}"
  echo "src=$SRC"
  WEBPRINT_FORK_SRC="$SRC" exec python3 "$HERE/tests/mutation/run_mutations.py" --check-patches
fi

BASE_IMAGE="${BASE_IMAGE:-zwebkitgtk:${PIN}-gtk4-ON}"
TEST_IMAGE="zwebkitgtk-test:$(printf %s "$BASE_IMAGE" | tr -c 'A-Za-z0-9_.-' _)"

if ! docker run --rm "$BASE_IMAGE" grep -q '^USE_GTK4:BOOL=ON' /build/CMakeCache.txt; then
  echo "$BASE_IMAGE is not a GTK 4 build: build it with GTK4=ON" >&2
  exit 2
fi

if [ "${ALLOW_STALE_IMAGE:-}" != "1" ]; then
  stale=0
  if ! docker run --rm "$BASE_IMAGE" cat /src/webprint-paged-media-2.54.patch 2>/dev/null | cmp -s - "$HERE/patches/webprint-paged-media-2.54.patch"; then
    echo "$BASE_IMAGE: its patch series differs from this checkout's aggregate patch" >&2; stale=1
  fi
  up="$(docker run --rm "$BASE_IMAGE" sed -n 's/^upstream=//p' /usr/share/zwebkitgtk/version)"
  if [ "$up" != "$PIN" ]; then
    echo "$BASE_IMAGE: upstream=$up differs from PIN=$PIN" >&2; stale=1
  fi
  if [ "$stale" = 1 ]; then echo "set ALLOW_STALE_IMAGE=1 to run anyway" >&2; exit 2; fi
fi

docker build -q -f "$HERE/tests/Dockerfile" --build-arg BASE_IMAGE="$BASE_IMAGE" -t "$TEST_IMAGE" "$HERE/tests" >/dev/null
docker run --rm "$TEST_IMAGE" cat /usr/share/zwebkitgtk/version

EXTRA_ENV=()
# Sandbox on: the container needs namespaces, and the helper processes must be
# real files, because the sandbox does not mount /build, where the image's
# libexec symlinks point.
SANDBOX_ARGS=(-e WEBKIT_DISABLE_SANDBOX_THIS_IS_DANGEROUS=1)
ENTRY=()
if [ "${WEBKIT_SANDBOX:-0}" = "1" ]; then
  SANDBOX_ARGS=(-e WEBKIT_SANDBOX=1
                --security-opt seccomp=unconfined --security-opt apparmor=unconfined
                --cap-add SYS_ADMIN --cap-add NET_ADMIN)
  ENTRY=(sh -c 'd="$(sed -n "s/^LIBEXEC_INSTALL_DIR:PATH=//p" /build/CMakeCache.txt)" &&
    cp --remove-destination /build/bin/WebKitWebProcess /build/bin/WebKitNetworkProcess \
      /build/bin/WebKitGPUProcess "$d"/ && exec "$@"' sh)
fi
run() {
  local extra=()
  [ -n "${WEBPRINT_UPDATE_GOLDEN:-}" ] && extra+=(-e WEBPRINT_UPDATE_GOLDEN)
  [ -n "${WEBPRINT_PERF_CEILING_S:-}" ] && extra+=(-e WEBPRINT_PERF_CEILING_S)
  extra+=("${EXTRA_ENV[@]}")
  docker run --rm --init -v "$HERE/tests:/tests" -w /tests \
    -e GI_TYPELIB_PATH=/build:/usr/lib/x86_64-linux-gnu/girepository-1.0 \
    -e LD_LIBRARY_PATH=/build/lib -e WEBKIT_INJECTED_BUNDLE_PATH=/build/lib \
    -e WEBKIT_DISABLE_COMPOSITING_MODE=1 -e WEBKIT_DISABLE_DMABUF_RENDERER=1 \
    "${SANDBOX_ARGS[@]}" \
    -e LIBGL_ALWAYS_SOFTWARE=1 -e GSK_RENDERER=cairo -e GTK_A11Y=none \
    -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONUNBUFFERED=1 \
    -e WEBPRINT_STRICT_TESTS="${WEBPRINT_STRICT_TESTS:-1}" \
    "${extra[@]}" "$TEST_IMAGE" "${ENTRY[@]}" xvfb-run -a python3 "$@"
}

case "$MODE" in
  "")
    run /tests/run_all.py ;;
  --mutations)
    shift
    EXTRA_ENV=(-e "WEBPRINT_FORK_SRC=/src/webkitgtk-$PIN" -e "WEBPRINT_BUILD_CMD=ninja -C /build -j ${JOBS:-8}")
    run /tests/mutation/run_mutations.py "$@" ;;
  *)
    for p in "$@"; do
      [ -f "$HERE/tests/$p" ] || { echo "no such test: tests/$p" >&2; exit 2; }
    done
    rc=0
    for p in "$@"; do run "/tests/$p" || rc=1; done
    exit $rc ;;
esac
