# M1 — parse `@page` margin at-rules (implementation spec)

Target: WebKitGTK 2.52.6, tree at `/build/webkitgtk-2.52.6` in the container.
Milestone gate: `@page` margin at-rules (`@top-left` … `@bottom-right-corner`)
are parsed and observable via the CSSOM; no regressions. No painting yet.

## Facts established from the source

- `@page` → `CSSParser::consumePageRule` (`css/parser/CSSParser.cpp:1022`), which
  parses a `<declaration-list>` only; nested at-rules are dropped.
- `StyleRuleType::Margin = 9` exists but is unimplemented
  (`css/StyleRuleType.h`; `css/StyleRule.cpp:147` just `break`s).
- `CSSPageRule.idl` has `FIXME: This should inherit from CSSGroupRule`.
- `StyleRulePage` (`css/StyleRule.h:287`) stores `StyleProperties` + selector
  only — no child rules.
- `consumeBlockContent` (`CSSParser.cpp:1515`) routes `AtKeywordToken` through
  `consumeAtRule(range, AllowedRules::RegularRules)` **only if**
  `BlockAllowedRule::AtRules` is enabled, and asserts a nesting ancestor exists.
- `CSSParserEnum::NestedContextType` = `{ Style, Scope, Function }` — no `Page`.
- `createCSSOMWrapper` (`StyleRule.cpp:178`) is a `visitDerived` visitor that
  must handle every rule type.

## Edit list

1. **`css/parser/CSSAtRuleID.h/.cpp`** — add 16 IDs
   (`CSSAtRuleTopLeftCorner … CSSAtRuleBottomRightCorner`) and map the names in
   `cssAtRuleID()`.
2. **`css/parser/CSSParserEnum.h`** — add `NestedContextType::Page`.
3. **`css/StyleRule.h`**
   - Add `class StyleRuleMargin : public StyleRuleBase` (`type() == Margin`),
     fields `AtomString m_name` + `Ref<StyleProperties> m_properties`, `create()`,
     copy ctor, `name()`, `properties()`, `mutableProperties()`.
   - `StyleRulePage`: add `Vector<Ref<StyleRuleBase>> m_marginRules;` + accessor
     `marginRules()`; extend `create()`/ctors/copy.
   - `StyleRuleBase`: add `isPageMarginRule()`.
4. **`css/StyleRule.cpp`**
   - Include `StyleRuleMargin` construction; add `case StyleRuleType::Margin:` to
     `visitDerived` → `uncheckedDowncast<StyleRuleMargin>`.
   - Add a `StyleRuleMargin` lambda to the `createCSSOMWrapper` visitor (M1: may
     return a minimal wrapper or `CSSPageRule`-style placeholder).
5. **`css/parser/CSSParser.{h,cpp}`**
   - New `consumePageMarginRule(CSSAtRuleID, block)` → parse declarations
     (`StyleRuleType::Margin`) into `StyleRuleMargin`.
   - `consumeAtRule`: add the 16 margin IDs → `consumePageMarginRule`, gated so
     they are only accepted in the page context.
   - `consumePageRule`: parse the block as declarations **+ margin at-rules** in
     a page nesting context; collect `topContext().m_parsedRules`, keep
     `m_parsedProperties` as the page's properties, pass margin rules to
     `StyleRulePage::create(...)`.
   - `consumeBlockContent`: for the page context, push `NestedContextType::Page`
     and allow non-group rules (relax the `isGroupRule()` gate for Page).
6. **`css/CSSPageRule.cpp`** — serialize margin rules in `cssText()` (M1
   verification path: read `document.styleSheets[0].cssRules[0].cssText` from JS).
7. **`style/RuleSetBuilder.cpp`, `style/PageRuleCollector.cpp`,
   `inspector/InspectorStyleSheet.cpp`, `css/StyleSheetContents.cpp`** — handle
   `StyleRuleType::Margin` in existing switches (compile fixups).

## Build / verify

```
# apply edits in-container, then incremental build:
docker exec webkit-dev bash -lc 'cd /build/build && CCACHE_DIR=/build/ccache ninja -j8'
# note: StyleRule.h change ⇒ broad WebCore rebuild (~30-60 min per iteration)
```
Verify with the engine (JS on) reading the CSSOM `cssText` for a fixture that
uses `@page { @bottom-center { content: "Page " counter(page) } }`.

## Open decisions

- M1 exposure: cssText only (fast) vs full `CSSPageRule.cssRules` group-rule API
  (Blink parity, more wiring).
- Whether margin rules should reuse `StyleRuleType::Margin` (yes) and the class
  name `StyleRuleMargin` vs `StyleRulePageMargin`.
- Upstreamability of the new `NestedContextType::Page`.
