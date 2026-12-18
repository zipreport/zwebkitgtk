# ZWebKitGTK paged-media tests

Integration tests of the fork's CSS Paged Media support (margin boxes,
`string-set`/`element()`, named pages, footnotes, `target-counter` page map,
vertical writing, embedder print settings), plus the C++ mutation patches that
prove the suite can fail. Real fork, real PDFs, inspected with poppler and
pypdf; no mocks.

## Run

```sh
GTK4=ON ./zwebkitgtk/build.sh                     # the image under test (hours), once per revision
./zwebkitgtk/test.sh                              # the whole suite
./zwebkitgtk/test.sh render/test_golden.py        # single modules, paths relative to zwebkitgtk/tests
./zwebkitgtk/test.sh --mutations --check-patches  # do the 12 C++ mutation patches apply to this checkout?
./zwebkitgtk/test.sh --mutations --with-cpp       # run the mutants (hours: two incremental rebuilds each)
```

- `BASE_IMAGE` (default `zwebkitgtk:<PIN>-gtk4-ON`) selects the fork image, for
  example `BASE_IMAGE=ghcr.io/zipreport/zwebkitgtk:2.54.5-r4`. `test.sh` layers
  `tests/Dockerfile` on it (xvfb, PyGObject, poppler, pypdf, fonts) and prints the
  image's `revision=`. It refuses a GTK 3 base, and an image whose patch series
  differs from this checkout's (`ALLOW_STALE_IMAGE=1` overrides).
- It bind-mounts this checkout, so the Docker daemon must see its path: no
  remote `DOCKER_HOST`, no docker-in-docker.
- Strict mode (`WEBPRINT_STRICT_TESTS=1`) is the default: a skip is a FAIL unless
  it is a `known limitation:`. The WebKit sandbox is off
  (`WEBKIT_DISABLE_SANDBOX_THIS_IS_DANGEROUS=1`); with it on, the web process
  cannot write the page-map and footnote dumps into the tests' temp directories.
- `WEBPRINT_UPDATE_GOLDEN=1 ./zwebkitgtk/test.sh render/test_golden.py`
  regenerates the golden baselines, only after a human has looked at both renders.
  The container runs as root, so the files come out root-owned: fix with
  `sudo chown -R "$USER" zwebkitgtk/tests/fixtures`.
- `WEBPRINT_PERF_CEILING_S` raises the `test_perf.py` ceiling (default 60 s).
- After a rebase, check the mutation patches against the tree `rebase.sh` wrote:
  from the repository root,
  `WEBPRINT_FORK_SRC="$PWD/zwebkitgtk/build/webkitgtk-$(cat zwebkitgtk/PIN.new)" ./zwebkitgtk/test.sh --mutations --check-patches`.
  Plain `--check-patches` checks the checkout's own `Source/`.

`_driver.py` is a small PyGObject driver (load a file in a WebKit 6.0 view, print
it to PDF through `WebKit.PrintOperation`). Every `WebKitEngine` gets its own
`WebContext`, hence its own web process, so the `WEBPRINT_TARGET_PAGES_FILE` and
`WEBPRINT_FOOTNOTE_DUMP` variables a test sets before constructing an engine
reach the fork. A web process that dies raises `RenderCrash`, not `RenderError`.
The driver has no CSS parsing or document rewriting: the page geometry comes from
the fork (print setting `zwebkit-css-page-size`).

## Provenance

Ported from `zipreport/webprint` commit `936c079` (`tests/render/`,
`tests/_common.py`, `_golden.py`, `run_all.py`, `fixtures/golden/`,
`tests/mutation/`; LGPL-2.1, same family as this repository). Imports changed
from `webkit_engine` to `_driver`; the `WEBPRINT_*` variable names are kept so the
files stay comparable. webprint is being discarded: these copies are now the only
ones. Environment: Ubuntu 24.04 fonts are DejaVu plus `fonts-droid-fallback` (CJK
in `test_vertical.py`); poppler-utils is not pinned, so the golden baselines can
move with it or with the fonts.

## Not ported

- Everything that tests webprint rather than the fork: `engine/`, `cli/`, `pdf/`,
  `runtime/`, `security/`, `pdf/test_target_counter_unit.py`. The old RELEASING
  "security/PDF" checks are dropped for the same reason.
- The Python mutations in webprint's `mutations.json` (they mutate webprint files).
- `render/test_page_sizes.py`: the `parse_page_css` unit checks (reads base
  size/margin, named `@page` ignored, margin-box margin ignored, linked
  stylesheet honoured, malformed and unknown-ident sizes ignored, linked
  stylesheet traversal ignored): they test a webprint Python function that no
  longer exists. The check "output path with spaces/#-safe": it tests URI quoting
  of the old Python engine, not the fork. The 18mm band of "warm session keeps a
  band's CSS size" became 30mm: the fork discards CSS geometry under 1in (the job's
  paper is used), which the new check "a page under 1in falls back to the job's
  paper" pins.
- `render/test_target_pages.py`: Phase 3 ("target-counter resolves to the target
  page") and F3 ("target-counter override wins over author rule") and the
  warm-session `target-counter on a warm session` / `session renders normally after
  a target-counter document` checks: they test the Python bindings' override style
  sheet (pyzwebkitgtk), not the fork. The warm-session block was replaced by the
  print-setting checks ("page map through the print setting", "measure-only print
  paints nothing", "measure-only pass does not leak into the next print"), and the
  combo check by "footnote painted after a measure-only pass" (no page-number
  equality, which needs the bindings' override).
- `render/test_vertical.py`: "inline style multicol height is normalised" and
  "author clipping (overflow:hidden) is preserved": they tested which boxes webprint's
  multicol height rewrite touched, and there is no rewrite. "fixed-height multicol
  fragments across pages": it failed on r4 (markers 0-4 of 12 survive, i.e. 5 of 12
  paragraphs). Fork gap: WebKit clips fixed-height multicol overflow instead of
  fragmenting it; webprint hid this with a Python height rewrite. The helper
  `col_doc`, used only by the deleted checks, went with them.

## Known gaps

No direct test for:

- patch 0003, an API adaptation with no behaviour of its own (the build is its
  test);
- patch 0024's page-blank scan in `PrintContext.cpp`, a `lower_bound` that skips
  pages a box cannot intersect. It gives the loop's output for boxes inside the
  page rects; a box at or below the last page's bottom no longer marks the last
  page, where the old loop's open-ended last page did. Also its device-space
  drawing of footnotes under a non-unit print scale (only margin boxes are
  checked, by mutant 11);
- patch 0029's margin-box `color`; relative lengths (em, rem, %, vw, vh);
  `height`, `min-height` and `max-height` (absolute `width`, `min-width` and
  `max-width` are checked by `test_native_paged.py`, SZMAX/SZMIN); font-size
  keywords and `smaller`/`larger`; `font-weight`; and the size, style and weight
  parts of the `font` shorthand (P15/P17 checks only its family). Its `var()`
  resolution is checked by `test_native_paged.py` (P15/P17, content) and
  `test_margin_boxes.py` (issue 11, content and `font-size`), and pinned by
  mutant 12;
- patch 0071's second behaviour: rule traversal now descends into `@page`
  children, which changes sheet caching, nesting-rule detection, subresource
  loading state and subresource URL collection for a sheet whose `@page` holds
  other at-rules. Only the CSSOM reattach path is checked, by mutant 13.

Patch 0007's inverse-scale correction is no longer in the tree: 0024 replaced
it. The 12 mutants pin 11 fork patches (mutants 06 and 09 both mutate 0064); no
other patch is proven to have a failing test.
