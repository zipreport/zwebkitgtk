# ZWebKitGTK notices

ZWebKitGTK is a fork of WebKitGTK (WebKit), distributed under the same
licenses as the upstream project:

- WebCore and JavaScriptCore: LGPL-2.1-or-later
- WebKit/GTK API layer and parts of WTF: BSD-2-Clause

License texts are included at the repository root and in built images:

- `LICENSE` — GNU LGPL-2.1-or-later (WebCore, JavaScriptCore)
- `LICENSE-BSD-2-Clause` — BSD-2-Clause (WebKit/GTK API layer and parts of WTF)
- upstream per-component notices/licenses remain under `Source/` (for example
  `Source/WebCore/LICENSE-LGPL-2.1`, `LICENSE-APPLE`, and `Source/ThirdParty/*`)

Corresponding source for a release is this repository at the release tag
(`zwebkitgtk-<webkitgtk-version>-rN`) together with the upstream WebKitGTK
tarball named in `PIN` and verified by `SHA256SUMS`. Binary artifacts produced
by `build.sh` include the manifest at `/usr/share/zwebkitgtk/version` and the
license/notice files under `/usr/share/zwebkitgtk/`.
