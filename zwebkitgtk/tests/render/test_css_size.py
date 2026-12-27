#!/usr/bin/env python3
"""CSS lengths have their size on paper (#47)."""
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from _common import Checker, gtk_init, write  # noqa: E402

DPI = 288


def black_box_mm(pdf, page=1):
    """Width and height of the area with black pixels."""
    raw = subprocess.run(["pdftoppm", "-r", str(DPI), "-f", str(page), "-l", str(page), "-gray", pdf],
                         capture_output=True, check=True).stdout
    _, size, _, pixels = raw.split(b"\n", 3)
    width, height = map(int, size.split())
    rows = [y for y in range(height) if min(pixels[y * width:(y + 1) * width]) < 128]
    if not rows:
        return 0, 0
    middle = pixels[rows[len(rows) // 2] * width:][:width]
    columns = [x for x in range(width) if middle[x] < 128]
    return (columns[-1] - columns[0] + 1) * 25.4 / DPI, (rows[-1] - rows[0] + 1) * 25.4 / DPI


def pages(pdf):
    """The text of every page, the empty ones too (`pdf_page_texts` leaves those out)."""
    out = subprocess.run(["pdftotext", "-layout", pdf, "-"], capture_output=True, text=True, check=True).stdout
    return [" ".join(p.split()) for p in out.split("\f")[:-1]]


def main():
    from _driver import WebKitEngine

    c = Checker("CSS size")
    if not gtk_init():
        c.skip("CSS size", "no display")
        return c.done()
    work = os.path.realpath(tempfile.mkdtemp(prefix="css-size-"))

    def render(name, css, body):
        html = write(os.path.join(work, name + ".html"), f"<meta charset=utf-8><style>body{{margin:0}}{css}</style><body>{body}</body>")
        pdf = os.path.join(work, name + ".pdf")
        WebKitEngine().render(html, pdf)
        return pdf

    for mode in ("horizontal-tb", "vertical-rl", "vertical-lr"):
        pdf = render("box-" + mode, f"@page{{size:A4;margin:20mm}}html{{writing-mode:{mode}}}div{{width:100mm;height:100mm;background:#000}}", "<div></div>")
        w, h = black_box_mm(pdf)
        c.check(f"a 100mm box, {mode} (#47)", abs(w - 100) <= 0.2 and abs(h - 100) <= 0.2, f"{w:.2f} x {h:.2f}")

    pdf = render("text", "@page{size:A4;margin:20mm}p{font:20pt 'DejaVu Sans'}", "<p>word</p>")
    words = subprocess.run(["pdftotext", "-bbox", pdf, "-"], capture_output=True, text=True).stdout
    y0, y1 = map(float, re.search(r'yMin="([0-9.]+)" xMax="[0-9.]+" yMax="([0-9.]+)">word<', words).groups())
    # the box of a word is ascent + descent: 0.928 + 0.236 em in DejaVu Sans
    c.check("20pt text (#47)", abs((y1 - y0) / 1.164 - 20) < 0.3, f"{(y1 - y0) / 1.164:.2f}")

    for size, height in (("A4", "297mm"), ("68mm 145mm", "145mm"), ("80mm 290mm", "290mm"), ("letter", "11in"), ("A5", "210mm"), ("A4 landscape", "210mm"), ("100mm 100mm", "100mm")):
        for margin in ("0", "0 13mm"):
            pdf = render("cover", f"@page{{size:{size};margin:{margin}}}.c{{height:{height};break-after:page}}", "<div class=c>cover</div><p>next</p>")
            got = pages(pdf)
            c.check(f"cover of {height} on {size}, margin {margin} (#47)", got == ["cover", "next"], f"{got}")

    pdf = render("over", "@page{size:A4;margin:0}.c{height:300mm;break-after:page}", "<div class=c>cover</div><p>next</p>")
    c.check("a box higher than the page still needs two (#47)", len(pages(pdf)) == 3)

    pdf = render("roll", "@page{size:80mm 297mm;margin:0}div{width:60mm;height:290mm;background:#000}", "<div></div>")
    w, h = black_box_mm(pdf)
    c.check("a long box on a narrow page (#47)", abs(w - 60) <= 0.2 and abs(h - 290) <= 0.2, f"{w:.2f} x {h:.2f}")

    pdf = render("vertical-cover", "@page{size:A4;margin:0}html{writing-mode:vertical-rl}.c{width:210mm;break-after:page}", "<div class=c>cover</div><p>next</p>")
    c.check("a cover as wide as the paper, vertical (#47)", len(pages(pdf)) == 2, f"{pages(pdf)}")

    pdf = render("full", "@page{size:A4;margin:0}div{width:210mm;height:100mm;background:#000}", "<div></div>")
    w, h = black_box_mm(pdf)
    c.check("a box as wide as the paper does not shrink (#47)", abs(w - 210) <= 0.3 and abs(h - 100) <= 0.2, f"{w:.2f} x {h:.2f}")

    pdf = render("wide", "@page{size:A4;margin:20mm}div{width:204mm;height:60mm;background:#000}", "<div></div>")
    w, h = black_box_mm(pdf)
    c.check("a document wider than the page shrinks to fit (#47)", abs(w - 170) <= 0.4 and abs(h - 50) <= 0.4, f"{w:.2f} x {h:.2f}")

    pdf = render("margin-box", "@page{size:A4;margin:20mm;@top-left{content:'head';font:20pt 'DejaVu Sans'}}", "<p>x</p>")
    words = subprocess.run(["pdftotext", "-bbox", pdf, "-"], capture_output=True, text=True).stdout
    y0, y1 = map(float, re.search(r'yMin="([0-9.]+)" xMax="[0-9.]+" yMax="([0-9.]+)">head<', words).groups())
    c.check("text of a margin box keeps its size (#47)", abs((y1 - y0) / 1.164 - 20) < 0.3 and y1 < 57, f"{y0:.1f} {y1:.1f}")

    pdf = render("footnote", "@page{size:A4;margin:20mm}body{font:20pt 'DejaVu Sans'}.f{float:footnote;font-size:20pt}", "<p>x<span class=f>note</span></p>")
    words = subprocess.run(["pdftotext", "-bbox", pdf, "-"], capture_output=True, text=True).stdout
    y0, y1 = map(float, re.search(r'yMin="([0-9.]+)" xMax="[0-9.]+" yMax="([0-9.]+)">note<', words).groups())
    c.check("footnote text has its size (#47)", abs((y1 - y0) / 1.164 - 20) < 0.3 and y1 < 842 - 55, f"{(y1 - y0) / 1.164:.2f} {y1:.1f}")
    return c.done()


if __name__ == "__main__":
    sys.exit(main())
