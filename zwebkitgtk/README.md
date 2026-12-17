# ZWebKitGTK tooling

This directory is the source-of-truth tooling for **ZWebKitGTK**, the patched
WebKitGTK 6.0 **library fork** with native CSS Paged Media (margin boxes, running
content, target-counter page map, footnotes, vertical writing). ZWebKitGTK is
just the library fork; consumers use it through the separate Python bindings
project [`zipreport/pyzwebkitgtk`](https://github.com/zipreport/pyzwebkitgtk)
(the WebPrint engine in `zipreport/webprint` pins the artifact via
`engine/webkit.lock`).

The rest of this repository is the WebKitGTK source snapshot history: each
`webkitgtk-<version>` tag is a pristine upstream tarball snapshot, and the
supported branch adds the logical delta commits on top of it. The `zwebkitgtk/`
directory carries the build, patch-series and release tooling.

## Layout

| Path | Purpose |
|---|---|
| `PIN` | pinned upstream WebKitGTK release (currently `2.54.5`) |
| `SHA256SUMS` | pinned upstream tarball checksum |
| `patches/series/*.patch` | authoritative 69-patch series |
| `patches/webprint-paged-media-2.54.patch` | squashed portable aggregate |
| `patches/MANIFEST.txt` | counts + file list of the aggregate |
| `build.sh` / `Dockerfile` | reproducible Docker image build (GTK4 ABI) |
| `regen.sh` | regenerate/verify aggregate + manifest from the series |
| `rebase.sh` | apply the series to a new upstream release (dry-run capable) |
| `check-upstream.sh` | compare `PIN` to the latest stable WebKitGTK release |
| `UPSTREAM.md` | pin, branches, rebase notes and verification gates |

`cache/` (upstream tarballs) and `build/` are local workspaces and are ignored.

## Versioning

- Upstream base tags: `webkitgtk-<version>` (e.g. `webkitgtk-2.54.5`).
- Fork releases: `zwebkitgtk-<version>-rN` (e.g. `zwebkitgtk-2.54.5-r2`).
  Historical `webprint-*` tags and branch names are retained for compatibility.
- The image records its manifest at `/usr/share/zwebkitgtk/version`
  (`upstream=...`, `revision=...`).

## Build

Place the pinned upstream tarball in `cache/` (or let `build.sh` fetch it) and:

```sh
GTK4=ON ./build.sh                  # builds zwebkitgtk:2.54.5-gtk4-ON
JOBS=8 GTK4=ON ./build.sh           # default ninja parallelism
```

Consumers use this image or its `/build` tree. The Python bindings project
(`zipreport/pyzwebkitgtk`) provides `scripts/setup-runtime.sh` to stage the
helper processes and injected bundle into the runtime container; the reference
consumer (`zipreport/webprint`) pins the release in `engine/webkit.lock`.

## Release/support docs

See the repository root for `README.md`, `PAGED_MEDIA.md`, `SUPPORT.md`,
`RELEASING.md`, `CHANGELOG.md` and `SECURITY.md`.

## Verifying

```sh
./regen.sh --check                  # series applies to pristine PIN, artifacts current
./check-upstream.sh                 # is a newer stable WebKitGTK available?
```

The paged-media tests and C++ mutation patches live in `tests/`. Run them with
`./test.sh` against the `GTK4=ON` image; see [`tests/README.md`](tests/README.md).

## License

WebCore and JavaScriptCore are **LGPL-2.1-or-later**; the WebKit/GTK API layer
and parts of WTF are **BSD-2-Clause**. ZWebKitGTK is a modified WebKitGTK
distribution; redistributing a binary/image requires making the corresponding
source (this repository plus the upstream tarball identified by `PIN`/
`SHA256SUMS`) available and preserving upstream notices. See the repository
root and the consumer's `THIRD_PARTY_NOTICES.md` / `docs/licensing-signoff.md`.
