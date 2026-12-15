# Changelog

All notable changes to **ZWebKitGTK** are recorded here. Versions are
`zwebkitgtk-<upstream-webkitgtk>-r<N>`; upstream base tags are
`webkitgtk-<version>`.

## Unreleased (zwebkitgtk-2.54.5-r3)

Fork revision 3 (70 patches, 53 files, 119 hunks) on upstream **WebKitGTK 2.54.5**.

- **Embedder print settings (patch 0070):** `zwebkit-*` GtkPrintSettings keys
  are forwarded from the UI process to the web process for each print job.
- `zwebkit-css-page-size` applies the first page's `@page` size and margins,
  resolved for print media (linked stylesheets and `@media print` included),
  to the print job. Unchanged values keep the job's exact geometry; degenerate
  sizes (any dimension outside 1in..200in) are ignored.
- `zwebkit-target-pages-only` requests the measure-only target-counter pass,
  **replacing the `data-webprint-target-pages-only` root marker** (breaking for
  consumers that set the attribute); document content can no longer trigger it.
- `zwebkit-target-pages-file` names the page-map file per print job;
  `WEBPRINT_TARGET_PAGES_FILE` remains a debug fallback.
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
- Historical tag aliases: `webprint-2.54.5-r1` points to the same tree.

## Earlier history (archived)

- **WebPrint 2.54.1** (`webprint-2.54.1-r1`) — series on WebKitGTK 2.54.1;
  superseded by the 2.54.5 rebase.
- **WebPrint 2.52.6** (`webprint-2.52.6-r1`) — initial fork with native `@page`
  margin boxes and `string-set`; archived.
