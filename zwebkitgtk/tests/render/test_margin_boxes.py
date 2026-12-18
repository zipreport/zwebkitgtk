#!/usr/bin/env python3
"""Geometry coverage for all 16 CSS Paged Media margin boxes.

The fork paints every margin box from `@page` rules: six horizontal
(top/bottom x left/center/right), six side (left/right x top/middle/bottom,
rotated) and four corners. Older tests concentrated on `@top-left`; this module
asserts where each box actually lands, using pdftotext -bbox word coordinates:

  * horizontal boxes sit in their margin band and in their horizontal third;
  * side boxes sit in the left/right margin, rotated, at 1/6, 1/2, 5/6 of the
    content height;
  * corner boxes sit in the corner square;
  * alignment (left/center/right) matches the box name;
  * a `@page :first` corner override replaces the base corner on page 1 only.
"""
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

from _common import Checker, gtk_init, mediabox_mm, pdf_page_texts, write  # noqa: E402

NS = "{http://www.w3.org/1999/xhtml}"

# One token per margin box. Corners use distinct short words so they cannot be
# confused with a neighbouring box during substring matching.
TOKENS = {
    "top-left": "TL", "top-center": "TC", "top-right": "TR",
    "bottom-left": "BL", "bottom-center": "BC", "bottom-right": "BR",
    "left-top": "LT", "left-middle": "LM", "left-bottom": "LB",
    "right-top": "RT", "right-middle": "RM", "right-bottom": "RB",
    "top-left-corner": "C1", "top-right-corner": "C2",
    "bottom-left-corner": "C3", "bottom-right-corner": "C4",
}

DOC = """<!doctype html><html><head><meta charset="utf-8"><style>
@page {
  size: A4; margin: 20mm;
  @top-left            { content: "TL"; }
  @top-center          { content: "TC"; }
  @top-right           { content: "TR"; }
  @bottom-left         { content: "BL"; }
  @bottom-center       { content: "BC"; }
  @bottom-right        { content: "BR"; }
  @left-top            { content: "LT"; }
  @left-middle         { content: "LM"; }
  @left-bottom         { content: "LB"; }
  @right-top           { content: "RT"; }
  @right-middle        { content: "RM"; }
  @right-bottom        { content: "RB"; }
  @top-left-corner     { content: "C1"; }
  @top-right-corner    { content: "C2"; }
  @bottom-left-corner  { content: "C3"; }
  @bottom-right-corner { content: "C4"; }
}
body { font-family: sans-serif; font-size: 10pt }
p { margin: 0 0 6pt }
</style></head><body>__BODY__</body></html>"""


def page_words(pdf_path, page=1):
    """{token: (x0, y0, x1, y1)} in millimetres for one page."""
    out = subprocess.run(
        ["pdftotext", "-bbox", "-f", str(page), "-l", str(page), pdf_path, "-"],
        capture_output=True, text=True, timeout=60).stdout
    start = out.find("<html")
    root = ET.fromstring(out[start:] if start >= 0 else out)
    words = {}
    for el in root.iter(NS + "word"):
        text = (el.text or "").strip()
        if text:
            words.setdefault(text, (
                float(el.get("xMin")), float(el.get("yMin")),
                float(el.get("xMax")), float(el.get("yMax"))))
    return {k: tuple(v * 25.4 / 72.0 for v in box) for k, box in words.items()}


def centre(box):
    return ((box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0)


def inside(value, lo, hi, tol=0.0):
    return lo - tol <= value <= hi + tol


def ink_raster(pdf_path, page=1, dpi=100):
    """(width, height, rgb bytes) for one page; 100 dpi is ~3.9 px/mm."""
    from _golden import rasterize
    return rasterize(pdf_path, page, dpi)


def column_ink_blocks(pixels, width, height, x_mm_range, page_w_mm, page_h_mm,
                      dark=200, min_ink=2, gap_px=8):
    """Contiguous text blocks (y pixel ranges) inside one x band."""
    x0 = int(x_mm_range[0] / page_w_mm * width)
    x1 = max(x0 + 1, int(x_mm_range[1] / page_w_mm * width))
    blocks = []
    start = last = None
    for y in range(height):
        base = y * width
        ink = 0
        for x in range(x0, x1):
            i = (base + x) * 3
            luma = (pixels[i] * 299 + pixels[i + 1] * 587 + pixels[i + 2] * 114) // 1000
            if luma < dark:
                ink += 1
        if ink >= min_ink:
            if start is None:
                start = y
            last = y
        elif start is not None and y - last > gap_px:
            blocks.append((start, last))
            start = last = None
    if start is not None:
        blocks.append((start, last))
    return blocks


def is_dark(pixels, i, dark=140):
    luma = (pixels[i] * 299 + pixels[i + 1] * 587 + pixels[i + 2] * 114) // 1000
    return luma < dark


def column_ink_strips(pixels, width, height, x_mm_range, page_w_mm, dark=140):
    """Number of contiguous ink columns inside one x band (rotated text lines)."""
    x0 = int(x_mm_range[0] / page_w_mm * width)
    x1 = max(x0 + 1, int(x_mm_range[1] / page_w_mm * width))
    strips = 0
    inked = False
    for x in range(x0, x1):
        has_ink = any(is_dark(pixels, (y * width + x) * 3, dark) for y in range(height))
        if has_ink and not inked:
            strips += 1
        inked = has_ink
    return strips


def main():
    gtk_init()
    from _driver import WebKitEngine

    work = tempfile.mkdtemp(prefix="wp_margin_boxes_")
    body = "".join(f"<p>Body paragraph {i} with enough text to fill the page.</p>"
                   for i in range(60))
    html = write(os.path.join(work, "boxes.html"), DOC.replace("__BODY__", body))
    pdf = os.path.join(work, "boxes.pdf")
    WebKitEngine().render(html, pdf)

    w_mm, h_mm = mediabox_mm(pdf)
    c = Checker("margin_boxes")
    c.check("page is A4", abs(w_mm - 210) < 1 and abs(h_mm - 297) < 1,
            f"{w_mm:.1f}x{h_mm:.1f} mm")
    c.check("document spans at least one page", len(pdf_page_texts(pdf)) >= 1)

    words = page_words(pdf)
    horizontal = {n: TOKENS[n] for n in TOKENS if not n.startswith(("left-", "right-"))}
    missing = [name for name, token in horizontal.items() if token not in words]
    c.check("all 10 horizontal/corner boxes paint a token", not missing,
            f"missing={missing}")

    m = 20.0                       # margin
    left, right = m, w_mm - m      # content edges
    top, bottom = m, h_mm - m
    third = (right - left) / 3.0
    bands = {
        "left": (left, left + third),
        "center": (left + third, left + 2 * third),
        "right": (left + 2 * third, right),
    }

    # Horizontal boxes: correct band, correct horizontal third, correct anchor.
    for name in ("top-left", "top-center", "top-right",
                 "bottom-left", "bottom-center", "bottom-right"):
        token = TOKENS[name]
        if token not in words:
            continue
        x, y = centre(words[token])
        band = name.rsplit("-", 1)[1]
        top_box = name.startswith("top")
        in_band = inside(y, 0, top, 2.0) if top_box else inside(y, bottom, h_mm, 2.0)
        c.check(f"@{name} sits in the {'top' if top_box else 'bottom'} margin band",
                in_band, f"y={y:.1f}mm band={0 if top_box else bottom:.1f}-"
                         f"{top if top_box else h_mm:.1f}")
        lo, hi = bands[band]
        c.check(f"@{name} sits in the {band} third", inside(x, lo, hi, 3.0),
                f"x={x:.1f}mm expected {lo:.1f}-{hi:.1f}")

    # Side boxes: margin column, rotated, at 1/6, 1/2, 5/6 of the content height.
    # poppler's text extraction drops 90-degree-rotated text, so these are
    # asserted from the raster: each slot must carry ink inside the margin
    # column, and the corner boxes above/below must stay separate blocks.
    width_px, height_px, pixels = ink_raster(pdf)
    content_h = bottom - top
    slots = {"top": top + content_h / 6.0,
             "middle": top + content_h / 2.0,
             "bottom": top + content_h * 5.0 / 6.0}
    for side, x_range in (("left", (0.0, m)), ("right", (right, w_mm))):
        blocks = column_ink_blocks(pixels, width_px, height_px, x_range,
                                   w_mm, h_mm)
        centres = [((a + b) / 2.0) / height_px * h_mm for a, b in blocks]
        c.check(f"{side} margin carries {len(blocks)} text blocks",
                len(blocks) >= 5, f"centres={[round(v, 1) for v in centres]}")
        for slot, expected in slots.items():
            c.check(f"@{side}-{slot} sits at the {slot} sixth of the content height",
                    any(abs(v - expected) <= content_h / 12.0 for v in centres),
                    f"expected {expected:.1f}mm blocks={[round(v, 1) for v in centres]}")

    # Corners: inside the corner square (margin column x margin band).
    for name in ("top-left-corner", "top-right-corner",
                 "bottom-left-corner", "bottom-right-corner"):
        token = TOKENS[name]
        if token not in words:
            continue
        x, y = centre(words[token])
        left_side = "left" in name
        top_side = name.startswith("top")
        in_x = inside(x, 0, left, 2.0) if left_side else inside(x, right, w_mm, 2.0)
        in_y = inside(y, 0, top, 2.0) if top_side else inside(y, bottom, h_mm, 2.0)
        c.check(f"@{name} sits in its corner", in_x and in_y,
                f"centre=({x:.1f},{y:.1f})mm")

    # Alignment: the paint anchor must follow the box name, not the text width.
    if "TL" in words and "TR" in words and "TC" in words:
        tl, tr, tc = words["TL"], words["TR"], words["TC"]
        c.check("top-left text is left-aligned to the content edge",
                abs(tl[0] - left) <= 2.0, f"xMin={tl[0]:.1f}mm content={left:.1f}")
        c.check("top-right text is right-aligned to the content edge",
                abs(tr[2] - right) <= 2.0, f"xMax={tr[2]:.1f}mm content={right:.1f}")
        cx = centre(tc)[0]
        c.check("top-center text is centred on the page axis",
                abs(cx - w_mm / 2.0) <= 2.0, f"x={cx:.1f}mm page={w_mm/2:.1f}")

    # Precedence: a :first corner rule replaces (does not add to) the base one.
    prec = write(os.path.join(work, "prec.html"), """<!doctype html><html><head>\
<meta charset="utf-8"><style>
@page { size: A5; margin: 18mm;
  @top-left-corner { content: "CB"; }
  @top-right-corner { content: "CR"; } }
@page :first { @top-left-corner { content: "CF"; } }
body { font-family: sans-serif; font-size: 10pt }
</style></head><body>__BODY__</body></html>""".replace("__BODY__", body))
    ppdf = os.path.join(work, "prec.pdf")
    WebKitEngine().render(prec, ppdf)
    p1 = page_words(ppdf, 1)
    p2 = page_words(ppdf, 2)
    c.check(":first corner overrides the base corner on page 1",
            "CF" in p1 and "CB" not in p1, f"page1={sorted(p1)}")
    c.check("base corner returns on page 2",
            "CB" in p2 and "CF" not in p2, f"page2={sorted(p2)}")
    c.check("non-overridden corner is unaffected by :first",
            "CR" in p1 and "CR" in p2)

    # The side-box width candidate is the *content* height (availablePaperHeight
    # is the paper height minus the top/bottom margins). A single ~190-character
    # line therefore fits on one rotated line and the painted box stays inside
    # the content band: if the candidate were the paper height, the box would
    # spill into the corner bands; if it were a margin width, the text would
    # wrap into many strips.
    text = " ".join("word%d" % i for i in range(28))
    side_html = write(os.path.join(work, "sidebox.html"), (
        '<style>@page{size:A4;margin:20mm;@left-middle{content:element(hdr)}}'
        '.r{position:running(hdr);display:block;font-family:sans-serif;'
        'font-size:10pt}body{font-family:sans-serif;font-size:10pt}</style>'
        '<body><div class="r">%s</div><p>BODY</p></body>' % text))
    side_pdf = os.path.join(work, "sidebox.pdf")
    WebKitEngine(timeout=120).render(side_html, side_pdf)
    s_px, s_py, s_pixels = ink_raster(side_pdf)
    strips = column_ink_strips(s_pixels, s_px, s_py, (0.0, m), w_mm)
    ink_rows = [y for y in range(s_py)
                if any(is_dark(s_pixels, (y * s_px + x) * 3)
                       for x in range(0, max(1, int(m / w_mm * s_px))))]
    top_mm = ink_rows[0] / s_py * h_mm if ink_rows else -1
    bottom_mm = ink_rows[-1] / s_py * h_mm if ink_rows else -1
    c.check("side-box running element wraps at the content height",
            strips == 1, f"{strips} rotated line(s)")
    c.check("side-box running element stays inside the content band",
            ink_rows and top_mm >= top - 2 and bottom_mm <= bottom + 2,
            f"y={top_mm:.1f}-{bottom_mm:.1f}mm band={top:.0f}-{bottom:.0f}")

    # Issue #11 (patches 0007/0024): margin boxes are drawn in page-device space,
    # so a non-unit print scale shrinks the content but leaves them in place.
    scale_html = write(os.path.join(work, "scale.html"),
                       '<style>@page{size:A5;margin:20mm;'
                       '@top-right{content:"SCALEMARK"}@bottom-left{content:"SCALEFOOT"}}'
                       'body{font-family:sans-serif}</style><body><p>Scaled body.</p></body>')
    placed = {}
    for scale in (None, 50.0):
        out = os.path.join(work, f"scale_{scale}.pdf")
        WebKitEngine().render(scale_html, out, print_scale=scale)
        placed[scale] = page_words(out)
    full, half = placed[None], placed[50.0]
    moved = {k: (max(abs(a - b) for a, b in zip(full[k], half[k]))
                 if k in full and k in half else None)
             for k in ("SCALEMARK", "SCALEFOOT")}
    # Precondition: the scale took effect, so the body word is about half height.
    bh = {s: (w["Scaled"][3] - w["Scaled"][1]) if "Scaled" in w else 0 for s, w in placed.items()}
    c.check("issue11: margin boxes keep their page position under a 50% print scale",
            bh[None] > 0 and 0 < bh[50.0] <= 0.6 * bh[None]
            and all(v is not None and v <= 1.0 for v in moved.values())
            and half["SCALEMARK"][3] <= 21 and half["SCALEFOOT"][1] >= 210 - 21,
            f"body_h_mm={bh} moved_mm={moved} half={ {k: half.get(k) for k in moved} }")

    # Issue #11 (patch 0029): var() in margin-box values resolves from the @page
    # custom properties, for content and for font-size.
    var_html = write(os.path.join(work, "var.html"),
                     '<style>@page{size:A5;margin:20mm;--mtext:"VARTXT";--msize:24pt;'
                     '@top-center{content:var(--mtext);font-size:var(--msize)}'
                     '@bottom-center{content:"CONTROLTXT";font-size:12pt}}'
                     'body{font-family:sans-serif}</style><body><p>Variables.</p></body>')
    var_pdf = os.path.join(work, "var.pdf")
    WebKitEngine().render(var_html, var_pdf)
    vw = page_words(var_pdf)
    vh = (vw["VARTXT"][3] - vw["VARTXT"][1]) if "VARTXT" in vw else 0
    ch = (vw["CONTROLTXT"][3] - vw["CONTROLTXT"][1]) if "CONTROLTXT" in vw else 0
    c.check("issue11: margin box var() values resolve",
            "VARTXT" in vw and vw["VARTXT"][3] <= 21
            and ch > 0 and vh >= 1.6 * ch,
            f"varcontent={vw.get('VARTXT')} height={vh:.2f}mm control={ch:.2f}mm")

    return c.done()


if __name__ == "__main__":
    sys.exit(main())
