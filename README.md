# ZWebKitGTK

**ZWebKitGTK** is a library fork of [WebKitGTK](https://webkitgtk.org/) 6.0 with
native **CSS Paged Media** implemented in the WebKit print stack. It is a
patched WebKitGTK library — not a new ABI and not an application framework.

- **Library fork:** source, patches, build and release tooling in this repo.
- **Python bindings:** [`zipreport/pyzwebkitgtk`](https://github.com/zipreport/pyzwebkitgtk).

ZWebKitGTK keeps the upstream WebKitGTK 6.0 API/ABI (`libwebkitgtk-6.0.so.4`,
GI namespace `WebKit` 6.0, helper processes and injected bundle) so existing
WebKitGTK 6.0 code continues to load it unchanged.

## Release status

| | |
|---|---|
| Current release | **`zwebkitgtk-2.54.5-r4`** (fork revision 4) |
| Upstream base | WebKitGTK **2.54.5** (`webkitgtk-2.54.5`, tarball SHA-256 pinned) |
| Series | **71 patches**, 55 files, 126 hunks (aggregate in `zwebkitgtk/patches/`) |
| Supported configuration | Ubuntu 24.04 build container, **GTK 4 / WebKitGTK 6.0 ABI** (`GTK4=ON`) |
| License | LGPL-2.1-or-later (WebCore/JavaScriptCore) and BSD-2-Clause (WebKit/GTK API, parts of WTF) |

See [CHANGELOG.md](CHANGELOG.md) for release notes and
[SUPPORT.md](SUPPORT.md) for compatibility, limitations and troubleshooting.

## What the fork adds

Implemented natively in WebCore/WebKit's print path (not a JavaScript polyfill):

- **`@page` margin boxes** — all 16 boxes (corners, horizontal, rotated left/right),
  `counter(page)` / `counter(pages)`, box fonts/colours/alignment/sizing,
  `:first`, `:left`, `:right`, `:nth(An+B)`, `:blank`, and margin-box-only `@page` rules.
- **Page model** — named pages (`page: name`), arbitrary page sizes/orientation,
  `@page` cascade and declaration ordering fixes.
- **Running content** — `string-set` / `string()` with `first` / `start` / `last`,
  and `content: element(name)` running elements with styled runs, inline images,
  backgrounds, borders, gradients, nested boxes and fit/scaling.
- **Cross-references** — typed `target-counter(attr(href), page)` parsing and the
  element-id → page map; patch 0069 adds a measure-only first pass that skips
  page painting when only the map is needed.
- **Footnotes** — `float: footnote`, real inline calls and markers
  (`::footnote-call`, `::footnote-marker`), styled runs, inline images, author
  insets, `counter-reset: footnote`, `footnote-policy` parsing, page-bottom
  reservation, continuation parts, RTL/bidi note layout and base direction.
- **Writing modes** — vertical page layout, rotated margin boxes and vertical
  footnote areas.
- **Engine fixes** — WebKitGTK 2.54 API adaptation, margin-content hang, and
  print-path fixes carried by the series.

The complete, ordered change set is `zwebkitgtk/patches/series/`; the squashed
portable patch is `zwebkitgtk/patches/zwebkitgtk-paged-media-2.54.patch`.

## Repository layout

```
Source/…                     upstream WebKitGTK source snapshots + fork commits
zwebkitgtk/PIN               pinned upstream WebKitGTK release (2.54.5)
zwebkitgtk/SHA256SUMS        pinned upstream tarball checksums
zwebkitgtk/patches/          authoritative patch series, aggregate and MANIFEST
zwebkitgtk/Dockerfile        reproducible library image/sysroot build (GTK4 ABI)
zwebkitgtk/build.sh          docker build wrapper (fetches/verifies the tarball)
zwebkitgtk/rebase.sh         replay the series onto a new upstream tarball
zwebkitgtk/regen.sh          regenerate/verify aggregate + MANIFEST from series
zwebkitgtk/check-upstream.sh compare PIN with latest stable WebKitGTK
zwebkitgtk/UPSTREAM.md       upstream tracking, rebase history and port notes
zwebkitgtk/README.md         tooling details and versioning
README.md / SUPPORT.md / RELEASING.md / CHANGELOG.md / SECURITY.md
```

The `webkitgtk-<version>` tags are pristine upstream tarball snapshots; the
delta commits and fork release tags are on `master` and
`zwebkitgtk/paged-media-2.54`. See [RELEASING.md](RELEASING.md) for the release
process and [zwebkitgtk/UPSTREAM.md](zwebkitgtk/UPSTREAM.md) for branch details.

## Building

Requirements: Docker and ~25 GB free disk for the build image; about 50 MB for
the pinned upstream tarball (downloaded automatically if absent).

```sh
# from the repository root
GTK4=ON ./zwebkitgtk/build.sh
# -> image zwebkitgtk:2.54.5-gtk4-ON
```

The image builds the patched WebKitGTK into `/build` and records a manifest at
`/usr/share/zwebkitgtk/version` (`upstream=2.54.5`, revision, source URL).
`JOBS=2 GTK4=ON ./zwebkitgtk/build.sh` limits parallelism on memory-tight hosts.
`GTK4=OFF` builds the older GTK3 / WebKitGTK 4.1 ABI, but the fork's CI and
supported configuration use `GTK4=ON` (WebKitGTK 6.0).

Verify the patch series independently (applies from pristine tarball, aggregate
and manifest current):

```sh
./zwebkitgtk/regen.sh --check
```

### Using the built library

The build tree contains:

- `lib/libwebkitgtk-6.0.so*`, `lib/libjavascriptcoregtk-6.0.so*`
- `WebKit-6.0.typelib` (GI bindings)
- `bin/WebKitWebProcess`, `bin/WebKitNetworkProcess`, `bin/WebKitGPUProcess`
- `lib/libwebkitgtkinjectedbundle.so`

For an **installed** copy, place them on the standard library/typelib/helper
paths. For a **from-source/uninstalled** copy, stage the helper processes and
injected bundle where WebKitGTK looks for them:

```
$BUILD/bin/WebKit*Process          -> /usr/local/libexec/webkitgtk-6.0/
$BUILD/lib/libwebkitgtkinjectedbundle.so
                                   -> /usr/local/lib/webkitgtk-6.0/injected-bundle/
```

and point the environment at the build:

```sh
export GI_TYPELIB_PATH=$BUILD:/usr/lib/x86_64-linux-gnu/girepository-1.0
export LD_LIBRARY_PATH=$BUILD/lib
export WEBKIT_INJECTED_BUNDLE_PATH=$BUILD/lib
```

`WEBKIT_EXEC_PATH` is read only by a build configured with `-DDEVELOPER_MODE=ON`,
which the fork's image is not; otherwise WebKit finds the helper processes only
where they are staged above.

WebKit's bubblewrap sandbox stays on; in a container it needs user and network
namespaces, or `WEBKIT_DISABLE_SANDBOX_THIS_IS_DANGEROUS=1` with the container
providing the isolation (see pyzwebkitgtk's guide).

Headless use requires a display (e.g. `xvfb-run -a`). Untrusted documents should
run with network egress disabled (e.g. bubblewrap `--unshare-net`); see
[SECURITY.md](SECURITY.md).

### Python usage

Python code consumes the library through the separate
[`pyzwebkitgtk`](https://github.com/zipreport/pyzwebkitgtk) project:

```python
from pyzwebkitgtk import Policy, Renderer

with Renderer(Policy(timeout=60)) as r:
    r.render_html("<h1>Hello</h1>", "out.pdf")
```

## Known limitations

The full feature/gap reference is [PAGED_MEDIA.md](PAGED_MEDIA.md). Key
limitations are also tracked in [SUPPORT.md](SUPPORT.md#known-limitations) and
`zwebkitgtk/UPSTREAM.md`:

- `footnote-policy: line|block` parse and are accepted but currently behave like
  `auto` (no gateable difference in the current solver).
- Multi-column / tiled footnote shapes use the bottom-margin fallback; print
  forces a single column for body content.
- Multi-column content prints as one column; when it overflows a `height` or
  `max-height`, the document shrinks and part of it can be missing. Leave both
  unset on multi-column content (#10).
- Bottom margins below 8.5 mm use a scaled/truncated footnote fallback; very long
  notes with supported margins scale down (no minimum scale) or continue over up
  to four continuation parts.
- Upright typography inside vertical margin boxes is not implemented.
- `content: element()` reflows/scales the running subtree; detached subtree
  re-layout remains open.

## Documentation

- [PAGED_MEDIA.md](PAGED_MEDIA.md) — detailed CSS Paged Media support matrix and gaps.
- [SUPPORT.md](SUPPORT.md) — compatibility, runtime requirements, troubleshooting, limitations.
- [RELEASING.md](RELEASING.md) — release checklist, versioning, artifacts, licensing obligations.
- [CHANGELOG.md](CHANGELOG.md) — release history.
- [SECURITY.md](SECURITY.md) — security model and vulnerability reporting.
- [zwebkitgtk/README.md](zwebkitgtk/README.md) — tooling and artifact details.
- [zwebkitgtk/UPSTREAM.md](zwebkitgtk/UPSTREAM.md) — upstream pin, branches, rebase notes.
- [NOTICE.md](NOTICE.md) — license notices and corresponding-source statement.

## License

ZWebKitGTK is a modified WebKitGTK distribution, licensed under the same terms:
LGPL-2.1-or-later (WebCore, JavaScriptCore) and BSD-2-Clause (WebKit/GTK API
layer, parts of WTF). Redistributing binaries/images requires making the
corresponding source available and preserving upstream notices; see
[NOTICE.md](NOTICE.md). Upstream WebKitGTK is a project of the WebKit community;
ZWebKitGTK is not endorsed by or affiliated with the upstream project.
