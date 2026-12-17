# Test image: the fork's build image plus what the paged-media tests need.
#   docker build -f zwebkitgtk/tests/Dockerfile --build-arg BASE_IMAGE=zwebkitgtk:2.54.5-gtk4-ON -t zwebkitgtk-test:local zwebkitgtk/tests
ARG BASE_IMAGE=zwebkitgtk:2.54.5-gtk4-ON
FROM ${BASE_IMAGE}
RUN apt-get update \
 && apt-get install -y --no-install-recommends --no-upgrade \
      xvfb xauth dbus-x11 python3-gi python3-pip gir1.2-gtk-4.0 poppler-utils \
      libgl1-mesa-dri fonts-dejavu-core fonts-droid-fallback \
 && pip install --no-cache-dir --break-system-packages "pypdf==7.4.0" \
 && rm -rf /var/lib/apt/lists/*
# The build is not installed: WebKit finds its helper processes only under
# LIBEXEC_INSTALL_DIR (WEBKIT_EXEC_PATH is read in developer builds only).
# Symlinks, so a mutant rebuild of /build is picked up.
RUN d="$(sed -n 's/^LIBEXEC_INSTALL_DIR:PATH=//p' /build/CMakeCache.txt)" \
 && test -n "$d" && mkdir -p "$d" \
 && ln -sf /build/bin/WebKitWebProcess /build/bin/WebKitNetworkProcess /build/bin/WebKitGPUProcess "$d"/
