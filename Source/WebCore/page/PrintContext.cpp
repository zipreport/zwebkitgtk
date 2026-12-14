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
#include "DocumentView.h"
#include "ElementTraversal.h"
#include "FrameDestructionObserverInlines.h"
#include "GraphicsContext.h"
#include "LocalFrame.h"
#include "LocalFrameInlines.h"
#include "LocalFrameView.h"
#include "CSSPropertyNames.h"
#include "Logging.h"
#include "Node.h"
#include "NodeDocument.h"
#include "PageRuleCollector.h"
#include "RenderElement.h"
#include "RenderObject.h"
#include "StyleProperties.h"
#include "StyleRule.h"
#include <cstdio>
#include <cstdlib>
#include <algorithm>
#include <functional>
#include <limits>
#include <wtf/ASCIICType.h>
#include <wtf/HashMap.h>
#include <wtf/text/StringBuilder.h>
#include "RenderView.h"
#include "Settings.h"
#include "StyleComputedStyle+GettersInlines.h"
#include "StyleDocumentScope.h"
#include "StylePrimitiveNumericTypes+Evaluation.h"
#include "StyleResolver.h"
#include <wtf/TZoneMallocInlines.h>
#include <wtf/text/MakeString.h>

namespace WebCore {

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

    // WebPrint: reserve space at the bottom of each page for footnotes by
    // shrinking that page's content height (variable-height pagination). Gated
    // to horizontal, non-tiled, footnote-bearing documents.
    if (isHorizontal) {
        if (!m_footnoteCallsComputed)
            collectFootnoteCalls();
        int docTop = blockDirectionStart;
        int docBottom = blockDirectionEnd;
        // Single-column only (skip when horizontal tiling produced >1 column).
        if (!m_footnoteCallYs.isEmpty() && docBottom > docTop && m_pageRects.size() == pageCount) {
            const int footnoteLineHeight = 16; // layout px per footnote line
            Vector<int> ys;
            Vector<int> hs;
            for (unsigned p = 0; p < pageCount; ++p) {
                ys.append(docTop + static_cast<int>(p) * pageLogicalHeight);
                hs.append(pageLogicalHeight);
            }
            auto reserved = [&](const Vector<int>& pageYs, const Vector<int>& pageHs) {
                Vector<int> r(pageYs.size());
                for (int callY : m_footnoteCallYs) {
                    for (size_t p = 0; p < pageYs.size(); ++p) {
                        if (callY >= pageYs[p] && callY < pageYs[p] + pageHs[p]) {
                            r[p] += footnoteLineHeight;
                            break;
                        }
                    }
                }
                return r;
            };
            for (int iter = 0; iter < 3; ++iter) {
                auto r = reserved(ys, hs);
                Vector<int> nextYs;
                Vector<int> nextHs;
                int cursor = docTop;
                size_t p = 0;
                int minH = std::max(1, pageLogicalHeight / 4);
                while (cursor < docBottom) {
                    int h = pageLogicalHeight - (p < r.size() ? r[p] : 0);
                    if (h < minH)
                        h = minH;
                    nextYs.append(cursor);
                    nextHs.append(h);
                    cursor += h;
                    ++p;
                }
                ys = WTF::move(nextYs);
                hs = WTF::move(nextHs);
            }
            m_pageRects.clear();
            int pageLogicalLeft = inlineDirectionEnd > inlineDirectionStart ? inlineDirectionStart : inlineDirectionStart - pageLogicalWidth;
            for (size_t p = 0; p < ys.size(); ++p)
                m_pageRects.append(IntRect(pageLogicalLeft, ys[p], pageLogicalWidth, hs[p]));
        }
    }

    RELEASE_LOG(Printing, "Computed page rects with page size. Page rects count = %zu pageCount = %u", m_pageRects.size(), pageCount);
}

void PrintContext::begin(float width, float height)
{
    // Print parameters can change on reuse: drop per-print caches.
    m_runningStringsComputed = false;
    m_runningStringEntries.clear();
    m_pageBlankComputed = false;
    m_pageBlank.clear();
    m_pageNames.clear();
    m_targetPagesComputed = false;
    m_targetPages.clear();
    m_footnotesComputed = false;
    m_footnotes.clear();
    m_footnoteCallsComputed = false;
    m_footnoteCallYs.clear();
    if (!frame())
        return;

    Ref frame = *this->frame();
    // This function can be called multiple times to adjust printing parameters without going back to screen mode.
    m_isPrinting = true;

    FloatSize originalPageSize = FloatSize(width, height);
    FloatSize minLayoutSize = frame->resizePageRectsKeepingRatio(originalPageSize, FloatSize(width * minimumShrinkFactor(), height * minimumShrinkFactor()));

    // This changes layout, so callers need to make sure that they don't paint to screen while in printing mode.
    frame->setPrinting(true, minLayoutSize, originalPageSize, maximumShrinkFactor() / minimumShrinkFactor(), AdjustViewSize::Yes);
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
    float scale = width / pageRect.width();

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
    const HashMap<AtomString, String>& lastValues)
{
    auto value = margin.properties().getPropertyValue(CSSPropertyContent);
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
            auto text = quoted.toString();
            // 2.54.1 represents string()/element() as a Text value, which
            // serialises as a quoted string; resolve the exact function form
            // while leaving arbitrary literal text untouched.
            if (text.startsWith("string("_s) && text.endsWith(')') && text.find(' ') == notFound)
                appendResolvedString(out, text.substring(7, text.length() - 8), firstValues, startValues, lastValues);
            else if (text.startsWith("element("_s) && text.endsWith(')') && text.find(' ') == notFound)
                appendResolvedString(out, text.substring(8, text.length() - 9), firstValues, startValues, lastValues);
            else
                out.append(text);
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

static float cssLengthToPx(const String& value)
{
    unsigned i = 0;
    while (i < value.length() && (isASCIIDigit(value[i]) || value[i] == '.'))
        ++i;
    if (!i)
        return 0;
    double number = value.substring(0, i).toDouble();
    auto unit = value.substring(i);
    double factor = 0;
    if (unit.startsWithIgnoringASCIICase("px"_s))
        factor = 1.0;
    else if (unit.startsWithIgnoringASCIICase("pt"_s))
        factor = 96.0 / 72.0;
    else if (unit.startsWithIgnoringASCIICase("mm"_s))
        factor = 96.0 / 25.4;
    else if (unit.startsWithIgnoringASCIICase("cm"_s))
        factor = 96.0 / 2.54;
    else if (unit.startsWithIgnoringASCIICase("in"_s))
        factor = 96.0;
    if (!factor)
        return 0;
    return static_cast<float>(number * factor);
}

static Color cssColorValue(const String& value)
{
    auto open = value.find('(');
    auto close = value.reverseFind(')');
    if (!value.startsWithIgnoringASCIICase("rgb"_s) || open == notFound || close == notFound || close <= open)
        return { };
    auto parts = value.substring(open + 1, close - open - 1).split(',');
    if (parts.size() < 3)
        return { };
    return Color(SRGBA<uint8_t> {
        static_cast<uint8_t>(parts[0].toDouble()),
        static_cast<uint8_t>(parts[1].toDouble()),
        static_cast<uint8_t>(parts[2].toDouble()) });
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

void PrintContext::collectFootnoteCalls() const
{
    m_footnoteCallsComputed = true;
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
            if (isFootnoteStyle(renderElement->style()))
                m_footnoteCallYs.append(renderElement->absoluteBoundingBoxRect().y());
        }
        for (auto* child = object.firstChildSlow(); child; child = child->nextSibling())
            walk(*child);
    };
    walk(*renderView);
}

Vector<PrintContext::Footnote> PrintContext::footnotesForPage(int pageIndex) const
{
    if (!m_footnotesComputed)
        computeFootnotes();
    Vector<Footnote> result;
    for (auto& entry : m_footnotes) {
        if (static_cast<int>(entry.first) == pageIndex + 1)
            result.append(entry.second);
    }
    return result;
}

void PrintContext::computeFootnotes() const
{
    m_footnotesComputed = true;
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
            if (isFootnoteStyle(renderElement->style())) {
                ++number;
                auto rect = renderElement->absoluteBoundingBoxRect();
                int top = rect.y();
                unsigned page = 1;
                for (size_t p = 0; p < pageRects().size(); ++p) {
                    if (pageRects()[p].y() <= top)
                        page = p + 1;
                    else
                        break;
                }
                String text;
                if (auto* element = renderElement->element())
                    text = element->textContent();
                const auto& pageRect = pageRects()[page - 1];
                Footnote footnote;
                footnote.text = text;
                footnote.number = number;
                footnote.callX = rect.x() - pageRect.x();
                footnote.callY = rect.y() - pageRect.y();
                footnote.layoutPageWidth = pageRect.width();
                footnote.layoutPageHeight = pageRect.height();
                m_footnotes.append({ page, WTF::move(footnote) });
            }
        }
        for (auto* child = object.firstChildSlow(); child; child = child->nextSibling())
            walk(*child);
    };
    walk(*renderView);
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
                                    if (auto* element = renderElement->element())
                                        content = element->textContent();
                                    contentResolved = true;
                                }
                                value = content;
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
        }
    }
    bool isBlankPage = pageIndex >= 0 && pageIndex < static_cast<int>(m_pageBlank.size()) && m_pageBlank[pageIndex];

    Style::PageRuleCollector collector(document->styleScope().resolver().ruleSets(), documentElement->renderStyle()->writingMode());
    collector.matchAllPageRules(pageIndex, isBlankPage, m_pageNames[pageIndex]);

    // Cascade margin boxes per name: matched page rules are ordered UA -> user
    // -> author and by ascending specificity (PageRuleCollector::matchPageRules),
    // so the last box seen for a name is the winner. Painting every match would
    // overprint e.g. `@page` and `@page :first` at the same position.
    auto specifiedProperty = [](const StyleRuleMargin& margin, CSSPropertyID id) {
        return !margin.properties().getPropertyValue(id).isEmpty();
    };
    HashMap<AtomString, size_t> boxIndexByName;
    for (auto& pageRule : collector.matchedPageRules()) {
        for (auto& childRule : pageRule->childRules()) {
            if (auto* margin = dynamicDowncast<StyleRuleMargin>(childRule.get())) {
                auto name = margin->name();
                MarginBox box;
                box.name = name;
                box.text = marginContentText(*margin, pageIndex, totalPages, firstValues, startValues, lastValues);
                box.fontSize = cssLengthToPx(margin->properties().getPropertyValue(CSSPropertyFontSize));
                box.color = cssColorValue(margin->properties().getPropertyValue(CSSPropertyColor));
                box.fontFamily = margin->properties().getPropertyValue(CSSPropertyFontFamily);
                box.verticalAlign = margin->properties().getPropertyValue(CSSPropertyVerticalAlign);
                box.textAlign = margin->properties().getPropertyValue(CSSPropertyTextAlign);
                box.width = cssLengthToPx(margin->properties().getPropertyValue(CSSPropertyWidth));
                box.height = cssLengthToPx(margin->properties().getPropertyValue(CSSPropertyHeight));
                box.minWidth = cssLengthToPx(margin->properties().getPropertyValue(CSSPropertyMinWidth));
                box.maxWidth = cssLengthToPx(margin->properties().getPropertyValue(CSSPropertyMaxWidth));
                box.minHeight = cssLengthToPx(margin->properties().getPropertyValue(CSSPropertyMinHeight));
                box.maxHeight = cssLengthToPx(margin->properties().getPropertyValue(CSSPropertyMaxHeight));
                box.fontStyle = margin->properties().getPropertyValue(CSSPropertyFontStyle);
                auto fontWeightValue = margin->properties().getPropertyValue(CSSPropertyFontWeight);
                if (fontWeightValue.startsWithIgnoringASCIICase("bold"_s))
                    box.fontWeight = 700;
                else if (!fontWeightValue.isEmpty())
                    box.fontWeight = fontWeightValue.toFloat();
                if (auto it = boxIndexByName.find(name); it != boxIndexByName.end()) {
                    // Cascade per property: a higher-priority rule only
                    // overrides the properties it actually declares.
                    auto& previous = boxes[it->value];
                    if (specifiedProperty(*margin, CSSPropertyContent))
                        previous.text = box.text;
                    if (specifiedProperty(*margin, CSSPropertyFontSize))
                        previous.fontSize = box.fontSize;
                    if (specifiedProperty(*margin, CSSPropertyColor))
                        previous.color = box.color;
                    if (specifiedProperty(*margin, CSSPropertyFontFamily))
                        previous.fontFamily = box.fontFamily;
                    if (specifiedProperty(*margin, CSSPropertyFontStyle))
                        previous.fontStyle = box.fontStyle;
                    if (specifiedProperty(*margin, CSSPropertyFontWeight))
                        previous.fontWeight = box.fontWeight;
                    if (specifiedProperty(*margin, CSSPropertyVerticalAlign))
                        previous.verticalAlign = box.verticalAlign;
                    if (specifiedProperty(*margin, CSSPropertyTextAlign))
                        previous.textAlign = box.textAlign;
                    if (specifiedProperty(*margin, CSSPropertyWidth))
                        previous.width = box.width;
                    if (specifiedProperty(*margin, CSSPropertyHeight))
                        previous.height = box.height;
                    if (specifiedProperty(*margin, CSSPropertyMinWidth))
                        previous.minWidth = box.minWidth;
                    if (specifiedProperty(*margin, CSSPropertyMaxWidth))
                        previous.maxWidth = box.maxWidth;
                    if (specifiedProperty(*margin, CSSPropertyMinHeight))
                        previous.minHeight = box.minHeight;
                    if (specifiedProperty(*margin, CSSPropertyMaxHeight))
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
