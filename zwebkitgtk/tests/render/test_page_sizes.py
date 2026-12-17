#!/usr/bin/env python3
"""@page page geometry: named and arbitrary sizes, warm-session reuse, and the
fallback to the job's paper for a page under 1in."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from _common import Checker, gtk_init, mediabox_mm, write  # noqa: E402


def _mm(v):
    return round(v, 1)


def main():
    work = tempfile.mkdtemp(prefix="wp_size_")
    c = Checker("page_sizes")

    # --- rendered geometry ---------------------------------------------
    gtk_init()
    from _driver import WebKitEngine

    a5 = write(os.path.join(work, "a5.html"),
               "<style>@page{size:A5;margin:10mm}body{font-family:sans-serif}</style>"
               "<body><p>hello</p></body>")
    out5 = os.path.join(work, "a5.pdf")
    try:
        WebKitEngine().render(a5, out5)
        w, h = mediabox_mm(out5)
        c.check("named A5 page size", abs(w - 148) < 3 and abs(h - 210) < 3,
                f"{_mm(w)}x{_mm(h)}mm")
    except Exception as e:  # noqa: BLE001
        c.check("named A5 page size", False, str(e))

    custom = write(os.path.join(work, "custom.html"),
                   "<style>@page{size:210mm 100mm;margin:5mm}"
                   "body{font-family:sans-serif}</style><body><p>band</p></body>")
    outc = os.path.join(work, "custom.pdf")
    try:
        WebKitEngine().render(custom, outc)
        w, h = mediabox_mm(outc)
        c.check("arbitrary @page size", abs(w - 210) < 3 and abs(h - 100) < 3,
                f"{_mm(w)}x{_mm(h)}mm")
    except Exception as e:  # noqa: BLE001
        c.check("arbitrary @page size", False, str(e))

    # Warm session reuse must re-apply arbitrary sizes and a band's own CSS size
    # (the worker renders header/footer bands in the same session).
    from _driver import WebKitSession
    session = WebKitSession()
    try:
        for wmm, hmm in ((100, 150), (200, 300)):
            out = os.path.join(work, f"warm_{wmm}.pdf")
            session.render(a5, out, page_size=(wmm, hmm))
            w, h = mediabox_mm(out)
            c.check(f"warm session custom size {wmm}x{hmm}",
                    abs(w - wmm) < 3 and abs(h - hmm) < 3, f"{_mm(w)}x{_mm(h)}mm")
        band = write(os.path.join(work, "band.html"),
                     "<style>@page{size:210mm 30mm;margin:0}"
                     "body{font-family:sans-serif;margin:0}</style><body><p>band</p></body>")
        band_out = os.path.join(work, "band.pdf")
        session.render(band, band_out)
        w, h = mediabox_mm(band_out)
        c.check("warm session keeps a band's CSS size",
                abs(w - 210) < 3 and abs(h - 30) < 3, f"{_mm(w)}x{_mm(h)}mm")
    finally:
        session.close()

    # The fork discards CSS geometry under 1in: the job's own paper is used. A new
    # engine, so a page setup leaking from a warm session cannot also pass.
    small = write(os.path.join(work, "small.html"),
                  "<style>@page{size:210mm 18mm;margin:0}"
                  "body{font-family:sans-serif;margin:0}</style><body><p>band</p></body>")
    small_out = os.path.join(work, "small.pdf")
    try:
        WebKitEngine().render(small, small_out)
        w, h = mediabox_mm(small_out)
        c.check("a page under 1in falls back to the job's paper", h > 100,
                f"{_mm(w)}x{_mm(h)}mm")
    except Exception as e:  # noqa: BLE001
        c.check("a page under 1in falls back to the job's paper", False, str(e))

    return c.done()


if __name__ == "__main__":
    sys.exit(main())
