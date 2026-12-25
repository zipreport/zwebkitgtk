#!/usr/bin/env python3
"""P9: vertical writing margin boxes and multi-column pagination."""
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from _common import Checker, gtk_init, pdf_page_texts, write  # noqa: E402

WORD_RE = re.compile(
    r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)"[^>]*>([^<]+)</word>')


def _pages_xml(pdf):
    return subprocess.run(["pdftotext", "-bbox", pdf, "-"], capture_output=True,
                          text=True, timeout=30).stdout.split("</page>")[:-1]


def _first_page_xml(pdf):
    return _pages_xml(pdf)[0]


def ink_box(pdf, text):
    """Union bbox of a header's glyphs. Rotated words are extracted as
    individual glyphs by pdftotext, so aggregate them instead of matching a
    single word."""
    xs0, ys0, xs1, ys1 = [], [], [], []
    for m in WORD_RE.finditer(_first_page_xml(pdf)):
        if m.group(5) in text or m.group(5) == text:
            x0, y0, x1, y1 = map(float, m.groups()[:4])
            xs0.append(x0)
            ys0.append(y0)
            xs1.append(x1)
            ys1.append(y1)
    if not xs0:
        return None
    return (max(xs1) - min(xs0), max(ys1) - min(ys0))


def word_boxes(pdf):
    """Every word as (x0, y0, x1, y1, text) in whole points, one list per page."""
    return [[tuple(round(float(v)) for v in m.groups()[:4]) + (m.group(5),)
             for m in WORD_RE.finditer(page)] for page in _pages_xml(pdf)]


def main():
    gtk_init()
    from _driver import WebKitEngine, WebKitSession

    work = tempfile.mkdtemp(prefix="wp_vert_")
    c = Checker("vertical")
    body = "".join(f"<p>{'lorem ipsum dolor sit amet ' * 18}</p>" for _ in range(20))

    def doc(writing_mode):
        return ('<style>@page{size:A5;margin:18mm;@top-left{content:"VHDR"}}'
                f'body{{writing-mode:{writing_mode};font-family:sans-serif}}</style>'
                f'<body>{body}</body>')

    for writing_mode in ("vertical-rl", "vertical-lr", "horizontal-tb"):
        src = write(os.path.join(work, writing_mode + ".html"), doc(writing_mode))
        out = os.path.join(work, writing_mode + ".pdf")
        WebKitEngine().render(src, out)
        pages = pdf_page_texts(out)
        box = ink_box(out, "VHDR")
        if writing_mode == "horizontal-tb":
            c.check("horizontal top margin text stays horizontal",
                    box is not None and box[0] > box[1] * 1.3, str(box))
        else:
            c.check(f"{writing_mode} top margin text runs vertically",
                    box is not None and box[1] > box[0] * 1.3, str(box))
            c.check(f"{writing_mode} content paginates", len(pages) >= 2, f"{len(pages)} pages")

    fnv = write(os.path.join(work, "fnv.html"),
                '<style>@page{size:A5;margin:15mm}'
                'body{writing-mode:vertical-rl;font-family:sans-serif}</style>'
                '<body><p>Body<span style="float:footnote">FNV</span></p></body>')
    fn_out = os.path.join(work, "fnv.pdf")
    WebKitEngine().render(fnv, fn_out)
    text = "\n".join(pdf_page_texts(fn_out))
    glyphs = [(float(m.group(1)), float(m.group(2)), m.group(5))
              for m in WORD_RE.finditer(_first_page_xml(fn_out))
              if m.group(5) in ("F", "N", "V", "FNV")]
    appears = "FNV" in text or all(c in text for c in "FNV")
    c.check("vertical-rl footnote sits in the block-end margin",
            appears and any(x < 42.0 for x, _, _ in glyphs),
            f"appears={appears} xs={[round(x) for x, _, _ in glyphs][:8]}")

    para = "".join(f"<p>{'alpha beta gamma delta epsilon zeta eta theta ' * 10}</p>"
                   for _ in range(12))
    # Print lays multi-column content out as plain blocks, one column wide: on
    # body, column CSS must not move a single word.
    placed = {}
    for name, css in (("cols", "column-count:2;column-fill:auto;"), ("plain", ""),
                      ("cols-fixed", "column-count:2;column-fill:auto;height:120mm;"),
                      ("plain-fixed", "height:120mm;")):
        src = write(os.path.join(work, name + ".html"),
                    '<style>@page{size:A5;margin:15mm}'
                    f'body{{{css}font-family:sans-serif}}</style>'
                    f'<body>{para}</body>')
        out = os.path.join(work, name + ".pdf")
        WebKitEngine().render(src, out)
        placed[name] = word_boxes(out)
    c.check("multi-column body prints as one column across pages",
            len(placed["cols"]) >= 2 and placed["cols"] == placed["plain"],
            f"{len(placed['cols'])}p {sum(map(len, placed['cols']))} words, "
            f"plain {len(placed['plain'])}p {sum(map(len, placed['plain']))}")
    count = sum(map(len, placed["cols-fixed"]))
    c.check("issue10: a fixed-height multi-column body keeps all its words",
            count == 12 * 80 and placed["cols-fixed"] == placed["plain-fixed"], f"{count} words")

    # A5 with 15mm margins: the content box runs from y=42.5pt to y=552.8pt. A
    # line box may stick out by its leading, a cut line by half its height.
    for css in ("column-count:2", "column-width:60mm", "column-count:1"):
        src = write(os.path.join(work, "cut.html"),
                    '<style>@page{size:A5;margin:15mm}body{font-family:sans-serif}'
                    f'div{{{css}}}</style><body><div>{para}</div></body>')
        out = os.path.join(work, "cut.pdf")
        WebKitEngine().render(src, out)
        words = [w for page in word_boxes(out) for w in page]
        cut = [w for w in words if w[1] < 41 or w[3] > 554.5]
        c.check(f"issue26: {css} cuts no line at a page break",
                not cut and len(words) == 12 * 80, f"{len(words)} words, {len(cut)} cut")

    # Entering print must keep a multi-column box's content: an <object> that is
    # attached anew loads again and prints blank.
    write(os.path.join(work, "inner.html"), "<body>OBJTEXT</body>")
    src = write(os.path.join(work, "object.html"),
                '<div style="column-count:2"><p>BEFORE</p>'
                '<object type="text/html" data="inner.html" width=300 height=80></object>'
                '<p>AFTER</p></div>')
    out = os.path.join(work, "object.pdf")
    WebKitEngine().render(src, out)
    text = " ".join(" ".join(pdf_page_texts(out)).split())
    c.check("issue26: an <object> in a multi-column box prints",
            text == "BEFORE OBJTEXT AFTER", text)

    # The columns come back on screen: beforeprint of the second print sees them.
    src = write(os.path.join(work, "screen.html"),
                '<div style="column-count:2"><p>ONE</p><p style="break-before:column">TWO</p></div>'
                '<p id=log></p><script>let n = 0; addEventListener("beforeprint", () => {'
                'const [a, b] = [...document.querySelectorAll("div p")].map(p => p.getBoundingClientRect().left);'
                'document.getElementById("log").textContent += ` print${++n}:${b > a + 100 ? "columns" : "stacked"}`;'
                '})</script>')
    out = os.path.join(work, "screen.pdf")
    session = WebKitSession(js=True)
    try:
        session.render(src, out)
        session.print_loaded(out)
    finally:
        session.close()
    text = " ".join(" ".join(pdf_page_texts(out)).split())
    c.check("issue26: columns return on screen after a print",
            "print1:columns print2:columns" in text, text)

    # Removing the columns puts each column-span:all box back where it was, in
    # print and, after it, on screen. (SIDE is a float or
    # abspos box; its place in the text order is not checked.)
    side = '<i style="%s">SIDE</i>'
    spans = {
        "between blocks": ('<p>A</p><h2>S1</h2><h2>S2</h2><p>B</p><section><p>C</p><h2>S3</h2>'
                           '<p>D</p></section>', "A S1 S2 B C S3 D"),
        "before text": "<h2>S1</h2>A <b>B</b> C|S1 A B C".split("|"),
        "after text, before a float": (f'A<h2>S1</h2>{side % "float:right"}B<h2>S2</h2>C', "A S1 B S2 C"),
        "after text, before an abspos box": (f'A<h2>S1</h2>{side % "position:absolute"}<p>B</p>', "A S1 B"),
        "in a nested multi-column box": ('<p>A</p><div>B<h2>S1</h2>C</div><h2>S2</h2>D', "A B S1 C S2 D"),
        "in a multi-column box two levels down": (
            "<p>A</p><div>B<div>C<h2>S1</h2>D</div><h2>S2</h2>E</div>F", "A B C S1 D S2 E F"),
    }
    session = WebKitSession(js=True)
    try:
        for reset in ("", "@media print{div{columns:auto!important}}"):
            for name, (body, want) in spans.items():
                src = write(os.path.join(work, "span.html"),
                            '<style>div{column-count:2}h2{column-span:all}'
                            f'{reset}</style><div>{body}</div><p id=log></p><script>'
                            'let first; addEventListener("beforeprint", () => {'
                            'const w = document.createTreeWalker(document.querySelector("div"), 4), at = [];'
                            'for (let n; (n = w.nextNode());) { const r = document.createRange();'
                            'r.selectNodeContents(n); const b = r.getBoundingClientRect(); at.push([b.left, b.top]); }'
                            'const now = JSON.stringify(at); document.getElementById("log").textContent ='
                            ' !first ? "once" : now === first ? "same" : "moved"; first ??= now; })</script>')
                out = os.path.join(work, "span.pdf")
                texts = []
                session.render(src, out)
                for _ in range(2):
                    texts.append("".join("".join(pdf_page_texts(out)).split()).replace("SIDE", ""))
                    session.print_loaded(out)
                c.check(f"issue26: column-span box {name} keeps its place"
                        + (" (@media print reset)" if reset else ""),
                        texts == [want.replace(" ", "") + end for end in ("once", "same")], texts)
    finally:
        session.close()

    vwords = " ".join(f"B{i}" for i in range(1, 21))
    vwrap = write(os.path.join(work, "vwrap.html"),
                  f'<style>@page{{size:A5;margin:15mm;@top-left{{content:"{vwords}";font-size:8pt}}}}'
                  'body{writing-mode:vertical-rl;font-family:sans-serif}</style>'
                  '<body><p>x</p></body>')
    vwrap_out = os.path.join(work, "vwrap.pdf")
    WebKitEngine().render(vwrap, vwrap_out)
    glyphs = [(float(m.group(1)), float(m.group(2)))
              for m in WORD_RE.finditer(_first_page_xml(vwrap_out))]
    top = [x for x, y in glyphs if y < 60.0]
    span = (max(top) - min(top)) if top else 0.0
    c.check("long vertical margin box wraps into columns", span > 15.0,
            f"span={span:.1f}pt")

    # Vertical-writing content handles ruby and bidi text (WebKit layout).
    rich = write(os.path.join(work, "rich.html"),
                 '<meta charset="utf-8">'
                 '<style>@page{size:A5;margin:15mm}body{writing-mode:vertical-rl;'
                 'font-family:sans-serif}</style>'
                 '<body><p>BASE<ruby>漢<rt>RUBYTXT</rt></ruby> '
                 '<span style="text-orientation:upright">UPRIGHT</span> '
                 'مرحبا</p></body>')
    rich_out = os.path.join(work, "rich.pdf")
    WebKitEngine().render(rich, rich_out)
    rt = " ".join(pdf_page_texts(rich_out))
    c.check("vertical content handles ruby/upright/bidi",
            "BASE" in rt and "RUBYTXT" in rt and "漢" in rt
            and all(ch in rt for ch in "UPRIGHT")
            and any(0xFB50 <= ord(ch) <= 0xFEFF for ch in rt),
            f"BASE={'BASE' in rt} RUBY={'RUBYTXT' in rt} HAN={'漢' in rt} "
            f"UP={all(ch in rt for ch in 'UPRIGHT')} "
            f"AR={any(0xFB50 <= ord(ch) <= 0xFEFF for ch in rt)}")

    def markers(pdf):
        text = " ".join(pdf_page_texts(pdf))
        return sorted({int(m.group(1)) for m in re.finditer(r'P(\d+)', text)})

    nested_body = "".join(f"<p>P{i} alpha beta gamma</p>" for i in range(8))
    nested = write(os.path.join(work, "nested.html"),
                   '<style>@page{size:A5;margin:15mm}'
                   '.o{column-count:2;column-fill:auto}.i{column-count:2}'
                   'body{font-family:sans-serif}</style>'
                   f'<body><div class="o"><div class="i">{nested_body}</div></div></body>')
    nested_out = os.path.join(work, "nested.pdf")
    WebKitEngine().render(nested, nested_out)
    c.check("nested multi-column renders all content",
            markers(nested_out) == list(range(8)),
            str(markers(nested_out)))

    cards = write(os.path.join(work, "cards.html"),
                  '<style>@page{size:A5;margin:15mm}'
                  'body{column-count:2;column-fill:auto;font-family:sans-serif}'
                  '.c{break-inside:avoid;height:55mm;background:#eee}</style>'
                  '<body>' + "".join(f'<div class="c">P{i} CARD</div>' for i in range(10))
                  + '</body>')
    cards_out = os.path.join(work, "cards.pdf")
    WebKitEngine().render(cards, cards_out)
    c.check("break-inside:avoid keeps all column content",
            markers(cards_out) == list(range(10)), str(markers(cards_out)))

    return c.done()


if __name__ == "__main__":
    sys.exit(main())
