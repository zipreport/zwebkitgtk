#!/usr/bin/env python3
"""Footnotes and margin boxes use the same fonts as the body (#33).

Each page draws only the text under test in the font it looks for, so the font's
name in the PDF says which font that text got.
"""
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from _common import Checker, gtk_init, pdf_text, write  # noqa: E402

DEJAVU = "/usr/share/fonts/truetype/dejavu"
MONO = "DejaVuSansMono"
NOTE = "Footnote alpha: source gyp of the figure."

# As on a system without DejaVu Serif: the body's default font is found, "serif" is not.
FONTCONFIG = f"""<?xml version="1.0"?><!DOCTYPE fontconfig SYSTEM "fonts.dtd">
<fontconfig><dir>{DEJAVU}</dir>
<selectfont><rejectfont><pattern><patelt name="family"><string>DejaVu Serif</string></patelt></pattern></rejectfont></selectfont>
<match><test name="family"><string>sans-serif</string></test>
<edit name="family" mode="assign" binding="same"><string>DejaVu Sans</string></edit></match>
<cachedir>%s</cachedir></fontconfig>"""


def fonts(pdf):
    out = subprocess.run(["pdffonts", pdf], capture_output=True, text=True, check=True).stdout
    return {line.split()[0].split("+")[-1] for line in out.splitlines()[2:]}


def words(pdf):
    return " ".join(pdf_text(pdf).split()).replace("ﬁ", "fi")


def dark_rows(pdf):
    """Pixel rows with ink below the middle of the first page (the footnote area)."""
    raw = subprocess.run(["pdftoppm", "-r", "96", "-f", "1", "-l", "1", "-gray", pdf],
                         capture_output=True, check=True).stdout
    _, size, _, pixels = raw.split(b"\n", 3)
    width, height = map(int, size.split())
    rows = [pixels[y * width:(y + 1) * width] for y in range(height // 2, height)]
    return sum(1 for row in rows if sum(1 for p in row if p < 128) in range(1, width // 2))


def main():
    from _driver import WebKitEngine

    c = Checker("fonts of footnotes and margin boxes")
    if not gtk_init():
        c.skip("fonts of footnotes and margin boxes", "no display")
        return c.done()
    work = os.path.realpath(tempfile.mkdtemp(prefix="print-fonts-"))
    shutil.copy(os.path.join(DEJAVU, MONO + ".ttf"), os.path.join(work, "web.ttf"))

    def render(name, css, body):
        html = write(os.path.join(work, name + ".html"),
                     "<meta charset=utf-8><style>@font-face{font-family:Web;src:url(web.ttf)}"
                     "@page{size:A5;margin:20mm}body{font:12px 'DejaVu Sans'}.fn{float:footnote}"
                     f".load{{font-family:Web;visibility:hidden}}{css}</style>{body}")
        out = os.path.join(work, name + ".pdf")
        WebKitEngine().render(html, out)
        return out

    note = f"<p>Body<span class=fn>{NOTE}</span></p>"
    # a face that nothing in the layout uses is never loaded; a hidden line loads it
    load = "<p class=load>x</p>"
    plain = render("plain", ".fn{font-family:'DejaVu Sans'}", note)
    c.check("control: an installed font brings no other font", fonts(plain) == {"DejaVuSans"}, f"{fonts(plain)}")
    for name, css in (("web font", ".fn{font-family:Web}"),
                      ("second family of the list", ".fn{font-family:Missing,'DejaVu Sans Mono'}"),
                      ("generic family", ".fn{font-family:monospace}"),
                      ("web font of an inline element", ".fn b{font-family:Web;font-weight:normal}"),
                      ("web font of the marker", ".fn::footnote-marker{font-family:Web}")):
        out = render("note_" + name.replace(" ", "_"), css, load + note.replace("source", "<b>source</b>"))
        c.check(f"footnote: {name}", MONO in fonts(out) and fonts(out) <= {MONO, MONO + "-Bold", "DejaVuSans", "DejaVuSans-Bold"},
                f"{fonts(out)}")
        c.check(f"footnote: {name}: whole text", NOTE in words(out), repr(pdf_text(out)))

    for name, css, body in (
            ("web font", "@page{@top-left{content:'Head';font-family:Web}}", ""),
            ("web font in the font shorthand", "@page{@top-left{content:'Head';font:12px Web}}", ""),
            ("second family of the list", "@page{@top-left{content:'Head';font-family:Missing,'DejaVu Sans Mono'}}", ""),
            ("generic family", "@page{@top-left{content:'Head';font-family:monospace}}", ""),
            ("quoted name with a comma", "@font-face{font-family:'A, B';src:url(web.ttf)}.load{font-family:'A, B'}"
             "@page{@top-left{content:'Head';font-family:'A, B'}}", ""),
            ("running element", ".r{position:running(h);font-family:Web}@page{@top-left{content:element(h)}}",
             "<div class=r>Head</div>")):
        out = render("margin_" + name.replace(" ", "_"), css, body + load + "<p>Body</p>")
        without = render("nomargin_" + name.replace(" ", "_"), "", load + "<p>Body</p>")
        c.check(f"margin box: {name}", MONO in fonts(out) and fonts(out) <= {MONO, "DejaVuSans"}
                and "Head" in pdf_text(out) and "Head" not in pdf_text(without), f"{fonts(out)} {pdf_text(out)!r}")

    # A web font that no text of the page uses is not loaded when the page prints
    out = render("marker_unloaded", ".fn::footnote-marker{font-family:Web}", note)
    c.check("a marker in a font that is not loaded is visible", "1. " + NOTE in words(out), repr(words(out)))
    out = render("margin_unloaded", "@page{@top-left{content:'Head';font-family:Web}}", "<p>Body</p>")
    c.check("a margin box in a font that is not loaded is visible", "Head" in words(out), repr(words(out)))

    # A family in several files: only the files whose characters the body uses are loaded
    latin = "@font-face{font-family:Split;src:url(web.ttf);unicode-range:U+0-24F}"
    greek = "@font-face{font-family:Split;src:url(web.ttf?greek);unicode-range:U+370-3FF}"
    whole = "@font-face{font-family:Split;src:url(web.ttf)}"
    for name, faces in (("other file first", greek + latin), ("other file last", latin + greek),
                        ("whole font, other file last", whole + greek)):
        css = faces + ".load,.fn{font-family:Split}@page{@top-left{content:'%s';font-family:Split}}"
        out = render("split_" + name.replace(" ", "_").replace(",", ""), css % "Head", load + note)
        c.check(f"font in several files: {name}", MONO in fonts(out) and fonts(out) <= {MONO, "DejaVuSans"}
                and NOTE in words(out) and "Head" in words(out), f"{fonts(out)} {words(out)!r}")
        out = render("greek_" + name.replace(" ", "_").replace(",", ""), css % "Κεφάλαιο", load + "<p>Body</p>" * 60)
        heads = pdf_text(out).split("\f")[:-1]
        c.check(f"font in several files: {name}: text of a file that is not loaded is visible on every page",
                len(heads) > 1 and all("Κεφάλαιο" in p for p in heads), f"{[p[:20] for p in heads]}")

    # Without `zwebkit-css-page-size` the margins are the job's (6.35 mm here), so
    # `@page` margins change nothing. The page used to be scaled and the note cut.
    def with_job_margins(name, css):
        html = write(os.path.join(work, name + ".html"),
                     f"<meta charset=utf-8><style>body{{font:12px 'DejaVu Sans'}}.fn{{float:footnote}}{css}</style>{note}")
        out = os.path.join(work, name + ".pdf")
        WebKitEngine().render(html, out, page_size=(148, 210))
        return out, subprocess.run(["pdftoppm", "-r", "96", "-gray", out], capture_output=True, check=True).stdout

    out, expected = with_job_margins("job_margins", "")
    c.check("job margins: control: whole note", NOTE in words(out), repr(words(out)))
    for margin in ("0", "15mm", "20mm", "10mm 10mm 40mm"):
        out, page = with_job_margins("job_margins_" + margin.replace(" ", "_"), f"@page{{margin:{margin}}}")
        c.check(f"job margins: @page margin {margin}: same page", NOTE in words(out) and page == expected, repr(words(out)))

    # Fontconfig reads its configuration once per process
    conf = write(os.path.join(work, "fonts.conf"), FONTCONFIG % os.path.join(work, "cache"))
    child = subprocess.run([sys.executable, os.path.abspath(__file__), work],
                           env={**os.environ, "FONTCONFIG_FILE": conf}, capture_output=True, text=True, timeout=240)
    c.check("no serif font: pages print", child.returncode == 0, child.stderr[-300:])
    if not child.returncode:
        whole = dark_rows(os.path.join(work, "few_named.pdf"))
        for name in FEW:
            out = os.path.join(work, f"few_{name}.pdf")
            c.check(f"no serif font: {name}: the note is not cut",
                    NOTE in words(out) and dark_rows(out) >= whole * 0.8 and "DejaVuSerif" not in fonts(out),
                    f"{dark_rows(out)} of {whole} rows, {fonts(out)}, {pdf_text(out)!r}")
    return c.done()


FEW = {"named": "'DejaVu Sans'", "web": "Web", "missing": "Missing", "serif": "serif", "default": "inherit"}


def few(work):
    from _driver import WebKitEngine

    gtk_init()
    for name, family in FEW.items():
        html = write(os.path.join(work, f"few_{name}.html"),
                     "<meta charset=utf-8><style>@font-face{font-family:Web;src:url(web.ttf)}"
                     f"@page{{size:A5;margin:20mm}}body{{font-size:12px;font-family:{family}}}.fn{{float:footnote}}</style>"
                     f"<p>Body<span class=fn>{NOTE}</span></p>")
        WebKitEngine(sandbox_paths=[work]).render(html, os.path.join(work, f"few_{name}.pdf"))


if __name__ == "__main__":
    sys.exit(few(sys.argv[1]) if len(sys.argv) > 1 else main())
