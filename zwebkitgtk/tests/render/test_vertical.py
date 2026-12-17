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


def _first_page_xml(pdf):
    return subprocess.run(["pdftotext", "-bbox", pdf, "-"], capture_output=True,
                          text=True, timeout=30).stdout.split("</page>", 1)[0]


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


def first_page_xs(pdf):
    return [float(m.group(1)) for m in WORD_RE.finditer(_first_page_xml(pdf))]


def main():
    gtk_init()
    from _driver import WebKitEngine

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
    col = write(os.path.join(work, "cols.html"),
                '<style>@page{size:A5;margin:15mm}'
                'body{column-count:2;column-fill:auto;font-family:sans-serif}</style>'
                f'<body>{para}</body>')
    out = os.path.join(work, "cols.pdf")
    WebKitEngine().render(col, out)
    pages = pdf_page_texts(out)
    xs = first_page_xs(out)
    if xs:
        mid = (min(xs) + max(xs)) / 2
        left = sum(1 for x in xs if x < mid)
        right = sum(1 for x in xs if x >= mid)
    else:
        left = right = 0
    c.check("multi-column tiles both columns across pages",
            len(pages) >= 2 and left > 20 and right > 20,
            f"{len(pages)}p {left}/{right}")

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

    # Inline style= multicol heights are normalised for print too.
    inline_paras = "".join(f"<p>P{i} alpha beta gamma</p>" for i in range(12))
    inline = write(os.path.join(work, "inlinecols.html"),
                   '<style>@page{size:A5;margin:15mm}body{font-family:sans-serif}</style>'
                   f'<body><div style="column-count:2;column-fill:auto;height:120mm">'
                   f'{inline_paras}</div></body>')
    inline_out = os.path.join(work, "inlinecols.pdf")
    WebKitEngine().render(inline, inline_out)
    c.check("inline style multicol height is normalised",
            markers(inline_out) == list(range(12)), str(markers(inline_out)))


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

    def col_doc(extra):
        paras = "".join(f"<p>P{i} " + ("alpha beta gamma delta " * 12) + "</p>"
                        for i in range(12))
        return ('<style>@page{size:A5;margin:15mm}'
                f'body{{column-count:2;column-fill:auto;font-family:sans-serif;{extra}}}'
                f'</style><body>{paras}</body>')

    fixed = write(os.path.join(work, "fixedheight.html"), col_doc("height:120mm;"))
    fixed_out = os.path.join(work, "fixedheight.pdf")
    WebKitEngine().render(fixed, fixed_out)
    c.check("fixed-height multicol fragments across pages",
            markers(fixed_out) == list(range(12)) and len(pdf_page_texts(fixed_out)) >= 2,
            str(markers(fixed_out)))

    hidden = write(os.path.join(work, "hidden.html"), col_doc("height:120mm;overflow:hidden;"))
    hidden_out = os.path.join(work, "hidden.pdf")
    WebKitEngine().render(hidden, hidden_out)
    c.check("author clipping (overflow:hidden) is preserved",
            markers(hidden_out) != list(range(12)), str(markers(hidden_out)))

    return c.done()


if __name__ == "__main__":
    sys.exit(main())
