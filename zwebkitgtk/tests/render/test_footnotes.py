#!/usr/bin/env python3
"""CSS GCPM footnotes: parsing, pseudo-elements, page-bottom layout and space
reservation (the note body is painted in a reserved band above the footer)."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from _common import Checker, gtk_init, pdf_page_texts, pdf_text, write  # noqa: E402
from pypdf import PdfReader  # noqa: E402


def main():
    import re
    import subprocess

    gtk_init()
    from _driver import WebKitEngine

    work = tempfile.mkdtemp(prefix="wp_fn_")
    dump_path = os.path.join(work, "footnote-dump.txt")
    # The WebProcess reads this at spawn time; set it before the first render.
    os.environ["ZWEBKIT_FOOTNOTE_DUMP"] = dump_path
    c = Checker("footnotes")
    meta = {}

    def read_dump():
        records = []
        meta.clear()
        try:
            with open(dump_path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    if line.startswith("meta "):
                        parts = line.split()
                        if len(parts) >= 3:
                            meta[parts[1]] = parts[2]
                        continue
                    parts = line.rstrip("\n").split(" ", 4)
                    if len(parts) < 5:
                        continue
                    records.append({"page": int(parts[0]), "reserved": float(parts[1]),
                                    "line_spacing": float(parts[2]), "lines": int(parts[3]),
                                    "text": parts[4]})
        except OSError:
            pass
        return records

    def first_page_words(pdf):
        xml = subprocess.run(["pdftotext", "-bbox", pdf, "-"], capture_output=True,
                             text=True, timeout=30).stdout.split("</page>", 1)[0]
        words = []
        for m in re.finditer(
                r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)"[^>]*>([^<]+)</word>',
                xml):
            words.append({"x0": float(m.group(1)), "y0": float(m.group(2)),
                          "x1": float(m.group(3)), "y1": float(m.group(4)),
                          "text": m.group(5)})
        return words

    def page_words(pdf):
        xml = subprocess.run(["pdftotext", "-bbox", pdf, "-"], capture_output=True,
                             text=True, timeout=30).stdout
        pages = []
        for chunk in xml.split("</page>"):
            words = []
            for m in re.finditer(
                    r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)"[^>]*>([^<]+)</word>',
                    chunk):
                words.append({"x0": float(m.group(1)), "y0": float(m.group(2)),
                              "x1": float(m.group(3)), "y1": float(m.group(4)),
                              "text": m.group(5)})
            if words:
                pages.append(words)
        return pages

    fn = write(os.path.join(work, "fn.html"),
               '<style>body{font-family:sans-serif}</style>'
               '<body><p>Text<span style="float:footnote">FOOTNOTE</span> more</p></body>')
    out = os.path.join(work, "fn.pdf")
    try:
        WebKitEngine().render(fn, out)
        c.check("float: footnote parses and renders", "FOOTNOTE" in pdf_text(out))
    except Exception as e:  # noqa: BLE001
        c.check("float: footnote parses and renders", False, str(e))

    # The solver must stop at the real content bottom: a single page with one
    # footnote stays one page (previously emitted an empty second page).
    onepage = write(os.path.join(work, "onepage.html"),
                    '<style>@page{size:A4;margin:20mm}</style>'
                    '<body><p>Text<span style="float:footnote">FOOTNOTE</span> more</p></body>')
    onepage_out = os.path.join(work, "onepage.pdf")
    try:
        WebKitEngine().render(onepage, onepage_out)
        reader = PdfReader(onepage_out)
        first_text = reader.pages[0].extract_text() or ""
        c.check("single-page footnote document stays one page",
                len(reader.pages) == 1 and "FOOTNOTE" in first_text,
                f"pages={len(reader.pages)}")
    except Exception as e:  # noqa: BLE001
        c.check("single-page footnote document stays one page", False, str(e))

    # A page-height wrapper (html, body and the content div all height:100%)
    # must not add a blank trailing page: the solver bounds by ink, not by
    # block-box bottoms.
    wrapper = write(os.path.join(work, "wrapper.html"),
                    '<style>@page{size:A4;margin:20mm}'
                    'html,body{height:100%;margin:0}'
                    '.wrap{height:100%}body{font-family:sans-serif}</style>'
                    '<body><div class="wrap">Text<span style="float:footnote">WRAPNOTE</span> more</div></body>')
    wrapper_out = os.path.join(work, "wrapper.pdf")
    try:
        WebKitEngine().render(wrapper, wrapper_out)
        reader = PdfReader(wrapper_out)
        wrapper_text = pdf_text(wrapper_out)
        c.check("page-height wrapper stays one page",
                len(reader.pages) == 1 and "WRAPNOTE" in wrapper_text,
                f"pages={len(reader.pages)} note={'WRAPNOTE' in wrapper_text}")
    except Exception as e:  # noqa: BLE001
        c.check("page-height wrapper stays one page", False, str(e))

    # A full page of text plus a footnote must keep its last word and must not
    # gain a blank trailing page.
    full_para = "<p>fullpage body text words fill the content box</p>"
    fullpage = write(os.path.join(work, "fullpage.html"),
                     '<style>@page{size:A4;margin:20mm}'
                     'html,body{height:100%;margin:0}'
                     'body{font-family:sans-serif}</style>'
                     '<body><div style="height:100%">' + full_para * 26
                     + '<p>LASTWORDFULLPAGE<span style="float:footnote">FULLPAGENOTE</span></p>'
                     + '</div></body>')
    fullpage_out = os.path.join(work, "fullpage.pdf")
    try:
        WebKitEngine(timeout=120).render(fullpage, fullpage_out)
        reader = PdfReader(fullpage_out)
        pages = [p for p in pdf_text(fullpage_out).split("\f") if p.strip()]
        c.check("full-page document with footnote keeps last word and no blank page",
                len(reader.pages) == len(pages) and pages
                and "LASTWORDFULLPAGE" in pages[-1] and "FULLPAGENOTE" in pages[-1],
                f"pages={len(reader.pages)} nonempty={len(pages)} "
                f"last_word={pages[-1].find('LASTWORDFULLPAGE') if pages else None}")
    except Exception as e:  # noqa: BLE001
        c.check("full-page document with footnote keeps last word and no blank page", False, str(e))

    # A background-only page-height wrapper is not ink. The footnote call/text
    # is a sibling outside the wrapper, so the wrapper supplies no ink at all;
    # the document stays one page only because backgrounds are not ink.
    bgwrap = write(os.path.join(work, "bgwrap.html"),
                   '<style>@page{size:A4;margin:20mm}'
                   'html,body{height:100%;margin:0}'
                   '.wrap{height:100%;background:#dddddd}'
                   'body{font-family:sans-serif}</style>'
                   '<body><div class="wrap"></div>'
                   '<p style="position:absolute;top:10px">Body call'
                   '<span style="float:footnote">BGWRAPNOTE</span></p></body>')
    bgwrap_out = os.path.join(work, "bgwrap.pdf")
    try:
        WebKitEngine().render(bgwrap, bgwrap_out)
        reader = PdfReader(bgwrap_out)
        bg_text = pdf_text(bgwrap_out)
        c.check("background-only page-height wrapper stays one page",
                len(reader.pages) == 1 and "BGWRAPNOTE" in bg_text
                and "Body call" in bg_text,
                f"pages={len(reader.pages)} note={'BGWRAPNOTE' in bg_text}")
    except Exception as e:  # noqa: BLE001
        c.check("background-only page-height wrapper stays one page", False, str(e))

    # Hidden text in a page-height wrapper must not count as ink. The hidden
    # block is absolute at the wrapper bottom, so counting it would add a page.
    hidden = write(os.path.join(work, "hidden.html"),
                   '<style>@page{size:A4;margin:20mm}'
                   'html,body{height:100%;margin:0}'
                   'body{font-family:sans-serif}</style>'
                   '<body><div style="height:100%;position:relative">'
                   '<p>Visible call<span style="float:footnote">HIDDENNOTE</span></p>'
                   '<div style="visibility:hidden;position:absolute;bottom:0">'
                   'HIDDENTEXT</div></div></body>')
    hidden_out = os.path.join(work, "hidden.pdf")
    try:
        WebKitEngine().render(hidden, hidden_out)
        reader = PdfReader(hidden_out)
        hidden_text = pdf_text(hidden_out)
        c.check("hidden text is not ink",
                len(reader.pages) == 1 and "HIDDENNOTE" in hidden_text
                and "HIDDENTEXT" not in hidden_text,
                f"pages={len(reader.pages)} hidden={'HIDDENTEXT' in hidden_text}")
    except Exception as e:  # noqa: BLE001
        c.check("hidden text is not ink", False, str(e))

    # A footnote call just inside the initial page boundary oscillates between
    # reserved and unreserved slices (the solver cannot converge). The tall
    # empty block makes the page-rounded base rects two pages while the ink
    # bound is under one page, so the bounded-slice branch must win. The meta
    # flag makes the branch itself observable.
    ncpage = write(os.path.join(work, "nonconverge.html"),
                   '<style>@page{size:A4;margin:20mm}'
                   'html,body{height:100%;margin:0}body{font-family:sans-serif}</style>'
                   '<body><p>FIRSTPAGE</p><div style="height:840px"></div>'
                   '<p>BOUNDARYCALL<span style="float:footnote">BOUNDARYNOTE '
                   + " ".join(f"NONCONVWORD{i}" for i in range(1, 41))
                   + '</span></p><div style="height:400px"></div></body>')
    ncpage_out = os.path.join(work, "nonconverge.pdf")
    try:
        WebKitEngine(timeout=120).render(ncpage, ncpage_out)
        records = read_dump()
        reader = PdfReader(ncpage_out)
        pages = [p for p in pdf_text(ncpage_out).split("\f") if p.strip()]
        page_h = float(reader.pages[0].mediabox.height)
        content_bottom = page_h - 20.0 * 72.0 / 25.4
        footer_top = page_h - 20.0 * 72.0 / 25.4 * 0.5 - 2.0
        note_words = [w for w in first_page_words(ncpage_out) if w["text"] == "BOUNDARYNOTE"]
        c.check("non-convergence is observable",
                meta.get("nonconverged") == "1"
                and len(reader.pages) == 1 and len(pages) == 1
                and "FIRSTPAGE" in pages[0] and "BOUNDARYCALL" in pages[0]
                and pdf_text(ncpage_out).count("BOUNDARYNOTE") == 1
                and records and records[0]["page"] == 1
                and note_words
                and min(w["y0"] for w in note_words) >= content_bottom - 1.0
                and max(w["y1"] for w in note_words) <= footer_top + 1.0,
                f"meta={meta} pages={len(reader.pages)} nonempty={len(pages)} "
                f"note_y0={min((w['y0'] for w in note_words), default=None)} "
                f"content_bottom={content_bottom:.1f} "
                f"note_y1={max((w['y1'] for w in note_words), default=None)} footer_top={footer_top:.1f}")
    except Exception as e:  # noqa: BLE001
        c.check("non-convergence is observable", False, str(e))

    # Replaced content is ink: the image is on a later page and the call text is
    # on the first page. Removing RenderReplaced handling must collapse the
    # document to one page (the image page would no longer count as ink).
    img_png = ("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhK"
               "mMIQAAAABJRU5ErkJggg==")
    imgdoc = write(os.path.join(work, "image.html"),
                   '<style>@page{size:A4;margin:20mm}body{margin:0;font-family:sans-serif}</style>'
                   f'<body><p>Image call<span style="float:footnote">IMAGENOTE</span></p>'
                   f'<img src="data:image/png;base64,{img_png}" '
                   'style="display:block;margin-top:1100px;width:400px;height:400px"></body>')
    img_out = os.path.join(work, "image.pdf")
    try:
        WebKitEngine(timeout=120).render(imgdoc, img_out)
        reader = PdfReader(img_out)
        with open(img_out, "rb") as f:
            has_image = b"/Image" in f.read()
        img_pages = [p for p in pdf_text(img_out).split("\f") if p.strip()]
        c.check("image-only later page isolates RenderReplaced",
                len(reader.pages) == 2 and has_image
                and img_pages and "IMAGENOTE" in img_pages[0],
                f"pages={len(reader.pages)} image={has_image} "
                f"page1={img_pages[0][:40] if img_pages else None}")
    except Exception as e:  # noqa: BLE001
        c.check("image-only later page isolates RenderReplaced", False, str(e))

    # A positioned box after the first page is content too. Bounding the solver
    # to normal flow would drop it, so the footnote call makes the solver run
    # and both pages must survive.
    later = write(os.path.join(work, "later.html"),
                  '<style>@page{size:A4;margin:20mm}</style>'
                  '<body><p>PAGEONEBODY</p>'
                  '<div style="position:absolute;top:1200px">PAGETWOFLOAT</div>'
                  '<p>Note call<span style="float:footnote">LATERNOTE</span></p></body>')
    later_out = os.path.join(work, "later.pdf")
    try:
        WebKitEngine(timeout=120).render(later, later_out)
        page_texts = [p for p in pdf_text(later_out).split("\f") if p.strip()]
        c.check("positioned content on a later page survives",
                len(page_texts) == 2 and "PAGETWOFLOAT" in page_texts[1],
                f"pages={len(page_texts)} page2={page_texts[1][:60] if len(page_texts) > 1 else ''}")
    except Exception as e:  # noqa: BLE001
        c.check("positioned content on a later page survives", False, str(e))

    pe = write(os.path.join(work, "pe.html"),
               '<style>a::footnote-call{content:"*";}'
               'p::footnote-marker{content:"[FN]";}body{font-family:sans-serif}</style>'
               '<body><p>text <a href="#">ref</a></p></body>')
    out2 = os.path.join(work, "pe.pdf")
    try:
        WebKitEngine().render(pe, out2)
        c.check("footnote pseudo-elements parse", "text" in pdf_text(out2))
    except Exception as e:  # noqa: BLE001
        c.check("footnote pseudo-elements parse", False, str(e))

    # P21: ::footnote-call / ::footnote-marker content and style must apply.
    p21 = write(os.path.join(work, "p21.html"),
                '<style>@page{size:A4;margin:20mm}'
                '::footnote-call{content:"*";}'
                '::footnote-marker{content:"[" counter(footnote) "] ";font-weight:bold;}'
                'body{font-family:sans-serif}</style>'
                '<body><p>Bodyword<span style="float:footnote">Footnoteword</span>.</p></body>')
    out4 = os.path.join(work, "p21.pdf")
    try:
        WebKitEngine().render(p21, out4)
        t4 = pdf_text(out4)
        c.check("footnote pseudo content applies (P21)", "[1]" in t4 and "*" in t4,
                t4.replace("\n", " ")[:80])
    except Exception as e:  # noqa: BLE001
        c.check("footnote pseudo content applies (P21)", False, str(e))

    # The call marker must sit at the inline reference point, after the
    # preceding text, not at the content-box left edge.
    call = write(os.path.join(work, "call.html"),
                 '<style>@page{size:A4;margin:20mm}'
                 '::footnote-call{content:"CALLMARK"}'
                 '::footnote-marker{content:"NOTEMARK "}'
                 'body{font-family:sans-serif}</style>'
                 '<body><p>CALLHERE <span style="float:footnote">NOTE</span> tail</p></body>')
    call_out = os.path.join(work, "call.pdf")
    try:
        WebKitEngine().render(call, call_out)
        xml = subprocess.run(["pdftotext", "-bbox", call_out, "-"], capture_output=True,
                             text=True, timeout=30).stdout.split("</page>", 1)[0]
        # Plan 014: the call is inline content now, so assert the layout
        # invariant directly — the marker sits between the preceding text and
        # the following text, with no overlap on either side.
        words = []
        for m in re.finditer(r'<word xMin="([\d.]+)" yMin="[\d.]+" xMax="([\d.]+)"[^>]*>([^<]+)</word>',
                             xml):
            words.append((m.group(3), float(m.group(1)), float(m.group(2))))

        def find_box(needle):
            for text, x0, x1 in words:
                if needle in text:
                    return (x0, x1, text)
            return None

        here, mark, tail = find_box("CALLHERE"), find_box("CALLMARK"), find_box("tail")
        c.check("call marker sits between the surrounding text",
                here and mark and tail
                and mark[0] >= here[1] - 1.0 and mark[1] <= tail[0] + 1.0,
                f"here={here} mark={mark} tail={tail}")
    except Exception as e:  # noqa: BLE001
        c.check("call marker x matches CALLMARK", False, str(e))

    # Long footnotes wrap and grow upwards instead of being clipped/overlapping.
    long_words = " ".join(f"W{i}" for i in range(1, 61))
    longfn = write(os.path.join(work, "longfn.html"),
                   '<style>@page{size:A5;margin:15mm}body{font-family:sans-serif}</style>'
                   f'<body><p>Body<span style="float:footnote">FNSTART {long_words} FNLONGEND</span>.</p></body>')
    long_out = os.path.join(work, "longfn.pdf")
    try:
        WebKitEngine().render(longfn, long_out)
        lt = pdf_text(long_out)
        c.check("long footnote is not clipped",
                "FNSTART" in lt and "FNLONGEND" in lt, lt.replace("\n", " ")[:80])
    except Exception as e:  # noqa: BLE001
        c.check("long footnote is not clipped", False, str(e))

    # The measured line model and the painter must agree: the dump's line count
    # equals the number of painted baselines for the note, and its text is the
    # same text the painter drew.
    try:
        page_h = float(PdfReader(long_out).pages[0].mediabox.height)
        note_words = [w for w in first_page_words(long_out) if w["y0"] > page_h * 0.5]
        ys = sorted(w["y0"] for w in note_words)
        line_tops = []
        previous = None
        for y in ys:
            if previous is None or y - previous > 2.0:
                line_tops.append(y)
            previous = y
        painted_lines = len(line_tops)
        pitches = [b - a for a, b in zip(line_tops, line_tops[1:]) if b - a > 1.0]
        painted_pitch = sorted(pitches)[len(pitches) // 2] if pitches else 0.0
        records = read_dump()
        rec = records[0] if records else None
        ppu = float(meta.get("points_per_layout_unit", 0.0))
        expected_pitch = rec["line_spacing"] * ppu if rec else 0.0
        dump_words = set(re.findall(r"[A-Za-z0-9]+", rec["text"])) if rec else set()
        painted_words = set(re.findall(r"[A-Za-z0-9]+", " ".join(w["text"] for w in note_words)))
        c.check("measured lines match painted lines",
                rec is not None and ppu > 0.0 and rec["lines"] == painted_lines and dump_words
                and dump_words <= painted_words
                and abs(painted_pitch - expected_pitch) <= 0.5
                and rec["lines"] * rec["line_spacing"] <= rec["reserved"] + 0.5,
                f"dump={rec} ppu={ppu} painted={painted_lines} pitch={painted_pitch:.2f} "
                f"expected_pitch={expected_pitch:.2f} missing_words={sorted(dump_words - painted_words)[:5]}")
    except Exception as e:  # noqa: BLE001
        c.check("measured lines match painted lines", False, str(e))

    # Phase B: the footnote is drawn at the bottom of the page, numbered, and
    # the inline copy is hidden. The body fills most of the page so its last
    # line sits near the note area; a top-of-page body would pass overlap
    # checks regardless.
    fb_para = "<p>Bodyword here filler line of text</p>"
    fb = write(os.path.join(work, "fb.html"),
               '<style>@page{size:A4;margin:20mm}body{font-family:sans-serif}</style>'
               '<body>' + fb_para * 23
               + '<p>Bodyword here<span style="float:footnote">Footnoteword text</span>.</p></body>')
    out3 = os.path.join(work, "fb.pdf")
    try:
        WebKitEngine(timeout=120).render(fb, out3)
        xml = subprocess.run(["pdftotext", "-bbox", out3, "-"], capture_output=True,
                             text=True, timeout=30).stdout.split("</page>", 1)[0]
        ys = {}
        for m in re.finditer(r'<word xMin="[\d.]+" yMin="([\d.]+)"[^>]*>(\w+)</word>', xml):
            ys.setdefault(m.group(2), float(m.group(1)))
        page_h = float(PdfReader(out3).pages[0].mediabox.height)
        c.check("footnote drawn near the page bottom",
                "Footnoteword" in ys and "Bodyword" in ys and ys["Footnoteword"] > page_h * 0.85,
                f"fn_y={ys.get('Footnoteword')} body_y={ys.get('Bodyword')} h={page_h:.0f}")
        c.check("inline footnote copy hidden",
                pdf_text(out3).count("Footnoteword") == 1,
                f"count={pdf_text(out3).count('Footnoteword')}")
        body_words = [w for w in first_page_words(out3) if w["text"] in ("Bodyword", "here")]
        note_words = [w for w in first_page_words(out3) if w["text"].startswith("Footnoteword")]
        note_top = min((w["y0"] for w in note_words), default=None)
        body_bottom = max((w["y1"] for w in body_words), default=None)
        c.check("footnote area does not overlap body content",
                note_top is not None and body_bottom is not None
                and note_top > body_bottom,
                f"note_y0={note_top} body_max_y1={body_bottom}")
        call_ys = [float(m.group(1)) for m in
                   re.finditer(r'<word xMin="[\d.]+" yMin="([\d.]+)"[^>]*>[^<]*1[^<]*</word>', xml)]
        c.check("call marker drawn near the reference",
                bool(call_ys) and body_bottom is not None and note_top is not None
                and any(y < note_top and abs(y - body_bottom) < 30.0 for y in call_ys),
                f"ys={call_ys} body_bottom={body_bottom} note_top={note_top}")
    except Exception as e:  # noqa: BLE001
        c.check("footnote drawn near the page bottom", False, str(e))

    # A supported note longer than the band continues on later pages instead
    # of losing its tail. The call marker stays on the first part only.
    cont_words = " ".join(f"CONT{i}w" for i in range(1, 151))
    cont = write(os.path.join(work, "continue.html"),
                 '<style>@page{size:A5;margin:20mm}body{font-family:sans-serif}</style>'
                 f'<body><p>Body<span style="float:footnote">CONTSTART {cont_words} CONTEND</span></p></body>')
    cont_out = os.path.join(work, "continue.pdf")
    try:
        WebKitEngine(timeout=180).render(cont, cont_out)
        pages = page_words(cont_out)
        whole = pdf_text(cont_out)
        page1 = " ".join(w["text"] for w in pages[0]) if pages else ""
        page2 = " ".join(w["text"] for w in pages[1]) if len(pages) > 1 else ""
        c.check("long note continues on the next page",
                len(pages) == 2
                and "CONTSTART" in page1 and "CONTEND" in page2
                and all(f"CONT{i}w" in whole for i in range(1, 151))
                and "1." not in page2 and "1" not in page2.split(),
                f"pages={len(pages)} start={'CONTSTART' in page1} "
                f"tail={'CONTEND' in page2} "
                f"call_on_cont={'1' in page2.split() or '1.' in page2}")
    except Exception as e:  # noqa: BLE001
        c.check("long note continues on the next page", False, str(e))

    # Continuation reserves space on the destination page: body content that
    # would otherwise sit at the bottom of page 2 is pushed, and the note part
    # lands below it without overlap.
    body_para = "<p>" + "lorem ipsum dolor sit amet " * 30 + "</p>"
    res_note = " ".join(f"RES{i}w" for i in range(1, 401))
    # the old print size of 16px: with it the page break is where the note does not touch the body (#77)
    res_html = ('<style>@page{size:A4;margin:20mm}body{font:12.8pt sans-serif}</style>'
                f'<body><p>RESBODY<span style="float:footnote">RESSTART {res_note} RESEND</span></p>'
                + body_para * 25 + '</body>')
    res_plain = ('<style>@page{size:A4;margin:20mm}body{font:12.8pt sans-serif}</style>'
                 '<body><p>RESBODY</p>' + body_para * 25 + '</body>')
    res_out = os.path.join(work, "continue-reserve.pdf")
    res_plain_out = os.path.join(work, "continue-reserve-plain.pdf")
    try:
        WebKitEngine(timeout=180).render(write(os.path.join(work, "continue-reserve.html"), res_html), res_out)
        WebKitEngine(timeout=180).render(write(os.path.join(work, "continue-reserve-plain.html"), res_plain), res_plain_out)
        pages_res = page_words(res_out)
        page2 = pages_res[1] if len(pages_res) > 1 else []
        body2 = [w for w in page2 if w["text"] in ("lorem", "ipsum", "dolor", "sit", "amet")]
        note2 = [w for w in page2 if w["text"].startswith("RES")]
        c.check("continuation reserves space on the next page",
                len(pages_res) > len(page_words(res_plain_out))
                and "RESEND" in pdf_text(res_out)
                and body2 and note2
                and min(w["y0"] for w in note2) > max(w["y1"] for w in body2),
                f"pages={len(pages_res)}/{len(page_words(res_plain_out))} "
                f"tail={'RESEND' in pdf_text(res_out)} body2={len(body2)} note2={len(note2)} "
                f"note_y0={min((w['y0'] for w in note2), default=None)} "
                f"body_y1={max((w['y1'] for w in body2), default=None)}")
    except Exception as e:  # noqa: BLE001
        c.check("continuation reserves space on the next page", False, str(e))

    # A call that reservation pushes across a page boundary is the existing
    # call-page non-convergence case: continuation must be disabled and the
    # bottom-margin fallback must keep the words without a duplicate call.
    push_note = " ".join(f"PUSH{i}w" for i in range(1, 151))
    push_html = ('<style>@page{size:A4;margin:20mm}body{font-family:sans-serif}</style>'
                 '<body><p>PUSHBODYSTART</p><div style="height:700px"></div>'
                 f'<p>PUSHBODYEND<span style="float:footnote">PUSHSTART {push_note} PUSHEND</span></p></body>')
    push_out = os.path.join(work, "continue-nonconverge.pdf")
    try:
        WebKitEngine(timeout=180).render(write(os.path.join(work, "continue-nonconverge.html"), push_html), push_out)
        read_dump()
        push_text = pdf_text(push_out)
        push_pages = page_words(push_out)
        c.check("non-convergent spill falls back",
                meta.get("nonconverged") == "1"
                and len(push_pages) == 1
                and "PUSHBODYEND" in push_text and "PUSHSTART" in push_text
                and "PUSHEND" in push_text
                and push_text.count("PUSHSTART") == 1,
                f"meta={meta} pages={len(push_pages)} body={'PUSHBODYEND' in push_text} "
                f"start={'PUSHSTART' in push_text} tail={'PUSHEND' in push_text}")
    except Exception as e:  # noqa: BLE001
        c.check("non-convergent spill falls back", False, str(e))

    # A note taller than the continuation cap is truncated; the capped tail
    # must not appear, and every painted part stays inside its page's content
    # box.
    many = " ".join(f"LONGWORD{i}xx" for i in range(1, 301))
    contain = write(os.path.join(work, "contain.html"),
                    '<style>@page{size:A5;margin:15mm}body{font-family:sans-serif}</style>'
                    f'<body><p>Body<span style="float:footnote">CONTAINSTART {many} CONTAINTAIL</span>.</p></body>')
    contain_out = os.path.join(work, "contain.pdf")
    try:
        WebKitEngine(timeout=180).render(contain, contain_out)
        records = read_dump()
        rec = records[0] if records else None
        page_h = float(PdfReader(contain_out).pages[0].mediabox.height)
        content_bottom = page_h - 15.0 * 72.0 / 25.4
        pages = page_words(contain_out)
        note_pages = [p for p in pages
                      if any(w["text"].startswith(("LONGWORD", "CONTAIN")) for w in p)]
        text = pdf_text(contain_out)
        c.check("note stays inside content box",
                rec is not None and "CONTAINSTART" in text and "CONTAINTAIL" not in text
                and 2 <= len(pages) <= 5 and note_pages
                and all(max(w["y1"] for w in p
                            if w["text"].startswith(("LONGWORD", "CONTAIN"))) <= content_bottom + 1.0
                        for p in note_pages),
                f"pages={len(pages)} note_pages={len(note_pages)} "
                f"bottom={content_bottom:.1f} tail={'CONTAINTAIL' in text}")
    except Exception as e:  # noqa: BLE001
        c.check("note stays inside content box", False, str(e))

    # A note that measures zero lines (empty body and empty marker) is dropped
    # entirely: it must vanish from both the note area and the call site.
    drop = write(os.path.join(work, "drop.html"),
                 '<style>@page{size:A5;margin:15mm}body{font-family:sans-serif}'
                 '#drop::footnote-call{content:"DROPCALL"}'
                 '#drop::footnote-marker{content:" "}</style>'
                 '<body><p>DROPBODY'
                 '<span style="float:footnote">DROPNOTE1</span>'
                 '<span id="drop" style="float:footnote"></span>'
                 '.</p></body>')
    drop_out = os.path.join(work, "drop.pdf")
    try:
        WebKitEngine(timeout=180).render(drop, drop_out)
        dtext = pdf_text(drop_out)
        records = read_dump()
        dump_text = " ".join(r["text"] for r in records)
        c.check("zero-line note has no call marker",
                "DROPNOTE1" in dump_text and "SECONDDROP" not in dump_text
                and "DROPCALL" not in dtext,
                f"first_note={'DROPNOTE1' in dump_text} second_note={'SECONDDROP' in dump_text} "
                f"call={'DROPCALL' in dtext} text={dtext.replace(chr(10), ' ')[:100]}")
    except Exception as e:  # noqa: BLE001
        c.check("zero-line note has no call marker", False, str(e))

    # Fallback painter (a block-level note cannot use the solver): the note must
    # shrink into the bottom margin instead of painting at full size. A note
    # whose full height is 1x-2x the margin band must scale, not clip.
    fall_words = " ".join(f"FALL{i}w" for i in range(1, 4))
    fallback = write(os.path.join(work, "fallback.html"),
                     '<style>@page{size:A5;margin:15mm}body{font-family:sans-serif}</style>'
                     f'<body><p>Body</p><div style="float:footnote">FALLBACKSTART {fall_words} FALLBACKEND</div></body>')
    fallback_out = os.path.join(work, "fallback.pdf")
    try:
        WebKitEngine(timeout=180).render(fallback, fallback_out)
        records = read_dump()
        rec = records[0] if records else None
        page_h = float(PdfReader(fallback_out).pages[0].mediabox.height)
        footer_top = page_h - 15.0 * 72.0 / 25.4 * 0.5 - 2.0 * 72.0 / 96.0
        note_words = [w for w in first_page_words(fallback_out) if w["text"].startswith("FALL")]
        line_tops = sorted({round(w["y0"], 1) for w in note_words})
        pitches = [b - a for a, b in zip(line_tops, line_tops[1:]) if b - a > 1.0]
        painted_pitch = min(pitches) if pitches else 0.0
        unshrunk_pitch = rec["line_spacing"] * 72.0 / 96.0 if rec else 0.0
        note_heights = sorted(w["y1"] - w["y0"] for w in note_words)
        note_word_height = note_heights[len(note_heights) // 2] if note_heights else 0.0
        body_words = [w for w in first_page_words(fallback_out) if w["text"] == "Body"]
        body_heights = sorted(w["y1"] - w["y0"] for w in body_words)
        unshrunk_word_height = body_heights[len(body_heights) // 2] if body_heights else 0.0
        c.check("fallback long note shrinks inside the margin",
                rec is not None and rec["lines"] >= 2 and note_words
                and max(w["y1"] for w in note_words) <= footer_top + 1.0
                and 0.0 < painted_pitch < unshrunk_pitch - 0.5
                and unshrunk_word_height > 0.0
                and note_word_height < unshrunk_word_height - 0.2,
                f"lines={rec['lines'] if rec else None} max_y="
                f"{max((w['y1'] for w in note_words), default=None):.1f} "
                f"footer_top={footer_top:.1f} pitch={painted_pitch:.1f} unshrunk={unshrunk_pitch:.1f} "
                f"word_h={note_word_height:.2f} unshrunk_h={unshrunk_word_height:.2f}")
    except Exception as e:  # noqa: BLE001
        c.check("fallback long note shrinks inside the margin", False, str(e))

    # A fallback note more than twice the margin band must shrink to fit; the
    # old 0.5 scale floor painted the tail below the media box.
    fall2_words = " ".join(f"FALL2{i}ww" for i in range(1, 31))
    fallback2 = write(os.path.join(work, "fallback2.html"),
                      '<style>@page{size:A5;margin:15mm}body{font-family:sans-serif}</style>'
                      f'<body><p>Body</p><div style="float:footnote">FALLBACK2START {fall2_words} FALLBACK2END</div></body>')
    fallback2_out = os.path.join(work, "fallback2.pdf")
    try:
        WebKitEngine(timeout=180).render(fallback2, fallback2_out)
        records = read_dump()
        rec = records[0] if records else None
        page_h = float(PdfReader(fallback2_out).pages[0].mediabox.height)
        footer_top = page_h - 15.0 * 72.0 / 25.4 * 0.5 - 2.0 * 72.0 / 96.0
        note_words = [w for w in first_page_words(fallback2_out)
                      if w["text"].startswith("FALL")]
        note_text = pdf_text(fallback2_out)
        line_tops = sorted({round(w["y0"], 1) for w in note_words})
        pitches = [b - a for a, b in zip(line_tops, line_tops[1:]) if b - a > 1.0]
        painted_pitch = min(pitches) if pitches else 0.0
        unshrunk_pitch = rec["line_spacing"] * 72.0 / 96.0 if rec else 0.0
        c.check("fallback >2x note stays on paper",
                rec is not None and 4 <= rec["lines"] <= 12
                and "FALLBACK2START" in note_text and "FALLBACK2END" in note_text
                and note_words and max(w["y1"] for w in note_words) <= footer_top + 1.0
                and 0.0 < painted_pitch < unshrunk_pitch - 0.5,
                f"lines={rec['lines'] if rec else None} max_y="
                f"{max((w['y1'] for w in note_words), default=None):.1f} "
                f"footer_top={footer_top:.1f} pitch={painted_pitch:.1f} unshrunk={unshrunk_pitch:.1f} "
                f"tail={'FALLBACK2END' in note_text}")
    except Exception as e:  # noqa: BLE001
        c.check("fallback >2x note stays on paper", False, str(e))

    # Below the supported 8.5 mm bottom margin the fallback band is narrower
    # than one line: the painter must truncate the line list at footerTop, not
    # rely on a clip path (pdftotext ignores clips). The tail word must vanish.
    fall3_words = " ".join(f"FALL3{i}w" for i in range(1, 31))
    fallback3 = write(os.path.join(work, "fallback3.html"),
                      '<style>@page{size:A5;margin:5mm}body{font-family:sans-serif}</style>'
                      f'<body><p>Body</p><div style="float:footnote">FALLBACK3START '
                      f'{fall3_words} FALLBACK3END</div></body>')
    fallback3_out = os.path.join(work, "fallback3.pdf")
    try:
        WebKitEngine(timeout=180).render(fallback3, fallback3_out)
        reader = PdfReader(fallback3_out)
        page_h = float(reader.pages[0].mediabox.height)
        footer_top = page_h - 5.0 * 72.0 / 25.4 * 0.5 - 2.0
        note_words = [w for w in first_page_words(fallback3_out) if w["text"].startswith("FALL")]
        note_text = pdf_text(fallback3_out)
        c.check("fallback 5 mm margin truncates explicitly",
                len(reader.pages) == 1 and note_words
                and max(w["y1"] for w in note_words) <= footer_top + 1.0
                and max(w["y1"] for w in note_words) <= page_h
                and "FALLBACK3END" not in note_text,
                f"pages={len(reader.pages)} "
                f"max_y={max((w['y1'] for w in note_words), default=None):.1f} "
                f"footer_top={footer_top:.1f} tail={'FALLBACK3END' in note_text} "
                f"words={len(note_words)}")
    except Exception as e:  # noqa: BLE001
        c.check("fallback 5 mm margin truncates explicitly", False, str(e))

    # At exactly the documented supported margin (8.5 mm) the note must still be
    # painted: `available` must be the real band, not floored to lineH, or the
    # footerTop check drops the note's only line.
    fall4_words = " ".join(f"FALL4{i}w" for i in range(1, 9))
    fallback4 = write(os.path.join(work, "fallback4.html"),
                      '<style>@page{size:A5;margin:8.5mm}body{font-family:sans-serif}</style>'
                      f'<body><p>Body</p><div style="float:footnote">FALLBACK4START '
                      f'{fall4_words} FALLBACK4END</div></body>')
    fallback4_out = os.path.join(work, "fallback4.pdf")
    try:
        WebKitEngine(timeout=180).render(fallback4, fallback4_out)
        reader = PdfReader(fallback4_out)
        page_h = float(reader.pages[0].mediabox.height)
        footer_top = page_h - 8.5 * 72.0 / 25.4 * 0.5 - 2.0
        note_words = [w for w in first_page_words(fallback4_out) if w["text"].startswith("FALL")]
        note_text = pdf_text(fallback4_out)
        c.check("fallback 8.5 mm margin keeps the note",
                len(reader.pages) == 1 and note_words
                and "FALLBACK4START" in note_text and "FALLBACK4END" in note_text
                and all(w in note_text for w in fall4_words.split())
                and max(w["y1"] for w in note_words) <= footer_top + 1.0,
                f"pages={len(reader.pages)} "
                f"max_y={max((w['y1'] for w in note_words), default=None):.1f} "
                f"footer_top={footer_top:.1f} tail={'FALLBACK4END' in note_text} "
                f"words={len(note_words)}")
    except Exception as e:  # noqa: BLE001
        c.check("fallback 8.5 mm margin keeps the note", False, str(e))

    # Just below the supported limit the band is narrower than an unshrunk
    # line. The first line must still be scaled into the band; the old lineH
    # floor dropped a short note entirely at 8.4 mm.
    short = write(os.path.join(work, "fallback-short.html"),
                  '<style>@page{size:A5;margin:8.4mm}body{font-family:sans-serif}</style>'
                  '<body><p>Body</p><div style="float:footnote">SHORTNOTE</div></body>')
    short_out = os.path.join(work, "fallback-short.pdf")
    try:
        WebKitEngine(timeout=180).render(short, short_out)
        reader = PdfReader(short_out)
        page_h = float(reader.pages[0].mediabox.height)
        footer_top = page_h - 8.4 * 72.0 / 25.4 * 0.5 - 2.0
        short_words = [w for w in first_page_words(short_out) if w["text"] == "SHORTNOTE"]
        c.check("fallback just below the limit keeps the first line",
                len(reader.pages) == 1 and short_words
                and max(w["y1"] for w in short_words) <= footer_top + 1.0,
                f"pages={len(reader.pages)} present={'SHORTNOTE' in pdf_text(short_out)} "
                f"y1={max((w['y1'] for w in short_words), default=None)} "
                f"footer_top={footer_top:.1f}")
    except Exception as e:  # noqa: BLE001
        c.check("fallback just below the limit keeps the first line", False, str(e))

    # Truncating one note must not abort the remaining notes on the page: a
    # later note with a smaller line advance can still fit above footerTop.
    big_note = " ".join(f"BIGNOTE{i}w" for i in range(1, 9))
    skip = write(os.path.join(work, "fallback-skip.html"),
                 '<style>@page{size:A5;margin:5mm}body{font-family:sans-serif}</style>'
                 '<body><p>Body</p>'
                 f'<div style="float:footnote;font-size:20px">BIGSTART {big_note} BIGEND</div>'
                 '<div style="float:footnote;font-size:8px">SMALLNOTE</div>'
                 '</body>')
    skip_out = os.path.join(work, "fallback-skip.pdf")
    try:
        WebKitEngine(timeout=180).render(skip, skip_out)
        reader = PdfReader(skip_out)
        page_h = float(reader.pages[0].mediabox.height)
        footer_top = page_h - 5.0 * 72.0 / 25.4 * 0.5 - 2.0
        skip_text = pdf_text(skip_out)
        small_words = [w for w in first_page_words(skip_out) if w["text"] == "SMALLNOTE"]
        c.check("truncating a note does not skip later notes",
                len(reader.pages) == 1
                and "BIGSTART" in skip_text and "BIGEND" not in skip_text
                and small_words
                and max(w["y1"] for w in small_words) <= footer_top + 1.0,
                f"pages={len(reader.pages)} big={'BIGSTART' in skip_text} "
                f"big_tail={'BIGEND' in skip_text} small={'SMALLNOTE' in skip_text} "
                f"small_y1={max((w['y1'] for w in small_words), default=None)} "
                f"footer_top={footer_top:.1f}")
    except Exception as e:  # noqa: BLE001
        c.check("truncating a note does not skip later notes", False, str(e))

    # Two notes share the page's band in document order: the first fits, the
    # second continues on the next page instead of losing its tail.
    first_note = " ".join(f"FIRST{i}w" for i in range(1, 16))
    second_note = " ".join(f"SECOND{i}w" for i in range(1, 151))
    two = write(os.path.join(work, "twonote.html"),
                '<style>@page{size:A5;margin:15mm}body{font-family:sans-serif}</style>'
                '<body><p>Body'
                f'<span style="float:footnote">FIRSTNOTE {first_note} FIRSTTAIL</span>'
                f'<span style="float:footnote">SECONDNOTE {second_note} SECONDTAIL</span>'
                '.</p></body>')
    two_out = os.path.join(work, "twonote.pdf")
    try:
        WebKitEngine(timeout=180).render(two, two_out)
        records = read_dump()
        rec = records[0] if records else None
        text = " ".join(r["text"] for r in records)
        word_boxes = first_page_words(two_out)
        first_boxes = [w for w in word_boxes if w["text"].startswith("FIRST")]
        second_boxes = [w for w in word_boxes if w["text"].startswith("SECOND")]
        second_retained = len([t for t in text.split() if t.startswith("SECOND")])
        pages = page_words(two_out)
        page1 = " ".join(w["text"] for w in pages[0]) if pages else ""
        rest = " ".join(w["text"] for p in pages[1:] for w in p)
        c.check("two notes continue in document order",
                "FIRSTNOTE" in page1 and "FIRSTTAIL" in page1
                and "SECONDNOTE" in page1 and "SECONDTAIL" in rest
                and len(pages) >= 2 and first_boxes and second_boxes
                and second_retained >= 150,
                f"pages={len(pages)} first_tail={'FIRSTTAIL' in page1} "
                f"second_start={'SECONDNOTE' in page1} second_tail={'SECONDTAIL' in rest} "
                f"lines={[r['lines'] for r in records]} second_retained={second_retained}")
    except Exception as e:  # noqa: BLE001
        c.check("two notes continue in document order", False, str(e))

    # A footnote call on a line with no other text: the call's reference line is
    # the only ink there. measuredContentInkEnd must include that line, or the
    # solver ends before it and the note is painted at the top of the page
    # instead of in the band below the call.
    callonly = write(os.path.join(work, "callonly.html"),
                     '<style>@page{size:A4;margin:20mm}body{font-family:sans-serif}</style>'
                     '<body><p>TEXTFIRST</p><div style="height:800px"></div>'
                     '<p><span style="float:footnote">CALLONLYNOTE</span></p></body>')
    callonly_out = os.path.join(work, "callonly.pdf")
    try:
        WebKitEngine(timeout=120).render(callonly, callonly_out)
        reader = PdfReader(callonly_out)
        page_h = float(reader.pages[0].mediabox.height)
        words = first_page_words(callonly_out)
        note_words = [w for w in words if w["text"] == "CALLONLYNOTE"]
        call_words = [w for w in words if w["text"] == "1"]
        c.check("call-only final line keeps call and note together",
                len(reader.pages) == 1 and "CALLONLYNOTE" in pdf_text(callonly_out)
                and note_words and call_words
                and min(w["y0"] for w in note_words) > max(w["y1"] for w in call_words)
                and min(w["y0"] for w in note_words) > page_h * 0.8,
                f"pages={len(reader.pages)} "
                f"note_y0={min((w['y0'] for w in note_words), default=None)} "
                f"call_y1={max((w['y1'] for w in call_words), default=None)} "
                f"page_h={page_h:.1f}")
    except Exception as e:  # noqa: BLE001
        c.check("call-only final line keeps call and note together", False, str(e))

    # Footnotes reserve space in the page content box, so a document with
    # footnotes needs at least as many pages as the same document without them,
    # and repeated renders must paginate identically.
    para = f"<p>{'lorem ipsum dolor sit amet ' * 30}</p>"
    no_fn = write(os.path.join(work, "nofn.html"),
                  '<style>@page{size:A5;margin:18mm}body{font-family:sans-serif}</style>'
                  '<body>' + para * 40 + '</body>')
    with_fn = write(os.path.join(work, "withfn.html"),
                    '<style>@page{size:A5;margin:18mm;'
                    '@bottom-right{content:counter(pages)}}'
                    'body{font-family:sans-serif}</style>'
                    '<body>' + "".join(
                        f"<p>{'lorem ipsum dolor sit amet ' * 30}"
                        f"<span style='float:footnote'>note</span></p>" for _ in range(40))
                    + '</body>')
    counter_doc = write(os.path.join(work, "counter.html"),
                        '<style>@page{size:A5;margin:18mm;'
                        '@bottom-right{content:counter(pages)}}'
                        'body{font-family:sans-serif}</style>'
                        '<body>' + para * 40 + '</body>')
    try:
        WebKitEngine(timeout=180).render(no_fn, os.path.join(work, "nofn.pdf"))
        WebKitEngine(timeout=180).render(with_fn, os.path.join(work, "withfn.pdf"))
        pw = len(PdfReader(os.path.join(work, "nofn.pdf")).pages)
        pf = len(PdfReader(os.path.join(work, "withfn.pdf")).pages)
        WebKitEngine(timeout=180).render(with_fn, os.path.join(work, "withfn2.pdf"))
        pf2 = len(PdfReader(os.path.join(work, "withfn2.pdf")).pages)
        ft = pdf_text(os.path.join(work, "withfn.pdf"))
        c.check("footnotes reserve space and are stable",
                pf > pw and pf == pf2 and "note" in ft,
                f"with={pf}/{pf2} without={pw}")
        WebKitEngine(timeout=180).render(counter_doc, os.path.join(work, "counter.pdf"))
        cp = len(PdfReader(os.path.join(work, "counter.pdf")).pages)
        counter_words = [w["text"] for w in first_page_words(os.path.join(work, "counter.pdf"))]
        c.check("counter(pages) matches the page count",
                str(cp) in counter_words, f"pages={cp} words={counter_words[-5:]}")
        with_pages = [p for p in ft.split("\f") if p.strip()]
        with_last_words = with_pages[-1].split() if with_pages else []
        c.check("counter(pages) matches page count on a footnote document",
                bool(with_last_words) and str(pf) in with_last_words,
                f"pages={pf} last_words={with_last_words[-5:]}")
    except Exception as e:  # noqa: BLE001
        c.check("footnotes do not affect pagination and are stable", False, str(e))

    # Plan 013 P2b: author left/right insets keep the note in the reserved band
    # and shift the painted lines. The note used to drop to the bottom-margin
    # fallback as soon as any margin was set.
    inset_tpl = ('<style>@page{size:A5;margin:18mm 15mm}'
                 'body{font-family:sans-serif;font-size:10pt}'
                 '.fn{float:footnote;font-size:10pt}</style>'
                 '<body><p>Call<span class="fn"%s>INSETWORD tail</span>.</p></body>')
    inset_doc = write(os.path.join(work, "inset-note.html"), inset_tpl %
                      ' style="margin-left:20mm;margin-right:10mm"')
    plain_doc = write(os.path.join(work, "inset-control.html"), inset_tpl % "")
    inset_pdf = os.path.join(work, "inset-note.pdf")
    control_pdf = os.path.join(work, "inset-control.pdf")
    os.path.exists(dump_path) and os.remove(dump_path)
    WebKitEngine().render(inset_doc, inset_pdf)
    inset_records = read_dump()
    WebKitEngine().render(plain_doc, control_pdf)

    def word_x(path, word):
        for w in first_page_words(path):
            if w["text"] == word:
                return w["x0"] * 25.4 / 72.0
        return None

    inset_x = word_x(inset_pdf, "INSETWORD")
    control_x = word_x(control_pdf, "INSETWORD")
    c.check("inset note stays in the reserved band", len(inset_records) >= 1,
            f"records={len(inset_records)}")
    c.check("author left inset shifts the painted note",
            inset_x is not None and control_x is not None
            and inset_x - control_x >= 15.0,
            f"inset x={inset_x} control x={control_x}")

    # Plan 013 P2b: the call marker is anchored at the note box's inline-start
    # edge — the left edge for LTR and the right edge for RTL — instead of being
    # pushed to the box's far end. The dump exposes the call box for the test.
    def call_marker_check(direction, label):
        css_dir = ' dir="rtl" style="direction:rtl"' if direction == "rtl" else ""
        body = "نص عربي" if direction == "rtl" else "Latin text"
        doc = write(os.path.join(work, f"call-{direction}.html"),
                    '<style>@page{size:A5;margin:18mm 15mm}'
                    'body{font-family:sans-serif;font-size:10pt}'
                    '.fn{float:footnote;font-size:8pt}'
                    '::footnote-call{content:"MARK"}</style>'
                    f'<body><p{css_dir}>{body}<span class="fn">note text</span>tail</p></body>')
        pdf = os.path.join(work, f"call-{direction}.pdf")
        if os.path.exists(dump_path):
            os.remove(dump_path)
        WebKitEngine().render(doc, pdf)
        records = read_dump()
        ppu = float(meta.get("points_per_layout_unit", "0") or 0)
        x = float(meta.get("call1_x", "0") or 0)
        width = float(meta.get("call1_w", "0") or 0)
        is_rtl = meta.get("call1_rtl") == "1"
        marks = [w for w in first_page_words(pdf) if w["text"] == "MARK"]
        if not marks or ppu <= 0:
            c.check(label, False, f"marks={len(marks)} ppu={ppu}")
            return
        mark = marks[0]
        # The painter offsets by contentLeft (the @page 15 mm side margin).
        content_left_mm = 15.0
        expected = content_left_mm + (x + width if is_rtl else x) * ppu * 25.4 / 72.0
        observed = (mark["x1"] if is_rtl else mark["x0"]) * 25.4 / 72.0
        c.check(label, is_rtl == (direction == "rtl") and abs(observed - expected) <= 4.0,
                f"rtl={is_rtl} expected={expected:.1f}mm observed={observed:.1f}mm")

    call_marker_check("ltr", "LTR call marker anchors at the note box left edge")
    call_marker_check("rtl", "RTL call marker anchors at the note box right edge")

    # Plan 013 P2: a footnote keeps its inline styling. The note was
    # flattened to textContent() and painted in one font, so formatting was
    # silently lost while every word survived.
    def red_in_note_band(path):
        from _golden import rasterize
        best = 0
        for page in range(1, len(PdfReader(path).pages) + 1):
            width, height, pixels = rasterize(path, page, 144)
            red = 0
            for y in range(height * 3 // 4, height):
                base = y * width
                for x in range(width):
                    i = (base + x) * 3
                    r, g, b = pixels[i], pixels[i + 1], pixels[i + 2]
                    if r > 120 and r - g > 60 and r - b > 60:
                        red += 1
            best = max(best, red)
        return best

    styled_tpl = ('<style>@page{size:A5;margin:18mm 15mm}'
                  'body{font-family:sans-serif;font-size:10pt}'
                  '.fn{float:footnote;font-size:10pt}</style>'
                  '<body><p>Call<span class="fn">%s</span>.</p></body>')
    styled = write(os.path.join(work, "styled-note.html"),
                   styled_tpl % 'Note <b>BOLDRUN</b> '
                                '<span style="color:#c00">NOTERED</span> tail')
    plain = write(os.path.join(work, "plain-note.html"),
                  styled_tpl % "Note BOLDRUN NOTERED tail")
    styled_pdf = os.path.join(work, "styled-note.pdf")
    plain_pdf = os.path.join(work, "plain-note.pdf")
    WebKitEngine().render(styled, styled_pdf)
    WebKitEngine().render(plain, plain_pdf)
    stext = pdf_text(styled_pdf)
    red_styled = red_in_note_band(styled_pdf)
    red_plain = red_in_note_band(plain_pdf)
    c.check("note keeps inline text", "BOLDRUN" in stext and "NOTERED" in stext,
            f"text={stext.strip()[:60]!r}")
    c.check("note keeps inline colour", red_styled > 20,
            f"red_px={red_styled}")
    c.check("colour probe control stays clean", red_plain == 0,
            f"plain red_px={red_plain}")

    # Plan 013 P2c: an inline image in a note is painted, sized to the line box
    # so the reservation cannot disagree with the ink.
    img_doc = write(os.path.join(work, "image-note.html"), styled_tpl % (
        'Note <img src="data:image/svg+xml;utf8,%3Csvg xmlns=%27http://www.w3.org/2000/'
        'svg%27 width=%2720%27 height=%2710%27%3E%3Crect width=%2720%27 height=%2710%27 '
        'fill=%27%23c00%27/%3E%3C/svg%3E" width="20" height="10"> tail'))
    img_pdf = os.path.join(work, "image-note.pdf")
    WebKitEngine().render(img_doc, img_pdf)
    red_img = red_in_note_band(img_pdf)
    c.check("note paints an inline image", red_img > 20, f"red_px={red_img}")

    # Plan 013 P5: numbering. `counter-reset: footnote [N]` restarts the note
    # counter for following notes; the marker keeps ::footnote-marker styling.
    num_doc = write(os.path.join(work, "numbering.html"),
                    '<style>@page{size:A5;margin:18mm 15mm}'
                    'body{font-family:sans-serif;font-size:10pt}'
                    '.fn{float:footnote;font-size:9pt}'
                    '::footnote-marker{color:#c00}</style><body>'
                    '<p>Alpha<span class="fn">FIRSTNOTE</span>.</p>'
                    '<div style="counter-reset:footnote">'
                    '<p>Beta<span class="fn">SECONDNOTE</span>.</p></div>'
                    '<div style="counter-reset:footnote 5">'
                    '<p>Gamma<span class="fn">THIRDNOTE</span>.</p></div></body>')
    num_pdf = os.path.join(work, "numbering.pdf")
    WebKitEngine().render(num_doc, num_pdf)
    ntext = pdf_text(num_pdf)
    c.check("counter-reset: footnote restarts the numbering",
            "1. SECONDNOTE" in ntext and "6. THIRDNOTE" in ntext,
            f"text={ntext.strip()[-80:]!r}")
    c.check("::footnote-marker styling reaches the note marker",
            red_in_note_band(num_pdf) > 5, f"red_px={red_in_note_band(num_pdf)}")

    # Plan 013 P1: footnote-policy parses and reaches the note. `auto` is 0,
    # `line` 1, `block` 2; an invalid value falls back to auto.
    for value, expected in (("auto", 0), ("line", 1), ("block", 2), ("bogus", 0)):
        policy_doc = write(os.path.join(work, "policy-%s.html" % value),
                           '<style>@page{size:A5;margin:18mm 15mm}'
                           'body{font-family:sans-serif;font-size:10pt}'
                           '.fn{float:footnote;font-size:9pt;footnote-policy:%s}'
                           '</style><body><p>Call<span class="fn">POLICYNOTE</span>.</p>'
                           '</body>' % value)
        policy_pdf = os.path.join(work, "policy-%s.pdf" % value)
        os.path.exists(dump_path) and os.remove(dump_path)
        WebKitEngine().render(policy_doc, policy_pdf)
        read_dump()
        c.check("footnote-policy: %s parses as %d" % (value, expected),
                meta.get("call1_policy") == str(expected),
                f"got {meta.get('call1_policy')}")

    # Plan 013 P3: a note pushes body content. The same document ends on page 1
    # without a note and spills to page 2 when a 30-word note reserves space at
    # the top. This is the behaviour P3 must preserve (or extend to unsupported
    # shapes, where the fallback still scales/truncates).
    push_tpl = ('<style>@page{size:A5;margin:18mm 15mm}'
                'body{font-family:sans-serif;font-size:10pt}'
                '.fn{float:footnote;font-size:9pt}</style><body>%s</body>')
    push_body = "".join(
        "<p>Body %d: the quick brown fox jumps over the lazy dog repeatedly.</p>" % i
        for i in range(14)) + "<p>BOTTOMWORD</p>"
    push_note = " ".join("note%d" % i for i in range(30))
    without_pdf = os.path.join(work, "push-without.pdf")
    with_pdf = os.path.join(work, "push-with.pdf")
    WebKitEngine().render(write(os.path.join(work, "push-without.html"),
                                push_tpl % push_body), without_pdf)
    WebKitEngine().render(write(os.path.join(work, "push-with.html"),
                                push_tpl % ('<p>Call<span class="fn">%s</span>.</p>' % push_note
                                            + push_body)), with_pdf)

    def page_of_word(pdf, word):
        for i, page in enumerate(pdf_page_texts(pdf), 1):
            if word in page:
                return i
        return None

    c.check("a note pushes body content to the next page",
            page_of_word(without_pdf, "BOTTOMWORD") == 1
            and page_of_word(with_pdf, "BOTTOMWORD") == 2,
            f"without={page_of_word(without_pdf, 'BOTTOMWORD')} "
            f"with={page_of_word(with_pdf, 'BOTTOMWORD')}")

    # Plan 013 RTL: a right-to-left note is painted from the note area's inline
    # end (the right edge), with the marker rightmost and the body running left.
    rtl_tpl = ('<!doctype html><html><head><meta charset="utf-8"><style>'
               '@page{size:A5;margin:18mm 15mm}'
               'body{font-family:sans-serif;font-size:10pt}'
               '.fn{float:footnote;font-size:9pt}</style></head>'
               '<body><p%s>%s</p></body></html>')
    rtl_pdf = os.path.join(work, "rtl-note.pdf")
    ltr_pdf = os.path.join(work, "ltr-note.pdf")
    WebKitEngine().render(write(os.path.join(work, "rtl-note.html"),
                                rtl_tpl % (' dir="rtl" style="direction:rtl"',
                                           'نص عربي<span class="fn">واحد اثنان ثلاثة</span>.')),
                          rtl_pdf)
    WebKitEngine().render(write(os.path.join(work, "ltr-note.html"),
                                rtl_tpl % ("", 'Latin text<span class="fn">one two three</span>.')),
                          ltr_pdf)

    def note_band_words(pdf):
        from pypdf import PdfReader as _R
        page = _R(pdf).pages[0]
        height = float(page.mediabox.height) * 25.4 / 72.0
        return [w for w in first_page_words(pdf) if w["y0"] * 25.4 / 72.0 > height * 0.8]

    rtl_words = note_band_words(rtl_pdf)
    ltr_words = note_band_words(ltr_pdf)
    content_right = 133.0  # A5 148mm minus the 15mm margin
    rtl_right = max((w["x1"] * 25.4 / 72.0 for w in rtl_words), default=None)
    ltr_left = min((w["x0"] * 25.4 / 72.0 for w in ltr_words), default=None)
    c.check("RTL note is laid out from the right edge",
            rtl_words and rtl_right is not None and rtl_right >= content_right - 3.0,
            f"right={rtl_right} words={len(rtl_words)}")
    c.check("LTR note still starts at the left edge",
            ltr_words and ltr_left is not None and ltr_left <= 18.0,
            f"left={ltr_left} words={len(ltr_words)}")

    # Plan 013 (bidi P2/P3): a note's base direction comes from its first strong
    # character, so an RTL paragraph whose note starts with a Latin word is laid
    # out left-to-right instead of being pushed to the right edge.
    base_dir = os.path.join(work, "base-dir")
    os.makedirs(base_dir, exist_ok=True)
    dir_tpl = ('<!doctype html><html><head><meta charset="utf-8"><style>'
               '@page{size:A5;margin:18mm 15mm}'
               'body{font-family:sans-serif;font-size:10pt}'
               '.fn{float:footnote;font-size:9pt}</style></head>'
               '<body><p dir="rtl" style="direction:rtl">نص عربي'
               '<span class="fn">%s</span>.</p></body></html>')

    def note_left(pdf):
        from pypdf import PdfReader as _R
        height = float(_R(pdf).pages[0].mediabox.height) * 25.4 / 72.0
        xs = [w["x0"] * 25.4 / 72.0 for w in first_page_words(pdf)
              if w["y0"] * 25.4 / 72.0 > height * 0.8]
        return min(xs) if xs else None

    arabic_pdf = os.path.join(work, "dir-arabic.pdf")
    latin_pdf = os.path.join(work, "dir-latin.pdf")
    WebKitEngine().render(write(os.path.join(base_dir, "arabic.html"),
                                dir_tpl % "ملاحظة MixedWord"), arabic_pdf)
    WebKitEngine().render(write(os.path.join(base_dir, "latin.html"),
                                dir_tpl % "MixedWord ملاحظة"), latin_pdf)
    c.check("RTL-first note text starts at the right edge",
            (note_left(arabic_pdf) or 0) > 60.0, f"left={note_left(arabic_pdf)}")
    c.check("Latin-first note text in an RTL paragraph starts at the left",
            (note_left(latin_pdf) or 999) < 20.0, f"left={note_left(latin_pdf)}")

    # Plan 013 P1b: `line`/`block` are conservative here — the solver only
    # splits a note that is taller than a page, and then the note still starts on
    # the page of its call. Pin that contract for both policies (measured: no
    # fixture exists where they could differ from `auto`).
    policy_tpl = ('<!doctype html><html><head><meta charset="utf-8"><style>'
                  '@page{size:A5;margin:16mm 15mm}'
                  'body{font-family:sans-serif;font-size:9pt}'
                  '.fn{float:footnote;font-size:8pt;footnote-policy:%s}'
                  '</style></head><body><p>%s</p>'
                  '<p>CALLWORD<span class="fn">%s</span>.</p>'
                  '<p>%s</p></body></html>')
    long_note = " ".join("note%d" % i for i in range(500))
    tail_body = " ".join("body%d" % i for i in range(100))
    lead = "alpha beta gamma delta " * 60

    def page_of(texts, word):
        for i, page in enumerate(texts, 1):
            if word in page:
                return i
        return None

    for policy in ("line", "block"):
        doc = write(os.path.join(work, "policy-%s-long.html" % policy),
                    policy_tpl % (policy, lead, long_note, tail_body))
        pdf = os.path.join(work, "policy-%s-long.pdf" % policy)
        WebKitEngine(timeout=180).render(doc, pdf)
        texts = pdf_page_texts(pdf)
        c.check("footnote-policy: %s keeps the note with its call" % policy,
                page_of(texts, "CALLWORD") == page_of(texts, "note0")
                and page_of(texts, "note0") is not None
                and "note499" in " ".join(texts),
                f"call={page_of(texts, 'CALLWORD')} note={page_of(texts, 'note0')} "
                f"pages={len(texts)}")

    # Plan 013 (UAX#9 L2): a right-to-left phrase split across runs (bold /
    # italic) must be reordered visually. Colour makes the order observable
    # without relying on text extraction, which merges Arabic runs.
    bidi_tpl = ('<!doctype html><html><head><meta charset="utf-8"><style>'
                '@page{size:A5;margin:18mm 15mm}body{font-family:sans-serif;font-size:10pt}'
                '.fn{float:footnote;font-size:10pt}</style></head><body>'
                '<p>Latin lead<span class="fn">%s</span>.</p></body></html>')

    def colour_extent(pdf, colour):
        from _golden import rasterize
        width, height, pixels = rasterize(pdf, 1, 144)
        xs = []
        for y in range(height * 3 // 4, height):
            for x in range(width):
                i = (y * width + x) * 3
                r, g, b = pixels[i], pixels[i + 1], pixels[i + 2]
                if colour == "red" and r > 120 and r - g > 60 and r - b > 60:
                    xs.append(x)
                if colour == "blue" and b > 120 and b - r > 60 and b - g > 60:
                    xs.append(x)
        return (min(xs), max(xs)) if xs else None

    rtl_phrase = os.path.join(work, "bidi-rtl.pdf")
    WebKitEngine().render(write(os.path.join(work, "bidi-rtl.html"),
                                bidi_tpl % ('Note <b style="color:#c00">واحد</b> '
                                            '<i style="color:#00c">اثنان</i>')), rtl_phrase)
    ltr_phrase = os.path.join(work, "bidi-ltr.pdf")
    WebKitEngine().render(write(os.path.join(work, "bidi-ltr.html"),
                                bidi_tpl % ('Note <b style="color:#c00">one</b> '
                                            '<i style="color:#00c">two</i>')), ltr_phrase)
    r_red, r_blue = colour_extent(rtl_phrase, "red"), colour_extent(rtl_phrase, "blue")
    l_red, l_blue = colour_extent(ltr_phrase, "red"), colour_extent(ltr_phrase, "blue")
    c.check("bidi: an RTL phrase split across runs is reordered",
            bool(r_red and r_blue) and r_blue[1] < r_red[0],
            f"red={r_red} blue={r_blue}")
    c.check("bidi: an LTR phrase keeps logical order",
            bool(l_red and l_blue) and l_red[1] < l_blue[0],
            f"red={l_red} blue={l_blue}")

    return c.done()


if __name__ == "__main__":
    sys.exit(main())
