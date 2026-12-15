/*
 * Copyright (C) 2012 Igalia S.L.
 *
 * Redistribution and use in source and binary forms, with or without
 * modification, are permitted provided that the following conditions
 * are met:
 * 1. Redistributions of source code must retain the above copyright
 *    notice, this list of conditions and the following disclaimer.
 * 2. Redistributions in binary form must reproduce the above copyright
 *    notice, this list of conditions and the following disclaimer in the
 *    documentation and/or other materials provided with the distribution.
 *
 * THIS SOFTWARE IS PROVIDED BY APPLE INC. AND ITS CONTRIBUTORS ``AS IS''
 * AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO,
 * THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR
 * PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL APPLE INC. OR ITS CONTRIBUTORS
 * BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR
 * CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF
 * SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS
 * INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
 * CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE)
 * ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF
 * THE POSSIBILITY OF SUCH DAMAGE.
 */

#include "config.h"
#include "WebPrintOperationGtk.h"

#include "APIError.h"
#include "WebErrors.h"
#include "WebPage.h"
#include "WebPageProxyMessages.h"
#include "WebProcess.h"
#include <WebCore/Color.h>
#include <WebCore/PaintInfo.h>
#include <WebCore/Document.h>
#include <WebCore/DocumentLoader.h>
#include <WebCore/FontCascade.h>
#include <WebCore/FontCascadeInlines.h>
#include <WebCore/FontSelector.h>
#include <cstdio>
#include <cstdlib>
#include <sys/stat.h>
#include <wtf/ASCIICType.h>
#include <wtf/text/MakeString.h>
#include <WebCore/FrameDestructionObserverInlines.h>
#include <WebCore/FrameLoader.h>
#include <WebCore/GraphicsContextSkia.h>
#include <WebCore/Settings.h>
#include <WebCore/GraphicsContextStateSaver.h>
#include <WebCore/IntRect.h>
#include <WebCore/TextRun.h>
#include <WebCore/LocalFrameInlines.h>
#include <WebCore/NotImplemented.h>
#include <WebCore/PrintContext.h>
#include <WebCore/ResourceError.h>
#include <gtk/gtk.h>
#include <memory>
#include <wtf/TZoneMallocInlines.h>
#include <wtf/URL.h>
#include <wtf/glib/GUniquePtr.h>

WTF_IGNORE_WARNINGS_IN_THIRD_PARTY_CODE_BEGIN
#include <skia/docs/SkPDFDocument.h>
#include <skia/docs/SkPDFJpegHelpers.h>
WTF_IGNORE_WARNINGS_IN_THIRD_PARTY_CODE_END

namespace WebKit {

WTF_MAKE_TZONE_ALLOCATED_IMPL(WebPrintOperationGtk);

WebPrintOperationGtk::PrintPagesData::PrintPagesData(WebPrintOperationGtk* printOperation)
    : printOperation(printOperation)
{
    if (printOperation->m_printMode == PrintInfo::PrintMode::Sync)
        mainLoop = adoptGRef(g_main_loop_new(0, FALSE));

    if (printOperation->m_collateCopies) {
        collatedCopies = printOperation->m_copies;
        uncollatedCopies = 1;
    } else {
        collatedCopies = 1;
        uncollatedCopies = printOperation->m_copies;
    }

    if (printOperation->m_pagesToPrint == GTK_PRINT_PAGES_RANGES) {
        Vector<GtkPageRange> pageRanges;
        pageRanges.reserveCapacity(printOperation->m_pageRanges.span().size());
        int pageCount = printOperation->pageCount();

        for (const auto& range : printOperation->m_pageRanges.span()) {
            if (range.start >= 0 && range.start < pageCount && range.end >= 0 && range.end < pageCount)
                pageRanges.append(range);
            else if (range.start >= 0 && range.start < pageCount && range.end >= pageCount) {
                pageRanges.append(range);
                pageRanges.last().end = pageCount - 1;
            } else if (range.end >= 0 && range.end < pageCount && range.start < 0) {
                pageRanges.append(range);
                pageRanges.last().start = 0;
            }
        }

        for (size_t i = 0; i < pageRanges.size(); ++i) {
            for (int j = pageRanges[i].start; j <= pageRanges[i].end; ++j)
                pages.append(j);
        }
    } else {
        for (int i = 0; i < printOperation->pageCount(); ++i)
            pages.append(i);
    }

    if (!pages.size()) {
        isValid = false;
        return;
    }
    printOperation->m_numberOfPagesToPrint = pages.size();

    size_t numberUp = printOperation->m_numberUp;
    if (numberUp > 1)
        numberOfSheets = (pages.size() % numberUp) ? pages.size() / numberUp + 1 : pages.size() / numberUp;
    else
        numberOfSheets = pages.size();

    bool reverse = printOperation->m_reverse;
    switch (printOperation->m_pageSet) {
    case GTK_PAGE_SET_ODD:
        if (reverse) {
            lastPagePosition = std::min(numberUp - 1, pages.size() - 1);
            sheetNumber = (numberOfSheets - 1) - (numberOfSheets - 1) % 2;
        } else
            lastPagePosition = std::min(((numberOfSheets - 1) - ((numberOfSheets - 1) % 2)) * numberUp - 1, pages.size() - 1);
        break;
    case GTK_PAGE_SET_EVEN:
        if (reverse) {
            lastPagePosition = std::min(2 * numberUp - 1, pages.size() - 1);
            sheetNumber = (numberOfSheets - 1) - (1 - (numberOfSheets - 1) % 2);
        } else {
            lastPagePosition = std::min(((numberOfSheets - 1) - (1 - (numberOfSheets - 1) % 2)) * numberUp - 1, pages.size() - 1);
            sheetNumber = numberOfSheets > 1 ? 1 : -1;
        }
        break;
    case GTK_PAGE_SET_ALL:
        if (reverse) {
            lastPagePosition = std::min(numberUp - 1, pages.size() - 1);
            sheetNumber = pages.size() - 1;
        } else
            lastPagePosition = pages.size() - 1;
        break;
    }

    if (sheetNumber * numberUp >= pages.size()) {
        isValid = false;
        return;
    }

    printOperation->m_pagePosition = sheetNumber * numberUp;
    pageNumber = pages[printOperation->m_pagePosition];
    firstPagePosition = printOperation->m_pagePosition;
    firstSheetNumber = sheetNumber;
}

void WebPrintOperationGtk::PrintPagesData::incrementPageSequence()
{
    if (totalPrinted == -1) {
        totalPrinted = 0;
        return;
    }

    size_t pagePosition = printOperation->m_pagePosition;
    if (pagePosition == lastPagePosition && !copiesLeft()) {
        isDone = true;
        return;
    }

    if (pagePosition == lastPagePosition && uncollatedCopiesLeft()) {
        pagePosition = firstPagePosition;
        sheetNumber = firstSheetNumber;
        uncollated++;
    } else if (printOperation->currentPageIsLastPageOfSheet()) {
        if (!collatedCopiesLeft()) {
            int step = printOperation->m_pageSet == GTK_PAGE_SET_ALL ? 1 : 2;
            step *= printOperation->m_reverse ? -1 : 1;
            sheetNumber += step;
            collated = 0;
        } else
            collated++;
        pagePosition = sheetNumber * printOperation->m_numberUp;
    } else
        pagePosition++;
    printOperation->m_pagePosition = pagePosition;

    if (pagePosition >= pages.size() || sheetNumber >= numberOfSheets) {
        isDone = true;
        return;
    }
    pageNumber = pages[pagePosition];
    totalPrinted++;
}

WebPrintOperationGtk::WebPrintOperationGtk(const PrintInfo& printInfo)
    : m_printSettings(printInfo.printSettings.get())
    , m_pageSetup(printInfo.pageSetup.get())
    , m_printMode(printInfo.printMode)
{
}

WebPrintOperationGtk::~WebPrintOperationGtk()
{
    if (m_printPagesIdleId)
        g_source_remove(m_printPagesIdleId);
}

void WebPrintOperationGtk::startPrint(WebCore::PrintContext* printContext, CompletionHandler<void(RefPtr<WebCore::FragmentedSharedBuffer>&&, WebCore::ResourceError&&)>&& completionHandler)
{
    m_printContext = printContext;
    m_completionHandler = WTF::move(completionHandler);

    // ZWebKitGTK: a measure-only pass (target-counter pass 1) is requested by
    // the embedder through the `zwebkit-target-pages-only` print setting, so
    // document content can never trigger it.
    m_targetPagesOnly = gtk_print_settings_get_bool(m_printSettings.get(), "zwebkit-target-pages-only");

    const char* outputFormat = gtk_print_settings_get(m_printSettings.get(), GTK_PRINT_SETTINGS_OUTPUT_FILE_FORMAT);
    RELEASE_ASSERT(!g_strcmp0(outputFormat, "pdf"));

    {
        int rangesCount;
        auto* ranges = gtk_print_settings_get_page_ranges(m_printSettings.get(), &rangesCount);
        m_pageRanges = adoptGMallocSpan(unsafeMakeSpan(ranges, rangesCount));
    }
    m_pagesToPrint = gtk_print_settings_get_print_pages(m_printSettings.get());
    m_needsRotation = gtk_print_settings_get_bool(m_printSettings.get(), "wk-rotate-to-orientation");

    // Manual capabilities.
    m_numberUp = gtk_print_settings_get_number_up(m_printSettings.get());
    m_numberUpLayout = gtk_print_settings_get_number_up_layout(m_printSettings.get());
    m_pageSet = gtk_print_settings_get_page_set(m_printSettings.get());
    m_reverse = gtk_print_settings_get_reverse(m_printSettings.get());
    m_copies = gtk_print_settings_get_n_copies(m_printSettings.get());
    m_collateCopies = gtk_print_settings_get_collate(m_printSettings.get());
    m_scale = gtk_print_settings_get_scale(m_printSettings.get());

    print(72, 72);
}

void WebPrintOperationGtk::startPage(SkPictureRecorder& recorder)
{
    if (!currentPageIsFirstPageOfSheet()) {
        ASSERT(m_pageCanvas);
        return;
    }

    ASSERT(!m_pageCanvas);

    GtkPaperSize* paperSize = gtk_page_setup_get_paper_size(m_pageSetup.get());
    double width = gtk_paper_size_get_width(paperSize, GTK_UNIT_POINTS);
    double height = gtk_paper_size_get_height(paperSize, GTK_UNIT_POINTS);

    switch (gtk_page_setup_get_orientation(m_pageSetup.get())) {
    case GTK_PAGE_ORIENTATION_PORTRAIT:
    case GTK_PAGE_ORIENTATION_REVERSE_PORTRAIT:
        m_pageCanvas = recorder.beginRecording(width, height);
        break;
    case GTK_PAGE_ORIENTATION_LANDSCAPE:
    case GTK_PAGE_ORIENTATION_REVERSE_LANDSCAPE:
        m_pageCanvas = recorder.beginRecording(height, width);
        break;
    }

    ASSERT(m_pageCanvas);
}

void WebPrintOperationGtk::endPage(SkPictureRecorder& recorder)
{
    ASSERT(m_pageCanvas);

    if (currentPageIsLastPageOfSheet()) {
        m_pages.append(recorder.finishRecordingAsPicture());
        m_pageCanvas = nullptr;
    }
}

static SkPDF::DateTime skiaDateTimeNow()
{
    GRefPtr<GDateTime> now = adoptGRef(g_date_time_new_now_local());
    return SkPDF::DateTime {
        .fTimeZoneMinutes = static_cast<int16_t>((g_date_time_get_utc_offset(now.get()) / G_USEC_PER_SEC) * 60),
        .fYear = static_cast<uint16_t>(g_date_time_get_year(now.get())),
        .fMonth = static_cast<uint8_t>(g_date_time_get_month(now.get())),
        .fDayOfWeek = static_cast<uint8_t>(g_date_time_get_day_of_week(now.get()) % 7),
        .fDay = static_cast<uint8_t>(g_date_time_get_day_of_month(now.get())),
        .fHour = static_cast<uint8_t>(g_date_time_get_hour(now.get())),
        .fMinute = static_cast<uint8_t>(g_date_time_get_minute(now.get())),
        .fSecond = static_cast<uint8_t>(g_date_time_get_second(now.get()))
    };
}

void WebPrintOperationGtk::endPrint()
{
    SkDynamicMemoryWStream memoryBuffer;
    SkPDF::Metadata metadata;
    metadata.fCreation = skiaDateTimeNow();
    metadata.fModified = metadata.fCreation;
    metadata.jpegDecoder = SkPDF::JPEG::Decode;
    metadata.jpegEncoder = SkPDF::JPEG::Encode;
    if (m_printContext) {
        if (auto* document = m_printContext->frame()->document()) {
            auto title = document->title().utf8();
            metadata.fTitle = SkString(title.data(), title.length());
        }
    }

    auto document = SkPDF::MakeDocument(&memoryBuffer, metadata);
    ASSERT(document);
    for (auto page : m_pages) {
        const auto& rect = page->cullRect();
        auto canvas = document->beginPage(rect.width(), rect.height());
        canvas->drawPicture(page);
        document->endPage();
    }
    document->close();

    printDone(WebCore::SharedBuffer::create(memoryBuffer.detachAsData()), { });

    m_pages.clear();
}

int WebPrintOperationGtk::pageCount() const
{
    return m_printContext ? m_printContext->pageCount() : 0;
}

bool WebPrintOperationGtk::currentPageIsFirstPageOfSheet() const
{
    return (m_numberUp < 2 || !((m_pagePosition) % m_numberUp));
}

bool WebPrintOperationGtk::currentPageIsLastPageOfSheet() const
{
    return (m_numberUp < 2 || !((m_pagePosition + 1) % m_numberUp) || m_pagePosition == m_numberOfPagesToPrint - 1);
}

URL WebPrintOperationGtk::frameURL() const
{
    if (!m_printContext)
        return URL();

    WebCore::DocumentLoader* documentLoader = m_printContext->frame()->loader().documentLoader();
    return documentLoader ? documentLoader->url() : URL();
}

void WebPrintOperationGtk::rotatePageIfNeeded()
{
    if (!m_needsRotation)
        return;

    GtkPaperSize* paperSize = gtk_page_setup_get_paper_size(m_pageSetup.get());
    double width = gtk_paper_size_get_width(paperSize, GTK_UNIT_INCH) * m_xDPI;
    double height = gtk_paper_size_get_height(paperSize, GTK_UNIT_INCH) * m_yDPI;

    switch (gtk_page_setup_get_orientation(m_pageSetup.get())) {
    case GTK_PAGE_ORIENTATION_LANDSCAPE:
        m_pageCanvas->translate(0, height);
        m_pageCanvas->rotate(90);
        break;
    case GTK_PAGE_ORIENTATION_REVERSE_PORTRAIT:
        m_pageCanvas->translate(width, height);
        m_pageCanvas->scale(-1, -1);
        break;
    case GTK_PAGE_ORIENTATION_REVERSE_LANDSCAPE:
        m_pageCanvas->translate(width, 0);
        m_pageCanvas->rotate(90);
        m_pageCanvas->scale(-1, 1);
        break;
    case GTK_PAGE_ORIENTATION_PORTRAIT:
    default:
        break;
    }
}

void WebPrintOperationGtk::getRowsAndColumnsOfPagesPerSheet(size_t& rows, size_t& columns)
{
    switch (m_numberUp) {
    default:
        columns = 1;
        rows = 1;
        break;
    case 2:
        columns = 2;
        rows = 1;
        break;
    case 4:
        columns = 2;
        rows = 2;
        break;
    case 6:
        columns = 3;
        rows = 2;
        break;
    case 9:
        columns = 3;
        rows = 3;
        break;
    case 16:
        columns = 4;
        rows = 4;
        break;
    }
}

void WebPrintOperationGtk::getPositionOfPageInSheet(size_t rows, size_t columns, int& x, int&y)
{
    switch (m_numberUpLayout) {
    case GTK_NUMBER_UP_LAYOUT_LEFT_TO_RIGHT_TOP_TO_BOTTOM:
        x = m_pagePosition % columns;
        y = (m_pagePosition / columns) % rows;
        break;
    case GTK_NUMBER_UP_LAYOUT_LEFT_TO_RIGHT_BOTTOM_TO_TOP:
        x = m_pagePosition % columns;
        y = rows - 1 - (m_pagePosition / columns) % rows;
        break;
    case GTK_NUMBER_UP_LAYOUT_RIGHT_TO_LEFT_TOP_TO_BOTTOM:
        x = columns - 1 - m_pagePosition % columns;
        y = (m_pagePosition / columns) % rows;
        break;
    case GTK_NUMBER_UP_LAYOUT_RIGHT_TO_LEFT_BOTTOM_TO_TOP:
        x = columns - 1 - m_pagePosition % columns;
        y = rows - 1 - (m_pagePosition / columns) % rows;
        break;
    case GTK_NUMBER_UP_LAYOUT_TOP_TO_BOTTOM_LEFT_TO_RIGHT:
        x = (m_pagePosition / rows) % columns;
        y = m_pagePosition % rows;
        break;
    case GTK_NUMBER_UP_LAYOUT_TOP_TO_BOTTOM_RIGHT_TO_LEFT:
        x = columns - 1 - (m_pagePosition / rows) % columns;
        y = m_pagePosition % rows;
        break;
    case GTK_NUMBER_UP_LAYOUT_BOTTOM_TO_TOP_LEFT_TO_RIGHT:
        x = (m_pagePosition / rows) % columns;
        y = rows - 1 - m_pagePosition % rows;
        break;
    case GTK_NUMBER_UP_LAYOUT_BOTTOM_TO_TOP_RIGHT_TO_LEFT:
        x = columns - 1 - (m_pagePosition / rows) % columns;
        y = rows - 1 - m_pagePosition % rows;
        break;
    }
}

void WebPrintOperationGtk::prepareContextToDraw()
{
    if (m_numberUp < 2) {
        double left = gtk_page_setup_get_left_margin(m_pageSetup.get(), GTK_UNIT_INCH);
        double top = gtk_page_setup_get_top_margin(m_pageSetup.get(), GTK_UNIT_INCH);
        if (m_scale != 1.0)
            m_pageCanvas->scale(m_scale, m_scale);
        rotatePageIfNeeded();
        m_pageCanvas->translate(left * m_xDPI, top * m_yDPI);
        return;
    }

    rotatePageIfNeeded();

    // Multiple pages per sheet.
    double marginLeft = gtk_page_setup_get_left_margin(m_pageSetup.get(), GTK_UNIT_POINTS);
    double marginRight = gtk_page_setup_get_right_margin(m_pageSetup.get(), GTK_UNIT_POINTS);
    double marginTop = gtk_page_setup_get_top_margin(m_pageSetup.get(), GTK_UNIT_POINTS);
    double marginBottom = gtk_page_setup_get_bottom_margin(m_pageSetup.get(), GTK_UNIT_POINTS);

    double paperWidth = gtk_page_setup_get_paper_width(m_pageSetup.get(), GTK_UNIT_POINTS);
    double paperHeight = gtk_page_setup_get_paper_height(m_pageSetup.get(), GTK_UNIT_POINTS);

    size_t rows, columns;
    getRowsAndColumnsOfPagesPerSheet(rows, columns);

    GtkPageOrientation orientation = gtk_page_setup_get_orientation(m_pageSetup.get());
    double pageWidth = 0, pageHeight = 0;
    switch (orientation) {
    case GTK_PAGE_ORIENTATION_PORTRAIT:
    case GTK_PAGE_ORIENTATION_REVERSE_PORTRAIT:
        pageWidth = paperWidth - (marginLeft + marginRight);
        pageHeight = paperHeight - (marginTop + marginBottom);
        m_pageCanvas->translate(marginLeft, marginTop);
        break;
    case GTK_PAGE_ORIENTATION_LANDSCAPE:
    case GTK_PAGE_ORIENTATION_REVERSE_LANDSCAPE:
        pageWidth = paperWidth - (marginTop + marginBottom);
        pageHeight = paperHeight - (marginLeft + marginRight);
        m_pageCanvas->translate(marginTop, marginLeft);

        size_t tmp = columns;
        columns = rows;
        rows = tmp;
        break;
    }

    int x, y;
    getPositionOfPageInSheet(rows, columns, x, y);

    switch (m_numberUp) {
    case 4:
    case 9:
    case 16: {
        double scaleX = pageWidth / (columns * paperWidth);
        double scaleY = pageHeight / (rows * paperHeight);
        double scale = std::min(scaleX, scaleY);

        double stepX = paperWidth * (scaleX / scale);
        double stepY = paperHeight * (scaleY / scale);

        double width = gtk_page_setup_get_page_width(m_pageSetup.get(), GTK_UNIT_INCH) * m_xDPI;
        double height = gtk_page_setup_get_page_height(m_pageSetup.get(), GTK_UNIT_INCH) * m_yDPI;

        double offsetX, offsetY;
        if (marginLeft + marginRight > 0) {
            offsetX = marginLeft * (stepX - width) / (marginLeft + marginRight);
            offsetY = marginTop * (stepY - height) / (marginTop + marginBottom);
        } else {
            offsetX = (stepX - width) / 2.0;
            offsetY = (stepY - height) / 2.0;
        }

        m_pageCanvas->scale(scale, scale);
        m_pageCanvas->translate(x * stepX + offsetX, y * stepY + offsetY);
        if (m_scale != 1.0)
            m_pageCanvas->scale(m_scale, m_scale);
        break;
    }
    case 2:
    case 6: {
        double scaleX = pageHeight / (columns * paperWidth);
        double scaleY = pageWidth / (rows * paperHeight);
        double scale = std::min(scaleX, scaleY);

        double stepX = paperWidth * (scaleX / scale);
        double stepY = paperHeight * (scaleY / scale);

        double offsetX = ((stepX - paperWidth) / 2.0 * columns) - marginRight;
        double offsetY = ((stepY - paperHeight) / 2.0 * rows) + marginTop;

        m_pageCanvas->scale(scale, scale);
        m_pageCanvas->translate(y * paperHeight + offsetY, (columns - x) * paperWidth + offsetX);
        if (m_scale != 1.0)
            m_pageCanvas->scale(m_scale, m_scale);
        m_pageCanvas->rotate(-90);
        break;
    }
    default:
        break;
    }
}

void WebPrintOperationGtk::renderPage(int pageNumber)
{
    SkPictureRecorder recorder;
    startPage(recorder);
    m_pageCanvas->save();

    prepareContextToDraw();

    // WebPrint Phase 1: optionally dump the element id -> page map (the basis
    // for target-counter) for testing/inspection.
    if (pageNumber == 0) {
        // The embedder names the file per print job (`zwebkit-target-pages-file`);
        // the environment variable remains an operator debug sink.
        const char* dumpPath = gtk_print_settings_get(m_printSettings.get(), "zwebkit-target-pages-file");
        if (!dumpPath)
            dumpPath = getenv("WEBPRINT_TARGET_PAGES_FILE");
        if (dumpPath) {
            const auto& pages = m_printContext->targetPages();
            FILE* file = fopen(dumpPath, "w");
            bool written = file;
            // Remove a partial map only if, when opened, the path itself named
            // the regular file written (not a device or a symlink). Checked
            // once: the directory is the embedder's, not shared.
            struct stat opened;
            struct stat named;
            bool removable = file && !fstat(fileno(file), &opened) && S_ISREG(opened.st_mode)
                && !lstat(dumpPath, &named) && named.st_dev == opened.st_dev && named.st_ino == opened.st_ino;
            for (auto it = pages.begin(); written && it != pages.end(); ++it)
                written = fprintf(file, "%s %u\n", it->key.utf8().data(), it->value) >= 0;
            if (file && fclose(file))
                written = false;
            if (!written) {
                // A partial map would give wrong page numbers: fail the job.
                if (removable)
                    remove(dumpPath);
                RELEASE_LOG_ERROR(Printing, "Could not write the target-counter page map");
                m_pageMapWriteFailed = true;
            }
        }
    }

    // WebPrint: measure-only pass (target-counter pass 1). The page map is
    // already dumped above; skip content/margin/footnote painting and emit a
    // blank page so the page count stays accurate.
    if (m_targetPagesOnly) {
        m_pageCanvas->restore();
        endPage(recorder);
        return;
    }

    double pageWidth = gtk_page_setup_get_page_width(m_pageSetup.get(), GTK_UNIT_INCH) * m_xDPI;
    WebCore::GraphicsContextSkia graphicsContext(*m_pageCanvas, WebCore::RenderingMode::Unaccelerated, WebCore::RenderingPurpose::Unspecified);
    m_printContext->spoolPage(graphicsContext, pageNumber, pageWidth / m_scale);

    // Paint margin boxes/footnotes in page-device coordinates, unaffected by
    // the content's print scale (the legacy transform path is kept for
    // rotation/N-up, which the engine does not use).
    bool useIdentityMarginSpace = m_numberUp < 2 && !m_needsRotation;
    if (useIdentityMarginSpace) {
        m_pageCanvas->save();
        m_pageCanvas->resetMatrix();
    }

    // WebPrint M3: paint the page's CSS margin boxes (@page { @top-* .. }) into
    // the page margins, driven by the parsed stylesheet (see PrintContext).
    if (m_printContext->frame() && m_printContext->frame()->settings().webPrintPagedMedia()) {
        using namespace WebCore;
        double marginLeftPx = gtk_page_setup_get_left_margin(m_pageSetup.get(), GTK_UNIT_INCH) * m_xDPI;
        double marginTopPx = gtk_page_setup_get_top_margin(m_pageSetup.get(), GTK_UNIT_INCH) * m_yDPI;
        double marginRightPx = gtk_page_setup_get_right_margin(m_pageSetup.get(), GTK_UNIT_INCH) * m_xDPI;
        double marginBottomPx = gtk_page_setup_get_bottom_margin(m_pageSetup.get(), GTK_UNIT_INCH) * m_yDPI;
        double paperWidthPx = gtk_page_setup_get_paper_width(m_pageSetup.get(), GTK_UNIT_INCH) * m_xDPI;
        double paperHeightPx = gtk_page_setup_get_paper_height(m_pageSetup.get(), GTK_UNIT_INCH) * m_yDPI;
        // Supply the painter's exact points-per-layout-unit so the test dump can
        // check pitch in the same units the note was drawn in. Do it before
        // footnotesForPage(), which emits the dump on its first call.
        if (m_printContext->pageCount() > 0) {
            const auto& layoutPageRect = m_printContext->pageRect(pageNumber);
            if (layoutPageRect.width() > 0 && m_yDPI > 0) {
                float layoutToDevice = static_cast<float>((paperWidthPx - marginLeftPx - marginRightPx) / layoutPageRect.width());
                m_printContext->setPointsPerLayoutUnit(layoutToDevice * static_cast<float>(72.0 / m_yDPI));
            }
        }
        // `counter(pages)` is the total number of pages in the document, not the
        // size of the selected print range.
        auto boxes = m_printContext->marginBoxesForPage(pageNumber, m_printContext->pageCount());
        auto footnotes = m_printContext->footnotesForPage(pageNumber);
        if (!boxes.isEmpty() || !footnotes.isEmpty()) {
            GraphicsContextStateSaver stateSaver(graphicsContext);
            if (!useIdentityMarginSpace)
                graphicsContext.translate(-static_cast<float>(marginLeftPx), -static_cast<float>(marginTopPx));

            const float contentTop = marginTopPx;
            const float contentHeight = paperHeightPx - marginTopPx - marginBottomPx;
            const float midTop = marginTopPx * 0.5f;
            const float midBottom = paperHeightPx - marginBottomPx * 0.5f;
            auto topBandY = [&](const PrintContext::MarginBox& box) {
                if (box.verticalAlign == "top"_s)
                    return static_cast<float>(marginTopPx * 0.25);
                if (box.verticalAlign == "bottom"_s)
                    return static_cast<float>(marginTopPx * 0.75);
                return midTop;
            };
            auto bottomBandY = [&](const PrintContext::MarginBox& box) {
                if (box.verticalAlign == "top"_s)
                    return static_cast<float>(paperHeightPx - marginBottomPx * 0.75);
                if (box.verticalAlign == "bottom"_s)
                    return static_cast<float>(paperHeightPx - marginBottomPx * 0.25);
                return midBottom;
            };
            const float midLeft = marginLeftPx * 0.5f;
            const float midRight = paperWidthPx - marginRightPx * 0.5f;
            const float topRightCornerX = paperWidthPx - marginRightPx * 0.5f;

            // In vertical writing the page's inline axis runs top-to-bottom, so
            // the top/bottom margin boxes set their text vertically too (the
            // side boxes already rotate). Horizontal pages are unchanged.
            const bool pageVertical = !m_printContext->pageWritingMode().isHorizontal();
            const float bandRadians = pageVertical ? 1.5707963f : 0.0f;

            enum class Anchor { Left, Center, Right };
            auto resolveAnchor = [&](const PrintContext::MarginBox& box, Anchor fallback) {
                if (box.textAlign == "left"_s || box.textAlign == "start"_s)
                    return Anchor::Left;
                if (box.textAlign == "right"_s || box.textAlign == "end"_s)
                    return Anchor::Right;
                if (box.textAlign == "center"_s)
                    return Anchor::Center;
                return fallback;
            };
            const float contentLeft = marginLeftPx;
            const float contentRight = paperWidthPx - marginRightPx;
            const float third = (contentRight - contentLeft) / 3.0f;

            auto makeFont = [&](float cssSize, const String& familyValue, float weightValue, const String& styleValue) {
                float size = (cssSize > 0 ? cssSize : 12.0f) * m_yDPI / 96.0f;
                String family = familyValue;
                if (auto comma = family.find(','); comma != notFound)
                    family = family.left(comma);
                family = family.trim(isASCIIWhitespace<UChar>);
                if (family.length() >= 2 && (family[0] == '"' || family[0] == '\'') && family[family.length() - 1] == family[0])
                    family = family.substring(1, family.length() - 2);
                FontCascadeDescription description;
                description.setOneFamily(family.isEmpty() ? AtomString("Helvetica"_s) : AtomString(family));
                if (weightValue > 0)
                    description.setWeight(FontSelectionValue(weightValue));
                if (styleValue.startsWithIgnoringASCIICase("italic"_s)
                    || styleValue.startsWithIgnoringASCIICase("oblique"_s))
                    description.setIsItalic(true);
                description.setSpecifiedSize(size);
                description.setComputedSize(size);
                FontCascade font(WTF::move(description));
                font.update(nullptr);
                return font;
            };

            auto drawBox = [&](PrintContext::MarginBox box, float left, float right, float y, Anchor fallback, float radians, bool clipRegion, float maxLength) {
                if (box.text.isEmpty())
                    return;
                Anchor anchor = resolveAnchor(box, fallback);
                // Resolve the used box width (CSS px -> device px; min-width wins
                // over max-width per CSS 2.1 10.4).
                float cssToDeviceX = static_cast<float>(m_xDPI) / 96.0f;
                // Plan 011: pick the layout for this box's used width.
                if (!box.layouts.isEmpty()) {
                    float targetWidth = box.width > 0 ? box.width
                        : ((maxLength > 0 ? maxLength : (right - left)) / cssToDeviceX);
                    if (box.maxWidth > 0 && targetWidth > box.maxWidth)
                        targetWidth = box.maxWidth;
                    if (box.minWidth > 0 && targetWidth < box.minWidth)
                        targetWidth = box.minWidth;
                    const PrintContext::RunningLayout* chosen = nullptr;
                    float bestDistance = std::numeric_limits<float>::max();
                    for (auto& layout : box.layouts) {
                        float distance = std::abs(layout.width - targetWidth);
                        if (distance < bestDistance
                            || (distance == bestDistance && layout.width <= targetWidth)) {
                            chosen = &layout;
                            bestDistance = distance;
                        }
                    }
                    if (!chosen)
                        chosen = &box.layouts.last();
                    if (chosen) {
                        box.runs = chosen->runs;
                        box.flowRuns = chosen->flowRuns;
                        box.background = chosen->background;
                        box.backgroundWidth = chosen->backgroundWidth;
                        box.backgroundHeight = chosen->backgroundHeight;
                        box.nestedBoxes = chosen->nestedBoxes;
                        box.renderer = chosen->renderer;
                        box.contentWidth = chosen->contentWidth;
                        box.contentHeight = chosen->contentHeight;
                        box.reflowable = chosen->reflowable;
                    }
                }
                if ((box.width > 0 || box.minWidth > 0 || box.maxWidth > 0) && (right - left) > 0) {
                    float usedW = box.width > 0 ? box.width * cssToDeviceX : (right - left);
                    if (box.maxWidth > 0 && usedW > box.maxWidth * cssToDeviceX)
                        usedW = box.maxWidth * cssToDeviceX;
                    if (box.minWidth > 0 && usedW < box.minWidth * cssToDeviceX)
                        usedW = box.minWidth * cssToDeviceX;
                    // Place the (sized) box using the box type's alignment, then
                    // let text-align position the text within it.
                    if (usedW > 0) {
                        if (fallback == Anchor::Right)
                            left = right - usedW;
                        else if (fallback == Anchor::Center) {
                            float center = (left + right) / 2.0f;
                            left = center - usedW / 2.0f;
                            right = center + usedW / 2.0f;
                        } else
                            right = left + usedW;
                        // The declared width is also the wrap length.
                        maxLength = usedW;
                    }
                }
                float x = anchor == Anchor::Left ? left : (anchor == Anchor::Right ? right : (left + right) / 2.0f);
                float fpx = box.fontSize > 0 ? box.fontSize : 12.0f; // CSS px (~9pt)
                double fontSize = fpx * m_yDPI / 96.0;
                String family = box.fontFamily;
                if (auto comma = family.find(','); comma != notFound)
                    family = family.left(comma);
                family = family.trim(isASCIIWhitespace<UChar>);
                if (family.length() >= 2 && (family[0] == '"' || family[0] == '\'') && family[family.length() - 1] == family[0])
                    family = family.substring(1, family.length() - 2);
                FontCascade font = makeFont(fpx, family, box.fontWeight, box.fontStyle);

                // Background/border boxes always paint (positioned or flowed).
                // Wide running content is scaled to fit; the same factor is
                // used for the background boxes and for text runs so they stay
                // registered with each other.
                float scaleX = static_cast<float>(m_xDPI) / 96.0f;
                float scaleY = static_cast<float>(m_yDPI) / 96.0f;
                float rootWidth = box.backgroundWidth * scaleX;
                float rootHeight = box.backgroundHeight * scaleY;
                float contentWidth = std::max(rootWidth, box.contentWidth * scaleX);
                float fitScale = 1.0f;
                if (maxLength > 0 && contentWidth > maxLength + 1.0f)
                    fitScale = maxLength / contentWidth;
                // Plan 010: a reflowed subtree can be taller than the margin
                // band; scale it down to fit rather than spilling into the page
                // content. Corners are excluded (their band is a side margin).
                float bandHeight = 0;
                if (box.name.startsWith("top"_s))
                    bandHeight = marginTopPx;
                else if (box.name.startsWith("bottom"_s))
                    bandHeight = marginBottomPx;
                if (bandHeight > 0) {
                    float fullHeight = std::max(box.backgroundHeight, box.contentHeight) * scaleY;
                    if (fullHeight > bandHeight)
                        fitScale = std::min(fitScale, bandHeight / fullHeight);
                }
                if (!box.runs.isEmpty() && !box.nestedBoxes.isEmpty()) {
                    float rootLeft = anchor == Anchor::Center ? -rootWidth / 2.0f
                        : (anchor == Anchor::Right ? -rootWidth : 0.0f);
                    float rootTop = -rootHeight / 2.0f;
                    GraphicsContextStateSaver saver(graphicsContext);
                    if (clipRegion)
                        graphicsContext.clip(FloatRect(left - 1.0f, -10000.0f, (right - left) + 2.0f, paperHeightPx + 20000.0f));
                    graphicsContext.translate(x, y);
                    if (radians)
                        graphicsContext.rotate(radians);
                    if (fitScale != 1.0f)
                        graphicsContext.scale(fitScale);
                    for (auto& nested : box.nestedBoxes) {
                        float boxLeft = rootLeft + nested.x * scaleX;
                        float boxTop = rootTop + nested.y * scaleY;
                        float boxWidth = nested.width * scaleX;
                        float boxHeight = nested.height * scaleY;
                        if (nested.background.isValid() && nested.background.isVisible())
                            graphicsContext.fillRect(FloatRect(boxLeft, boxTop, boxWidth, boxHeight), nested.background);
                        auto fillBorder = [&](float bx, float by, float bw, float bh, const Color& color) {
                            if (color.isValid() && bw > 0 && bh > 0)
                                graphicsContext.fillRect(FloatRect(bx, by, bw, bh), color);
                        };
                        float top = nested.borderTop * scaleY;
                        float bottom = nested.borderBottom * scaleY;
                        float leftBorder = nested.borderLeft * scaleX;
                        float rightBorder = nested.borderRight * scaleX;
                        fillBorder(boxLeft, boxTop, boxWidth, top, nested.borderTopColor);
                        fillBorder(boxLeft, boxTop + boxHeight - bottom, boxWidth, bottom, nested.borderBottomColor);
                        fillBorder(boxLeft, boxTop, leftBorder, boxHeight, nested.borderLeftColor);
                        fillBorder(boxLeft + boxWidth - rightBorder, boxTop, rightBorder, boxHeight, nested.borderRightColor);
                    }
                }
                // Positioned text is exact. A running element wider than the
                // band is scaled uniformly to fit instead of falling back to
                // lossy flow wrapping. (Re-layout at the box width would
                // reflow the text; scaling preserves the subtree's fidelity:
                // gradients, images, transforms and exact positions.)
                // Prefer painting the running element's render subtree: this
                // carries gradients, background images, transforms and exact
                // layout in one path.
                bool hasPositionedRuns = !box.runs.isEmpty() && box.runs.first().positioned;
                bool subtreeFits = maxLength <= 0 || contentWidth <= maxLength + 1.0f;
                // Plan 009: reflow plain wide running content at the box width
                // instead of uniformly shrinking the whole subtree. Fidelity
                // content (gradients, transforms, nested boxes) keeps scaling.
                bool reflow = box.reflowable && hasPositionedRuns && !subtreeFits
                    && radians == 0 && !box.name.contains("-corner"_s)
                    && !box.flowRuns.isEmpty();
                if (box.renderer && !reflow) {
                    float rootLeft = anchor == Anchor::Center ? -rootWidth / 2.0f
                        : (anchor == Anchor::Right ? -rootWidth : 0.0f);
                    float rootTop = -rootHeight / 2.0f;
                    GraphicsContextStateSaver saver(graphicsContext);
                    if (clipRegion)
                        graphicsContext.clip(FloatRect(left - 1.0f, -10000.0f, (right - left) + 2.0f, paperHeightPx + 20000.0f));
                    graphicsContext.translate(x, y);
                    if (radians)
                        graphicsContext.rotate(radians);
                    if (fitScale != 1.0f)
                        graphicsContext.scale(fitScale);
                    graphicsContext.translate(rootLeft, rootTop);
                    // The renderer paints in CSS px; convert to device px.
                    graphicsContext.scale(FloatSize(scaleX, scaleY));
                    auto absoluteRect = box.renderer->absoluteBoundingBoxRect();
                    auto paintOffset = LayoutPoint(-absoluteRect.x(), -absoluteRect.y());
                    PaintInfo backgroundInfo(graphicsContext, LayoutRect::infiniteRect(), PaintPhase::BlockBackground,
                        PaintBehavior::SkipSelectionHighlight, nullptr, nullptr, nullptr, box.renderer);
                    box.renderer->paint(backgroundInfo, paintOffset);
                    PaintInfo childBackgroundInfo(graphicsContext, LayoutRect::infiniteRect(), PaintPhase::ChildBlockBackgrounds,
                        PaintBehavior::SkipSelectionHighlight, nullptr, nullptr, nullptr, box.renderer);
                    box.renderer->paint(childBackgroundInfo, paintOffset);
                    PaintInfo foregroundInfo(graphicsContext, LayoutRect::infiniteRect(), PaintPhase::Foreground,
                        PaintBehavior::SkipSelectionHighlight, nullptr, nullptr, nullptr, box.renderer);
                    box.renderer->paint(foregroundInfo, paintOffset);
                    return;
                }
                if (hasPositionedRuns && !reflow) {
                    float rootLeft = anchor == Anchor::Center ? -rootWidth / 2.0f
                        : (anchor == Anchor::Right ? -rootWidth : 0.0f);
                    float rootTop = -rootHeight / 2.0f;
                    GraphicsContextStateSaver saver(graphicsContext);
                    if (clipRegion)
                        graphicsContext.clip(FloatRect(left - 1.0f, -10000.0f, (right - left) + 2.0f, paperHeightPx + 20000.0f));
                    graphicsContext.translate(x, y);
                    if (radians)
                        graphicsContext.rotate(radians);
                    if (fitScale != 1.0f)
                        graphicsContext.scale(fitScale);
                    if (box.background.isValid() && box.background.isVisible())
                        graphicsContext.fillRect(FloatRect(rootLeft, rootTop, rootWidth, rootHeight), box.background);
                    for (auto& run : box.runs) {
                        if (run.lineBreak)
                            continue;
                        if (run.image) {
                            graphicsContext.drawImage(*run.image,
                                FloatRect(rootLeft + run.x * scaleX, rootTop + run.y * scaleY,
                                    run.imageWidth * scaleX, run.imageHeight * scaleY));
                            continue;
                        }
                        FontCascade runFont = makeFont(run.fontSize, run.family, run.fontWeight, run.fontStyle);
                        graphicsContext.setFillColor(run.color.isValid() ? run.color : Color::black);
                        float baseline = rootTop + (run.y + run.fontSize * 0.8f) * scaleY;
                        runFont.drawText(graphicsContext, TextRun(run.text),
                            FloatPoint(rootLeft + run.x * scaleX, baseline));
                    }
                    return;
                }
                const auto& flowRuns = reflow ? box.flowRuns : box.runs;
                if (!flowRuns.isEmpty()) {
                    // Styled runs (content: element(name)): wrap across runs,
                    // keeping each segment's font and colour.
                    struct Segment {
                        String text;
                        RefPtr<Image> image;
                        float imageHeight { 0 };
                        unsigned fontIndex { 0 };
                        Color color;
                        float x { 0 };
                        float width { 0 };
                    };
                    struct Line {
                        Vector<Segment> segments;
                        float width { 0 };
                        float maxFontSize { 0 };
                    };
                    Vector<FontCascade> runFonts;
                    Vector<float> runSizes;
                    for (auto& run : flowRuns) {
                        runFonts.append(makeFont(run.fontSize, run.family, run.fontWeight, run.fontStyle));
                        runSizes.append((run.fontSize > 0 ? run.fontSize : fpx) * static_cast<float>(m_yDPI) / 96.0f);
                    }
                    Vector<Line> lines;
                    Line currentLine;
                    bool lineHasContent = false;
                    for (unsigned fi = 0; fi < flowRuns.size(); ++fi) {
                        auto& run = flowRuns[fi];
                        if (run.lineBreak) {
                            if (lineHasContent) {
                                lines.append(WTF::move(currentLine));
                                currentLine = Line { };
                                lineHasContent = false;
                            }
                            continue;
                        }
                        Vector<String> words;
                        unsigned wordStart = 0;
                        for (unsigned i = 0; i <= run.text.length(); ++i) {
                            if (i == run.text.length() || isASCIIWhitespace(run.text[i])) {
                                if (i > wordStart)
                                    words.append(run.text.substring(wordStart, i - wordStart));
                                wordStart = i + 1;
                            }
                        }
                        if (run.image) {
                            float scale = static_cast<float>(m_xDPI) / 96.0f;
                            float imageWidth = std::max(1.0f, run.imageWidth * scale);
                            float imageHeight = std::max(1.0f, run.imageHeight * scale);
                            float spaceWidth = lineHasContent ? static_cast<float>(runSizes[fi]) * 0.25f : 0;
                            if (lineHasContent && maxLength > 0 && currentLine.width + spaceWidth + imageWidth > maxLength) {
                                lines.append(WTF::move(currentLine));
                                currentLine = Line { };
                                lineHasContent = false;
                                spaceWidth = 0;
                            }
                            float x = currentLine.width + spaceWidth;
                            currentLine.segments.append(Segment { String { }, run.image, imageHeight, fi, Color { }, x, imageWidth });
                            currentLine.width = x + imageWidth;
                            currentLine.maxFontSize = std::max(currentLine.maxFontSize, std::max(imageHeight, runSizes[fi]));
                            lineHasContent = true;
                            continue;
                        }
                        for (auto& word : words) {
                            float wordWidth = runFonts[fi].width(TextRun(word));
                            float spaceWidth = lineHasContent ? runFonts[fi].width(TextRun(String { " "_s })) : 0;
                            if (lineHasContent && maxLength > 0 && currentLine.width + spaceWidth + wordWidth > maxLength) {
                                lines.append(WTF::move(currentLine));
                                currentLine = Line { };
                                lineHasContent = false;
                                spaceWidth = 0;
                            }
                            float x = currentLine.width + spaceWidth;
                            currentLine.segments.append(Segment { word, nullptr, 0, fi, run.color, x, wordWidth });
                            currentLine.width = x + wordWidth;
                            currentLine.maxFontSize = std::max(currentLine.maxFontSize, runSizes[fi]);
                            lineHasContent = true;
                        }
                    }
                    if (!currentLine.segments.isEmpty())
                        lines.append(WTF::move(currentLine));

                    float totalHeight = 0;
                    for (auto& line : lines)
                        totalHeight += line.maxFontSize * 1.2f;
                    float startBaseline = 0;
                    if (!lines.isEmpty())
                        startBaseline = -(totalHeight - lines[0].maxFontSize * 1.2f) / 2.0f + lines[0].maxFontSize * 0.35f;

                    // Reflow fits the width by construction. If the block is
                    // taller than the margin band, scale it uniformly only to
                    // fit the height (never shrink the width back).
                    float bandHeight = 0;
                    if (box.name.startsWith("top"_s))
                        bandHeight = marginTopPx;
                    else if (box.name.startsWith("bottom"_s))
                        bandHeight = marginBottomPx;
                    float heightScale = 1.0f;
                    if (reflow && bandHeight > 0 && totalHeight > bandHeight) {
                        heightScale = bandHeight / totalHeight;
                        RELEASE_LOG(Printing, "WebPrint element() reflow: scaling %.2f to fit the margin band", heightScale);
                    }

                    GraphicsContextStateSaver saver(graphicsContext);
                    if (clipRegion)
                        graphicsContext.clip(FloatRect(left - 1.0f, -10000.0f, (right - left) + 2.0f, paperHeightPx + 20000.0f));
                    graphicsContext.translate(x, y);
                    if (radians)
                        graphicsContext.rotate(radians);
                    if (heightScale != 1.0f)
                        graphicsContext.scale(heightScale);
                    float scaleX = static_cast<float>(m_xDPI) / 96.0f;
                    float scaleY = static_cast<float>(m_yDPI) / 96.0f;
                    float rootWidth = box.backgroundWidth * scaleX;
                    float rootHeight = box.backgroundHeight * scaleY;
                    float rootLeft = anchor == Anchor::Center ? -rootWidth / 2.0f
                        : (anchor == Anchor::Right ? -rootWidth : 0.0f);
                    float rootTop = -rootHeight / 2.0f;
                    if (box.background.isValid() && box.background.isVisible()) {
                        float backgroundWidth = reflow
                            ? (maxLength > 0 ? maxLength : rootWidth) : rootWidth;
                        float backgroundHeight = reflow ? totalHeight : rootHeight;
                        float backgroundLeft = reflow
                            ? (anchor == Anchor::Center ? -backgroundWidth / 2.0f
                                : (anchor == Anchor::Right ? -backgroundWidth : 0.0f))
                            : rootLeft;
                        float backgroundTop = reflow ? -totalHeight / 2.0f : rootTop;
                        graphicsContext.fillRect(FloatRect(backgroundLeft, backgroundTop,
                            backgroundWidth, backgroundHeight), box.background);
                    }
                    for (auto& nested : box.nestedBoxes) {
                        float boxLeft = rootLeft + nested.x * scaleX;
                        float boxTop = rootTop + nested.y * scaleY;
                        float boxWidth = nested.width * scaleX;
                        float boxHeight = nested.height * scaleY;
                        if (nested.background.isValid() && nested.background.isVisible())
                            graphicsContext.fillRect(FloatRect(boxLeft, boxTop, boxWidth, boxHeight), nested.background);
                        auto fillBorder = [&](float bx, float by, float bw, float bh, const Color& color) {
                            if (color.isValid() && bw > 0 && bh > 0)
                                graphicsContext.fillRect(FloatRect(bx, by, bw, bh), color);
                        };
                        float top = nested.borderTop * scaleY;
                        float bottom = nested.borderBottom * scaleY;
                        float leftBorder = nested.borderLeft * scaleX;
                        float rightBorder = nested.borderRight * scaleX;
                        fillBorder(boxLeft, boxTop, boxWidth, top, nested.borderTopColor);
                        fillBorder(boxLeft, boxTop + boxHeight - bottom, boxWidth, bottom, nested.borderBottomColor);
                        fillBorder(boxLeft, boxTop, leftBorder, boxHeight, nested.borderLeftColor);
                        fillBorder(boxLeft + boxWidth - rightBorder, boxTop, rightBorder, boxHeight, nested.borderRightColor);
                    }
                    float yCursor = startBaseline;
                    for (auto& line : lines) {
                        float originX = anchor == Anchor::Center ? -line.width / 2.0f
                            : (anchor == Anchor::Right ? -line.width : 0.0f);
                        for (auto& segment : line.segments) {
                            if (segment.image) {
                                graphicsContext.drawImage(*segment.image,
                                    FloatRect(originX + segment.x, yCursor - segment.imageHeight, segment.width, segment.imageHeight));
                                continue;
                            }
                            graphicsContext.setFillColor(segment.color.isValid() ? segment.color : Color::black);
                            runFonts[segment.fontIndex].drawText(graphicsContext, TextRun(segment.text),
                                FloatPoint(originX + segment.x, yCursor));
                        }
                        yCursor += line.maxFontSize * 1.2f;
                    }
                    return;
                }

                // Greedy line breaking within the band's inline extent. A
                // rotated band advances its lines along the rotated y axis, so
                // the same code wraps vertical margin boxes too.
                struct Line {
                    String text;
                    float width { 0 };
                };
                Vector<Line> lines;
                if (maxLength > 0 && !box.text.isEmpty()) {
                    Vector<String> words;
                    unsigned wordStart = 0;
                    for (unsigned i = 0; i <= box.text.length(); ++i) {
                        if (i == box.text.length() || isASCIIWhitespace(box.text[i])) {
                            if (i > wordStart)
                                words.append(box.text.substring(wordStart, i - wordStart));
                            wordStart = i + 1;
                        }
                    }
                    String current;
                    float currentWidth = 0;
                    float spaceWidth = font.width(TextRun(String { " "_s }));
                    for (auto& word : words) {
                        float wordWidth = font.width(TextRun(word));
                        if (current.isEmpty()) {
                            current = word;
                            currentWidth = wordWidth;
                        } else if (currentWidth + spaceWidth + wordWidth <= maxLength) {
                            current = makeString(current, ' ', word);
                            currentWidth += spaceWidth + wordWidth;
                        } else {
                            lines.append(Line { current, currentWidth });
                            current = word;
                            currentWidth = wordWidth;
                        }
                    }
                    if (!current.isEmpty())
                        lines.append(Line { current, currentWidth });
                }
                if (lines.isEmpty())
                    lines.append(Line { box.text, font.width(TextRun(box.text)) });

                float lineHeight = static_cast<float>(fontSize) * 1.2f;
                float startBaseline = static_cast<float>(fontSize) * 0.35f
                    - static_cast<float>(lines.size() - 1) * lineHeight / 2.0f;
                GraphicsContextStateSaver saver(graphicsContext);
                if (clipRegion)
                    graphicsContext.clip(FloatRect(left - 1.0f, -10000.0f, (right - left) + 2.0f, paperHeightPx + 20000.0f));
                graphicsContext.translate(x, y);
                if (radians)
                    graphicsContext.rotate(radians);
                graphicsContext.setFillColor(box.color.isValid() ? box.color : Color::black);
                for (unsigned lineIndex = 0; lineIndex < lines.size(); ++lineIndex) {
                    auto& line = lines[lineIndex];
                    float originX = anchor == Anchor::Center ? -line.width / 2.0f
                        : (anchor == Anchor::Right ? -line.width : 0.0f);
                    font.drawText(graphicsContext, TextRun(line.text),
                        FloatPoint(originX, startBaseline + static_cast<float>(lineIndex) * lineHeight));
                }
            };

            for (auto& box : boxes) {
                const auto& name = box.name;
                if (name.endsWith("-left"_s)) {
                    bool bottom = name.startsWith("bottom"_s);
                    drawBox(box, contentLeft, contentLeft + third, bottom ? bottomBandY(box) : topBandY(box), Anchor::Left, bandRadians, true, third);
                } else if (name.endsWith("-center"_s)) {
                    bool bottom = name.startsWith("bottom"_s);
                    drawBox(box, contentLeft + third, contentLeft + 2.0f * third, bottom ? bottomBandY(box) : topBandY(box), Anchor::Center, bandRadians, true, third);
                } else if (name.endsWith("-right"_s)) {
                    bool bottom = name.startsWith("bottom"_s);
                    drawBox(box, contentLeft + 2.0f * third, contentRight, bottom ? bottomBandY(box) : topBandY(box), Anchor::Right, bandRadians, true, third);
                } else if (name == "top-left-corner"_s)
                    drawBox(box, midLeft, midLeft, topBandY(box), Anchor::Center, bandRadians, false, marginLeftPx);
                else if (name == "top-right-corner"_s)
                    drawBox(box, topRightCornerX, topRightCornerX, topBandY(box), Anchor::Center, bandRadians, false, marginRightPx);
                else if (name == "bottom-left-corner"_s)
                    drawBox(box, midLeft, midLeft, bottomBandY(box), Anchor::Center, bandRadians, false, marginLeftPx);
                else if (name == "bottom-right-corner"_s)
                    drawBox(box, topRightCornerX, topRightCornerX, bottomBandY(box), Anchor::Center, bandRadians, false, marginRightPx);
                else if (name == "left-top"_s)
                    drawBox(box, midLeft, midLeft, contentTop + contentHeight / 6.0f, Anchor::Center, -1.5707963f, false, contentHeight);
                else if (name == "left-middle"_s)
                    drawBox(box, midLeft, midLeft, contentTop + contentHeight / 2.0f, Anchor::Center, -1.5707963f, false, contentHeight);
                else if (name == "left-bottom"_s)
                    drawBox(box, midLeft, midLeft, contentTop + contentHeight * 5.0f / 6.0f, Anchor::Center, -1.5707963f, false, contentHeight);
                else if (name == "right-top"_s)
                    drawBox(box, midRight, midRight, contentTop + contentHeight / 6.0f, Anchor::Center, 1.5707963f, false, contentHeight);
                else if (name == "right-middle"_s)
                    drawBox(box, midRight, midRight, contentTop + contentHeight / 2.0f, Anchor::Center, 1.5707963f, false, contentHeight);
                else if (name == "right-bottom"_s)
                    drawBox(box, midRight, midRight, contentTop + contentHeight * 5.0f / 6.0f, Anchor::Center, 1.5707963f, false, contentHeight);
            }

            // WebPrint: footnotes (`float: footnote`) at the bottom of the page.
            if (!footnotes.isEmpty()) {
                float lineH = 14.0f * m_yDPI / 96.0f;
                graphicsContext.setStrokeColor(Color::black);
                graphicsContext.setStrokeThickness(0.5f);
                if (!pageVertical) {
                    // Paint the same stored lines the solver measured. The
                    // painter must not re-wrap or re-truncate: changing the
                    // line model here would desynchronise reservation and ink.
                    const auto& layoutPageRect = m_printContext->pageRect(pageNumber);
                    float layoutToDevice = layoutPageRect.width() > 0
                        ? (contentRight - contentLeft) / layoutPageRect.width() : 1.0f;
                    float contentBottom = static_cast<float>(paperHeightPx - marginBottomPx);
                    bool fallback = m_printContext->footnoteReflowFallback();
                    // Supported path: start in the reserved band left by the
                    // shortened page rect. Fallback: use the bottom margin.
                    float usableBottom = fallback
                        ? contentBottom
                        : contentTop + layoutPageRect.height() * layoutToDevice;
                    float totalHeight = 0;
                    for (auto& fn : footnotes)
                        totalHeight += fn.lines.size() * fn.lineSpacing * layoutToDevice;
                    float startY = usableBottom;
                    float footnoteScale = 1.0f;
                    // The footer margin top is also the fallback clip: the
                    // scale is expected to fit, so only a 1px rounding clip is
                    // allowed. A larger clip could hide text instead of
                    // shrinking it.
                    float footerTop = static_cast<float>(paperHeightPx - marginBottomPx * 0.5f) - 2.0f;
                    if (fallback) {
                        // Fallback: the available band is contentBottom..footerTop
                        // (the bottom margin). Shrink the stored line model to fit
                        // instead of growing upwards past the content box: scale
                        // the font and the line advance together so the note keeps
                        // its line breaks. There is no minimum scale: a very long
                        // unsupported-shape note may be tiny, but it stays on the
                        // page and its words remain for supported bottom margins
                        // (>= 8.5 mm). Below that the first line is scaled into
                        // the real band and the tail is truncated at footerTop.
                        // A tiny scale would be unreadable; log it so the
                        // limitation is visible.
                        float marginBottomPt = static_cast<float>(marginBottomPx * 72.0 / m_yDPI);
                        // Tolerate float rounding in the CSS mm -> device -> pt
                        // round trip so an exact 8.5 mm margin counts as supported.
                        bool supportedMargin = marginBottomPt + 0.01f >= 8.5f * 72.0f / 25.4f;
                        float band = footerTop - contentBottom;
                        if (!supportedMargin)
                            RELEASE_LOG(Printing, "WebPrint footnote fallback: bottom margin %.1fpt is below the supported 8.5mm; the note tail will be truncated", marginBottomPt);
                        // For a supported margin the note is scaled to the real
                        // band. Flooring `available` at lineH here would leave a
                        // single-line note unscaled, so the footerTop check below
                        // would drop its only line at exactly 8.5 mm. The floor is
                        // only needed below the supported margin, where the tail is
                        // truncated; it must not drop the first line as well.
                        float available = supportedMargin ? band : std::max(lineH, band);
                        if (available > 0 && totalHeight > available) {
                            footnoteScale = std::min(1.0f, available / totalHeight);
                            RELEASE_LOG(Printing, "WebPrint footnote fallback: scaling note to %.2f (%.0f%% of the margin band)", footnoteScale, footnoteScale * 100.0f);
                            startY = contentBottom;
                        }
                        if (!supportedMargin && band > 0) {
                            // The floor above bounds the truncation point, but a
                            // short note scaled only to lineH can still fail the
                            // footerTop check and disappear entirely. Scale the
                            // first line down to the real band so the note keeps
                            // at least one line; later lines still truncate.
                            float firstLine = 0;
                            for (auto& fn : footnotes) {
                                if (!fn.lines.isEmpty()) {
                                    firstLine = fn.lineSpacing * layoutToDevice;
                                    break;
                                }
                            }
                            if (firstLine > 0)
                                footnoteScale = std::min(footnoteScale, band / firstLine);
                        }
                    }
                    graphicsContext.drawLine(FloatPoint(contentLeft, startY - 4.0f),
                        FloatPoint(contentRight, startY - 4.0f));
                    GraphicsContextStateSaver saver(graphicsContext);
                    if (!fallback)
                        graphicsContext.clip(FloatRect(contentLeft, usableBottom,
                            contentRight - contentLeft, std::max(0.0f, contentBottom - usableBottom)));
                    else
                        graphicsContext.clip(FloatRect(contentLeft, 0,
                            contentRight - contentLeft, footerTop + 1.0f));
                    bool loggedTruncation = false;
                    for (auto& fn : footnotes) {
                        if (fn.lines.isEmpty())
                            continue;
                        float cssSize = (fn.paintFontSize > 0 ? fn.paintFontSize
                            : (fn.marker.fontSize > 0 ? fn.marker.fontSize : 12.0f)) * footnoteScale;
                        FontCascade font = makeFont(cssSize * layoutToDevice * 96.0f / m_yDPI,
                            fn.marker.fontFamily, fn.marker.fontWeight, fn.marker.fontStyle);
                        float ascent = font.metricsOfPrimaryFont().ascent();
                        float lineAdvance = fn.lineSpacing * footnoteScale * layoutToDevice;
                        graphicsContext.setFillColor(fn.marker.color.isValid() ? fn.marker.color : Color::black);
                        float lineTop = startY;
                        bool truncated = false;
                        for (auto& line : fn.lines) {
                            // pdftotext ignores clip paths, so a graphics clip
                            // cannot hide a tail below footerTop. Drop the
                            // trailing lines from the painted model instead.
                            if (fallback && lineTop + lineAdvance > footerTop + 0.01f) {
                                truncated = true;
                                break;
                            }
                            // Plan 013 P2: draw the measured styled runs, so the
                            // note keeps inline bold/italic/colour. Widths come
                            // from the same wrap, never re-measured here.
                            // P2b: author left inset offsets the line start.
                            // Plan 013: order the runs by bidi level (UAX#9 L2)
                            // before placing them. Logical order is only correct
                            // when every run shares the base direction; a phrase
                            // split across runs (bold/italic inside Arabic) must
                            // be reversed within its level.
                            bool noteRtl = fn.rtl;
                            int baseLevel = noteRtl ? 1 : 0;
                            Vector<unsigned> order;
                            Vector<int> levels;
                            order.reserveInitialCapacity(line.size());
                            levels.reserveInitialCapacity(line.size());
                            int maxLevel = 0;
                            for (auto& run : line) {
                                int level = run.rtl ? 1 : (baseLevel == 1 ? 2 : 0);
                                levels.append(level);
                                maxLevel = std::max(maxLevel, level);
                                order.append(order.size());
                            }
                            for (int level = maxLevel; level >= 1; --level) {
                                size_t i = 0;
                                while (i < order.size()) {
                                    if (levels[order[i]] < level) {
                                        ++i;
                                        continue;
                                    }
                                    size_t j = i;
                                    while (j < order.size() && levels[order[j]] >= level)
                                        ++j;
                                    std::reverse(order.begin() + i, order.begin() + j);
                                    i = j;
                                }
                            }
                            float totalWidth = 0;
                            for (auto& run : line)
                                totalWidth += run.width * layoutToDevice * footnoteScale;
                            float x = noteRtl
                                ? contentRight - fn.insetRight * layoutToDevice - totalWidth
                                : contentLeft + fn.insetLeft * layoutToDevice;
                            for (auto index : order) {
                                auto& run = line[index];
                                float advance = run.width * layoutToDevice * footnoteScale;
                                if (run.image) {
                                    // Plan 013 P2c: the wrap sized the image to
                                    // the line box; draw it on the baseline.
                                    float imageW = run.imageWidth * layoutToDevice * footnoteScale;
                                    float imageH = run.imageHeight * layoutToDevice * footnoteScale;
                                    graphicsContext.drawImage(*run.image,
                                        FloatRect(x, lineTop + ascent - imageH, imageW, imageH));
                                    x += advance;
                                    continue;
                                }
                                float runSize = (run.fontSize > 0 ? run.fontSize : cssSize / footnoteScale)
                                    * footnoteScale * layoutToDevice * 96.0f / m_yDPI;
                                FontCascade runFont = makeFont(runSize,
                                    run.family.isEmpty() ? fn.marker.fontFamily : run.family,
                                    run.fontWeight, run.fontStyle);
                                graphicsContext.setFillColor(run.color.isValid() ? run.color : Color::black);
                                runFont.drawText(graphicsContext,
                                    TextRun(run.text, 0, 0, ExpansionBehavior::defaultBehavior(),
                                        run.rtl ? TextDirection::RTL : TextDirection::LTR),
                                    FloatPoint(x, lineTop + ascent));
                                x += advance;
                            }
                            lineTop += lineAdvance;
                        }
                        startY = lineTop;
                        if (truncated && !loggedTruncation) {
                            // Keep going: a later note with a smaller line
                            // advance may still fit above footerTop.
                            RELEASE_LOG(Printing, "WebPrint footnote fallback: truncated note tail at the footer (bottom margin below 8.5 mm)");
                            loggedTruncation = true;
                        }
                    }
                } else {
                    // Vertical writing: the footnote area is the block-end
                    // margin (left for vertical-rl, right for vertical-lr) and
                    // its lines run along the inline axis (top to bottom).
                    bool verticalRl = m_printContext->pageWritingMode().isBlockFlipped();
                    float separatorX = verticalRl ? contentLeft - 1.0f : contentRight + 1.0f;
                    graphicsContext.drawLine(FloatPoint(separatorX, contentTop), FloatPoint(separatorX, contentTop + contentHeight));
                    unsigned index = 0;
                    for (auto& fn : footnotes) {
                        PrintContext::MarginBox footnoteBox = fn.marker;
                        footnoteBox.text = makeString(footnoteBox.text, fn.text);
                        float lineX = verticalRl ? contentLeft - (index + 1) * lineH
                                                 : contentRight + (index + 1) * lineH;
                        drawBox(footnoteBox, lineX, lineX, contentTop, Anchor::Left, 1.5707963f, false, contentHeight);
                        ++index;
                    }
                }

                // Plan 014: the call is generated inline content now, placed by
                // layout (plan 014 step 3). Painting it here would duplicate the
                // marker, so this block is intentionally empty. Dropped notes
                // hide their call element in PrintContext::computeFootnotes().
            }
        }
    }

    if (useIdentityMarginSpace)
        m_pageCanvas->restore();

    m_pageCanvas->restore();
    endPage(recorder);
}

gboolean WebPrintOperationGtk::printPagesIdle(gpointer userData)
{
    auto* data = static_cast<PrintPagesData*>(userData);
    data->incrementPageSequence();
    if (data->isDone || data->printOperation->m_pageMapWriteFailed)
        return FALSE;

    data->printOperation->renderPage(data->pageNumber);
    return TRUE;
}

void WebPrintOperationGtk::printPagesIdleDone(gpointer userData)
{
    std::unique_ptr<PrintPagesData> data(static_cast<PrintPagesData*>(userData));
    if (data->mainLoop)
        g_main_loop_quit(data->mainLoop.get());

    data->printOperation->printPagesDone();
}

void WebPrintOperationGtk::printPagesDone()
{
    m_printPagesIdleId = 0;
    if (m_pageMapWriteFailed) {
        m_pages.clear();
        printDone(nullptr, WebCore::ResourceError(API::Error::webKitPrintErrorDomain(), API::Error::Print::Generic,
            frameURL(), "Could not write the target-counter page map"_s));
        return;
    }
    endPrint();
}

void WebPrintOperationGtk::printDone(RefPtr<WebCore::FragmentedSharedBuffer>&& buffer, WebCore::ResourceError&& error)
{
    if (m_printPagesIdleId)
        g_source_remove(m_printPagesIdleId);
    m_printPagesIdleId = 0;

    // Print finished or failed, notify the UI process that we are done if the page hasn't been closed.
    if (m_completionHandler)
        m_completionHandler(WTF::move(buffer), WTF::move(error));
}

void WebPrintOperationGtk::print(double xDPI, double yDPI)
{
    ASSERT(m_printContext);

    auto data = makeUnique<PrintPagesData>(this);
    if (!data->isValid) {
        printDone(nullptr, invalidPageRangeToPrint(frameURL()));
        return;
    }

    m_xDPI = xDPI;
    m_yDPI = yDPI;

    // Make sure the print pages idle has more priority than IPC messages comming from
    // the IO thread, so that the EndPrinting message is always handled once the print
    // operation has finished. See https://bugs.webkit.org/show_bug.cgi?id=122801.
    unsigned idlePriority = m_printMode == PrintInfo::PrintMode::Sync ? G_PRIORITY_DEFAULT - 10 : G_PRIORITY_DEFAULT_IDLE + 10;
    GMainLoop* mainLoop = data->mainLoop.get();
    m_printPagesIdleId = g_idle_add_full(idlePriority, printPagesIdle, data.release(), printPagesIdleDone);
    if (m_printMode == PrintInfo::PrintMode::Sync) {
        ASSERT(mainLoop);
        g_main_loop_run(mainLoop);
    }
}

} // namespace WebKit
