#!/usr/bin/env python3
"""Phase 1 of target-counter: the element id -> page map computed by
PrintContext after pagination (dumped for inspection when
ZWEBKIT_TARGET_PAGES_FILE or the print setting zwebkit-target-pages-file is
set), and the measure-only print mode (zwebkit-target-pages-only)."""
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from _common import Checker, gtk_init, pdf_page_texts, pdf_text, write  # noqa: E402


def main():
    gtk_init()
    from _driver import WebKitEngine

    work = tempfile.mkdtemp(prefix="wp_targetpages_")
    c = Checker("target_pages")
    body = ('<h1 id="ch1">One</h1>'
            + "".join(f"<p>{'lorem ipsum dolor sit amet ' * 30}</p>" for _ in range(60))
            + '<h1 id="ch2">Two</h1>')
    html = write(os.path.join(work, "doc.html"),
                 '<style>@page{size:A5;margin:18mm}body{font-family:sans-serif}</style>'
                 '<body>' + body + '</body>')
    dump = os.path.join(work, "pages.txt")
    os.environ["ZWEBKIT_TARGET_PAGES_FILE"] = dump
    try:
        WebKitEngine(timeout=120).render(html, os.path.join(work, "out.pdf"))
    finally:
        os.environ.pop("ZWEBKIT_TARGET_PAGES_FILE", None)

    pages = {}
    if os.path.exists(dump):
        with open(dump) as f:
            for line in f:
                parts = line.split()
                if len(parts) == 2:
                    pages[parts[0]] = int(parts[1])

    c.check("id -> page map produced", bool(pages), f"{pages}")
    c.check("ch1 maps to page 1", pages.get("ch1") == 1, f"ch1={pages.get('ch1')}")
    c.check("ch2 maps to a later page", pages.get("ch2", 0) >= 2, f"ch2={pages.get('ch2')}")

    # Phase 2: target-counter(attr(href), page) parses into the typed content
    # model and renders a placeholder (empty) without breaking the document.
    body2 = ('<p>See <a href="#ch2">chapter</a>.</p>'
             + "".join(f"<p>{'lorem ipsum dolor sit amet ' * 30}</p>" for _ in range(20))
             + '<h1 id="ch2">Two</h1>')
    html2 = write(os.path.join(work, "tc.html"),
                  '<style>a::after{content:target-counter(attr(href), page);}'
                  'body{font-family:sans-serif}</style><body>' + body2 + '</body>')
    out2 = os.path.join(work, "tc.pdf")
    try:
        WebKitEngine(timeout=120).render(html2, out2)
        text2 = pdf_text(out2)
        c.check("target-counter parses without breaking layout",
                "See" in text2 and "chapter" in text2)
        c.check("target-counter not rendered as literal text",
                "target-counter(" not in text2)
    except Exception as e:  # noqa: BLE001
        c.check("target-counter parses without breaking layout", False, str(e))

    # The page map through the print setting, and the measure-only print mode:
    # the pass writes the map, paints nothing and must not leak into the next
    # print of the same loaded document.
    m_pdf = os.path.join(work, "measure.pdf")
    m_map = os.path.join(work, "measure_pages.txt")
    after = os.path.join(work, "after_measure.pdf")
    eng = WebKitEngine(timeout=180, sandbox_paths=(work,))
    try:
        eng.render(html, m_pdf, measure_only=True, target_pages_file=m_map)
        m_pages = {}
        if os.path.exists(m_map):
            with open(m_map) as f:
                for line in f:
                    parts = line.split()
                    if len(parts) == 2:
                        m_pages[parts[0]] = int(parts[1])
        c.check("page map through the print setting",
                "ch2" in pages and m_pages.get("ch2") == pages.get("ch2"),
                f"setting={m_pages} env={pages}")
        c.check("measure-only print paints nothing", pdf_text(m_pdf).strip() == "",
                pdf_text(m_pdf)[:40])
        eng.print_loaded(after)
        ta = pdf_text(after)
        c.check("measure-only pass does not leak into the next print",
                "One" in ta and "Two" in ta
                and len(pdf_page_texts(after)) == len(pdf_page_texts(os.path.join(work, "out.pdf"))),
                f"pages={len(pdf_page_texts(after))} expected={len(pdf_page_texts(os.path.join(work, 'out.pdf')))}")
    except Exception as e:  # noqa: BLE001
        c.check("measure-only print", False, str(e))
    finally:
        eng.close()

    # Author HTML must not be able to assert the engine's measure-only marker
    # (which would otherwise produce a blank page in the fork's print path).
    # Both names: early fork code read the first, patch 0069 reads the second
    # (0070 removes it).
    spoof = write(os.path.join(work, "marker_spoof.html"),
                  '<html data-webprint-target-pages-only="1"'
                  ' data-zwebkit-target-pages-only="1"><body>'
                  '<p>VISIBLESPOOF</p></body></html>')
    spoof_pdf = os.path.join(work, "marker_spoof.pdf")
    WebKitEngine(timeout=60).render(spoof, spoof_pdf)
    c.check("author-spoofed measure marker is ignored",
            "VISIBLESPOOF" in pdf_text(spoof_pdf), pdf_text(spoof_pdf)[:40])

    # target-counter + footnote in one document: a measure-only first pass
    # must not drop footnote painting from the final print.
    combo_body = ('<p>See <a href="#end">end</a>.</p>'
                  '<p>Ref<span class="fn">COMBOFOOTNOTE</span>.</p>'
                  + "".join(f'<p>{"lorem ipsum dolor sit amet " * 30}</p>' for _ in range(20))
                  + '<h1 id="end">End</h1>')
    combo = write(os.path.join(work, "combo.html"),
                  '<style>a::after{content:target-counter(attr(href), page);}'
                  '.fn{float:footnote;font-size:9pt}body{font-family:sans-serif}</style>'
                  '<body>' + combo_body + '</body>')
    combo_pdf = os.path.join(work, "combo.pdf")
    ceng = WebKitEngine(timeout=180, sandbox_paths=(work,))
    try:
        ceng.render(combo, os.path.join(work, "combo_measure.pdf"), measure_only=True,
                    target_pages_file=os.path.join(work, "combo_pages.txt"))
        ceng.print_loaded(combo_pdf)
        ctext = pdf_text(combo_pdf)
        c.check("footnote painted after a measure-only pass",
                "COMBOFOOTNOTE" in ctext and "target-counter(" not in ctext,
                f"note={'COMBOFOOTNOTE' in ctext}")
    except Exception as e:  # noqa: BLE001
        c.check("footnote painted after a measure-only pass", False, str(e))
    finally:
        ceng.close()

    # Issue #12: under the sandbox the web process sees only the directories the
    # driver grants, so an ungranted page-map directory must not be written.
    label = "sandbox: an ungranted page-map directory is not written"
    if os.environ.get("WEBKIT_SANDBOX") != "1":
        c.skip(label, "sandbox off: bwrap not in use")
    elif os.environ.get("WEBKIT_DISABLE_SANDBOX_THIS_IS_DANGEROUS", "0") != "0":
        c.check(label, False, "WEBKIT_SANDBOX=1 but the sandbox is disabled")
    else:
        ungranted = tempfile.mkdtemp(prefix="wp_ungranted_")
        u_map = os.path.join(ungranted, "pages.txt")
        # The env path is one the driver would grant, so grant=False is what
        # keeps this directory out of the sandbox.
        os.environ["ZWEBKIT_TARGET_PAGES_FILE"] = u_map
        try:
            ueng = WebKitEngine(timeout=60, grant=False)
        finally:
            os.environ.pop("ZWEBKIT_TARGET_PAGES_FILE", None)
        try:
            ueng.render(html, os.path.join(work, "ungranted.pdf"), measure_only=True,
                        target_pages_file=u_map)
            err = ""
        except RuntimeError as e:
            err = str(e)
        finally:
            ueng.close()
        c.check(label, "Could not write the target-counter page map" in err
                and not os.path.exists(u_map),
                f"error={err!r} written={os.path.exists(u_map)}")

    return c.done()


if __name__ == "__main__":
    sys.exit(main())
