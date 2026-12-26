#!/usr/bin/env python3
"""Native CSS Paged Media (the WebKit fork): @page margin boxes and
string-set/string() running content, rendered natively.

Exercises the fork's parse -> CSSOM -> paint path. Requires the from-source
WebKitGTK 6.0 build that carries the fork patches (`zwebkitgtk/test.sh` runs
this in the test image).
"""
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from _common import Checker, gtk_init, mediabox_mm, pdf_page_texts, write  # noqa: E402

DOC = """<!doctype html><html><head><meta charset="utf-8"><style>
@page { size: A5; margin: 18mm 15mm;
  @top-left     { content: "HDRL"; }
  @top-right    { content: string(section); }
  @bottom-center{ content: "Page " counter(page) " of " counter(pages); }
  @bottom-right { content: "FOOTR"; }
}
h1 { string-set: section content(); }
body { font-family: sans-serif }
</style></head><body>
<h1>Alpha Section</h1>__A__
<h1>Beta Section</h1>__B__
</body></html>"""

# A @page rule with *no* page declarations, only a margin box. Upstream WebKit
# drops it (PageRuleCollector filters empty properties); the fork must not.
MARGIN_ONLY = """<!doctype html><html><head><meta charset="utf-8"><style>
@page { @top-center { content: "ONLYBOX"; } }
body { font-family: sans-serif }
</style></head><body><p>body</p></body></html>"""


def _para(n):
    return "".join(f"<p>{'lorem ipsum dolor sit amet ' * 18}</p>" for _ in range(n))


def main():
    gtk_init()
    from _driver import WebKitEngine, RenderError

    work = tempfile.mkdtemp(prefix="wp_native_")
    c = Checker("native_paged")

    html = write(os.path.join(work, "doc.html"),
                 DOC.replace("__A__", _para(40)).replace("__B__", _para(40)))
    out = os.path.join(work, "doc.pdf")
    try:
        res = WebKitEngine().render(html, out)
    except RenderError as e:
        c.check("native render succeeds", False, str(e))
        return c.done()

    pages = pdf_page_texts(out)
    norm = re.sub(r"\s+", " ", "\n".join(pages))
    c.check("multiple pages", len(pages) >= 3, f"{len(pages)} pages")
    c.check("top-left header on every page",
            pages and all("HDRL" in p for p in pages))
    c.check("bottom-right footer on every page",
            pages and all("FOOTR" in p for p in pages))
    c.check("page counter",
            "Page 1 of " in norm and f"of {len(pages)}" in norm,
            f"expected 'Page 1 of {len(pages)}'")
    # Running string: the first section repeats, then switches to the second.
    first_page_has_alpha = "Alpha Section" in pages[0]
    late_has_beta = any("Beta Section" in p for p in pages[1:])
    c.check("string() running content switches section",
            first_page_has_alpha and late_has_beta,
            f"first=Alpha:{first_page_has_alpha} later=Beta:{late_has_beta}")

    h2 = write(os.path.join(work, "marginsonly.html"), MARGIN_ONLY)
    o2 = os.path.join(work, "marginsonly.pdf")
    try:
        WebKitEngine().render(h2, o2)
        c.check("margin-box-only @page paints (C2)",
                "ONLYBOX" in "\n".join(pdf_page_texts(o2)))
    except RenderError as e:
        c.check("margin-box-only @page paints (C2)", False, str(e))

    # H7: with base + :first margin boxes the cascade must resolve to a single
    # box per name (:first wins on page 1), not paint both on top of each other.
    h3 = write(os.path.join(work, "first.html"),
               '<!doctype html><html><head><style>'
               '@page{size:A4;margin:20mm;@top-center{content:"BASE"}}'
               '@page :first{@top-center{content:"FIRST"}}</style></head>'
               '<body>' + _para(10) + '</body></html>')
    o3 = os.path.join(work, "first.pdf")
    WebKitEngine().render(h3, o3)
    page1 = pdf_page_texts(o3)[0]
    later = pdf_page_texts(o3)[1:]
    c.check(":first overrides base margin box (H7)",
            "FIRST" in page1 and "BASE" not in page1,
            f"page1 has FIRST={'FIRST' in page1} BASE={'BASE' in page1}")
    c.check("base margin box on later pages (H7)",
            later and all("BASE" in p for p in later))

    # M14: content that literally contains `counter(page)` must not be resolved.
    h4 = write(os.path.join(work, "literal.html"),
               '<style>@page{size:A4;margin:20mm;'
               '@top-left{content:"counter(page) literal"}}</style>'
               '<body>' + _para(2) + '</body>')
    o4 = os.path.join(work, "literal.pdf")
    WebKitEngine().render(h4, o4)
    lit = "\n".join(pdf_page_texts(o4))
    c.check("literal counter() text preserved (M14)",
            "counter(page) literal" in lit, "resolved/replaced" if "1 literal" in lit else "")

    # GCPM string() modes: first/start/last, default = first. Two string-set
    # assignments on page 1 must give first=One, last=Two, default=One; `start`
    # on the next page carries the prior page's last value (Two).
    modes = write(os.path.join(work, "modes.html"),
                  '<style>@page{size:A4;margin:20mm;'
                  '@top-left{content:"F:" string(sec,first);}'
                  '@top-center{content:"D:" string(sec);}'
                  '@top-right{content:"L:" string(sec,last);}'
                  '@bottom-center{content:"S:" string(sec,start);}'
                  '}h1{string-set:sec content();}body{font-family:sans-serif}</style>'
                  '<body><h1>One</h1><p>a</p><h1>Two</h1>' + _para(30) + '</body>')
    o5 = os.path.join(work, "modes.pdf")
    WebKitEngine().render(modes, o5)
    mpages = pdf_page_texts(o5)
    p1 = re.sub(r"\s+", " ", mpages[0])
    later = " ".join(re.sub(r"\s+", " ", p) for p in mpages[1:])
    c.check("string(...,first) on page 1", "F:One" in p1, p1[:60])
    c.check("string(...,last) on page 1", "L:Two" in p1, p1[:60])
    c.check("string() default is first", "D:One" in p1, p1[:60])
    c.check("string(...,start) carries to next page", "S:Two" in later, later[:60])

    # P23: a quoted string that merely looks like a named-string function must
    # stay literal now that string()/element() are genuine content items.
    litstr = write(os.path.join(work, "litstr.html"),
                   '<style>@page{size:A4;margin:20mm;'
                   '@top-left{content:"string(foo)";}}'
                   'body{font-family:sans-serif}</style><body><p>x</p></body>')
    o5b = os.path.join(work, "litstr.pdf")
    WebKitEngine().render(litstr, o5b)
    ls = re.sub(r"\s+", " ", pdf_page_texts(o5b)[0])
    c.check("literal 'string(foo)' text preserved (P23)", "string(foo)" in ls, ls[:60])

    # Margin-box font styling: the requested font-family must reach the paint.
    hdr = write(os.path.join(work, "font.html"),
                '<style>@page{size:A4;margin:20mm;'
                '@top-left{font-family:"DejaVu Sans Mono";font-weight:bold;'
                'content:"MONOHDR"}}body{font-family:sans-serif}</style>'
                '<body>' + _para(2) + '</body>')
    o6 = os.path.join(work, "font.pdf")
    WebKitEngine().render(hdr, o6)
    from pypdf import PdfReader
    fonts = set()
    for pg in PdfReader(o6).pages:
        res = pg.get("/Resources")
        if res and "/Font" in res:
            for f in res["/Font"].values():
                base = f.get_object().get("/BaseFont")
                if base:
                    fonts.add(str(base))
    c.check("margin box honoured font-family", any("Mono" in f for f in fonts),
            str(sorted(fonts))[:140])

    # P15/P17: var() (with fallback) and the `font` shorthand in margins.
    vars = write(os.path.join(work, "vars.html"),
                 '<style>@page{size:A4;margin:20mm;--hdr:"VARHDR";'
                 '@top-left{content:var(--hdr);}'
                 '@top-center{content:var(--missing,"FALLBACK");}'
                 '@top-right{font:italic 700 18pt "DejaVu Sans Mono";content:"SHORTHAND";}'
                 '}body{font-family:sans-serif}</style><body><p>x</p></body>')
    o6b = os.path.join(work, "vars.pdf")
    WebKitEngine().render(vars, o6b)
    vt = " ".join(re.sub(r"\s+", " ", p) for p in pdf_page_texts(o6b))
    vfonts = set()
    for pg in PdfReader(o6b).pages:
        res = pg.get("/Resources")
        if res and "/Font" in res:
            for f in res["/Font"].values():
                base = f.get_object().get("/BaseFont")
                if base:
                    vfonts.add(str(base))
    c.check("margin box var() + fallback + font shorthand (P15/P17)",
            "VARHDR" in vt and "FALLBACK" in vt and "SHORTHAND" in vt
            and any("Mono" in f for f in vfonts),
            vt.strip()[:80])

    # @page :nth(2) — margin box only on the matching page.
    nth = write(os.path.join(work, "nth.html"),
                '<style>@page{size:A5;margin:20mm}'
                '@page :nth(2){@top-center{content:"NTH2";}}'
                'body{font-family:sans-serif}</style>'
                '<body>' + _para(60) + '</body>')
    o7 = os.path.join(work, "nth.pdf")
    WebKitEngine().render(nth, o7)
    npages = pdf_page_texts(o7)
    c.check("@page :nth(2) matches only page 2",
            len(npages) >= 2 and "NTH2" in npages[1] and "NTH2" not in npages[0],
            f"{len(npages)} pages")

    # P19: An+B parser must accept the full grammar and reject junk.
    nth2 = write(os.path.join(work, "nth2.html"),
                 '<style>@page{size:A5;margin:20mm}'
                 '@page :nth(2px){@top-right{content:"BADPX";}}'
                 '@page :nth(-n+2){@bottom-left{content:"FIRST2";}}'
                 '@page :nth(3n){@bottom-right{content:"M3";}}'
                 'body{font-family:sans-serif}</style>'
                 '<body>' + _para(90) + '</body>')
    o7b = os.path.join(work, "nth2.pdf")
    WebKitEngine().render(nth2, o7b)
    n2 = pdf_page_texts(o7b)
    c.check(":nth(2px) rejected, :nth(-n+2)/:nth(3n) parsed (P19)",
            len(n2) >= 3
            and not any("BADPX" in p for p in n2)
            and "FIRST2" in n2[0] and "FIRST2" in n2[1] and "FIRST2" not in n2[2]
            and "M3" in n2[2],
            f"{len(n2)}p badpx={[i for i,p in enumerate(n2) if 'BADPX' in p]} "
            f"first2={[i for i,p in enumerate(n2) if 'FIRST2' in p][:5]} "
            f"m3={[i for i,p in enumerate(n2) if 'M3' in p][:5]}")

    # @page :blank — margin box on a blank page (forced empty page).
    blank = write(os.path.join(work, "blank.html"),
                  '<style>@page{size:A5;margin:20mm}'
                  '@page :blank{@top-center{content:"BLANKPAGE";}}'
                  'body{font-family:sans-serif}</style>'
                  '<body><div style="break-after:page">PAGEONE</div>'
                  '<p style="break-before:page;break-after:page"></p>'
                  '<div>PAGETHREE</div></body>')
    o8 = os.path.join(work, "blank.pdf")
    WebKitEngine().render(blank, o8)
    bpages = pdf_page_texts(o8)
    c.check("@page :blank applies to a blank page",
            any("BLANKPAGE" in p for p in bpages),
            f"{len(bpages)} pages: " + " | ".join(x.strip()[:12] for x in bpages))

    # string() is only valid in a page margin box; on an element it must be
    # rejected (not rendered as literal text).
    gate = write(os.path.join(work, "gate.html"),
                 '<style>p::before{content:"A";}p::after{content:string(section);}'
                 'body{font-family:sans-serif}</style><body><p>BODY</p></body>')
    o9 = os.path.join(work, "gate.pdf")
    WebKitEngine().render(gate, o9)
    gt = "\n".join(pdf_page_texts(o9))
    c.check("string() rejected outside page context",
            "A" in gt and "string(" not in gt, gt.strip()[:60])

    # Named pages: `page: report` selects `@page report` for the pages the
    # element covers.
    named = write(os.path.join(work, "named.html"),
                  '<style>@page{size:A5;margin:20mm}'
                  '@page report{@top-center{content:"REPORT";}}'
                  '.r{page:report}body{font-family:sans-serif}</style>'
                  '<body>' + _para(40) + '<div class="r">' + _para(40) + '</div></body>')
    o10 = os.path.join(work, "named.pdf")
    WebKitEngine().render(named, o10)
    npg = pdf_page_texts(o10)
    c.check("named page selects @page report",
            len(npg) >= 3 and "REPORT" not in npg[0] and any("REPORT" in p for p in npg[1:]),
            f"{len(npg)} pages; first has REPORT={'REPORT' in npg[0]}")

    # P18: the `page` property must serialise in CSSOM as a <custom-ident>,
    # not a quoted string.
    cssom = write(os.path.join(work, "cssom.html"),
                  '<style>.p{page:chapter}</style><body><p class="p">x</p>'
                  '<script>var rs=document.styleSheets[0].cssRules;'
                  'document.body.insertAdjacentHTML("beforeend","<p id=o></p>");'
                  'document.getElementById("o").textContent="PAGEVAL="+'
                  'rs[0].style.getPropertyValue("page");'
                  '</script></body>')
    o10b = os.path.join(work, "cssom.pdf")
    WebKitEngine(js=True, timeout=40).render(cssom, o10b)
    ct = "\n".join(pdf_page_texts(o10b))
    c.check("page property CSSOM serialises as ident (P18)",
            "PAGEVAL=chapter" in ct and 'PAGEVAL="chapter"' not in ct,
            ct.replace("\n", " ").strip()[:80])

    # Margin-box vertical-align: top vs bottom within the top margin band.
    va = write(os.path.join(work, "valign.html"),
               '<style>@page{size:A5;margin:30mm;'
               '@top-left{content:"VTOP";vertical-align:top;}'
               '@top-right{content:"VBOT";vertical-align:bottom;}'
               '}body{font-family:sans-serif}</style><body>' + _para(2) + '</body>')
    o11 = os.path.join(work, "valign.pdf")
    WebKitEngine().render(va, o11)
    xml = subprocess.run(["pdftotext", "-bbox", o11, "-"], capture_output=True,
                         text=True, timeout=30).stdout
    first_page = xml.split("</page>", 1)[0]
    ys = {}
    for m in re.finditer(r'<word xMin="[\d.]+" yMin="([\d.]+)"[^>]*>([^<]+)</word>', first_page):
        ys[m.group(2)] = float(m.group(1))
    ok = "VTOP" in ys and "VBOT" in ys and ys["VTOP"] < ys["VBOT"]
    c.check("margin-box vertical-align positions text", ok, f"y={ys}")

    # Margin-box text-align within the box region: right-aligned top-center text
    # sits near the right edge of the center third, not centred.
    ta = write(os.path.join(work, "talign.html"),
               '<style>@page{size:A5;margin:18mm;'
               '@top-center{content:"TARIGHT";text-align:right;}'
               '@bottom-center{content:"TACENTER";}'
               '}body{font-family:sans-serif}</style><body>' + _para(2) + '</body>')
    o12 = os.path.join(work, "talign.pdf")
    WebKitEngine().render(ta, o12)
    xml2 = subprocess.run(["pdftotext", "-bbox", o12, "-"], capture_output=True,
                          text=True, timeout=30).stdout.split("</page>", 1)[0]
    pos = {}
    for m in re.finditer(r'<word xMin="([\d.]+)" yMin="[\d.]+" xMax="([\d.]+)"[^>]*>(\w+)</word>', xml2):
        pos[m.group(3)] = (float(m.group(1)), float(m.group(2)))
    # A5 width 419.5pt, margins 18mm (~51pt); center third ends ~263pt.
    from pypdf import PdfReader
    page_w = float(PdfReader(o12).pages[0].mediabox.width)
    ta_xmax = pos.get("TARIGHT", (0, 0))[1]
    tc_center = sum(pos["TACENTER"]) / 2 if "TACENTER" in pos else None
    c.check("text-align:right shifts within region",
            ta_xmax > page_w * 0.6, f"xMax={ta_xmax} page={page_w:.0f}")
    c.check("default text-align centred",
            tc_center is not None and abs(tc_center - page_w / 2) < 25,
            f"x={tc_center} center={page_w/2:.0f}")

    # Margin-box sizing precedence: width is clamped by max-width (and min-width
    # wins over max-width). A5, margin 18mm -> content-left ~51pt.
    pt_per_mm = 72.0 / 25.4
    sz = write(os.path.join(work, "size.html"),
               '<style>@page{size:A5;margin:18mm;'
               '@top-left{content:"SZMAX";width:100mm;max-width:20mm;text-align:right;}'
               '@bottom-left{content:"SZMIN";width:5mm;min-width:30mm;max-width:60mm;text-align:right;}'
               '}body{font-family:sans-serif}</style><body>' + _para(2) + '</body>')
    o13 = os.path.join(work, "size.pdf")
    WebKitEngine().render(sz, o13)
    xml3 = subprocess.run(["pdftotext", "-bbox", o13, "-"], capture_output=True,
                          text=True, timeout=30).stdout.split("</page>", 1)[0]
    xmax = {}
    for m in re.finditer(r'<word xMin="[\d.]+" yMin="[\d.]+" xMax="([\d.]+)"[^>]*>(\w+)</word>', xml3):
        xmax[m.group(2)] = float(m.group(1))
    left = 18 * pt_per_mm
    c.check("max-width clamps box width",
            "SZMAX" in xmax and abs(xmax["SZMAX"] - (left + 20 * pt_per_mm)) < 12,
            f"xMax={xmax.get('SZMAX')} expected~{left + 20 * pt_per_mm:.0f}")
    c.check("min-width wins over max-width",
            "SZMIN" in xmax and abs(xmax["SZMIN"] - (left + 30 * pt_per_mm)) < 12,
            f"xMax={xmax.get('SZMIN')} expected~{left + 30 * pt_per_mm:.0f}")

    # Regression: content with alt text (`"X" / "alt"`) must not hang the
    # margin-content renderer (an unmatched `/` previously did not advance).
    alt = write(os.path.join(work, "altcontent.html"),
                '<style>@page{size:A5;margin:18mm;'
                '@top-left{content:"ALTX" / "alt";}}body{font-family:sans-serif}</style>'
                '<body>' + _para(2) + '</body>')
    o14 = os.path.join(work, "altcontent.pdf")
    try:
        WebKitEngine(timeout=30).render(alt, o14)
        c.check("content with alt text does not hang",
                "ALTX" in "\n".join(pdf_page_texts(o14)))
    except RuntimeError as e:
        c.check("content with alt text does not hang", False, str(e))

    # An engine keeps working after a failed print: the failure callbacks must
    # not leave state that cuts short or corrupts the next render.
    reuse = write(os.path.join(work, "reuse.html"),
                  '<style>@page{size:A5;margin:18mm}body{font-family:sans-serif}</style>'
                  '<body><p>REUSEMARK after a failed print</p></body>')
    reuse_eng = WebKitEngine(timeout=30)
    try:
        reuse_eng.render(reuse, os.path.join(work, "no_such_dir", "x.pdf"))
        failed = False
    except RuntimeError:
        failed = True
    o_reuse = os.path.join(work, "reuse.pdf")
    try:
        reuse_eng.render(reuse, o_reuse)
        txt = "\n".join(pdf_page_texts(o_reuse))
    except RuntimeError as e:
        txt = f"error: {e}"
    reuse_eng.close()
    c.check("engine renders a real document after a failed print",
            failed and "REUSEMARK" in txt, f"failed={failed} text={txt[:60]!r}")

    # Issue #9: an engine keeps working after a failed load. WebKit's default
    # load-failed handler loads an error page into the view; a later render must
    # neither be cancelled by that load nor print the error page.
    # Two documents with distinct markers, so a render that printed the
    # previous render's view is caught too.
    after_load = [write(os.path.join(work, f"after_load{i}.html"),
                        '<style>@page{size:A5;margin:18mm}body{font-family:sans-serif}</style>'
                        f'<body><p>LOADMARK{i} after a failed load</p></body>')
                  for i in range(2)]
    load_eng = WebKitEngine(timeout=30)
    try:
        load_eng.render(os.path.join(work, "no_such_file.html"), os.path.join(work, "nf.pdf"))
        load_failed = False
    except RuntimeError as e:
        load_failed = "No such file" in str(e)
    errors, texts = [], []
    for i in range(2):
        out = os.path.join(work, f"after_load{i}.pdf")
        try:
            load_eng.render(after_load[i], out)
            texts.append("\n".join(pdf_page_texts(out)))
        except RuntimeError as e:
            errors.append(str(e))
    load_eng.close()
    # Which of the two failures shows (a cancelled render, or the error page
    # printed) depends on timing, so one check asserts both renders are right.
    c.check("issue9: renders after a failed load print the document without error",
            load_failed and not errors and len(texts) == 2
            and all(f"LOADMARK{i}" in t and f"LOADMARK{1 - i}" not in t
                    and "Error opening" not in t for i, t in enumerate(texts)),
            f"load_failed={load_failed} errors={errors} texts={[t[:50] for t in texts]}")

    # Issue #11 (patch 0071, issue #4): a script that reads the @page rule through
    # the CSSOM and then mutates the cached sheet must not abort the web process.
    # EDITDONE is added after the edit, so a script that never reached it fails.
    cssom = write(os.path.join(work, "cssom_page.html"),
                  '<style>@page{size:A5;margin:20mm}p{color:black}body{font-family:sans-serif}</style>'
                  '<body><p>CSSOMMARK</p><script>'
                  'var rules=document.styleSheets[0].cssRules;'
                  'for(var i=0;i<rules.length;i++){var r=rules[i];'
                  'if(r.selectorText==="p"){r.style.setProperty("color","red");'
                  'document.body.insertAdjacentHTML("beforeend","<p>EDITDONE</p>");}}'
                  '</script></body>')
    o_cssom = os.path.join(work, "cssom_page.pdf")
    try:
        WebKitEngine(js=True).render(cssom, o_cssom)
        ctext = "\n".join(pdf_page_texts(o_cssom))
    except RuntimeError as e:
        ctext = f"error: {type(e).__name__}: {e}"
    c.check("issue11: a CSSOM edit next to an @page rule prints",
            "CSSOMMARK" in ctext and "EDITDONE" in ctext, ctext[:80])

    # P4: page declarations that follow a margin box must still apply.
    decl = write(os.path.join(work, "declafter.html"),
                 '<style>@page{@top-center{content:"DECLAFT";}'
                 'size:A5;margin:10mm;}body{font-family:sans-serif}</style>'
                 '<body>' + _para(2) + '</body>')
    o15 = os.path.join(work, "declafter.pdf")
    WebKitEngine().render(decl, o15)
    dw, dh = mediabox_mm(o15)
    c.check("declarations after a margin box apply (P4)",
            abs(dw - 148) < 3 and abs(dh - 210) < 3 and "DECLAFT" in "\n".join(pdf_page_texts(o15)),
            f"{dw:.0f}x{dh:.0f}mm")

    # P8: a higher-priority margin rule overrides only the properties it sets.
    casc = write(os.path.join(work, "cascade.html"),
                 '<style>@page{size:A5;margin:18mm;@top-left{content:"KEEP";}}'
                 '@page :first{@top-left{font-weight:bold;}}'
                 'body{font-family:sans-serif}</style><body>' + _para(2) + '</body>')
    o16 = os.path.join(work, "cascade.pdf")
    WebKitEngine().render(casc, o16)
    p1 = pdf_page_texts(o16)[0]
    c.check("higher-priority box keeps unset properties (P8)", "KEEP" in p1)

    # P7: a body-level named page (`body { page: report }`) selects @page report
    # for the whole document (size/margins in the engine, boxes in the fork).
    namedbody = write(os.path.join(work, "namedbody.html"),
                      '<style>@page report{size:A5;margin:10mm;'
                      '@top-center{content:"REPORT7";}}'
                      'body{page:report;font-family:sans-serif}</style>'
                      '<body>' + _para(2) + '</body>')
    o17 = os.path.join(work, "namedbody.pdf")
    WebKitEngine().render(namedbody, o17)
    nw, nh = mediabox_mm(o17)
    c.check("body named page applies size + boxes (P7)",
            abs(nw - 148) < 3 and abs(nh - 210) < 3
            and "REPORT7" in pdf_page_texts(o17)[0],
            f"{nw:.0f}x{nh:.0f}mm")

    # Long margin content wraps instead of being clipped at the band edge.
    words = " ".join(f"AA{i}" for i in range(1, 21))
    wrap = write(os.path.join(work, "wrap.html"),
                 f'<style>@page{{size:A5;margin:15mm;@top-left{{content:"{words}";font-size:8pt}}}}'
                 'body{font-family:sans-serif}</style><body><p>x</p></body>')
    o19 = os.path.join(work, "wrap.pdf")
    WebKitEngine().render(wrap, o19)
    wt = re.sub(r"\s+", " ", pdf_page_texts(o19)[0])
    c.check("long margin box wraps instead of clipping",
            all(f"AA{i}" in wt for i in range(1, 21)), wt[:80])

    # element() fidelity: block boundaries are kept and the running element's
    # text style is adopted (unless the margin rule overrides it).
    elem = write(os.path.join(work, "element.html"),
                 '<style>@page{size:A5;margin:15mm;@top-left{content:element(hdr)}}'
                 '.r{position:running(hdr);font-family:"DejaVu Sans Mono"}'
                 'body{font-family:sans-serif}</style>'
                 '<body><div class="r"><h1>AAA</h1>'
                 '<p>BBB <b>BOLDRUN</b> <i>ITALRUN</i></p></div><p>Bodytext</p></body>')
    o18 = os.path.join(work, "element.pdf")
    WebKitEngine().render(elem, o18)
    et = re.sub(r"\s+", " ", pdf_page_texts(o18)[0])
    efonts = set()
    for pg in PdfReader(o18).pages:
        res = pg.get("/Resources")
        if res and "/Font" in res:
            for f in res["/Font"].values():
                base = f.get_object().get("/BaseFont")
                if base:
                    efonts.add(str(base))
    c.check("element() keeps block text spacing",
            "AAA" in et and "BBB" in et and "AAABBB" not in et, et[:60])
    c.check("element() adopts the running element font",
            any("Mono" in f for f in efonts), str(sorted(efonts))[:100])
    c.check("element() preserves inline bold/italic runs",
            "BOLDRUN" in et and "ITALRUN" in et
            and any("Bold" in f for f in efonts),
            str(sorted(efonts))[:140])

    # Inline images in running elements (logos in element() headers).
    import struct
    import zlib

    def tiny_png(path, width=20, height=10):
        raw = b"".join(b"\x00" + b"\xff\x00\x00" * width for _ in range(height))

        def chunk(tag, data):
            return (struct.pack(">I", len(data)) + tag + data
                    + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff))

        with open(path, "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n"
                    + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
                    + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))

    tiny_png(os.path.join(work, "logo.png"))
    img = write(os.path.join(work, "logo.html"),
                '<style>@page{size:A5;margin:15mm;@top-left{content:element(hdr)}}'
                '.r{position:running(hdr);font-family:sans-serif}'
                'body{font-family:sans-serif}</style>'
                '<body><div class="r"><img src="logo.png"> LOGOHDR</div><p>Body</p></body>')
    o20 = os.path.join(work, "logo.pdf")
    WebKitEngine().render(img, o20)
    lt = " ".join(pdf_page_texts(o20))
    imgs = subprocess.run(["pdfimages", "-list", o20], capture_output=True,
                          text=True, timeout=30).stdout
    c.check("element() paints inline images",
            "LOGOHDR" in lt and "image" in imgs, imgs[-120:])

    # A running element's own background box is painted behind element() text.
    bghdr = write(os.path.join(work, "bghead.html"),
                  '<style>@page{size:A5;margin:15mm;@top-left{content:element(hdr)}}'
                  '.r{position:running(hdr);background:#ffcc00;font-family:sans-serif}'
                  'body{font-family:sans-serif}</style>'
                  '<body><div class="r">BGHDR</div><p>Body</p></body>')
    o21 = os.path.join(work, "bghead.pdf")
    WebKitEngine().render(bghdr, o21)
    subprocess.run(["pdftoppm", "-r", "40", "-f", "1", "-l", "1",
                    o21, os.path.join(work, "bg")], check=False, timeout=30)
    ppm_files = [f for f in os.listdir(work) if f.startswith("bg") and f.endswith(".ppm")]
    yellow = False
    if ppm_files:
        with open(os.path.join(work, ppm_files[0]), "rb") as f:
            data = f.read()
        head = data.split(b"\n", 3)
        width, height = map(int, head[1].split())
        pixels = head[3]
        for y in range(0, max(1, height // 4)):
            for x in range(0, width):
                i = (y * width + x) * 3
                if pixels[i] > 200 and pixels[i + 1] > 150 and pixels[i + 2] < 100:
                    yellow = True
                    break
            if yellow:
                break
    c.check("element() paints the running element background",
            "BGHDR" in " ".join(pdf_page_texts(o21)) and yellow,
            f"ppm={ppm_files[:1]} yellow={yellow}")

    # Nested block backgrounds inside a running element are painted too.
    nested_bg = write(os.path.join(work, "nestedbg.html"),
                      '<style>@page{size:A5;margin:15mm;@top-left{content:element(hdr)}}'
                      '.r{position:running(hdr);background:#ffcc00;font-family:sans-serif}'
                      '.inner{background:#00ccff;width:40px;height:12px}'
                      'body{font-family:sans-serif}</style>'
                      '<body><div class="r">NESTHDR<div class="inner"></div></div><p>Body</p></body>')
    o22 = os.path.join(work, "nestedbg.pdf")
    WebKitEngine().render(nested_bg, o22)
    subprocess.run(["pdftoppm", "-r", "40", "-f", "1", "-l", "1",
                    o22, os.path.join(work, "nbg")], check=False, timeout=30)
    nppm = [f for f in os.listdir(work) if f.startswith("nbg") and f.endswith(".ppm")]
    cyan = False
    if nppm:
        with open(os.path.join(work, nppm[0]), "rb") as f:
            data = f.read()
        head = data.split(b"\n", 3)
        width, height = map(int, head[1].split())
        pixels = head[3]
        for y in range(0, max(1, height // 4)):
            for x in range(0, width):
                i = (y * width + x) * 3
                if pixels[i] < 100 and pixels[i + 1] > 150 and pixels[i + 2] > 150:
                    cyan = True
                    break
            if cyan:
                break
    c.check("element() paints nested block backgrounds", cyan, f"ppm={nppm[:1]} cyan={cyan}")

    # Borders on nested boxes are painted in the element() margin box.
    bordered = write(os.path.join(work, "bordered.html"),
                     '<style>@page{size:A5;margin:15mm;@top-left{content:element(hdr)}}'
                     '.r{position:running(hdr);font-family:sans-serif}'
                     '.inner{border:2px solid #0000ff;width:40px;height:12px}'
                     'body{font-family:sans-serif}</style>'
                     '<body><div class="r">BORDHDR<div class="inner"></div></div><p>Body</p></body>')
    o23 = os.path.join(work, "bordered.pdf")
    WebKitEngine().render(bordered, o23)
    subprocess.run(["pdftoppm", "-r", "40", "-f", "1", "-l", "1",
                    o23, os.path.join(work, "bd")], check=False, timeout=30)
    bppm = [f for f in os.listdir(work) if f.startswith("bd") and f.endswith(".ppm")]
    blue = False
    if bppm:
        with open(os.path.join(work, bppm[0]), "rb") as f:
            data = f.read()
        head = data.split(b"\n", 3)
        width, height = map(int, head[1].split())
        pixels = head[3]
        for y in range(0, max(1, height // 4)):
            for x in range(0, width):
                i = (y * width + x) * 3
                if pixels[i] < 100 and pixels[i + 1] < 100 and pixels[i + 2] > 180:
                    blue = True
                    break
            if blue:
                break
    c.check("element() paints nested box borders", blue, f"ppm={bppm[:1]} blue={blue}")

    # Positioned text: a <br> inside a running element keeps its line break.
    lb = write(os.path.join(work, "linebreak.html"),
               '<style>@page{size:A5;margin:15mm;@top-left{content:element(hdr)}}'
               '.r{position:running(hdr);font-family:sans-serif}'
               'body{font-family:sans-serif}</style>'
               '<body><div class="r">LINE1<br>LINE2</div><p>Body</p></body>')
    o24 = os.path.join(work, "linebreak.pdf")
    WebKitEngine().render(lb, o24)
    xml = subprocess.run(["pdftotext", "-bbox", o24, "-"], capture_output=True,
                         text=True, timeout=30).stdout.split("</page>", 1)[0]
    ys = {}
    for m in re.finditer(r'<word xMin="[\d.]+" yMin="([\d.]+)"[^>]*>(LINE[12])</word>', xml):
        ys[m.group(2)] = float(m.group(1))
    c.check("element() keeps line-break positioning",
            "LINE1" in ys and "LINE2" in ys and abs(ys["LINE1"] - ys["LINE2"]) > 2.0,
            str(ys))

    # A narrow running element is painted as a real subtree (gradients too).
    grad = write(os.path.join(work, "gradient.html"),
                 '<style>@page{size:A5;margin:15mm;@top-left{content:element(hdr)}}'
                 '.g{position:running(hdr);display:inline-block;font-family:sans-serif;'
                 'background:linear-gradient(90deg,#ff0000,#0000ff);padding:2px 6px}'
                 'body{font-family:sans-serif}</style>'
                 '<body><div class="g">GRADHDR</div><p>Body</p></body>')
    o25 = os.path.join(work, "gradient.pdf")
    WebKitEngine().render(grad, o25)
    subprocess.run(["pdftoppm", "-r", "40", "-f", "1", "-l", "1",
                    o25, os.path.join(work, "gr")], check=False, timeout=30)
    gppm = [f for f in os.listdir(work) if f.startswith("gr") and f.endswith(".ppm")]
    red = blue = False
    if gppm:
        with open(os.path.join(work, gppm[0]), "rb") as f:
            data = f.read()
        head = data.split(b"\n", 3)
        width, height = map(int, head[1].split())
        pixels = head[3]
        for y in range(0, max(1, height // 4)):
            for x in range(0, width):
                i = (y * width + x) * 3
                r, g, b = pixels[i], pixels[i + 1], pixels[i + 2]
                if r > 180 and g < 100 and b < 100:
                    red = True
                if b > 180 and r < 100 and g < 100:
                    blue = True
    c.check("element() paints a narrow subtree with gradients", red and blue,
            f"ppm={gppm[:1]} red={red} blue={blue}")

    # Wide, plain running text reflows at the margin-box width: the font is not
    # shrunk, lines wrap inside the box, and the subtree keeps its text/images.
    reflow = write(os.path.join(work, "reflow.html"),
                   '<style>@page{size:A5;margin:25mm;@top-left{content:element(hdr)}}'
                   '.r{position:running(hdr);display:block;width:400px;background:#ffcc00;'
                   'font-family:sans-serif;font-size:12px}'
                   'body{font-family:sans-serif;font-size:12px}</style>'
                   '<body><div class="r">HEADERSTART alpha beta gamma delta epsilon '
                   '<b>BOLDWORD</b> <i>ITALWORD</i><br>SECONDLINE nu xi omicron '
                   '<img src="logo.png"> IMGEND</div><p>BODYWORD body text</p></body>')
    o26 = os.path.join(work, "reflow.pdf")
    WebKitEngine(timeout=180).render(reflow, o26)
    xml = subprocess.run(["pdftotext", "-bbox", o26, "-"], capture_output=True,
                         text=True, timeout=30).stdout.split("</page>", 1)[0]
    words = []
    for m in re.finditer(
            r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)"[^>]*>([^<]+)</word>',
            xml):
        words.append({"x0": float(m.group(1)), "y0": float(m.group(2)),
                      "x1": float(m.group(3)), "y1": float(m.group(4)),
                      "text": m.group(5)})
    band = 25.0 * 72.0 / 25.4
    header = [w for w in words if w["y0"] < band]
    htext = " ".join(w["text"] for w in header).split()
    hlines = sorted({round(w["y0"], 1) for w in header})
    hheights = sorted({round(w["y1"] - w["y0"], 2) for w in header})
    hright = band + (419.53 - 2.0 * band) / 3.0
    expected = ["HEADERSTART", "alpha", "beta", "gamma", "delta", "epsilon",
                "BOLDWORD", "ITALWORD", "SECONDLINE", "nu", "xi", "omicron",
                "IMGEND"]
    subprocess.run(["pdftoppm", "-r", "40", "-f", "1", "-l", "1",
                    o26, os.path.join(work, "rf")], check=False, timeout=30)
    rfppm = [f for f in os.listdir(work) if f.startswith("rf") and f.endswith(".ppm")]
    has_logo = False
    if rfppm:
        with open(os.path.join(work, rfppm[0]), "rb") as f:
            data = f.read()
        head = data.split(b"\n", 3)
        width, height = map(int, head[1].split())
        pixels = head[3]
        band_px = int(25.0 / 210.0 * height)
        for y in range(0, max(1, band_px)):
            for x in range(width):
                i = (y * width + x) * 3
                if pixels[i] > 180 and pixels[i + 1] < 100 and pixels[i + 2] < 100:
                    has_logo = True
                    break
            if has_logo:
                break
    c.check("element() reflows wide text at the box width",
            htext == expected
            and len(hlines) >= 2
            and min(hheights) >= 7.0
            and all(w["x1"] <= hright + 1.0 for w in header)
            and has_logo,
            f"lines={len(hlines)} heights={hheights} right={hright:.1f} "
            f"max_x={max((w['x1'] for w in header), default=None)} logo={has_logo}")

    # Forced breaks survive reflow even when the text before them fits one line.
    brk = write(os.path.join(work, "reflow-br.html"),
                '<style>@page{size:A5;margin:25mm;@top-left{content:element(hdr)}}'
                '.r{position:running(hdr);display:block;width:400px;'
                'font-family:sans-serif;font-size:12px}'
                'body{font-family:sans-serif;font-size:12px}</style>'
                '<body><div class="r">AAA <b>BBB</b><br>CCC DDD</div>'
                '<p>Body</p></body>')
    o27 = os.path.join(work, "reflow-br.pdf")
    WebKitEngine(timeout=180).render(brk, o27)
    xml = subprocess.run(["pdftotext", "-bbox", o27, "-"], capture_output=True,
                         text=True, timeout=30).stdout.split("</page>", 1)[0]
    bwords = {}
    for m in re.finditer(
            r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)"[^>]*>([^<]+)</word>',
            xml):
        if float(m.group(2)) < 25.0 * 72.0 / 25.4:
            bwords[m.group(5)] = float(m.group(2))
    c.check("element() keeps forced breaks while reflowing",
            all(k in bwords for k in ("AAA", "BBB", "CCC", "DDD"))
            and abs(bwords.get("AAA", 0) - bwords.get("BBB", 0)) < 1.0
            and bwords.get("CCC", 0) > bwords.get("BBB", 0) + 5.0,
            f"y={bwords}")

    # Block boundaries also force a break during reflow.
    blk = write(os.path.join(work, "reflow-block.html"),
                '<style>@page{size:A5;margin:25mm;@top-left{content:element(hdr)}}'
                '.r{position:running(hdr);display:block;width:400px;'
                'font-family:sans-serif;font-size:12px}'
                'body{font-family:sans-serif;font-size:12px}</style>'
                '<body><div class="r"><h1>AAA</h1><p>BBB</p></div>'
                '<p>Body</p></body>')
    o27b = os.path.join(work, "reflow-block.pdf")
    WebKitEngine(timeout=180).render(blk, o27b)
    xml = subprocess.run(["pdftotext", "-bbox", o27b, "-"], capture_output=True,
                         text=True, timeout=30).stdout.split("</page>", 1)[0]
    bly = {}
    for m in re.finditer(
            r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)"[^>]*>([^<]+)</word>',
            xml):
        if float(m.group(2)) < 25.0 * 72.0 / 25.4:
            bly[m.group(5)] = float(m.group(2))
    c.check("element() keeps block boundaries while reflowing",
            "AAA" in bly and "BBB" in bly and bly["BBB"] > bly["AAA"] + 5.0,
            f"y={bly}")

    # A wide gradient is not reflowable: it keeps the exact-scaling path and
    # must still paint both gradient colours.
    wgrad = write(os.path.join(work, "wide-gradient.html"),
                  '<style>@page{size:A5;margin:25mm;@top-left{content:element(hdr)}}'
                  '.g{position:running(hdr);display:inline-block;width:400px;height:12px;'
                  'background:linear-gradient(90deg,#ff0000,#0000ff);'
                  'font-family:sans-serif}</style>'
                  '<body><div class="g">WIDEGRAD</div><p>Body</p></body>')
    o28 = os.path.join(work, "wide-gradient.pdf")
    WebKitEngine(timeout=180).render(wgrad, o28)
    subprocess.run(["pdftoppm", "-r", "40", "-f", "1", "-l", "1",
                    o28, os.path.join(work, "wg")], check=False, timeout=30)
    wgppm = [f for f in os.listdir(work) if f.startswith("wg") and f.endswith(".ppm")]
    wred = wblue = False
    if wgppm:
        with open(os.path.join(work, wgppm[0]), "rb") as f:
            data = f.read()
        head = data.split(b"\n", 3)
        width, height = map(int, head[1].split())
        pixels = head[3]
        for y in range(0, max(1, height // 4)):
            for x in range(width):
                i = (y * width + x) * 3
                r, g, b = pixels[i], pixels[i + 1], pixels[i + 2]
                if r > 180 and g < 100 and b < 100:
                    wred = True
                if b > 180 and r < 100 and g < 100:
                    wblue = True
    c.check("element() wide gradient still scales exactly", wred and wblue,
            f"ppm={wgppm[:1]} red={wred} blue={wblue}")

    # A reflowed block taller than the margin band is bounded: it must not
    # spill into the page content.
    tall = write(os.path.join(work, "reflow-tall.html"),
                 '<style>@page{size:A5;margin:15mm;@top-left{content:element(hdr)}}'
                 '.r{position:running(hdr);display:block;width:400px;'
                 'font-family:sans-serif;font-size:12px}'
                 'body{font-family:sans-serif;font-size:12px}</style>'
                 '<body><div class="r">HEADERSTART alpha beta gamma delta epsilon '
                 'zeta eta theta iota kappa lambda mu nu xi omicron pi rho sigma tau'
                 '</div><p>BODYWORD body text</p></body>')
    o29 = os.path.join(work, "reflow-tall.pdf")
    WebKitEngine(timeout=180).render(tall, o29)
    xml = subprocess.run(["pdftotext", "-bbox", o29, "-"], capture_output=True,
                         text=True, timeout=30).stdout.split("</page>", 1)[0]
    tband = 15.0 * 72.0 / 25.4
    theader = []
    tbody = []
    for m in re.finditer(
            r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)"[^>]*>([^<]+)</word>',
            xml):
        item = (float(m.group(2)), float(m.group(4)), m.group(5))
        (theader if item[0] < tband else tbody).append(item)
    c.check("element() reflowed block taller than the band is bounded",
            any(w[2] == "HEADERSTART" for w in theader)
            and theader and max(w[1] for w in theader) <= tband + 1.0
            and tbody and min(w[0] for w in tbody) >= tband - 1.0,
            f"header_max_y={max((w[1] for w in theader), default=None)} "
            f"band={tband:.1f} body_min_y={min((w[0] for w in tbody), default=None)}")

    # A wide running element with a nested block is laid out at the margin-box
    # width before print, so the block reflows instead of being uniformly
    # scaled. The nested block keeps its background/border.
    subtree = write(os.path.join(work, "subtree.html"),
                    '<style>@page{size:A5;margin:25mm;@top-left{content:element(hdr)}}'
                    '.r{position:running(hdr);display:block;width:400px;'
                    'font-family:sans-serif;font-size:12px}'
                    '.inner{background:#00ffff;border:1px solid #000;padding:2px}'
                    'body{font-family:sans-serif;font-size:12px}</style>'
                    '<body><div class="r"><div class="inner">NESTEDSTART alpha beta '
                    'gamma delta epsilon zeta eta theta iota kappa lambda mu '
                    'NESTEDEND</div></div><p>BODYWORD body text</p></body>')
    o30 = os.path.join(work, "subtree.pdf")
    WebKitEngine(timeout=180).render(subtree, o30)
    xml = subprocess.run(["pdftotext", "-bbox", o30, "-"], capture_output=True,
                         text=True, timeout=30).stdout.split("</page>", 1)[0]
    swords = []
    for m in re.finditer(
            r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)"[^>]*>([^<]+)</word>',
            xml):
        swords.append({"x0": float(m.group(1)), "y0": float(m.group(2)),
                       "x1": float(m.group(3)), "y1": float(m.group(4)),
                       "text": m.group(5)})
    sband = 25.0 * 72.0 / 25.4
    shdr = [w for w in swords if w["y0"] < sband]
    sright = sband + (419.53 - 2.0 * sband) / 3.0
    ssubprocess = subprocess.run(["pdftoppm", "-r", "40", "-f", "1", "-l", "1",
                                  o30, os.path.join(work, "st")],
                                 check=False, timeout=30)
    stppm = [f for f in os.listdir(work) if f.startswith("st") and f.endswith(".ppm")]
    cyan = False
    if stppm:
        with open(os.path.join(work, stppm[0]), "rb") as f:
            data = f.read()
        head = data.split(b"\n", 3)
        width, height = map(int, head[1].split())
        pixels = head[3]
        band_px = int(25.0 / 210.0 * height)
        for y in range(0, max(1, band_px)):
            for x in range(width):
                i = (y * width + x) * 3
                if pixels[i] < 100 and pixels[i + 1] > 180 and pixels[i + 2] > 180:
                    cyan = True
                    break
            if cyan:
                break
    c.check("element() subtree reflows at the box width",
            len(PdfReader(o30).pages) == 1
            and "NESTEDSTART" in " ".join(w["text"] for w in shdr)
            and "NESTEDEND" in " ".join(w["text"] for w in shdr)
            and len({round(w["y0"], 1) for w in shdr}) >= 3
            and all(w["x1"] <= sright + 1.0 for w in shdr)
            and min(w["y1"] - w["y0"] for w in shdr) >= 7.0
            and cyan,
            f"pages={len(PdfReader(o30).pages)} lines="
            f"{len({round(w['y0'], 1) for w in shdr})} right={sright:.1f} "
            f"max_x={max((w['x1'] for w in shdr), default=None)} cyan={cyan}")

    o30b = os.path.join(work, "subtree-2.pdf")
    WebKitEngine(timeout=180).render(subtree, o30b)
    c.check("element() subtree reflow is repeatable",
            pdf_page_texts(o30) == pdf_page_texts(o30b)
            and len(PdfReader(o30).pages) == len(PdfReader(o30b).pages),
            f"pages={len(PdfReader(o30).pages)}/"
            f"{len(PdfReader(o30b).pages)} "
            f"same_text={pdf_page_texts(o30) == pdf_page_texts(o30b)}")

    # A tall nested subtree is height-bounded instead of spilling into the page.
    tall_sub = write(os.path.join(work, "subtree-tall.html"),
                     '<style>@page{size:A5;margin:15mm;@top-left{content:element(hdr)}}'
                     '.r{position:running(hdr);display:block;width:400px;'
                     'font-family:sans-serif;font-size:12px}'
                     '.inner{border:1px solid #000;padding:2px}'
                     'body{font-family:sans-serif;font-size:12px}</style>'
                     '<body><div class="r"><div class="inner">NESTEDSTART alpha beta '
                     'gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi '
                     'omicron pi rho sigma tau NESTEDEND</div></div>'
                     '<p>BODYWORD body text</p></body>')
    o31 = os.path.join(work, "subtree-tall.pdf")
    WebKitEngine(timeout=180).render(tall_sub, o31)
    xml = subprocess.run(["pdftotext", "-bbox", o31, "-"], capture_output=True,
                         text=True, timeout=30).stdout.split("</page>", 1)[0]
    tband = 15.0 * 72.0 / 25.4
    thdr = []
    tbody = []
    for m in re.finditer(
            r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)"[^>]*>([^<]+)</word>',
            xml):
        item = (float(m.group(2)), float(m.group(4)), m.group(5))
        (thdr if item[0] < tband else tbody).append(item)
    c.check("element() subtree reflow is height-bounded",
            any(w[2] == "NESTEDSTART" for w in thdr)
            and thdr and max(w[1] for w in thdr) <= tband + 1.0
            and tbody and min(w[0] for w in tbody) >= tband - 1.0,
            f"header_max_y={max((w[1] for w in thdr), default=None)} "
            f"band={tband:.1f} body_min_y={min((w[0] for w in tbody), default=None)}")

    # One running element used in a wide and a narrow margin box gets a layout
    # per box width (plan 011).
    perbox = write(os.path.join(work, "perbox.html"),
                   '<style>@page{size:A5;margin:25mm;'
                   '@top-left{content:element(hdr)};'
                   '@top-left-corner{content:element(hdr)}}'
                   '#hdr{position:running(hdr);display:block;width:400px;'
                   'font-family:sans-serif;font-size:12px;background:#00ffff}'
                   '.inner{border:1px solid #000;padding:2px}'
                   'body{font-family:sans-serif;font-size:12px}</style>'
                   '<body><div id="hdr"><div class="inner">PSTART alpha beta '
                   'gamma delta epsilon zeta eta theta iota kappa lambda mu nu '
                   'xi omicron pi rho sigma tau PEND'
                   '</div></div><p>BODYWORD body text</p></body>')
    o32 = os.path.join(work, "perbox.pdf")
    WebKitEngine(timeout=180).render(perbox, o32)
    xml = subprocess.run(["pdftotext", "-bbox", o32, "-"], capture_output=True,
                         text=True, timeout=30).stdout.split("</page>", 1)[0]
    pwords = []
    for m in re.finditer(
            r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)"[^>]*>([^<]+)</word>',
            xml):
        pwords.append({"x0": float(m.group(1)), "y0": float(m.group(2)),
                       "x1": float(m.group(3)), "y1": float(m.group(4)),
                       "text": m.group(5)})
    pband = 25.0 * 72.0 / 25.4
    pmargin = 25.0 * 72.0 / 25.4
    pthird = (419.53 - 2.0 * pmargin) / 3.0
    pcorner = [w for w in pwords if w["y0"] < pband and w["x0"] < pmargin]
    ptop = [w for w in pwords if w["y0"] < pband and w["x0"] >= pmargin]
    ptext = pdf_page_texts(o32)
    subprocess.run(["pdftoppm", "-r", "40", "-f", "1", "-l", "1",
                    o32, os.path.join(work, "pb")], check=False, timeout=30)
    pbppm = [f for f in os.listdir(work) if f.startswith("pb") and f.endswith(".ppm")]
    corner_cyan = False
    if pbppm:
        with open(os.path.join(work, pbppm[0]), "rb") as f:
            data = f.read()
        head = data.split(b"\n", 3)
        width, height = map(int, head[1].split())
        pixels = head[3]
        margin_px = int(25.0 / 25.4 * 40)
        for y in range(0, max(1, margin_px)):
            for x in range(0, max(1, margin_px)):
                i = (y * width + x) * 3
                if pixels[i] < 100 and pixels[i + 1] > 180 and pixels[i + 2] > 180:
                    corner_cyan = True
                    break
            if corner_cyan:
                break

    def words_per_line(group):
        counts = {}
        for w in group:
            key = round(w["y0"], 1)
            counts[key] = counts.get(key, 0) + 1
        return sorted(counts.values())

    pcorner_wpl = words_per_line(pcorner)
    ptop_wpl = words_per_line(ptop)
    c.check("element() per-box layouts reflow independently",
            len(PdfReader(o32).pages) == 1
            and "PSTART" in " ".join(w["text"] for w in pcorner)
            and "PEND" in " ".join(w["text"] for w in pcorner)
            and "PSTART" in " ".join(w["text"] for w in ptop)
            and "PEND" in " ".join(w["text"] for w in ptop)
            and (len({round(w["y0"], 1) for w in pcorner})
                    > len({round(w["y0"], 1) for w in ptop})
                or max(w["x1"] for w in pcorner) + 20.0
                    < max(w["x1"] for w in ptop))
            and all(w["x1"] <= pmargin + 1.0 for w in pcorner)
            and all(w["x1"] <= pmargin + pthird + 1.0 for w in ptop)
            and pcorner_wpl != ptop_wpl
            and len({round(w["y0"], 1) for w in pcorner})
                != len({round(w["y0"], 1) for w in ptop})
            and corner_cyan
            and " ".join(ptext).count("PSTART") == 2
            and " ".join(ptext).count("PEND") == 2,
            f"pages={len(PdfReader(o32).pages)} "
            f"corner_lines={len({round(w['y0'], 1) for w in pcorner})} "
            f"top_lines={len({round(w['y0'], 1) for w in ptop})} "
            f"corner_max_x={max((w['x1'] for w in pcorner), default=None)} "
            f"top_max_x={max((w['x1'] for w in ptop), default=None)} "
            f"corner_h={sorted({round(w['y1'] - w['y0'], 2) for w in pcorner})} "
            f"corner_wpl={pcorner_wpl} top_wpl={ptop_wpl} "
            f"cyan={corner_cyan} "
            f"starts={' '.join(ptext).count('PSTART')} ends={' '.join(ptext).count('PEND')}")

    o32b = os.path.join(work, "perbox-2.pdf")
    WebKitEngine(timeout=180).render(perbox, o32b)
    c.check("element() per-box layouts are repeatable",
            pdf_page_texts(o32) == pdf_page_texts(o32b)
            and len(PdfReader(o32).pages) == len(PdfReader(o32b).pages),
            f"same_text={pdf_page_texts(o32) == pdf_page_texts(o32b)} "
            f"pages={len(PdfReader(o32).pages)}/{len(PdfReader(o32b).pages)}")

    # A margin-rule width override gets its own capture.
    wrule = write(os.path.join(work, "widthrule.html"),
                  '<style>@page{size:A5;margin:25mm;'
                  '@top-left{content:element(hdr);width:200px}}'
                  '.r{position:running(hdr);display:block;width:400px;'
                  'font-family:sans-serif;font-size:12px}'
                  '.inner{border:1px solid #000;padding:2px}'
                  'body{font-family:sans-serif;font-size:12px}</style>'
                  '<body><div class="r"><div class="inner">WRSTART alpha beta '
                  'gamma delta epsilon zeta eta theta iota kappa lambda WREND'
                  '</div></div><p>BODYWORD</p></body>')
    o33 = os.path.join(work, "widthrule.pdf")
    WebKitEngine(timeout=180).render(wrule, o33)
    xml = subprocess.run(["pdftotext", "-bbox", o33, "-"], capture_output=True,
                         text=True, timeout=30).stdout.split("</page>", 1)[0]
    rwords = []
    for m in re.finditer(
            r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)"[^>]*>([^<]+)</word>',
            xml):
        rwords.append({"x0": float(m.group(1)), "y0": float(m.group(2)),
                       "x1": float(m.group(3)), "y1": float(m.group(4)),
                       "text": m.group(5)})
    rband = 25.0 * 72.0 / 25.4
    rhdr = [w for w in rwords if w["y0"] < rband]
    rtext = " ".join(w["text"] for w in rhdr)
    rmax = max((w["x1"] for w in rhdr), default=None)
    c.check("element() per-rule width gets its own layout",
            len(PdfReader(o33).pages) == 1
            and "WRSTART" in rtext and "WREND" in rtext
            and rmax is not None and rmax > rband + 130.0
            and rmax <= rband + 200.0 + 1.0,
            f"pages={len(PdfReader(o33).pages)} max_x={rmax} "
            f"left={rband:.1f} text={rtext[:80]}")

    # A side box uses the content-height candidate.
    side = write(os.path.join(work, "sidebox.html"),
                 '<style>@page{size:A5;margin:25mm;'
                 '@left-middle{content:element(hdr)}}'
                 '.r{position:running(hdr);display:block;width:400px;'
                 'font-family:sans-serif;font-size:12px}'
                 '.inner{border:1px solid #000;padding:2px}'
                 'body{font-family:sans-serif;font-size:12px}</style>'
                 '<body><div class="r"><div class="inner">SIDESTART alpha beta '
                 'gamma delta epsilon zeta eta theta SIDEEND</div></div>'
                 '<p>BODYWORD</p></body>')
    o34 = os.path.join(work, "sidebox.pdf")
    WebKitEngine(timeout=180).render(side, o34)
    stext = " ".join(pdf_page_texts(o34))
    c.check("element() side box uses its own layout",
            len(PdfReader(o34).pages) == 1
            and "SIDESTART" in stext and "SIDEEND" in stext,
            f"pages={len(PdfReader(o34).pages)} "
            f"start={'SIDESTART' in stext} end={'SIDEEND' in stext}")

    # P10: running/footnote elements must not occupy flow space.
    def word_y(pdf, word):
        xml = subprocess.run(["pdftotext", "-bbox", pdf, "-"], capture_output=True,
                             text=True, timeout=30).stdout.split("</page>", 1)[0]
        for m in re.finditer(r'<word xMin="[\d.]+" yMin="([\d.]+)"[^>]*>([^<]+)</word>', xml):
            if m.group(2) == word:
                return float(m.group(1))
        return None

    tpl = ('<style>@page{size:A5;margin:15mm}body{font-family:sans-serif}</style>'
           '<body>%s<p>Line%s</p><p>AFTERWORD</p></body>')
    d0 = write(os.path.join(work, "flow0.html"), tpl % ("", ""))
    dr = write(os.path.join(work, "flowr.html"), tpl % ('<div style="position:running(hdr)">RUNBLOCK</div>', ""))
    df = write(os.path.join(work, "flowf.html"), tpl % ("", '<span style="float:footnote">FNSPACE</span>'))
    ys = {}
    for key, src in (("base", d0), ("run", dr), ("fn", df)):
        out = os.path.join(work, key + ".pdf")
        WebKitEngine().render(src, out)
        ys[key] = word_y(out, "AFTERWORD")
    c.check("running/footnote elements occupy no flow space (P10)",
            None not in ys.values()
            and abs(ys["run"] - ys["base"]) < 1.0
            and abs(ys["fn"] - ys["base"]) < 1.0,
            str(ys))

    # #30: a selector set from script takes the same page selectors as a style sheet.
    sel = write(os.path.join(work, "selector.html"),
                '<style>@page{size:A5;margin:20mm}'
                '@page :first{@top-center{content:"SETNTH";}}'
                'body{font-family:sans-serif}</style>'
                '<body>' + _para(60) +
                '<script>document.styleSheets[0].cssRules[1].selectorText=":nth(2)"</script></body>')
    osel = os.path.join(work, "selector.pdf")
    WebKitEngine(js=True).render(sel, osel)
    where = [i + 1 for i, p in enumerate(pdf_page_texts(osel)) if "SETNTH" in p]
    c.check("selectorText set to :nth(2) from script applies (#30)", where == [2], f"on pages {where}")

    # #30: a page name outranks a pseudo-class, whatever the order of the rules.
    win = write(os.path.join(work, "wins.html"),
                '<style>@page{size:A5;margin:20mm}'
                '@page chap:first{@top-center{content:"NAMEDFIRST";}}'
                '@page :first{@top-center{content:"PLAINFIRST";}}'
                'body{font-family:sans-serif;page:chap}</style>'
                '<body><p>body</p></body>')
    owin = os.path.join(work, "wins.pdf")
    WebKitEngine().render(win, owin)
    t = pdf_page_texts(owin)[0]
    c.check("@page name:first wins over a later @page :first (#30)",
            "NAMEDFIRST" in t and "PLAINFIRST" not in t, t.strip()[:60])

    # #34: a block with another page name than the block before it starts a new page.
    def named_pages(name, body, css=""):
        html = write(os.path.join(work, f"names_{name}.html"),
                     '<style>@page{size:A5;margin:20mm;@top-left{content:"DEF"}}'
                     '@page a{@top-left{content:"AAA"}}@page b{@top-left{content:"BBB"}}'
                     'body{font-family:sans-serif}.a{page:a}.b{page:b}.f{float:left}.abs{position:absolute}'
                     f'{css}</style><body>{body}</body>')
        pdf = os.path.join(work, f"names_{name}.pdf")
        WebKitEngine().render(html, pdf)
        return [" ".join(p.split()) for p in pdf_page_texts(pdf)]

    for name, body, css, want in (
            ("between", "<p>1</p><p class=a>2</p><p>3</p>", "", ["DEF 1", "AAA 2", "DEF 3"]),
            ("two names", "<p class=a>1</p><p class=b>2</p>", "", ["AAA 1", "BBB 2"]),
            ("same name", "<p class=a>1</p><p class=a>2</p><div class=a><p>3</p></div>", "", ["AAA 1 2 3"]),
            ("no names", "<p>1</p><div><p>2</p></div>", "", ["DEF 1 2"]),
            ("first block of a section", "<p>1</p><div><p class=a>2</p><p class=a>3</p></div>", "", ["DEF 1", "AAA 2 3"]),
            ("last block of a section", "<div><p>1</p><p class=a>2</p></div><p>3</p>", "", ["DEF 1", "AAA 2", "DEF 3"]),
            ("name goes on after a section", "<div><p>1</p><p class=a>2</p></div><p class=a>3</p>", "", ["DEF 1", "AAA 2 3"]),
            ("name of the body", "<p>1</p><p class=b>2</p><p>3</p>", "body{page:a}", ["AAA 1", "BBB 2", "AAA 3"]),
            ("auto takes the parent's", "<div class=a><p>1</p><p style='page:auto'>2</p></div>", "", ["AAA 1 2"]),
            ("float", "<p>1</p><p class='a f'>2</p><p>3</p>", "", "DEF"),
            ("positioned", "<p>1</p><p class='a abs'>2</p><p>3</p>", "", "DEF"),
            ("explicit breaks too", "<p>1</p><p class=a style='break-before:page;break-after:page'>2</p><p>3</p>", "",
             ["DEF 1", "AAA 2", "DEF 3"]),
            ("break after, in a section", "<p>1</p><div><p class=a style='break-after:page'>2</p></div><p>3</p>", "",
             ["DEF 1", "AAA 2", "DEF 3"]),
            ("break before, in a section", "<p>1</p><div style='padding:9pt'><p class=a style='break-before:page'>2</p></div><p>3</p>", "",
             ["DEF 1", "AAA 2", "DEF 3"]),
            ("break in a named section", "<p>1</p><section class=a style='padding:9pt'><h1 style='break-before:page'>2</h1></section>", "",
             ["DEF 1", "AAA 2"]),
            ("break at the end of a named section",
             "<p>1</p><section class=a style='padding-bottom:9pt'><p style='break-after:page'>2</p></section><p>3</p>", "",
             ["DEF 1", "AAA 2", "DEF 3"]),
            ("flex item", "<p>1</p><div style='display:flex'><div class=b>2</div></div><p>3</p>", "body{page:a}", ["AAA 1 2 3"]),
            ("table cell", "<p>1</p><table><tr><td class=b>2</table><p>3</p>", "body{page:a}", ["AAA 1 2 3"]),
            ("block in an inline", "<p>1</p><a href=x>t<div class=a>2</div></a><p>3</p>", "", ["DEF 1 t 2 3"]),
            ("anchor before a heading", "<p style='break-after:page'>1</p><a id=x></a><h1 class=a>2</h1>", "", ["DEF 1", "AAA 2"]),
            ("anchor between equal names", "<div class=a>1</div><a id=x></a><p class=a>2</p>", "", ["AAA 1 2"]),
            ("anchor at the start of a section", "<p>1</p><section><a id=x></a><p class=a>2</p></section>", "", ["DEF 1", "AAA 2"]),
            ("empty block with a break", "<p>1</p><div style='break-after:page'></div><p class=a>2</p>", "", ["DEF 1", "AAA 2"]),
            ("fieldset with a legend", "<p>1</p><fieldset><legend>T</legend><p class=a>2</p></fieldset>", "", ["DEF 1", "AAA T 2"]),
            ("blocks in a table cell", "<table><tr><td><p>1</p><section class=a>2</section><p>3</p></table>", "", ["DEF 1", "AAA 2", "DEF 3"]),
            ("blocks in a flex item", "<div style='display:flex'><div><p>1</p><section class=a>2</section><p>3</p></div></div>", "",
             ["DEF 1", "AAA 2", "DEF 3"]),
            ("section in a flex body", "<section class=a>1</section>", "body{display:flex;flex-direction:column}", ["AAA 1"]),
            ("positioned cover", "<div class='a abs'>1</div>", "html,body{height:100%;margin:0}", ["AAA 1"]),
            ("coloured cover", "<section class=a style='position:relative;height:300px'><h1 class=abs>1</h1></section><p>2</p>", "body{page:b}",
             ["AAA 1", "BBB 2"]),
            ("block image", "<p>1</p><svg class=a style='display:block' width=50 height=50><rect width=50 height=50 /></svg><p>3</p>", "",
             ["DEF 1", "AAA", "DEF 3"]),
            ("scrolling wrapper", "<div style='overflow:auto'><section class=a>1</section></div>", "", ["AAA 1"]),
            ("blocks in a block in an inline", "<a href=x><div><p>1</p><section class=a>2</section></div></a>", "", ["DEF 1 2"]),
            ("vertical document", "<p>1</p><p class=a>2</p>", "html{writing-mode:vertical-rl}", ["DEF 1", "AAA 2"]),
            ("vertical document, left to right", "<p>1</p><p class=a>2</p>", "html{writing-mode:vertical-lr}", ["DEF 1", "AAA 2"]),
            ("shifted box", "<div style='height:590px'>1</div><p style='position:relative;top:40px;margin:0;height:9px'></p><p class=a>2</p>",
             "body{margin:0}", ["DEF 1", "AAA 2"]),
            ("text and a block", "1<p class=a>2</p>3", "", ["DEF 1", "AAA 2", "DEF 3"]),
            ("table", "<p>1</p><table class=a><tr><td>2</table><p>3</p>", "", ["DEF 1", "AAA 2", "DEF 3"]),
            ("longer than a page", "<p>1</p><div class=a>" + "<p>x</p>" * 30 + "</div><p>3</p>", "", 4)):
        got = named_pages(name.replace(" ", "_").replace("'", ""), body, css)
        if want == "DEF":  # out of flow: no page and no name of its own
            ok = len(got) == 1 and got[0].startswith("DEF")
        elif isinstance(want, int):
            ok = got[0] == "DEF 1" and got[-1] == "DEF 3" and len(got) >= want and all(p.startswith("AAA") for p in got[1:-1])
        else:
            ok = got == want
        c.check(f"page names: {name} (#34)", ok, f"{[p[:24] for p in got]}")

    # A block that ends exactly at the page end: the margin of the next one must not add a page.
    def pages_after(height, margin):
        return len(named_pages(f"full_{height}_{margin}", f"<div style='height:{height}px'>1</div><p class=a style='margin:{margin}px 0'>2</p>",
                               "body{margin:0}"))
    # A block that only print shows starts at the top of its page, wherever the one before it ends.
    def top_of_second(height):
        named_pages(f"print_only_{height}", f"<div style='height:{height}px'>1</div><div class='a c'>two</div>",
                    "body{margin:0}.c{display:none}@media print{.c{display:block}}")
        words = subprocess.run(["pdftotext", "-bbox", "-f", "2", "-l", "2", os.path.join(work, f"names_print_only_{height}.pdf"), "-"],
                               capture_output=True, text=True).stdout
        found = re.search(r'yMin="([0-9.]+)"[^>]*>two<', words)
        return float(found.group(1)) if found else None
    tops = [top_of_second(h) for h in (300, 580, 590, 598)]
    c.check("page names: a block that only print shows starts at the page top (#34)",
            None not in tops and max(tops) - min(tops) < 1, f"{tops}")

    heights = range(598, 606)
    without, with_margin = ([pages_after(h, m) for h in heights] for m in (0, 16))
    c.check("page names: a block that fills its page (#34)", without == with_margin and set(without) == {2, 3}, f"{without} {with_margin}")

    return c.done()


if __name__ == "__main__":
    sys.exit(main())
