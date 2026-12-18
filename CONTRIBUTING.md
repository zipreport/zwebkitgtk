# Contributing to ZWebKitGTK

ZWebKitGTK is a patched library fork of WebKitGTK 6.0. Contributions are
welcome via issues and pull requests on this repository.

## Licensing of contributions

By contributing, you agree that your contributions are licensed under the
project's licenses (LGPL-2.1-or-later for WebCore/JavaScriptCore and BSD-2-Clause
for the WebKit/GTK API layer and parts of WTF), matching the files you modify.
Keep existing copyright and license headers intact.

## Development workflow

1. Read `zwebkitgtk/UPSTREAM.md` (upstream pin, branches, rebase procedure) and
   `PAGED_MEDIA.md` (implementation/gaps contract).
2. Patch-series changes live in `zwebkitgtk/patches/series/` and are generated
   from the fork commits; after changing the series or patches, run
   `./zwebkitgtk/regen.sh` and commit the aggregate + `MANIFEST.txt`.
3. Verify:
   ```sh
   bash -n zwebkitgtk/*.sh
   ./zwebkitgtk/regen.sh --check
   GTK4=ON ./zwebkitgtk/build.sh
   ```
   and run `./zwebkitgtk/test.sh` against the build before proposing a release
   (and once with `WEBKIT_SANDBOX=1`; see `RELEASING.md`).
4. Keep changes surgical: prefer additive files and localized parser/print
   edits over refactors, to keep upstream rebases cheap (see `UPSTREAM.md`).

## Reporting issues

Use the issue tracker with a minimal HTML/CSS reproducer, release tag, upstream
base, build configuration (`GTK4=ON/OFF`) and expected/actual results. See
`SUPPORT.md` and `SECURITY.md` for support/security reporting.

## Code of conduct

Participation is governed by the [Code of Conduct](CODE_OF_CONDUCT.md).
