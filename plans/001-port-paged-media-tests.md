# Plan 001: Test the fork's paged-media series in this repository, against the fork's own build image

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, update the status row for this plan
> in `plans/README.md` — unless a reviewer dispatched you and told you they
> maintain the index. If you were dispatched by a reviewer, or the index lives
> in a checkout you cannot write to, skip it and say so in your report.
>
> **Drift check (run first)**: `git diff --stat 13e0e76f..HEAD -- zwebkitgtk/ .github/workflows/verify.yml CONTRIBUTING.md RELEASING.md CHANGELOG.md`
> **This is empty whenever you were branched at the planned-at SHA — which a
> dispatched executor normally is, so an empty result proves nothing.** The
> substantive check is the next sentence: read the "Current state" excerpts
> against the live files yourself. Do that whether or not the diff is empty.
> If any in-scope file changed since this plan was written, compare the
> "Current state" excerpts against the live code before proceeding; on a
> mismatch, treat it as a STOP condition. The source of the tests is a second
> repository (webprint, see below): also check that it is at commit `936c079`
> (`git -C "$WEBPRINT" rev-parse --short HEAD`); if not, check out that commit
> in a separate worktree and copy from there.

## Status

- **Priority**: P1
- **Effort**: L
- **Risk**: MED
- **Depends on**: none
- **Category**: tests
- **Planned at**: commit `13e0e76f`, 2026-12-15
- **Premise verified**: 2026-12-16, by coding:review-plan

## Why this matters

ZWebKitGTK is a 70-patch WebKitGTK 2.54.5 fork that implements CSS Paged Media
(margin boxes, `string-set`/`element()`, named pages, footnotes,
`target-counter` page map, vertical writing, embedder print settings). This
repository has **no tests**: its CI checks only shell syntax and that the patch
series regenerates. Every behavioural test of the fork lives in the consumer
repository `zipreport/webprint`, and `CONTRIBUTING.md`/`RELEASING.md` tell
contributors to run that suite before a release. That suite **can no longer
run**. It drives the fork through `webkit_engine.WebKitEngine`, which is a shim
onto `pyzwebkitgtk.engine`. pyzwebkitgtk 0.3.0 deleted that module, so
`import webkit_engine` fails. The suite has also never been run against
release r3 (its lock pins r2, 69 patches). The result is that a fork release
today is not tested at all.

After this plan:

- the fork-behaviour suites run from this repository with one command, against
  the image `build.sh` produces;
- the fork's C++ mutation patches can be checked against the tree and run;
- the release docs point at the new suite and no longer at webprint.

## Current state

### This repository (zwebkitgtk, `13e0e76f`)

- **Layout.** The repository root is the patched WebKitGTK source tree
  (`Source/`, `Tools/`, `CMakeLists.txt`). Everything the fork adds lives under
  `zwebkitgtk/`:
  - `Dockerfile`, `build.sh`, `regen.sh`, `rebase.sh`, `check-upstream.sh`;
  - `PIN` (`2.54.5`), `patches/series/0001…0070-*.patch` and the aggregate
    `patches/webprint-paged-media-2.54.patch`.

  Keep new files under `zwebkitgtk/` too. `CONTRIBUTING.md` step 4: "Keep
  changes surgical: prefer additive files … to keep upstream rebases cheap".
- **No tests anywhere.** `zwebkitgtk/README.md:67`: "Paged-media integration
  tests live in the consumer repository (`zipreport/webprint`)."
- **`zwebkitgtk/build.sh:48-50`** builds and tags the image:
  ```sh
  docker build -f "$HERE/Dockerfile" --build-arg GTK4="$GTK4" --build-arg WEBKIT="$WEBKIT" \
  ...
    -t "zwebkitgtk:${WEBKIT}-gtk4-${GTK4}" "$ROOT"
  ```
  With `GTK4=ON` the tag is `zwebkitgtk:2.54.5-gtk4-ON`. The published release
  image is `ghcr.io/zipreport/zwebkitgtk:2.54.5-r<N>`. r3 is published as
  `ghcr.io/zipreport/zwebkitgtk:2.54.5-r3` (digest
  `sha256:ac7ac5861c8c256f76dad7cdb393434f4f9a74ff7e6118ac30f7cbdafc5c9ba6`);
  on the planning machine both it and r2 are present locally.
- **`zwebkitgtk/Dockerfile`** (Ubuntu 24.04, single stage):
  - the source is unpacked and patched at `/src/webkitgtk-${WEBKIT}`;
  - it is built with `cmake -B /build -GNinja ... -DUSE_GTK4=${GTK4}`, then
    `ninja -C /build`, using ccache (`CCACHE_DIR=/ccache`);
  - it writes `/usr/share/zwebkitgtk/version` (`upstream=`, `revision=`,
    `source=`).

  So the image holds the source tree, the build tree with its typelibs
  (`/build/WebKit-6.0.typelib`, libraries in `/build/lib`, helpers in
  `/build/bin`), ninja and ccache. That is everything an incremental mutant
  rebuild needs. It does **not** contain xvfb, `python3-gi`, poppler-utils,
  pypdf, the `WebKit*Process` helpers on their install path, or any font
  beyond DejaVu. (`gir1.2-gtk-4.0` is already there, from the build
  dependencies.) Do not assume any of them.
- **`zwebkitgtk/build.sh` defaults.** `GTK4="${GTK4:-OFF}"` (`:12`), and
  `REVISION="${ZWEBKIT_REVISION:-$(git -C "$ROOT" describe --tags --always 2>/dev/null || echo dev)}"`
  (`:47`). That revision is written to `/usr/share/zwebkitgtk/version`. So a
  plain `./zwebkitgtk/build.sh` makes a GTK 3 image the tests cannot use. An
  image built from a checkout records that checkout's `git describe`.
- **Minimum page size.** The fork discards CSS page geometry with a page or
  content dimension under 1in (`WebPage.cpp:7014-7025`, `minPx = 96`; r3
  `CHANGELOG.md:18-20`: such geometry "discards the whole CSS geometry, size
  included: the job's paper and margins are used").
- **`.github/workflows/verify.yml`** (workflow_dispatch only):
  - job `series` runs `for f in zwebkitgtk/*.sh; do bash -n "$f"; done` and
    `bash zwebkitgtk/regen.sh --check`;
  - job `image` (`if: inputs.build_image && vars.ZWEBKIT_RUNNER_AVAILABLE == 'true'`,
    self-hosted, `timeout-minutes: 360`) runs one step that ends
    `JOBS=8 GTK4=ON bash zwebkitgtk/build.sh`.
- **The fork reads these test hooks** (verified by grep at `13e0e76f`):
  - `Source/WebKit/WebProcess/WebPage/gtk/WebPrintOperationGtk.cpp:221`:
    `m_targetPagesOnly = gtk_print_settings_get_bool(m_printSettings.get(), "zwebkit-target-pages-only");`
  - `WebPrintOperationGtk.cpp:563-567`: the page-map file comes from the print
    setting `zwebkit-target-pages-file`, else `getenv("WEBPRINT_TARGET_PAGES_FILE")`.
  - `Source/WebCore/page/PrintContext.cpp:2065`: `getenv("WEBPRINT_FOOTNOTE_DUMP")`.
  - `Source/WebKit/WebProcess/WebPage/WebPage.cpp:6979-6988`: the `@page` size
    and margins apply only with the print setting `zwebkit-css-page-size` set
    to true.

  The environment variables are read **in the web process**. They work only if
  they are set in the test process before that web process is spawned.
- **Commit style** (`git log --oneline`): `<area>: <summary>`, e.g.
  `print: embedder print settings and CSS @page size for the print job (patch 0070)`,
  `docs: prepare ZWebKitGTK 2.54.5-r3 for release`. Use `tests:` for this work.
- **`CHANGELOG.md`** has release sections `## zwebkitgtk-2.54.5-r3 — 2026-12-15`
  and no `Unreleased` section yet.

### The source of the tests (webprint, commit `936c079`)

Set `WEBPRINT=/path/to/zipreport/webprint` (a local checkout; the planning
machine has it as a sibling of this checkout under the name `zpdf`). The
license is LGPL-2.1 (`LICENSE`), the same family as this repository. Both are
`zipreport` projects.

`tests/run_all.py` (47 lines) globs `tests/*/test_*.py` and runs each module in
its own subprocess. Each module is a standalone script using
`_common.Checker`, which prints `PASS`/`FAIL`/`SKIP` lines and hard-exits
through `os._exit` (GTK teardown can segfault otherwise).

`tests/_common.py:1-11`:

```python
"""Shared helpers for the WebPrint test suite."""
import os
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "engine"))
sys.path.insert(0, os.path.join(ROOT, "pdf"))
```

`_common.py:64-76`: under `WEBPRINT_STRICT_TESTS=1` a skip is a FAIL, unless
its reason starts with `known limitation:` or mentions bwrap/namespace.

**The files to port, all classified as fork behaviour** (`wc -l`):

| File | Lines | What it checks |
|---|---|---|
| `tests/render/test_native_paged.py` | 1038 | margin boxes, `string-set`, `:first`/`:nth`/`:blank`, named pages, `element()` family |
| `tests/render/test_footnotes.py` | 1165 | `float: footnote`, calls/markers, reserved band, continuation, RTL, policy |
| `tests/render/test_footnotes_gaps.py` | 261 | documented footnote limitations: a `: renders` check per case, `known limitation:` skips, 3 "note keeps its words in the reserved band" checks and "call marker advance is reserved in layout" |
| `tests/render/test_margin_boxes.py` | 289 | geometry of the 16 margin boxes |
| `tests/render/test_vertical.py` | 200 | vertical writing margin boxes, footnotes, multi-column |
| `tests/render/test_css_fuzz.py` | 195 | seeded malformed `@page` input: no crash, no hang |
| `tests/render/test_golden.py` | 94 | ink-grid comparison against `tests/fixtures/golden/*.txt` (4 files) |
| `tests/render/test_target_pages.py` | 168 | id → page map, `target-counter` parsing (partly Python-binding behaviour, see step 5) |
| `tests/render/test_page_sizes.py` | 132 | `@page` sizes (partly webprint-only, see step 5) |
| `tests/render/test_perf.py` | 100 | pagination time tripwire |
| `tests/_common.py`, `tests/_golden.py`, `tests/run_all.py` | 100/145/47 | shared helpers |
| `tests/mutation/cpp/*.patch` (9), `tests/mutation/cpp/README.md` | | C++ mutation patches for the fork |
| `tests/mutation/run_mutations.py`, `mutations.json`, `README.md` | 251/125/69 | the mutation runner (mixed Python and C++ mutations) |

**How every render test reaches the engine.** This is the only API the port
must replace. In total there are 1 `parse_page_css` import, 1 `RenderError`
use-site family and about 150 `render` calls. The forms that appear (from
`grep -rn "WebKitEngine(\|WebKitSession(\|import webkit_engine\|from webkit_engine" tests/render`):

```python
from webkit_engine import WebKitEngine                   # most modules
from webkit_engine import WebKitEngine, RenderError      # test_native_paged.py:46
from webkit_engine import RenderError, WebKitEngine      # test_css_fuzz.py:112, test_footnotes_gaps.py:161
from webkit_engine import WebKitSession                  # test_perf.py:59, test_page_sizes.py:99
from webkit_engine import parse_page_css                 # test_page_sizes.py:17 (webprint-only)

WebKitEngine().render(html_path, out_pdf)                # html_path is a FILE path
WebKitEngine(timeout=120).render(...)                    # 30 / 40 / 60 / 120 / 180
WebKitEngine(js=True, timeout=40).render(cssom, o10b)    # test_native_paged.py:272, the only js=True
engine = WebKitEngine(timeout=RENDER_TIMEOUT); engine.render(...) # reused instance
warm = WebKitEngine(timeout=180); warm.render(...); warm.close()  # test_target_pages.py:115-124
session = WebKitSession(); session.render(a5, out, page_size=(wmm, hmm)); session.close()
res = WebKitEngine().render(html, out)                   # test_native_paged.py:55; `res` is never read
```

`RenderError` is caught around renders in `test_css_fuzz.py`,
`test_footnotes_gaps.py` and `test_native_paged.py`. A render must raise it,
not crash or hang, on a load or print failure.

The old engine's behaviour, which the replacement must keep:

- JavaScript is off unless `js=True`.
- The default paper is GTK's default when the document has no `@page` size.
  Since r3 the fork applies the document's `@page` size itself when the print
  setting `zwebkit-css-page-size` is true.
- Output is a PDF at the given path.
- The tests assume the environment at construction reaches the fork. (The old
  engine actually shared `WebContext.get_default()`, pyzwebkitgtk v0.2.0
  `engine.py:466`; the driver gives each engine its own context, step 3.)
  Tests set
  `WEBPRINT_TARGET_PAGES_FILE` or `WEBPRINT_FOOTNOTE_DUMP` in `os.environ`
  just before constructing one (e.g. `test_target_pages.py:26-31`):
  ```python
  dump = os.path.join(work, "pages.txt")
  os.environ["WEBPRINT_TARGET_PAGES_FILE"] = dump
  try:
      WebKitEngine(timeout=120).render(html, os.path.join(work, "out.pdf"))
  finally:
      os.environ.pop("WEBPRINT_TARGET_PAGES_FILE", None)
  ```

**What webprint's own CI installs to run them**
(`scripts/ci-build-test.sh:40-46`; this list was proven to work):

```sh
apt-get install -y -qq xvfb python3-pip python3-gi gir1.2-gtk-4.0 \
    ghostscript default-jre-headless poppler-utils dbus-x11 \
    libgl1-mesa-dri bubblewrap unzip curl fonts-dejavu-core
pip install --quiet --break-system-packages "pypdf<8" reportlab
```

Ghostscript, the JRE, reportlab and unzip serve webprint's PDF and veraPDF
tests, which are not ported. The tests here need xvfb, python3-gi,
gir1.2-gtk-4.0, poppler-utils (`pdftotext`, `pdftoppm`, `pdfimages`,
`pdffonts`), libgl1-mesa-dri, fonts-dejavu-core and pypdf. The runtime image
on the planning machine had pypdf **7.4.0**, so pin `pypdf==7.4.0`.

webprint ran the suite with this environment (`ci-build-test.sh:53-65`):

```sh
-e GI_TYPELIB_PATH=/build:/usr/lib/x86_64-linux-gnu/girepository-1.0 \
-e LD_LIBRARY_PATH=/build/lib -e WEBKIT_EXEC_PATH=/build/bin \
-e WEBKIT_DISABLE_COMPOSITING_MODE=1 -e WEBKIT_DISABLE_DMABUF_RENDERER=1 \
-e WEBKIT_DISABLE_SANDBOX_THIS_IS_DANGEROUS=1 \
-e LIBGL_ALWAYS_SOFTWARE=1 -e GSK_RENDERER=cairo -e WEBPRINT_STRICT_TESTS=1 \
"$CI_NAME" xvfb-run -a python3 /work/tests/run_all.py
```

**`WEBKIT_EXEC_PATH` does nothing in this build.** It is read only in
developer builds (`Source/WebKit/Shared/glib/ProcessExecutablePathGLib.cpp:35-60`).
webprint's CI worked because its next step (`ci-build-test.sh:49`) ran a
pyzwebkitgtk script that copied the `WebKit*Process` helpers into
`/usr/local/libexec/webkitgtk-6.0`. Step 1 replaces that with symlinks. The
Python bindings' own container runner also sets
`WEBKIT_INJECTED_BUNDLE_PATH=$BUILD_DIR/lib` (read unconditionally) and
`GTK_A11Y=none`. Set them too.

### How to print a loaded view with the fork

This is the reference pattern: pyzwebkitgtk 0.3.0,
`src/pyzwebkitgtk/printing.py:56-110`, the same org's LGPL code. The driver
re-implements it; do not import pyzwebkitgtk. Every pyzwebkitgtk line number
in this plan is at the tag it names: `printing.py` and `renderer.py` at
`v0.3.0`, `engine.py` at `v0.2.0` (it does not exist in 0.3.0). Read them with
`git -C <pyzwebkitgtk checkout> show <tag>:src/pyzwebkitgtk/<file>`, not from
a working tree on another branch.

```python
settings = rt.Gtk.PrintSettings()
# GTK names its file printer with a translated string.
settings.set(rt.Gtk.PRINT_SETTINGS_PRINTER, rt.GLib.dgettext("gtk40", "Print to File"))
settings.set(rt.Gtk.PRINT_SETTINGS_OUTPUT_URI, pathlib.Path(path).as_uri())
settings.set(rt.Gtk.PRINT_SETTINGS_OUTPUT_FILE_FORMAT, "pdf")
if dpi:
    settings.set_resolution(int(dpi))
settings.set_bool("zwebkit-css-page-size", css_page_size)
settings.set_bool("zwebkit-target-pages-only", measure_only)
if target_pages_file:
    settings.set("zwebkit-target-pages-file", os.fspath(target_pages_file))

op = rt.WebKit.PrintOperation.new(web_view)
op.set_print_settings(settings)
if page_setup is not None:
    op.set_page_setup(page_setup.to_gtk())
...
handlers = [op.connect("failed", on_failed), op.connect("finished", on_finished)]
timer = rt.GLib.timeout_add(max(1, int(timeout * 1000)), on_timeout) if timeout else None
op.print_()  # may iterate the main loop (printer enumeration)
if not state["done"] and not state["timed_out"]:
    loop.run()
# on timeout: web_view.terminate_web_process(); on "failed": error.message;
# afterwards: no file or an empty file means the web process crashed.
```

In a measure-only pass (`zwebkit-target-pages-only` true) the bindings still
print to a throwaway PDF and then read the map file
(`renderer.py:210-214` in pyzwebkitgtk 0.3.0). So a measure-only print does
produce output.

### Measured while writing this plan

- **All 9 C++ mutation patches apply** to the fork tree at r3 with
  `patch -p1 --dry-run` (01, 05, 09 and 10 at an offset; 02, 03, 04, 06 and 08
  exactly). This was run against the local source tree of the build. They
  also apply to the image's `/src/webkitgtk-2.54.5`, at the same offsets as
  on the host (measured by the premise check).
  - `--check-patches` (steps 2 and 7) checks **this checkout** on the host.
    Nothing proves the checkout's `Source/` equals the image's tree:
    `regen.sh` builds its tree from the tarball plus the series
    (`zwebkitgtk/regen.sh:31-71`) and never compares it with the checkout.
  - The image's tree is checked only by the dry-run that `--with-cpp` does
    before each mutant (webprint `tests/mutation/run_mutations.py:80`), which
    prints `patch does not apply cleanly`.
- **`test_vertical.py` multicol checks.** "inline style multicol height is
  normalised" and "fixed-height multicol fragments across pages" passed in
  webprint only because the old Python engine rewrote multicol `height` before
  printing (`_multicol_height_overrides`, now deleted). Whether the bare fork
  passes them is **not measured**. Step 6 measures it.
- **A bare PyGObject driver prints with this fork.** This was prototyped in
  the Python bindings' runtime image `zwebkitgtk:deps-runtime`, which has the
  helper processes installed under `/usr/local/libexec/webkitgtk-6.0`, with
  the local r3 build tree mounted. It was **not** run in the build image,
  which lacks those helpers (step 1 adds them). It did this:
  `WebKit.WebContext()` and
  `WebKit.WebView(settings=…, web_context=…)` in a presented `Gtk.Window`;
  `load_uri` of a `file://` path; then printing with the settings pattern
  above. It measured:
  - the A5 document printed at `148 210` mm;
  - a **measure-only** print (`zwebkit-target-pages-only` true,
    `zwebkit-target-pages-file` set) wrote a 4102-byte PDF with **no text**
    (`pdftotext` gives 0 characters) and the map `ch2 14`;
  - a normal print on the same view afterwards had the full text (`chapter`,
    `Two`).
- **The WebKit sandbox blocks the page map.** With the sandbox on, the
  measure-only print failed with `Could not write the target-counter page map`,
  until the map's directory was granted with
  `web_context.add_path_to_sandbox(dir, False)` before the first load. The
  test runner disables the sandbox (step 2), so the driver needs no grant.
  Do not enable the sandbox without adding one for every directory a test
  writes a map or dump to. The helpers are also symlinked into libexec
  (step 1), which was never tried with the sandbox on.

## Commands you will need

| Purpose | Command | Expected on success |
|---|---|---|
| Shell syntax (CI) | `for f in zwebkitgtk/*.sh; do bash -n "$f"; done` | exit 0, no output |
| Series check (CI) | `bash zwebkitgtk/regen.sh --check` | exit 0; reports the series up to date (70 patches) |
| Build the fork image (hours; skip if the tag exists for this revision) | `GTK4=ON ./zwebkitgtk/build.sh` | image `zwebkitgtk:2.54.5-gtk4-ON` |
| Check which fork an image holds | `docker run --rm zwebkitgtk:2.54.5-gtk4-ON cat /usr/share/zwebkitgtk/version` | a `revision=` line |
| Run the suite (created in step 2) | `./zwebkitgtk/test.sh` | last line `10/10 test modules passed` (printed by `run_all.py`), exit 0 |
| Run one module | `./zwebkitgtk/test.sh render/test_margin_boxes.py` | that module's summary line, exit 0 |
| Mutation patches apply | `./zwebkitgtk/test.sh --mutations --check-patches` | 9 `applies` lines, then `all C++ mutation patches apply`, exit 0 |
| Mutation run | `./zwebkitgtk/test.sh --mutations --with-cpp` | 9 `caught by …` lines, last line `9/9 mutations behaved as expected`, exit 0 (hours: one incremental rebuild per mutant) |

The image must be the one for the revision under test. Check its
`/usr/share/zwebkitgtk/version` before trusting a run. If the local
`zwebkitgtk:2.54.5-gtk4-ON` is older than r3 (no `revision=zwebkitgtk-2.54.5-r3`,
or `revision=dev`), either rebuild it or run with
`BASE_IMAGE=ghcr.io/zipreport/zwebkitgtk:2.54.5-r3`.

## Suggested executor toolkit

- No stack-specific skill was found for WebKitGTK or PyGObject. Work from the
  excerpts above.
- When in doubt about the GTK 4 / WebKit 6.0 Python API, check it inside the
  test image (`python3 -c "import gi; gi.require_version('WebKit','6.0'); from gi.repository import WebKit; help(WebKit.WebView)"`),
  not from memory. WebKit 6.0 differs from webkit2gtk-4.x. For example, a
  view's web context is set at construction, and `WebKit.PrintOperation.print_`
  is the Python name of `print`.

## Scope

**In scope** (the only files you should create or modify):

- `zwebkitgtk/test.sh` (create): builds the test image and runs the suite or
  the mutation runner.
- `zwebkitgtk/tests/Dockerfile` (create): the test image, layered on the fork
  image.
- `zwebkitgtk/tests/README.md` (create): what runs, how, provenance (webprint
  `936c079`), and which webprint checks were deliberately not ported.
- `zwebkitgtk/tests/_driver.py` (create): the minimal PyGObject driver.
- `zwebkitgtk/tests/_common.py`, `_golden.py`, `run_all.py` (copy from
  webprint and edit as step 4 says).
- `zwebkitgtk/tests/fixtures/golden/*.txt` (copy, 4 files, unchanged).
- `zwebkitgtk/tests/render/test_*.py` (copy the 10 modules listed above and
  edit as step 5 says).
- `zwebkitgtk/tests/mutation/run_mutations.py`, `mutations.json`, `README.md`,
  `cpp/*.patch`, `cpp/README.md` (copy, then reduce to the C++ mutations,
  step 7).
- `zwebkitgtk/README.md` (line 67 only), `CONTRIBUTING.md` (verify step 3),
  `RELEASING.md` (steps 4 and 5), `CHANGELOG.md` (a new `## Unreleased`
  section): step 8.
- `.github/workflows/verify.yml`: one step appended to job `image` (step 8).

**Out of scope** (do NOT touch):

- Anything under `Source/`, `Tools/`, `zwebkitgtk/patches/`,
  `zwebkitgtk/Dockerfile` and `zwebkitgtk/build.sh`. This plan tests the fork;
  it does not change it. If a ported check fails because the fork is wrong,
  that is a finding to report (STOP conditions), not something to fix here.
- The webprint repository. Do not delete or edit its tests. Whether webprint
  keeps them is its maintainers' decision.
- pyzwebkitgtk, the Python bindings. Do not import it or depend on it. The fork
  repository must not depend on its consumer, and the maintainer has decided
  on a self-contained driver.
- The webprint tests that do not test the fork. Do not port them: `engine/`,
  `cli/`, `pdf/`, `runtime/`, `security/` and `pdf/test_target_counter_unit.py`.
  They test webprint's wrapper, CLI, PDF post-processing and security policy,
  or the bindings' Python code.
- The Python mutations in webprint's `mutations.json`, the entries without
  `"kind": "cpp"`. They mutate webprint files.

## Git workflow

- Branch: `tests/port-paged-media-suite` from `master`.
- One commit per step that leaves the repo consistent. Message style:
  `tests: add the fork test image and runner`,
  `tests: port the paged-media render suites from webprint`,
  `tests: port the C++ mutation patches`,
  `docs: run the fork's own test suite before a release`.
- Do NOT push or open a PR unless the operator instructed it.

## Steps

### Step 1: The test image

Create `zwebkitgtk/tests/Dockerfile` with this content:

```dockerfile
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
```

**Why the last `RUN`.**

- In this fork, `Source/WebKit/Shared/glib/ProcessExecutablePathGLib.cpp:35-60`
  honours `WEBKIT_EXEC_PATH` only `#if ENABLE(DEVELOPER_MODE)`. The image is
  not a developer build, so WebKit looks only under the configured libexec
  directory.
- `/build/CMakeCache.txt` has `LIBEXEC_INSTALL_DIR:PATH=/usr/local/libexec/webkitgtk-6.0`,
  but `/usr/local/libexec/webkitgtk-6.0` does not exist in the image. Both were
  measured in `zwebkitgtk:2.54.5-gtk4-ON` at r3.
- Without the symlinks, no web process can start.

The package list is based on webprint's CI list, minus the packages only its
PDF and veraPDF tests needed (ghostscript, JRE, reportlab, unzip, curl,
bubblewrap).

- **Fonts.** In webprint, ghostscript's recommends pulled in more fonts. Here
  `--no-install-recommends` keeps the font set explicit, so the list is no
  longer exactly the proven one. `fonts-droid-fallback` is added for CJK:
  `test_vertical.py:130` requires `漢`.
- **A test that still fails for a missing font** is step 6, class 2.
- **`--no-upgrade`.** The base already has `gir1.2-gtk-4.0`,
  `libgl1-mesa-dri` and `fonts-dejavu-core`. Without the flag, a newer
  archive upgrades them and their exact-version siblings (mesa:
  `libgbm1`, `libgbm-dev` headers), so the test image would no longer hold the libraries the fork
  was built and released against. The flag is a best effort: it stops apt
  upgrading a named, installed package on its own, but the resolver can
  still upgrade one that a new package requires (for example `libpoppler134`,
  which `poppler-utils` pins exactly). Step 7's no-op ninja check catches only
  upgrades whose files are newer than the build's objects (dpkg keeps package
  file times), so it is not a full guard.
- **poppler-utils is not pinned.** The golden files can drift with its
  version (see Maintenance notes).

Do not copy the tests into the image. They are mounted at run time (step 2),
so that editing a test does not need an image rebuild.

**Verify**:

1. `docker build -f zwebkitgtk/tests/Dockerfile -t zwebkitgtk-test:local zwebkitgtk/tests`
   should exit 0.
2. Then run:
   ```sh
   docker run --rm -e GI_TYPELIB_PATH=/build:/usr/lib/x86_64-linux-gnu/girepository-1.0 \
     -e LD_LIBRARY_PATH=/build/lib zwebkitgtk-test:local python3 -c \
     "import gi; gi.require_version('Gtk','4.0'); gi.require_version('WebKit','6.0'); from gi.repository import WebKit; import pypdf; print(WebKit.get_major_version(), WebKit.get_minor_version(), pypdf.__version__)"
   ```
   It should print `2 54 7.4.0`.
3. `docker run --rm zwebkitgtk-test:local sh -c 'for c in xvfb-run pdftotext pdftoppm pdfimages pdffonts; do command -v $c; done; ls /usr/local/libexec/webkitgtk-6.0'`
   should print 5 paths, then `WebKitGPUProcess`, `WebKitNetworkProcess` and
   `WebKitWebProcess`, one per line.

### Step 2: The runner script

Create `zwebkitgtk/test.sh`. Make it executable, and start it with
`#!/usr/bin/env bash` and `set -euo pipefail`, like the other
`zwebkitgtk/*.sh`. `HERE` is the script's directory.

**Image.**

- `BASE_IMAGE` defaults to `zwebkitgtk:$(cat "$HERE/PIN")-gtk4-ON`.
- The test image tag is per base image, so runs against different bases never
  overwrite each other:
  ```sh
  TEST_IMAGE="zwebkitgtk-test:$(printf %s "$BASE_IMAGE" | tr -c 'A-Za-z0-9_.-' _)"
  docker build -q -f "$HERE/tests/Dockerfile" --build-arg BASE_IMAGE="$BASE_IMAGE" -t "$TEST_IMAGE" "$HERE/tests" >/dev/null
  ```
- **Refuse a GTK 3 base.** Before building the test image, run
  `docker run --rm "$BASE_IMAGE" grep -q '^USE_GTK4:BOOL=ON' /build/CMakeCache.txt`.
  If it fails, print that the base must be built with `GTK4=ON` and exit 2.
  `build.sh` defaults to `GTK4=OFF`.
- **Print the revision.** Print
  `docker run --rm "$TEST_IMAGE" cat /usr/share/zwebkitgtk/version`, so every
  log shows the fork revision tested.
- **Check the image is built from this checkout's patch series.**
  - Run
    `docker run --rm "$BASE_IMAGE" cat /src/webprint-paged-media-2.54.patch | cmp -s - "$HERE/patches/webprint-paged-media-2.54.patch"`,
    and check that the image's `upstream=` equals `$(cat "$HERE/PIN")`.
  - On any difference, print which one differs and exit 2, unless
    `ALLOW_STALE_IMAGE=1` is set.
  - Do **not** compare `git describe`. After your first commit it reads
    `zwebkitgtk-2.54.5-r3-1-g…` while the image says `…-r3`, so a describe
    check rejects every tests-only commit. It also misses an uncommitted
    series change.
  - The patch compare was measured: the local r3 image matches this
    checkout's aggregate patch; the r2 image differs.
- **The daemon must see the checkout.** `test.sh` bind-mounts the checkout,
  so it needs a Docker daemon that can see the checkout's path. It will not
  work against a remote `DOCKER_HOST` or a docker-in-docker runner. Say so in
  `tests/README.md`.

**One `docker run` per test process.** Use:

```sh
docker run --rm --init -v "$HERE/tests:/tests" -w /tests \
  -e GI_TYPELIB_PATH=/build:/usr/lib/x86_64-linux-gnu/girepository-1.0 \
  -e LD_LIBRARY_PATH=/build/lib -e WEBKIT_INJECTED_BUNDLE_PATH=/build/lib \
  -e WEBKIT_DISABLE_COMPOSITING_MODE=1 -e WEBKIT_DISABLE_DMABUF_RENDERER=1 \
  -e WEBKIT_DISABLE_SANDBOX_THIS_IS_DANGEROUS=1 \
  -e LIBGL_ALWAYS_SOFTWARE=1 -e GSK_RENDERER=cairo -e GTK_A11Y=none \
  -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONUNBUFFERED=1 \
  -e WEBPRINT_STRICT_TESTS="${WEBPRINT_STRICT_TESTS:-1}" \
  <pass-through> "$TEST_IMAGE" xvfb-run -a python3 <script> [args]
```

- `<pass-through>`: `-e WEBPRINT_UPDATE_GOLDEN` and `-e WEBPRINT_PERF_CEILING_S`,
  each only when that variable is set.
- `PYTHONUNBUFFERED=1` keeps `run_all.py`'s module headers in order with the
  children's output.

**Modes**, chosen by the first argument (read it as `${1:-}`: under
`set -u` a bare `$1` aborts the no-argument mode):

- **No argument.** The script is `/tests/run_all.py`.
- **Paths ending in `.py`, relative to `zwebkitgtk/tests`** (for example
  `render/test_golden.py`). Run one container per path, with
  `/tests/<path>` as the script. Collect results with `|| rc=1`, so `set -e`
  does not stop at the first failure, and exit `$rc`. A path that does not
  exist under `$HERE/tests` is an error: print it and exit 2.
- **`--mutations ARGS...`.** The script is `/tests/mutation/run_mutations.py ARGS...`.
  - **With `--check-patches`**, run on the host with no image and no gates:
    `WEBPRINT_FORK_SRC="${WEBPRINT_FORK_SRC:-$HERE/..}" python3 "$HERE/tests/mutation/run_mutations.py" --check-patches`.
    The `:-` default matters: a caller's `WEBPRINT_FORK_SRC` must win, or
    the rebase check below silently checks the checkout instead. Print
    `src=<that path>` first, so an exported stale value is visible.
    - It needs only `python3` and `patch`.
    - It checks **this checkout**: the repository root is the patched source
      tree, and all 9 patches apply to it with `-p1` (measured).
    - It does **not** check a fresh `rebase.sh` result: `rebase.sh`
      unpacks and patches into `zwebkitgtk/build/webkitgtk-$VER`
      (`rebase.sh:26-28`) and leaves the root `Source/` alone. For that tree,
      run, from the repository root,
      `WEBPRINT_FORK_SRC="$PWD/zwebkitgtk/build/webkitgtk-$(cat zwebkitgtk/PIN.new)" ./zwebkitgtk/test.sh --mutations --check-patches`.
      (`rebase.sh` writes the new version to `zwebkitgtk/PIN.new`,
      `rebase.sh:46`.) Note this in `tests/README.md`.
  - **Otherwise**, add `-e WEBPRINT_FORK_SRC=/src/webkitgtk-$(cat "$HERE/PIN")`
    and `-e WEBPRINT_BUILD_CMD="ninja -C /build -j ${JOBS:-8}"`. The `-j` cap
    is needed because `zwebkitgtk/Dockerfile:31-33` warns that WebCore units
    take 1.5-2.5 GB per job. The container is `--rm`, so the mutant rebuilds
    never persist into the image.
- **Any other argument starting with `-`.** Print a usage line and exit 2.

Exit with the container's exit code.

**No sandbox.** `WEBKIT_DISABLE_SANDBOX_THIS_IS_DANGEROUS=1`, as webprint's CI
did. The documents are local test fixtures. With the sandbox on, the web
process cannot write the page-map and footnote dumps into the tests' temp
directories (measured; see "Measured while writing this plan").

**Ownership.** The container runs as root, so `WEBPRINT_UPDATE_GOLDEN=1` writes
root-owned files into `zwebkitgtk/tests/fixtures/golden/`. Say so in a comment
in `test.sh` and in `tests/README.md`, with the `sudo chown` fix.

**Verify**:

- `bash -n zwebkitgtk/test.sh` should exit 0.
- `./zwebkitgtk/test.sh` should print a `revision=` line, then fail with
  python's `can't open file '/tests/run_all.py'`. This proves the image, the
  mount and the environment.
- `./zwebkitgtk/test.sh --bogus` should exit 2.

### Step 3: The driver

Create `zwebkitgtk/tests/_driver.py`. Its public API is exactly what the ported
tests call, so step 5 only changes import lines:

```python
class RenderError(RuntimeError): ...   # test_native_paged.py:354 catches RuntimeError
class RenderCrash(RuntimeError): ...   # NOT a RenderError subclass, see below

class WebKitEngine:
    def __init__(self, js=False, timeout=60): ...
    def render(self, html_path, out_pdf, timeout=None, page_size=None,
               measure_only=False, target_pages_file=None): ...   # load, then print
    def print_loaded(self, out_pdf, timeout=None, page_size=None,
                     measure_only=False, target_pages_file=None): ...  # print again, no reload
    def close(self): ...

WebKitSession = WebKitEngine   # test_perf.py, test_page_sizes.py
```

**Constructor.**

- **GTK.** Initialise GTK 4 once per process: `gi.require_version("Gtk", "4.0")`,
  `gi.require_version("WebKit", "6.0")`, `Gtk.init()`.
- **A fresh context per engine.** Create a new `WebKit.WebContext` and a
  `WebKit.WebView` on it, in the constructor.
  - Each context has its own web process. It is spawned at the first load and
    inherits the environment of that moment.
  - The tests set `WEBPRINT_TARGET_PAGES_FILE`/`WEBPRINT_FOOTNOTE_DUMP` before
    constructing an engine, and pop them after `render` returns.
  - So a fresh context per engine is what makes those dumps reach the fork.
- **JavaScript.** `settings = WebKit.Settings(); settings.set_enable_javascript(js)`.
- **Construction pattern.** Follow pyzwebkitgtk 0.3.0
  (`src/pyzwebkitgtk/renderer.py:375-398`), which prints with this fork; it
  presents a window:
  ```python
  self._web_context = WebKit.WebContext()
  ...
  view = WebKit.WebView(settings=self._settings(), network_session=self._network_session,
                        web_context=self._web_context, user_content_manager=self._ucm)
  view.connect("load-changed", self._on_load_changed)
  view.connect("load-failed", self._on_load_failed)
  view.connect("web-process-terminated", self._on_terminated)
  window = rt.Gtk.Window()
  window.set_child(view)
  window.set_default_size(1024, 768)
  window.present()
  ```
  The driver needs no `network_session` (use the default) and no
  `user_content_manager`.

**`render`.**

1. **Remove a previous output.** Delete `out_pdf` if it exists, so a stale file
   can never pass the output check.
2. **Load.** Call `load_uri` with `pathlib.Path(html_path).resolve().as_uri()`.
3. **Wait.** Run a `GLib.MainLoop` until `load-changed` reports
   `WebKit.LoadEvent.FINISHED`.
   - If `load-failed` fires, raise `RenderError`.
   - If `web-process-terminated` fires during the load or the print **with a
     reason other than `WebKit.WebProcessTerminationReason.TERMINATED_BY_API`**,
     raise `RenderCrash`.
     - The driver's own timeout path calls `terminate_web_process()`, which
       emits the signal with `TERMINATED_BY_API`. That must stay a timeout
       (`RenderError`).
     - Keep the handler connected until `loop.run()` returns.
     - **Check the crash flag first,** before `failed`, `load-failed` and the
       output check. WebKit fires pending callbacks (`finished` or `failed`,
       possibly `load-failed`) before it emits the termination signal
       (`WebProcessProxy.cpp:1500/1508`), so checking them first would report
       a crash as a clean `RenderError`. It is deliberately **not** a `RenderError`:
     `test_css_fuzz.py` counts any quick `RenderError` as malformed input
     handled cleanly, and catches other exceptions as bugs (`:165`, "any
     other exception is a bug"). A crash must land there. The old engine
     never handled termination, so a crash showed up as a timeout, which also
     failed.
   - If the timeout passes, call `terminate_web_process()` and then raise
     `RenderError`.
4. **Print.** Use the pattern in "Current state":
   - set `zwebkit-css-page-size` to `page_size is None`;
   - set `zwebkit-target-pages-only` to `measure_only`;
   - set `zwebkit-target-pages-file` when it is given;
   - with `page_size=(w_mm, h_mm)`, set a `Gtk.PageSetup` with a custom
     `Gtk.PaperSize` of that size in `Gtk.Unit.MM` (name it, e.g.,
     `custom_{w}x{h}`).

   The `page_size is None` rule matters for an explicit size. With the setting
   on, the fork replaces the job's page setup with the document's `@page` size
   (`WebPage.cpp:6979-6988`). The old engine let an explicit `page_size` win,
   and `test_page_sizes.py:102-107` renders an A5 document at 100×150 and
   200×300 mm.
5. **Check the result.** Raise `RenderError` for "failed", a timeout (terminate
   the web process first), or a missing or empty output file.

The deadline is `timeout` if given, else the constructor's. It covers both
load and print. Return `None`.

**`print_loaded`.** Steps 1, 4 and 5 only. It prints the document already
loaded by the last `render`, without reloading. Raise `RenderError` if nothing
is loaded. The Python bindings print a target-counter document's measure pass
and final pass on the same loaded view, without a reload
(pyzwebkitgtk 0.3.0 `renderer.py:205-236`). The fork changes the DOM while it
prints (footnote calls are rewritten, `PrintContext.cpp:1588`). So state
leaking from one print to the next on the same document is a real bug class,
and only this method can see it. `render` reloads, which resets the DOM.
Of the step-5 checks, only the combo check (footnotes) reaches that rewrite.
The measure-only flag itself cannot leak: it is re-read from the print
settings on every job (`WebPrintOperationGtk.cpp:221`).

**Reuse after failure.** One engine must keep working after any failure,
because `test_css_fuzz.py:117-186` renders its whole corpus on one engine.
After each call:

- disconnect every handler `render` connected;
- reset its state;
- remove the timer only if it has not fired.

After a terminated web process, the next `load_uri` starts a new one.

**`close`.** Call `window.destroy()` (a GTK 4 toplevel outlives its Python
reference; keep the window as an attribute, not a local as in the snippet
above), then drop the view, window and context. Tests call it on reused
engines. Engines that are not closed are reclaimed at process exit
(`Checker.done()` hard-exits).

Keep it small, about 150-200 lines. No policy, no network handling and no
`ready_message`: none of the ported tests use them. Comment only where WebKit
behaviour is not obvious: why each engine gets its own context, and why
`zwebkit-css-page-size` follows `page_size`.

**Verify.** Write this to `zwebkitgtk/tests/_smoke_driver.py`:

```python
import os, sys, tempfile; sys.path.insert(0, "/tests")
from _driver import WebKitEngine
from pypdf import PdfReader
def mm(o):
    b = PdfReader(o).pages[0].mediabox
    return round(float(b.width) * 25.4 / 72), round(float(b.height) * 25.4 / 72)
d = tempfile.mkdtemp(); h = os.path.join(d, "a.html"); o = os.path.join(d, "a.pdf")
open(h, "w").write("<style>@page{size:A5}</style><p>hello</p>")
e = WebKitEngine()
e.render(h, o); print(*mm(o))
e.render(h, o, page_size=(100, 150)); print(*mm(o))
sys.stdout.flush(); os._exit(0)
```

Run `./zwebkitgtk/test.sh _smoke_driver.py`. It should print `148 210`, then
`100 150`. Then delete `_smoke_driver.py`: it is not part of the suite.

- If the first line shows A4 or Letter, `zwebkit-css-page-size` is not
  reaching the fork. Check the image revision (r3 is required) before touching
  the driver.
- If the render hangs until its timeout, check step 1's libexec symlinks.

### Step 4: The shared helpers

Copy these from webprint `936c079` into `zwebkitgtk/tests/`, excluding any
`__pycache__/`:

- `tests/_common.py`, `tests/_golden.py` and `tests/run_all.py`;
- `tests/fixtures/golden/` (4 files).

Then edit them:

- **`_common.py`.**
  - Delete lines 6-8 (`ROOT = …` and the two `sys.path.insert` lines for
    `engine` and `pdf`). `ROOT` is used nowhere else in the file.
  - Change the docstring to `"""Shared helpers for the ZWebKitGTK test suite."""`.
  - Keep every `WEBPRINT_*` environment variable name. The fork itself reads
    two of them, and keeping the test-only ones unchanged keeps the files
    diff-comparable with webprint.
- **`run_all.py`.**
  - It already globs `os.path.join(HERE, "*", "test_*.py")`, its own
    directory, and runs each module with `cwd=ROOT`, where `ROOT` is the
    directory above `tests/`.
  - Set `ROOT = HERE`, so modules run from `/tests` and the summary prints
    `render/test_x.py`.
  - Keep the rest unchanged: one process per module, the `SUMMARY` block, the
    last line `<passed>/<total> test modules passed`, exit 1 on any failure,
    and `no tests found` with exit 1 when there are none.
- **`_golden.py`.** `GOLDEN_DIR` (`_golden.py:20`) is relative to its own file,
  so it needs no change.

**Verify**: `./zwebkitgtk/test.sh` should print `no tests found` and exit 1,
with no traceback. There are no modules yet.

### Step 5: Port the 10 render modules

Copy the 10 files into `zwebkitgtk/tests/render/`.

**In all 10, change the imports.** `from webkit_engine import …` becomes
`from _driver import …`. Each module already does
`sys.path.insert(0, <tests dir>)` and `from _common import …`, so `_driver`
resolves the same way.

**Check the imports.** `grep -rn "webkit_engine\|target_counter\|PYZWEBKITGTK" zwebkitgtk/tests --include='*.py'`
should return nothing.

**Three modules get further edits.** In each, delete exactly the code named
below, and list each deleted check in `tests/README.md` under "Not ported",
with its reason. Update a module docstring that describes deleted behaviour.
Imports left unused (`re`, `pdf_page_texts`) may stay.

**`render/test_page_sizes.py`:**

- **Delete line 17** (`from webkit_engine import parse_page_css`) **and lines
  21-68**, the `# --- parse_page_css unit behaviour` block through the blank
  line before the `# --- rendered geometry` comment (line 69).
  - Keep lines 18-19 (`work = …`, `c = Checker(…)`).
  - Reason: this block tests a webprint Python function that no longer exists.
- **Delete the "output path with spaces/#-safe" check**, the last block before
  `return c.done()`.
  - Reason: it tests the driver's URI quoting, not the fork.
- **Keep** "named A5 page size", "arbitrary @page size", and the warm-session
  custom sizes. The custom sizes need step 3's `page_size is None` rule.
- **Change the band in "warm session keeps a band's CSS size"** (`:108-115`).
  - Make it `210mm 30mm`, and its check `abs(h - 30) < 3`.
  - Reason: the fork discards CSS geometry under 1in (see "Minimum page size"
    in Current state), so the 18mm band can only pass through a Python page
    setup, which the old engine had and the fork does not.
- **Add "a page under 1in falls back to the job's paper"** on a **new**
  `WebKitEngine()`, not the warm session.
  - Render the original 18mm band (`size:210mm 18mm;margin:0`) with no
    `page_size`. A new engine matters: in the warm session, a 300 mm page
    setup leaking from the `200x300` render would also pass `h > 100`.
  - Check `h > 100`: the job's default paper, whatever the locale makes it,
    is far taller than 18mm. This pins the documented fallback.
- **Docstring.** Lines 2-3 describe the CSS reader. Reword them to say the
  module checks `@page` page geometry.

**`render/test_target_pages.py`:**

- **Keep Phase 1** (`:20-43`): the id → page map through
  `WEBPRINT_TARGET_PAGES_FILE`, in the dict `pages`. C++ mutation 05 is pinned
  by its check "ch2 maps to a later page".
- **Keep Phase 2** (`:45-63`): `target-counter` parses and renders no literal
  text.
- **Delete Phase 3 and F3** (`:65-111`): the resolution of `target-counter`
  to a page number. Reason: that is the Python bindings' override style sheet,
  tested in pyzwebkitgtk, not the fork.
- **Keep** "author-spoofed measure marker is ignored" (`:133-141`). Since r3
  the fork takes the measure-only marker only from the print setting, so this
  is now a fork check.
- **Replace the warm-session block** (`:113-131`) with these checks, on one
  `WebKitEngine(timeout=180)`, with `WEBPRINT_TARGET_PAGES_FILE` **unset**.
  First call
  `render(html, m_pdf, measure_only=True, target_pages_file=m_map)` on Phase 1's
  document `html`.
  - **"page map through the print setting".** Read `m_map` the same defensive
    way Phase 1 reads its dump: `os.path.exists`, two-field lines. Check
    `"ch2" in pages and m_pages.get("ch2") == pages.get("ch2")`, so a missing
    map is a labelled FAIL, not a traceback.
  - **"measure-only print paints nothing".** Check
    `pdf_text(m_pdf).strip() == ""`. This was measured as 0 characters on r3.
  - **"measure-only pass does not leak into the next print".** Then call
    `print_loaded(after)` on the same engine. That is the same loaded document,
    with no reload, as the bindings do. Check that `pdf_text(after)` contains
    `One` and `Two`, and that `len(pdf_page_texts(after))` equals
    `len(pdf_page_texts(<Phase 1's out.pdf>))`.
- **Replace the combo check** (`:143-162`) with "footnote painted after a
  measure-only pass":
  - on one new engine, call `render(combo, c_measure_pdf, measure_only=True, target_pages_file=c_map)`,
    then `print_loaded(combo_pdf)`;
  - check that the final text contains `COMBOFOOTNOTE` and does not contain
    `target-counter(`;
  - drop the page-number equality, which needs the bindings' override.
- **Docstring.** It names `WEBPRINT_TARGET_PAGES_FILE` only. Mention the print
  setting too.

**`render/test_vertical.py`.** The checks "inline style multicol height is
normalised" and "fixed-height multicol fragments across pages" were satisfied
in webprint by a Python rewrite that no longer exists. Do not edit them now:
step 6 decides.

**Verify**: run each module alone with `./zwebkitgtk/test.sh render/<module>.py`,
and record each summary line (`<name>: P/T passed[, N skipped]`). Do not fix
failures yet. Collect them for step 6.

### Step 6: Baseline triage

Run `./zwebkitgtk/test.sh` against the r3 image, and save the output
(`2>&1 | tee`). Classify every `FAIL` line into exactly one class.

**The triage oracle: the old engine on the same fork.** To tell a driver gap
from a fork problem, run webprint's **original** module through the **old**
Python engine, on the same r3 test image. The old engine is pyzwebkitgtk
`v0.2.0` (`engine.py`, `target_counter.py`), which webprint's
`engine/webkit_engine.py` shim loads from `$PYZWEBKITGTK_SRC`.

1. Export both trees into a scratch directory outside both checkouts. Use
   `git archive`, not worktrees, so neither repository gets new metadata:
   - `mkdir -p <scratch>/pyz020 && git -C <pyzwebkitgtk checkout> archive v0.2.0 | tar -x -C <scratch>/pyz020`
   - `mkdir -p <scratch>/wp && git -C "$WEBPRINT" archive 936c079 | tar -x -C <scratch>/wp`
2. Run one original module with the step-2 `docker run` line, adding
   `-v <scratch>/wp:/work -v <scratch>/pyz020:/pyz:ro -w /work -e PYZWEBKITGTK_SRC=/pyz/src`
   and the script `/work/tests/render/<module>.py`.
3. Delete `<scratch>` when done.

Read the oracle's result this way:

- The oracle **passes** a check your port fails: the difference is in the
  driver or the port.
- **Both fail:** the problem is the fork or the environment.

**The oracle is not like-for-like on three points:**

- **Page geometry.** The old engine never sets `zwebkit-css-page-size`, so it
  takes page geometry from its own Python `parse_page_css`, not from the
  fork's `@page` handling. On a geometry check, "oracle passes, port fails"
  may be an r3 fork defect rather than a driver gap. Then it is class 4, and
  the "Fork logic" STOP condition applies: never fix it by parsing CSS in the
  driver.
- **Target counters.** Its target-counter pass relies on
  `WEBPRINT_TARGET_PAGES_FILE`, which r3 still honours as a fallback, so
  those checks may pass in the oracle. They are not ported either way.
- **Shared context and a leaked page map.** The old engine shares one web
  context across engines, and each `WebKitSession` sets
  `WEBPRINT_TARGET_PAGES_FILE` itself and never unsets it for an engine that
  is not closed (v0.2.0 `engine.py:421-429`, set only when not already set, and
  `:1030-1035`). So in the oracle
  a page map is written on every print. Keep that in mind when an oracle
  result and a port result differ.

1. **Driver gap.** The oracle passes the check and your port fails it, and the
   difference is in loading, page setup, the env-var dumps, `print_loaded`, or
   reuse after failure. Fix the driver and re-run. This is the only class you
   fix in code.
2. **Environment.** A missing tool or font: the failure text names a command or
   a font, or a check finds no glyphs for a script (e.g. the Arabic check in
   `test_footnotes.py` near `:1079`). Add the package to `tests/Dockerfile` and
   re-run.
3. **Python-rewrite dependency.** Only the three `test_vertical.py` checks
   that the old engine's multicol height rewrite served may land here.
   - **"inline style multicol height is normalised"** (`:141-150`) and
     **"author clipping (overflow:hidden) is preserved"** (`:190-194`): delete
     both, whatever they print. They tested which boxes the rewrite touched,
     and there is no rewrite. The first one's content probably fits its 120mm
     box anyway, so it would pass without fragmenting.
   - **"fixed-height multicol fragments across pages"** (`:183-188`): keep it
     if it passes on r3. It asserts all 12 markers and at least 2 pages, which
     only real fragmentation satisfies. If it fails, delete it and record it as
     a fork gap: "WebKit clips fixed-height multicol overflow instead of
     fragmenting it; webprint hid this with a Python height rewrite".
   - Record every deletion in `tests/README.md` under "Not ported".
4. **Anything else.** **STOP and report** with the output. This covers:
   - a fork behaviour check failing on r3 with the driver working;
   - a golden mismatch (`test_golden.py`);
   - a `test_perf.py` timing failure.

   Do not change the assertion, the threshold or the golden files. A golden
   baseline is regenerated
   (`WEBPRINT_UPDATE_GOLDEN=1 ./zwebkitgtk/test.sh render/test_golden.py`) only
   when a human approves it after looking at both renders.

**Flakiness.** Run the suite three times in a row, on r3 last. A check that
changes result between runs is flaky: report it, do not mark it skipped.

**Verify**: `./zwebkitgtk/test.sh` exits 0 under `WEBPRINT_STRICT_TESTS=1`,
with `revision=zwebkitgtk-2.54.5-r3` printed.

- The only `SKIP` lines are `known limitation:` ones from
  `test_footnotes_gaps.py`.
- `grep -c '^FAIL' <saved output>` is `0`.

### Step 7: The C++ mutation harness

Copy webprint's `tests/mutation/` into `zwebkitgtk/tests/mutation/`, excluding
`__pycache__/`. Then edit it.

**`mutations.json`.**

- Keep only the 9 entries with `"kind": "cpp"`: `cpp-margin-box-only-page-rule`,
  `cpp-footnote-reservation`, `cpp-running-element-reflow`,
  `cpp-per-width-clones`, `cpp-target-page-map`, `cpp-footnote-styled-runs`,
  `cpp-footnote-policy-parse`, `cpp-footnote-call-in-flow` and
  `cpp-footnote-rtl-body`.
- Rewrite each `"test"` from `tests/render/X.py` to `render/X.py`.

**`run_mutations.py`.**

- **`ROOT`.** Set `ROOT = os.path.abspath(os.path.join(HERE, ".."))` (`:33`).
  Today it is `HERE/../..`, which in the new layout is `/`. That turns every
  test path into `/render/X.py`, which python cannot open. Python exits 2, and
  `caught = rc != 0` (`:101`) then reports **every mutant caught**.
- **Remove the Python-mutation path.** Delete `apply_mutation`, `restore`, and
  their use in `main`.
- **Keep the C++ path.** Keep `--list`, `--only`, `--python` (the C++ path
  uses `args.python` at `:89`), `--check-patches`, `--with-cpp`, `--timeout`,
  `--build-timeout`, `--allow-survivors` and `--skip-baseline`. Keep the
  `finally` that reverse-applies the patch, verifies the revert, and rebuilds.
- **Add a baseline run to the C++ path.** Before applying each patch, run the
  entry's test unmutated, unless `--skip-baseline` is given. A test that
  already fails unmutated is `BASELINE FAIL` and does not count as caught.
- **Classify exit codes.**
  - A test exit code of 1 is caught; 0 is survived.
  - Any other code (2 = file not found, a negative code = a crash of the test
    process) is an error, reported as `ERROR` and counted as not behaving as
    expected.
  - A test timeout (`subprocess.TimeoutExpired`, which `run_test` lets
    escape today) is also `ERROR`, not an abort of the whole run.
  - Check that the test file exists before building.
  - An uncaught traceback also exits 1. Only the baseline run tells that
    apart from a real catch, so `--skip-baseline` weakens the classification.
    Say so in its `--help` text and in the README.
- **No mode flag.** A run without `--with-cpp`, `--check-patches` or `--list`
  must print `nothing run: pass --with-cpp or --check-patches` and exit 2.
  Today every entry is printed as `MANUAL` and the summary says `9/9`.

**`README.md` and `cpp/README.md`.**

- Describe the C++ mode only, invoked through `./zwebkitgtk/test.sh --mutations …`.
- Remove the stale parts: "two gaps", the `docker exec … ninja` and
  `webkit-dev` container instructions, and `cpp/README.md:117-118`'s mention
  of the deleted check `target-counter resolves to the target page`.
- Note that 07 is intentionally absent from the numbering.
- Add one line each for 06, 08, 09 and 10, from their `mutations.json` `note`.

**Verify**:

- `./zwebkitgtk/test.sh --mutations --check-patches` should print 9 `applies`
  lines, then `all C++ mutation patches apply`, and exit 0.
- `./zwebkitgtk/test.sh --mutations` should exit 2 with
  `nothing run: pass --with-cpp or --check-patches`.
- `./zwebkitgtk/test.sh --mutations --with-cpp` should print `caught by …` for
  all 9, end with `9/9 mutations behaved as expected`, and exit 0. Expect it to
  take hours.
  - If it cannot run in your environment, report it as **not run**, never as
    passed.
  - At minimum, run `--with-cpp --only cpp-target-page-map` (row 5).
- **Before any `--with-cpp` run, check that the image's build is up to date.**
  Run a real no-op build in a throwaway container. `$TEST_IMAGE` is the tag
  `test.sh` computes (step 2); for the default base it is
  `zwebkitgtk-test:zwebkitgtk_2.54.5-gtk4-ON`:
  `docker run --rm "$TEST_IMAGE" timeout 900 ninja -C /build -j 8 2>&1 | tail -5; echo "rc=${PIPESTATUS[0]}"`.
  `rc=124` is a timeout. Run it in bash (`PIPESTATUS` is bash-only).
  - **Do not use `ninja -n`.** The image's always-dirty `VerifyGlobs` step makes
    dry-run ninja stop after "Re-running CMake" without listing any compile
    step (measured), so it proves nothing.
  - **Expected:** `no work to do`, or only the glob re-check and CMake re-run
    lines, then `no work to do`.
  - **If it compiles sources** (`Building CXX`) or times out, each mutant would
    trigger a near-full rebuild, twice: STOP and report the output.

### Step 8: Docs and CI

- **`zwebkitgtk/README.md:67`.** Replace the webprint sentence with how to run
  `./zwebkitgtk/test.sh`, and point to `zwebkitgtk/tests/README.md`.
- **`CONTRIBUTING.md`, verify step 3.** Replace "run the consumer integration
  suite in `zipreport/webprint`" with `./zwebkitgtk/test.sh`.
- **`RELEASING.md`, "Preconditions and gates" item 4** (`:30-35`, "Consumer
  integration").
  - Rewrite it, titled **Fork tests**: `./zwebkitgtk/test.sh` against the new
    image, strict mode, zero FAIL lines.
  - Add this text to the item, as written: "The suite runs with the WebKit
    sandbox off, as webprint's CI did. A sandbox regression is caught only by
    a sandbox-on consumer run, such as pyzwebkitgtk's
    `scripts/test-container.sh`, which is an additional, optional check."
    Do not add a procedure for that script: it takes a host build tree and a
    runtime image that this repository does not produce.
  - The old item's "security/PDF" checks are dropped on purpose: they test
    webprint's wrapper and policy and are not ported. List this in
    `tests/README.md` under "Not ported".
  - Replace the old "Image CI … uses the same pin" sentence with: "CI's
    `image` job (manual dispatch) builds `zwebkitgtk/PIN` with `GTK4=ON` and
    runs this suite against it."
- **`RELEASING.md`, "Preconditions and gates" item 5** (`:36-37`). Change it to
  `./zwebkitgtk/test.sh --mutations --check-patches`, plus `--with-cpp` when a
  patch touched a file a mutant targets.
- **Leave** "Release steps" item 5 (updating consumers' pins) unchanged. It is
  about the consumers, not a gate for this repository.
- **`CHANGELOG.md`.** Add `## Unreleased` above the r3 section, with one
  bullet: the fork now carries its own paged-media test suite and C++ mutation
  patches (`zwebkitgtk/test.sh`), ported from webprint.
- **`.github/workflows/verify.yml`, job `image`.** Append the step
  `- name: Fork tests` / `run: bash zwebkitgtk/test.sh`.

**Verify**:

- `grep -n "Consumer integration\|consumer integration suite" CONTRIBUTING.md RELEASING.md`
  should return nothing.
- `python3 -c "import yaml; yaml.safe_load(open('.github/workflows/verify.yml'))"`
  should exit 0. If PyYAML is absent, use
  `ruby -ryaml -e 'YAML.load_file(".github/workflows/verify.yml")'`.

## Test plan & coverage

This plan's product is a test suite. Its own correctness is shown by three
things:

1. **The driver works.** The step-3 smoke test proves that `zwebkit-css-page-size`
   reaches the fork (`148 210`). The suite running green in strict mode
   (step 6) proves the rest of the driver: load, print, error paths and the
   env-var dumps.
2. **The ported checks can still fail.** Shown by the falsifiability bar
   below, mostly through the 9 C++ mutants.
3. **Nothing was silently dropped.** `tests/README.md` lists every deleted
   check with its reason. The reviewer compares it against
   `diff -ru -x __pycache__ "$WEBPRINT/tests/render" zwebkitgtk/tests/render`,
   which should show import changes plus exactly the edits listed in step 5
   and any step-6 class-3 deletions.

The layer is integration throughout: real fork, real PDFs, inspected with
poppler and pypdf. There are no mocks. The fork's behaviour is only
observable in a printed PDF.

These tests deliberately do not cover:

- the patches the sweep found no direct test for: 0003 (an API adaptation),
  0007 (margin boxes under a non-unit scale/DPI: no test sets `dpi`), 0024
  (margin-box drawing in page device space, covered only implicitly) and 0029
  (margin computed values);
- falsifiability for patches other than the 9 mutated ones.

Record both in `tests/README.md` as known gaps. Filling them is a follow-up,
not part of a port.

### Falsifiability bar

Commit first. Every mutant below is applied and reverted by
`run_mutations.py`, inside a `--rm` container, against the image's source
tree. Your checkout is never touched. Rows 1-9 are one `--with-cpp` run. Rows
10-12 mutate the driver or the runner in your checkout: commit first, mutate,
run, then `git checkout -- <file>` and check with `git diff --exit-code`.

| # | Delete / revert this | This test must fail | Observed failure |
|---|---|---|---|
| 1 | `cpp/01-page-rule-guard.patch` (PageRuleCollector drops margin-box-only `@page`) | `render/test_native_paged.py` ("margin-box-only @page paints (C2)") | |
| 2 | `cpp/02-footnote-reservation.patch` | `render/test_footnotes.py` | |
| 3 | `cpp/03-running-element-reflow.patch` | `render/test_native_paged.py` | |
| 4 | `cpp/04-per-width-clones.patch` | `render/test_native_paged.py` | |
| 5 | `cpp/05-target-page-map.patch` (every id on page 1) | `render/test_target_pages.py` ("ch2 maps to a later page") | |
| 6 | `cpp/06-footnote-styled-runs.patch` | `render/test_footnotes.py` | |
| 7 | `cpp/08-footnote-policy-parse.patch` | `render/test_footnotes.py` | |
| 8 | `cpp/09-footnote-call-in-flow.patch` | `render/test_footnotes_gaps.py` ("call marker advance is reserved in layout") | |
| 9 | `cpp/10-footnote-rtl-body.patch` | `render/test_footnotes.py` | |
| 10 | In `_driver.py`, set `zwebkit-css-page-size` to `False` always | `render/test_page_sizes.py` ("named A5 page size") | |
| 11 | In `_driver.py`, ignore `target_pages_file` (do not set `zwebkit-target-pages-file`) | `render/test_target_pages.py` ("page map through the print setting") | |
| 12 | In `_driver.py`, ignore `measure_only` (always set `zwebkit-target-pages-only` to `False`) | `render/test_target_pages.py` ("measure-only print paints nothing") | |
| 13 | In `_driver.py`, set `zwebkit-css-page-size` to `True` always (ignore `page_size`) | `render/test_page_sizes.py` ("warm session custom size 100x150") | |
| 14 | In `run_mutations.py`, restore `ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))` | `./zwebkitgtk/test.sh --mutations --with-cpp --only cpp-target-page-map` must report `ERROR` (test file not found) **before building**, not `caught` | |

For rows 2-4, 6, 7 and 9, the test is the whole module: the row passes when
the module prints at least one `FAIL` line and exits 1. Quote the `FAIL`
labels in the report. `cpp/README.md` (`:47-118` in webprint) names the
checks expected to fail for mutants 01-05.

Checked against the template's seven-question gate. The questions are: does
the mutation compile; does it mutate the subject and not the assertion; is
the test reachable; does the selector match; does it fail for the stated
reason; can a wrong implementation satisfy the assertion; which way does a
zero value fall. For rows 10-14:

- Row 10 compiles (a literal change).
- It mutates the subject (the driver), and `test_page_sizes.py` is reached
  (no earlier guard).
- It fails for the stated reason: a wrong page size, measured by
  `mediabox_mm`.
- The zero side is A4 or Letter, which fails `abs(w - 148) < 3`.

Row 12 exists because "does not leak" and "footnote painted after a
measure-only pass" are both satisfied by an implementation that never makes a
measure pass. Question 6, "a wrong implementation that satisfies the
assertion", names exactly that. "Measure-only print paints nothing" closes it.
Its zero side, an empty output, is the passing side. So it is paired with the
driver's own check that a missing or empty PDF is a `RenderError`. A print
that produced nothing fails as an error, not as a pass.

## Code review

**Executor: self-review before you report.** Do these and state the outcome of
each in your report:

- Re-read the diff against "Why this matters". Is the fork now testable from
  this repository alone, with a stated, complete list of what was not ported?
- Run `diff -ru -x __pycache__ "$WEBPRINT/tests/render" zwebkitgtk/tests/render`.
  Every hunk should be an import change or an edit named in step 5 or step 6.
- Check that the driver contains no logic copied from the old Python engine:
  no CSS parsing, no style rewriting. If a check only passes with such logic,
  it is class 3 or class 4, not a driver fix.
- Nothing left behind: no debug prints, no scratch PDFs in the tree, no
  `__pycache__`.
- Report honestly. List what was not run (for example `--with-cpp`) and every
  deviation, with its reason.

**Reviewer: what to scrutinize in this specific change.**

- **The driver's lifetime of web processes.** If two `WebKitEngine` instances
  share a web process, the env-var dump checks
  (`WEBPRINT_TARGET_PAGES_FILE`, `WEBPRINT_FOOTNOTE_DUMP`) read stale
  environment. Then they pass or fail depending on module order. Check that
  every engine gets its own `WebContext`, created in `__init__`.
- **The step-5 rewrites of `test_target_pages.py`.** These are the only new
  assertions. The others are copied. For each new check, ask whether a wrong
  implementation could satisfy it (question 6 of the template's gate). "Footnote painted after a measure-only pass" passes if
  the measure pass is a no-op; "measure-only print paints nothing" (row 12)
  is what tells them apart.
- **Class assignments in step 6.** A failure filed as a "driver gap" and fixed
  in the driver may really be a fork regression made to pass by driver logic.
  Every driver fix in step 6 should come with the oracle result (old engine,
  same r3 image) showing the check passes there.
- **What a green suite still would not catch.** Patches with no mutant: only 9
  of 70 patches are proven to have a failing test. And golden baselines that
  match because fonts happen to match. The golden files were made on an
  unknown machine. If they pass here, note which fonts the test image has.

## Done criteria

All must hold:

- [ ] `for f in zwebkitgtk/*.sh; do bash -n "$f"; done` exits 0.
- [ ] `bash zwebkitgtk/regen.sh --check` exits 0 and still reports 70 patches.
      The tests live outside `Source/`, so the series is unchanged.
- [ ] The saved output of the final `./zwebkitgtk/test.sh` run shows
      `revision=zwebkitgtk-2.54.5-r3`: the image built from the r3 tag, or
      `ghcr.io/zipreport/zwebkitgtk:2.54.5-r3`. A later release's revision is
      also acceptable, if one exists when you run this; say which.
- [ ] `./zwebkitgtk/test.sh` exits 0 with `WEBPRINT_STRICT_TESTS=1`.
      `grep -c '^FAIL'` on its output is `0`, and the result is the same on
      three consecutive runs.
- [ ] `./zwebkitgtk/test.sh --mutations --check-patches` exits 0 for all 9
      patches.
- [ ] Every falsifiability row has its observed failure output in the report.
      Rows 1-9 come from `--with-cpp`, or are marked **not run** with the
      reason, never as passed.
- [ ] `grep -rn "webkit_engine\|pyzwebkitgtk\|target_counter" zwebkitgtk/tests --include='*.py'`
      returns nothing. `tests/README.md` may name pyzwebkitgtk in its
      "Not ported" reasons.
- [ ] `zwebkitgtk/tests/README.md` lists every check that was not ported, with
      its reason, and the patches that have no direct test.
- [ ] `git status --porcelain` shows only paths in the Scope list, plus
      `plans/`.
- [ ] The code-review self-check is done and its outcome is in the report.
- [ ] The `plans/README.md` status row is updated. This does not apply if a
      reviewer dispatched you and said they maintain the index.

## STOP conditions

Stop and report back (do not improvise) if:

- **Drift.** The "Current state" excerpts do not match: this repository is not
  at `13e0e76f` content for the in-scope files, or webprint is not at
  `936c079`.
- **Smoke test.** Step 3 prints anything other than `148 210` on an r3 image,
  after confirming the image revision.
- **Class 4.** Any failure from step 6, class 4. That means a fork behaviour
  check failing with a working driver, a golden mismatch, or a perf timing
  failure. Report the module, the check label and the output.
- **Fork logic.** A ported check can only be made to pass by adding CSS or
  document rewriting to the driver.
- **Mutation patches.** Any of the 9 fails `--check-patches` on the checkout,
  or a `--with-cpp` run prints `patch does not apply cleanly` (the image's
  tree).
  That means the patch series changed under it, and regenerating the mutant is
  a judgement call for the maintainer.
- **Measure-only paints.** "Measure-only print paints nothing" fails on an r3
  image with the driver working. It was measured as 0 characters while
  planning, so a failure means the fork or the driver differs from the
  prototype.
- **Out of scope.** Anything would require editing `Source/`,
  `zwebkitgtk/Dockerfile`, `zwebkitgtk/build.sh`, the webprint repository or
  pyzwebkitgtk.

## Maintenance notes

- **CI.** The CI step runs only on a manual dispatch with `build_image` set
  and `vars.ZWEBKIT_RUNNER_AVAILABLE == 'true'`. It shares the 360-minute job
  limit with the build, and `test_perf` runs right after a build, so expect
  timing noise there.
- **Rebases.** On every upstream rebase (`rebase.sh`), the C++ mutation patches
  carry hunk offsets against `PrintContext.cpp`, `PageRuleCollector.cpp` and
  `WebPrintOperationGtk.cpp`. From the repository root, run
  `WEBPRINT_FORK_SRC="$PWD/zwebkitgtk/build/webkitgtk-$(cat zwebkitgtk/PIN.new)" ./zwebkitgtk/test.sh --mutations --check-patches`
  (the tree `rebase.sh` writes), then the plain command on the checkout once
  the rebase is committed. A mutant that stops
  applying is regenerated by hand against the new tree.
- **Fonts.** The golden baselines depend on fonts and poppler. A change to
  `tests/Dockerfile`'s packages, or to the base image's Ubuntu release, can
  move them. Regenerate only after looking at both renders.
- **`test_perf.py`.** It is a timing tripwire (`WEBPRINT_PERF_CEILING_S`,
  default 60 s; scaling slack 6.0) on whatever machine runs it. If CI runners
  are slower, raise the ceiling through the environment, not in the file.
- **Webprint.** Its copies of these tests stay broken until webprint moves to
  the current bindings. From now on, this repository's copies are the ones
  that count. Changes made to webprint's copies later will not flow here.
- **Deferred.** Tests for 0003, 0007, 0024 and 0029, and mutants for the
  patches that have none.
