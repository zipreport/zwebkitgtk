#!/usr/bin/env python3
"""Plan 013 P0: fixtures that reproduce the documented footnote limitations.

Each case renders a document that exercises one limitation listed in
`webprint_status.md` §5 and records what actually happens: whether the note used
the reservation path, fell back to the bottom margin, lost words, or was scaled.
Every case is a SKIP with a `known limitation:` reason so strict mode stays
green, and the reason carries the measurement — the acceptance target for the
remaining phases.

Remaining cases (2026-11-15, after 0058–0061):

  multi-column body          print forces one column; the note is unaffected
  tiled wide content         needs a tile-crossing fixture
  block-level note body      reserves and keeps every word
  RTL note body              call marker is anchored (0061); body order is not
  note > four parts          fixture fits one page; needs a longer note
  sub-8.5mm bottom margin    fixture never needs the clip path
  footnote-policy: line      property is not implemented at all (P1)
  numbering reset            fixture does not assert the numbers (P5)

Cases that stopped reproducing their limitation were promoted into real checks
in `test_footnotes.py` (styled runs 0058, insets 0059, inline images 0060,
RTL call anchoring 0061) and removed from this module.

Set WEBPRINT_FOOTNOTE_GAPS_JSON=<path> to dump the observations as JSON.
"""
import json
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

from _common import Checker, gtk_init, pdf_text, write  # noqa: E402

BODY = "".join(
    "<p>Body paragraph %d with enough text to move the page along and give the "
    "note a call position near the bottom of a page.</p>" % i
    for i in range(24))

PAGE = """<!doctype html><html><head><meta charset="utf-8"><style>
@page { size: A5; margin: %(margin)s }
body { font-family: sans-serif; font-size: 10pt; %(body_extra)s }
p { margin: 0 0 6pt }
.fn { float: footnote; font-size: 8pt }
%(css)s
</style></head><body>%(body)s</body></html>"""


def page(body, css="", margin="18mm 15mm", body_extra=""):
    return PAGE % {"body": body, "css": css, "margin": margin, "body_extra": body_extra}


# (label, limitation, html factory, expected note words to look for)
CASES = []


def case(label, limitation, html, words):
    CASES.append((label, limitation, html, words))


case("multi-column body",
     "multi-column footnote support",
     page('<div style="column-count:2;column-gap:8mm">' + BODY +
          '<p>Column call<span class="fn">MultiColumn note FIRSTWORD filler '
          'filler filler filler LASTWORD</span>.</p></div>'),
     ["MultiColumn", "FIRSTWORD", "LASTWORD"])

case("tiled wide content",
     "tiled page footnote support",
     page('<p>Wide<sup>1</sup><span class="fn">TileNote FIRSTWORD wide oversize '
          'content handling LASTWORD</span>.</p>'
          '<div style="width:900px;height:40px;background:#ccc">WIDEBLOCK</div>' + BODY),
     ["TileNote", "FIRSTWORD", "LASTWORD"])

case("block-level note body",
     "block-level notes",
     page(BODY + '<p>Call<span class="fn"><p>BlockNote FIRSTWORD</p>'
          '<ul><li>bullet</li></ul><p>LASTWORD</p></span>.</p>'),
     ["BlockNote", "FIRSTWORD", "LASTWORD"])

case("note longer than four continuation parts",
     "continuation beyond the four-part cap",
     page('<p>Call<span class="fn">ContNote ' + " ".join(
         "word%d" % i for i in range(300)) + ' SENTINELEND</span>.</p>' + BODY),
     ["ContNote", "SENTINELEND"])

case("sub-8.5mm bottom margin",
     "clip-window line cut under a small margin",
     page(BODY + '<p>Call<span class="fn">ClipNote ' + " ".join(
         "word%d" % i for i in range(120)) + ' SENTINELEND</span>.</p>',
          margin="15mm 15mm 5mm 15mm"),
     ["ClipNote", "SENTINELEND"])

case("mixed-direction note",
     "mixed-direction note ordering (each script run shapes correctly)",
     page(BODY + '<p dir="rtl" style="direction:rtl">نص عربي<span class="fn">'
          'ملاحظة MixedWord نهاية</span>.</p>'),
     ["MixedWord"])

case("footnote-policy: line",
     "footnote-policy: line|block",
     page(BODY + '<p>Tail line before the call '
          '<span class="fn" style="footnote-policy:line">PolicyNote FIRSTWORD '
          'line policy LASTWORD</span>.</p>'),
     ["PolicyNote", "FIRSTWORD", "LASTWORD"])

def norm_words(text):
    return set(re.findall(r"[A-Za-z][A-Za-z0-9_-]{2,}", text))


def bottom_band_colour(pdf):
    """Max red pixel count in the bottom quarter across pages.

    144 dpi with a relative threshold: 8 pt antialiased text rarely produces
    fully saturated pixels, so an absolute r>180 test misses real colour. Every
    page is scanned because the note usually follows its call onto a later page.
    """
    from _common import pdf_pages
    from _golden import rasterize
    best = 0
    for page in range(1, pdf_pages(pdf) + 1):
        width, height, pixels = rasterize(pdf, page, 144)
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


def read_dump(path):
    records, meta = [], {}
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                if line.startswith("meta "):
                    parts = line.split()
                    if len(parts) >= 3:
                        meta[parts[1]] = parts[2]
                    continue
                parts = line.rstrip("\n").split(" ", 4)
                if len(parts) >= 5:
                    records.append({"page": int(parts[0]),
                                    "reserved": float(parts[1]),
                                    "lines": int(parts[3])})
    except OSError:
        pass
    return records, meta


def main():
    gtk_init()
    from _driver import RenderError, WebKitEngine

    work = tempfile.mkdtemp(prefix="wp_fn_gaps_")
    dump = os.path.join(work, "dump.txt")
    os.environ["WEBPRINT_FOOTNOTE_DUMP"] = dump
    c = Checker("footnote_gaps")
    engine = WebKitEngine(timeout=120)
    observed = []

    for i, (label, limitation, html, words) in enumerate(CASES):
        src = write(os.path.join(work, "gap%d.html" % i), html)
        out = os.path.join(work, "gap%d.pdf" % i)
        if os.path.exists(dump):
            os.remove(dump)
        try:
            engine.render(src, out)
            text = pdf_text(out)
            records, meta = read_dump(dump)
        except RenderError as e:
            observed.append({"case": label, "limitation": limitation,
                             "error": str(e)})
            c.check(f"{label}: renders", False, str(e)[:80])
            continue
        c.check(f"{label}: renders", bool(text.strip()),
                f"{len(text)} bytes of text")

        missing = sorted(w for w in words if w not in norm_words(text))
        reserved = sum(r["reserved"] for r in records)
        # Reserved space with at least one page record = reservation path;
        # a note visible in the PDF with no reservation = bottom-margin fallback.
        path = "reservation" if reserved > 0 else "bottom-margin fallback"
        if meta.get("nonconverged") == "1":
            path += ", solver non-convergent"
        red = bottom_band_colour(out) if label in (
            "image inside the note",) else None
        note = {
            "case": label,
            "limitation": limitation,
            "path": path,
            "reserved_pt": round(reserved, 2),
            "note_pages": len(records),
            "missing_words": missing,
            "words_checked": words,
            "red_pixels_in_note_band": red,
        }
        observed.append(note)
        # Plan 013 P0/P4: these bodies were documented as unsupported, but the
        # measurement shows the note keeps every word in the reserved band. Pin
        # that contract instead of skipping it.
        if label in ("multi-column body", "tiled wide content", "mixed-direction note"):
            c.check(f"{label}: note keeps its words in the reserved band",
                    not missing and reserved > 0,
                    f"path={path} reserved={reserved:.1f}pt missing={missing or 'none'}")
        else:
            c.skip(f"{label}: {limitation}",
                   "known limitation: path=%s reserved=%.1fpt pages=%d missing=%s%s"
                   % (path, reserved, len(records), missing or "none",
                      "" if red is None else " red_px=%d" % red))

    # Plan 014: the call is real inline content, so a word after the call is
    # pushed right by the marker width. (Before 014 it was painted on top of
    # that word, and both documents had identical text extents.)
    call_tpl = ('<style>@page{size:A5;margin:18mm 15mm}'
                'body{font-family:sans-serif;font-size:10pt}'
                '.fn{float:footnote;font-size:9pt}'
                '::footnote-call{content:"MARK"}</style><body><p>%s</p></body>')
    call_pdfs = {}
    for name, body in (("with_note", 'AAAA<span class="fn">note body</span> BBBB'),
                       ("no_note", "AAAA BBBB")):
        src = write(os.path.join(work, "call-%s.html" % name), call_tpl % body)
        call_pdfs[name] = os.path.join(work, "call-%s.pdf" % name)
        WebKitEngine().render(src, call_pdfs[name])

    def word_x(pdf, needle):
        import re as _re
        import subprocess as _sp
        xml = _sp.run(["pdftotext", "-bbox", pdf, "-"], capture_output=True,
                      text=True).stdout
        for m in _re.finditer(r'<word xMin="([\d.]+)" yMin="[\d.]+" xMax="[\d.]+"'
                              r'[^>]*>([^<]+)</word>', xml):
            if needle in m.group(2):
                return float(m.group(1)) * 25.4 / 72.0
        return None

    with_x = word_x(call_pdfs["with_note"], "BBBB")
    without_x = word_x(call_pdfs["no_note"], "BBBB")
    shifted = (with_x is not None and without_x is not None
               and with_x - without_x >= 2.0)
    c.check("call marker advance is reserved in layout", shifted,
            "BBBB starts at %s mm with the call, %s mm without" % (with_x, without_x))

    if os.environ.get("WEBPRINT_FOOTNOTE_GAPS_JSON"):
        with open(os.environ["WEBPRINT_FOOTNOTE_GAPS_JSON"], "w",
                  encoding="utf-8") as f:
            json.dump(observed, f, indent=2)

    return c.done()


if __name__ == "__main__":
    sys.exit(main())
