# Changelog

All notable changes to **ZWebKitGTK** are recorded here. Versions are
`zwebkitgtk-<upstream-webkitgtk>-r<N>`; upstream base tags are
`webkitgtk-<version>`.

## Unreleased

- **Upstream base is now WebKitGTK 2.54.6 (#30)**, a bug-fix release. Upstream
  changes that touch paged media:
  - setting `selectorText` on an `@page` rule from script now takes page
    selectors, the fork's `:nth()` included;
  - the weight of a page name in `@page name:first` is now read from the name
    itself, not from the pseudo-class;
  - a page selector without a style sheet no longer crashes the parser.
- **PDFs embed only the glyphs they use (patch 0073, #31).** TrueType fonts used
  to be embedded whole: one letter of DejaVu Sans made a 384 KB PDF, now 5 KB. A
  font that forbids subsetting, or cannot be subsetted, is still embedded whole.
  Static TrueType web fonts in WOFF and WOFF2 format are now embedded as fonts too,
  instead of being drawn as Type 3 glyphs.
- **Footnotes and page margin boxes use the document's fonts (patch 0074, #33):**
  `@font-face` fonts, every name of the `font-family` list, and the body's
  fallback font. Before, only the first name was looked up, among installed fonts;
  if it was not found, most of a footnote's text could be cut away. Characters whose
  font file is not loaded when printing starts, because no text of the page itself
  uses it, are printed in the next font of the list.
- **`@page` margins no longer scale the page when the print job's margins apply
  (patch 0075, #33).** Without `zwebkit-css-page-size`, a document with other
  margins than the job's was laid out on its own margins and then scaled to the
  job's, which could cut or remove footnotes. Such documents now print at their
  real size, so text size and page breaks can change.
- **A block with another page name starts a new page (patch 0076, #34).** Before,
  `page: <name>` on a block chose the margin boxes of a page that the block shared
  with its neighbours. A page now takes the name of its first block in flow, so
  a name on `body` no longer wins over the name of a block inside it. A name on
  an inline element, a float, a positioned box, or a block inside an inline
  element has no effect on a page with other content. Documents that use several
  page names can get more pages.
- **Long tables repeat their header and keep rows whole (patch 0077, #35).** The
  `thead` prints at the top of each page that starts with a row of the table. A
  table with such a header does not split its rows, or rows that a `rowspan` cell
  joins, when they fit on a page below the header; without one, `break-inside:
  avoid` on a row or a cell keeps rows whole. A header more than half a page high
  is not repeated. Tables inside flex or grid items, in vertical writing mode, or
  in documents with footnotes print as before. Documents with long tables can break
  pages at other places than before.
- **Printing to a file without the dialog leaves the recent-files list alone
  (patch 0078, #40).** `webkit_print_operation_print()` with the "Print to File"
  printer and an output URI now writes the PDF without GTK's file printer. GTK added
  each PDF to the user's list of recently used files and saved the list with `fsync`
  in the main thread, which could stall the program on a busy disk. A program that
  wants its PDFs in the list must add them with `gtk_recent_manager_add_item()`.
  Printing from the dialog is unchanged. Calling `webkit_print_operation_print()`
  again from the `failed` signal of the same operation now works; before, the second
  print was lost.
- **No empty page before the first or after the last section (patch 0079, #74).**
  `section { break-before: page }` printed an empty first page, and `break-after:
  page` an empty last one, unless nothing separated the section from the page edge;
  the default margin of `body` was enough. A forced break on the first or last box
  of a block is now a break of that block, and has no effect at the start or the
  end of the document. A block whose first box has `break-before: page` therefore
  moves to the new page whole, with its padding and border. `break-after: page`
  followed by `break-before: page` is one break, also when the second box has a
  margin; an empty box between the two has a blank page of its own, with or without a
  margin. Documents with such breaks can have fewer pages than before. Not covered:
  the first or last box in a table cell, in a flex or grid item, or in an inline.
- **CSS lengths have their size on paper (patch 0080, #47).** Page content used to
  print 6.7% too large: a box of 100mm measured 106.7mm, and 20pt text was 21.3pt.
  It now prints at its CSS size, so a cover of `height: 297mm` fits on an A4 page.
  **Every document changes:** text and footnotes are smaller, more fits on a page,
  and pages break at other places. If you made up for the old size with `zoom`, a
  smaller font or shorter boxes, remove that. Page margins and the text of margin
  boxes had the right size and do not change, except for `vw`, `vh` and `%` lengths
  in margin boxes.
- **New dependency:** HarfBuzz 4.4.0 or later with its subset library. If you
  copy the libraries out of the image, or install its runtime packages by hand,
  add `libharfbuzz-subset0`.

## zwebkitgtk-2.54.5-r6 — 2026-12-25

Fork revision 6 (72 patches, 58 files, 132 hunks) on upstream **WebKitGTK 2.54.5**.

- **Multi-column content no longer loses or cuts text in print (patch 0072,
  #26, #10).** A box with `column-count` or `column-width` still prints as one
  column, but now breaks across pages as the same box without columns does:
  - the text line at a page break is no longer cut in half and printed on both
    pages;
  - content that overflows a `height` or `max-height` continues on the next
    pages, and the document no longer shrinks to fit it. `overflow: hidden`
    still clips it.
  Such documents can break pages at other places than before. Nothing to
  configure.
- `column-span: all` boxes stay in place when `@media print` removes the columns.
  They used to print after the rest of their container's content.

## zwebkitgtk-2.54.5-r5 — 2026-12-21

Fork revision 5 (71 patches, 55 files, 126 hunks) on upstream **WebKitGTK 2.54.5**.

- **Breaking renames:** the environment variables `WEBPRINT_TARGET_PAGES_FILE`
  and `WEBPRINT_FOOTNOTE_DUMP` are now `ZWEBKIT_TARGET_PAGES_FILE` and
  `ZWEBKIT_FOOTNOTE_DUMP`, and the WebCore setting `WebPrintPagedMedia` is now
  `ZWebKitPagedMedia`. Embedders setting the old names must switch; the
  `zwebkit-*` print settings are unchanged. The test harness's `WEBPRINT_*`
  variables are `ZWEBKIT_*`, the portable patch is
  `zwebkitgtk/patches/zwebkitgtk-paged-media-2.54.patch`, and the feature branch
  is `zwebkitgtk/paged-media-2.54`.
- The fork now carries its own paged-media test suite and C++ mutation patches
  (`zwebkitgtk/test.sh`).
- Docs: the fork never normalised multi-column print heights; that was a
  rewrite in pyzwebkitgtk 0.2.0, removed in 0.3.0. The docs now record the
  limitation: multi-column content prints as one column, and when it overflows
  a `height` or `max-height` the printed document shrinks and part of that
  content can be missing; leave both unset (#10).

## zwebkitgtk-2.54.5-r4 — 2026-12-16

Fork revision 4 (71 patches, 55 files, 126 hunks) on upstream **WebKitGTK 2.54.5**.

- **CSSOM edits next to an `@page` rule no longer abort the web process
  (patch 0071, #4):** once a script had read an `@page` rule through the CSSOM
  (`sheet.cssRules[i]`), any later change to that cached style sheet
  (`style.setProperty`, `insertRule`, a margin rule's style) aborted the web
  process, and with it the page or print job. Such edits now apply; inserting
  `@page` inside a style rule still throws `HierarchyRequestError`. A style
  sheet whose `@page` rule holds other at-rules with a `url()` (for
  example `@page { @font-face { src: url(f.woff) } }`) is no longer shared
  between documents. Nothing to configure.

## zwebkitgtk-2.54.5-r3 — 2026-12-15

Fork revision 3 (70 patches, 55 files, 125 hunks) on upstream **WebKitGTK 2.54.5**.

- **Embedder print settings (patch 0070):** `zwebkit-*` GtkPrintSettings keys
  are forwarded from the UI process to the web process for each print job.
- `zwebkit-css-page-size` applies the first page's `@page` size and margins,
  resolved for print media (linked stylesheets and `@media print` included)
  after `beforeprint`, to the print job, and lays the document out on that
  paper; a root or body `page: <name>` selects `@page <name>`. Lengths are used
  unrounded; values within 0.01pt of the job's keep the job's exact geometry.
  Any invalid value (a page or content dimension outside 1in..200in, a negative
  or over-200in margin, a non-finite length) discards the whole CSS geometry,
  size included: the job's paper and margins are used for paper and layout.
- `zwebkit-target-pages-only` requests the measure-only target-counter pass,
  **replacing the root-marker attribute** (breaking for consumers that set the
  attribute); document content can no longer trigger it.
- `zwebkit-target-pages-file` names the page-map file per print job;
  `ZWEBKIT_TARGET_PAGES_FILE` remains a debug fallback. A failed write fails
  the print job (print error `Generic`) and removes the partial file when the
  path named it directly when opened (not a symlink or a device).
- Python bindings: [`pyzwebkitgtk`](https://github.com/zipreport/pyzwebkitgtk)
  0.3.0 uses these settings.

## zwebkitgtk-2.54.5-r2 — 2026-12-14

Fork revision 2 (69 patches, 52 files, 115 hunks) on upstream **WebKitGTK 2.54.5**.

- **Print-path optimisation:** patch 0069 adds a measure-only first print pass
  for `target-counter()` — the page map is dumped and pages are emitted blank
  without painting content/margin boxes/footnotes; the marker attribute is
  consumed so a reused page prints normally on pass 2.
- **Release tooling/docs from the repo move:** tooling moved under `zwebkitgtk/`,
  image renamed to `zwebkitgtk:<ver>-gtk4-ON`, manifest written to
  `/usr/share/zwebkitgtk/version`, release/support/security documentation,
  opt-in `verify` and `upstream` workflows.
- Python bindings extracted to [`zipreport/pyzwebkitgtk`](https://github.com/zipreport/pyzwebkitgtk);
  its second pass reuses the loaded page and injects overrides as a user style
  sheet.

## zwebkitgtk-2.54.5-r1 — 2026-12-14

Fork revision 1 (68 patches) on upstream **WebKitGTK 2.54.5**.

- Rebased the paged-media series onto WebKitGTK 2.54.5; ported
  `PageRuleCollector` to `Vector<Ref<StyleRulePage>>` and adapted
  `PrintContext` consumer loops.
- Includes native `@page` margin boxes (all 16), `counter(page)`/`counter(pages)`,
  `:first`/`:left`/`:right`/`:nth()`/`:blank`, named pages and page sizes,
  `string-set`/`string()` with `first`/`start`/`last`, `content: element()`
  running elements (styled runs, inline images, backgrounds/borders/subtrees),
  typed `target-counter()` parsing and page map, footnotes (`float: footnote`,
  inline calls/markers, styled runs, inline images, author insets,
  `counter-reset: footnote`, `footnote-policy`, page-bottom reservation,
  continuation, RTL/bidi layout) and vertical writing modes for margin
  boxes/footnotes.

## Earlier history (archived)

- **2.54.1** — series on WebKitGTK 2.54.1;
  superseded by the 2.54.5 rebase.
- **2.52.6** — initial fork with native `@page`
  margin boxes and `string-set`; archived.
