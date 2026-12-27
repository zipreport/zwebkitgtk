/*
 * Copyright (C) 2007 Alp Toker <alp@atoker.com>
 * Copyright (C) 2007-2025 Apple Inc. All rights reserved.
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

#include "config.h"
#include "PrintContext.h"

#include "AXIsolatedTree.h"
#include "AXObjectCacheInlines.h"
#include "CommonAtomStrings.h"
#include "ContainerNodeInlines.h"
#include "DocumentInlines.h"
#include "DocumentView.h"
#include "ElementTraversal.h"
#include "ElementInlines.h"
#include "FontCascade.h"
#include "FontCascadeDescription.h"
#include "FontCascadeInlines.h"
#include "FontMetrics.h"
#include "FontRanges.h"
#include "FontSelector.h"
#include "FrameDestructionObserverInlines.h"
#include "GraphicsContext.h"
#include "HTMLNames.h"
#include "LocalFrame.h"
#include "LocalFrameInlines.h"
#include "LocalFrameView.h"
#include "CSSFontFamilyNameValue.h"
#include "CSSFontSelector.h"
#include "CSSKeywordValue.h"
#include "CSSParserContext.h"
#include "CSSProperty.h"
#include "CSSPropertyParserConsumer+Color.h"
#include "CSSPropertyParserConsumer+ColorInlines.h"
#include "CSSPropertyParserConsumer+Font.h"
#include "CSSTokenizer.h"
#include "CSSValueList.h"
#include <optional>
#include "CSSPropertyNames.h"
#include "Logging.h"
#include "Node.h"
#include "Text.h"
#include "NodeDocument.h"
#include "PageNames.h"
#include "PageRuleCollector.h"
#include "PseudoElementIdentifier.h"
#include "RenderElement.h"
#include "RenderBlockFlow.h"
#include "RenderBlockFlowInlines.h"
#include "RenderImage.h"
#include "InlineDisplayContent.h"
#include "LayoutIntegrationInlineContent.h"
#include "LayoutIntegrationLineLayout.h"
#include "RenderObject.h"
#include "RenderReplaced.h"
#include "RenderText.h"
#include "RuleSet.h"
#include "MutableStyleProperties.h"
#include "StyleProperties.h"
#include "StyleRule.h"
#include "StyleScopeRuleSets.h"
#include "TextRun.h"
#include <cstdio>
#include <cstdlib>
#include <algorithm>
#include <functional>
#include <limits>
#include <wtf/ASCIICType.h>
#include <wtf/HashMap.h>
#include <wtf/HashSet.h>
#include <wtf/text/StringBuilder.h>
#include "RenderView.h"
#include "Settings.h"
#include "StyleColorResolver.h"
#include "StyleComputedStyle+GettersInlines.h"
#include "StyleFillLayers.h"
#include "StyleDocumentScope.h"
#include "StylePrimitiveNumericTypes+Evaluation.h"
#include "StyleResolver.h"
#include <wtf/TZoneMallocInlines.h>
#include <wtf/text/MakeString.h>

namespace WebCore {

static bool isFootnoteStyle(const Style::ComputedStyle&);

WTF_MAKE_TZONE_ALLOCATED_IMPL(PrintContext);

Ref<PrintContext> PrintContext::create(LocalFrame* frame)
{
    return adoptRef(*new PrintContext(frame));
}

PrintContext::PrintContext(LocalFrame* frame)
    : FrameDestructionObserver(frame)
{
}

PrintContext::~PrintContext()
{
    if (m_isPrinting)
        end();
}

void PrintContext::computePageRects(const FloatRect& printRect, float headerHeight, float footerHeight, float userScaleFactor, float& outPageHeight, bool allowHorizontalTiling)
{
    if (!frame())
        return;

    RELEASE_LOG(Printing, "Computing page rects and clearing existing page rects. Existing page rects size = %zu", m_pageRects.size());

    Ref frame = *this->frame();
    m_pageRects.clear();
    outPageHeight = 0;

    if (!frame->document() || !frame->view() || !frame->document()->renderView())
        return;

    if (userScaleFactor <= 0) {
        LOG_ERROR("userScaleFactor has bad value %.2f", userScaleFactor);
        return;
    }

    CheckedPtr view = frame->document()->renderView();
    const IntRect& documentRect = view->documentRect();
    FloatSize pageSize = frame->resizePageRectsKeepingRatio(FloatSize(printRect.width(), printRect.height()), FloatSize(documentRect.width(), documentRect.height()));
    // Slice at the height that the layout used, unless it had to shrink the document.
    bool isHorizontal = view->writingMode().isHorizontal();
    if (!m_layoutPageSize.isEmpty() && (isHorizontal ? documentRect.width() <= m_layoutPageSize.width() : documentRect.height() <= m_layoutPageSize.height()))
        pageSize = m_layoutPageSize;
    float pageWidth = pageSize.width();
    float pageHeight = pageSize.height();

    outPageHeight = pageHeight; // this is the height of the page adjusted by margins
    pageHeight -= headerHeight + footerHeight;

    if (pageWidth <= 0 || pageHeight <= 0) {
        LOG_ERROR("pageSize has bad values: width=%.2f height=%.2f", pageWidth, pageHeight);
        return;
    }

    computePageRectsWithPageSizeInternal(FloatSize(pageWidth / userScaleFactor, pageHeight / userScaleFactor), allowHorizontalTiling);
}

FloatBoxExtent PrintContext::computedPageMargin(FloatBoxExtent printMargin)
{
    if (!frame() || !frame()->document())
        return printMargin;
    // FIXME Currently no pseudo class is supported.
    auto style = protect(frame())->document()->styleScope().resolver().styleForPage(0);

    float pixelToPointScaleFactor = 1.0f / CSS::pixelsPerPt;

    auto marginTop = style->marginTop().tryFixed();
    auto marginRight = style->marginRight().tryFixed();
    auto marginBottom = style->marginBottom().tryFixed();
    auto marginLeft = style->marginLeft().tryFixed();
    const auto& zoomFactor = style->usedZoomForLength();

    return {
        marginTop ? marginTop->resolveZoom(zoomFactor) * pixelToPointScaleFactor : printMargin.top(),
        marginRight ? marginRight->resolveZoom(zoomFactor) * pixelToPointScaleFactor : printMargin.right(),
        marginBottom ? marginBottom->resolveZoom(zoomFactor) * pixelToPointScaleFactor : printMargin.bottom(),
        marginLeft ? marginLeft->resolveZoom(zoomFactor) * pixelToPointScaleFactor : printMargin.left(),
    };
}

FloatSize PrintContext::computedPageSize(FloatSize pageSize, FloatBoxExtent printMargin)
{
    auto computedMargin = computedPageMargin(printMargin);
    if (computedMargin == printMargin)
        return pageSize;

    auto horizontalMarginDelta = (printMargin.left() - computedMargin.left()) + (printMargin.right() - computedMargin.right()); 
    auto verticalMarginDelta = (printMargin.top() - computedMargin.top()) + (printMargin.bottom() - computedMargin.bottom());
    return { pageSize.width() + horizontalMarginDelta, pageSize.height() + verticalMarginDelta };
}

void PrintContext::computePageRectsWithPageSize(const FloatSize& pageSizeInPixels, bool allowHorizontalTiling)
{
    RELEASE_LOG(Printing, "Computing page rects with page size and clearing existing page rects. Existing page rects size = %zu", m_pageRects.size());
    m_pageRects.clear();
    computePageRectsWithPageSizeInternal(pageSizeInPixels, allowHorizontalTiling);
}

void PrintContext::computePageRectsWithPageSizeInternal(const FloatSize& pageSizeInPixels, bool allowInlineDirectionTiling)
{
    if (!frame())
        return;

    Ref frame = *this->frame();
    if (!frame->document() || !frame->view() || !frame->document()->renderView())
        return;

    CheckedPtr view = frame->document()->renderView();

    IntRect docRect = view->documentRect();

    int pageWidth = pageSizeInPixels.width();
    int pageHeight = pageSizeInPixels.height();

    bool isHorizontal = view->writingMode().isHorizontal();

    int docLogicalHeight = isHorizontal ? docRect.height() : docRect.width();
    int pageLogicalHeight = isHorizontal ? pageHeight : pageWidth;
    int pageLogicalWidth = isHorizontal ? pageWidth : pageHeight;

    int inlineDirectionStart;
    int inlineDirectionEnd;
    int blockDirectionStart;
    int blockDirectionEnd;
    if (isHorizontal) {
        if (view->writingMode().isBlockFlipped()) {
            blockDirectionStart = docRect.maxY();
            blockDirectionEnd = docRect.y();
        } else {
            blockDirectionStart = docRect.y();
            blockDirectionEnd = docRect.maxY();
        }
        inlineDirectionStart = view->writingMode().isInlineLeftToRight() ? docRect.x() : docRect.maxX();
        inlineDirectionEnd = view->writingMode().isInlineLeftToRight() ? docRect.maxX() : docRect.x();
    } else {
        if (view->writingMode().isBlockFlipped()) {
            blockDirectionStart = docRect.maxX();
            blockDirectionEnd = docRect.x();
        } else {
            blockDirectionStart = docRect.x();
            blockDirectionEnd = docRect.maxX();
        }
        inlineDirectionStart = view->writingMode().isInlineTopToBottom() ? docRect.y() : docRect.maxY();
        inlineDirectionEnd = view->writingMode().isInlineTopToBottom() ? docRect.maxY() : docRect.y();
    }

    unsigned pageCount = ceilf((float)docLogicalHeight / pageLogicalHeight);
    for (unsigned i = 0; i < pageCount; ++i) {
        int pageLogicalTop = blockDirectionEnd > blockDirectionStart ?
                                blockDirectionStart + i * pageLogicalHeight : 
                                blockDirectionStart - (i + 1) * pageLogicalHeight;
        if (allowInlineDirectionTiling) {
            for (int currentInlinePosition = inlineDirectionStart;
                 inlineDirectionEnd > inlineDirectionStart ? currentInlinePosition < inlineDirectionEnd : currentInlinePosition > inlineDirectionEnd;
                 currentInlinePosition += (inlineDirectionEnd > inlineDirectionStart ? pageLogicalWidth : -pageLogicalWidth)) {
                int pageLogicalLeft = inlineDirectionEnd > inlineDirectionStart ? currentInlinePosition : currentInlinePosition - pageLogicalWidth;
                IntRect pageRect(pageLogicalLeft, pageLogicalTop, pageLogicalWidth, pageLogicalHeight);
                if (!isHorizontal)
                    pageRect = pageRect.transposedRect();
                m_pageRects.append(pageRect);
            }
        } else {
            int pageLogicalLeft = inlineDirectionEnd > inlineDirectionStart ? inlineDirectionStart : inlineDirectionStart - pageLogicalWidth;
            IntRect pageRect(pageLogicalLeft, pageLogicalTop, pageLogicalWidth, pageLogicalHeight);
            if (!isHorizontal)
                pageRect = pageRect.transposedRect();
            m_pageRects.append(pageRect);
        }
    }

    // ZWebKit: capture the supported-shape predicate and the base page height
    // before the solver mutates m_pageRects. m_oneTilePerPage is the tile count
    // from the slicing loop above; after the solver m_pageRects.size() is the
    // slice count, which is a different number.
    m_oneTilePerPage = m_pageRects.size() == pageCount;
    m_pageHorizontal = isHorizontal;
    m_pageBlockFlipped = view->writingMode().isBlockFlipped();
    m_pageInlineFlipped = view->writingMode().isInlineFlipped();
    m_basePageHeight = pageLogicalHeight;
    m_allFootnotesSupported = true;
    collectFootnoteData(static_cast<float>(pageLogicalWidth));
    m_footnoteReflowFallback = !footnoteReflowSupported();

    // ZWebKit: reserve space for footnotes and recompute page breaks until the
    // call -> page mapping is stable. Approximation only: horizontal,
    // single-column, supported inline notes. Every other shape uses the
    // painter's bottom-margin fallback.
    if (footnoteReflowSupported()) {
        // Bound the solver to the real content bottom, not the page-sized
        // document rect. Keep the document bound when the measurement is not
        // usable so the solver can never emit zero page slices.
        int solverContentEnd = blockDirectionEnd;
        int measuredInkEnd = measuredContentInkEnd(*view);
        if (measuredInkEnd > blockDirectionStart)
            solverContentEnd = std::min(blockDirectionEnd, measuredInkEnd);

        if (!m_footnotes.isEmpty()) {
            struct Slice {
                int top { 0 };
                int height { 0 };
            };
            const Vector<IntRect> basePageRects = m_pageRects;
            Vector<Slice> slices;
            for (unsigned i = 0; i < pageCount; ++i)
                slices.append({ blockDirectionStart + static_cast<int>(i) * pageLogicalHeight, pageLogicalHeight });

            const int minimumPageHeight = std::max(1, pageLogicalHeight / 4);
            const int separatorHeight = 6;
            bool converged = false;
            Vector<int> previousReserved;
            Vector<std::pair<unsigned, Footnote>> finalParts;
            for (int pass = 0; pass < 4; ++pass) {
                Vector<IntRect> passRects;
                passRects.reserveCapacity(slices.size());
                for (auto& slice : slices)
                    passRects.append(IntRect(0, slice.top, pageLogicalWidth, slice.height));
                Vector<int> reserved;
                auto parts = allocateFootnoteParts(passRects, pageLogicalHeight,
                    minimumPageHeight, separatorHeight, reserved);

                Vector<Slice> nextSlices;
                int cursor = blockDirectionStart;
                size_t p = 0;
                while (cursor < solverContentEnd || p < reserved.size()) {
                    if (p >= reserved.size() && cursor >= solverContentEnd)
                        break;
                    int height = pageLogicalHeight - (p < reserved.size() ? reserved[p] : 0);
                    height = std::max(height, minimumPageHeight);
                    nextSlices.append({ cursor, height });
                    cursor += height;
                    ++p;
                }
                // Drop trailing base pages that only exist because the document
                // rect is page-rounded: keep a page when it carries reserved
                // footnote space or the body ink reaches it.
                while (nextSlices.size() > 1) {
                    size_t lastIndex = nextSlices.size() - 1;
                    int lastReserved = lastIndex < reserved.size() ? reserved[lastIndex] : 0;
                    if (lastReserved <= 0 && nextSlices[lastIndex].top >= solverContentEnd)
                        nextSlices.removeLast();
                    else
                        break;
                }

                bool stable = nextSlices.size() == slices.size() && reserved == previousReserved;
                if (stable) {
                    for (size_t i = 0; i < slices.size(); ++i) {
                        if (slices[i].top != nextSlices[i].top || slices[i].height != nextSlices[i].height) {
                            stable = false;
                            break;
                        }
                    }
                }
                slices = WTF::move(nextSlices);
                previousReserved = reserved;
                if (stable) {
                    converged = true;
                    finalParts = WTF::move(parts);
                    break;
                }
            }

            if (!converged) {
                // Publish bounded uniform slices instead of the page-rounded
                // base rects or the last unstable pass. The base rects reach
                // the page-sized document bottom and reintroduce the blank
                // trailing page; full-height slices without reservation keep
                // membership deterministic while the painter uses the bottom
                // margin fallback (no shortened band to mismatch).
                Vector<IntRect> boundedSlices;
                int pageLogicalLeft = inlineDirectionEnd > inlineDirectionStart
                    ? inlineDirectionStart : inlineDirectionStart - pageLogicalWidth;
                int cursor = blockDirectionStart;
                while (cursor < solverContentEnd) {
                    int height = std::min(pageLogicalHeight, solverContentEnd - cursor);
                    boundedSlices.append(IntRect(pageLogicalLeft, cursor, pageLogicalWidth, height));
                    cursor += pageLogicalHeight;
                }
                if (!boundedSlices.isEmpty())
                    m_pageRects = WTF::move(boundedSlices);
                else
                    m_pageRects = basePageRects;
                m_footnoteReflowFallback = true;
                m_nonconverged = true;
                m_footnoteParts.clear();
                m_footnotePartsValid = false;
                RELEASE_LOG(Printing, "ZWebKit footnotes: pagination did not converge; using %zu bounded slices", m_pageRects.size());
            } else {
                m_pageRects.clear();
                int pageLogicalLeft = inlineDirectionEnd > inlineDirectionStart
                    ? inlineDirectionStart : inlineDirectionStart - pageLogicalWidth;
                for (auto& slice : slices)
                    m_pageRects.append(IntRect(pageLogicalLeft, slice.top, pageLogicalWidth, slice.height));
                m_footnoteParts = WTF::move(finalParts);
                m_footnotePartsValid = true;
            }
        }
    }

    RELEASE_LOG(Printing, "Computed page rects with page size. Page rects count = %zu pageCount = %u", m_pageRects.size(), pageCount);
}

// Plan 010: only content that plan 009 cannot reflow needs a width-constrained
// subtree layout. Plain text/images with a solid background stay on 009's flow
// path; nested blocks and fidelity features take the exact layout.
static bool runningElementNeedsSubtreeLayout(RenderBox& root)
{
    auto& style = root.style();
    if (!style.writingMode().isHorizontal()
        || Style::hasImageInAnyLayer(style.backgroundLayers())
        || style.hasTransformRelatedProperty()
        || !style.filter().isNone()
        || !style.clipPath().isNone()
        || !style.boxShadow().isNone()
        || style.border().hasBorderRadius()
        || root.borderTop().toFloat() != 0.0f
        || root.borderRight().toFloat() != 0.0f
        || root.borderBottom().toFloat() != 0.0f
        || root.borderLeft().toFloat() != 0.0f
        || root.paddingTop().toFloat() != 0.0f
        || root.paddingRight().toFloat() != 0.0f
        || root.paddingBottom().toFloat() != 0.0f
        || root.paddingLeft().toFloat() != 0.0f)
        return true;

    std::function<bool(RenderObject&)> hasNestedBlock = [&](RenderObject& object) {
        if (auto* block = dynamicDowncast<RenderBlock>(object); block && block != &root)
            return true;
        for (auto* child = object.firstChildSlow(); child; child = child->nextSibling()) {
            if (hasNestedBlock(*child))
                return true;
        }
        return false;
    };
    return hasNestedBlock(root);
}

static void addRunningWidthCandidates(Document&, float pageWidth, float pageHeight, Vector<float>& widths);

void PrintContext::restoreRunningElementStyles()
{
    for (auto& entry : m_runningElementStyles) {
        if (!entry.element)
            continue;
        if (entry.hadStyle)
            entry.element->setAttribute(HTMLNames::styleAttr, AtomString(entry.originalStyle));
        else
            entry.element->removeAttribute(HTMLNames::styleAttr);
    }
    m_runningElementStyles.clear();
    for (auto& clone : m_runningElementClones) {
        if (clone)
            clone->remove();
    }
    m_runningElementClones.clear();
}

void PrintContext::begin(float width, float height)
{
    // Print parameters can change on reuse: drop per-print caches.
    m_runningStringsComputed = false;
    m_textFontSelector = nullptr;
    m_runningStringEntries.clear();
    m_runningStringFlowRuns.clear();
    m_pageBlankComputed = false;
    m_pageBlank.clear();
    m_pageNames.clear();
    m_targetPagesComputed = false;
    m_targetPages.clear();
    m_footnotesComputed = false;
    m_footnotes.clear();
    // Conservative defaults: until computePageRects captures them again, treat
    // the document as unsupported so a reused PrintContext cannot inherit the
    // previous document's predicate.
    m_basePageHeight = 0;
    m_oneTilePerPage = false;
    m_pageHorizontal = false;
    m_pageBlockFlipped = false;
    m_pageInlineFlipped = false;
    m_allFootnotesSupported = false;
    m_footnoteReflowFallback = true;
    m_nonconverged = false;
    m_pointsPerLayoutUnit = 0;
    if (!frame())
        return;

    Ref frame = *this->frame();
    // This function can be called multiple times to adjust printing parameters without going back to screen mode.
    m_isPrinting = true;

    FloatSize originalPageSize = FloatSize(width, height);
    float shrinkFactor = minimumShrinkFactor();
    m_exactLayoutPageSize = { };
    m_layoutPageSize = { };
    FloatSize minLayoutSize;
    if (frame->settings().zWebKitPagedMedia()) {
        // A box as high as the paper must fit on the page, so a size that is not a whole number
        // of pixels is rounded up. The tolerance is for errors of the unit conversion.
        shrinkFactor = pixelsPerPoint();
        auto wholePixels = [](float size) { return std::max(1.0f, ceilf(size - 0.02f)); };
        m_exactLayoutPageSize = { width * shrinkFactor, height * shrinkFactor };
        m_layoutPageSize = { wholePixels(m_exactLayoutPageSize.width()), wholePixels(m_exactLayoutPageSize.height()) };
        minLayoutSize = m_layoutPageSize;
    } else
        minLayoutSize = frame->resizePageRectsKeepingRatio(originalPageSize, FloatSize(width * shrinkFactor, height * shrinkFactor));

    // Plan 010: wide running elements were painted at their natural width and
    // scaled. Constrain them to the margin-box width before print layout so
    // their subtrees reflow. Only elements wider than the box are touched;
    // narrower author content keeps its width. Styles are restored in end().
    restoreRunningElementStyles();
    if (m_runningElementWidth > 0) {
        // Caller-supplied seeds plus this print's per-rule candidates. Kept in a
        // local so a reused PrintContext cannot accumulate widths across
        // begin() calls (the member stays whatever the caller set).
        Vector<float> runningWidths = m_runningElementWidths;
        if (auto* document = frame->document()) {
            // Plan 012: include per-rule width/min/max candidates so a margin
            // rule's width override gets its own capture.
            addRunningWidthCandidates(*document, width * (96.0f / 72.0f),
                height * (96.0f / 72.0f), runningWidths);
        }
        if (auto* document = frame->document()) {
            Vector<std::pair<RefPtr<Element>, String>> cloneSources;
            std::function<void(Element&)> constrain = [&](Element& element) {
                if (auto* renderStyle = element.renderStyle()) {
                    auto left = renderStyle->left().tryFixed();
                    if (renderStyle->position() == PositionType::Absolute
                        && left && left->unresolvedValue() < -99999) {
                        if (auto* renderBox = dynamicDowncast<RenderBox>(element.renderer())) {
                            if (runningElementNeedsSubtreeLayout(*renderBox)) {
                                String runningName;
                                for (auto& entry : renderStyle->stringSet().values()) {
                                    if (entry.usesContent) {
                                        runningName = entry.name;
                                        break;
                                    }
                                }
                                if (!runningName.isEmpty() && !runningWidths.isEmpty())
                                    cloneSources.append({ &element, runningName });
                            }
                            if (renderBox->borderBoxWidth().toFloat() > m_runningElementWidth
                                && runningElementNeedsSubtreeLayout(*renderBox)) {
                                bool hadStyle = element.hasAttribute(HTMLNames::styleAttr);
                                String original = element.getAttribute(HTMLNames::styleAttr);
                                StringBuilder updated;
                                updated.append(original);
                                if (!original.isEmpty())
                                    updated.append(';');
                                updated.append("width:"_s);
                                updated.append(String::number(m_runningElementWidth));
                                updated.append("px"_s);
                                element.setAttribute(HTMLNames::styleAttr, AtomString(updated.toString()));
                                m_runningElementStyles.append({ &element, original, hadStyle });
                            }
                        }
                    }
                }
                for (auto* child = element.firstElementChild(); child; child = child->nextElementSibling())
                    constrain(*child);
            };
            if (auto* root = document->documentElement())
                constrain(*root);

            // Plan 011: one clone per distinct margin-box width. The clone's
            // inline position:running(name__wprintWIDTH) gives the existing
            // name-keyed capture a unique layout; the painter selects by width.
            for (auto& [source, runningName] : cloneSources) {
                for (float width : runningWidths) {
                    if (width <= 0 || std::abs(width - m_runningElementWidth) < 0.5f)
                        continue;
                    RefPtr<Node> cloneNode = source->cloneNode(true);
                    RefPtr<Element> clone = dynamicDowncast<Element>(cloneNode.get());
                    if (!clone)
                        continue;
                    // Keep the id so id-scoped styles apply to the clone; the
                    // duplicate is print-only and not queried by id.
                    String original = clone->getAttribute(HTMLNames::styleAttr);
                    StringBuilder style;
                    style.append(original);
                    if (!original.isEmpty())
                        style.append(';');
                    style.append("top:0;position:running("_s);
                    style.append(runningName);
                    style.append("__wprint"_s);
                    // The width suffix must be a valid CSS ident (no dot).
                    style.append(String::number(static_cast<int>(width + 0.5f)));
                    style.append(");width:"_s);
                    style.append(String::number(width));
                    style.append("px"_s);
                    clone->setAttribute(HTMLNames::styleAttr, AtomString(style.toString()));
                    if (auto* root = document->documentElement())
                        root->appendChild(*clone);
                    m_runningElementClones.append(WTF::move(clone));
                }
            }
        }
    }

    // Plan 014: rewrite footnote notes to their calls before the print layout
    // below; end() restores the document.
    rewriteFootnoteCalls();

    // This changes layout, so callers need to make sure that they don't paint to screen while in printing mode.
    frame->setPrinting(true, minLayoutSize, originalPageSize, maximumShrinkFactor() / shrinkFactor, AdjustViewSize::Yes);
}

float PrintContext::computeAutomaticScaleFactor(const FloatSize& availablePaperSize)
{
    if (!frame())
        return 1;

    Ref frame = *this->frame();
    if (!frame->view())
        return 1;

    bool useViewWidth = true;
    if (frame->document() && frame->document()->renderView())
        useViewWidth = frame->document()->renderView()->writingMode().isHorizontal();

    float viewLogicalWidth = useViewWidth ? protect(frame->view())->contentsWidth() : protect(frame->view())->contentsHeight();
    if (viewLogicalWidth < 1)
        return 1;

    float maxShrinkToFitScaleFactor = 1 / maximumShrinkFactor();
    float shrinkToFitScaleFactor = (useViewWidth ? availablePaperSize.width() : availablePaperSize.height()) / viewLogicalWidth;
    return std::max(maxShrinkToFitScaleFactor, shrinkToFitScaleFactor);
}

float PrintContext::exactPageWidth(const IntRect& pageRect) const
{
    if (!m_layoutPageSize.isEmpty() && pageRect.width() == m_layoutPageSize.width())
        return m_exactLayoutPageSize.width();
    return pageRect.width();
}

void PrintContext::spoolPage(GraphicsContext& ctx, int pageNumber, float width)
{
    if (!frame())
        return;

    Ref frame = *this->frame();
    if (!frame->view())
        return;

    RELEASE_LOG(Printing, "Spooling page. pageNumber = %d pageRects size = %zu", pageNumber, m_pageRects.size());

    RELEASE_ASSERT(pageNumber < static_cast<int>(m_pageRects.size()));

    // FIXME: Not correct for vertical text.
    IntRect pageRect = m_pageRects[pageNumber];
    float scale = width / exactPageWidth(pageRect);

    ctx.save();
    ctx.scale(scale);
    ctx.translate(-pageRect.x(), -pageRect.y());
    ctx.clip(pageRect);
    protect(frame->view())->paintContents(ctx, pageRect);
    outputLinkedDestinations(ctx, *protect(frame->document()), pageRect);
    ctx.restore();
}

static void appendResolvedString(StringBuilder& out, const String& rawArgs,
    const HashMap<AtomString, String>& firstValues,
    const HashMap<AtomString, String>& startValues,
    const HashMap<AtomString, String>& lastValues)
{
    // args = `name` | `name, mode` | `name mode` | `name "mode"`
    String args = rawArgs.trim(isASCIIWhitespace<UChar>);
    unsigned i = 0;
    unsigned n = args.length();
    auto readToken = [&]() -> String {
        while (i < n && (isASCIIWhitespace(args[i]) || args[i] == ','))
            ++i;
        bool quoted = i < n && (args[i] == '"' || args[i] == '\'');
        UChar quote = quoted ? args[i] : 0;
        if (quoted)
            ++i;
        unsigned start = i;
        while (i < n && (quoted ? args[i] != quote : (args[i] != ',' && !isASCIIWhitespace(args[i]))))
            ++i;
        String token = args.substring(start, i - start);
        if (quoted && i < n)
            ++i;
        return token;
    };
    String name = readToken();
    String mode = readToken().convertToASCIILowercase();
    if (mode == "start"_s)
        out.append(startValues.get(AtomString { name }));
    else if (mode == "last"_s)
        out.append(lastValues.get(AtomString { name }));
    else // default (and `first`)
        out.append(firstValues.get(AtomString { name }));
}

static String marginContentText(const StyleRuleMargin& margin, int pageIndex, size_t totalPages,
    const HashMap<AtomString, String>& firstValues,
    const HashMap<AtomString, String>& startValues,
    const HashMap<AtomString, String>& lastValues,
    const String& contentOverride = String { })
{
    auto value = contentOverride.isNull() ? margin.properties().getPropertyValue(CSSPropertyContent) : contentOverride;
    if (value.isEmpty() || value == "none"_s || value == "normal"_s)
        return { };

    // Render the serialized content list (`"text" counter(page) string(name)`)
    // by scanning tokens: quoted strings are literal text, `counter()` and
    // `string()` are resolved. Global string replacement (the previous
    // approach) corrupted content that literally contained quotes or the tokens.
    StringBuilder out;
    unsigned i = 0;
    unsigned length = value.length();
    while (i < length) {
        UChar c = value[i];
        if (isASCIIWhitespace(c)) {
            ++i;
            continue;
        }
        if (c == '"' || c == '\'') {
            UChar quote = c;
            ++i;
            StringBuilder quoted;
            while (i < length && value[i] != quote) {
                if (value[i] == '\\' && i + 1 < length)
                    ++i;
                quoted.append(value[i]);
                ++i;
            }
            if (i < length)
                ++i;
            out.append(quoted.toString());
            continue;
        }
        unsigned identStart = i;
        while (i < length && (isASCIIAlphanumeric(value[i]) || value[i] == '-' || value[i] == '_'))
            ++i;
        auto ident = value.substring(identStart, i - identStart);
        if (i < length && value[i] == '(') {
            auto close = value.find(')', i);
            if (close == notFound)
                break;
            auto args = value.substring(i + 1, close - (i + 1));
            if (ident == "counter"_s)
                out.append(args == "pages"_s ? String::number(totalPages) : String::number(pageIndex + 1));
            else if (ident == "string"_s || ident == "element"_s)
                appendResolvedString(out, args, firstValues, startValues, lastValues);
            i = close + 1;
            continue;
        }
        // A bare keyword (open-quote, …) contributes no text; an unmatched
        // character (e.g. the `/` separating alt text) must still advance.
        if (i == identStart)
            ++i;
    }
    return out.toString();
}

namespace {

struct MarginResolveContext {
    const Document& document;
    const StyleRulePage& pageRule;
    const StyleRuleMargin& marginRule;
    float rootFontSize { 16 };
    float pageWidth { 0 };
    float pageHeight { 0 };
};

static String marginCustomProperty(const MarginResolveContext& context, const String& name)
{
    if (auto value = context.marginRule.properties().getCustomPropertyValue(name); !value.isEmpty())
        return value;
    return context.pageRule.properties().getCustomPropertyValue(name);
}

static size_t findVarFunction(const String& value, size_t from)
{
    auto length = value.length();
    for (size_t i = from; i + 3 < length; ++i) {
        auto c = value[i];
        if ((c == 'v' || c == 'V')
            && (value[i + 1] == 'a' || value[i + 1] == 'A')
            && (value[i + 2] == 'r' || value[i + 2] == 'R')
            && value[i + 3] == '(')
            return i;
    }
    return notFound;
}

static size_t matchingCloseParen(const String& value, size_t open)
{
    unsigned depth = 0;
    for (size_t i = open; i < value.length(); ++i) {
        if (value[i] == '(')
            ++depth;
        else if (value[i] == ')') {
            if (!--depth)
                return i;
        }
    }
    return notFound;
}

// Substitute `var(--name[, fallback])` from custom properties declared on the
// margin rule, its enclosing page rule, or the document root.
static String resolveMarginVariables(const String& value, const MarginResolveContext& context, unsigned depth = 0)
{
    if (depth > 16 || value.isEmpty())
        return value;
    size_t varPosition = findVarFunction(value, 0);
    if (varPosition == notFound)
        return value;

    StringBuilder out;
    size_t copied = 0;
    while (varPosition != notFound) {
        out.append(value.substring(copied, varPosition - copied));
        size_t open = varPosition + 3;
        size_t close = matchingCloseParen(value, open);
        if (close == notFound) {
            out.append(value.substring(varPosition));
            return out.toString();
        }
        auto arguments = value.substring(open + 1, close - open - 1);
        size_t parenDepth = 0;
        size_t comma = notFound;
        for (size_t i = 0; i < arguments.length(); ++i) {
            if (arguments[i] == '(')
                ++parenDepth;
            else if (arguments[i] == ')')
                --parenDepth;
            else if (arguments[i] == ',' && !parenDepth) {
                comma = i;
                break;
            }
        }
        auto name = (comma == notFound ? arguments : arguments.left(comma)).simplifyWhiteSpace(deprecatedIsSpaceOrNewline);
        String replacement;
        if (name.startsWith("--"_s))
            replacement = marginCustomProperty(context, name);
        if (replacement.isEmpty() && comma != notFound)
            replacement = arguments.substring(comma + 1).simplifyWhiteSpace(deprecatedIsSpaceOrNewline);
        out.append(resolveMarginVariables(replacement, context, depth + 1));
        copied = close + 1;
        varPosition = findVarFunction(value, copied);
    }
    out.append(value.substring(copied));
    return out.toString();
}

// Resolve a CSS length (absolute, font-relative, viewport-relative or %).
static std::optional<float> marginLengthValue(const String& value, float fontSize, float rootFontSize,
    float pageWidth, float pageHeight, float percentageBase)
{
    auto text = value.simplifyWhiteSpace(deprecatedIsSpaceOrNewline);
    if (text.isEmpty())
        return std::nullopt;
    unsigned i = 0;
    if (text[i] == '+' || text[i] == '-')
        ++i;
    bool sawDigit = false;
    while (i < text.length() && (isASCIIDigit(text[i]) || text[i] == '.')) {
        if (isASCIIDigit(text[i]))
            sawDigit = true;
        ++i;
    }
    if (!sawDigit)
        return std::nullopt;
    float number = text.left(i).toFloat();
    auto unit = text.substring(i).simplifyWhiteSpace(deprecatedIsSpaceOrNewline).convertToASCIILowercase();
    if (unit.isEmpty())
        return number == 0 ? std::optional<float> { 0 } : std::nullopt;
    if (unit == "%"_s)
        return percentageBase * number / 100.0f;
    float factor = 0;
    if (unit == "px"_s)
        factor = 1;
    else if (unit == "pt"_s)
        factor = 96.0f / 72.0f;
    else if (unit == "pc"_s)
        factor = 16;
    else if (unit == "mm"_s)
        factor = 96.0f / 25.4f;
    else if (unit == "cm"_s)
        factor = 96.0f / 2.54f;
    else if (unit == "in"_s)
        factor = 96;
    else if (unit == "q"_s)
        factor = 96.0f / 25.4f / 4.0f;
    else if (unit == "em"_s)
        factor = fontSize;
    else if (unit == "rem"_s)
        factor = rootFontSize;
    else if (unit == "ex"_s || unit == "ch"_s)
        factor = fontSize * 0.5f;
    else if (unit == "vw"_s)
        factor = pageWidth / 100.0f;
    else if (unit == "vh"_s)
        factor = pageHeight / 100.0f;
    else if (unit == "vmin"_s)
        factor = std::min(pageWidth, pageHeight) / 100.0f;
    else if (unit == "vmax"_s)
        factor = std::max(pageWidth, pageHeight) / 100.0f;
    else
        return std::nullopt;
    return number * factor;
}

static float marginFontSize(const String& value, float parentFontSize, float rootFontSize,
    float pageWidth, float pageHeight)
{
    auto text = value.simplifyWhiteSpace(deprecatedIsSpaceOrNewline).convertToASCIILowercase();
    if (text.isEmpty())
        return 0;
    static constexpr std::pair<ASCIILiteral, float> keywordSizes[] = {
        { "xx-small"_s, 9 }, { "x-small"_s, 10 }, { "small"_s, 13 }, { "medium"_s, 16 },
        { "large"_s, 18 }, { "x-large"_s, 24 }, { "xx-large"_s, 32 }, { "xxx-large"_s, 48 },
    };
    for (auto& [keyword, size] : keywordSizes) {
        if (text == keyword)
            return size;
    }
    if (text == "smaller"_s)
        return parentFontSize * 0.8f;
    if (text == "larger"_s)
        return parentFontSize * 1.2f;
    if (auto length = marginLengthValue(text, parentFontSize, rootFontSize, pageWidth, pageHeight, parentFontSize))
        return *length;
    return 0;
}

static Color marginColorValue(const String& value, const Document& document)
{
    if (value.isEmpty())
        return { };
    return CSSPropertyParserHelpers::parseColorRawSimple(value, CSSParserContext { document });
}

static Vector<FontFamily> parseFontFamilies(const String& text)
{
    auto properties = MutableStyleProperties::create();
    if (text.isEmpty() || !properties->setProperty(CSSPropertyFontFamily, text))
        return { };
    Vector<FontFamily> families;
    auto append = [&](const CSSValue& value) {
        if (auto* name = dynamicDowncast<CSSFontFamilyNameValue>(value))
            families.append({ name->fontFamilyName().value, FontFamilyKind::Specified });
        else if (auto* keyword = dynamicDowncast<CSSKeywordValue>(value)) {
            if (auto& family = CSSPropertyParserHelpers::genericFontFamily(keyword->valueID()); !family.isNull())
                families.append({ family, FontFamilyKind::Generic });
        }
    };
    if (RefPtr value = properties->getPropertyCSSValue(CSSPropertyFontFamily)) {
        if (auto* list = dynamicDowncast<CSSValueList>(*value)) {
            for (auto& item : *list)
                append(item);
        } else
            append(*value);
    }
    return families;
}

// Expand the `font` shorthand into the longhands the margin painter uses.
static Vector<std::pair<CSSPropertyID, String>> expandFontShorthand(const String& value, const Document&)
{
    Vector<std::pair<CSSPropertyID, String>> longhands;
    auto text = value.simplifyWhiteSpace(deprecatedIsSpaceOrNewline);
    if (text.isEmpty())
        return longhands;

    auto isFontSize = [](const String& lower) {
        static constexpr ASCIILiteral keywords[] = {
            "xx-small"_s, "x-small"_s, "small"_s, "medium"_s, "large"_s, "x-large"_s,
            "xx-large"_s, "xxx-large"_s, "smaller"_s, "larger"_s
        };
        for (auto keyword : keywords) {
            if (lower == keyword)
                return true;
        }
        if (lower.isEmpty() || !(isASCIIDigit(lower[0]) || lower[0] == '.'))
            return false;
        return lower.endsWith("px"_s) || lower.endsWith("pt"_s) || lower.endsWith("pc"_s)
            || lower.endsWith("mm"_s) || lower.endsWith("cm"_s) || lower.endsWith("in"_s)
            || lower.endsWith("q"_s) || lower.endsWith("em"_s) || lower.endsWith("rem"_s)
            || lower.endsWith("ex"_s) || lower.endsWith("ch"_s) || lower.endsWith("vw"_s)
            || lower.endsWith("vh"_s) || lower.endsWith("vmin"_s) || lower.endsWith("vmax"_s)
            || lower.endsWith("%"_s);
    };
    auto isWeightNumber = [](const String& lower) {
        return lower.length() == 3 && isASCIIDigit(lower[0]) && isASCIIDigit(lower[1]) && isASCIIDigit(lower[2]);
    };

    String fontStyle, fontWeight, fontSize;
    unsigned i = 0;
    while (i < text.length()) {
        while (i < text.length() && isASCIIWhitespace(text[i]))
            ++i;
        unsigned start = i;
        while (i < text.length() && !isASCIIWhitespace(text[i]) && text[i] != '/')
            ++i;
        if (start == i)
            break;
        auto token = text.substring(start, i - start);
        auto lower = token.convertToASCIILowercase();
        if (isFontSize(lower)) {
            fontSize = token;
            break;
        }
        if (lower == "italic"_s || lower == "oblique"_s)
            fontStyle = lower;
        else if (lower == "bold"_s || lower == "bolder"_s || lower == "lighter"_s || isWeightNumber(lower))
            fontWeight = lower;
        else if (lower == "normal"_s || lower == "small-caps"_s || lower == "ultra-condensed"_s
            || lower == "extra-condensed"_s || lower == "condensed"_s || lower == "semi-condensed"_s
            || lower == "semi-expanded"_s || lower == "expanded"_s || lower == "extra-expanded"_s
            || lower == "ultra-expanded"_s) {
            // font-variant/stretch or the default weight; not painted.
        } else
            return { };
    }
    if (fontSize.isEmpty())
        return { };

    if (i < text.length() && text[i] == '/') {
        ++i;
        while (i < text.length() && isASCIIWhitespace(text[i]))
            ++i;
        while (i < text.length() && !isASCIIWhitespace(text[i]))
            ++i;
    }
    while (i < text.length() && isASCIIWhitespace(text[i]))
        ++i;
    auto family = text.substring(i);

    longhands.append(std::pair<CSSPropertyID, String> { CSSPropertyFontSize, fontSize });
    if (!family.isEmpty())
        longhands.append(std::pair<CSSPropertyID, String> { CSSPropertyFontFamily, family });
    if (!fontStyle.isEmpty())
        longhands.append(std::pair<CSSPropertyID, String> { CSSPropertyFontStyle, fontStyle });
    if (!fontWeight.isEmpty())
        longhands.append(std::pair<CSSPropertyID, String> { CSSPropertyFontWeight, fontWeight });
    return longhands;
}

} // namespace

// Plan 012: include width/min/max overrides declared on margin rules that use
// `content: element(name)` as per-box layout candidates.
static void addRunningWidthCandidates(Document& document, float pageWidth, float pageHeight, Vector<float>& widths)
{
    float rootFontSize = 16.0f;
    if (auto* documentElement = document.documentElement()) {
        if (auto* style = documentElement->renderStyle())
            rootFontSize = style->fontCascade().size();
    }
    auto add = [&](float value) {
        if (value <= 0)
            return;
        for (float existing : widths) {
            if (std::abs(existing - value) < 0.5f)
                return;
        }
        widths.append(value);
    };
    auto scan = [&](Style::RuleSet* rules) {
        if (!rules)
            return;
        for (auto& pageRule : rules->pageRules()) {
            for (auto& child : pageRule->childRules()) {
                auto* margin = dynamicDowncast<StyleRuleMargin>(child.ptr());
                if (!margin)
                    continue;
                String content = margin->properties().getPropertyValue(CSSPropertyContent);
                if (!content.contains("element("_s))
                    continue;
                auto addLength = [&](CSSPropertyID property, float base) {
                    if (auto value = marginLengthValue(margin->properties().getPropertyValue(property),
                            12.0f, rootFontSize, pageWidth, pageHeight, base))
                        add(*value);
                };
                addLength(CSSPropertyWidth, pageWidth);
                addLength(CSSPropertyMinWidth, pageWidth);
                addLength(CSSPropertyMaxWidth, pageWidth);
            }
        }
    };
    const auto& ruleSets = document.styleScope().resolver().ruleSets();
    scan(&ruleSets.authorStyle());
    scan(ruleSets.userStyle());
}


const HashMap<String, unsigned>& PrintContext::targetPages() const
{
    if (!m_targetPagesComputed)
        computeTargetPages();
    return m_targetPages;
}

void PrintContext::computeTargetPages() const
{
    m_targetPagesComputed = true;
    RefPtr frame = this->frame();
    if (!frame)
        return;
    RefPtr document = frame->document();
    if (!document)
        return;
    auto* renderView = document->renderView();
    if (!renderView)
        return;

    std::function<void(RenderObject&)> walk = [&](RenderObject& object) {
        if (auto* renderElement = dynamicDowncast<RenderElement>(object)) {
            if (auto* element = renderElement->element()) {
                auto id = element->getIdAttribute();
                if (!id.isEmpty() && !m_targetPages.contains(String(id))) {
                    int top = renderElement->absoluteBoundingBoxRect().y();
                    unsigned page = 1;
                    for (size_t p = 0; p < pageRects().size(); ++p) {
                        if (pageRects()[p].y() <= top)
                            page = p + 1;
                        else
                            break;
                    }
                    m_targetPages.set(String(id), page);
                }
            }
        }
        for (auto* child = object.firstChildSlow(); child; child = child->nextSibling())
            walk(*child);
    };
    walk(*renderView);
}

static bool isFootnoteStyle(const Style::ComputedStyle& style)
{
    auto& stringSet = style.stringSet();
    if (stringSet.isNone())
        return false;
    for (auto& entry : stringSet.values()) {
        if (entry.name == AtomString("wpfootnote"_s))
            return true;
    }
    return false;
}

int PrintContext::measuredContentInkEnd(RenderView& view) const
{
    // Bound the pagination solver by ink, not by block-box bottoms. A
    // page-height wrapper (html/body and a height:100% content div) stretches
    // its box to the page edge but has no ink at that edge; treating the box
    // bottom as content emits a blank trailing page. Only text line boxes and
    // replaced content count as ink: backgrounds and borders deliberately do
    // not, and there is no block-box fallback because it would re-include the
    // wrapper.
    const int viewportBottom = view.documentRect().y();
    int measured = std::numeric_limits<int>::min();
    bool found = false;
    auto consider = [&](int bottom) {
        measured = std::max(measured, bottom);
        found = true;
    };

    std::function<void(RenderObject&)> walk = [&](RenderObject& object) {
        if (is<RenderView>(object)) {
            // The root itself spans the page; inspect its descendants only.
        } else if (auto* renderElement = dynamicDowncast<RenderElement>(object)) {
            if (isFootnoteStyle(renderElement->style())) {
                // The note body is hidden/excluded from the document flow, but
                // its call sits on a reference line. If the call is the only
                // content on the final line, that line is still ink: include
                // the reference line-height (not the note body, which is out of
                // flow) so the call stays on its page.
                auto rect = renderElement->absoluteBoundingBoxRect();
                if (!rect.isEmpty())
                    consider(static_cast<int>(ceilf(rect.y() + renderElement->style().computedLineHeight())));
                else {
                    // An out-of-flow note with no inline anchor (the call is
                    // the only content on its line) has an empty box. Use the
                    // containing block's last line so a call-only final line is
                    // still ink and stays on its page.
                    for (auto* ancestor = renderElement->parent(); ancestor; ancestor = ancestor->parent()) {
                        auto* flow = dynamicDowncast<RenderBlockFlow>(ancestor);
                        if (!flow)
                            continue;
                        if (auto* lineLayout = flow->inlineLayout()) {
                            if (auto* content = lineLayout->inlineContent()) {
                                const auto& lines = content->displayContent().lines;
                                if (!lines.isEmpty()) {
                                    auto origin = flow->localToAbsolute(FloatPoint(flow->contentBoxRect().x(), flow->contentBoxRect().y()));
                                    consider(static_cast<int>(ceilf(origin.y() + lines.last().lineBoxBottom())));
                                }
                            }
                        }
                        break;
                    }
                }
                return;
            }
        }
        // Hidden content (visibility:hidden) occupies a box but paints nothing;
        // it must not extend the measured ink bound.
        if (object.style().visibility() != Visibility::Visible)
            return;

        // Exact print-layout text positions: the inline display boxes carry
        // line rects. Reuse the conversion used by the positioned-run walk in
        // marginBoxesForPage.
        if (auto* flow = dynamicDowncast<RenderBlockFlow>(object)) {
            if (auto* lineLayout = flow->inlineLayout()) {
                if (auto* content = lineLayout->inlineContent()) {
                    auto contentOrigin = flow->localToAbsolute(FloatPoint(flow->contentBoxRect().x(), flow->contentBoxRect().y()));
                    for (auto& displayBox : content->displayContent().boxes) {
                        if (!displayBox.isText() || !displayBox.text().length())
                            continue;
                        auto rect = displayBox.visualRectIgnoringBlockDirection();
                        consider(static_cast<int>(ceilf(contentOrigin.y() + rect.maxY())));
                    }
                }
            }
        }

        // Legacy inline layout and plain text renderers: the renderer's own
        // box is the text ink. Replaced content (images, canvas, SVG, video)
        // is ink too, so measure the base class rather than RenderImage only.
        if (dynamicDowncast<RenderText>(object) || dynamicDowncast<RenderReplaced>(object)) {
            auto rect = object.absoluteBoundingBoxRect();
            if (!rect.isEmpty())
                consider(rect.maxY());
        }

        for (auto* child = object.firstChildSlow(); child; child = child->nextSibling())
            walk(*child);
    };
    walk(view);

    // No text or image content: a one-page document. documentRect().y() is the
    // block-direction start for the horizontal solver that calls this.
    if (!found)
        return viewportBottom;
    return measured;
}

// Plan 013: a run's shaping direction follows its *text*, not the inherited
// `direction`. Latin inside an RTL note must stay left-to-right, or its glyphs
// are drawn reversed.
// Plan 013 (Unicode bidi P2/P3): a note's base direction is the first strong
// character of its text, falling back to the CSS `direction` when it has none.
// Without this, a note starting with a Latin word inside an RTL paragraph is
// laid out from the right, which is not what bidi dictates.
static std::optional<bool> firstStrongIsRtl(const String& text)
{
    for (unsigned i = 0; i < text.length(); ++i) {
        UChar c = text[i];
        if ((c >= 0x0590 && c <= 0x08FF) || (c >= 0xFB1D && c <= 0xFDFF) || (c >= 0xFE70 && c <= 0xFEFF))
            return true;
        if ((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= 0x00C0 && c <= 0x024F))
            return false;
    }
    return std::nullopt;
}

static bool textIsRtl(const String& text)
{
    for (unsigned i = 0; i < text.length(); ++i) {
        UChar c = text[i];
        if ((c >= 0x0590 && c <= 0x08FF)      // Hebrew, Arabic, Syriac, Thaana, NKo, Samaritan
            || (c >= 0xFB1D && c <= 0xFDFF)   // Hebrew/Arabic presentation forms A
            || (c >= 0xFE70 && c <= 0xFEFF))  // Arabic presentation forms B
            return true;
    }
    return false;
}

static Vector<FontFamily> fontFamilies(const FontCascadeDescription& description)
{
    return Vector<FontFamily>(description.familyCount(), [&](size_t i) {
        return description.familyAt(i);
    });
}

static void collectRunningTextRuns(Node& node, const Style::ComputedStyle& style, Vector<PrintContext::RunningTextRun>& runs)
{
    if (auto* text = dynamicDowncast<Text>(node)) {
        auto value = text->data().simplifyWhiteSpace(deprecatedIsSpaceOrNewline);
        if (value.isEmpty())
            return;
        // Plan 013: segment a mixed text node by script so each run carries the
        // direction of its own characters. A single flag for the whole node
        // reverses Latin words inside an Arabic note.
        auto makeRun = [&](const String& segment) {
            PrintContext::RunningTextRun run;
            run.text = segment;
            run.rtl = textIsRtl(segment);
            run.fontSize = style.fontCascade().size();
            run.fontWeight = static_cast<float>(style.fontDescription().weight());
            run.fontFamilies = fontFamilies(style.fontDescription());
            if (auto slope = style.fontDescription().fontStyleSlope(); slope && *slope)
                run.fontStyle = "italic"_s;
            run.color = style.color();
            return run;
        };
        unsigned start = 0;
        bool currentRtl = textIsRtl(value.substring(0, 1));
        for (unsigned i = 1; i <= value.length(); ++i) {
            bool boundary = i == value.length();
            if (!boundary) {
                UChar c = value[i];
                bool isSpace = c == ' ' || c == '\t' || c == '\n';
                if (isSpace)
                    continue; // spaces stay with the preceding segment
                bool rtl = textIsRtl(value.substring(i, 1));
                if (rtl != currentRtl) {
                    boundary = true;
                    currentRtl = rtl;
                }
            }
            if (boundary) {
                runs.append(makeRun(value.substring(start, i - start)));
                start = i;
            }
        }
        return;
    }
    for (auto* child = node.firstChild(); child; child = child->nextSibling()) {
        const Style::ComputedStyle* childStyle = &style;
        bool handledImage = false;
        bool handledLineBreak = false;
        if (auto* element = dynamicDowncast<Element>(*child)) {
            if (auto* renderStyle = element->renderStyle())
                childStyle = renderStyle;
            if (element->hasTagName(HTMLNames::brTag)) {
                PrintContext::RunningTextRun lineBreak;
                lineBreak.lineBreak = true;
                lineBreak.rtl = false;
                lineBreak.fontSize = childStyle->fontCascade().size();
                lineBreak.fontWeight = static_cast<float>(childStyle->fontDescription().weight());
                lineBreak.fontFamilies = fontFamilies(childStyle->fontDescription());
                lineBreak.color = childStyle->color();
                runs.append(WTF::move(lineBreak));
                handledLineBreak = true;
            }
            if (!handledLineBreak) if (auto* renderImage = dynamicDowncast<RenderImage>(element->renderer())) {
                if (auto* cachedImage = renderImage->cachedImage()) {
                    if (auto* image = cachedImage->image()) {
                        auto rect = renderImage->replacedContentRect();
                        PrintContext::RunningTextRun run;
                        run.image = image;
                        run.imageWidth = rect.width();
                        run.imageHeight = rect.height();
                        runs.append(WTF::move(run));
                        handledImage = true;
                    }
                }
            }
            // A block boundary is a forced break for reflow, but only after
            // some content; the root's first block starts the flow.
            if (!handledLineBreak && !handledImage && element->renderer()
                && element->renderer()->isRenderBlock()
                && !runs.isEmpty() && !runs.last().lineBreak) {
                PrintContext::RunningTextRun lineBreak;
                lineBreak.lineBreak = true;
                lineBreak.fontSize = childStyle->fontCascade().size();
                lineBreak.fontWeight = static_cast<float>(childStyle->fontDescription().weight());
                lineBreak.fontFamilies = fontFamilies(childStyle->fontDescription());
                lineBreak.color = childStyle->color();
                runs.append(WTF::move(lineBreak));
            }
        }
        auto before = runs.size();
        if (!handledImage && !handledLineBreak)
            collectRunningTextRuns(*child, *childStyle, runs);
        if (runs.size() > before && child->isElementNode() && !handledLineBreak) {
            PrintContext::RunningTextRun space;
            space.text = " "_s;
            space.fontSize = childStyle->fontCascade().size();
            space.fontWeight = static_cast<float>(childStyle->fontDescription().weight());
            space.fontFamilies = fontFamilies(childStyle->fontDescription());
            space.color = childStyle->color();
            runs.append(WTF::move(space));
        }
    }
}

static String elementTextForStringSet(Element& element)
{
    // textContent() joins block children without separators and innerText()
    // is empty for hidden/out-of-flow running boxes; walk the DOM instead.
    StringBuilder out;
    std::function<void(const Node&)> visit = [&](const Node& node) {
        if (auto* text = dynamicDowncast<Text>(node)) {
            out.append(text->data());
            return;
        }
        for (auto* child = node.firstChild(); child; child = child->nextSibling()) {
            visit(*child);
            if (child->isElementNode())
                out.append(' ');
        }
    };
    visit(element);
    return out.toString().simplifyWhiteSpace(deprecatedIsSpaceOrNewline);
}

Vector<PrintContext::Footnote> PrintContext::footnotesForPage(int pageIndex) const
{
    if (!m_footnotesComputed)
        computeFootnotes();
    Vector<Footnote> result;
    if (m_footnotePartsValid) {
        for (auto& entry : m_footnoteParts) {
            if (static_cast<int>(entry.first) == pageIndex + 1)
                result.append(entry.second);
        }
        return result;
    }
    for (auto& entry : m_footnotes) {
        if (static_cast<int>(entry.first) == pageIndex + 1)
            result.append(entry.second);
    }
    return result;
}

static String footnoteContentText(const Style::Content& content, unsigned number, const String& fallback)
{
    auto* data = content.tryData();
    if (!data)
        return fallback;
    StringBuilder out;
    for (auto& item : data->visible) {
        if (auto* text = std::get_if<Style::Content::Text>(&item))
            out.append(text->text.value);
        else if (auto* counter = std::get_if<Style::Content::Counter>(&item)) {
            if (counter->identifier.value == "footnote"_s)
                out.append(String::number(number));
            if (!counter->separator.value.isEmpty())
                out.append(counter->separator.value);
        }
    }
    return out.isEmpty() ? fallback : out.toString();
}

static void applyFootnotePseudo(Element& element, PseudoElementType type, PrintContext::MarginBox& box,
    unsigned number, const String& fallbackText)
{
    auto* style = element.computedStyle(Style::PseudoElementIdentifier { type });
    if (!style) {
        box.text = fallbackText;
        return;
    }
    box.text = footnoteContentText(style->content(), number, fallbackText);
    box.fontSize = style->fontCascade().size();
    box.color = style->color();
    box.fontFamilies = fontFamilies(style->fontDescription());
    box.fontWeight = static_cast<float>(style->fontDescription().weight());
    if (auto slope = style->fontDescription().fontStyleSlope(); slope && *slope)
        box.fontStyle = "italic"_s;
}

// ZWebKit: the document's fonts for text that is painted outside the render tree.
// It leaves out faces that are not loaded: WebKit paints nothing in those until
// they load, and a page is printed once. A face that was left out stays out for the
// whole print, so that text is painted in the font it was measured in.
class PrintFontSelector final : public FontSelector {
public:
    static Ref<PrintFontSelector> create(FontSelector& selector) { return adoptRef(*new PrintFontSelector(selector)); }

private:
    explicit PrintFontSelector(FontSelector& selector)
        : m_selector(selector)
    {
        // CSSFontSelector counts up from 1; the two must not share an id in the font cache.
        static unsigned lastId = 0x80000000;
        m_uniqueId = ++lastId;
    }

    FontRanges fontRangesForFamily(const FontDescription& description, const FontFamily& family) final
    {
        auto ranges = m_selector->fontRangesForFamily(description, family);
        FontRanges loaded;
        for (unsigned i = 0; i < ranges.size(); ++i) {
            auto& range = ranges.rangeAt(i);
            auto key = makeString(family.name, ' ', static_cast<float>(description.weight()), ' ', !!description.fontStyleSlope(), ' ', static_cast<unsigned>(range.from()), '-', static_cast<unsigned>(range.to()));
            RefPtr font = range.font(ExternalResourceDownloadPolicy::Forbid);
            if (font && font->isInterstitial())
                m_notLoaded.add(key);
            if (font && !m_notLoaded.contains(key))
                loaded.appendRange(FontRanges::Range { range });
        }
        return { WTF::move(loaded), ranges.isGenericFontFamily() ? IsGenericFontFamily::Yes : IsGenericFontFamily::No };
    }

    RefPtr<Font> fallbackFontAt(const FontDescription& description, size_t index) final { return m_selector->fallbackFontAt(description, index); }
    size_t fallbackFontCount() final { return m_selector->fallbackFontCount(); }
    void opportunisticallyStartFontDataURLLoading(const FontCascadeDescription&, const AtomString&) final { }
    void registerForInvalidationCallbacks(FontSelectorClient&) final { }
    void unregisterForInvalidationCallbacks(FontSelectorClient&) final { }
    unsigned uniqueId() const final { return m_uniqueId; }
    unsigned version() const final { return 0; }
    bool isSimpleFontSelectorForDescription() const final { return false; }

    const Ref<FontSelector> m_selector;
    HashSet<String> m_notLoaded;
    unsigned m_uniqueId;
};

FontCascade PrintContext::textFont(float size, const Vector<FontFamily>& families, float weight, const String& style) const
{
    FontCascadeDescription description;
    if (families.isEmpty())
        description.setOneFamily(AtomString("Helvetica"_s));
    else
        description.setFamilies(families);
    if (weight > 0)
        description.setWeight(FontSelectionValue(weight));
    if (style.startsWithIgnoringASCIICase("italic"_s) || style.startsWithIgnoringASCIICase("oblique"_s))
        description.setIsItalic(true);
    description.setSpecifiedSize(size);
    description.setComputedSize(size);
    if (!m_textFontSelector && frame() && frame()->document())
        m_textFontSelector = PrintFontSelector::create(protect(frame()->document())->fontSelector());
    FontCascade font(WTF::move(description));
    font.update(RefPtr { m_textFontSelector });
    return font;
}

static String footnoteLineText(const Vector<PrintContext::RunningTextRun>& line)
{
    StringBuilder builder;
    for (auto& run : line)
        builder.append(run.text);
    return builder.toString();
}

void PrintContext::measureFootnoteLines(Footnote& footnote, float contentWidthCssPx) const
{
    // Marker font in CSS/layout px. The same values drive the painter, so
    // reservation and paint cannot disagree about wrapping or line count.
    float cssSize = footnote.marker.fontSize > 0 ? footnote.marker.fontSize : 12.0f;
    auto runFont = [&](const RunningTextRun& run) {
        return textFont(run.fontSize > 0 ? run.fontSize : cssSize, run.fontFamilies, run.fontWeight, run.fontStyle);
    };
    FontCascade font = textFont(cssSize, footnote.marker.fontFamilies, footnote.marker.fontWeight, footnote.marker.fontStyle);

    footnote.paintFontSize = cssSize;
    footnote.lineSpacing = font.metricsOfPrimaryFont().lineSpacing();
    footnote.lines.clear();

    // Tokenize the styled source runs into words: the reservation solver and
    // the painter must share one line model, and that model has to carry the
    // inline style or the note would be painted in a single font.
    Vector<RunningTextRun> tokens;
    if (footnote.runs.isEmpty()) {
        // Compatibility path (pseudo-only or unsupported shape): one plain run.
        RunningTextRun plain;
        plain.text = makeString(footnote.marker.text, footnote.text);
        plain.fontSize = cssSize;
        plain.fontFamilies = footnote.marker.fontFamilies;
        plain.fontWeight = footnote.marker.fontWeight;
        plain.fontStyle = footnote.marker.fontStyle;
        plain.color = footnote.marker.color;
        tokens.append(WTF::move(plain));
    } else {
        for (auto& run : footnote.runs) {
            if (run.lineBreak) {
                RunningTextRun forcedBreak;
                forcedBreak.lineBreak = true;
                tokens.append(WTF::move(forcedBreak));
                continue;
            }
            if (run.image) {
                // Plan 013 P2c: an image is an atom in the wrap. It is sized
                // against the line box at wrap time so the reservation (fixed
                // lineSpacing) cannot disagree with the painted height.
                RunningTextRun imageToken = run;
                imageToken.lineBreak = false;
                tokens.append(WTF::move(imageToken));
                continue;
            }
            String value = run.text;
            unsigned start = 0;
            for (unsigned i = 0; i <= value.length(); ++i) {
                if (i == value.length() || isASCIIWhitespace(value[i])) {
                    if (i > start) {
                        RunningTextRun word = run;
                        word.text = value.substring(start, i - start);
                        word.lineBreak = false;
                        word.image = nullptr;
                        tokens.append(WTF::move(word));
                    }
                    start = i + 1;
                }
            }
        }
    }

    const float wrapWidth = std::max(1.0f, contentWidthCssPx);
    Vector<RunningTextRun> line;
    float currentWidth = 0;
    auto flush = [&] {
        if (!line.isEmpty())
            footnote.lines.append(line);
        line.clear();
        currentWidth = 0;
    };
    for (auto& token : tokens) {
        if (token.lineBreak) {
            flush();
            continue;
        }
        if (token.image) {
            float maxHeight = std::max(1.0f, footnote.lineSpacing);
            if (token.imageHeight > maxHeight) {
                float scale = maxHeight / token.imageHeight;
                token.imageWidth *= scale;
                token.imageHeight = maxHeight;
            }
            float imageWidth = token.imageWidth;
            float spaceWidth = runFont(token).width(TextRun(String { " "_s }));
            if (line.isEmpty()) {
                token.width = imageWidth;
                currentWidth = imageWidth;
                line.append(token);
            } else if (currentWidth + spaceWidth + imageWidth <= wrapWidth) {
                token.width = spaceWidth + imageWidth;
                currentWidth += spaceWidth + imageWidth;
                line.append(token);
            } else {
                flush();
                token.width = imageWidth;
                currentWidth = imageWidth;
                line.append(token);
            }
            continue;
        }
        FontCascade wordFont = runFont(token);
        float wordWidth = wordFont.width(TextRun(token.text));
        float spaceWidth = wordFont.width(TextRun(String { " "_s }));
        if (line.isEmpty()) {
            token.width = wordWidth;
            currentWidth = wordWidth;
            line.append(token);
        } else if (currentWidth + spaceWidth + wordWidth <= wrapWidth) {
            token.text = makeString(' ', token.text);
            token.width = spaceWidth + wordWidth;
            currentWidth += spaceWidth + wordWidth;
            line.append(token);
        } else {
            flush();
            token.width = wordWidth;
            currentWidth = wordWidth;
            line.append(token);
        }
    }
    flush();

    footnote.reservedHeight = footnote.lines.size() * footnote.lineSpacing;
}

void PrintContext::restoreFootnoteCalls()
{
    for (auto& entry : m_footnoteCallRewrites) {
        if (!entry.element)
            continue;
        entry.element->setTextContent(String { entry.bodyText });
        if (entry.hadStyle)
            entry.element->setAttribute(HTMLNames::styleAttr, AtomString(entry.originalStyle));
        else
            entry.element->removeAttribute(HTMLNames::styleAttr);
    }
    m_footnoteCallRewrites.clear();
}

const PrintContext::FootnoteCallRewrite* PrintContext::footnoteCallRewriteFor(const Element* element) const
{
    for (auto& entry : m_footnoteCallRewrites) {
        if (entry.element == element)
            return &entry;
    }
    return nullptr;
}

void PrintContext::rewriteFootnoteCalls()
{
    // Plan 014: before print layout, rewrite each `float: footnote` element to
    // its call marker so the call is real inline content (reserved advance,
    // layout placement, direction). The body text, styled runs and insets are
    // captured first and restored in end(); the painter still paints the body
    // from its measured lines.
    restoreFootnoteCalls();
    RefPtr frame = this->frame();
    if (!frame)
        return;
    RefPtr document = frame->document();
    if (!document)
        return;
    auto* renderView = document->renderView();
    if (!renderView)
        return;

    struct Pending {
        RefPtr<Element> element;
        String callText;
        float callSize { 0 };
        unsigned number { 0 };
        String bodyText;
        String originalStyle;
        bool hadStyle { false };
        float insetLeft { 0 };
        float insetRight { 0 };
        Vector<RunningTextRun> runs;
    };
    Vector<Pending> pending;
    unsigned number = 0;
    std::function<void(RenderObject&)> walk = [&](RenderObject& object) {
        if (auto* renderElement = dynamicDowncast<RenderElement>(object)) {
            const auto& counters = renderElement->style().usedCounterDirectives().map;
            if (auto it = counters.find(AtomString { "footnote"_s }); it != counters.end()) {
                if (it->value.resetValue)
                    number = static_cast<unsigned>(std::max(0, *it->value.resetValue));
            }
            if (isFootnoteStyle(renderElement->style())) {
                if (auto* element = renderElement->element()) {
                    ++number;
                    Pending item;
                    item.element = element;
                    item.number = number;
                    item.bodyText = element->textContent();
                    item.hadStyle = element->hasAttribute(HTMLNames::styleAttr);
                    item.originalStyle = element->getAttribute(HTMLNames::styleAttr);
                    const auto& style = renderElement->style();
                    if (auto inset = style.marginLeft().tryFixed())
                        item.insetLeft = inset->resolveZoom(style.usedZoomForLength());
                    if (auto inset = style.marginRight().tryFixed())
                        item.insetRight = inset->resolveZoom(style.usedZoomForLength());
                    collectRunningTextRuns(*element, style, item.runs);
                    item.callText = String::number(number);
                    if (auto* callStyle = element->computedStyle(Style::PseudoElementIdentifier { PseudoElementType::FootnoteCall })) {
                        item.callText = footnoteContentText(callStyle->content(), number, item.callText);
                        item.callSize = callStyle->fontCascade().size();
                    }
                    // A note with no body is dropped by the solver; giving it
                    // no call text avoids a marker pointing at nothing (a
                    // post-layout hide cannot reach the frozen print layout).
                    if (item.bodyText.simplifyWhiteSpace(isASCIIWhitespace<UChar>).isEmpty())
                        item.callText = String { };
                    pending.append(WTF::move(item));
                }
            }
        }
        for (auto* child = object.firstChildSlow(); child; child = child->nextSibling())
            walk(*child);
    };
    walk(*renderView);

    for (auto& item : pending) {
        StringBuilder style;
        style.append(item.originalStyle);
        if (!item.originalStyle.isEmpty())
            style.append(';');
        // In flow and visible (the call is the only ink); margins are zeroed so
        // the captured insets move the painted body, not the call.
        // `float: none` is essential: `float: footnote` keeps the element out
        // of flow (the parser marks the note that way), so without it the call
        // reserves no advance at all.
        style.append("float:none;position:static;visibility:visible;top:auto;left:auto;right:auto;bottom:auto;margin:0;padding:0;border:0;font-size:"_s);
        style.append(String::number(item.callSize > 0 ? item.callSize : 12.0f));
        style.append("px;line-height:1;white-space:nowrap"_s);
        item.element->setAttribute(HTMLNames::styleAttr, AtomString(style.toString()));
        item.element->setTextContent(String { item.callText });

        FootnoteCallRewrite entry;
        entry.element = item.element;
        entry.bodyText = item.bodyText;
        entry.originalStyle = item.originalStyle;
        entry.hadStyle = item.hadStyle;
        entry.number = item.number;
        entry.insetLeft = item.insetLeft;
        entry.insetRight = item.insetRight;
        entry.runs = WTF::move(item.runs);
        m_footnoteCallRewrites.append(WTF::move(entry));
    }
}

void PrintContext::collectFootnoteData(float contentWidth)
{
    // Called once per page-rect computation, before the solver. Populates the
    // candidate notes and their measured heights; computeFootnotes() later only
    // assigns pages and truncates.
    m_footnotes.clear();
    m_footnoteParts.clear();
    m_footnotePartsValid = false;
    m_footnotesComputed = false;
    m_allFootnotesSupported = true;
    RefPtr frame = this->frame();
    if (!frame)
        return;
    RefPtr document = frame->document();
    if (!document)
        return;
    auto* renderView = document->renderView();
    if (!renderView)
        return;

    unsigned number = 0;
    std::function<void(RenderObject&)> walk = [&](RenderObject& object) {
        if (auto* renderElement = dynamicDowncast<RenderElement>(object)) {
            // Plan 013 P5: `counter-reset: footnote [N]` restarts note numbering
            // for the following notes in document order (default reset = 0, so
            // the next note is 1). `counter-increment` is implied by the note
            // itself and needs no author rule.
            const auto& counters = renderElement->style().usedCounterDirectives().map;
            if (auto it = counters.find(AtomString { "footnote"_s }); it != counters.end()) {
                if (it->value.resetValue)
                    number = static_cast<unsigned>(std::max(0, *it->value.resetValue));
            }
            if (isFootnoteStyle(renderElement->style())) {
                auto* elementPtr = renderElement->element();
                const auto* rewrite = elementPtr ? footnoteCallRewriteFor(elementPtr) : nullptr;
                // Plan 014: numbering happens in the pre-layout rewrite so the
                // call content can be generated; fall back for notes that
                // appeared after it.
                if (rewrite)
                    number = rewrite->number;
                else
                    ++number;
                auto rect = renderElement->absoluteBoundingBoxRect();
                Footnote footnote;
                footnote.number = number;
                footnote.element = elementPtr;
                // Document coordinates until computeFootnotes() assigns a page.
                footnote.callX = rect.x();
                footnote.callY = rect.y();
                footnote.height = rect.height();
                if (auto* element = renderElement->element()) {
                    // The DOM now holds only the generated call, so the captured
                    // body text and runs are the measurement source.
                    footnote.text = rewrite ? rewrite->bodyText : element->textContent();
                    applyFootnotePseudo(*element, PseudoElementType::FootnoteCall, footnote.call, number, String::number(number));
                    applyFootnotePseudo(*element, PseudoElementType::FootnoteMarker, footnote.marker, number,
                        makeString(String::number(number), ". "_s));
                    // Styled runs (plan 013 P2): keep inline bold/italic/colour
                    // instead of flattening the note to textContent(). The
                    // marker comes first so the call number keeps its style.
                    footnote.runs.clear();
                    if (!footnote.marker.text.isEmpty()) {
                        RunningTextRun markerRun;
                        markerRun.text = footnote.marker.text;
                        markerRun.fontSize = footnote.marker.fontSize > 0 ? footnote.marker.fontSize : 12.0f;
                        markerRun.fontWeight = footnote.marker.fontWeight;
                        markerRun.fontStyle = footnote.marker.fontStyle;
                        markerRun.color = footnote.marker.color;
                        markerRun.fontFamilies = footnote.marker.fontFamilies;
                        footnote.runs.append(WTF::move(markerRun));
                    }
                    if (rewrite)
                        footnote.runs.appendVector(rewrite->runs);
                    else
                        collectRunningTextRuns(*element, renderElement->style(), footnote.runs);
                }
                measureFootnoteLines(footnote,
                    std::max(1.0f, contentWidth - footnote.insetLeft - footnote.insetRight));

                auto& style = renderElement->style();
                auto writingMode = style.writingMode();
                auto hasBorder = [](BorderStyle borderStyle, const auto& width) {
                    return borderStyle != BorderStyle::None && borderStyle != BorderStyle::Hidden
                        && !width.isZero();
                };
                // Plan 013 P2b: anchor the call marker at the inline-start
                // edge of the note box; in RTL that is the box's right edge.
                footnote.callWidth = rect.width();
                footnote.callRtl = writingMode.isHorizontal() && writingMode.isInlineFlipped();
                // Base direction from the note's own text (bidi P2/P3); CSS
                // `direction` only decides when the text has no strong character.
                if (auto strongRtl = firstStrongIsRtl(footnote.text))
                    footnote.rtl = *strongRtl;
                else
                    footnote.rtl = writingMode.isHorizontal() && writingMode.isInlineFlipped();
                footnote.policy = style.footnotePolicy();

                // Plan 013 P2b: author left/right insets are supported (they
                // shrink the wrap width and offset the painted lines), so a
                // margin no longer disqualifies the note. Borders/top-bottom
                // margins and non-horizontal writing still fall back.
                const auto& zoomFactor = style.usedZoomForLength();
                if (rewrite) {
                    footnote.insetLeft = rewrite->insetLeft;
                    footnote.insetRight = rewrite->insetRight;
                } else {
                    if (auto inset = style.marginLeft().tryFixed())
                        footnote.insetLeft = inset->resolveZoom(zoomFactor);
                    if (auto inset = style.marginRight().tryFixed())
                        footnote.insetRight = inset->resolveZoom(zoomFactor);
                }
                // Plan 014: position/visibility/left/right and margins are
                // rewritten for print (in-flow call, zeroed box), so they no
                // longer describe author intent; the remaining checks still do.
                if (!style.originalDisplay().isInlineType()
                    || !style.marginTop().isKnownZero()
                    || !style.marginBottom().isKnownZero()
                    || hasBorder(style.borderTopStyle(), style.borderTopWidth())
                    || hasBorder(style.borderRightStyle(), style.borderRightWidth())
                    || hasBorder(style.borderBottomStyle(), style.borderBottomWidth())
                    || hasBorder(style.borderLeftStyle(), style.borderLeftWidth())
                    || !writingMode.isHorizontal())
                    m_allFootnotesSupported = false;

                // Page 0 is a placeholder; computeFootnotes() assigns the page.
                m_footnotes.append({ 0, WTF::move(footnote) });
            }
        }
        for (auto* child = object.firstChildSlow(); child; child = child->nextSibling())
            walk(*child);
    };
    walk(*renderView);
}

bool PrintContext::footnoteReflowSupported() const
{
    // Multi-column is not checked: print forces one column. Tiled documents are
    // rejected by m_oneTilePerPage (captured after slicing, before the solver).
    return m_pageHorizontal && !m_pageBlockFlipped && !m_pageInlineFlipped
        && m_oneTilePerPage && m_allFootnotesSupported;
}

Vector<std::pair<unsigned, PrintContext::Footnote>> PrintContext::allocateFootnoteParts(
    const Vector<IntRect>& pageRects, int pageLogicalHeight, int minimumPageHeight,
    int separatorHeight, Vector<int>& reserved) const
{
    // Split each note's measured line model at page boundaries. The first part
    // stays on the call page; the remainder spills to later pages as
    // continuation parts. The reserved vector feeds the slice solver so a
    // destination page really makes room. `reserved` is 0-based; part pages are
    // 1-based.
    reserved.clear();
    Vector<std::pair<unsigned, Footnote>> parts;
    size_t noteCount = m_footnotes.size();
    if (!noteCount)
        return parts;

    Vector<size_t> totalLines(FillWith { }, noteCount, 0);
    Vector<size_t> allocated(FillWith { }, noteCount, 0);
    Vector<unsigned> partCount(FillWith { }, noteCount, 0);
    Vector<unsigned> callPage(FillWith { }, noteCount, 1);
    for (size_t i = 0; i < noteCount; ++i) {
        totalLines[i] = m_footnotes[i].second.lines.size();
        int top = static_cast<int>(m_footnotes[i].second.callY);
        unsigned page = 1;
        for (size_t p = 0; p < pageRects.size(); ++p) {
            if (pageRects[p].y() <= top)
                page = p + 1;
            else
                break;
        }
        callPage[i] = page;
    }

    const float band = std::max(0.0f, static_cast<float>(pageLogicalHeight - minimumPageHeight - separatorHeight));
    // Bound the pathological note: first part plus at most four continuation
    // parts. On overflow the tail is truncated and logged, never looped
    // forever.
    const unsigned maxParts = 5;
    Vector<unsigned> carry;
    unsigned pageIndex = 0;
    while (true) {
        if (pageIndex >= pageRects.size() && carry.isEmpty())
            break;

        Vector<unsigned> pageNotes = carry;
        carry.clear();
        for (size_t i = 0; i < noteCount; ++i) {
            if (callPage[i] == pageIndex + 1 && totalLines[i] > 0 && allocated[i] == 0)
                pageNotes.append(static_cast<unsigned>(i));
        }

        float used = 0;
        bool any = false;
        for (unsigned index : pageNotes) {
            const auto& canonical = m_footnotes[index].second;
            size_t remaining = totalLines[index] - allocated[index];
            if (!remaining)
                continue;
            if (partCount[index] >= maxParts) {
                RELEASE_LOG(Printing, "ZWebKit footnotes: continuation cap reached for note %u; truncating tail", canonical.number);
                continue;
            }
            float lineHeight = canonical.lineSpacing;
            size_t fits = lineHeight > 0 ? static_cast<size_t>((band - used) / lineHeight) : 0;
            if (!fits && !any && band > 0) {
                // Progress guard for a band narrower than one line: keep one
                // line on this page instead of carrying it forever.
                fits = 1;
            }
            fits = std::min(fits, remaining);
            if (!fits) {
                carry.append(index);
                continue;
            }

            Footnote part = canonical;
            part.part = partCount[index]++;
            part.continued = part.part > 0;
            part.lines.clear();
            for (size_t line = 0; line < fits; ++line)
                part.lines.append(canonical.lines[allocated[index] + line]);
            part.reservedHeight = fits * lineHeight;
            parts.append({ pageIndex + 1, WTF::move(part) });

            allocated[index] += fits;
            used += fits * lineHeight + 2.0f;
            any = true;
            if (allocated[index] < totalLines[index])
                carry.append(index);
        }

        float pageReserved = any
            ? std::min(used + separatorHeight, static_cast<float>(pageLogicalHeight - minimumPageHeight))
            : 0.0f;
        reserved.append(static_cast<int>(ceilf(pageReserved)));
        ++pageIndex;
    }

    return parts;
}

void PrintContext::computeFootnotes() const
{
    m_footnotesComputed = true;
    if (pageRects().isEmpty())
        return;

    if (m_footnotePartsValid) {
        // The solver already split the notes. Make each first part's call
        // coordinates page-local; continuation parts carry no call geometry.
        HashMap<unsigned, unsigned> firstPageByNumber;
        for (auto& entry : m_footnoteParts) {
            auto& part = entry.second;
            unsigned page = entry.first;
            if (!part.continued) {
                firstPageByNumber.set(part.number, page);
                if (page >= 1 && page <= pageRects().size()) {
                    const auto& pageRect = pageRects()[page - 1];
                    part.callX -= pageRect.x();
                    part.callY -= pageRect.y();
                    part.layoutPageWidth = pageRect.width();
                    part.layoutPageHeight = pageRect.height();
                }
            } else {
                part.callX = 0;
                part.callY = 0;
                part.layoutPageWidth = 0;
                part.layoutPageHeight = 0;
            }
        }
        for (auto& entry : m_footnotes) {
            auto it = firstPageByNumber.find(entry.second.number);
            entry.first = it != firstPageByNumber.end() ? it->value : 1;
        }
    } else {
    // Assign pages from the final page rects and make call coordinates
    // page-local. Measurement is already done: do not measure again here.
    for (auto& entry : m_footnotes) {
        auto& footnote = entry.second;
        int top = static_cast<int>(footnote.callY);
        unsigned page = 1;
        for (size_t p = 0; p < pageRects().size(); ++p) {
            if (pageRects()[p].y() <= top)
                page = p + 1;
            else
                break;
        }
        entry.first = page;
        const auto& pageRect = pageRects()[page - 1];
        footnote.callX -= pageRect.x();
        footnote.callY -= pageRect.y();
        footnote.layoutPageWidth = pageRect.width();
        footnote.layoutPageHeight = pageRect.height();
    }

    // The reserved band is the uniform layout page height minus this page's
    // reduced slice. Only the supported path truncates; the margin fallback
    // keeps the measured lines untouched.
    HashMap<unsigned, float> remainingByPage;
    for (auto& entry : m_footnotes) {
        auto& footnote = entry.second;
        unsigned page = entry.first;
        const auto& pageRect = pageRects()[page - 1];
        float reserved = m_basePageHeight > 0
            ? std::max(0.0f, m_basePageHeight - pageRect.height()) : 0.0f;
        float baseSize = footnote.marker.fontSize > 0 ? footnote.marker.fontSize : 12.0f;

        if (m_footnoteReflowFallback || reserved <= 0) {
            footnote.paintFontSize = baseSize;
            footnote.reservedHeight = footnote.lines.size() * footnote.lineSpacing;
            continue;
        }

        auto it = remainingByPage.find(page);
        float remaining = it == remainingByPage.end() ? reserved : it->value;
        float height = footnote.lines.size() * footnote.lineSpacing;
        float scale = 1.0f;
        if (height > remaining) {
            scale = remaining > 0 ? std::max(0.5f, remaining / height) : 0.5f;
            footnote.lineSpacing *= scale;
            height = footnote.lines.size() * footnote.lineSpacing;
            if (height > remaining) {
                size_t fits = footnote.lineSpacing > 0
                    ? static_cast<size_t>(remaining / footnote.lineSpacing) : 0;
                if (fits < footnote.lines.size())
                    footnote.lines.shrink(fits);
                if (footnote.lines.isEmpty()) {
                    footnote.dropped = true;
                    // Plan 014: the call is generated content now, so a dropped
                    // note must hide its element or it would leave a call
                    // pointing at nothing.
                    if (footnote.element)
                        footnote.element->setAttribute(HTMLNames::styleAttr,
                            AtomString(makeString(footnote.element->getAttribute(HTMLNames::styleAttr),
                                ";visibility:hidden"_s)));
                }
                height = footnote.lines.size() * footnote.lineSpacing;
            }
            RELEASE_LOG(Printing, "ZWebKit footnote %u shrunk to %.0f%% (%zu lines)", footnote.number, scale * 100.0f, footnote.lines.size());
        }
        if (footnote.lines.isEmpty())
            RELEASE_LOG(Printing, "ZWebKit footnote %u skipped: no line fits the reserved band", footnote.number);

        footnote.paintFontSize = baseSize * scale;
        footnote.reservedHeight = height;
        remainingByPage.set(page, remaining - height);
    }
    }

    // Debug dump for tests/inspection: `page reserved lineSpacing lines text`.
    // Truncate once per print job, then append one record per page with notes.
    // Operator-controlled debug sink, equivalent to ZWEBKIT_TARGET_PAGES_FILE:
    // test-only, read from the process environment, and must never be exposed
    // to or influenced by untrusted document input.
    // Plan 014: a note that ends up with no painted lines must not leave its
    // generated call behind. `visibility: hidden` removes the ink without
    // changing the (already computed) layout.
    auto hideCall = [](const Footnote& footnote) {
        if (!footnote.element)
            return;
        if (!footnote.dropped && !footnote.lines.isEmpty())
            return;
        footnote.element->setAttribute(HTMLNames::styleAttr,
            AtomString(makeString(footnote.element->getAttribute(HTMLNames::styleAttr),
                ";visibility:hidden"_s)));
    };
    for (auto& entry : m_footnotes)
        hideCall(entry.second);
    for (auto& entry : m_footnoteParts)
        hideCall(entry.second);

    if (const char* dumpPath = getenv("ZWEBKIT_FOOTNOTE_DUMP")) {
        if (FILE* file = fopen(dumpPath, "w")) {
            // Metadata records start with `meta <key> <value>`; read_dump()
            // skips them when building the per-page records.
            if (m_nonconverged)
                fprintf(file, "meta nonconverged 1\n");
            for (auto& entry : m_footnotes) {
                auto& note = entry.second;
                fprintf(file, "meta call%u_x %.2f\n", note.number, note.callX);
                fprintf(file, "meta call%u_w %.2f\n", note.number, note.callWidth);
                fprintf(file, "meta call%u_rtl %d\n", note.number, note.callRtl ? 1 : 0);
                fprintf(file, "meta call%u_policy %d\n", note.number, static_cast<int>(note.policy));
                fprintf(file, "meta note%u_rtl %d\n", note.number, note.rtl ? 1 : 0);
            }
            fprintf(file, "meta points_per_layout_unit %.4f\n", m_pointsPerLayoutUnit);
            for (size_t pageIndex = 0; pageIndex < pageRects().size(); ++pageIndex) {
                unsigned page = pageIndex + 1;
                size_t lineCount = 0;
                float lineSpacing = 0;
                StringBuilder text;
                for (auto& entry : m_footnotes) {
                    if (entry.first != page)
                        continue;
                    auto& footnote = entry.second;
                    lineCount += footnote.lines.size();
                    if (!lineSpacing)
                        lineSpacing = footnote.lineSpacing;
                    for (auto& line : footnote.lines) {
                        if (!text.isEmpty())
                            text.append(' ');
                        text.append(footnoteLineText(line));
                    }
                }
                if (!lineCount)
                    continue;
                float reserved = m_basePageHeight > 0
                    ? std::max(0.0f, m_basePageHeight - pageRects()[pageIndex].height()) : 0.0f;
                fprintf(file, "%u %.2f %.2f %zu %s\n", page, reserved, lineSpacing,
                    lineCount, text.toString().utf8().data());
            }
            fclose(file);
        }
    }
}

WritingMode PrintContext::pageWritingMode() const
{
    if (RefPtr frame = this->frame()) {
        if (auto* view = frame->document()->renderView())
            return view->writingMode();
    }
    return { };
}

Vector<PrintContext::MarginBox> PrintContext::marginBoxesForPage(int pageIndex, size_t totalPages) const
{
    Vector<MarginBox> boxes;
    RefPtr frame = this->frame();
    if (!frame)
        return boxes;
    RefPtr document = frame->document();
    if (!document)
        return boxes;
    RefPtr documentElement = document->documentElement();
    if (!documentElement || !documentElement->renderStyle())
        return boxes;

    // Collect `string-set` entries (name, document top, value) once per print
    // job; resolving per-page values from the cache avoids re-walking the whole
    // render tree for every page.
    if (!m_runningStringsComputed) {
        m_runningStringsComputed = true;
        if (auto* renderView = document->renderView()) {
            std::function<void(RenderObject&)> walk = [&](RenderObject& object) {
                if (auto* renderElement = dynamicDowncast<RenderElement>(object)) {
                    auto& style = renderElement->style();
                    if (!style.stringSet().isNone()) {
                        String content;
                        bool contentResolved = false;
                        for (auto& entry : style.stringSet().values()) {
                            String value = entry.literal;
                            if (entry.usesContent) {
                                if (!contentResolved) {
                                    // innerText preserves block boundaries; the
                                    // margin painter is single-line, so collapse
                                    // the whitespace.
                                    if (auto* element = renderElement->element())
                                        content = elementTextForStringSet(*element);
                                    contentResolved = true;
                                }
                                value = content;
                            }
                            if (entry.usesContent && !m_runningStringRuns.contains(entry.name)) {
                                Vector<RunningTextRun> runs;
                                if (auto* element = renderElement->element()) {
                                    if (auto* renderStyle = element->renderStyle())
                                        collectRunningTextRuns(*element, *renderStyle, runs);
                                    // Keep the DOM-order model for reflow before
                                    // the exact positioned model replaces `runs`.
                                    m_runningStringFlowRuns.set(entry.name, runs);
                                    if (auto* rootBox = element->renderBox()) {
                                        auto rootRect = rootBox->absoluteBoundingBoxRect();
                                    // Exact print-layout text positions (the
                                    // inline display boxes carry line rects and
                                    // styles; read-only, no extra layout).
                                    Vector<RunningTextRun> positionedRuns;
                                    std::function<void(RenderObject&)> collectPositioned = [&](RenderObject& object) {
                                        if (auto* flow = dynamicDowncast<RenderBlockFlow>(object)) {
                                            if (auto* lineLayout = flow->inlineLayout()) {
                                                if (auto* content = lineLayout->inlineContent()) {
                                                    auto contentOrigin = flow->localToAbsolute(FloatPoint(flow->contentBoxRect().x(), flow->contentBoxRect().y()));
                                                    for (auto& displayBox : content->displayContent().boxes) {
                                                        if (!displayBox.isText() || !displayBox.text().length())
                                                            continue;
                                                        auto text = displayBox.text().renderedContent().toString();
                                                        if (text.isEmpty())
                                                            continue;
                                                        auto rect = displayBox.visualRectIgnoringBlockDirection();
                                                        auto& displayStyle = displayBox.style();
                                                        RunningTextRun run;
                                                        run.text = text;
                                                        run.positioned = true;
                                                        run.x = contentOrigin.x() + rect.x() - rootRect.x();
                                                        run.y = contentOrigin.y() + rect.y() - rootRect.y();
                                                        run.width = rect.width();
                                                        run.fontSize = displayStyle.fontCascade().size();
                                                        run.fontWeight = static_cast<float>(displayStyle.fontDescription().weight());
                                                        run.fontFamilies = fontFamilies(displayStyle.fontDescription());
                                                        if (auto slope = displayStyle.fontDescription().fontStyleSlope(); slope && *slope)
                                                            run.fontStyle = "italic"_s;
                                                        run.color = displayStyle.color();
                                                        positionedRuns.append(WTF::move(run));
                                                    }
                                                }
                                            }
                                        }
                                        if (auto* renderImage = dynamicDowncast<RenderImage>(object)) {
                                            if (auto* cachedImage = renderImage->cachedImage()) {
                                                if (auto* image = cachedImage->image()) {
                                                    auto rect = renderImage->absoluteBoundingBoxRect();
                                                    RunningTextRun run;
                                                    run.image = image;
                                                    run.imageWidth = rect.width();
                                                    run.imageHeight = rect.height();
                                                    run.positioned = true;
                                                    run.x = static_cast<float>(rect.x() - rootRect.x());
                                                    run.y = static_cast<float>(rect.y() - rootRect.y());
                                                    run.width = static_cast<float>(rect.width());
                                                    positionedRuns.append(WTF::move(run));
                                                }
                                            }
                                        }
                                        for (auto* child = object.firstChildSlow(); child; child = child->nextSibling())
                                            collectPositioned(*child);
                                    };
                                    collectPositioned(*rootBox);
                                    if (!positionedRuns.isEmpty())
                                        runs = WTF::move(positionedRuns);
                                    }
                                }
                                m_runningStringRuns.set(entry.name, WTF::move(runs));
                            }
                            if (!m_runningStringStyles.contains(entry.name)) {
                                RunningStyle runningStyle;
                                runningStyle.fontSize = style.fontCascade().size();
                                runningStyle.fontWeight = static_cast<float>(style.fontDescription().weight());
                                runningStyle.fontFamilies = fontFamilies(style.fontDescription());
                                if (auto slope = style.fontDescription().fontStyleSlope(); slope && *slope)
                                    runningStyle.fontStyle = "italic"_s;
                                runningStyle.color = style.color();
                                if (auto* renderBox = dynamicDowncast<RenderBox>(*renderElement)) {
                                    runningStyle.renderer = renderBox;
                                    if (auto runsIt = m_runningStringRuns.find(entry.name); runsIt != m_runningStringRuns.end()) {
                                        for (auto& run : runsIt->value) {
                                            float runWidth = run.image ? run.imageWidth : run.width;
                                            runningStyle.contentWidth = std::max(runningStyle.contentWidth, run.x + runWidth);
                                            runningStyle.contentHeight = std::max(runningStyle.contentHeight, run.y + run.fontSize * 1.2f);
                                        }
                                    }
                                    Style::ColorResolver colorResolver { style };
                                    auto background = colorResolver.colorResolvingCurrentColor(style.backgroundColor());
                                    runningStyle.backgroundWidth = renderBox->borderBoxWidth().toFloat();
                                    runningStyle.backgroundHeight = renderBox->borderBoxHeight().toFloat();
                                    if (background.isValid() && background.isVisible())
                                        runningStyle.background = background;
                                    // Nested blocks keep their background boxes so a
                                    // card-like running element looks like itself.
                                    auto rootRect = renderBox->absoluteBoundingBoxRect();
                                    std::function<void(RenderObject&)> collectBoxes = [&](RenderObject& object) {
                                        if (auto* box = dynamicDowncast<RenderBox>(object)) {
                                            Style::ColorResolver nestedResolver { box->style() };
                                            auto nestedBackground = nestedResolver.colorResolvingCurrentColor(box->style().backgroundColor());
                                            auto rect = box->absoluteBoundingBoxRect();
                                            RunningBox nested;
                                            nested.x = static_cast<float>(rect.x() - rootRect.x());
                                            nested.y = static_cast<float>(rect.y() - rootRect.y());
                                            nested.width = static_cast<float>(rect.width());
                                            nested.height = static_cast<float>(rect.height());
                                            if (nestedBackground.isValid() && nestedBackground.isVisible())
                                                nested.background = nestedBackground;
                                            auto& nestedStyle = box->style();
                                            if (nestedStyle.borderTopStyle() != BorderStyle::None && box->borderTop() > 0) {
                                                nested.borderTop = box->borderTop().toFloat();
                                                nested.borderTopColor = nestedStyle.borderTopColorResolvingCurrentColor();
                                            }
                                            if (nestedStyle.borderRightStyle() != BorderStyle::None && box->borderRight() > 0) {
                                                nested.borderRight = box->borderRight().toFloat();
                                                nested.borderRightColor = nestedStyle.borderRightColorResolvingCurrentColor();
                                            }
                                            if (nestedStyle.borderBottomStyle() != BorderStyle::None && box->borderBottom() > 0) {
                                                nested.borderBottom = box->borderBottom().toFloat();
                                                nested.borderBottomColor = nestedStyle.borderBottomColorResolvingCurrentColor();
                                            }
                                            if (nestedStyle.borderLeftStyle() != BorderStyle::None && box->borderLeft() > 0) {
                                                nested.borderLeft = box->borderLeft().toFloat();
                                                nested.borderLeftColor = nestedStyle.borderLeftColorResolvingCurrentColor();
                                            }
                                            bool hasBox = nested.background.isValid()
                                                || nested.borderTop > 0 || nested.borderRight > 0
                                                || nested.borderBottom > 0 || nested.borderLeft > 0;
                                            // The root box's background is
                                            // captured separately; keeping it
                                            // out of nestedBoxes lets plain text
                                            // headers stay reflowable.
                                            if (hasBox && nested.width > 0 && nested.height > 0 && box != renderBox)
                                                runningStyle.nestedBoxes.append(WTF::move(nested));
                                        }
                                        for (auto* child = object.firstChildSlow(); child; child = child->nextSibling())
                                            collectBoxes(*child);
                                    };
                                    collectBoxes(*renderBox);
                                    runningStyle.reflowable = style.writingMode().isHorizontal()
                                        && runningStyle.nestedBoxes.isEmpty()
                                        && !Style::hasImageInAnyLayer(style.backgroundLayers())
                                        && !style.hasTransformRelatedProperty()
                                        && style.filter().isNone()
                                        && style.clipPath().isNone()
                                        && style.boxShadow().isNone()
                                        && !style.border().hasBorderRadius()
                                        && renderBox->borderTop().toFloat() == 0.0f
                                        && renderBox->borderRight().toFloat() == 0.0f
                                        && renderBox->borderBottom().toFloat() == 0.0f
                                        && renderBox->borderLeft().toFloat() == 0.0f
                                        && renderBox->paddingTop().toFloat() == 0.0f
                                        && renderBox->paddingRight().toFloat() == 0.0f
                                        && renderBox->paddingBottom().toFloat() == 0.0f
                                        && renderBox->paddingLeft().toFloat() == 0.0f;
                                }
                                m_runningStringStyles.set(entry.name, WTF::move(runningStyle));
                            }
                            m_runningStringEntries.append({ entry.name, renderElement->absoluteBoundingBoxRect().y(), value });
                        }
                    }
                }
                for (auto* child = object.firstChildSlow(); child; child = child->nextSibling())
                    walk(*child);
            };
            walk(*renderView);
        }
    }

    // Resolve running named strings (`string()`/`string-set`) for this page.
    // `first`/`last` are the first/last assignment on the page (falling back to
    // the value carried in from earlier pages), and `start` is that carried
    // value. `first` is the default per CSS GCPM.
    HashMap<AtomString, String> firstValues;
    HashMap<AtomString, String> startValues;
    HashMap<AtomString, String> lastValues;
    if (!m_runningStringEntries.isEmpty()) {
        int pageStart = pageRects()[pageIndex].y();
        int pageEnd = static_cast<size_t>(pageIndex + 1) < pageCount()
            ? pageRects()[pageIndex + 1].y() : std::numeric_limits<int>::max();

        HashMap<AtomString, Vector<std::pair<int, String>>> byName;
        for (auto& [name, top, value] : m_runningStringEntries)
            byName.ensure(name, [] { return Vector<std::pair<int, String>> { }; }).iterator->value.append({ top, value });

        for (auto& [name, entries] : byName) {
            // Render order is not necessarily y order (out-of-flow/floats).
            std::sort(entries.begin(), entries.end(),
                [](auto& a, auto& b) { return a.first < b.first; });
            String carried;
            for (auto& [top, value] : entries) {
                if (top >= pageStart)
                    break;
                carried = value;
            }
            String firstOnPage, lastOnPage;
            bool anyOnPage = false;
            for (auto& [top, value] : entries) {
                if (top < pageStart)
                    continue;
                if (top >= pageEnd)
                    break;
                if (!anyOnPage)
                    firstOnPage = value;
                lastOnPage = value;
                anyOnPage = true;
            }
            startValues.set(name, carried);
            firstValues.set(name, anyOnPage ? firstOnPage : carried);
            lastValues.set(name, anyOnPage ? lastOnPage : carried);
        }
    }

    // Blankness for `@page :blank`: a page is blank when no rendered box
    // intersects its band. Computed once per print.
    if (!m_pageBlankComputed) {
        m_pageBlankComputed = true;
        m_pageBlank.resize(pageCount());
        m_pageNames.resize(pageCount());
        for (size_t i = 0; i < m_pageBlank.size(); ++i)
            m_pageBlank[i] = true;
        if (auto* renderView = document->renderView()) {
            std::function<void(RenderObject&)> markPages = [&](RenderObject& object) {
                if (auto* renderElement = dynamicDowncast<RenderElement>(object)) {
                    auto* element = renderElement->element();
                    if (element) {
                        auto rect = renderElement->absoluteBoundingBoxRect();
                        if (!rect.isEmpty()) {
                            // html/body span every page: they must not mark pages
                            // non-blank, but they do carry a page name.
                            bool isContainer = element == documentElement.get()
                                || element->localName() == AtomString("body"_s)
                                || element->localName() == AtomString("html"_s);
                            auto pageProperty = renderElement->style().page();
                            bool hasName = !pageProperty.isAuto();
                            String name = hasName ? String(pageProperty.name()) : String { };
                            // Only visit the pages this box can intersect
                            // (avoids an O(elements x pages) scan).
                            const auto& rects = pageRects();
                            size_t firstPage = static_cast<size_t>(std::lower_bound(
                                rects.begin(), rects.end(), rect.y(),
                                [](const IntRect& pageRect, int y) { return pageRect.maxY() <= y; })
                                - rects.begin());
                            for (size_t p = firstPage; p < rects.size(); ++p) {
                                int top = rects[p].y();
                                if (top >= rect.maxY())
                                    break;
                                if (!isContainer)
                                    m_pageBlank[p] = false;
                                if (hasName && m_pageNames[p].isEmpty())
                                    m_pageNames[p] = name;
                            }
                        }
                    }
                }
                for (auto* child = object.firstChildSlow(); child; child = child->nextSibling())
                    markPages(*child);
            };
            markPages(*renderView);

            // The first box in flow on a page names it, as layout starts a new page
            // where the name changes. The names from above stay on other pages.
            Vector<bool> isNamed(FillWith { }, m_pageNames.size(), false);
            const auto& rects = pageRects();
            auto namePagesOf = [&](const RenderBox& box, const LayoutPoint& location) {
                auto namePage = [&](size_t p) {
                    if (!isNamed[p])
                        m_pageNames[p] = usedPageName(box);
                    isNamed[p] = true;
                };
                if (!m_pageHorizontal) {
                    auto rect = box.absoluteBoundingBoxRect();
                    for (size_t p = 0; p < rects.size(); ++p) {
                        if (rects[p].x() < rect.maxX() && rect.x() < rects[p].maxX())
                            namePage(p);
                    }
                    return;
                }
                // Where layout put the box: without transforms and relative positions.
                LayoutUnit bottom = location.y() + box.borderBoxHeight();
                size_t firstPage = static_cast<size_t>(std::lower_bound(
                    rects.begin(), rects.end(), location.y(),
                    [](const IntRect& pageRect, LayoutUnit y) { return pageRect.maxY() <= y; })
                    - rects.begin());
                for (size_t p = firstPage; p < rects.size() && rects[p].y() < bottom; ++p)
                    namePage(p);
            };
            std::function<void(const RenderBox&, const LayoutPoint&)> namePages = [&](const RenderBox& box, const LayoutPoint& location) {
                bool hasContent = false;
                bool hasNamedPages = false;
                if (box.childrenInline()) {
                    for (CheckedPtr child = box.firstChild(); child && !hasContent; child = child->nextSibling())
                        hasContent = !child->isFloatingOrOutOfFlowPositioned();
                } else if (!box.isRenderReplaced()) {
                    for (CheckedPtr child = box.firstChildBox(); child; child = child->nextSiblingBox()) {
                        if (!canNamePage(*child))
                            continue;
                        hasNamedPages = true;
                        namePages(*child, location + toLayoutSize(child->location()));
                    }
                }
                // An empty page area without a name does not hide the name of a positioned box.
                if (!hasNamedPages && (hasContent || box.isRenderReplaced() || !usedPageName(box).isNull()))
                    namePagesOf(box, location);
            };
            namePages(*renderView, { });
        }
    }
    bool isBlankPage = pageIndex >= 0 && pageIndex < static_cast<int>(m_pageBlank.size()) && m_pageBlank[pageIndex];

    Style::PageRuleCollector collector(document->styleScope().resolver().ruleSets(), documentElement->renderStyle()->writingMode());
    collector.matchAllPageRules(pageIndex, isBlankPage, m_pageNames[pageIndex]);

    // Cascade margin boxes per name: matched page rules are ordered UA -> user
    // -> author and by ascending specificity (PageRuleCollector::matchPageRules),
    // so the last box seen for a name is the winner. Painting every match would
    // overprint e.g. `@page` and `@page :first` at the same position.
    float rootFontSize = documentElement->renderStyle()->fontCascade().size();
    float pageWidth = 0;
    float pageHeight = 0;
    if (pageIndex >= 0 && static_cast<size_t>(pageIndex) < pageRects().size()) {
        pageWidth = pageRects()[pageIndex].width();
        pageHeight = pageRects()[pageIndex].height();
    }

    HashMap<AtomString, size_t> boxIndexByName;
    for (auto& pageRule : collector.matchedPageRules()) {
        for (auto& childRule : pageRule->childRules()) {
            if (auto* margin = dynamicDowncast<StyleRuleMargin>(childRule.get())) {
                auto name = margin->name();
                MarginResolveContext context { *document, pageRule.get(), *margin, rootFontSize, pageWidth, pageHeight };
                auto fontShorthand = expandFontShorthand(resolveMarginVariables(margin->properties().getPropertyValue(CSSPropertyFont), context), *document);
                auto fontLonghand = [&](CSSPropertyID id) -> String {
                    for (auto& [property, value] : fontShorthand) {
                        if (property == id)
                            return value;
                    }
                    return { };
                };
                auto propertyValue = [&](CSSPropertyID id) -> String {
                    auto value = margin->properties().getPropertyValue(id);
                    if (value.isEmpty())
                        value = fontLonghand(id);
                    if (value.isEmpty())
                        return value;
                    return resolveMarginVariables(value, context);
                };
                auto isSpecified = [&](CSSPropertyID id) {
                    return !margin->properties().getPropertyValue(id).isEmpty() || !fontLonghand(id).isEmpty();
                };

                MarginBox box;
                box.name = name;
                auto rawContent = resolveMarginVariables(margin->properties().getPropertyValue(CSSPropertyContent), context);
                box.text = marginContentText(*margin, pageIndex, totalPages, firstValues, startValues, lastValues, rawContent);
                float fontSize = marginFontSize(propertyValue(CSSPropertyFontSize), rootFontSize, rootFontSize, pageWidth, pageHeight);
                if (!fontSize)
                    fontSize = rootFontSize;
                box.fontSize = fontSize;
                box.color = marginColorValue(propertyValue(CSSPropertyColor), *document);
                box.fontFamilies = parseFontFamilies(propertyValue(CSSPropertyFontFamily));
                box.verticalAlign = propertyValue(CSSPropertyVerticalAlign);
                box.textAlign = propertyValue(CSSPropertyTextAlign);
                box.width = marginLengthValue(propertyValue(CSSPropertyWidth), fontSize, rootFontSize, pageWidth, pageHeight, pageWidth).value_or(0);
                box.height = marginLengthValue(propertyValue(CSSPropertyHeight), fontSize, rootFontSize, pageWidth, pageHeight, pageHeight).value_or(0);
                box.minWidth = marginLengthValue(propertyValue(CSSPropertyMinWidth), fontSize, rootFontSize, pageWidth, pageHeight, pageWidth).value_or(0);
                box.maxWidth = marginLengthValue(propertyValue(CSSPropertyMaxWidth), fontSize, rootFontSize, pageWidth, pageHeight, pageWidth).value_or(0);
                box.minHeight = marginLengthValue(propertyValue(CSSPropertyMinHeight), fontSize, rootFontSize, pageWidth, pageHeight, pageHeight).value_or(0);
                box.maxHeight = marginLengthValue(propertyValue(CSSPropertyMaxHeight), fontSize, rootFontSize, pageWidth, pageHeight, pageHeight).value_or(0);
                box.fontStyle = propertyValue(CSSPropertyFontStyle);
                auto fontWeightValue = propertyValue(CSSPropertyFontWeight);
                if (fontWeightValue.startsWithIgnoringASCIICase("bold"_s))
                    box.fontWeight = 700;
                else if (fontWeightValue.startsWithIgnoringASCIICase("normal"_s))
                    box.fontWeight = 0;
                else if (!fontWeightValue.isEmpty())
                    box.fontWeight = fontWeightValue.toFloat();

                // `content: element(name)` adopts the running element's text
                // style unless the margin rule overrides it.
                auto trimmedContent = rawContent.simplifyWhiteSpace(deprecatedIsSpaceOrNewline);
                if (trimmedContent.startsWith("element("_s) && trimmedContent.endsWith(')')) {
                    {
                        auto runningName = trimmedContent.substring(8, trimmedContent.length() - 9);
                        if (auto it = m_runningStringStyles.find(AtomString { runningName }); it != m_runningStringStyles.end()) {
                            auto& runningStyle = it->value;
                            if (!isSpecified(CSSPropertyFontSize) && runningStyle.fontSize > 0)
                                box.fontSize = runningStyle.fontSize;
                            if (!isSpecified(CSSPropertyFontFamily) && !runningStyle.fontFamilies.isEmpty())
                                box.fontFamilies = runningStyle.fontFamilies;
                            if (!isSpecified(CSSPropertyFontStyle) && !runningStyle.fontStyle.isEmpty())
                                box.fontStyle = runningStyle.fontStyle;
                            if (!isSpecified(CSSPropertyFontWeight) && runningStyle.fontWeight > 0)
                                box.fontWeight = runningStyle.fontWeight;
                            if (!isSpecified(CSSPropertyColor) && runningStyle.color.isValid())
                                box.color = runningStyle.color;
                            if (!isSpecified(CSSPropertyBackgroundColor)) {
                                if (runningStyle.background.isValid())
                                    box.background = runningStyle.background;
                                box.backgroundWidth = runningStyle.backgroundWidth;
                                box.backgroundHeight = runningStyle.backgroundHeight;
                                box.nestedBoxes = runningStyle.nestedBoxes;
                                box.renderer = runningStyle.renderer;
                                box.contentWidth = std::max(box.backgroundWidth, runningStyle.contentWidth);
                                box.contentHeight = std::max(box.backgroundHeight, runningStyle.contentHeight);
                            }
                            box.reflowable = runningStyle.reflowable;
                        }
                        // Plan 011: collect the original and every __wprint
                        // clone keyed by its laid-out width.
                        box.layouts.clear();
                        String clonePrefix = makeString(runningName, "__wprint"_s);
                        for (auto& [styleName, styleValue] : m_runningStringStyles) {
                            String keyString = styleName;
                            float layoutWidth = 0;
                            if (keyString == runningName) {
                                layoutWidth = styleValue.backgroundWidth > 0
                                    ? styleValue.backgroundWidth : m_runningElementWidth;
                            } else if (keyString.startsWith(clonePrefix)) {
                                bool ok = false;
                                double parsed = keyString.substring(clonePrefix.length()).toDouble(&ok);
                                if (!ok || parsed <= 0)
                                    continue;
                                // Use the actual laid-out width; the suffix is
                                // rounded only to stay a valid CSS ident.
                                layoutWidth = styleValue.backgroundWidth > 0
                                    ? styleValue.backgroundWidth : static_cast<float>(parsed);
                            } else {
                                continue;
                            }
                            RunningLayout layout;
                            layout.width = layoutWidth;
                            if (auto runsIt = m_runningStringRuns.find(styleName); runsIt != m_runningStringRuns.end())
                                layout.runs = runsIt->value;
                            if (auto flowIt = m_runningStringFlowRuns.find(styleName); flowIt != m_runningStringFlowRuns.end())
                                layout.flowRuns = flowIt->value;
                            layout.background = styleValue.background;
                            layout.backgroundWidth = styleValue.backgroundWidth;
                            layout.backgroundHeight = styleValue.backgroundHeight;
                            layout.nestedBoxes = styleValue.nestedBoxes;
                            layout.renderer = styleValue.renderer;
                            layout.contentWidth = std::max(styleValue.backgroundWidth, styleValue.contentWidth);
                            layout.contentHeight = std::max(styleValue.backgroundHeight, styleValue.contentHeight);
                            layout.reflowable = styleValue.reflowable;
                            box.layouts.append(WTF::move(layout));
                        }
                        std::sort(box.layouts.begin(), box.layouts.end(),
                            [](auto& a, auto& b) { return a.width < b.width; });
                        if (auto runsIt = m_runningStringRuns.find(AtomString { runningName }); runsIt != m_runningStringRuns.end())
                            box.runs = runsIt->value;
                        if (auto flowIt = m_runningStringFlowRuns.find(AtomString { runningName }); flowIt != m_runningStringFlowRuns.end())
                            box.flowRuns = flowIt->value;
                    }
                }
                if (auto it = boxIndexByName.find(name); it != boxIndexByName.end()) {
                    // Cascade per property: a higher-priority rule only
                    // overrides the properties it actually declares.
                    auto& previous = boxes[it->value];
                    if (isSpecified(CSSPropertyContent)) {
                        previous.text = box.text;
                        previous.runs = box.runs;
                        previous.flowRuns = box.flowRuns;
                        previous.background = box.background;
                        previous.backgroundWidth = box.backgroundWidth;
                        previous.backgroundHeight = box.backgroundHeight;
                        previous.nestedBoxes = box.nestedBoxes;
                        previous.renderer = box.renderer;
                        previous.contentWidth = box.contentWidth;
                        previous.contentHeight = box.contentHeight;
                        previous.reflowable = box.reflowable;
                        previous.layouts = box.layouts;
                    }
                    if (isSpecified(CSSPropertyFontSize))
                        previous.fontSize = box.fontSize;
                    if (isSpecified(CSSPropertyColor))
                        previous.color = box.color;
                    if (isSpecified(CSSPropertyFontFamily))
                        previous.fontFamilies = box.fontFamilies;
                    if (isSpecified(CSSPropertyFontStyle))
                        previous.fontStyle = box.fontStyle;
                    if (isSpecified(CSSPropertyFontWeight))
                        previous.fontWeight = box.fontWeight;
                    if (isSpecified(CSSPropertyVerticalAlign))
                        previous.verticalAlign = box.verticalAlign;
                    if (isSpecified(CSSPropertyTextAlign))
                        previous.textAlign = box.textAlign;
                    if (isSpecified(CSSPropertyWidth))
                        previous.width = box.width;
                    if (isSpecified(CSSPropertyHeight))
                        previous.height = box.height;
                    if (isSpecified(CSSPropertyMinWidth))
                        previous.minWidth = box.minWidth;
                    if (isSpecified(CSSPropertyMaxWidth))
                        previous.maxWidth = box.maxWidth;
                    if (isSpecified(CSSPropertyMinHeight))
                        previous.minHeight = box.minHeight;
                    if (isSpecified(CSSPropertyMaxHeight))
                        previous.maxHeight = box.maxHeight;
                } else {
                    boxIndexByName.set(name, boxes.size());
                    boxes.append(WTF::move(box));
                }
            }
        }
    }
    return boxes;
}

void PrintContext::spoolRect(GraphicsContext& ctx, const IntRect& rect)
{
    if (!frame())
        return;

    Ref frame = *this->frame();
    if (!frame->view())
        return;

    // FIXME: Not correct for vertical text.
    ctx.save();
    ctx.translate(-rect.x(), -rect.y());
    ctx.clip(rect);
    protect(frame->view())->paintContents(ctx, rect);
    outputLinkedDestinations(ctx, *protect(frame->document()), rect);
    ctx.restore();
}

void PrintContext::end()
{
    if (!frame())
        return;

    Ref frame = *this->frame();
    ASSERT(m_isPrinting);
    m_isPrinting = false;
    frame->setPrinting(false, FloatSize(), FloatSize(), 0, AdjustViewSize::Yes);
    restoreRunningElementStyles();
    restoreFootnoteCalls();
    m_linkedDestinations = nullptr;
}

static inline RenderBoxModelObject* NODELETE enclosingBoxModelObject(RenderElement* renderer)
{
    while (renderer && !is<RenderBoxModelObject>(*renderer))
        renderer = renderer->parent();
    return downcast<RenderBoxModelObject>(renderer);
}

int PrintContext::pageNumberForElement(Element* element, const FloatSize& pageSizeInPixels)
{
    // Make sure the element is not freed during the layout.
    RefPtr<Element> elementRef(element);
    protect(element->document())->updateLayout();

    CheckedPtr box = enclosingBoxModelObject(element->renderer());
    if (!box)
        return -1;

    RefPtr frame = element->document().frame();
    FloatRect pageRect(FloatPoint(0, 0), pageSizeInPixels);
    Ref printContext = PrintContext::create(frame.get());
    printContext->begin(pageRect.width(), pageRect.height());
    FloatSize scaledPageSize = pageSizeInPixels;
    scaledPageSize.scale(protect(frame->view())->contentsSize().width() / pageRect.width());
    printContext->computePageRectsWithPageSize(scaledPageSize, false);

    int top = roundToInt(box->offsetTop());
    int left = roundToInt(box->offsetLeft());
    size_t pageNumber = 0;
    for (; pageNumber < printContext->pageCount(); pageNumber++) {
        const IntRect& page = printContext->pageRect(pageNumber);
        if (page.x() <= left && left < page.maxX() && page.y() <= top && top < page.maxY())
            return pageNumber;
    }
    return -1;
}

void PrintContext::collectLinkedDestinations(Document& document)
{
    for (RefPtr child = document.documentElement(); child; child = ElementTraversal::next(*child)) {
        String outAnchorName;
        if (RefPtr element = child->findAnchorElementForLink(outAnchorName))
            m_linkedDestinations->add(outAnchorName, *element);
    }
}

void PrintContext::outputLinkedDestinations(GraphicsContext& graphicsContext, Document& document, const IntRect& pageRect)
{
    if (!graphicsContext.supportsInternalLinks())
        return;

    if (!m_linkedDestinations) {
        m_linkedDestinations = makeUnique<HashMap<String, Ref<Element>>>();
        collectLinkedDestinations(document);
    }

    for (const auto& it : *m_linkedDestinations) {
        CheckedPtr renderer = it.value->renderer();
        if (!renderer)
            continue;

        FloatPoint point = renderer->absoluteAnchorRect().minXMinYCorner();
        point = point.expandedTo(FloatPoint());

        if (!pageRect.contains(roundedIntPoint(point)))
            continue;

        graphicsContext.addDestinationAtPoint(it.key, point);
    }
}

String PrintContext::pageProperty(LocalFrame* frame, const String& propertyName, int pageNumber)
{
    ASSERT(frame);
    ASSERT(frame->document());

    Ref protectedFrame { *frame };

    RefPtr document = frame->document();
    Ref printContext = PrintContext::create(frame);
    printContext->begin(800); // Any width is OK here.
    document->updateLayout();
    auto style = protect(document->styleScope().resolver())->styleForPage(pageNumber);

    // Implement formatters for properties we care about.
    if (propertyName == "margin-left"_s) {
        if (auto marginLeft = style->marginLeft().tryFixed())
            return makeString(marginLeft->resolveZoom(style->usedZoomForLength()));
        return autoAtom();
    }
    if (propertyName == "line-height"_s) {
        return WTF::switchOn(style->lineHeight(),
            [&](const CSS::Keyword::Normal&) -> String {
                return "0"_s;
            },
            [&](const Style::LineHeight::Fixed& fixed) -> String {
                return makeString(fixed.resolveZoom(style->usedZoomForLength()));
            },
            [&](const Style::LineHeight::Percentage& percentage) -> String {
                return makeString(percentage.value);
            },
            [&](const Style::LineHeight::Calc&) -> String {
                return "0"_s;
            }
        );
    }
    if (propertyName == "font-size"_s)
        return makeString(style->fontDescription().computedSize());
    if (propertyName == "font-family"_s)
        return style->fontDescription().firstFamily().name;
    if (propertyName == "size"_s) {
        return WTF::switchOn(style->pageSize(),
            [&](const CSS::Keyword::Auto&) -> String {
                return "auto"_s;
            },
            [&](const CSS::Keyword::Landscape&) -> String {
                return "landscape"_s;
            },
            [&](const CSS::Keyword::Portrait&) -> String {
                return "portrait"_s;
            },
            [&](const Style::PageSize::Lengths& lengths) {
                return makeString(
                    Style::evaluate<float>(lengths.width(), Style::ZoomFactor::none()),
                    ' ',
                    Style::evaluate<float>(lengths.height(), Style::ZoomFactor::none())
                );
            }
        );
    }

    return makeString("pageProperty() unimplemented for: "_s, propertyName);
}

bool PrintContext::isPageBoxVisible(LocalFrame* frame, int pageNumber)
{
    return protect(frame->document())->isPageBoxVisible(pageNumber);
}

// ZWebKitGTK: the first page's name as far as it is known before layout: the
// root's `page` value, else the body's (an element without a box has none). (After layout, the margin-box cascade
// also names a page after a descendant on it; the paper is chosen before.)
static String firstPageName(Document& document)
{
    for (RefPtr element : { RefPtr<Element> { document.documentElement() }, RefPtr<Element> { document.bodyOrFrameset() } }) {
        if (!element)
            continue;
        if (auto* renderStyle = element->renderStyle(); renderStyle && !renderStyle->page().isAuto())
            return renderStyle->page().name();
    }
    return { };
}

void PrintContext::firstPageSizeAndMarginsInPixels(Document& document, float& pageWidth, float& pageHeight, float& marginTop, float& marginRight, float& marginBottom, float& marginLeft)
{
    document.updateStyleIfNeeded();
    auto style = document.styleScope().resolver().styleForPage(0, firstPageName(document));
    const auto& zoomFactor = style->usedZoomForLength();

    WTF::switchOn(style->pageSize(),
        [&](const CSS::Keyword::Auto&) { },
        [&](const CSS::Keyword::Landscape&) {
            if (pageWidth < pageHeight)
                std::swap(pageWidth, pageHeight);
        },
        [&](const CSS::Keyword::Portrait&) {
            if (pageWidth > pageHeight)
                std::swap(pageWidth, pageHeight);
        },
        [&](const Style::PageSize::Lengths& lengths) {
            pageWidth = Style::evaluate<float>(lengths.width(), Style::ZoomFactor::none());
            pageHeight = Style::evaluate<float>(lengths.height(), Style::ZoomFactor::none());
        }
    );

    // Percentages resolve against the width, as in Document::pageSizeAndMarginsInPixels().
    marginTop = style->marginTop().isAuto() ? marginTop : Style::evaluate<float>(style->marginTop(), pageWidth, zoomFactor);
    marginRight = style->marginRight().isAuto() ? marginRight : Style::evaluate<float>(style->marginRight(), pageWidth, zoomFactor);
    marginBottom = style->marginBottom().isAuto() ? marginBottom : Style::evaluate<float>(style->marginBottom(), pageWidth, zoomFactor);
    marginLeft = style->marginLeft().isAuto() ? marginLeft : Style::evaluate<float>(style->marginLeft(), pageWidth, zoomFactor);
}

String PrintContext::pageSizeAndMarginsInPixels(LocalFrame* frame, int pageNumber, int width, int height, int marginTop, int marginRight, int marginBottom, int marginLeft)
{
    IntSize pageSize(width, height);
    protect(frame->document())->pageSizeAndMarginsInPixels(pageNumber, pageSize, marginTop, marginRight, marginBottom, marginLeft);

    return makeString('(', pageSize.width(), ", "_s, pageSize.height(), ") "_s, marginTop, ' ', marginRight, ' ', marginBottom, ' ', marginLeft);
}

bool PrintContext::beginAndComputePageRectsWithPageSize(LocalFrame& frame, const FloatSize& pageSizeInPixels)
{
    if (!frame.document() || !frame.view() || !frame.document()->renderView())
        return false;

    protect(frame.document())->updateLayout();

    begin(pageSizeInPixels.width(), pageSizeInPixels.height());
    // Account for shrink-to-fit.
    FloatSize scaledPageSize = pageSizeInPixels;
    scaledPageSize.scale(protect(frame.view())->contentsSize().width() / pageSizeInPixels.width());
    computePageRectsWithPageSize(scaledPageSize, false);

    return true;
}

int PrintContext::numberOfPages(LocalFrame& frame, const FloatSize& pageSizeInPixels)
{
    Ref protectedFrame { frame };

    Ref printContext = PrintContext::create(&frame);
    if (!printContext->beginAndComputePageRectsWithPageSize(frame, pageSizeInPixels))
        return -1;

    return printContext->pageCount();
}

void PrintContext::spoolAllPagesWithBoundaries(LocalFrame& frame, GraphicsContext& graphicsContext, const FloatSize& pageSizeInPixels)
{
    Ref protectedFrame { frame };

    Ref printContext = PrintContext::create(&frame);
    if (!printContext->beginAndComputePageRectsWithPageSize(frame, pageSizeInPixels))
        return;

    const float pageWidth = pageSizeInPixels.width();
    const Vector<IntRect>& pageRects = printContext->pageRects();
    int totalHeight = pageRects.size() * (pageSizeInPixels.height() + 1) - 1;

    // Fill the whole background by white.
    graphicsContext.setFillColor(Color::white);
    graphicsContext.fillRect(FloatRect(0, 0, pageWidth, totalHeight));

    graphicsContext.save();

    int currentHeight = 0;
    for (size_t pageIndex = 0; pageIndex < pageRects.size(); pageIndex++) {
        // Draw a line for a page boundary if this isn't the first page.
        if (pageIndex > 0) {
#if PLATFORM(COCOA)
            int boundaryLineY = currentHeight;
#else
            int boundaryLineY = currentHeight - 1;
#endif
            graphicsContext.save();
            graphicsContext.setStrokeColor(Color::blue);
            graphicsContext.setFillColor(Color::blue);
            graphicsContext.drawLine(IntPoint(0, boundaryLineY), IntPoint(pageWidth, boundaryLineY));
            graphicsContext.restore();
        }

        graphicsContext.save();
        graphicsContext.translate(0, currentHeight);
        printContext->spoolPage(graphicsContext, pageIndex, pageWidth);
        graphicsContext.restore();

        currentHeight += pageSizeInPixels.height() + 1;
    }

    graphicsContext.restore();
}

}
