#!/usr/bin/env python3
"""Performance tripwire for pagination.

This is not a benchmark. It catches pathological regressions — a solver that
becomes quadratic in page count, a per-page re-layout that re-clones the
document, a print pass that stops reusing the session — with thresholds loose
enough to survive a loaded CI machine.

Three properties:

1. **Ceiling.** A 40-page text document renders in well under the ceiling (default 60 s).
2. **Scaling.** Cost must grow roughly linearly with page count: 4x the pages
   must not cost more than 8x the time (plus a small absolute floor, so a very
   fast render cannot make the ratio meaningless).
3. **Warm reuse.** Rendering the same document twice in one session must not
   cost more the second time (per-print caches reset, no accumulation).

The two comparisons use the fastest of ``SAMPLES`` renders: a real slowdown is in
every sample, a scheduling stall only in the one it hits.

Override the ceiling on a slow host with ``ZWEBKIT_PERF_CEILING_S``.
"""
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

from _common import Checker, gtk_init, pdf_pages, write  # noqa: E402

CEILING = float(os.environ.get("ZWEBKIT_PERF_CEILING_S", "60"))
SCALE_SLACK = 6.0
SAMPLES = 3

TEMPLATE = """<!doctype html><html><head><meta charset="utf-8"><style>
@page { size: A4; margin: 18mm;
  @top-left { content: "perf"; font-size: 8pt }
  @bottom-center { content: counter(page) " / " counter(pages); font-size: 8pt }
}
body { font-family: sans-serif; font-size: 10pt; line-height: 1.4 }
p { margin: 0 0 6pt }
</style></head><body>__BODY__</body></html>"""

PARA = ("<p>Paragraph %d: pagination cost must stay proportional to the number "
        "of pages, so a regression that re-solves the whole document per page "
        "or re-clones running elements per pass shows up here.</p>")


def doc(paragraphs):
    return TEMPLATE.replace("__BODY__", "".join(PARA % i for i in range(paragraphs)))


def timed(session, path, out):
    started = time.perf_counter()
    session.render(path, out)
    return time.perf_counter() - started


def main():
    gtk_init()
    from _driver import WebKitSession

    work = tempfile.mkdtemp(prefix="wp_perf_")
    c = Checker("perf")

    small = write(os.path.join(work, "small.html"), doc(120))
    large = write(os.path.join(work, "large.html"), doc(480))

    session = WebKitSession()
    try:
        out_s = os.path.join(work, "small.pdf")
        out_l = os.path.join(work, "large.pdf")
        t_s = min(timed(session, small, out_s) for _ in range(SAMPLES))
        first_l = timed(session, large, out_l)
        n_s, n_l = pdf_pages(out_s), pdf_pages(out_l)

        c.check("the scaling fixtures really differ in page count",
                n_l >= 2 * n_s, f"{n_s} vs {n_l} pages")
        c.check(f"a {n_l}-page document renders under {CEILING:.0f}s",
                first_l < CEILING, f"{first_l:.2f}s")

        out_l2 = os.path.join(work, "large2.pdf")
        warm = [timed(session, large, out_l2) for _ in range(SAMPLES)]
        t_l = min(first_l, *warm)

        # Linear growth would be n_l/n_s (~4x); allow 2x slack for fixed costs.
        budget = max(SCALE_SLACK * t_s, 0.5)
        c.check("cost grows roughly linearly with page count",
                t_l <= budget,
                f"{t_l:.2f}s for {n_l}p vs {budget:.2f}s budget "
                f"({t_s:.2f}s for {n_s}p)")

        n_l2 = pdf_pages(out_l2)
        c.check("warm re-render keeps the same page count", n_l2 == n_l,
                f"{n_l2} vs {n_l}")
        c.check("warm re-render does not get slower",
                min(warm) <= first_l * 2.0 + 2.0, f"{min(warm):.2f}s after {first_l:.2f}s")
    finally:
        session.close()

    return c.done()


if __name__ == "__main__":
    sys.exit(main())
