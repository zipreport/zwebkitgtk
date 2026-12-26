#!/usr/bin/env python3
"""Tables that are longer than a page (#35)."""
import os
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from _common import Checker, gtk_init, pdf_page_texts, write  # noqa: E402

SCALE = 4  # pixels per point
PRINTED = 16 / 15  # WebKit prints a CSS length of 15pt 16pt high


def boxes(pdf, page):
    """Heights in points of the black bars (the rows) on a page, top to bottom."""
    raw = subprocess.run(["pdftoppm", "-r", str(72 * SCALE), "-f", str(page), "-l", str(page), "-gray", pdf],
                         capture_output=True, check=True).stdout
    _, size, _, pixels = raw.split(b"\n", 3)
    width, height = map(int, size.split())
    x = int(350 * SCALE)  # right of the text
    column = [pixels[y * width + x] < 128 for y in range(height)]
    bars, start = [], None
    for y, dark in enumerate(column + [False]):
        if dark and start is None:
            start = y
        elif not dark and start is not None:
            bars.append((y - start) / SCALE)
            start = None
    return bars


def main():
    from _driver import WebKitEngine

    c = Checker("tables")
    if not gtk_init():
        c.skip("tables", "no display")
        return c.done()
    work = os.path.realpath(tempfile.mkdtemp(prefix="tables-"))

    def render(name, css, table):
        # each row is a black bar of 30pt with a gap of 5pt; the A5 content box is 483.3pt high
        html = write(os.path.join(work, name + ".html"),
                     "<meta charset=utf-8><style>@page{size:A5;margin:20mm}body{margin:0;font:10pt 'DejaVu Sans'}"
                     "table{border-spacing:0 5pt;width:100%}td{height:30pt;padding:0;background:#000;color:#fff}"
                     f"{css}</style>{table}")
        out = os.path.join(work, name + ".pdf")
        WebKitEngine().render(html, out)
        texts = pdf_page_texts(out)
        return texts, [boxes(out, i + 1) for i in range(len(texts))]

    def rows(count, extra=""):
        return "".join(f"<tr{extra}><td>row{i:03}</td></tr>" for i in range(1, count + 1))

    def whole(bars, height=30):
        return all(abs(b - height * PRINTED) < 1 for page in bars for b in page)

    table = f"<table>{rows(40)}</table>"
    for name, css in (("tr", "tr{break-inside:avoid}"), ("td", "td{break-inside:avoid}"),
                      ("avoid-page", "tr{break-inside:avoid-page}"), ("old name", "tr{page-break-inside:avoid}")):
        texts, bars = render("avoid_" + name.replace(" ", "_"), css, table)
        c.check(f"break-inside avoid ({name}): no row is split", whole(bars) and sum(map(len, bars)) == 40,
                f"{[p[-2:] + p[:1] for p in bars]}")
        found = [w for p in texts for w in p.split()]
        c.check(f"break-inside avoid ({name}): every row prints once, in order",
                found == [f"row{i:03}" for i in range(1, 41)], f"{len(found)} rows")

    _, bars = render("auto", "", table)
    c.check("without it rows fill the page", not whole(bars), f"{[p[-1:] for p in bars]}")

    texts, bars = render("after_text", "tr{break-inside:avoid}p{margin:0;height:77pt}", "<p>intro</p>" + table)
    c.check("a table that starts in the middle of a page", whole(bars) and sum(map(len, bars)) == 40,
            f"{[len(p) for p in bars]}")

    texts, bars = render("sections", "tr{break-inside:avoid}",
                         f"<table><thead><tr><td>head</td></tr></thead><tbody>{rows(20)}</tbody><tbody>{rows(20)}</tbody></table>")
    c.check("several sections", whole(bars) and sum(len(p) for p in bars) >= 41, f"{[len(p) for p in bars]}")

    texts, _ = render("too_high", "tr{break-inside:avoid}.big{height:900pt}",
                      f"<table>{rows(2)}<tr><td class=big>big</td></tr>{rows(2)}</table>")
    c.check("a row higher than the page still prints", len(texts) <= 4 and "big" in " ".join(texts), f"{len(texts)} pages")

    texts, _ = render("rowspan", "tr{break-inside:avoid}",
                      "<table>" + "".join(f"<tr><td rowspan=2>span{i:02}</td><td>a{i:02}</td></tr><tr><td>b{i:02}</td></tr>"
                                          for i in range(20)) + "</table>")
    found = " ".join(texts).split()
    c.check("cells that span rows print once", sorted(found) == sorted(f"{k}{i:02}" for i in range(20) for k in ("span", "a", "b")),
            f"{len(found)} cells")

    # headers: the first cell of a header row is a 20pt bar
    head = "<thead><tr><th>HEAD</th></tr></thead>"
    head_css = "th{height:20pt;padding:0;background:#000;color:#fff}"

    def check_header(name, css, body, pages=2, before=""):
        texts, bars = render("head_" + name.replace(" ", "_"), head_css + css, f"{before}<table>{head}{body}</table>")
        with_rows = [i for i, p in enumerate(texts) if "row" in p]
        ok = len(with_rows) >= pages and all(texts[i].count("HEAD") == 1 and texts[i].index("HEAD") < texts[i].index("row") for i in with_rows)
        c.check(f"header: {name}: once on every page, above the rows", ok, f"{[p.split()[:2] for p in texts]}")
        found = [w for p in texts for w in p.split() if w.startswith("row")]
        c.check(f"header: {name}: every row prints once, in order", found == [f"row{i:03}" for i in range(1, len(found) + 1)]
                and len(found) == body.count(">row"), f"{len(found)} rows")
        return texts, bars

    _, bars = check_header("plain", "", rows(40))
    c.check("header: rows are whole and below it", all(abs(p[0] - 20 * PRINTED) < 1 and all(abs(b - 30 * PRINTED) < 1 for b in p[1:]) for p in bars),
            f"{[p[:2] + p[-1:] for p in bars]}")
    check_header("collapsed borders", "table{border-collapse:collapse}td,th{border:1pt solid red}", rows(40), 3)
    check_header("two bodies", "", rows(40).replace("<tr><td>row021", "</tbody><tbody><tr><td>row021"), 3)
    check_header("sticky cells", "th{position:sticky;top:0}", rows(40), 3)
    check_header("positioned group", "thead{position:relative}", rows(40), 3)
    check_header("three pages after text", "p{margin:0;height:400pt}", rows(40), 3, "<p>intro</p>")

    texts, _ = render("orphan", head_css + "p{margin:0;height:440pt}", f"<p>intro</p><table>{head}{rows(3)}</table>")
    c.check("header: not alone at the end of a page", "HEAD" not in texts[0] and texts[1].split()[:2] == ["HEAD", "row001"],
            f"{[p.split()[:2] for p in texts]}")
    texts, _ = render("orphan_row", "tr{break-inside:avoid}p{margin:0;height:460pt}", f"<p>intro</p><table>{rows(3)}</table>")
    c.check("a table whose first row does not fit starts on the next page", texts[1].split()[:1] == ["row001"] and len(texts) == 2,
            f"{[p.split()[:2] for p in texts]}")

    texts, _ = render("tall_header", "th{height:300pt}", f"<table>{head}{rows(30)}</table>")
    c.check("header: more than half a page high is not repeated", sum(p.count("HEAD") for p in texts) == 1 and "row030" in " ".join(texts),
            f"{len(texts)} pages")
    texts, _ = render("short", head_css, f"<table>{head}{rows(3)}</table>")
    c.check("header: a table on one page has it once", len(texts) == 1 and texts[0].count("HEAD") == 1, f"{len(texts)} pages")

    # text of three lines: a row is as high as on a page of its own
    three = "".join(f"<tr><td>row{i:03}<br>b<br>c</td></tr>" for i in range(1, 41))
    _, bars = render("lines", head_css + "td{height:auto;line-height:15pt}", f"<table>{head}{three}</table>")
    c.check("rows with text keep their height", all(abs(b - 45 * PRINTED) < 1 for p in bars for b in p[1:]) and sum(len(p) - 1 for p in bars) == 40,
            f"{[p[1:2] + p[-1:] for p in bars]}")

    # nested tables: every level is laid out again, which must not add up
    nested = "".join(f"<tr><td>row{i:03}</td></tr>" for i in range(1, 31))
    for _ in range(6):
        nested = f"<tr><td><table>{nested}</table></td></tr>"
    start = time.monotonic()
    texts, _ = render("nested", "td{height:auto}", f"<table>{nested}</table>")
    took = time.monotonic() - start
    found = [w for p in texts for w in p.split()]
    c.check("seven nested tables", found == [f"row{i:03}" for i in range(1, 31)] and took < 15, f"{len(found)} rows, {took:.1f}s")

    nested = "".join(f"<tr><td>row{i:03}</td></tr>" for i in range(1, 31))
    for level in range(6, -1, -1):
        nested = f"<table><thead><tr><th>H{level}</th></tr></thead>{nested}</table>"
        nested = f"<tr><td>{nested}</td></tr>" if level else nested
    start = time.monotonic()
    texts, _ = render("nested_heads", "td{height:auto}", nested)
    took = time.monotonic() - start
    found = [w for p in texts for w in p.split() if w.startswith("row")]
    c.check("seven nested tables with headers", found == [f"row{i:03}" for i in range(1, 31)] and took < 15, f"{len(found)} rows, {took:.1f}s")

    # The outer table is laid out at another height first, because its text wraps differently.
    inner = f"<table>{head}{rows(20)}</table>"
    outer = f"<table class=o><tr><td>{'word ' * 150}</td></tr><tr><td>{inner}</td></tr><tr><td class=e>end</td></tr></table>"
    texts, bars = render("nested_after_text", head_css + ".o>tbody>tr>td{height:auto;background:none;color:#000}.o .o,.o td td{height:30pt}"
                         ".o>tbody>tr>td.e{height:30pt;background:#000}", outer)
    alone, _ = render("nested_plain", head_css, f"<p>{'word ' * 150}</p>{inner}<p>end</p>")
    c.check("no space is left below a nested table", len(texts) == len(alone) and whole([[b for b in p if b > 25] for p in bars]),
            f"{len(texts)} pages, {len(alone)} without the outer table")

    for name, style in (("size", "contain:size"), ("strict", "contain:strict"), ("container", "container-type:size")):
        texts, _ = render("contain_" + name, head_css + ".s{height:20pt;position:relative}.s i{position:absolute;contain:size}",
                          f"<table>{head}<tr><td><div class=s style='{style}'><i>x</i></div></td></tr>{rows(20)}</table>")
        c.check(f"a box with size containment in a cell ({name})", sum(p.count("row") for p in texts) == 20
                and all("HEAD" in p for p in texts), f"{len(texts)} pages")

    for name, count, before in (("fits a page itself", 10, 300), ("higher than a page", 40, 100)):
        texts, bars = render("tall_avoid_" + str(count), head_css + f"section,tr{{break-inside:avoid}}p{{margin:0;height:{before}pt}}",
                             f"<section><p>i</p><table>{head}{rows(count)}</table></section>")
        c.check(f"a table in a block with break-inside avoid that is higher than a page ({name})",
                len(texts) > 1 and all(p.count("HEAD") == 1 for p in texts) and whole([[b for b in p if b > 25] for p in bars]),
                f"{[p.split()[:2] for p in texts]}")

    for name, before, after in (("in a cell", "<table><tr><td class=o><section>", "</section></td></tr></table>"),
                                ("in a float next to text", "<div>text<div class=f>", "</div></div>")):
        texts, bars = render("tall_avoid_" + name.replace(" ", "_"), head_css + "section,.f,tr.r{break-inside:avoid}p{margin:0;height:300pt}"
                             "td.o{height:auto;background:none;color:#000}.f{float:left;width:100%}",
                             f"{before}<p>i</p><table>{head}{rows(10, ' class=r')}</table>{after}")
        c.check(f"a table in such a block {name}", len(texts) > 1 and sum(p.count("row") for p in texts) == 10
                and all(p.count("HEAD") == 1 for p in texts) and whole([[b for b in p if b > 25] for p in bars]),
                f"{[p.split()[:3] for p in texts]}")

    many = "<br>".join(["line"] * 9)
    lines = f"<tbody>{f'<tr><td>{many}</td></tr>' * 20}</tbody>"
    empty, _ = render("empty_head", "td{height:auto;line-height:15pt}", f"<table><thead></thead>{lines}</table>")
    none, _ = render("no_head", "td{height:auto;line-height:15pt}", f"<table>{lines}</table>")
    c.check("an empty header changes nothing", [p.split() for p in empty] == [p.split() for p in none], f"{len(empty)} and {len(none)} pages")

    texts, bars = render("high_head", "thead{height:60pt}th{background:#000}", f"<table>{head}{rows(40)}</table>")
    c.check("a header with a set height is repeated", len(texts) > 2 and all(p.count("HEAD") == 1 for p in texts), f"{[p.split()[:2] for p in texts]}")

    # The first row is split, so the third page starts inside it and has no header.
    texts, _ = render("head_at_end", "th{line-height:15pt}p{margin:0;height:440pt}.b{height:420pt}",
                      f"<p>i</p><table><thead><tr><th>HEAD<br>two<br>three</th></tr></thead><tr><td class=b>big</td></tr>{rows(40)}</table>")
    c.check("a header that starts at the page end moves and is repeated",
            "HEAD" not in texts[0] and len(texts) > 4
            and all(p.count("HEAD") == 1 for p in texts[1:2] + texts[3:]), f"{[p.split()[:2] for p in texts]}")

    # The heading moves to the next page after the table was laid out below it once.
    tall = "".join("<tr><td><div class=x>x</div></td></tr>" for i in range(12))
    tall_css = "td{height:auto}.x{height:100pt;break-inside:avoid}h2{font-size:12pt;margin:0;height:30pt}p{margin:0;height:%dpt}"
    for before in (300, 380, 440):
        _, bars = render(f"twice_{before}", head_css + tall_css % before, f"<p>i</p><section><h2>T</h2><table>{head}{tall}</table></section>")
        high = [b for p in bars for b in p if b > 30]
        c.check(f"rows have their own height after the table moved ({before}pt above)",
                len(high) == 12 and all(abs(b - 100 * PRINTED) < 1 for b in high), f"{high}")

    for display in ("flex;flex-direction:column", "grid"):
        name = display.split(";")[0]
        texts, _ = render("in_" + name, head_css + f"body{{display:{display}}}", f"<p>{'word ' * 300}</p><table>{head}{rows(40)}</table>")
        found = [w for p in texts for w in p.split() if w.startswith("row")]
        c.check(f"a table in a {name} item prints as before", sum(p.count("HEAD") for p in texts) == 1
                and sorted(set(found)) == [f"row{i:03}" for i in range(1, 41)], f"{len(found)} rows")  # a cut row can print twice

    texts, _ = render("fits_alone", "th{height:100pt;background:#000}tr{break-inside:avoid}.b{height:420pt}",
                      f"<table>{head}{rows(3)}<tr><td class=b>big</td></tr>{rows(3)}</table>")
    big = [i for i, p in enumerate(texts) if "big" in p]
    c.check("a row that fits only without the header has the page for itself", len(big) == 1 and texts[big[0]].split()[:1] == ["big"],
            f"{[p.split()[:3] for p in texts]}")

    long_span = "<tr><td rowspan=40 style='background:none'>C</td><td>row001</td></tr>" + rows(40)[len("<tr><td>row001</td></tr>"):]
    _, bars = render("long_span", "tr{break-inside:avoid}td{width:50%}", f"<table>{long_span}</table>")
    c.check("rows next to a cell higher than a page are whole", whole(bars) and sum(map(len, bars)) == 40, f"{[p[-1:] for p in bars]}")

    lines = "".join(f"<tr><td rowspan=2>s{i:02}<br>l2<br>l3<br>l4<br>l5</td><td>a{i:02}</td></tr><tr><td>b{i:02}</td></tr>" for i in range(20))
    texts, _ = render("rowspan_lines", head_css + "td{line-height:15pt}", f"<table>{head}{lines}</table>")
    c.check("rows joined by a cell with several lines stay on one page",
            all(f"a{i:02}" in p and f"s{i:02}" in p for i in range(20) for p in texts if f"b{i:02}" in p)
            and all(p.count("HEAD") == 1 and p.count("l5") == p.count("l2") for p in texts), f"{[p.split()[:3] for p in texts]}")

    texts, _ = render("table_avoid", head_css + "table{break-inside:avoid}p{margin:0;height:200pt}", f"<p>i</p><table>{head}{rows(10)}</table>")
    c.check("a table with break-inside avoid moves as a whole", len(texts) == 2 and "HEAD" not in texts[0] and texts[1].count("HEAD") == 1,
            f"{[p.split()[:2] for p in texts]}")

    split = "<tr><td colspan=2 style='height:auto;line-height:15pt'>" + "<br>".join(["t"] * 60) + "</td></tr>"
    texts, bars = render("colspan", "td{width:50%}", f"<table><thead><tr><td>HEAD</td><td></td></tr></thead>{split}<tr><td>end</td><td></td></tr></table>")
    c.check("a split row with a colspan cell ends where its text ends", "end" in texts[-1] and len(bars[-1]) == 2
            and abs(bars[-1][-1] - 30 * PRINTED) < 1, f"{bars}")

    spans = "".join(f"<tr><td rowspan=2>span{i:02}</td><td>a{i:02}</td></tr><tr><td>b{i:02}</td></tr>" for i in range(20))
    texts, _ = render("rowspan_head", head_css, f"<table>{head}{spans}</table>")
    c.check("rows joined by a cell stay on one page", all(f"a{i:02}" in p and f"span{i:02}" in p for i in range(20) for p in texts if f"b{i:02}" in p)
            and all("HEAD" in p for p in texts), f"{[p.split()[:3] for p in texts]}")

    texts, _ = render("footnotes", head_css + "tr{break-inside:avoid}.fn{float:footnote}",
                      f"<p>a<span class=fn>note</span></p><table>{head}{rows(40)}</table>")
    found = [w for p in texts for w in p.split() if w.startswith("row")]
    c.check("a document with footnotes keeps the header at the start only", sum(p.count("HEAD") for p in texts) == 1 and len(set(found)) == 40,
            f"{sum(p.count('HEAD') for p in texts)} headers")
    return c.done()


if __name__ == "__main__":
    sys.exit(main())
