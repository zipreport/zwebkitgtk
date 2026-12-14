# ZWebKitGTK notices

ZWebKitGTK is a fork of WebKitGTK (WebKit), distributed under the same
licenses as the upstream project:

- WebCore and JavaScriptCore: LGPL-2.1-or-later
- WebKit/GTK API layer and parts of WTF: BSD-2-Clause

Corresponding source for a release is this repository at the release tag
(`zwebkitgtk-<webkitgtk-version>-rN`) together with the upstream WebKitGTK
tarball named in `PIN` and verified by `SHA256SUMS`. Binary artifacts produced
by `build.sh` embed the manifest at `/usr/share/zwebkitgtk/version` with the
upstream version and revision identifier.
