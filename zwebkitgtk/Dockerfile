# Reproducible WebKitGTK source build for the ZWebKitGTK fork.
#   docker build -f Dockerfile --build-arg GTK4=OFF -t zwebkitgtk .
# The source tarball must be present in ./cache (see build.sh).
FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive

# Build tools + the distro's WebKit dependency set (needs deb-src for build-dep).
RUN sed -i 's/^Types: deb$/Types: deb deb-src/' /etc/apt/sources.list.d/ubuntu.sources \
 && apt-get update \
 && apt-get install -y --no-install-recommends \
      build-essential cmake ninja-build ccache git python3 ruby perl \
      curl ca-certificates pkg-config xz-utils \
 && apt-get build-dep -y webkit2gtk \
 && rm -rf /var/lib/apt/lists/*

ARG WEBKIT=2.54.5
ARG ZWEBKIT_REVISION=dev
COPY zwebkitgtk/cache/webkitgtk-${WEBKIT}.tar.xz /src/
COPY zwebkitgtk/patches/zwebkitgtk-paged-media-2.54.patch /src/
RUN cd /src && tar xf webkitgtk-${WEBKIT}.tar.xz \
 && cd webkitgtk-${WEBKIT} && patch -p1 < ../zwebkitgtk-paged-media-2.54.patch \
 && mkdir -p /usr/share/zwebkitgtk \
 && printf 'upstream=%s\nrevision=%s\nsource=https://github.com/zipreport/zwebkitgtk\n' \
      "${WEBKIT}" "${ZWEBKIT_REVISION}" > /usr/share/zwebkitgtk/version
COPY NOTICE.md LICENSE LICENSE-BSD-2-Clause /usr/share/zwebkitgtk/

# GTK4=ON  -> libwebkitgtk-6.0   (GTK4 ABI)
# GTK4=OFF -> libwebkit2gtk-4.1  (GTK3 ABI, matches the current engine)
ARG GTK4=OFF
# Ninja parallelism. Unified WebCore translation units peak at ~1.5-2.5 GB per
# job, so lower this on memory-constrained builders (JOBS=2 ./build.sh).
ARG JOBS=8
ENV CCACHE_DIR=/ccache
RUN cmake -S /src/webkitgtk-${WEBKIT} -B /build -GNinja -DPORT=GTK \
      -DCMAKE_BUILD_TYPE=Release \
      -DCMAKE_C_COMPILER_LAUNCHER=ccache -DCMAKE_CXX_COMPILER_LAUNCHER=ccache \
      -DENABLE_DOCUMENTATION=OFF -DENABLE_MINIBROWSER=OFF \
      -DENABLE_SPEECH_SYNTHESIS=OFF -DUSE_LIBBACKTRACE=OFF \
      -DUSE_GTK4=${GTK4} \
 && ccache -M 20G \
 && ninja -C /build -j "${JOBS}"
