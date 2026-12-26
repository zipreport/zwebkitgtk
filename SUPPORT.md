# Support

This page describes what is supported by ZWebKitGTK releases, the runtime
requirements, known limitations, and how to get help or report a problem.

## Supported releases

| Release tag | Upstream WebKitGTK | Status | Notes |
|---|---|---|---|
| `zwebkitgtk-2.54.6-r1` | 2.54.6 | **Supported** | 75 patches, 62 files, 142 hunks; upstream 2.54.6; patch 0073 (PDFs embed only the glyphs they use; needs `libharfbuzz-subset0` at runtime); patches 0074-0075 (fonts of footnotes and margin boxes, layout on the job's margins) |
| `zwebkitgtk-2.54.5-r6` | 2.54.5 | Superseded | 72 patches, 58 files, 132 hunks; patch 0072 (multi-column content no longer loses or cuts text in print); otherwise as r5 |
| `zwebkitgtk-2.54.5-r5` | 2.54.5 | Superseded | 71 patches, 55 files, 126 hunks; the environment variables `ZWEBKIT_TARGET_PAGES_FILE` and `ZWEBKIT_FOOTNOTE_DUMP` replace the old `WEBPRINT_*` names; otherwise as r4 |
| `zwebkitgtk-2.54.5-r4` | 2.54.5 | Superseded | 71 patches, 55 files, 126 hunks; patch 0071 (CSSOM edits next to an `@page` rule no longer abort the web process); otherwise as r3 |
| `zwebkitgtk-2.54.5-r3` | 2.54.5 | Superseded | 70 patches, 55 files, 125 hunks; patch 0070 (embedder `zwebkit-*` print settings, CSS `@page` size for the print job); the root-marker attribute is gone |
| `zwebkitgtk-2.54.5-r2` | 2.54.5 | Superseded | 69 patches, 52 files, 115 hunks; consumers that still set the root-marker attribute stay on r2 until they use `zwebkit-target-pages-only` |
| `zwebkitgtk-2.54.5-r1` | 2.54.5 | Superseded | 68 patches (the r2 patch set without 0069) |

The supported line is derived from an even-minor **WebKitGTK stable** release
(`PIN`). Security and bug fixes are expected to land forward on the current
supported release and on the next upstream-stable rebase; there is no backport
branches for superseded releases.

## Compatibility

| Component | Supported |
|---|---|
| ABI / API | WebKitGTK **6.0** (`libwebkitgtk-6.0.so.4`, GI namespace `WebKit` 6.0), GTK 4 |
| Build platform | Ubuntu 24.04 container (`zwebkitgtk/Dockerfile`), PATH/Docker build |
| Compiler / build | GCC 13, CMake, Ninja, Skia/PDF print backend (WebKitGTK default) |
| Optional ABI | GTK 3 / WebKitGTK 4.1 (`GTK4=OFF`) builds, but is not validated by the fork's tests/CI |
| Python bindings | `zipreport/pyzwebkitgtk` 0.4.0, which requires r4 or later (PyGObject + GTK 4 + WebKit 6.0 typelib) |

The fork does **not** change the WebKitGTK 6.0 ABI: soname, GI namespace,
helper process names, injected bundle path and `pkg-config` name stay compatible
with upstream. `zwebkitgtk` is the distribution/repository name.

## Runtime requirements

A built library needs:

- `libwebkitgtk-6.0.so*`, `libjavascriptcoregtk-6.0.so*`
- `WebKit-6.0.typelib` (GObject introspection)
- helper processes `WebKitWebProcess`, `WebKitNetworkProcess`, `WebKitGPUProcess`
- injected bundle `libwebkitgtkinjectedbundle.so`

For a **from-source/uninstalled** build, stage the helper processes and injected
bundle first (see the README):

- binaries → `/usr/local/libexec/webkitgtk-6.0/`
- injected bundle → `/usr/local/lib/webkitgtk-6.0/injected-bundle/`

Then set:

```sh
export GI_TYPELIB_PATH=<build>:/usr/lib/x86_64-linux-gnu/girepository-1.0
export LD_LIBRARY_PATH=<build>/lib
export WEBKIT_INJECTED_BUNDLE_PATH=<build>/lib
```

Headless rendering requires a display (`xvfb-run -a`). For untrusted documents,
run under a network sandbox (bubblewrap `--unshare-net`) and keep JavaScript
disabled in the consumer policy.

A built image records its identity in `/usr/share/zwebkitgtk/version`:

```
upstream=2.54.6
revision=zwebkitgtk-2.54.6-r1
source=https://github.com/zipreport/zwebkitgtk
```

### Fork-specific switches

| Variable / setting | Purpose |
|---|---|
| `ZWebKitPagedMedia` (WebCore setting, default `true`) | gates the fork's paged-media margin-box/footnote painting |
| `zwebkit-css-page-size` (print setting, bool) | apply the document's `@page` size/margins to the print job |
| `zwebkit-target-pages-only` (print setting, bool) | measure-only target-counter pass: dump the page map, paint blank pages |
| `zwebkit-target-pages-file` (print setting, path) | file for the element-id → page map (line format `id page`) of this print job |
| `ZWEBKIT_TARGET_PAGES_FILE=<path>` | debug fallback for the page-map file when the print setting is not set |

## Getting help and reporting problems

This is a preview library fork maintained by the zipreport project;
support is best-effort from the maintainers, with no SLA.

Open an issue in `zipreport/zwebkitgtk` with:

1. Release tag / commit (`git describe --tags --always`), upstream base (`PIN`),
   and patch series count (`regen.sh --check` output).
2. Environment: OS/container, `GTK4=ON/OFF`, compiler/build image, whether the
   library is installed or staged from `/build`.
3. A **minimal HTML + CSS reproducer** (or the generated PDF), expected vs actual
   result, and whether it reproduces with the upstream WebKitGTK build without
   the fork.
4. Relevant logs: `WEBKIT_DEBUG=Printing` for margin-box/footnote/target-map
   diagnostics; `ZWEBKIT_TARGET_PAGES_FILE` dump for target-counter issues.

For vulnerabilities, follow [SECURITY.md](SECURITY.md) instead of opening a
public issue.

## Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| `WebKitWebProcess` not found / blank page | Helper processes not staged (see the README; `WEBKIT_EXEC_PATH` is ignored unless built with `-DDEVELOPER_MODE=ON`); verify the three helper binaries exist in `/usr/local/libexec/webkitgtk-6.0/` |
| `Typelib file for namespace 'WebKit' not found` | `GI_TYPELIB_PATH` does not include the build directory or typelib is missing |
| Library load errors (ICUs, GTK) | `LD_LIBRARY_PATH` missing the build's `lib/`; use the build image (Ubuntu 24.04) rather than a mismatched host |
| JavaScript/Paged.js never finishes | Helper/injected-bundle mismatch between build and staged runtime; re-run staging from the same build tree |
| Margin boxes/footnotes missing | `ZWebKitPagedMedia` disabled, or a superseded/incorrect patch build; verify manifest/version |
| `target-counter()` leaves placeholders or is blank | Use the current release (`zwebkitgtk-2.54.6-r1`) and a consumer that performs the two-pass override (pyzwebkitgtk 0.4.0 `Renderer`); check the page-map dump |
| Footnotes scaled very small / truncated | Bottom margin below the supported 8.5 mm band, or a very long note with no minimum scale; see limitations below |

## Known limitations

The complete implemented-CSS and gap reference is
[PAGED_MEDIA.md](PAGED_MEDIA.md). Summary:

- `footnote-policy: line|block` are parsed and accepted but behave like `auto`
  in the current solver (no gateable difference measured).
- Multi-column and tiled footnote shapes fall back to the bottom-margin path;
  print forces one column for body layout.
- Multi-column content prints as one column.
- Footnote band scaling: at/above an 8.5 mm bottom margin a long note is scaled
  to fit (no minimum scale, logged); below 8.5 mm the tail is truncated. A
  supported note longer than a page continues for up to four continuation parts;
  non-convergent pagination falls back to the bottom margin.
- Upright typography inside vertical margin boxes (ruby/upright text inside
  rotated margin content) is not implemented; upright text in vertical page
  content is handled by WebKit layout.
- `content: element()` paints a reflowed/scaled copy of the running subtree;
  a detached full subtree re-layout remains open.
- `target-counter()` is two-pass by design (forward references are circular);
  pass 1 is measure-only, pass 2 reuses the loaded page in `pyzwebkitgtk`.
- Upstream WebKitGTK behaviour and limitations apply elsewhere.

## License and source availability

See [NOTICE.md](NOTICE.md) and [README.md](README.md#license). Distributing a
binary/image derived from this repository requires providing the corresponding
source (this repo at the release tag plus the upstream tarball named in
`zwebkitgtk/PIN` with `zwebkitgtk/SHA256SUMS`).
