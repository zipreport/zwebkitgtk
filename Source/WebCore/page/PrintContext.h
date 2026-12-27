/*
 * Copyright (C) 2007 Alp Toker <alp@atoker.com>
 * Copyright (C) 2007 Apple Inc. All rights reserved.
 *
 * This library is free software; you can redistribute it and/or
 * modify it under the terms of the GNU Library General Public
 * License as published by the Free Software Foundation; either
 * version 2 of the License, or (at your option) any later version.
 *
 * This library is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
 * Library General Public License for more details.
 *
 * You should have received a copy of the GNU Library General Public License
 * along with this library; see the file COPYING.LIB.  If not, write to
 * the Free Software Foundation, Inc., 51 Franklin Street, Fifth Floor,
 * Boston, MA 02110-1301, USA.
 */

#pragma once

#include <WebCore/BoxExtents.h>
#include <WebCore/Image.h>
#include <WebCore/WritingMode.h>
#include <WebCore/Color.h>
#include <WebCore/FontCascadeDescription.h>
#include <WebCore/FrameDestructionObserver.h>
#include <tuple>
#include <wtf/Forward.h>
#include <wtf/HashMap.h>
#include <wtf/TZoneMalloc.h>
#include <wtf/Vector.h>
#include <wtf/text/AtomString.h>
#include <wtf/text/WTFString.h>

namespace WebCore {

class Document;
class Element;
class FloatRect;
class FloatSize;
class FontSelector;
class GraphicsContext;
class IntRect;
class LocalFrame;
class Node;

class RenderBox;
class RenderView;

class PrintContext : public FrameDestructionObserver, public RefCounted<PrintContext> {
    WTF_MAKE_TZONE_ALLOCATED_EXPORT(PrintContext, WEBCORE_EXPORT);
public:
    WEBCORE_EXPORT static Ref<PrintContext> create(LocalFrame*);
    ~PrintContext();

    // FrameDestructionObserver.
    void ref() const final { RefCounted::ref(); }
    void deref() const final { RefCounted::deref(); }

    // Break up a page into rects without relayout.
    // FIXME: This means that CSS page breaks won't be on page boundary if the size is different than what was passed to begin(). That's probably not always desirable.
    // FIXME: Header and footer height should be applied before layout, not after.
    // FIXME: The printRect argument is only used to determine page aspect ratio, it would be better to pass a FloatSize with page dimensions instead.
    WEBCORE_EXPORT void computePageRects(const FloatRect& printRect, float headerHeight, float footerHeight, float userScaleFactor, float& outPageHeight, bool allowHorizontalTiling = false);

    // Deprecated. Page size computation is already in this class, clients shouldn't be copying it.
    WEBCORE_EXPORT void computePageRectsWithPageSize(const FloatSize& pageSizeInPixels, bool allowHorizontalTiling);

    // These are only valid after page rects are computed.
    size_t pageCount() const { return m_pageRects.size(); }
    const IntRect& pageRect(size_t pageNumber) const LIFETIME_BOUND { return m_pageRects[pageNumber]; }
    const Vector<IntRect>& pageRects() const LIFETIME_BOUND { return m_pageRects; }
    WEBCORE_EXPORT FloatBoxExtent computedPageMargin(FloatBoxExtent printMargin);
    WEBCORE_EXPORT FloatSize computedPageSize(FloatSize pageSize, FloatBoxExtent printMargin);

    WEBCORE_EXPORT float computeAutomaticScaleFactor(const FloatSize& availablePaperSize);

    // Enter print mode, updating layout for new page size.
    // This function can be called multiple times to apply new print options without going back to screen mode.
    WEBCORE_EXPORT void begin(float width, float height = 0);

    // FIXME: eliminate width argument.
    // The width in layout px that fills the page content box.
    WEBCORE_EXPORT float exactPageWidth(const IntRect& pageRect) const;
    WEBCORE_EXPORT void spoolPage(GraphicsContext& ctx, int pageNumber, float width);

    WEBCORE_EXPORT void spoolRect(GraphicsContext& ctx, const IntRect&);

    // A styled text segment of a running element (`content: element()`).
    struct RunningTextRun {
        String text;
        RefPtr<Image> image;   // inline image in a running element
        float imageWidth { 0 };
        float imageHeight { 0 };
        bool positioned { false }; // x/y are relative to the element's border box
        bool lineBreak { false };
        bool rtl { false }; // this run's text is right-to-left
        float x { 0 };
        float y { 0 };
        float width { 0 };
        float fontSize { 0 };
        float fontWeight { 0 };
        Vector<FontFamily> fontFamilies;
        String fontStyle;
        Color color;
    };

    struct RunningBox {
        float x { 0 };
        float y { 0 };
        float width { 0 };
        float height { 0 };
        Color background;
        float borderTop { 0 };
        float borderRight { 0 };
        float borderBottom { 0 };
        float borderLeft { 0 };
        Color borderTopColor;
        Color borderRightColor;
        Color borderBottomColor;
        Color borderLeftColor;
    };

    // ZWebKit: one resolved `content: element(name)` layout for a specific
    // margin-box width. Plan 011 keeps one per distinct width.
    struct RunningLayout {
        float width { 0 }; // CSS px
        Vector<RunningTextRun> runs;
        Vector<RunningTextRun> flowRuns;
        Color background;
        float backgroundWidth { 0 };
        float backgroundHeight { 0 };
        Vector<RunningBox> nestedBoxes;
        RenderBox* renderer { nullptr };
        float contentWidth { 0 };
        float contentHeight { 0 };
        bool reflowable { false };
    };

    // ZWebKit: CSS Paged Media margin boxes (@page { @top-left { .. } }) that
    // match the given page, with `content` resolved (strings + counters).
    struct MarginBox {
        String name;
        String text;
        float fontSize; // CSS px; 0 = default
        Color color;    // invalid = default
        String textAlign;
        String verticalAlign;
        Vector<FontFamily> fontFamilies;
        String fontStyle;    // "", normal, italic, oblique
        float fontWeight { 0 }; // 0 = default
        // Box sizing (CSS px; 0 = auto/unset). Used width = clamp(width, min, max).
        float width { 0 };
        float height { 0 };
        float minWidth { 0 };
        float maxWidth { 0 };
        float minHeight { 0 };
        float maxHeight { 0 };
        // Styled runs for `content: element(name)` (empty = paint `text`).
        // `runs` is the exact positioned model; `flowRuns` is the DOM-order
        // model used for reflow (it keeps <br>/block boundaries in order).
        Vector<RunningTextRun> runs;
        Vector<RunningTextRun> flowRuns;
        // The running element's own background box (natural CSS px).
        Color background;
        float backgroundWidth { 0 };
        float backgroundHeight { 0 };
        Vector<RunningBox> nestedBoxes;
        RenderBox* renderer { nullptr };
        float contentWidth { 0 };
        float contentHeight { 0 };
        // True when the running element is plain styled text/images with a
        // solid background and can be reflowed at the margin-box width instead
        // of uniformly scaled. Gradients, transforms and nested boxes stay false.
        bool reflowable { false };
        // Per-width layouts for this running element, keyed by `width`.
        Vector<RunningLayout> layouts;
    };
    WEBCORE_EXPORT Vector<MarginBox> marginBoxesForPage(int pageIndex, size_t totalPages) const;
    WEBCORE_EXPORT WritingMode pageWritingMode() const;

    // ZWebKit: the font for text that is painted outside the render tree. It
    // finds the document's @font-face fonts and falls back as the body does.
    WEBCORE_EXPORT FontCascade textFont(float size, const Vector<FontFamily>&, float weight, const String& style) const;

    // ZWebKit: footnotes (`float: footnote`) belonging to a page, in document
    // order, with their 1-based footnote number.
    struct Footnote {
        String text;
        unsigned number { 0 };
        // Resolved ::footnote-call / ::footnote-marker content and style.
        MarginBox call;
        MarginBox marker;
        // Call position, page-local layout coordinates + the layout page size,
        // so the caller can place the superscript marker.
        float callX { 0 };
        float callY { 0 };
        float layoutPageWidth { 0 };
        float layoutPageHeight { 0 };
        float height { 0 }; // laid-out note height in layout px
        // Author left/right insets on the note (layout px). They shrink the
        // wrap width and offset the painted lines; see plan 013 P2b.
        float insetLeft { 0 };
        float insetRight { 0 };
        // Call anchoring (plan 013 P2b): the note box's width and whether the
        // call sits in RTL text. The marker is drawn at the inline-start edge of
        // the box (left for LTR, right for RTL), not at its far end.
        float callWidth { 0 };
        bool callRtl { false };
        // CSS GCPM footnote-policy (plan 013 P1). `Line` asks the solver to keep
        // the call's line with the note; `Block` is parsed but treated as Auto
        // until the flow rework lands (documented in plans/013).
        FootnotePolicy policy { FootnotePolicy::Auto };
        // Plan 013: the note body's inline direction (pure-RTL notes are laid
        // out right-to-left; mixed direction needs bidi levels).
        bool rtl { false };
        // The note element, so a dropped note can hide its generated call.
        RefPtr<Element> element;
        // Set when truncation leaves no line: the note is dropped from both the
        // footnote area and its call marker.
        bool dropped { false };
        // One line model shared by the reservation solver and the painter.
        // Continuation parts carry a subset of `lines`; only part 0 draws the
        // call marker and owns the page-local call coordinates.
        // Each line is a list of styled runs so the painter can keep inline
        // bold/italic/colour instead of flattening the note to one font.
        Vector<Vector<RunningTextRun>> lines;
        // Source runs (marker + the note's inline content) before wrapping.
        Vector<RunningTextRun> runs;
        float lineSpacing { 0 };   // layout px
        float paintFontSize { 0 }; // CSS px after shrink
        float reservedHeight { 0 }; // layout px actually reserved for this note
        unsigned part { 0 };       // 0 = first part, 1.. = continuation
        bool continued { false };  // true for parts after the first
    };
    WEBCORE_EXPORT Vector<Footnote> footnotesForPage(int pageIndex) const;

    // ZWebKit: true when pagination/measurement can no longer be trusted for
    // the supported horizontal single-column shape and the painter must use the
    // bottom-margin fallback. Captured while computing page rects.
    bool footnoteReflowFallback() const { return m_footnoteReflowFallback; }

    // ZWebKit: true only when the call -> page solver exhausted its passes
    // without a stable slice set. Distinct from footnoteReflowFallback(), which
    // is also set for unsupported document shapes.
    bool footnoteNonConverged() const { return m_nonconverged; }

    // ZWebKit: PDF points per layout unit, supplied by the painter from the
    // selected paper/margins. Test-only dump metadata; 0 until set.
    void setPointsPerLayoutUnit(float value) { m_pointsPerLayoutUnit = value; }

    // ZWebKit: constrain wide running elements to the margin-box width before
    // print layout so their subtrees reflow instead of being scaled. CSS px;
    // 0 disables the pass. Originals are restored in end().
    void setRunningElementWidth(float cssPx) { m_runningElementWidth = cssPx; }
    // ZWebKit: additional margin-box widths to clone/layout per box (plan 011).
    void setRunningElementWidths(const Vector<float>& widths) { m_runningElementWidths = widths; }

    // ZWebKit: element id -> 1-based page, the basis for target-counter
    // (cross-references). Computed from the laid-out page rects.
    WEBCORE_EXPORT const HashMap<String, unsigned>& targetPages() const;

    // Return to screen mode.
    WEBCORE_EXPORT void end();

    // Used by layout tests.
    WEBCORE_EXPORT static int pageNumberForElement(Element*, const FloatSize& pageSizeInPixels); // Returns -1 if page isn't found.
    WEBCORE_EXPORT static String pageProperty(LocalFrame*, const String& propertyName, int pageNumber);
    WEBCORE_EXPORT static bool isPageBoxVisible(LocalFrame*, int pageNumber);
    WEBCORE_EXPORT static String pageSizeAndMarginsInPixels(LocalFrame*, int pageNumber, int width, int height, int marginTop, int marginRight, int marginBottom, int marginLeft);
    // ZWebKitGTK: Document::pageSizeAndMarginsInPixels() for the first page,
    // unrounded, matching the `@page <name>` rules of the page name the root
    // (else the body) element gives it. Results may be non-finite; callers
    // validate them.
    WEBCORE_EXPORT static void firstPageSizeAndMarginsInPixels(Document&, float& pageWidth, float& pageHeight, float& marginTop, float& marginRight, float& marginBottom, float& marginLeft);
    WEBCORE_EXPORT static int numberOfPages(LocalFrame&, const FloatSize& pageSizeInPixels);
    // Draw all pages into a graphics context with lines which mean page boundaries.
    // The height of the graphics context should be
    // (pageSizeInPixels.height() + 1) * number-of-pages - 1
    WEBCORE_EXPORT static void spoolAllPagesWithBoundaries(LocalFrame&, GraphicsContext&, const FloatSize& pageSizeInPixels);
    
    // By imaging to a width a little wider than the available pixels,
    // thin pages will be scaled down a little, matching the way they
    // print in IE and Camino. This lets them use fewer sheets than they
    // would otherwise, which is presumably why other browsers do this.
    // Wide pages will be scaled down more than this.
    static constexpr float minimumShrinkFactor() { return 1.25; }

    // ZWebKit: points to CSS pixels, so that CSS lengths have their size on paper.
    static constexpr float pixelsPerPoint() { return 96.0f / 72.0f; }

    // This number determines how small we are willing to reduce the page content
    // in order to accommodate the widest line. If the page would have to be
    // reduced smaller to make the widest line fit, we just clip instead (this
    // behavior matches MacIE and Mozilla, at least)
    static constexpr float maximumShrinkFactor() { return 2; }

private:
    explicit PrintContext(LocalFrame*);

    void computePageRectsWithPageSizeInternal(const FloatSize& pageSizeInPixels, bool allowHorizontalTiling);
    bool beginAndComputePageRectsWithPageSize(LocalFrame&, const FloatSize& pageSizeInPixels);
    void collectLinkedDestinations(Document&);
    void outputLinkedDestinations(GraphicsContext&, Document&, const IntRect& pageRect);

    Vector<IntRect> m_pageRects;
    std::unique_ptr<HashMap<String, Ref<Element>>> m_linkedDestinations;
    // Used to prevent misuses of begin() and end() (e.g., call end without begin).
    bool m_isPrinting { false };
    // ZWebKit: `string-set` entries (name, document top, value) walked once per
    // print job; marginBoxesForPage resolves per-page values from this cache
    // instead of re-walking the render tree for every page.
    mutable bool m_runningStringsComputed { false };
    mutable Vector<std::tuple<AtomString, int, String>> m_runningStringEntries;
    struct RunningStyle {
        float fontSize { 0 };
        float fontWeight { 0 };
        Vector<FontFamily> fontFamilies;
        String fontStyle;
        Color color;
        Color background;
        float backgroundWidth { 0 };
        float backgroundHeight { 0 };
        Vector<RunningBox> nestedBoxes;
        RenderBox* renderer { nullptr };
        float contentWidth { 0 };
        float contentHeight { 0 };
        bool reflowable { false };
    };
    mutable RefPtr<FontSelector> m_textFontSelector;
    mutable HashMap<AtomString, RunningStyle> m_runningStringStyles;
    mutable HashMap<AtomString, Vector<RunningTextRun>> m_runningStringRuns;
    mutable HashMap<AtomString, Vector<RunningTextRun>> m_runningStringFlowRuns;
    struct RunningElementStyle {
        RefPtr<Element> element;
        String originalStyle;
        bool hadStyle { false };
    };
    Vector<RunningElementStyle> m_runningElementStyles;
    Vector<RefPtr<Element>> m_runningElementClones;

    // ZWebKit (plan 014): during print, a note element is rewritten to its call
    // marker so the call is real inline content (reserved advance, direction,
    // layout placement). The body text and original style are captured here and
    // restored in end(); the collector measures the captured body.
    struct FootnoteCallRewrite {
        RefPtr<Element> element;
        String bodyText;
        String originalStyle;
        bool hadStyle { false };
        unsigned number { 0 };
        float insetLeft { 0 };
        float insetRight { 0 };
        Vector<RunningTextRun> runs; // captured before the DOM rewrite
    };
    Vector<FootnoteCallRewrite> m_footnoteCallRewrites;
    void rewriteFootnoteCalls();
    void restoreFootnoteCalls();
    const FootnoteCallRewrite* footnoteCallRewriteFor(const Element*) const;
    Vector<float> m_runningElementWidths; // CSS px candidates (plan 011)
    float m_runningElementWidth { 0 }; // CSS px; 0 = disabled
    void restoreRunningElementStyles();
    // ZWebKit: per-page blankness (for `@page :blank`), computed once.
    mutable bool m_pageBlankComputed { false };
    mutable Vector<bool> m_pageBlank;
    mutable bool m_targetPagesComputed { false };
    mutable HashMap<String, unsigned> m_targetPages;
    void computeTargetPages() const;
    mutable Vector<String> m_pageNames;
    mutable bool m_footnotesComputed { false };
    mutable Vector<std::pair<unsigned, Footnote>> m_footnotes; // (page, footnote)
    // Converged continuation split used by the painter; empty when the
    // fallback/non-converged path owns painting.
    mutable Vector<std::pair<unsigned, Footnote>> m_footnoteParts; // (page, part)
    mutable bool m_footnotePartsValid { false };
    Vector<std::pair<unsigned, Footnote>> allocateFootnoteParts(
        const Vector<IntRect>& pageRects, int pageLogicalHeight,
        int minimumPageHeight, int separatorHeight, Vector<int>& reserved) const;
    void computeFootnotes() const;
    void collectFootnoteData(float contentWidth);
    void measureFootnoteLines(Footnote&, float contentWidthCssPx) const;
    bool footnoteReflowSupported() const;
    int measuredContentInkEnd(RenderView&) const;
    // Captured while computing page rects; reset in begin() before reuse.
    float m_basePageHeight { 0 }; // layout px
    FloatSize m_exactLayoutPageSize; // layout px, before rounding to whole pixels
    FloatSize m_layoutPageSize; // layout px, without shrink-to-fit
    bool m_oneTilePerPage { false };
    bool m_pageHorizontal { false };
    bool m_pageBlockFlipped { false };
    bool m_pageInlineFlipped { false };
    bool m_allFootnotesSupported { false };
    bool m_footnoteReflowFallback { true };
    bool m_nonconverged { false };
    float m_pointsPerLayoutUnit { 0 };
};

} // namespace WebCore
