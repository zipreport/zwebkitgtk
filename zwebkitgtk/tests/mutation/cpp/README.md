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

