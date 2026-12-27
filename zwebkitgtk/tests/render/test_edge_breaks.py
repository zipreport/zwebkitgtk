#!/usr/bin/env python3
"""Forced page breaks on the first and last box of a container (#74)."""
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from _common import Checker, gtk_init, write  # noqa: E402

BEFORE = "section{break-before:page}"
AFTER = "section{break-after:page}"
TWO = "<section>A</section><section>B</section>"


def pages(pdf):
    """The text of every page, the empty ones too (`pdf_page_texts` leaves those out)."""
    out = subprocess.run(["pdftotext", "-layout", pdf, "-"], capture_output=True, text=True, check=True).stdout
    return [" ".join(p.split()) for p in out.split("\f")[:-1]]


def main():
    from _driver import WebKitEngine

    c = Checker("edge breaks")
    if not gtk_init():
        c.skip("edge breaks", "no display")
        return c.done()
    work = os.path.realpath(tempfile.mkdtemp(prefix="edge-breaks-"))

    for i, (name, css, body, want) in enumerate((
            # claim 1
            ("before, default body margin", BEFORE, TWO, ["A", "B"]),
            ("page-break-before", "section{page-break-before:always}", TWO, ["A", "B"]),
            ("heading with a margin", "h1{break-before:page}", "<h1>A</h1><p>x</p><h1>B</h1>", ["A x", "B"]),
            # claim 2
            ("wrapper with padding", BEFORE + "main{padding-top:20px}", f"<main>{TWO}</main>", ["A", "B"]),
            ("wrapper with a border", BEFORE + "main{border:1px solid}", f"<main>{TWO}</main>", ["A", "B"]),
            ("nested wrappers", BEFORE + "div,main{padding:9px;margin:9px}", f"<div><div><main>{TWO}</main></div></div>", ["A", "B"]),
            ("float before the first section", BEFORE + "i{float:left}", f"<i>f</i>{TWO}", ["fA", "B"]),
            ("running element before the first section", BEFORE + "i{position:running(r)}@page{@top-left{content:element(r)}}",
             f"<i>r</i>{TWO}", ["r A", "r B"]),
            ("hidden box before the first section", BEFORE + "i{display:none}", f"<i>f</i>{TWO}", ["A", "B"]),
            # claim 3
            ("after, default body margin", AFTER, TWO, ["A", "B"]),
            ("after, in a wrapper with padding", AFTER + "main{padding:20px}", f"<main>{TWO}</main>", ["A", "B"]),
            # claim 4
            ("before, first in a later box", "p{break-before:page}", "<p>A</p><div style='padding:200px 0 0'><p>B</p></div>", ["A", "B"]),
            ("after, last in an earlier box", ".b{break-after:page}", "<div style='padding:9px'><p class=b>A</p></div><p>B</p>", ["A", "B"]),
            # floats and positioned boxes around the first and last section, as in Chromium
            ("float cover before the first section", BEFORE + "div{float:left;width:100%;height:200px}", f"<div>f</div>{TWO}", ["f A", "B"]),
            ("float after the last section", "div{break-after:page}i{float:left;width:100%}", "<div>A</div><i>B</i>", ["A", "B"]),
            ("float after a nested last section", ".b{break-after:page}i{float:left}", "<div><p class=b>A</p></div><i>B</i>", ["A", "B"]),
            ("positioned box after the last section", "div{break-after:page}i{position:absolute}", "<div>A</div><i>B</i>", ["A", "B"]),
            ("running element after the last section", AFTER + "i{position:running(r)}@page{@top-left{content:element(r)}}",
             f"{TWO}<i>r</i>", None),
            # a margin on the last section, and at a place with two breaks
            ("margin after the last section", "body{margin:0}section{height:150mm;margin-bottom:30mm;break-after:page}", TWO, ["A", "B"]),
            ("break after, then before a margin", AFTER + "h1{break-before:page}", "<section>A</section><h1>B</h1>", ["A", "B"]),
            ("the same, in the next section", AFTER + "h1{break-before:page}", "<section>A</section><section><h1>B</h1></section>", ["A", "B"]),
            # an empty box is content, as in Chromium
            ("empty box before the first section", BEFORE, f"<div></div>{TWO}", ["", "A", "B"]),
            # an empty box between two breaks has a blank page, as in Chromium
            ("empty box with both breaks", "p{break-before:page;break-after:page}", "<div>A</div><p></p><div>B</div>", ["A", "", "B"]),
            ("the same without a margin", "p{break-before:page;break-after:page;margin:0}", "<div>A</div><p></p><div>B</div>", ["A", "", "B"]),
            ("two empty boxes with a break after", "p{break-after:page;margin:0}", "<div>A</div><p></p><p></p><div>B</div>", ["A", "", "B"]),
            ("empty box with a break after, first", "body,p{margin:0}p{break-after:page}", "<p></p><div>B</div>", ["", "B"]),
            ("empty first box of a section", "p{break-after:page;margin:0}section{break-before:page}",
             "<div>A</div><section><p></p><div>B</div></section>", ["A", "", "B"]),
            ("empty box after a full page", "body,p{margin:0}p{break-after:page}div{height:170mm}", "<div>A</div><p></p><section>B</section>", None),
            # claim 5 and what must stay
            ("break before the second child", ".b{break-before:page}", "<div><p>A</p><p class=b>B</p></div>", ["A", "B"]),
            ("break after the first child", ".b{break-after:page}", "<div><p class=b>A</p><p>B</p></div>", ["A", "B"]),
            ("empty box with a break after", "div{break-after:page}", "<p>A</p><div></div><p>B</p>", ["A", "B"]),
            ("both sides of one place", BEFORE + AFTER, TWO, ["A", "B"]),
            ("break after a box that has one before", ".b{break-before:page;break-after:page}", "<p>A</p><p class=b>B</p><p>C</p>", ["A", "B", "C"]),
            ("text before the section", BEFORE, f"x{TWO}", ["x", "A", "B"]),
            ("first in a table cell, not first in the cell's box", ".b{break-before:page}",
             "<table><tr><td><p>A</p><p class=b>B</p></table>", ["A", "B"]),
            ("page names and breaks", "section{break-before:page;page:a}@page a{margin:30mm}", f"<main>{TWO}</main>", ["A", "B"]))):
        html = write(os.path.join(work, f"{i}.html"),
                     f"<meta charset=utf-8><style>@page{{size:A5;margin:20mm}}{css}</style><body>{body}</body>")
        pdf = os.path.join(work, f"{i}.pdf")
        WebKitEngine().render(html, pdf)
        got = pages(pdf)
        # None: two pages, A and B, whatever else is on them
        ok = got == want if want is not None else len(got) == 2 and "A" in got[0] and "B" in got[1]
        c.check(f"{name} (#74)", ok, f"{got}")

    # claim 4: the padding of the box goes to the new page with its first child
    html = write(os.path.join(work, "pad.html"),
                 "<style>@page{size:A5;margin:20mm}body{margin:0}p{margin:0}.b{break-before:page}</style>"
                 "<p>A</p><div style='padding-top:300px'><p class=b>B</p></div>")
    pdf = os.path.join(work, "pad.pdf")
    WebKitEngine().render(html, pdf)
    words = subprocess.run(["pdftotext", "-bbox", "-f", "2", "-l", "2", pdf, "-"], capture_output=True, text=True).stdout
    top = re.search(r'yMin="([0-9.]+)"[^>]*>B<', words)
    c.check("the padding moves with the first child (#74)", bool(top) and float(top.group(1)) > 250, words[-200:])
    return c.done()


if __name__ == "__main__":
    sys.exit(main())
