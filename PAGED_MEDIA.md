# CSS Paged Media in ZWebKitGTK

This document is the detailed feature and gap reference for the native CSS
Paged Media implementation in ZWebKitGTK. It describes what the library
implements, how it behaves, and what is missing or intentionally bounded.

The implementation lives in the WebKitGTK fork itself (WebCore layout/print and
the GTK print path), not in a JavaScript pagination polyfill. It is active by
default through the WebCore setting **`ZWebKitPagedMedia`** (default `true`);
setting it to `false` restores upstream WebKitGTK print behaviour.

The Python binding layer (`zipreport/pyzwebkitgtk`) adds two-pass
`target-counter()` orchestration and an optional Paged.js compatibility mode
(`--paged`), but all paged-media features below are native library behaviour.

---

## 1. Supported CSS

### 1.1 Page model and `@page` rules

| Feature | Support | Notes |
|---|---|---|
| `@page { ... }` page context | Yes | page descriptors and nested margin at-rules |
| `size` | Yes | named sizes and dimensions (`A3`, `A4`, `A5`, `B4`, `B5`, `JIS-B4`, `JIS-B5`, `Letter`, `Legal`, `Ledger`, custom lengths), portrait/landscape orientation; applied to the print job by the fork when the embedder sets the `zwebkit-css-page-size` print setting (patch 0070), resolved for print media from the first page's `@page` rules |
| `margin`, `margin-top/right/bottom/left` | Yes | describes the page content box and margin bands |
| Margin-box-only `@page` rules | Yes | a rule with `@top-*`/`@bottom-*`/etc. and no declarations is still collected and matched |
| Page declarations after margin boxes | Yes | declarations are not swallowed by a preceding nested margin at-rule |
| Named pages | Yes | `page: <custom-ident>` on an element (or `body`) selects `@page <name>`; a block with another page name than the block before it starts a new page, and the first block in flow on a page names it. Flex and grid items, table cells, floats, positioned boxes and blocks inside an inline element start no page of their own; a float, a positioned box or a block inside an inline element names a page only when nothing else is on it. Of columns side by side, the first one in the document names the page. Page breaks in a document with footnotes are approximate, and so are its page names; `page` serialises in CSSOM as a custom-ident, not a string |
| `:first` | Yes | overrides base rules on page 1 |
| `:left` / `:right` | Yes | based on the print page's side/parity |
| `:nth(An+B)` | Yes | integer `An+B` forms such as `:nth(2)`, `:nth(3n)`, `:nth(-n+2)`; invalid forms such as `:nth(2px)` are rejected |
| `:blank` | Yes | matches a page with no rendered box intersecting its band; useful for forced empty pages |
| `@page` cascade | Yes | UA → user → author, specificity ordering, per-box cascade; a higher-priority rule overrides only the properties it declares |
| Margin-box `vertical-align` | Yes | `top`, `middle` (default), `bottom` within the margin band |
| `break-before` / `break-after` / `break-inside` | Yes (via WebKit fragmentation) | normal page breaks and `break-inside: avoid` layout are handled by WebKit's print pagination; a forced break on the first or last box of a block belongs to that block, and has no effect at the start or end of the document (not in table cells, flex and grid items, or blocks inside an inline) |
| Tables longer than a page | Yes, with limits | the `thead` is printed again at the top of each page that starts with a row, and rows (or rows joined by `rowspan`) that fit on a page below it are then not split; without a `thead`, `break-inside: avoid` on `tr`, `td` or `th` keeps rows whole. A page that starts inside a split row, or inside rows joined by `rowspan` that are higher than a page, or with a row that fits on it only without the header, has no header. Not repeated: `tfoot`, a header that is itself split at a page end, a header more than half a page high, content of a header cell that has a layer of its own (for example `opacity`). A table in a block of fixed height that has `break-inside: avoid`, and that is higher than this block, can print without either. Tables inside flex or grid items, in vertical writing mode, or in a document with footnotes print without either |
| Body-level named page | Yes | `body { page: name }` (or on the root element, which wins) selects the named page; with `zwebkit-css-page-size` its size/margins set the paper, and the layout uses that paper |

**Size on paper:** CSS lengths in the page content have their real size: 96px, 1in
and 25.4mm are the same length on paper. A document that is wider than the page is
made smaller to fit, down to two thirds of its size. The size of a page in pixels
is rounded up to whole pixels, so a box as high as the page fits on it.

**Geometry gaps:** with `zwebkit-css-page-size`, the CSS geometry is applied in
the web process: PDF output (print to file) gets it, but a physical printer job
keeps the media chosen in the UI process. The geometry comes from the first
page's `@page` rules, after `beforeprint` handlers run; values within 0.01pt of
the job's keep the job's exact paper and margins. If any value is invalid — a
page or content dimension outside 1in..200in, a negative margin or one over
200in, or a non-finite length — the whole CSS geometry is ignored, the valid
size included, and the job's paper and margins are used, for layout too. The
paper is chosen before layout, so only a root or body `page` value selects it
(an element without a box, e.g. `display: contents` or `none`, gives none): a named page
started by a descendant on the first page gets that page's margin boxes but
not its size or margins.
Page size and page margins are a property of the print job: without
`zwebkit-css-page-size`, `@page` sizes and margins have no effect. They are
not per-page changes; a named page on an element changes matched `@page` rules
and margin boxes, but cannot change paper geometry mid-document. Page-box
features outside this subset — `marks`, `bleed`, `page-orientation`, crop/fold
marks — are not implemented. `:nth(... of <selector>)` syntax is not supported.

### 1.2 Page margin boxes (all 16)

The fork paints every CSS §4 margin box:

| Group | Boxes |
|---|---|
| Corners | `@top-left-corner`, `@top-right-corner`, `@bottom-left-corner`, `@bottom-right-corner` |
| Horizontal | `@top-left`, `@top-center`, `@top-right`, `@bottom-left`, `@bottom-center`, `@bottom-right` |
| Side (rotated) | `@left-top`, `@left-middle`, `@left-bottom`, `@right-top`, `@right-middle`, `@right-bottom` |

Positioning follows the CSS margin-box grid: horizontal boxes in the left/
center/right thirds of the top/bottom bands, side boxes rotated in the left/
right margins at 1/6, 1/2 and 5/6 of content height, corners in the corner
squares. `@page :first` (and other page selectors) can override individual
boxes; an override replaces only the box properties it declares.

Supported `content` values in margin boxes:

- String literals and concatenation, including `var(--custom-property, fallback)`.
- `counter(page)` and `counter(pages)` (current page / total pages).
- `string(name)` and `string(name, first | start | last)` (see §1.3).
- `content: element(name)` running elements (see §1.3).
- `content: "text" / "alt"` alt-text syntax is accepted without hanging (the
  replacement text is used; alt text is not painted).
- Literal text such as `content: "counter(page) literal"` stays literal: only
  the parser-recognised content items are evaluated.

Supported margin-box styling:

- `content`, `font` shorthand and `font-family`, `font-size`, `font-weight`,
  `font-style`, `color`
- `text-align` (`left` / `center` / `right` within the box region)
- `vertical-align` (`top` / `middle` / `bottom`)
- `width`, `height`, `min-width`, `max-width`, `min-height`, `max-height`
  (used width/height clamp to min/max; `min-width` wins over `max-width`)
- Long content wraps inside the box rather than being clipped.

**Fonts:** margin boxes and footnotes look up `font-family` as the body does,
`@font-face` fonts included, but use only font files that are loaded when
printing starts. WebKit loads a file when text of the page itself needs it; with
`unicode-range`, that holds for each file. Characters whose file is not loaded
are printed in the next font of the list. To load a file, use its characters in
the page, e.g. in an element with `visibility: hidden`. A margin box without
`font-family` uses Helvetica or its substitute, not the body's font.

**Margin-box gaps:** the box paint model is text/font styling plus sizing and
alignment; it does **not** implement general CSS box decoration on the margin
box itself (background, border, padding, opacity, transforms, clipping). Rich
visual content in a margin box comes from `content: element(name)` (running
element) instead. Content counters other than `page`/`pages` (e.g.
`counter(section, upper-roman)`), `attr()` in `content`, and `url()` images
directly in margin-box `content` are not supported.

### 1.3 Running content: `string-set` / `string()` and `element()`

**Named strings**

- Supported declaration form: `string-set: <name> content()` (the element's
  text content is captured).
- Supported retrieval forms: `string(<name>)` (defaults to `first`),
  `string(<name>, first)`, `string(<name>, last)`, `string(<name>, start)`.
  - `first`: first value assigned on the page;
  - `last`: last value assigned on the page;
  - `start`: value carried into the page from the previous page.
- `string()` is valid only in page margin-box context; on a normal element
  (`p::after { content: string(...) }`) it is rejected rather than expanded.
- Multiple elements on one page may set the same name, so `first` and `last`
  can differ on the same page.

**Gaps:** `string-set` values other than `content()` (literals, counters,
`attr()`, multiple comma-separated assignments) are not implemented;
`string(name, first-except)` is not implemented; `string()` cannot be used
outside margin boxes.

**Running elements**

- `.r { position: running(<name>) }` removes an element from normal flow;
  `content: element(<name>)` in a margin box paints it.
- Preserved in the painted subtree: inline styled runs (bold/italic/colour/
  fonts), inline images, background colour, borders, nested blocks with
  backgrounds/borders, gradients, `<br>`/block line breaks, positioned text, and
  the element's own box structure.
- Wide running content is fitted to the margin box: reflowable text/images are
  reflowed at the target box width; non-reflowable subtrees (e.g. gradients,
  transforms, nested boxes) are uniformly scaled. Per-width clones/candidates
  choose the nearest layout width without upscaling; side/corner boxes and
  height guards bound the painted box to the margin band.

**Gaps:** the running subtree is painted as a cloned/reflowed layout; a detached
full subtree re-layout pass remains open. GCPM `element(<name>, first|start|
last|...)` modes and `content: running()` are not implemented; only
`element(<name>)` is recognised. Running elements inside margin boxes and
interactive/media content are out of scope.

### 1.4 Cross-references: `target-counter()`

- The fork parses the typed `target-counter()` content item and exposes an
  **element-id → 1-based page map** computed from the laid-out page rects
  (written as `id page` lines to the file named by the `zwebkit-target-pages-file`
  print setting, or by `ZWEBKIT_TARGET_PAGES_FILE` for inspection).
- The Python binding layer (`pyzwebkitgtk`) resolves the common table-of-
  contents pattern in two passes:
  1. **Measure-only pass:** the page map is dumped and page painting is skipped
     (the `zwebkit-target-pages-only` print setting, patch 0070, makes the print
     path emit blank pages without painting content/margin boxes/footnotes).
  2. **Resolved pass:** per-anchor override rules are injected as a user style
     sheet, scoped to the selectors that use `target-counter()`, and the
     already-loaded page is printed again.
- Supported pattern: `target-counter(attr(href), page)` inside a `<style>` rule
  whose selector uses `::after` or `::before` (e.g.
  `a::after { content: target-counter(attr(href), page); }`), with anchors
  `<a href="#id">` pointing at elements with matching `id` attributes.
  Resolved numbers win over equal-specificity author rules.

**Gaps:** resolution is limited to anchor `href` fragments and the `page`
counter. `target-text()`, `target-counters()`, arbitrary target elements/
attributes, counter styles, `leader()`, and `target-counter()` inside margin
boxes are not resolved by the binding layer. The override replaces the whole
generated `content` value with the page number, so literal text mixed into the
same `::after` `content` rule (e.g. `content: "page " target-counter(...)`) is
replaced by just the number; put any prefix/suffix in the anchor markup or a
separate pseudo-element. Forward references remain inherently two-pass; if the
page map is unavailable the binding layer raises an error instead of emitting
placeholder text.

### 1.5 Footnotes

**Supported**

- `float: footnote` on inline or block note elements.
- Real inline **calls** (`::footnote-call`) are laid out in the text flow with
  their advance reserved, so the marker does not overlap surrounding text. Empty
  notes produce no call text.
- Automatic **numbering** with the `footnote` counter; `counter-reset: footnote
  [N]` restarts numbering; `::footnote-marker` accepts custom `content`
  (including `counter(footnote)` and literal markers) and styling.
- **Page-bottom note area:** the solver reserves space measured from the same
  wrapped line model the painter uses; supported notes push body content and
  paint in the reserved band.
- **Rich note content:** inline styled runs (bold/italic/colour/fonts), inline
  images, and author `left`/`right` insets (kept within the reserved band).
- **Continuation:** a supported note longer than the reserved band continues on
  later pages, up to **four continuation parts** (five parts total); the call
  marker stays on the first part only, continuation parts reserve their own
  space on destination pages, and styling is retained.
- **Direction / bidi:** RTL paragraph/note layout from the right edge; note base
  direction from the first strong character (Unicode bidi P2/P3); run
  segmentation by script with UAX#9 L2 level reordering at run granularity, so
  Latin words inside Arabic/Hebrew keep their direction and mixed lines are
  ordered by bidi level. RTL call markers anchor at the inline-start edge.
- **`footnote-policy`:** `auto`, `line`, and `block` parse and reach the note;
  `line`/`block` are accepted but currently behave identically to `auto` in
  the solver (see gaps).
- **Vertical writing:** vertical page writing modes use the block-end margin
  (left/right) for the footnote band; vertical notes keep their vertical line
  orientation.

**Gaps and bounds**

- `footnote-policy: line|block` have no distinct layout behaviour yet; a
  solver rework is required to make them differ from `auto`.
- The note area is **horizontal single-column page-bottom** layout. A note
  inside a multi-column or tiled note area is unsupported; multi-column body
  content and tiled/oversized wide content fall back to the bottom-margin path
  (print forces one column for body content and clips wide content to one
  tile). Column-wise note areas are deferred until a document shape needs them.
- `@footnote` area rules, `footnote-display`, and CSS footnote-area sizing
  descriptors are not implemented.
- **Bottom margin policy:** the supported margin threshold is **8.5 mm**.
  - At or above 8.5 mm, an oversized note is scaled as a whole into the real
    band with **no minimum scale**; all words are kept, but a very long note can
    become unreadably small (the scale factor is logged with
    `WEBKIT_DEBUG=Printing`).
  - Below 8.5 mm, the first line is scaled into the band and trailing lines are
    truncated at the footer; those trailing words are genuinely absent from the
    PDF text, not merely clipped visually.
- Continuation is capped at four continuation parts; if a note needs more, the
  tail is truncated and a log message is emitted. The continuation cap is a
  hard bound, not a promise of unlimited flow.
- Fallback notes (unsupported shapes, non-convergent pagination, or a call
  pushed across a page boundary by reservation) are painted in the bottom
  margin and may overprint bottom margin boxes.
- Block-level note bodies are accepted/reserved like inline note bodies, but
  full block formatting inside a note is not separately modelled.
- `::footnote-call` and `::footnote-marker` styling caveat: a relative/font-size
  rule on `::footnote-call` can influence the marker's computed font size and
  thus the measured note line spacing. Give `::footnote-marker` an explicit
  `font-size` when styling the call with a relative size to avoid unexpectedly
  tight/overlapping lines.

### 1.6 Writing modes

- `writing-mode: vertical-rl` / `vertical-lr` page layout paginates vertically;
  side margin boxes and the footnote band follow the page writing mode.
- Page content supports WebKit layout features such as ruby, upright text
  orientation (`text-orientation: upright`) and bidi in vertical writing.
- Multi-column content (`column-count`, `column-width`) prints as one column,
  and breaks across pages as the same box without columns does: lines are not
  cut at the page edge (#26), and content that overflows a `height` or
  `max-height` continues on the next pages (#10), unless `overflow` clips it.
  `column-span: all` boxes print in place. Some traces of the columns remain:
  neither the multi-column box nor a `column-span: all` box collapses its margins
  with its children's; a multi-column box that shrinks to fit its content (a
  float or table cell, for example) is sized for all its columns; and CSS
  counters and footnotes number `column-span: all` boxes out of order. On screen,
  a multi-column box that scrolls sideways is back at its start after a print.

**Gaps:** upright typography *inside margin boxes* is not implemented; vertical
margin boxes/footnotes rotate with the page writing mode and wrap into
lines/columns, while page content handles upright text/ruby/bidi. Column-wise
footnote areas and tiled pages are unsupported (see §1.5).

---

## 2. Implementation overview

| Concern | Location in the fork |
|---|---|
| `@page` translation, margin-box cascade, named pages | WebCore CSS/Style (`CSSMarginRule`, `CSSPageRule`, `PageRuleCollector`, `StyleNamedStrings`, `StylePageName`) |
| Typed `content` values (`string()`, `element()`, `target-counter()`) | WebCore CSS value/parser model |
| Page layout, margin-box model, running content clones, footnote solver, page map | `Source/WebCore/page/PrintContext.{h,cpp}` |
| Painting margin boxes, running subtrees and footnotes into PDF | `Source/WebKit/WebProcess/WebPage/gtk/WebPrintOperationGtk.cpp` |
| Runtime gate | WebCore `Settings` key `ZWebKitPagedMedia` (default `true`) |
| Print optimisation (patch 0069) | measure-only pass skipping painting when only the target page map is needed |

The delta is split into **69 logical patches** (`zwebkitgtk/patches/series/`,
52 files, 115 hunks). The groups are: page model/margin boxes, running content,
`target-counter()`, footnotes, vertical writing, and WebKitGTK 2.54 engine
fixes. See [`zwebkitgtk/README.md`](zwebkitgtk/README.md) and
[`zwebkitgtk/UPSTREAM.md`](zwebkitgtk/UPSTREAM.md) for build/rebase details.

## 3. Summary table of gaps

| Area | Implemented | Gap / bound |
|---|---|---|
| Page boxes | `@page` size/margins, named pages, selectors, margin boxes | no per-page geometry override, `marks`/`bleed`/`page-orientation`, `:nth(... of ...)` |
| Margin boxes | all 16, alignment, sizing, fonts/colour, content items | no box backgrounds/borders/padding/transforms; only `page`/`pages` counters; no `attr()`/`url()` content |
| Named strings | `string-set: name content()`; `string(first/start/last)` | no other value forms, no `first-except` |
| Running elements | `position: running()` + `content: element(name)`; rich subtree/fit | no detached full subtree re-layout, no `element(name, modes)`/`running()` |
| target-counter | `attr(href)` + `page` in `::before/::after` rules, two-pass, measure-only pass | anchor/href/page only; whole-content override; no `target-text`/`target-counters`/`leader`; margin boxes not supported |
| Footnotes | calls/markers, numbering resets, styles/images/insets, reservation, continuation (4 parts), RTL/bidi, vertical band | `line`/`block` = `auto`; no column-wise/tiled note areas; <8.5 mm truncation; no min scale for long notes; fallback overprints margin boxes; call/pagination non-convergence falls back; `@footnote`/`footnote-display` not implemented |
| Writing modes | vertical page layout, rotated boxes, vertical footnotes, ruby/upright/bidi content | upright typography inside vertical margin boxes not implemented |
| Tiling / multi-column | — | multi-column content prints as one column; wide content clips to one tile; tiled/column-wise footnotes fallback |
| Upstream | based on WebKitGTK 2.54.6 | upstream limitations apply; fork upstreaming is optional/not required |

For runtime/support information see [SUPPORT.md](SUPPORT.md); for release
history see [CHANGELOG.md](CHANGELOG.md).
