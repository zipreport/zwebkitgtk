# C++ mutations (fork delta)

These change the fork's C++ delta. Each is stored as a patch next to this file
and run by `run_mutations.py --with-cpp` through
`./zwebkitgtk/test.sh --mutations --with-cpp`: apply the patch, rebuild, run the
named test, revert, verify the revert, rebuild the clean tree (see `../README.md`).
The prose below is the rationale for each patch; keep it in sync when a patch
changes.

Every entry gives the edit, the test that must fail, and why. The point is to
check that the suite pins the *behaviour* the patch adds: a "caught" mutation
means a later refactor cannot silently undo it.

The numbering is the patch file's prefix. 07 is intentionally absent.

---

## 1. Margin-box-only `@page` is dropped

`Source/WebCore/style/PageRuleCollector.cpp`, in `matchPageRulesForList`:

```cpp
        Ref properties = rule->properties();
        if (properties->isEmpty() && rule->childRules().isEmpty())
            continue;                                  // <-- delete this guard
```

Expected failure: `render/test_native_paged.py` —
`margin-box-only @page paints (C2)` (both checks).

Why: upstream filters empty page rules; the fork only keeps them because a
`@page` carrying just margin boxes has no declarations. Removing the guard makes
the whole margin-box model disappear, which the native suite must notice.

## 2. Footnote reservation is ignored by the solver

`Source/WebCore/page/PrintContext.cpp`, in the call→page pass loop:

```cpp
int height = pageLogicalHeight - (p < reserved.size() ? reserved[p] : 0);
// mutation: int height = pageLogicalHeight;
```

Expected failure: `render/test_footnotes.py` —
`footnote area does not overlap body content`, `long note continues on the next
page`, `measured lines match painted lines`.

Why: the reservation is what keeps painted footnote ink out of the body. If the
solver stops subtracting it, notes overprint body text while still "rendering",
so only the geometry/continuation assertions catch it.

## 3. Running-element reflow is disabled

`Source/WebCore/page/PrintContext.cpp`, in `PrintContext::begin`:

```cpp
    if (m_runningElementWidth > 0) {
// mutation: if (false) {
```

Expected failure: `render/test_native_paged.py` —
`element() reflows wide text at the box width`, `element() subtree reflows at
the box width`, `element() per-box layouts reflow independently`,
`element() per-rule width gets its own layout`.

Why: disabling the pass falls back to exact scaling, which changes line counts
and fonts without changing the text, so the text-only assertions survive — the
line/size assertions are the ones that pin the behaviour.

## 4. Per-width clone loop is skipped

`Source/WebCore/page/PrintContext.cpp`, in the clone loop:

```cpp
                for (float width : runningWidths) {
// mutation: for (float width : Vector<float> { }) {
```

Expected failure: `render/test_native_paged.py` —
`element() per-box layouts reflow independently`,
`element() per-rule width gets its own layout`,
`element() side box uses its own layout`.

Why: without the clones every margin box shares the first capture, so a wide and
a narrow box show the same layout. That is exactly the plan 011/012 regression
class.

## 5. Headings lose their page (outline/target-page cursor)

`Source/WebCore/page/PrintContext.cpp` (`targetPages` computation): force the
recorded page to `1`:

```cpp
pageMap.set(element.id(), pageIndex + 1);
// mutation: pageMap.set(element.id(), 1);
```

Expected failure: `render/test_target_pages.py` —
`ch2 maps to a later page`.

Why: a map that always says page 1 still paints a normal document, so only the
check on the dumped id -> page map catches it.

## 6. Footnote styled runs (`06-footnote-styled-runs.patch`)

Drops the styled-run capture, so notes revert to one plain font. Caught by
`render/test_footnotes.py`.

## 8. Footnote policy parse (`08-footnote-policy-parse.patch`)

Ignores the parsed `footnote-policy`; the parse checks must fail. Caught by
`render/test_footnotes.py`.

## 9. Footnote call in flow (`09-footnote-call-in-flow.patch`)

Keeps the note floating, so the call advance is never reserved. Caught by
`render/test_footnotes_gaps.py` (`call marker advance is reserved in layout`).

## 10. Footnote RTL body (`10-footnote-rtl-body.patch`)

`Source/WebKit/WebProcess/WebPage/gtk/WebPrintOperationGtk.cpp`: forces LTR
painting; the RTL note placement check must fail. Caught by
`render/test_footnotes.py`.


## 11. Margin boxes through the print scale (`11-identity-margin-space.patch`)

`Source/WebKit/WebProcess/WebPage/gtk/WebPrintOperationGtk.cpp`, in
`renderPage`: `useIdentityMarginSpace = false`, so margin boxes are drawn
through the content's print scale. Caught by `render/test_margin_boxes.py`
(`issue11: margin boxes keep their page position under a 50% print scale`).

Why: patch 0024 draws margin boxes in page-device space; it replaced patch
0007's inverse-scale correction, deleting it. The mutant therefore reverts both
at once: margin boxes go back through the scaled canvas with no correction. A
revert of 0024 alone, restoring 0007's block, is not run. At the default scale
of 1 all three paths agree, so only a non-unit print scale shows it.

## 12. Margin-box `var()` (`12-margin-variables.patch`)

`Source/WebCore/page/PrintContext.cpp`: `resolveMarginVariables` returns its
input unchanged. Caught by `render/test_margin_boxes.py`
(`issue11: margin box var() values resolve`).

Why: patch 0029 resolves margin-box values (custom properties, lengths,
colours, the font shorthand) itself; without it, `content: var(--x)` prints
nothing.

## 13. `@page` cast as a group rule (`13-page-rule-group-cast.patch`)

`Source/WebCore/css/StyleRule.h`: the `StyleRuleGroup` type trait no longer
accepts `StyleRulePage`, reverting patch 0071. Caught by
`render/test_native_paged.py`
(`issue11: a CSSOM edit next to an @page rule prints`): the web process aborts
(SIGABRT, the `downcast` release assert reached from
`CSSGroupingRule::reattach`), and the check fails with `RenderCrash`. The driver
sees the crash when the web process's connection closes, which is when the
process exits; on a host whose `core_pattern` pipes to a core dumper, that waits
for the dump, and a dump slower than the load timeout makes the check fail with
`load timed out` instead.

The header is widely included, so this mutant rebuilds most of WebCore.

## 14. Multi-column flow in print (`14-multicol-print-flow.patch`)

`Source/WebCore/rendering/RenderBlockFlow.cpp`: `willCreateColumns` no longer
returns false while printing, undoing patch 0072. Caught by
`render/test_vertical.py` (`issue26: column-count:2 cuts no line at a page
break`).

Why: print forces one column, and a one-column flow is a single tall column
whose lines are not pushed to the next page, so the page edge cuts them.

## 15. Position of column-span boxes (`15-multicol-spanner-position.patch`)

`Source/WebCore/rendering/updating/RenderTreeBuilderMultiColumn.cpp`:
`destroyFragmentedFlow` puts each `column-span: all` box last in its parent, not
where its placeholder was. Caught by `render/test_vertical.py` (`issue26:
column-span box ... keeps its place`).

Why: entering print removes the flow of every multi-column box, so a heading
that spans the columns would print after the text that follows it.

## 17. Fonts of footnotes and margin boxes (`17-print-text-fonts.patch`)

`Source/WebCore/page/PrintContext.cpp`: `textFont` builds the font without the
document's font selector. Caught by `render/test_print_text_fonts.py`.

Why: this text is painted outside the render tree, so nothing else gives it the
document's `@font-face` fonts or the body's fallback font. Without a fallback
the note's line has no height and is cut.

## 18. A font that is still loading (`18-print-text-font-loading.patch`)

`Source/WebCore/page/PrintContext.cpp`: `PrintFontSelector` keeps faces that are
not loaded. Caught by `render/test_print_text_fonts.py` (`... in a font that is
not loaded is visible`, `... a file that is not loaded is visible`).

Why: WebKit paints nothing in such a font and repaints later; a page is printed
once. Not covered by any test: a file that finishes loading, or fails, between
measuring and painting (the selector remembers what it left out).

## 19. Margins of the print job (`19-print-job-margins.patch`)

`Source/WebKit/WebProcess/WebPage/WebPage.cpp`: `beginPrinting` lays out on the
`@page` margins without `zwebkit-css-page-size`. Caught by
`render/test_print_text_fonts.py` (`job margins: ...`).

Why: the painter uses the job's margins, so it scaled the page and clipped the
footnotes at its end.

## 20. A block with another page name does not start a new page (`20-page-name-break.patch`)

`Source/WebCore/rendering/RenderBlockFlow.cpp`: a change of the page name starts no new page. Caught by
`render/test_native_paged.py`.

## 21. A page takes the first page name in document order (`21-page-name-first-block.patch`)

`Source/WebCore/page/PrintContext.cpp`: the first block in flow does not name the page. Caught by
`render/test_native_paged.py`.

## 22. The header of a long table is not repeated (`22-table-repeated-header.patch`)

`Source/WebCore/rendering/RenderTableSection.cpp`: no row leaves space for the header. Caught by
`render/test_tables.py`.

## 23. Break-inside: avoid does not keep a table row whole (`23-table-row-avoid-break.patch`)

`Source/WebCore/rendering/RenderTableSection.cpp`: `break-inside: avoid` on rows and cells is ignored. Caught by
`render/test_tables.py`.

## 24. Printing to a file changes the recent-files list (`24-print-to-file-recent-list.patch`)

`Source/WebKit/UIProcess/API/gtk/WebKitPrintOperation.cpp`: a print without the dialog goes through GTK's file
printer. Caught by `render/test_print_recent_files.py`.

## 25. A break on the first or last child stays inside its container (`25-break-of-first-child.patch`)

`Source/WebCore/rendering/RenderBlockFlow.cpp`: the break is made at the child. Caught by
`render/test_edge_breaks.py`.

## 26. A container ignores the break of its first or last child (`26-break-moves-to-container.patch`)

`Source/WebCore/rendering/RenderBlockFlow.cpp`: only the style of the box itself counts. Caught by
`render/test_edge_breaks.py`.

## 27. Content prints larger than its CSS size (`27-css-size-on-paper.patch`)

`Source/WebCore/page/PrintContext.h`: the layout has 1.25 pixels per point. Caught by
`render/test_css_size.py`.

## 28. The page size in pixels is rounded down (`28-page-size-rounded-up.patch`)

`Source/WebCore/page/PrintContext.cpp`: a page is up to one pixel lower than the paper. Caught by
`render/test_css_size.py`.
