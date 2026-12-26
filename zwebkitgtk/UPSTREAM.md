# Tracking upstream WebKitGTK

ZWebKitGTK targets specific **WebKitGTK stable releases** (even minor: 2.52,
2.54, …); odd minors (2.53, 2.55) are development snapshots. We keep our delta
small, rebasable, and (where possible) upstreamable.

## Current pin

- `PIN` = **2.54.6** — the **only supported line**. 2.52.6 support was dropped.
- Fork: `zipreport/zwebkitgtk`.
- Release tags are `zwebkitgtk-<version>-rN`; the current release is
  `zwebkitgtk-2.54.6-r1` (75 patches). The fork's `.github/workflows/verify.yml`
  verifies the series against `PIN`; build via `GTK4=ON ./build.sh`.

## Branches (fork = code review surface)

| ref | contents |
|---|---|
| `webkitgtk-2.54.6` (tag) / `upstream` | pristine upstream base |
| `zwebkitgtk/paged-media-2.54` | **our delta on 2.54.6** — the supported feature branch |
| `master` | integrated fork (2.54.6 base + delta) |
| `webkitgtk-2.54.5`, `webkitgtk-2.54.1`, `webkitgtk-2.52.6`, the 2.52.6 feature branch | **archived / unsupported** |

Review: `git log webkitgtk-2.54.6..zwebkitgtk/paged-media-2.54` and
`git diff webkitgtk-2.54.6..zwebkitgtk/paged-media-2.54 --stat`.

## Update to 2.54.6 (performed)

2.54.6 was imported as a commit on the 2.54.5 snapshot and **merged** into the
fork, so published tags and history stay as they are. 72 of the then 73 patches
applied unchanged; one context line of `0009` in `CSSParser::parsePageSelector`
followed upstream's null-safe `defaultNamespace`. The series applied to pristine
2.54.6 reproduces the merged `Source/` byte for byte.

## Rebase to 2.54.5 (performed)

The 68-patch series was replayed onto the 2.54.5 tarball and regenerated, so
every patch applies with `patch --fuzz=0` from pristine source. A 69th patch
(`0069-print-target-counter-measure-only-pass`) was added afterwards: the
target-counter pass 1 is measure-only (page map dump, no page painting) and
pass 2 reuses the loaded page with a user style sheet.

Upstream drift (2.54.2–2.54.5) touched 12 of our 51 files. Only
`Source/WebCore/style/PageRuleCollector.{h,cpp}` conflicted: upstream
modernised the collector to `Vector<Ref<StyleRulePage>>` (from raw
`StyleRulePage*`). The port keeps our `:nth()`/`:blank`/named-page additions and
adopts the `Ref` types; two consumer loops in `PrintContext.cpp` follow
(`auto&` instead of `auto*` over `pageRules()`/`matchedPageRules()`).

Verification: the regenerated series applies to pristine 2.54.5 with zero
rejects, reproduces the tree byte-for-byte, `regen.sh --check` reports 52 files
/ 115 hunks (69 patches), and all C++ mutation patches apply.

The fork history carries the logical delta commits of the 75-patch series
(`master` and `zwebkitgtk/paged-media-2.54`); the previous 68-patch state is
preserved as `zwebkitgtk-2.54.5-r1`; `webkitgtk-2.54.5`
points at the pristine 2.54.5 snapshot, `zwebkitgtk-2.54.5-r2` tags
the 69-patch tree (patch 0069: target-counter measure-only pass), and
`zwebkitgtk-2.54.5-r3` tags the 70-patch tree (patch 0070: embedder print
settings), `zwebkitgtk-2.54.5-r4` tags the 71-patch tree (patch 0071:
CSSOM edits next to an `@page` rule), `zwebkitgtk-2.54.5-r5` tags the 71-patch
tree (renamed environment variables and setting), and `zwebkitgtk-2.54.5-r6` tags
the 72-patch tree (patch 0072: no multi-column flow in print).
`zwebkitgtk-2.54.6-r1` tags the current 75-patch tree (patch 0073: font
subsetting in PDFs; 0074-0075: fonts and margins of footnotes) on `webkitgtk-2.54.6`.

**Historical: rebase to 2.54.1 (performed)

The 2.52.6 feature branch was rebased onto `webkitgtk-2.54.1` for real and pushed as
branch **`zwebkitgtk/paged-media-2.54`**; `master` is now the integrated 2.54.1
tree (2.52.6 branches are archived).

Git-level result: both commits replayed. Conflicts resolved — 6 files in the
margin-box commit, 5 in the string-set commit (`Sources.txt`, `CSSValueKeywords.in`,
`CSSPropertyParserConsumer+Content.cpp`, `PrintContext.cpp`, `StyleBuilderCustom.h`).

**Status: ported, builds clean, verified.** A full `ninja` of
`WebKitGTK 6.0 / GTK4` (2.54.1) succeeds, and `stringset.html` renders with text
output byte-identical to the 2.52.6 build (19 pages, "Page N of 19" + running
`Alpha/Beta/Gamma Section`). A final adaptation commit sits on the branch:
`css,print: adapt paged media to WebKitGTK 2.54.1 APIs`.

Port notes (2.54.1 refactored the value model):
- `RenderStyle` → `Style::ComputedStyle`; bare `String` inside `namespace Style`
  now binds to `Style::String` (use `WTF::String`).
- `CSSPrimitiveValue` lost `valueID()/isCustomIdent()/customIdent()/isString()/stringValue()/createCustomIdent()`.
  `StyleNamedStrings` now uses `requiredDowncast<CSSKeywordValue|CSSCustomIdentValue|CSSStringValue>`
  + `toStyle(...)`, and builds values with `createCSSValue(pool, style, Style::CustomIdent/Style::String)`.
- The `content` property became a typed model; `forwardInheritedValue` was unified
  (our per-type overload was dropped).
- GTK print path is **Skia-only** (the `USE(CAIRO)` branch was removed); dropped
  the stale guard and added `<WebCore/FontSelector.h>` for the complete type.

**Runtime staging:** the uninstalled 6.0 library loads helper processes from
`/usr/local/libexec/webkitgtk-6.0`, so to run a from-source build, stage the
helper processes there (see the top-level README), then point
`LD_LIBRARY_PATH` and `WEBKIT_INJECTED_BUNDLE_PATH` at `<build>/lib` and
`GI_TYPELIB_PATH` at `<build>`.
The 2.52.6 build tree is kept only for archaeology; `PIN` names the supported
release and image CI is authoritative.

## Rebase trial notes (reference)

Rebasing the 2.52.6 feature branch onto `webkitgtk-2.54.1` replayed both commits.
**Result: 6 of 20 files in commit 1 conflicted** (1–2 hunks each); the rest
applied cleanly.

Conflicted (all files upstream also changed):
`Source/WebCore/Sources.txt`, `css/CSSPageRule.cpp`, `css/StyleRule.cpp`,
`css/StyleRule.h`, `page/PrintContext.cpp`,
`WebKit/WebProcess/WebPage/gtk/WebPrintOperationGtk.cpp`.

Cleanly applied: `CMakeLists.txt`, the new `CSSMarginRule.*`, `CSSPageRule.h/.idl`,
`CSSAtRuleID.*`, `CSSParser*`, `PageRuleCollector.*`, `PrintContext.h`.

Typical conflict cause is context/API drift (e.g. 2.54.1 added `LIFETIME_BOUND` to
`StyleRulePage::selector()`), so resolution is manual but localized — roughly a
half-day rebase, not a re-port. The trial was aborted (branch left clean) and is
reproducible by the same rebase.

## How versions are tracked

1. **Detect.** `./check-upstream.sh` scrapes https://webkitgtk.org/releases/ and
   compares the latest stable against `PIN`. A scheduled CI job
   (`.github/workflows/upstream.yml`) runs it weekly, opens an issue on drift, and
   runs `rebase.sh` as a dry run against the new tarball (conflict log artifact).
   (Equivalent source: WebKit/WebKit tags `webkitgtk-<ver>` via the GitHub
   API.)
2. **Rebase.** `./rebase.sh <ver>` fetches+checksums the new tarball, extracts it,
   and re-applies the `patches/series/*.patch` series with GNU
   `patch --forward --fuzz=0`, reporting conflicts and reject counts. Conflicts
   are expected only in the ~10
   non-additive files (parser, `StyleRule.h`, `StyleComputedStyleBase.h`,
   `PrintContext.cpp`, `WebPrintOperationGtk.cpp`).
3. **Verify.** Build in Docker (`build.sh`, ccache) and run the gates below.
4. **Pin.** On green, update `PIN`, bump the fork to a new base tag + patch series,
   and tag `zwebkitgtk-<ver>-rN`.

## Verification gates (per rebase)

- **Build**: from-source build green (ccache; `-j8` to avoid OOM on unified TUs).
- **Golden rendering**: paged-media fixtures (`benchmark/`, brower/feature
  fixtures) — image diff + PDF-structural + extracted-text assertions.
- **Differential**: compare margin-box output against **Blink** (Chrome), the only
  other engine with native `@page` margin boxes.
- **Conformance**: **veraPDF** on the PDF/A path.
- **Security**: `tests/security` (engine policy + bwrap sandbox) green.
- **Performance**: benchmark battery; fail on regression vs the previous pin.

## Reducing the delta over time

Upstream the standards-shaped parts so the fork shrinks:
- `CSSMarginRule` + `CSSPageRule : CSSGroupingRule` (CSSOM group rule),
- the `@page` margin-box parser/paint and `string-set`/`string()`,
- include WPT cases. Track via WebKit Bugzilla; land incrementally.

## Known non-upstreamable workaround

WebKitGTK does not re-apply an **arbitrary-length** `@page` size through the print
layout on warm process/view reuse (named sizes do). Bands therefore render in a
dedicated process (see `runtime/worker.py`). If a rebase happens to fix this,
promote it (remove the workaround) and note it here.

## Licensing

WebCore is **LGPL-2.1** (parts BSD/MIT). A modified fork imposes
source-availability obligations on redistribution; resolve before any commercial
ship (the published fork + patch series is the current mitigation).
