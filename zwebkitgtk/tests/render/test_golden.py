#!/usr/bin/env python3
"""Golden ink-grid baselines for the paged-media paint paths.

The other render tests assert text/counters/colours one check at a time; this
module pins the *whole page* so a layout or paint regression that leaves text
and colours individually plausible (shifted bands, boxes overlapping, a
footnote spilling into the body) still fails. Baselines are 24x24 ink grids
stored as text in tests/fixtures/golden/ (see tests/_golden.py).

Regenerate after an intended visual change:

    WEBPRINT_UPDATE_GOLDEN=1 python3 tests/render/test_golden.py

then review the baseline diff like any other expected change.
"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

from _common import Checker, gtk_init, write  # noqa: E402
from _golden import check_golden  # noqa: E402

# All 16 boxes, a coloured running element behind element(), a page counter and
# body content: one page-level fingerprint covers the whole margin model.
BOXES = """<!doctype html><html><head><meta charset="utf-8"><style>
@page { size: A5; margin: 16mm;
  @top-left            { content: "TL"; font-size: 9pt }
  @top-center          { content: "TC"; font-size: 9pt }
  @top-right           { content: "TR"; font-size: 9pt }
  @bottom-left         { content: "BL"; font-size: 9pt }
  @bottom-center       { content: "Page " counter(page) " of " counter(pages); font-size: 9pt }
  @bottom-right        { content: "BR"; font-size: 9pt }
  @left-top            { content: "LT"; font-size: 8pt }
  @left-middle         { content: "LM"; font-size: 8pt }
  @left-bottom         { content: "LB"; font-size: 8pt }
  @right-top           { content: "RT"; font-size: 8pt }
  @right-middle        { content: "RM"; font-size: 8pt }
  @right-bottom        { content: "RB"; font-size: 8pt }
  @top-left-corner     { content: "C1"; font-size: 8pt }
  @top-right-corner    { content: "C2"; font-size: 8pt }
  @bottom-left-corner  { content: "C3"; font-size: 8pt }
  @bottom-right-corner { content: "C4"; font-size: 8pt }
}
body { font-family: sans-serif; font-size: 10pt }
p { margin: 0 0 5pt }
</style></head><body>__BODY__</body></html>"""

FOOTNOTES = """<!doctype html><html><head><meta charset="utf-8"><style>
@page { size: A5; margin: 18mm 15mm;
  @top-left { content: "NOTES"; font-size: 9pt }
  @bottom-center { content: counter(page) " / " counter(pages); font-size: 9pt }
}
body { font-family: sans-serif; font-size: 10pt }
p { margin: 0 0 6pt }
.fn { float: footnote; font-size: 8pt }
::footnote-call { content: counter(footnote) }
</style></head><body>
<p>Opening paragraph with a call<span class="fn">First note text that is long
enough to occupy one full line of the footnote area.</span> and more text.</p>
__BODY__
<p>Closing paragraph with another call<span class="fn">Second note text with
enough words to wrap onto a second line inside the reserved band.</span>.</p>
</body></html>"""


def main():
    gtk_init()
    from _driver import WebKitEngine

    work = tempfile.mkdtemp(prefix="wp_golden_")
    c = Checker("golden")

    body = "".join(f"<p>Body line {i}: the quick brown fox jumps over the lazy dog.</p>"
                   for i in range(40))
    boxes_html = write(os.path.join(work, "boxes.html"), BOXES.replace("__BODY__", body))
    boxes_pdf = os.path.join(work, "boxes.pdf")
    WebKitEngine().render(boxes_html, boxes_pdf)
    check_golden(c, "whole page: 16 margin boxes + body", boxes_pdf, 1, "margin_boxes_p1")
    check_golden(c, "whole page: margins repeat on page 2", boxes_pdf, 2, "margin_boxes_p2")

    fn_html = write(os.path.join(work, "fn.html"), FOOTNOTES.replace("__BODY__", body))
    fn_pdf = os.path.join(work, "fn.pdf")
    WebKitEngine().render(fn_html, fn_pdf)
    check_golden(c, "whole page: footnote reserved band", fn_pdf, 1, "footnotes_p1")
    check_golden(c, "whole page: footnote continuation page", fn_pdf, 2, "footnotes_p2")

    return c.done()


if __name__ == "__main__":
    sys.exit(main())
