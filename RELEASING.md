# Releasing ZWebKitGTK

ZWebKitGTK releases are source tags plus an optional build artifact (Docker
image / staged sysroot). This checklist keeps the library, its patches and
consumer pins consistent.

## Versioning

- Upstream base tag: `webkitgtk-<upstream-version>` (e.g. `webkitgtk-2.54.5`).
- Fork release tag: `zwebkitgtk-<upstream-version>-r<N>` (e.g.
  `zwebkitgtk-2.54.5-r2`). Increment `rN` for fork changes on the same upstream
  base; keep historical `webprint-*` tags/branches untouched.
- Update `zwebkitgtk/PIN` only when moving to a new upstream WebKitGTK stable.
- Image tag: `zwebkitgtk:<upstream-version>-gtk4-ON` (plus immutable
  `@sha256:…` digest when published); image manifest at
  `/usr/share/zwebkitgtk/version`.

## Preconditions and gates

1. **Series integrity.** `./zwebkitgtk/regen.sh --check` reports
   `up to date (N patches, X files, Y hunks)`; every patch applies to the
   pristine `PIN` tarball with `--fuzz=0`. After changing the series, run
   `./zwebkitgtk/regen.sh` and commit the aggregate + `MANIFEST.txt`.
2. **Upstream checks.** `./zwebkitgtk/check-upstream.sh` — decide whether to
   rebase to a newer stable; rebase work is done on `master` /
   `webprint/paged-media-2.54` and recorded in `zwebkitgtk/UPSTREAM.md`.
3. **Build.** `GTK4=ON ./zwebkitgtk/build.sh` succeeds (Docker, Ubuntu 24.04,
   GTK4/WebKit 6.0 ABI). If `JOBS` is constrained use `JOBS=2` etc. Verify
   `/usr/share/zwebkitgtk/version` in the image.
4. **Fork tests.** `./zwebkitgtk/test.sh` against the new image, in strict mode
   (the default), with zero FAIL lines, and once more with the WebKit sandbox on:
   `WEBKIT_SANDBOX=1 ./zwebkitgtk/test.sh`, with zero FAIL lines. The sandbox-on
   run needs a host whose Docker allows the container options `test.sh` adds
   (seccomp and apparmor unconfined, `SYS_ADMIN`, `NET_ADMIN`). CI's `image` job
   (manual dispatch) builds `zwebkitgtk/PIN` with `GTK4=ON` and runs the
   sandbox-off suite against it.
5. **C++ mutation patches** (if any) apply to the new tree
   (`./zwebkitgtk/test.sh --mutations --check-patches`), plus
   `./zwebkitgtk/test.sh --mutations --with-cpp` when a patch touched a file a
   mutant targets.
6. **Licensing.** No new third-party sources without updating `NOTICE.md` /
   consumer `THIRD_PARTY_NOTICES.md`; keep upstream license headers intact.

## Release steps

1. Update versions/notes:
   - `CHANGELOG.md` (new section, date, upstream base, patch/file/hunk counts);
   - `README.md` (release status table) and `SUPPORT.md` (supported releases);
   - `zwebkitgtk/README.md` / `zwebkitgtk/UPSTREAM.md` if branch/rebase notes changed.
2. Commit on `master`; keep `webprint/paged-media-2.54` at the release commit
   (`git push origin HEAD:refs/heads/webprint/paged-media-2.54`).
3. Tag: `git tag -a zwebkitgtk-<ver>-r<N> -m "ZWebKitGTK <ver> r<N>"` (ensure
   the tag contains the docs/tooling and the series-manifest state) and push
   tags + branches.
4. Publish artifacts if distributing:
   - Build image `zwebkitgtk:<ver>-gtk4-ON`, push to the container registry and
     record the immutable digest.
   - Attach/reference the corresponding source: this repository at the release
     tag plus the upstream tarball `webkitgtk-<ver>.tar.xz` matching
     `zwebkitgtk/SHA256SUMS`; include `NOTICE.md`/license texts and notes.
5. Update consumers:
   - `zipreport/pyzwebkitgtk`: bump the binding version if its API/behaviour
     changed; verify against the new library build.
6. Announce/close the corresponding upstream-drift issue; note any known
   limitations in `SUPPORT.md`.

## Release artifacts

| Artifact | Source | Notes |
|---|---|---|
| Source | git tag `zwebkitgtk-<ver>-r<N>` + upstream tarball (`PIN`/`SHA256SUMS`) | required for LGPL/BSD compliance; repo contains full patch series |
| Image | `zwebkitgtk/Dockerfile` / `build.sh` | `zwebkitgtk:<ver>-gtk4-ON`; `/build` contains the library/typelib/helpers; manifest in `/usr/share/zwebkitgtk/version` |
| Patch bundle | `zwebkitgtk/patches/series/` + aggregate + `MANIFEST.txt` | portable, reviewable delta |

## Rollback / security releases

- If a release regresses, mark it superseded in `SUPPORT.md`/`CHANGELOG.md`,
  keep its tag immutable, and publish the next `rN` with the fix; consumers pin
  the new tag or image digest.
- Security fixes follow the upstream WebKitGTK stable line; rebase onto the
  patched stable release, update `PIN`/`SHA256SUMS`, re-run all gates and release
  as a new `rN` (see [SECURITY.md](SECURITY.md)).
