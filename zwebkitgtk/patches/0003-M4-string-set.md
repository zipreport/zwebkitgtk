# M4 — `string-set` running content (IMPLEMENTED)

Status: implemented and verified (native running headers tracked per page).
Files: `style/values/content/StyleNamedStrings.{h,cpp}`, `CSSProperties.json`
(`string-set`), `CSSValueKeywords.in` (`string`), `CSSPropertyParserConsumer+Content.*`
(`consumeStringSet`, `string()` in `content`), `StyleNonInheritedRareData.*`,
`StyleComputedStyleBase.h`, `StyleBuilderCustom.h`, `page/PrintContext.cpp`
(per-page resolution). No regression to the M1–M3 margin boxes.


WebKit has **no** `string-set`/`string()` infrastructure. This is a full new
property + per-page named-string resolution. Mirror the existing `quotes`
property, which is the closest template.

## Reference: how `quotes` is wired

- Property: `Source/WebCore/css/CSSProperties.json` → `"quotes"` with
  `codegen-properties`: `computed-style-storage-path: ["m_inheritedRareData"]`,
  `computed-style-storage-kind: "reference"`, `computed-style-type: "Style::Quotes"`,
  `parser-function: "consumeQuotes"`.
- Type: `Source/WebCore/style/values/content/StyleQuotes.{h,cpp}` —
  `struct Quotes { Variant<...> m_value; }` + `CSSValueConversion<Quotes>`.
- Parser: `consumeQuotes` in
  `css/parser/CSSPropertyParserConsumer+Content.{h,cpp}` (returns a `CSSValue`).
- The generator produces the `RenderStyle` member + getters from the JSON.

## Design for `string-set`

Value: `string-set: none | [ <custom-ident> <content-list> ]#`
(common case: `h2 { string-set: section content(); }`).

1. **Type** `Style::NamedStrings` (`style/values/content/StyleNamedStrings.h/.cpp`):
   ```
   struct NamedString  { AtomString name; String literal; bool usesContent; };
   struct NamedStrings { Vector<NamedString> values; bool operator==(..) const = default; };
   template<> struct CSSValueConversion<NamedStrings> { ... };
   ```
   - `content()` → `usesContent = true`; a `<string>` literal → `literal` set.
   - Provide serialization (toCSSValue) if the generator requires it (check
     `StyleQuotes` serialization path).
2. **Property**: add `"string-set"` to `CSSProperties.json`:
   `inherited: false` (it does not inherit; running value is resolved per page),
   `codegen-properties.computed-style-storage-path` → a new rare-data slot,
   `computed-style-type: "Style::NamedStrings"`, `parser-function: "consumeStringSet"`.
3. **Parser**: `consumeStringSet` in `CSSPropertyParserConsumer+Content.cpp`
   (declare in the `.h`, wire the name in the property JSON). Parse
   `<custom-ident> <content-list>` repeated; reuse `consumeContentList` for the
   content part; return a `CSSValueListBuilder`.
4. **Build**: add `StyleNamedStrings.cpp` to `Sources.txt`; update
   `StyleComputedStyleBase` regeneration via JSON (no manual edit).
5. **Resolution** (`page/PrintContext.cpp::marginBoxesForPage`):
   - For margin `content: string(NAME)`, extend `marginContentText` to look up
     `string(NAME)` and substitute the running value.
   - Compute running values per page: walk the document's elements in order; for
     each element whose **computed style** carries a `string-set` entry, compute
     its value (`content()` = element text, else literal); the value that applies
     to page *i* is from the last such element whose box top ≤ the page's content
     start (from `pageRect(i)` y, or element renderer absolute Y).
   - Cache per page.
   - Extend `content` parsing: recognize `string(NAME)` (a `CSSFunctionValue`
     already produced by the content parser) in the margin rule's serialized
     content.

## Verification

Fixture: `h1 { string-set: chapter content(); }` across ≥3 pages +
`@top-left { content: string(chapter); }`; assert the header tracks the section
on each page. Also `@top-right { content: string(chapter) }` with `:first`
override.

## Effort / risk

- New computed-style type + property + parser + resolution + `string()` in
  content: ~8-10 files, several WebCore rebuild cycles (each 15-60 min).
- Highest-risk area: storing an element-dependent (`content()`) value in computed
  style; `content()` must be evaluated at resolution time from the element, not
  baked into the computed style.
- Multi-day; not completable in a single build session. The margin-box work
  (M1-M3) is unaffected and remains green.
